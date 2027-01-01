#!/usr/bin/env python3
"""
File 6 (POS-Aware): Unified Zero-Token Local Lookup Engine
- Supports prefer_verb=True so Classical Tibetan verb stems (like སྟོན) prioritize
  〔動〕 / ཐ་དད་པ / ་པ verb entries & English 'to ...' senses over rare bare-stem nouns ('autumn').
"""

from __future__ import annotations

import re
import sqlite3
import zlib
import unicodedata
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"

TIBETAN_DB = DATA_DIR / "dicts_tibetan.sqlite"
BUDDHIST_REF_DB = DATA_DIR / "dicts_buddhist_ref.sqlite"
SANSKRIT_DB = DATA_DIR / "dicts_sanskrit.sqlite"
PALI_DB = DATA_DIR / "dicts_pali.sqlite"
VERB_DB = DATA_DIR / "verb_stems.sqlite"
VERIFIED_DB = DATA_DIR / "verified_corpus.sqlite"

RE_MAHAVYUT_ZH = re.compile(r"【漢】([^\s【】()（）]+)")
RE_MAHAVYUT_SA = re.compile(r"【梵】([A-Za-zāīūṛṝḷḹēōṃḥṅñṭḍṇśṣ\-]+)")
RE_FIRST_ZH_TERM = re.compile(r"[\u4E00-\u9FFF]{2,8}")

RE_ZH_VERB_ENTRY = re.compile(r"〔動〕|\[動\]|（動）|ཐ་དད་པ|ཐ་མི་དད་པ|བྱེད་འབྲེལ|བྱེད་མེད")
RE_ZH_NOUN_ONLY = re.compile(r"^\s*[\u0F00-\u0FFF\s]*(?:〔名〕|\[名\]|（名）)")
RE_EN_VERB_ENTRY = re.compile(r"\b(?:to\s+[a-z]{2,}|v\.?t\.?|v\.?i\.?|pf\.|ft\.|imp\.)\b", re.I)
RE_EN_TO_CLAUSE = re.compile(r"\bto\s+[a-z][a-z\s\-/,]{2,36}", re.I)


def ascii_fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    folded = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return folded.lower().strip(" _-")


def norm_bo(text: str) -> str:
    s = unicodedata.normalize("NFC", text).replace("\u0F0C", "\u0F0B")
    s = s.strip(" \t\r\n\u0F0B\u0F0D\u0F0E\u0F11\u0F14")
    return re.sub(r"\u0F0B+", "\u0F0B", s)


def extract_concise_zh(plain: str, prefer_verb: bool = False) -> str:
    """Pull a crisp Traditional Chinese gloss (skipping cross-ref stubs; prefers 〔動〕 when prefer_verb=True)."""
    mh = RE_MAHAVYUT_ZH.findall(plain)
    if mh and not prefer_verb:
        return "／".join(dict.fromkeys(mh[:2]))

    s = plain
    # If an entry contains both 〔名〕 and 〔動〕 and we want the verb, jump straight to 〔動〕
    if prefer_verb:
        m_v = re.search(r"(?:〔動〕|\[動\]|（動）)", s)
        if m_v:
            s = s[m_v.end():]
        elif RE_ZH_NOUN_ONLY.match(s) and not RE_ZH_VERB_ENTRY.search(s):
            return ""  # Skip pure-noun entry so we fall through to the verb entry (e.g. སྟོན་པ)

    s = re.sub(r"^[\u0F00-\u0FFF\s\d①-⑩❶-❿１-９\.、：:]+", "", s)
    s = re.sub(r"[〔\[（(][^〕\]）)]{1,24}[〕\]）)]", "", s)
    s = re.sub(r"^[\u0F00-\u0FFF\s]+", "", s)  # strip any remaining Tibetan stems listed after (ཐ་དད་པ་)
    s = s.strip(" 。，；：:;1234567890①②③❶❷❸１２３.、")
    if re.match(r"^為[\s\u0F00-\u0FFF]+的?(?:過去|未來|現在|命令)", s):
        return ""
    part = re.split(r"[。；;\n]|②|❷|２\.", s)[0].strip()
    return part[:26] + ("…" if len(part) > 26 else "") if part else ""


def extract_concise_en(plain: str, prefer_verb: bool = False) -> str:
    """Pull a crisp English gloss (prefers 'to ...' verb clauses when prefer_verb=True)."""
    s = re.sub(r"\[[^\]]*\]", "", plain)
    s = re.sub(r"[\u0F00-\u0FFF]+", " ", s)
    s = re.sub(
        r"\b(?:pf\.|p\.|ft\.|f\.|imp\.|v\.t\.|v\.i\.|vt|vi|Syn\.?)\s*(?:of\b)?[^,;.]*",
        "",
        s,
        flags=re.I,
    )
    if prefer_verb:
        m = RE_EN_TO_CLAUSE.search(s)
        if m:
            hit = m.group(0).strip(" ;:,.-")
            return hit[:30] + ("…" if len(hit) > 30 else "")

    s = re.sub(r"^\s*[\d\)\.\-\s:;]+", "", s)
    parts = [p.strip(" ;:,.") for p in re.split(r"[;\n]|(?:\b2\))", s) if p.strip(" ;:,.")]
    if not parts:
        return ""
    first = parts[0]
    return first[:30] + ("…" if len(first) > 30 else "")



def _zlib_row_factory(cursor, row):
    return tuple(
        zlib.decompress(v).decode("utf-8", errors="replace")
        if isinstance(v, (bytes, bytearray, memoryview))
        else v
        for v in row
    )


class _PooledConn:
    """Keep read-only SQLite connections pooled with mmap_size even when callers call .close()."""
    __slots__ = ("_conn",)

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, *args, **kwargs):
        return self._conn.execute(*args, **kwargs)

    def cursor(self):
        return self._conn.cursor()

    def close(self) -> None:
        pass


class LocalLookupEngine:
    def __init__(self) -> None:
        self._ro_pool: dict[str, _PooledConn] = {}
        self._verified_cache: dict[str, dict | None] = {}
        self._verb_cache: dict[str, dict | None] = {}
        self._tib_cache: dict[tuple, dict] = {}
        self._init_verified_db()

    def _init_verified_db(self) -> None:
        conn = sqlite3.connect(str(VERIFIED_DB))
        conn.executescript(
            """
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS verified_terms (
                term_norm TEXT PRIMARY KEY,
                gloss_zh TEXT NOT NULL DEFAULT '',
                gloss_en TEXT NOT NULL DEFAULT '',
                case_override TEXT NOT NULL DEFAULT '',
                verb_override TEXT NOT NULL DEFAULT '',
                commentary TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Verified',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS verified_passages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_text TEXT NOT NULL UNIQUE,
                translation_zh TEXT NOT NULL DEFAULT '',
                translation_en TEXT NOT NULL DEFAULT '',
                commentary TEXT NOT NULL DEFAULT '',
                analysis_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'Verified',
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            """
        )
        conn.commit()
        conn.close()

    def _ro_conn(self, path: Path) -> _PooledConn | None:
        if not path.exists():
            return None
        key = str(path)
        pooled = self._ro_pool.get(key)
        if pooled is not None:
            return pooled
        conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = _zlib_row_factory
        for pragma in (
            "PRAGMA mmap_size = 268435456",
            "PRAGMA cache_size = -32000",
            "PRAGMA temp_store = MEMORY",
        ):
            try:
                conn.execute(pragma)
            except Exception:
                pass
        pooled = _PooledConn(conn)
        self._ro_pool[key] = pooled
        return pooled

    # --- 1. Verified User Memory ---
    def get_verified_term(self, term_norm: str) -> dict | None:
        if term_norm in self._verified_cache:
            val = self._verified_cache[term_norm]
            return dict(val) if val is not None else None
        conn = sqlite3.connect(str(VERIFIED_DB))
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM verified_terms WHERE term_norm = ?", (term_norm,)).fetchone()
        conn.close()
        res = dict(row) if row else None
        self._verified_cache[term_norm] = res
        return dict(res) if res is not None else None

    def save_verified_term(
        self,
        term_norm: str,
        gloss_zh: str = "",
        gloss_en: str = "",
        case_override: str = "",
        verb_override: str = "",
        commentary: str = "",
    ) -> dict:
        conn = sqlite3.connect(str(VERIFIED_DB))
        conn.execute(
            """
            INSERT INTO verified_terms
            (term_norm, gloss_zh, gloss_en, case_override, verb_override, commentary, status, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'Verified', CURRENT_TIMESTAMP)
            ON CONFLICT(term_norm) DO UPDATE SET
                gloss_zh = excluded.gloss_zh,
                gloss_en = excluded.gloss_en,
                case_override = excluded.case_override,
                verb_override = excluded.verb_override,
                commentary = excluded.commentary,
                status = 'Verified',
                updated_at = CURRENT_TIMESTAMP
            """,
            (term_norm, gloss_zh, gloss_en, case_override, verb_override, commentary),
        )
        conn.commit()
        conn.close()
        self._verified_cache.pop(term_norm, None)
        self._tib_cache.clear()
        return self.get_verified_term(term_norm) or {}

    # --- 2. 4-Stem Tibetan Verb Lookup ---
    def lookup_verb(self, form: str) -> dict | None:
        key = norm_bo(form)
        if key in self._verb_cache:
            val = self._verb_cache[key]
            return dict(val) if val is not None else None
        res = self._lookup_verb_uncached(form)
        if len(self._verb_cache) > 4096:
            self._verb_cache.clear()
        self._verb_cache[key] = res
        return dict(res) if res is not None else None

    def _lookup_verb_uncached(self, form: str) -> dict | None:
        form = norm_bo(form)
        conn = self._ro_conn(VERB_DB)
        if not conn or not form:
            return None
        rows = conn.execute(
            """
            SELECT vs.tense, vp.lemma, vp.present, vp.past, vp.future, vp.imperative,
                   vp.transitivity, vp.gloss, vp.source
            FROM verb_stems vs
            JOIN verb_paradigms vp ON vp.id = vs.paradigm_id
            WHERE vs.form = ?
            ORDER BY
                CASE
                    WHEN vp.source LIKE 'TVD:TDC%' THEN 1
                    WHEN vp.source LIKE 'TVD:%' THEN 2
                    WHEN vp.source = 'Rangjung Yeshe' THEN 3
                    ELSE 4
                END,
                (CASE WHEN vp.present != '' THEN 1 ELSE 0 END +
                 CASE WHEN vp.past != '' THEN 1 ELSE 0 END +
                 CASE WHEN vp.future != '' THEN 1 ELSE 0 END +
                 CASE WHEN vp.imperative != '' THEN 1 ELSE 0 END) DESC
            LIMIT 8
            """,
            (form,),
        ).fetchall()
        conn.close()
        if not rows:
            return None

        primary = rows[0]
        matched_tenses = list(dict.fromkeys(r[0] for r in rows if r[1] == primary[1] or r[8].startswith("TVD")))
        transitivity = next((r[6] for r in rows if r[6] != "unknown"), primary[6])

        return {
            "form": form,
            "matched_tenses": matched_tenses or [primary[0]],
            "primary_tense": primary[0],
            "lemma": primary[1],
            "present": primary[2],
            "past": primary[3],
            "future": primary[4],
            "imperative": primary[5],
            "transitivity": transitivity,
            "source": primary[8],
            "alternates": [
                {
                    "tense": r[0], "prs": r[2], "pst": r[3], "fut": r[4], "imp": r[5],
                    "transitivity": r[6], "source": r[8],
                }
                for r in rows[1:4]
            ],
        }

    # --- 3. Multi-Dictionary Tibetan Lookup + POS-Aware Verb Prioritization ---
    def lookup_tibetan(self, *args, **kwargs) -> dict:
        ck = (args, tuple(sorted(kwargs.items())))
        cached = self._tib_cache.get(ck)
        if cached is not None:
            return dict(cached)
        res = self._lookup_tibetan_uncached(*args, **kwargs)
        if len(self._tib_cache) > 4096:
            self._tib_cache.clear()
        self._tib_cache[ck] = res
        return dict(res)

    def _lookup_tibetan_uncached(
        self,
        stem: str,
        verb_lemma: str = "",
        prefer_verb: bool = False,
        include_cross_refs: bool = True,
        _allow_subword: bool = True,
    ) -> dict:
        stem = norm_bo(stem)
        verified = self.get_verified_term(stem)

        candidates: list[str] = []
        bases = [norm_bo(verb_lemma), stem] if (prefer_verb and verb_lemma and norm_bo(verb_lemma) != stem) else [stem]
        if verb_lemma and norm_bo(verb_lemma) not in bases:
            bases.append(norm_bo(verb_lemma))

        for base in bases:
            order = (f"{base}་པ", f"{base}་བ", base) if prefer_verb else (base, f"{base}་པ", f"{base}་བ")
            for variant in order:
                if variant and variant not in candidates:
                    candidates.append(variant)

        grouped: dict[str, list[dict]] = {
            "zh": [],
            "en": [],
            "bo_commentary": [],
            "multilingual": [],
            "zh_commentary": [],
            "sa_ref": [],
        }
        seen_sig: set[tuple[str, str]] = set()
        placeholders = ",".join("?" for _ in candidates)

        for db_path in (TIBETAN_DB, BUDDHIST_REF_DB):
            conn = self._ro_conn(db_path)
            if not conn:
                continue
            rows = conn.execute(
                f"""
                SELECT d.title, d.category, d.priority, e.headword_norm, e.short_gloss, e.plain_text, e.raw_html
                FROM entries e
                JOIN dicts d ON d.id = e.dict_id
                WHERE e.headword_norm IN ({placeholders})
                ORDER BY d.priority ASC
                LIMIT 80
                """,
                candidates,
            ).fetchall()
            conn.close()

            for title, category, priority, hw, short_gloss, plain, raw_html in rows:
                sig = (title, plain[:140])
                if sig in seen_sig:
                    continue
                seen_sig.add(sig)
                bucket = category if category in grouped else "multilingual"
                grouped[bucket].append(
                    {
                        "dict": title,
                        "category": category,
                        "priority": priority,
                        "headword": hw,
                        "short_gloss": short_gloss,
                        "plain_text": plain,
                        "raw_html": raw_html,
                    }
                )

        # Re-rank zh / en entries when prefer_verb=True so verb meanings beat noun homographs (e.g. སྟོན)
        if prefer_verb:
            lemma_forms = {f"{b}་པ" for b in bases} | {f"{b}་བ" for b in bases}

            def zh_verb_rank(item: dict) -> tuple:
                txt = item["plain_text"]
                has_v = bool(RE_ZH_VERB_ENTRY.search(txt))
                is_nom_hw = item["headword"] in lemma_forms
                is_pure_noun = bool(RE_ZH_NOUN_ONLY.match(txt)) and not has_v
                return (0 if has_v else (2 if is_pure_noun else 1), 0 if is_nom_hw else 1, item["priority"])

            def en_verb_rank(item: dict) -> tuple:
                txt = item["plain_text"]
                has_v = bool(RE_EN_VERB_ENTRY.search(txt))
                has_to = bool(RE_EN_TO_CLAUSE.search(txt))
                return (0 if has_to else (1 if has_v else 2), item["priority"])

            grouped["zh"].sort(key=zh_verb_rank)
            grouped["en"].sort(key=en_verb_rank)
        else:
            # Noun mode: exact headword match first, then dictionary priority
            for b in ("zh", "en", "bo_commentary"):
                grouped[b].sort(key=lambda it: (0 if it["headword"] == stem else 1, it["priority"]))

        # Auto cross-link: Chinese Buddhist terms -> 佛光大辭典 / 法相辭典 / 阿毗達磨
        zh_terms_to_link: list[str] = []
        sa_terms_to_link: list[str] = []

        for item in grouped["multilingual"]:
            zh_terms_to_link.extend(RE_MAHAVYUT_ZH.findall(item["plain_text"]))
            sa_terms_to_link.extend(RE_MAHAVYUT_SA.findall(item["plain_text"]))

        if not zh_terms_to_link:
            for item in grouped["zh"]:
                c_zh = extract_concise_zh(item["plain_text"], prefer_verb=prefer_verb)
                if c_zh:
                    zh_terms_to_link.extend(RE_FIRST_ZH_TERM.findall(c_zh))
                    break

        if include_cross_refs and zh_terms_to_link:
            zh_unique = list(dict.fromkeys(t for t in zh_terms_to_link if 2 <= len(t) <= 8))[:4]
            conn = self._ro_conn(BUDDHIST_REF_DB)
            if conn and zh_unique:
                ph = ",".join("?" for _ in zh_unique)
                crows = conn.execute(
                    f"""
                    SELECT d.title, d.category, e.headword_norm, e.short_gloss, e.plain_text, e.raw_html
                    FROM entries e JOIN dicts d ON d.id = e.dict_id
                    WHERE d.category = 'zh_commentary' AND e.headword_norm IN ({ph})
                    ORDER BY d.priority ASC
                    LIMIT 8
                    """,
                    zh_unique,
                ).fetchall()
                conn.close()
                for title, cat, hw, short, plain, html in crows:
                    sig = (title, plain[:140])
                    if sig not in seen_sig:
                        seen_sig.add(sig)
                        grouped["zh_commentary"].append(
                            {
                                "dict": title,
                                "category": cat,
                                "headword": hw,
                                "short_gloss": short,
                                "plain_text": plain,
                                "raw_html": html,
                            }
                        )

        if include_cross_refs and sa_terms_to_link:
            sa_unique = list(dict.fromkeys(ascii_fold(t) for t in sa_terms_to_link if len(t) >= 3))[:3]
            conn = self._ro_conn(SANSKRIT_DB)
            if conn and sa_unique:
                ph = ",".join("?" for _ in sa_unique)
                srows = conn.execute(
                    f"""
                    SELECT d.title, d.category, e.headword_raw, e.short_gloss, e.plain_text, e.raw_html
                    FROM entries e JOIN dicts d ON d.id = e.dict_id
                    WHERE e.headword_ascii IN ({ph}) AND d.category != 'sa_inflection'
                    ORDER BY d.priority ASC
                    LIMIT 6
                    """,
                    sa_unique,
                ).fetchall()
                conn.close()
                for title, cat, hw, short, plain, html in srows:
                    sig = (title, plain[:140])
                    if sig not in seen_sig:
                        seen_sig.add(sig)
                        grouped["sa_ref"].append(
                            {
                                "dict": title,
                                "category": cat,
                                "headword": hw,
                                "short_gloss": short,
                                "plain_text": plain,
                                "raw_html": html,
                            }
                        )

        # Pick best concise Traditional Chinese gloss
        best_zh = ""
        if verified and verified.get("gloss_zh"):
            best_zh = verified["gloss_zh"]
        else:
            for item in grouped["zh"] + grouped["multilingual"]:
                best_zh = extract_concise_zh(item["plain_text"], prefer_verb=prefer_verb)
                if best_zh:
                    break
            # Fallback without prefer_verb if no explicit 〔動〕 sense existed
            if not best_zh and prefer_verb:
                for item in grouped["zh"] + grouped["multilingual"]:
                    best_zh = extract_concise_zh(item["plain_text"], prefer_verb=False)
                    if best_zh:
                        break
            # Sub-word fallback for multi-syllable compounds (e.g. སེམས་ཅན་ཐམས་ཅད)
            if not best_zh and _allow_subword and "\u0F0B" in stem:
                syls = stem.split("\u0F0B")
                if len(syls) >= 4:
                    left = self.lookup_tibetan(
                        "\u0F0B".join(syls[:2]), include_cross_refs=False, _allow_subword=False
                    )["best_zh"]
                    right = self.lookup_tibetan(
                        "\u0F0B".join(syls[2:]), include_cross_refs=False, _allow_subword=False
                    )["best_zh"]
                    if left or right:
                        best_zh = "・".join(x for x in (left, right) if x)

        # Pick best concise English gloss
        best_en = ""
        if verified and verified.get("gloss_en"):
            best_en = verified["gloss_en"]
        else:
            for item in grouped["en"]:
                best_en = extract_concise_en(item["plain_text"], prefer_verb=prefer_verb)
                if best_en:
                    break

        total_hits = sum(len(v) for v in grouped.values())
        return {
            "stem": stem,
            "verified": verified,
            "best_zh": best_zh,
            "best_en": best_en,
            "has_reference": bool(verified or total_hits > 0),
            "hit_count": total_hits,
            "entries": grouped,
        }

    # --- 4. Sanskrit / Pali Lookup ---
    def lookup_indic(self, word: str) -> dict:
        folded = ascii_fold(word)
        results: list[dict] = []
        seen: set[tuple[str, str]] = set()
        for db_path in (SANSKRIT_DB, PALI_DB, BUDDHIST_REF_DB):
            conn = self._ro_conn(db_path)
            if not conn:
                continue
            rows = conn.execute(
                """
                SELECT d.title, d.category, e.headword_raw, e.short_gloss, e.plain_text, e.raw_html
                FROM entries e JOIN dicts d ON d.id = e.dict_id
                WHERE e.headword_norm = ? OR e.headword_ascii = ?
                ORDER BY d.priority ASC
                LIMIT 20
                """,
                (word.lower(), folded),
            ).fetchall()
            conn.close()
            for title, cat, hw, short, plain, html in rows:
                sig = (title, plain[:140])
                if sig not in seen:
                    seen.add(sig)
                    results.append(
                        {
                            "dict": title,
                            "category": cat,
                            "headword": hw,
                            "short_gloss": short,
                            "plain_text": plain,
                            "raw_html": html,
                        }
                    )
        return {
            "query": word,
            "has_reference": len(results) > 0,
            "hit_count": len(results),
            "entries": results,
        }

    # --- 5. Global Cmd/Ctrl+K Search ---
    def global_search(self, query: str, limit: int = 25) -> list[dict]:
        q = query.strip()
        if not q:
            return []
        hits: list[dict] = []
        seen: set[tuple[str, str]] = set()
        fts_q = '"' + q.replace('"', '""') + '"'

        for db_path in (TIBETAN_DB, BUDDHIST_REF_DB, SANSKRIT_DB, PALI_DB):
            conn = self._ro_conn(db_path)
            if not conn:
                continue
            try:
                rows = conn.execute(
                    """
                    SELECT d.title, d.category, e.headword_raw, e.headword_norm, e.short_gloss, e.plain_text
                    FROM entries_fts f
                    JOIN entries e ON e.id = f.rowid
                    JOIN dicts d ON d.id = e.dict_id
                    WHERE entries_fts MATCH ?
                    ORDER BY d.priority ASC
                    LIMIT ?
                    """,
                    (fts_q, limit),
                ).fetchall()
            except Exception:
                rows = []
            conn.close()
            for title, cat, hw_raw, hw_norm, short, plain in rows:
                sig = (title, hw_norm)
                if sig not in seen:
                    seen.add(sig)
                    hits.append(
                        {
                            "dict": title,
                            "category": cat,
                            "headword": hw_raw,
                            "norm": hw_norm,
                            "short_gloss": short,
                            "plain_text": plain or short,
                        }
                    )
        return hits[:limit]


if __name__ == "__main__":
    eng = LocalLookupEngine()
    r_verb = eng.lookup_tibetan("སྟོན", verb_lemma="སྟོན", prefer_verb=True)
    r_noun = eng.lookup_tibetan("སྟོན", prefer_verb=False)
    print(f"[སྟོན as VERB] best_zh={r_verb['best_zh']} | best_en={r_verb['best_en']}")
    print(f"[སྟོན as NOUN] best_zh={r_noun['best_zh']} | best_en={r_noun['best_en']}")