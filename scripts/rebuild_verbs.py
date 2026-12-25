#!/usr/bin/env python3
"""
Rebuild data/verb_stems.sqlite by combining:
  1. data/tvd_db.csv (public-domain Tibetan Verbs Database: 4-stem paradigms from TDC/GT/PH/KN)
  2. Transitivity (ཐ་དད་པ་ / ཐ་མི་དད་པ་) & stem tags from your local dicts_tibetan.sqlite
  3. Tibetan-script-only stem tags from Rangjung Yeshe (no English->Wylie false hits)
"""

from __future__ import annotations

import csv
import re
import sqlite3
import time
import unicodedata
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT_DIR = Path(__file__).resolve().parent.parent
TIBETAN_DB_PATH = ROOT_DIR / "data" / "dicts_tibetan.sqlite"
TVD_CSV_PATH = ROOT_DIR / "data" / "tvd_db.csv"
VERB_DB_PATH = ROOT_DIR / "data" / "verb_stems.sqlite"

TIBETAN_RE = re.compile(r"[\u0F40-\u0FBC]")
TIB_PAREN_RE = re.compile(r"༼[^༽]*༽|\([^)]*\)")

BAD_STEMS = {
    "པ", "བ", "པོ", "བོ", "མ", "མོ", "ན", "ལ", "སུ", "རུ", "དུ", "ཏུ", "ར", "ས",
    "གི", "ཀྱི", "གྱི", "འི", "ཡི", "གིས", "ཀྱིས", "གྱིས", "འིས", "ཡིས",
    "ནས", "ལས", "སྟེ", "ཏེ", "དེ", "ཀྱང", "ཡང", "འང", "ནི", "དང", "ཅེས", "ཞེས",
}

RE_MONLAM_TAG = re.compile(
    r"[（(]\s*(བྱེད་འབྲེལ་ལས་ཚིག|བྱེད་མེད་ལས་ཚིག|ལས་ཚིག)[^）)]{0,15}?"
    r"(ད་ལྟ་བ|འདས་པ|མ་འོངས་པ|སྐུལ་ཚིག)\s*[）)]"
)
# Strictly Tibetan Unicode stems only (fixes 'p. of' -> ཨོཕ༹ bug)
RE_RY_PST = re.compile(r"\b(?:pf\.|p\.)\s+([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_RY_FUT = re.compile(r"\b(?:ft\.|fut\.|f\.)\s+([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_RY_IMP = re.compile(r"\b(?:imp\.)\s+([\u0F40-\u0FBC\u0F0B]{1,18})")
RE_VT = re.compile(r"ཐ་དད་པ|བྱེད་འབྲེལ་ལས་ཚིག|\bv\.?t\.?\b|tha dad pa", re.IGNORECASE)
RE_VI = re.compile(r"ཐ་མི་དད་པ|བྱེད་མེད་ལས་ཚིག|\bv\.?i\.?\b|tha mi dad pa", re.IGNORECASE)

TENSE_MAP = {"ད་ལྟ་བ": "PRS", "འདས་པ": "PST", "མ་འོངས་པ": "FUT", "སྐུལ་ཚིག": "IMP"}


def norm_bo(s: str) -> str:
    s = unicodedata.normalize("NFC", s).replace("\u0F0C", "\u0F0B")
    s = s.strip(" \t\r\n,;.)]།༎་-")
    s = re.sub(r"\u0F0B+", "\u0F0B", s)
    return s


def parse_tvd_cell(cell: str) -> list[str]:
    """Parse a TVD CSV cell (strips ༼ད༽ / alternates) -> list of clean stems."""
    if not cell:
        return []
    cleaned = TIB_PAREN_RE.sub("", cell)
    out: list[str] = []
    for part in re.split(r"[/,、;\s]+", cleaned):
        s = norm_bo(part)
        if s and TIBETAN_RE.search(s) and "\u0F0B" not in s and s not in BAD_STEMS:
            if s not in out:
                out.append(s)
    return out


def strip_nom(hw: str) -> str:
    parts = hw.split("\u0F0B")
    if len(parts) == 2 and parts[1] in ("པ", "བ"):
        return parts[0]
    return parts[0] if len(parts) == 1 else ""


def init_verb_db(path: Path) -> sqlite3.Connection:
    if path.exists():
        path.unlink()
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        PRAGMA journal_mode = WAL;
        PRAGMA synchronous = OFF;

        CREATE TABLE verb_paradigms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lemma TEXT NOT NULL,
            present TEXT NOT NULL DEFAULT '',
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


def main() -> None:
    t0 = time.time()

    # 1. Harvest transitivity + short gloss map from dicts_tibetan.sqlite
    src = sqlite3.connect(f"{Path(TIBETAN_DB_PATH).resolve().as_uri()}?mode=ro", uri=True)
    trans_map: dict[str, str] = {}
    gloss_map: dict[str, str] = {}
    monlam_extra: list[dict] = []
    ry_extra: dict[str, dict] = {}

    rows = src.execute(
        """
        SELECT d.title, e.headword_norm, e.plain_text, e.short_gloss
        FROM entries e JOIN dicts d ON d.id = e.dict_id
        WHERE d.title IN ('藏漢大辭典', 'Monlam 藏文大辭典', 'Rangjung Yeshe', 'Gomde Lharampa 格西辭典')
        ORDER BY d.priority ASC
        """
    ).fetchall()
    src.close()

    for title, hw, plain, short in rows:
        base = strip_nom(hw)
        if not base or base in BAD_STEMS:
            continue
        head = plain[:220]
        if base not in trans_map:
            if RE_VI.search(head):
                trans_map[base] = "ཐ་མི་དད་པ་"
            elif RE_VT.search(head):
                trans_map[base] = "ཐ་དད་པ་"
        if title == "藏漢大辭典" and base not in gloss_map:
            gloss_map[base] = short[:90]

        if title == "Monlam 藏文大辭典":
            m = RE_MONLAM_TAG.search(head[:120])
            if m:
                tr = "ཐ་དད་པ་" if "འབྲེལ" in m.group(1) else ("ཐ་མི་དད་པ་" if "མེད" in m.group(1) else "unknown")
                trans_map.setdefault(base, tr)
                monlam_extra.append(
                    {"form": base, "tense": TENSE_MAP[m.group(2)], "transitivity": tr, "gloss": short[:90]}
                )
        elif title == "Rangjung Yeshe":
            pst = norm_bo((RE_RY_PST.search(head) or [None, ""])[1])
            fut = norm_bo((RE_RY_FUT.search(head) or [None, ""])[1])
            imp = norm_bo((RE_RY_IMP.search(head) or [None, ""])[1])
            pst = pst if pst and "\u0F0B" not in pst and pst not in BAD_STEMS else ""
            fut = fut if fut and "\u0F0B" not in fut and fut not in BAD_STEMS else ""
            imp = imp if imp and "\u0F0B" not in imp and imp not in BAD_STEMS else ""
            if (pst or fut or imp) and base not in ry_extra:
                ry_extra[base] = {
                    "lemma": base, "present": base, "past": pst, "future": fut, "imperative": imp,
                    "transitivity": trans_map.get(base, "unknown"), "gloss": gloss_map.get(base, short[:90]),
                    "source": "Rangjung Yeshe",
                }

    vconn = init_verb_db(VERB_DB_PATH)
    seen_tvd: set[tuple[str, str, str, str]] = set()
    tvd_count = 0

    # 2. Load TVD (tibetan-verbs-database/db.csv) as primary gold 4-stem source
    if TVD_CSV_PATH.exists():
        raw_lines = TVD_CSV_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        delim = "\t" if (raw_lines and "\t" in raw_lines[0]) else (";" if (raw_lines and ";" in raw_lines[0]) else ",")
        reader = csv.reader(raw_lines, delimiter=delim)
        for row in reader:
            if len(row) < 4:
                continue
            prs_list = parse_tvd_cell(row[0])
            pst_list = parse_tvd_cell(row[1])
            fut_list = parse_tvd_cell(row[2])
            imp_list = parse_tvd_cell(row[3])
            if not (prs_list or pst_list or fut_list or imp_list):
                continue

            prs = prs_list[0] if prs_list else ""
            pst = pst_list[0] if pst_list else ""
            fut = fut_list[0] if fut_list else ""
            imp = imp_list[0] if imp_list else ""
            lemma = prs or pst or fut or imp
            sig = (prs, pst, fut, imp)
            if sig in seen_tvd:
                continue
            seen_tvd.add(sig)

            src_tag = row[4].strip() if len(row) > 4 and row[4].strip() else "TVD"
            tr = trans_map.get(lemma) or trans_map.get(pst) or "unknown"
            gloss = gloss_map.get(lemma) or gloss_map.get(pst) or ""

            cur = vconn.execute(
                """
                INSERT INTO verb_paradigms
                (lemma, present, past, future, imperative, transitivity, gloss, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (lemma, prs, pst, fut, imp, tr, gloss, f"TVD:{src_tag}"),
            )
            pid = cur.lastrowid
            for tense, forms in (("PRS", prs_list), ("PST", pst_list), ("FUT", fut_list), ("IMP", imp_list)):
                for f in forms:
                    vconn.execute("INSERT INTO verb_stems (form, tense, paradigm_id) VALUES (?, ?, ?)", (f, tense, pid))
            tvd_count += 1
    else:
        print(f"  [WARN] {TVD_CSV_PATH} not found — using dictionary fallback only.")

    # 3. Add Rangjung Yeshe & Monlam stems as secondary fallback
    for rec in ry_extra.values():
        cur = vconn.execute(
            """
            INSERT INTO verb_paradigms
            (lemma, present, past, future, imperative, transitivity, gloss, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rec["lemma"], rec["present"], rec["past"], rec["future"], rec["imperative"],
             rec["transitivity"], rec["gloss"], rec["source"]),
        )
        pid = cur.lastrowid
        for tense, form in (("PRS", rec["present"]), ("PST", rec["past"]), ("FUT", rec["future"]), ("IMP", rec["imperative"])):
            if form:
                vconn.execute("INSERT INTO verb_stems (form, tense, paradigm_id) VALUES (?, ?, ?)", (form, tense, pid))

    for item in monlam_extra:
        cols = {"PRS": "", "PST": "", "FUT": "", "IMP": ""}
        cols[item["tense"]] = item["form"]
        cur = vconn.execute(
            """
            INSERT INTO verb_paradigms
            (lemma, present, past, future, imperative, transitivity, gloss, source)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (item["form"], cols["PRS"], cols["PST"], cols["FUT"], cols["IMP"],
             item["transitivity"], item["gloss"], "Monlam 藏文大辭典"),
        )
        vconn.execute("INSERT INTO verb_stems (form, tense, paradigm_id) VALUES (?, ?, ?)",
                      (item["form"], item["tense"], cur.lastrowid))

    vconn.commit()
    print(f"Rebuilt {VERB_DB_PATH.name} in {time.time() - t0:.1f}s")
    print(f"  TVD 4-stem paradigms: {tvd_count:,} | RY fallback: {len(ry_extra):,} | Monlam tags: {len(monlam_extra):,}")

    print("\n--- Verb Verification ---")
    for probe in ("སྒྲུབ", "བསྒྲུབས", "བསྒོམས", "བྱས", "གསུངས"):
        vrows = vconn.execute(
            """
            SELECT vs.tense, vp.present, vp.past, vp.future, vp.imperative, vp.transitivity, vp.source
            FROM verb_stems vs JOIN verb_paradigms vp ON vp.id = vs.paradigm_id
            WHERE vs.form = ?
            ORDER BY CASE WHEN vp.source LIKE 'TVD:TDC%' THEN 1 WHEN vp.source LIKE 'TVD:%' THEN 2 ELSE 3 END
            LIMIT 2
            """,
            (probe,),
        ).fetchall()
        print(f"  [{probe}] -> " + " ; ".join(
            f"{r[0]} | PRS={r[1]} PST={r[2]} FUT={r[3]} IMP={r[4]} | {r[5]} ({r[6]})" for r in vrows
        ))
    vconn.close()


if __name__ == "__main__":
    main()