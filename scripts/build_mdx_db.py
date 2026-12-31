#!/usr/bin/env python3
"""
File 2: Modular SQLite + FTS5 indexer for Tibetan, Buddhist Ref, Sanskrit, and Pali .mdx files,
plus 4-stem Tibetan verb harvesting into data/verb_stems.sqlite.

Usage:
  python scripts/build_mdx_db.py --shard tibetan buddhist_ref
  python scripts/build_mdx_db.py --shard sanskrit pali
  python scripts/build_mdx_db.py --all
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
import time
import unicodedata
from pathlib import Path

from bs4 import BeautifulSoup
from opencc import OpenCC
import pyewts

try:
    from mdict_utils.base.readmdict import MDX
except ImportError:
    from readmdict import MDX

ROOT_DIR = Path(__file__).resolve().parent.parent
MDX_DIR = ROOT_DIR / "data" / "mdx"
MANIFEST_PATH = ROOT_DIR / "data" / "mdx_manifest.json"
VERB_DB_PATH = ROOT_DIR / "data" / "verb_stems.sqlite"

CC_S2T = OpenCC("s2twp")
EWTS = pyewts.pyewts()

TIBETAN_RE = re.compile(r"[\u0F00-\u0FFF]")
TIBETAN_SPAN_RE = re.compile(r"[\u0F00-\u0FFF][\u0F00-\u0FFF\s]*[\u0F00-\u0FFF]|[\u0F00-\u0FFF]")
HTML_TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")

# Verb stem extraction patterns
RE_TRANS_VT = re.compile(r"ཐ་དད་པ|བྱེད་འབྲེལ་ལས་ཚིག|\bv\.?\s*t\.?\b|\bvt\b|及物")
RE_TRANS_VI = re.compile(r"ཐ་མི་དད་པ|བྱེད་མེད་ལས་ཚིག|\bv\.?\s*i\.?\b|\bvi\b|不及物")

RE_BO_PRS = re.compile(r"(?:ད་ལྟ་བ|ད་ལྟ)[:：\s]*([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_BO_PST = re.compile(r"(?:འདས་པ|འདས)[:：\s]*([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_BO_FUT = re.compile(r"(?:མ་འོངས་པ|མ་འོངས)[:：\s]*([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_BO_IMP = re.compile(r"(?:སྐུལ་ཚིག|སྐུལ)[:：\s]*([\u0F40-\u0FBC\u0F0B]{1,18})")

RE_ZH_PST = re.compile(r"(?:過去時?|過)[:：\s]*([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_ZH_FUT = re.compile(r"(?:未來時?|未)[:：\s]*([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_ZH_IMP = re.compile(r"(?:命令式?|命)[:：\s]*([\u0F40-\u0FBC\u0F0B]{1,18})")

RE_EN_PST = re.compile(r"\b(?:pf\.|past|p\.)\s+([A-Za-z'\u0F40-\u0FBC\u0F0B]{1,24})")
RE_EN_FUT = re.compile(r"\b(?:ft\.|fut\.|f\.)\s+([A-Za-z'\u0F40-\u0FBC\u0F0B]{1,24})")
RE_EN_IMP = re.compile(r"\b(?:imp\.|i\.)\s+([A-Za-z'\u0F40-\u0FBC\u0F0B]{1,24})")


def resolve_mdx_path(filename: str) -> Path | None:
    """Match filename robustly even if filesystem uses NFD (e.g. accented French/German)."""
    direct = MDX_DIR / filename
    if direct.exists():
        return direct
    target_nfc = unicodedata.normalize("NFC", filename)
    for p in MDX_DIR.iterdir():
        if unicodedata.normalize("NFC", p.name) == target_nfc:
            return p
    return None


def decode_bytes(raw: bytes | str) -> str:
    if isinstance(raw, str):
        return raw
    for enc in ("utf-8", "utf-16", "gb18030", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def normalize_tibetan(text: str) -> str:
    s = unicodedata.normalize("NFC", text)
    s = s.replace("\u0F0C", "\u0F0B")
    s = s.strip(" \t\r\n\u0F0B\u0F0D\u0F0E\u0F11\u0F14")
    s = re.sub(r"\u0F0B+", "\u0F0B", s)
    return s


def ascii_fold(text: str) -> str:
    """Strip diacritics for IAST Sanskrit / Pali lookup (e.g. abhisamayaḥ -> abhisamayah)."""
    decomposed = unicodedata.normalize("NFD", text)
    folded = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return folded.lower().strip(" _-")


def normalize_headword(key: str) -> tuple[str, str, str]:
    """Return (headword_norm, headword_ascii, headword_wylie)."""
    key_clean = unicodedata.normalize("NFC", key).strip()
    if TIBETAN_RE.search(key_clean):
        norm = normalize_tibetan(key_clean)
        try:
            wylie = EWTS.toWylie(norm).strip()
        except Exception:
            wylie = ""
        return norm, wylie.lower(), wylie
    norm = key_clean.lower().rstrip("_")
    return norm, ascii_fold(norm), ""


import html as _html_mod

_LI_SEP_RE = re.compile(r"</li\s*>\s*<li\b", re.I)
_SEC_SEP_RE = re.compile(r'<div\s+class="(?:p-sec|bpe-section)\b', re.I)
_STYLE_SCRIPT_RE = re.compile(r"<(style|script)\b[^>]*>.*?</\1>", re.I | re.S)


def html_to_plain(html_str: str) -> str:
    if "<" not in html_str:
        return WS_RE.sub(" ", _html_mod.unescape(html_str) if "&" in html_str else html_str).strip()
    prepped = _LI_SEP_RE.sub(" ; <li", html_str)
    prepped = _SEC_SEP_RE.sub(' || <div class="sec-mark', prepped)
    if "<style" in prepped.lower() or "<script" in prepped.lower():
        prepped = _STYLE_SCRIPT_RE.sub(" ", prepped)
    plain = HTML_TAG_RE.sub(" ", prepped)
    if "&" in plain:
        plain = _html_mod.unescape(plain)
    return WS_RE.sub(" ", plain).strip()


def make_short_gloss(plain: str, headword: str, max_len: int = 120) -> str:
    s = plain
    if headword and s.lower().startswith(headword.lower()):
        s = s[len(headword):].lstrip(" ：:;,-།་")
    s = s.strip()
    if len(s) > max_len:
        s = s[:max_len].rstrip() + "…"
    return s


def clean_stem_candidate(raw: str | None) -> str:
    if not raw:
        return ""
    s = raw.strip(" ,;.)]།་")
    if not s:
        return ""
    if not TIBETAN_RE.search(s):
        if not re.fullmatch(r"[A-Za-z'\-]+", s):
            return ""
        try:
            s = EWTS.toUnicode(s)
        except Exception:
            return ""
    norm = normalize_tibetan(s)
    if not norm or norm.count("\u0F0B") > 1:
        return ""
    return norm


def extract_verb_paradigm(headword_norm: str, plain_text: str, source_title: str) -> dict | None:
    if not TIBETAN_RE.search(headword_norm) or headword_norm.count("\u0F0B") > 1:
        return None

    transitivity = ""
    if RE_TRANS_VI.search(plain_text):
        transitivity = "ཐ་མི་དད་པ་"
    elif RE_TRANS_VT.search(plain_text):
        transitivity = "ཐ་དད་པ་"

    prs = clean_stem_candidate((RE_BO_PRS.search(plain_text) or [None, None])[1])
    pst = clean_stem_candidate(
        (RE_BO_PST.search(plain_text) or RE_ZH_PST.search(plain_text) or RE_EN_PST.search(plain_text) or [None, None])[1]
    )
    fut = clean_stem_candidate(
        (RE_BO_FUT.search(plain_text) or RE_ZH_FUT.search(plain_text) or RE_EN_FUT.search(plain_text) or [None, None])[1]
    )
    imp = clean_stem_candidate(
        (RE_BO_IMP.search(plain_text) or RE_ZH_IMP.search(plain_text) or RE_EN_IMP.search(plain_text) or [None, None])[1]
    )

    if not (pst or fut or imp or transitivity in ("ཐ་དད་པ་", "ཐ་མི་དད་པ་")):
        return None

    return {
        "lemma": prs or headword_norm,
        "present": prs or headword_norm,
        "past": pst,
        "future": fut,
        "imperative": imp,
        "transitivity": transitivity or "unknown",
        "gloss": make_short_gloss(plain_text, headword_norm, 90),
        "source": source_title,
    }


def init_shard_db(db_path: Path) -> sqlite3.Connection:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = OFF;
        PRAGMA temp_store = MEMORY;
        PRAGMA cache_size = -64000;

        CREATE TABLE dicts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            file TEXT NOT NULL,
            title TEXT NOT NULL,
            shard TEXT NOT NULL,
            category TEXT NOT NULL,
            priority INTEGER NOT NULL,
            index_fts INTEGER NOT NULL DEFAULT 1,
            entry_count INTEGER DEFAULT 0
        );

        CREATE TABLE entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            dict_id INTEGER NOT NULL,
            headword_norm TEXT NOT NULL,
            headword_ascii TEXT NOT NULL DEFAULT '',
            headword_raw TEXT NOT NULL,
            headword_wylie TEXT NOT NULL DEFAULT '',
            short_gloss TEXT NOT NULL DEFAULT '',
            plain_text TEXT NOT NULL,
            raw_html TEXT NOT NULL,
            FOREIGN KEY (dict_id) REFERENCES dicts(id)
        );

        CREATE INDEX idx_entries_headword ON entries(headword_norm);
        CREATE INDEX idx_entries_ascii ON entries(headword_ascii);
        CREATE INDEX idx_entries_dict_hw ON entries(dict_id, headword_norm);

        CREATE VIRTUAL TABLE entries_fts USING fts5(
            headword_norm,
            headword_ascii,
            plain_text,
            content='entries',
            content_rowid='id',
            tokenize='unicode61'
        );
        """
    )
    return conn


def init_verb_db(db_path: Path) -> sqlite3.Connection:
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(str(db_path))
    conn.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = OFF;

        CREATE TABLE verb_paradigms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lemma TEXT NOT NULL,
            present TEXT NOT NULL,
            past TEXT NOT NULL DEFAULT '',
            future TEXT NOT NULL DEFAULT '',
            imperative TEXT NOT NULL DEFAULT '',
            transitivity TEXT NOT NULL DEFAULT 'unknown',
            gloss TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL
        );

        CREATE TABLE verb_stems (
            form TEXT NOT NULL,
            tense TEXT NOT NULL,
            paradigm_id INTEGER NOT NULL,
            FOREIGN KEY (paradigm_id) REFERENCES verb_paradigms(id)
        );

        CREATE INDEX idx_verb_stems_form ON verb_stems(form);
        CREATE INDEX idx_verb_paradigms_lemma ON verb_paradigms(lemma);
        """
    )
    return conn


def index_mdx(
    cfg: dict,
    conn: sqlite3.Connection,
    verb_records: dict[tuple[str, str], dict] | None,
) -> int:
    mdx_path = resolve_mdx_path(cfg["file"])
    if not mdx_path:
        print(f"  [SKIP] File not found: {cfg['file']}")
        return 0

    index_fts = 1 if cfg.get("index_fts", True) else 0
    cur = conn.execute(
        "INSERT INTO dicts (file, title, shard, category, priority, index_fts) VALUES (?, ?, ?, ?, ?, ?)",
        (cfg["file"], cfg["title"], cfg["shard"], cfg["category"], cfg["priority"], index_fts),
    )
    dict_id = cur.lastrowid

    mdx = MDX(str(mdx_path))

    direct_map: dict[str, str] = {}
    raw_pairs: list[tuple[str, str]] = []
    links: list[tuple[str, str]] = []

    expand_links = bool(cfg.get("expand_links", True))
    require_html_any = [str(x) for x in (cfg.get("require_html_any") or []) if x]

    for k_bytes, v_bytes in mdx.items():
        key = decode_bytes(k_bytes).strip()
        val = decode_bytes(v_bytes).strip()
        if not key or key.startswith("##") or key.startswith("0000"):
            continue
        if val.startswith("@@@LINK="):
            if expand_links:
                links.append((key, val[len("@@@LINK="):].strip()))
        else:
            if require_html_any and not any(tok in val for tok in require_html_any):
                continue
            raw_pairs.append((key, val))
            if expand_links and key not in direct_map:
                direct_map[key] = val

    if expand_links:
        for src_key, target_key in links:
            resolved = direct_map.get(target_key)
            if resolved:
                raw_pairs.append((src_key, resolved))

    convert_s2t = bool(cfg.get("convert_to_hant", False))
    harvest_verbs = bool(cfg.get("harvest_verbs", False)) and verb_records is not None
    cross_index_bo = bool(cfg.get("cross_index_tibetan", False))

    batch: list[tuple] = []
    inserted = 0

    for key, raw_html in raw_pairs:
        if convert_s2t:
            raw_html = CC_S2T.convert(raw_html)

        plain = html_to_plain(raw_html)
        if not plain:
            continue

        norm, folded, wylie = normalize_headword(key)
        if not norm:
            continue

        short = make_short_gloss(plain, norm)
        batch.append((dict_id, norm, folded, key, wylie, short, plain, raw_html))
        inserted += 1

        # Cross-index Tibetan terms inside Mahavyutpatti / Pentaglot entries
        if cross_index_bo and not TIBETAN_RE.search(norm):
            seen_bo: set[str] = set()
            for span in TIBETAN_SPAN_RE.findall(plain):
                bo_norm = normalize_tibetan(span)
                if bo_norm and len(bo_norm) >= 2 and bo_norm not in seen_bo:
                    seen_bo.add(bo_norm)
                    try:
                        bo_wylie = EWTS.toWylie(bo_norm).strip()
                    except Exception:
                        bo_wylie = ""
                    batch.append((dict_id, bo_norm, bo_wylie.lower(), key, bo_wylie, short, plain, raw_html))
                    inserted += 1

        if harvest_verbs and verb_records is not None:
            v = extract_verb_paradigm(norm, plain, cfg["title"])
            if v:
                vkey = (v["lemma"], v["source"])
                prev = verb_records.get(vkey)
                if not prev or sum(bool(v[f]) for f in ("past", "future", "imperative")) > sum(
                    bool(prev[f]) for f in ("past", "future", "imperative")
                ):
                    verb_records[vkey] = v

        if len(batch) >= 5000:
            conn.executemany(
                """
                INSERT INTO entries
                (dict_id, headword_norm, headword_ascii, headword_raw, headword_wylie, short_gloss, plain_text, raw_html)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                batch,
            )
            batch.clear()

    if batch:
        conn.executemany(
            """
            INSERT INTO entries
            (dict_id, headword_norm, headword_ascii, headword_raw, headword_wylie, short_gloss, plain_text, raw_html)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            batch,
        )
        batch.clear()

    conn.execute("UPDATE dicts SET entry_count = ? WHERE id = ?", (inserted, dict_id))
    conn.commit()
    return inserted


def populate_fts(conn: sqlite3.Connection) -> None:
    """Populate FTS5 only for dictionaries with index_fts = 1."""
    conn.execute(
        """
        INSERT INTO entries_fts(rowid, headword_norm, headword_ascii, plain_text)
        SELECT e.id, e.headword_norm, e.headword_ascii, e.plain_text
        FROM entries e
        JOIN dicts d ON d.id = e.dict_id
        WHERE d.index_fts = 1
        """
    )
    conn.commit()


def save_verbs(verb_records: dict[tuple[str, str], dict]) -> int:
    vconn = init_verb_db(VERB_DB_PATH)
    for rec in verb_records.values():
        cur = vconn.execute(
            """
            INSERT INTO verb_paradigms
            (lemma, present, past, future, imperative, transitivity, gloss, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rec["lemma"],
                rec["present"],
                rec["past"],
                rec["future"],
                rec["imperative"],
                rec["transitivity"],
                rec["gloss"],
                rec["source"],
            ),
        )
        pid = cur.lastrowid
        for tense, form in (
            ("PRS", rec["present"]),
            ("PST", rec["past"]),
            ("FUT", rec["future"]),
            ("IMP", rec["imperative"]),
        ):
            if form:
                vconn.execute(
                    "INSERT INTO verb_stems (form, tense, paradigm_id) VALUES (?, ?, ?)",
                    (form, tense, pid),
                )
    vconn.commit()
    vconn.close()
    return len(verb_records)


def build_shard(shard_name: str, items: list[dict]) -> None:
    db_path = ROOT_DIR / "data" / f"dicts_{shard_name}.sqlite"
    print(f"\n=== Building shard: {shard_name} -> {db_path.name} ({len(items)} dicts) ===")
    t0 = time.time()
    conn = init_shard_db(db_path)
    verb_records: dict[tuple[str, str], dict] | None = {} if shard_name == "tibetan" else None
    total = 0

    for idx, cfg in enumerate(items, start=1):
        ts = time.time()
        print(f"  [{idx}/{len(items)}] {cfg['title']} ({cfg['file']}) ...", flush=True)
        n = index_mdx(cfg, conn, verb_records)
        total += n
        print(f"      -> {n:,} entries ({time.time() - ts:.1f}s)", flush=True)

    print("  Building FTS5 index ...", flush=True)
    ts = time.time()
    populate_fts(conn)
    print(f"      -> FTS5 done ({time.time() - ts:.1f}s)")

    if shard_name == "tibetan" and verb_records is not None:
        vcount = save_verbs(verb_records)
        print(f"  Harvested {vcount:,} Tibetan verb paradigms -> {VERB_DB_PATH.name}")

    # Quick smoke test per shard
    probes = {
        "tibetan": ("བྱང་ཆུབ་སེམས་དཔའ", "སྒྲུབ", "བསྒྲུབས"),
        "buddhist_ref": ("བྱང་ཆུབ་སེམས་དཔའ", "阿賴耶識"),
        "sanskrit": ("abhisamaya", "bodhisattva"),
        "pali": ("dhamma", "nibbana"),
    }.get(shard_name, ())

    for p in probes:
        rows = conn.execute(
            """
            SELECT d.title, e.short_gloss
            FROM entries e JOIN dicts d ON d.id = e.dict_id
            WHERE e.headword_norm = ? OR e.headword_ascii = ?
            ORDER BY d.priority ASC
            LIMIT 3
            """,
            (p, ascii_fold(p)),
        ).fetchall()
        print(f"  [Test '{p}'] -> {len(rows)} shown:")
        for title, gloss in rows:
            print(f"      - [{title}] {gloss}")

    if shard_name == "tibetan":
        vconn = sqlite3.connect(str(VERB_DB_PATH))
        vrows = vconn.execute(
            """
            SELECT vp.present, vp.past, vp.future, vp.imperative, vp.transitivity, vp.source
            FROM verb_stems vs JOIN verb_paradigms vp ON vp.id = vs.paradigm_id
            WHERE vs.form IN ('སྒྲུབ', 'བསྒྲུབས')
            LIMIT 5
            """
        ).fetchall()
        print(f"  [Verb test 'སྒྲུབ / བསྒྲུབས'] -> {len(vrows)} shown:")
        for r in vrows:
            print(f"      - PRS={r[0]} | PST={r[1]} | FUT={r[2]} | IMP={r[3]} | {r[4]} ({r[5]})")
        vconn.close()

    conn.close()
    mb = db_path.stat().st_size / (1024 * 1024)
    print(f"=== Shard '{shard_name}' finished: {total:,} entries | {mb:.1f} MB | {time.time() - t0:.1f}s ===")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build modular SQLite shards from data/mdx_manifest.json")
    parser.add_argument(
        "--shard",
        nargs="+",
        choices=["tibetan", "buddhist_ref", "sanskrit", "pali"],
        help="Which shard(s) to build",
    )
    parser.add_argument("--all", action="store_true", help="Build all enabled shards")
    args = parser.parse_args()

    if not MANIFEST_PATH.exists():
        print(f"Manifest not found: {MANIFEST_PATH}")
        sys.exit(1)

    manifest = [m for m in json.loads(MANIFEST_PATH.read_text(encoding="utf-8")) if m.get("enabled", True)]
    selected = ["tibetan", "buddhist_ref", "sanskrit", "pali"] if args.all else (args.shard or ["tibetan", "buddhist_ref"])

    for shard_name in selected:
        items = [m for m in manifest if m.get("shard") == shard_name]
        if items:
            build_shard(shard_name, items)


if __name__ == "__main__":
    main()