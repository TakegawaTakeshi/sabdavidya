#!/usr/bin/env python3
"""
Śabdavidyā — File 11 (O(1) Optimized): server/indic_splitter.py
Zero-token, dictionary-backed Sanskrit & Pāli Sandhi + Compound (Samāsa) Splitter.
"""

from __future__ import annotations

import marshal
import math
import os
import re
import sqlite3
import unicodedata
import zlib
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"
CACHE_VERSION = 2

VOWELS = set("aāiīuūṛṝḷḹeo")
VOICED_CONSONANTS = set("gghṅjñḍṇdnbmrlvyh")

KNOWN_SHORT_VALID: Set[str] = {
    "a", "ā", "an", "ni", "vi", "su", "sa", "ud", "ut", "up", "ab", "du",
    "niḥ", "nis", "duḥ", "dus", "sam", "saṃ", "pra", "apa", "ava", "anu",
    "upa", "ati", "adhi", "abhi", "pari", "prati", "parā",
    "na", "ca", "vā", "tu", "hi", "no", "nu", "ha", "ma", "mā", "me", "te",
    "sā", "so", "ta", "ya", "ka", "ki", "ko", "yo", "ye", "ti", "pi",
    "iti", "api", "eva", "iva", "iha", "ata", "atha", "yad", "tad", "mad",
    "sat", "sad", "tat", "yat", "cit", "vid", "vāk", "vāc", "dik", "diś",
    "ja", "ga", "da", "pa", "bhū", "dhī", "śrī", "hrī", "go", "bhā", "kha",
    "jña", "stha", "kṛt", "hṛt", "hṛd", "dṛk", "dṛś", "tvak", "tviṣ",
    "tva", "tā", "mat", "vat", "van", "man", "han", "gam", "ram", "dam",
    "yam", "nam", "kam", "tam", "jan", "tan", "san", "yā", "dā", "dhā",
    "sthā", "pā", "jñā", "khyā", "trā", "īś", "ṛc", "ṛṣ", "ap", "as",
}

INFLECTION_DICT_KEYWORDS = ("inflected", "fléchies", "flechies", "myanmar")

PUNCT_STRIP_RE = re.compile(
    r"^[\s।॥|,.;:!?\"'‘’“”()\[\]{}<>—–\-【】（）「」『』]+|[\s।॥|,.;:!?\"'‘’“”()\[\]{}<>—–【】（）「」『』]+$"
)
HOMONYM_SUFFIX_RE = re.compile(r"\s*[0-9¹²³⁴⁵⁶⁷⁸⁹⁰]+$")
NON_IAST_RE = re.compile(r"[\u0900-\u097F\u0F00-\u0FFF\u1000-\u109F\u0E00-\u0E7F\u4E00-\u9FFF]")


def decode_db_text(val: object) -> str:
    """Transparently decode either uncompressed TEXT or zlib-compressed BLOB."""
    if val is None:
        return ""
    if isinstance(val, (bytes, bytearray, memoryview)):
        try:
            return zlib.decompress(val).decode("utf-8", errors="replace")
        except Exception:
            return bytes(val).decode("utf-8", errors="replace")
    return str(val)


def tune_readonly_sqlite(conn: sqlite3.Connection) -> None:
    """Enable OS mmap + 32 MB page cache for near-O(1) SQLite B-tree reads."""
    for pragma in (
        "PRAGMA mmap_size = 268435456",
        "PRAGMA cache_size = -32000",
        "PRAGMA temp_store = MEMORY",
    ):
        try:
            conn.execute(pragma)
        except Exception:
            pass


def norm_iast(text: str) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFC", text).strip().lower()
    s = s.replace("ṁ", "ṃ").replace("ŋ", "ṅ").replace("’", "'").replace("ʼ", "'")
    s = PUNCT_STRIP_RE.sub("", s)
    s = HOMONYM_SUFFIX_RE.sub("", s).strip()
    return s


def is_clean_iast_stem(s: str) -> bool:
    if not s or len(s) > 45:
        return False
    if " " in s or "\t" in s or "/" in s or s.startswith("-"):
        return False
    if any(ch.isdigit() for ch in s) or NON_IAST_RE.search(s):
        return False
    return True


def starts_with_vowel(s: str) -> bool:
    return bool(s) and s[0] in VOWELS


def starts_with_voiced(s: str) -> bool:
    return bool(s) and (s[0] in VOWELS or s[0] in VOICED_CONSONANTS)


@dataclass
class SplitComponent:
    surface: str
    lemma: str
    morph_tag: str = "STEM"
    morph_note: str = ""
    sandhi_after: str = ""
    dict_weight: int = 0
    from_inflection_db: bool = False

    def to_dict(self) -> dict:
        return {
            "surface": self.surface,
            "lemma": self.lemma,
            "morph_tag": self.morph_tag,
            "morph_note": self.morph_note,
            "sandhi_after": self.sandhi_after,
            "dict_weight": self.dict_weight,
            "from_inflection_db": self.from_inflection_db,
        }


@dataclass
class SplitResult:
    original_iast: str
    is_split: bool
    components: List[SplitComponent] = field(default_factory=list)
    sandhi_notes: List[str] = field(default_factory=list)
    display_hyphenated: str = ""
    score: float = 0.0

    def to_dict(self) -> dict:
        return {
            "original_iast": self.original_iast,
            "is_split": self.is_split,
            "components": [c.to_dict() for c in self.components],
            "sandhi_notes": self.sandhi_notes,
            "display_hyphenated": self.display_hyphenated,
            "score": round(self.score, 2),
        }


SKT_INFLECTION_RULES: List[Tuple[str, str, str, str, str]] = [
    ("ebhyaḥ", "a", "DAT/ABL.PL", "-a stem dat/abl pl.", "vowel"),
    ("ebhyas", "a", "DAT/ABL.PL", "-a stem dat/abl pl.", "vowel"),
    ("ābhyām", "a", "INS/DAT/ABL.DU", "-a/-ā stem dual", "vowel"),
    ("ābhyāṃ", "a", "INS/DAT/ABL.DU", "-a/-ā stem dual", "vowel"),
    ("ābhyaḥ", "ā", "DAT/ABL.PL.F", "-ā stem dat/abl pl.", "vowel"),
    ("ibhyaḥ", "i", "DAT/ABL.PL", "-i stem dat/abl pl.", "vowel"),
    ("ubhyaḥ", "u", "DAT/ABL.PL", "-u stem dat/abl pl.", "vowel"),
    ("bhyām", "", "INS/DAT/ABL.DU", "consonant-stem dual", "cons"),
    ("bhyāṃ", "", "INS/DAT/ABL.DU", "consonant-stem dual", "cons"),
    ("bhyaḥ", "", "DAT/ABL.PL", "consonant-stem dat/abl pl.", "cons"),
    ("bhyas", "", "DAT/ABL.PL", "consonant-stem dat/abl pl.", "cons"),
    ("ānām", "a", "GEN.PL", "-a/-ā stem gen pl.", "vowel"),
    ("āṇām", "a", "GEN.PL", "-a stem gen pl. (ṇatva)", "vowel"),
    ("ānāṃ", "a", "GEN.PL", "-a/-ā stem gen pl.", "vowel"),
    ("īnām", "i", "GEN.PL", "-i/-ī stem gen pl.", "vowel"),
    ("ūnām", "u", "GEN.PL", "-u/-ū stem gen pl.", "vowel"),
    ("ābhiḥ", "ā", "INS.PL.F", "-ā stem ins pl.", "vowel"),
    ("ibhiḥ", "i", "INS.PL", "-i stem ins pl.", "vowel"),
    ("ubhiḥ", "u", "INS.PL", "-u stem ins pl.", "vowel"),
    ("bhiḥ", "", "INS.PL", "consonant-stem ins pl.", "cons"),
    ("bhis", "", "INS.PL", "consonant-stem ins pl.", "cons"),
    ("asya", "a", "GEN.SG", "-a stem gen sg.", "vowel"),
    ("āyai", "ā", "DAT.SG.F", "-ā stem dat sg.", "vowel"),
    ("āyāḥ", "ā", "ABL/GEN.SG.F", "-ā stem abl/gen sg.", "vowel"),
    ("āyām", "ā", "LOC.SG.F", "-ā stem loc sg.", "vowel"),
    ("āyāṃ", "ā", "LOC.SG.F", "-ā stem loc sg.", "vowel"),
    ("āya", "a", "DAT.SG", "-a stem dat sg.", "vowel"),
    ("ena", "a", "INS.SG", "-a stem ins sg.", "vowel"),
    ("eṇa", "a", "INS.SG", "-a stem ins sg. (ṇatva)", "vowel"),
    ("ayā", "ā", "INS.SG.F", "-ā stem ins sg.", "vowel"),
    ("inā", "i", "INS.SG", "-i/-in stem ins sg.", "vowel"),
    ("unā", "u", "INS.SG", "-u stem ins sg.", "vowel"),
    ("aye", "i", "DAT.SG", "-i stem dat sg.", "vowel"),
    ("ave", "u", "DAT.SG", "-u stem dat sg.", "vowel"),
    ("ayaḥ", "i", "NOM.PL", "-i stem nom pl.", "vowel"),
    ("avaḥ", "u", "NOM.PL", "-u stem nom pl.", "vowel"),
    ("eṣu", "a", "LOC.PL", "-a stem loc pl.", "vowel"),
    ("āsu", "ā", "LOC.PL.F", "-ā stem loc pl.", "vowel"),
    ("iṣu", "i", "LOC.PL", "-i stem loc pl.", "vowel"),
    ("uṣu", "u", "LOC.PL", "-u stem loc pl.", "vowel"),
    ("āni", "a", "NOM/ACC.PL.N", "-a stem neut pl.", "vowel"),
    ("āṇi", "a", "NOM/ACC.PL.N", "-a stem neut pl. (ṇatva)", "vowel"),
    ("ayoḥ", "a", "GEN/LOC.DU", "-a/-ā stem dual", "vowel"),
    ("aiḥ", "a", "INS.PL", "-a stem ins pl.", "vowel"),
    ("ais", "a", "INS.PL", "-a stem ins pl.", "vowel"),
    ("āt", "a", "ABL.SG", "-a stem abl sg.", "vowel"),
    ("ād", "a", "ABL.SG", "-a stem abl sg. (voiced)", "vowel"),
    ("ān", "a", "ACC.PL", "-a stem acc pl.", "vowel"),
    ("āḥ", "a", "NOM.PL", "-a/-ā stem nom pl.", "vowel"),
    ("āḥ", "ā", "NOM/ACC.PL.F", "-ā stem nom/acc pl.", "vowel"),
    ("ās", "a", "NOM.PL", "-a stem nom pl.", "vowel"),
    ("ām", "ā", "ACC.SG.F", "-ā stem acc sg.", "vowel"),
    ("āṃ", "ā", "ACC.SG.F", "-ā stem acc sg.", "vowel"),
    ("ām", "", "GEN.PL", "consonant-stem gen pl.", "cons"),
    ("āṃ", "", "GEN.PL", "consonant-stem gen pl.", "cons"),
    ("vate", "vat", "DAT.SG", "-vat stem dat sg.", "cons"),
    ("vataḥ", "vat", "GEN/ABL.SG", "-vat stem gen/abl sg.", "cons"),
    ("vatā", "vat", "INS.SG", "-vat stem ins sg.", "cons"),
    ("vati", "vat", "LOC.SG", "-vat stem loc sg.", "cons"),
    ("vantaḥ", "vat", "NOM.PL", "-vat stem nom pl.", "cons"),
    ("vantam", "vat", "ACC.SG", "-vat stem acc sg.", "cons"),
    ("ine", "in", "DAT.SG", "-in stem dat sg.", "cons"),
    ("inaḥ", "in", "GEN/ABL.SG", "-in stem gen/abl sg.", "cons"),
    ("inā", "in", "INS.SG", "-in stem ins sg.", "cons"),
    ("ini", "in", "LOC.SG", "-in stem loc sg.", "cons"),
    ("ase", "as", "DAT.SG", "-as stem dat sg.", "cons"),
    ("asaḥ", "as", "GEN/ABL.SG", "-as stem gen/abl sg.", "cons"),
    ("asā", "as", "INS.SG", "-as stem ins sg.", "cons"),
    ("asi", "as", "LOC.SG", "-as stem loc sg.", "cons"),
    ("ane", "an", "DAT.SG", "-an stem dat sg.", "cons"),
    ("anaḥ", "an", "GEN/ABL.SG", "-an stem gen/abl sg.", "cons"),
    ("anā", "an", "INS.SG", "-an stem ins sg.", "cons"),
    ("ani", "an", "LOC.SG", "-an stem loc sg.", "cons"),
    ("āram", "ṛ", "ACC.SG", "-ṛ stem acc sg.", "vowel"),
    ("aram", "ṛ", "ACC.SG", "-ṛ stem acc sg.", "vowel"),
    ("aḥ", "a", "NOM.SG.M", "-a stem nom sg.", "vowel"),
    ("as", "a", "NOM.SG.M", "-a stem nom sg.", "vowel"),
    ("aḥ", "", "GEN/ABL.SG", "consonant-stem gen/abl sg.", "cons"),
    ("as", "", "GEN/ABL.SG", "consonant-stem gen/abl sg.", "cons"),
    ("am", "a", "ACC.SG/NOM.N", "-a stem acc sg. / neut nom", "vowel"),
    ("aṃ", "a", "ACC.SG/NOM.N", "-a stem acc sg. / neut nom", "vowel"),
    ("am", "", "ACC.SG", "consonant-stem acc sg.", "cons"),
    ("aṃ", "", "ACC.SG", "consonant-stem acc sg.", "cons"),
    ("iḥ", "i", "NOM.SG", "-i stem nom sg.", "vowel"),
    ("is", "i", "NOM.SG", "-i stem nom sg.", "vowel"),
    ("im", "i", "ACC.SG", "-i stem acc sg.", "vowel"),
    ("iṃ", "i", "ACC.SG", "-i stem acc sg.", "vowel"),
    ("uḥ", "u", "NOM.SG", "-u stem nom sg.", "vowel"),
    ("us", "u", "NOM.SG", "-u stem nom sg.", "vowel"),
    ("um", "u", "ACC.SG", "-u stem acc sg.", "vowel"),
    ("uṃ", "u", "ACC.SG", "-u stem acc sg.", "vowel"),
    ("īm", "ī", "ACC.SG.F", "-ī stem acc sg.", "vowel"),
    ("īṃ", "ī", "ACC.SG.F", "-ī stem acc sg.", "vowel"),
    ("eḥ", "i", "ABL/GEN.SG", "-i stem abl/gen sg.", "vowel"),
    ("oḥ", "u", "ABL/GEN.SG", "-u stem abl/gen sg.", "vowel"),
    ("au", "a", "NOM/ACC.DU", "-a stem dual", "vowel"),
    ("au", "i", "LOC.SG", "-i stem loc sg.", "vowel"),
    ("au", "u", "LOC.SG", "-u stem loc sg.", "vowel"),
    ("au", "", "NOM/ACC.DU", "consonant-stem dual", "cons"),
    ("su", "", "LOC.PL", "consonant-stem loc pl.", "cons"),
    ("ṣu", "", "LOC.PL", "consonant-stem loc pl.", "cons"),
    ("yā", "ī", "INS.SG.F", "-ī stem ins sg.", "vowel"),
    ("yai", "ī", "DAT.SG.F", "-ī stem dat sg.", "vowel"),
    ("yāḥ", "ī", "ABL/GEN.SG.F", "-ī stem abl/gen sg.", "vowel"),
    ("yām", "ī", "LOC.SG.F", "-ī stem loc sg.", "vowel"),
    ("e", "", "DAT.SG", "consonant-stem dat sg. (-e)", "cons"),
    ("e", "a", "LOC.SG", "-a stem loc sg. (-e)", "vowel"),
    ("e", "ā", "VOC.SG/DU.F", "-ā stem voc sg. / dual", "vowel"),
    ("o", "a", "NOM.SG.M", "-a stem nom sg. (o-sandhi)", "vowel"),
    ("o", "as", "NOM/ACC.SG", "-as stem (o-sandhi)", "cons"),
    ("i", "", "LOC.SG", "consonant-stem loc sg. (-i)", "cons"),
    ("ā", "", "INS.SG", "consonant-stem ins sg. (-ā)", "cons"),
    ("ā", "a", "NOM/VOC.PL", "-a stem nom pl. (sandhi)", "vowel"),
    ("ī", "in", "NOM.SG.M", "-in stem nom sg.", "cons"),
    ("tvā", "", "GER/ABS", "absolutive/gerund (-tvā)", "verb"),
    ("tum", "", "INF", "infinitive (-tum)", "verb"),
    ("nti", "", "PRES.3PL", "present 3pl (-nti)", "verb"),
    ("ti", "", "PRES.3SG", "present 3sg (-ti)", "verb"),
    ("te", "", "PRES.3SG.MID", "present 3sg middle (-te)", "verb"),
]

PALI_INFLECTION_RULES: List[Tuple[str, str, str, str, str]] = [
    ("asmiṃ", "a", "LOC.SG", "-a stem loc sg.", "vowel"),
    ("amhi", "a", "LOC.SG", "-a stem loc sg.", "vowel"),
    ("asmā", "a", "ABL.SG", "-a stem abl sg.", "vowel"),
    ("amhā", "a", "ABL.SG", "-a stem abl sg.", "vowel"),
    ("assa", "a", "GEN/DAT.SG", "-a stem gen/dat sg.", "vowel"),
    ("ānaṃ", "a", "GEN/DAT.PL", "-a stem gen/dat pl.", "vowel"),
    ("īnaṃ", "i", "GEN/DAT.PL", "-i stem gen/dat pl.", "vowel"),
    ("ūnaṃ", "u", "GEN/DAT.PL", "-u stem gen/dat pl.", "vowel"),
    ("ehi", "a", "INS/ABL.PL", "-a stem ins/abl pl.", "vowel"),
    ("ebhi", "a", "INS/ABL.PL", "-a stem ins/abl pl.", "vowel"),
    ("esu", "a", "LOC.PL", "-a stem loc pl.", "vowel"),
    ("āsu", "ā", "LOC.PL.F", "-ā stem loc pl.", "vowel"),
    ("isu", "i", "LOC.PL", "-i stem loc pl.", "vowel"),
    ("usu", "u", "LOC.PL", "-u stem loc pl.", "vowel"),
    ("āni", "a", "NOM/ACC.PL.N", "-a stem neut pl.", "vowel"),
    ("ena", "a", "INS.SG", "-a stem ins sg.", "vowel"),
    ("āya", "a", "DAT.SG", "-a stem dat sg.", "vowel"),
    ("āya", "ā", "OBL.SG.F", "-ā stem oblique sg.", "vowel"),
    ("āyaṃ", "ā", "LOC.SG.F", "-ā stem loc sg.", "vowel"),
    ("smiṃ", "", "LOC.SG", "loc sg. (-smiṃ)", "vowel"),
    ("mhi", "", "LOC.SG", "loc sg. (-mhi)", "vowel"),
    ("smā", "", "ABL.SG", "abl sg. (-smā)", "vowel"),
    ("mhā", "", "ABL.SG", "abl sg. (-mhā)", "vowel"),
    ("ssa", "", "GEN/DAT.SG", "gen/dat sg. (-ssa)", "vowel"),
    ("ato", "ant", "GEN/DAT.SG", "-ant stem gen/dat sg.", "cons"),
    ("anto", "ant", "NOM.PL", "-ant stem nom pl.", "cons"),
    ("ino", "in", "GEN/DAT.SG", "-in stem gen/dat sg.", "cons"),
    ("uno", "u", "GEN/DAT.SG", "-u stem gen/dat sg.", "vowel"),
    ("aṃ", "a", "ACC.SG/NOM.N", "-a stem acc sg. / neut nom", "vowel"),
    ("iṃ", "i", "ACC.SG", "-i stem acc sg.", "vowel"),
    ("uṃ", "u", "ACC.SG", "-u stem acc sg.", "vowel"),
    ("to", "", "ABL", "ablative suffix (-to)", "vowel"),
    ("o", "a", "NOM.SG.M", "-a stem nom sg.", "vowel"),
    ("e", "a", "LOC.SG/ACC.PL", "-a stem loc sg. / acc pl.", "vowel"),
    ("ā", "a", "NOM.PL/ABL.SG", "-a stem nom pl. / abl sg.", "vowel"),
    ("issāmi", "ati", "FUT.1SG", "future 1sg (-issāmi)", "verb"),
    ("issati", "ati", "FUT.3SG", "future 3sg (-issati)", "verb"),
    ("anti", "ati", "PRES.3PL", "present 3pl (-anti)", "verb"),
    ("enti", "eti", "PRES.3PL", "present 3pl (-enti)", "verb"),
    ("onti", "oti", "PRES.3PL", "present 3pl (-onti)", "verb"),
    ("āmi", "ati", "PRES.1SG", "present 1sg (-āmi)", "verb"),
    ("āmi", "a", "PRES.1SG", "present 1sg (-āmi)", "verb"),
    ("āma", "ati", "PRES.1PL", "present 1pl (-āma)", "verb"),
    ("āma", "a", "PRES.1PL", "present 1pl (-āma)", "verb"),
    ("asi", "ati", "PRES.2SG", "present 2sg (-asi)", "verb"),
    ("atha", "ati", "PRES.2PL", "present 2pl (-atha)", "verb"),
    ("emi", "eti", "PRES.1SG", "present 1sg (-emi)", "verb"),
    ("ema", "eti", "PRES.1PL", "present 1pl (-ema)", "verb"),
    ("esi", "eti", "PRES.2SG", "present 2sg (-esi)", "verb"),
    ("etha", "eti", "PRES.2PL", "present 2pl (-etha)", "verb"),
    ("omi", "oti", "PRES.1SG", "present 1sg (-omi)", "verb"),
    ("oma", "oti", "PRES.1PL", "present 1pl (-oma)", "verb"),
    ("tuṃ", "", "INF", "infinitive (-tuṃ)", "verb"),
    ("tvā", "", "ABS", "absolutive (-tvā)", "verb"),
    ("nti", "", "PRES.3PL", "present 3pl", "verb"),
    ("ti", "", "PRES.3SG", "present 3sg", "verb"),
]


def _build_suffix_index(
    rules: Sequence[Tuple[str, str, str, str, str]],
) -> Tuple[Dict[str, List[Tuple[str, str, str, str, str]]], Tuple[int, ...]]:
    by_end: Dict[str, List[Tuple[str, str, str, str, str]]] = {}
    lens: Set[int] = set()
    for r in rules:
        end = r[0]
        lens.add(len(end))
        by_end.setdefault(end, []).append(r)
    return by_end, tuple(sorted(lens, reverse=True))


SKT_SUFFIX_MAP, SKT_SUFFIX_LENS = _build_suffix_index(SKT_INFLECTION_RULES)
PALI_SUFFIX_MAP, PALI_SUFFIX_LENS = _build_suffix_index(PALI_INFLECTION_RULES)
AUTO_SUFFIX_MAP, AUTO_SUFFIX_LENS = _build_suffix_index(SKT_INFLECTION_RULES + PALI_INFLECTION_RULES)


def _detect_db_schema(conn: sqlite3.Connection) -> Optional[dict]:
    cur = conn.cursor()
    tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    entry_table = next((t for t in ("entries", "dict_entries", "headwords") if t in tables), None)
    if not entry_table:
        return None
    cols = {row[1] for row in cur.execute(f"PRAGMA table_info({entry_table})")}
    norm_col = next((c for c in ("headword_norm", "norm", "headword") if c in cols), None)
    hw_col = next((c for c in ("headword", "headword_raw", "word", "term") if c in cols), norm_col)
    body_col = next((c for c in ("plain_text", "body_text", "definition", "body", "content") if c in cols), None)
    dict_id_col = next((c for c in ("dict_id", "dictionary_id", "source_id") if c in cols), None)
    dict_name_col = next((c for c in ("dict_name", "source", "dictionary") if c in cols), None)

    dict_table = dict_table_id_col = dict_table_name_col = None
    for cand in ("dicts", "dictionaries", "sources"):
        if cand in tables:
            dcols = {row[1] for row in cur.execute(f"PRAGMA table_info({cand})")}
            dict_table = cand
            dict_table_id_col = next((c for c in ("id", "dict_id") if c in dcols), None)
            dict_table_name_col = next((c for c in ("title", "name", "dict_name", "filename") if c in dcols), None)
            break

    if not norm_col:
        return None
    return {
        "entry_table": entry_table,
        "norm_col": norm_col,
        "hw_col": hw_col,
        "body_col": body_col,
        "dict_id_col": dict_id_col,
        "dict_name_col": dict_name_col,
        "dict_table": dict_table,
        "dict_table_id_col": dict_table_id_col,
        "dict_table_name_col": dict_table_name_col,
    }


def _is_inflection_dict_name(name: str) -> bool:
    low = (name or "").lower()
    return any(k in low for k in INFLECTION_DICT_KEYWORDS)


class IndicSplitter:
    """O(1)-optimized Sanskrit & Pāli Sandhi + Compound (Samāsa) Splitter."""

    def __init__(self, data_dir: Optional[Path] = None, shard_files: Optional[Sequence[Path]] = None):
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        if shard_files is not None:
            self.shard_paths = [Path(p) for p in shard_files if Path(p).exists()]
        else:
            candidates = [
                self.data_dir / "dicts_sanskrit.sqlite",
                self.data_dir / "dicts_pali.sqlite",
                self.data_dir / "dicts_buddhist_ref.sqlite",
            ]
            self.shard_paths = [p for p in candidates if p.exists()]

        self.cache_path = self.data_dir / "indic_lexicon.cache"
        self.stems: Dict[str, int] = {}
        self._conns: List[Tuple[Path, sqlite3.Connection, dict, Dict[object, str]]] = []
        self._tail_cache: Dict[Tuple[str, str, bool], Optional[SplitComponent]] = {}
        self._split_cache: Dict[Tuple[str, str, bool], SplitResult] = {}
        self._open_shards()
        self._load_or_build_lexicon()

    def _open_shards(self) -> None:
        for path in self.shard_paths:
            try:
                conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
                tune_readonly_sqlite(conn)
                schema = _detect_db_schema(conn)
                if not schema:
                    conn.close()
                    continue
                dict_map: Dict[object, str] = {}
                if schema["dict_table"] and schema["dict_table_id_col"] and schema["dict_table_name_col"]:
                    q = f"SELECT {schema['dict_table_id_col']}, {schema['dict_table_name_col']} FROM {schema['dict_table']}"
                    for did, dname in conn.execute(q):
                        dict_map[did] = str(dname or "")
                self._conns.append((path, conn, schema, dict_map))
            except Exception:
                continue

    def _fingerprint(self) -> Tuple:
        fp: List[object] = [CACHE_VERSION]
        for path in self.shard_paths:
            st = path.stat()
            fp.append((str(path.name), st.st_size, int(st.st_mtime)))
        return tuple(fp)

    def _load_or_build_lexicon(self) -> None:
        fp = self._fingerprint()
        if self.cache_path.exists():
            try:
                payload = marshal.loads(zlib.decompress(self.cache_path.read_bytes()))
                if payload.get("fingerprint") == fp and isinstance(payload.get("stems"), dict):
                    self.stems = payload["stems"]
                    return
            except Exception:
                pass

        stem_counts: Dict[str, int] = {}
        for _, conn, schema, dict_map in self._conns:
            et, nc, hc = schema["entry_table"], schema["norm_col"], schema["hw_col"]
            did_col, dname_col = schema["dict_id_col"], schema["dict_name_col"]
            excluded_ids = {did for did, name in dict_map.items() if _is_inflection_dict_name(name)}

            if did_col and excluded_ids:
                ph = ",".join("?" for _ in excluded_ids)
                rows_iter = conn.execute(
                    f"SELECT {hc}, {nc}, {did_col} FROM {et} WHERE {did_col} NOT IN ({ph})",
                    tuple(excluded_ids),
                )
            elif did_col:
                rows_iter = conn.execute(f"SELECT {hc}, {nc}, {did_col} FROM {et}")
            elif dname_col:
                rows_iter = conn.execute(f"SELECT {hc}, {nc}, {dname_col} FROM {et}")
            else:
                rows_iter = conn.execute(f"SELECT {hc}, {nc}, NULL FROM {et}")

            seen_per_dict: Dict[str, Set[object]] = {}
            for raw_hw, raw_norm, dkey in rows_iter:
                if dname_col and _is_inflection_dict_name(str(dkey or "")):
                    continue
                cand = norm_iast(str(raw_hw or raw_norm or ""))
                if cand.endswith("-"):
                    cand = cand[:-1].strip()
                if not is_clean_iast_stem(cand):
                    continue
                s = seen_per_dict.get(cand)
                if s is None:
                    seen_per_dict[cand] = {dkey}
                else:
                    s.add(dkey)

            for cand, dset in seen_per_dict.items():
                stem_counts[cand] = stem_counts.get(cand, 0) + len(dset)

        for short_w in KNOWN_SHORT_VALID:
            stem_counts.setdefault(short_w, 1)

        self.stems = stem_counts
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            blob = zlib.compress(marshal.dumps({"fingerprint": fp, "stems": self.stems}), level=6)
            self.cache_path.write_bytes(blob)
        except Exception:
            pass

    def stem_weight(self, word: str) -> Tuple[str, int]:
        if not word:
            return ("", 0)
        stems = self.stems
        w = stems.get(word, 0)
        if word.endswith("ḥ"):
            ws = stems.get(word[:-1] + "s", 0)
            if w > 0 or ws > 0:
                return (word, w if w >= ws else ws)
        if w > 0:
            return (word, w)
        last = word[-1]
        if last == "ṃ":
            alt = word[:-1] + "m"
            w = stems.get(alt, 0)
            if w > 0:
                return (alt, w)
        elif last == "m":
            alt = word[:-1] + "ṃ"
            w = stems.get(alt, 0)
            if w > 0:
                return (alt, w)
        elif last == "s":
            alt = word[:-1] + "ḥ"
            w = stems.get(alt, 0)
            if w > 0:
                return (alt, w)
        return ("", 0)

    def compound_stem_weight(self, word: str) -> Tuple[str, int, str]:
        lemma, w = self.stem_weight(word)
        if w > 0:
            return (lemma, w, "")
        if len(word) >= 3:
            last = word[-1]
            if last == "a":
                wn = self.stems.get(word + "n", 0)
                if wn > 0:
                    return (word + "n", wn, "-n stem in compound")
            elif last == "i":
                win = self.stems.get(word + "n", 0)
                if win > 0:
                    return (word + "n", win, "-in stem in compound")
            elif last == "o":
                was = self.stems.get(word[:-1] + "as", 0)
                if was > 0:
                    return (word[:-1] + "as", was, "-as stem (o-sandhi)")
        return ("", 0, "")

    @lru_cache(maxsize=8192)
    def lookup_inflection_db(self, word: str) -> Optional[Tuple[str, str, str]]:
        if not word or len(word) < 3:
            return None
        forms = (word, word[:-1] + "m") if word.endswith("ṃ") else (
            (word, word[:-1] + "ṃ") if word.endswith("m") else (word,)
        )

        for _, conn, schema, dict_map in self._conns:
            et, nc, bc = schema["entry_table"], schema["norm_col"], schema["body_col"]
            did_col, dname_col = schema["dict_id_col"], schema["dict_name_col"]
            if not bc:
                continue
            col3 = did_col or dname_col or "NULL"
            for form in forms:
                try:
                    rows = conn.execute(
                        f"SELECT {bc}, {col3} FROM {et} WHERE {nc} = ? LIMIT 8", (form,)
                    ).fetchall()
                except Exception:
                    continue
                for body, dkey in rows:
                    dname = dict_map.get(dkey, str(dkey or "")) if did_col else str(dkey or "")
                    if not _is_inflection_dict_name(dname):
                        continue
                    parsed = self._parse_inflection_entry(word, decode_db_text(body), dname)
                    if parsed:
                        return parsed
        return None

    def _parse_inflection_entry(self, surface: str, body: str, dname: str) -> Optional[Tuple[str, str, str]]:
        if not body:
            return None
        clean = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()
        low = clean.lower()

        tag = "INFLECTED"
        for pat, lbl in (
            (r"\bdat\.?\s*sg\b|\bdative\s+singular\b|\bdat\.\s*s\b", "DAT.SG"),
            (r"\bloc\.?\s*sg\b|\blocative\s+singular\b|\bloc\.\s*s\b", "LOC.SG"),
            (r"\bgen\.?\s*sg\b|\bgenitive\s+singular\b|\bg[ée]n\.\s*s\b", "GEN.SG"),
            (r"\babl\.?\s*sg\b|\bablative\s+singular\b", "ABL.SG"),
            (r"\bins\.?\s*sg\b|\binstr\.?\s*sg\b|\binstrumental\s+singular\b|\bi\.\s*s\b", "INS.SG"),
            (r"\bacc\.?\s*sg\b|\baccusative\s+singular\b", "ACC.SG"),
            (r"\bnom\.?\s*sg\b|\bnominative\s+singular\b", "NOM.SG"),
            (r"\bvoc\.?\s*sg\b|\bvocative\s+singular\b", "VOC.SG"),
            (r"\bgen\.?\s*pl\b|\bg[ée]n\.\s*pl\b", "GEN.PL"),
            (r"\bloc\.?\s*pl\b", "LOC.PL"),
            (r"\bins\.?\s*pl\b|\binstr\.?\s*pl\b", "INS.PL"),
            (r"\bdat\.?\s*pl\b", "DAT.PL"),
            (r"\bnom\.?\s*pl\b", "NOM.PL"),
            (r"\bacc\.?\s*pl\b", "ACC.PL"),
        ):
            if re.search(pat, low):
                tag = lbl
                break

        cands: List[str] = []
        for pat in (
            r"(?:\[|【|→|=>|from\s+|of\s+|de\s+|stem:\s*)([a-zA-Zāīūṛṝḷḹṅñṭḍṇśṣṃḥ]+)",
            r"\b([a-zāīūṛṝḷḹṅñṭḍṇśṣṃḥ]{2,25})\b",
        ):
            for m in re.finditer(pat, clean):
                cand = norm_iast(m.group(1))
                if cand and cand != surface and cand in self.stems:
                    plen = 2 if len(cand) >= 3 else 1
                    if surface.startswith(cand[:plen]):
                        cands.append(cand)
            if cands:
                break

        if cands:
            best = max(
                cands,
                key=lambda c: (len(os.path.commonprefix([surface, c])), self.stems.get(c, 0)),
            )
            short_dname = dname.split("/")[-1][:28] if dname else "Inflection DB"
            return (best, tag, f"from {short_dname}")
        return None

    def analyze_inflected_tail(
        self,
        word: str,
        lang: str = "sanskrit",
        allow_db: bool = True,
    ) -> Optional[SplitComponent]:
        if not word:
            return None
        ck = (word, lang, allow_db)
        if ck in self._tail_cache:
            cached = self._tail_cache[ck]
            return replace(cached) if cached is not None else None

        res = self._analyze_inflected_tail_uncached(word, lang, allow_db)
        if len(self._tail_cache) > 16384:
            self._tail_cache.clear()
        self._tail_cache[ck] = replace(res) if res is not None else None
        return res

    def _analyze_inflected_tail_uncached(
        self,
        word: str,
        lang: str,
        allow_db: bool,
    ) -> Optional[SplitComponent]:
        direct_lemma, direct_w = self.stem_weight(word)
        wlen = len(word)

        if lang == "pali":
            smap, slens = PALI_SUFFIX_MAP, PALI_SUFFIX_LENS
        elif lang == "auto":
            smap, slens = AUTO_SUFFIX_MAP, AUTO_SUFFIX_LENS
        else:
            smap, slens = SKT_SUFFIX_MAP, SKT_SUFFIX_LENS

        best_rule: Optional[SplitComponent] = None
        best_rule_score = -1e9
        for elen in slens:
            if wlen <= elen:
                continue
            ending = word[wlen - elen :]
            bucket = smap.get(ending)
            if not bucket:
                continue
            base = word[: wlen - elen]
            for _, repl, tag, note, kind in bucket:
                cand_stem = base + repl
                if len(cand_stem) < 2 and cand_stem not in KNOWN_SHORT_VALID:
                    continue
                matched_lemma, w = self.stem_weight(cand_stem)
                if w <= 0:
                    continue
                sc = len(matched_lemma) * 1.3 + math.log2(w + 1) * 2.0
                if kind == "cons" and ending == "e":
                    sc += 1.2
                if sc > best_rule_score:
                    best_rule_score = sc
                    best_rule = SplitComponent(
                        surface=word,
                        lemma=matched_lemma,
                        morph_tag=tag,
                        morph_note=note,
                        dict_weight=w,
                    )

        if direct_w > 0:
            if best_rule and direct_w == 1 and best_rule.dict_weight >= 4 and best_rule.lemma != direct_lemma:
                return best_rule
            return SplitComponent(
                surface=word,
                lemma=direct_lemma,
                morph_tag="NOM/STEM",
                morph_note="direct dictionary entry",
                dict_weight=direct_w,
            )

        if best_rule:
            return best_rule

        if allow_db:
            db_hit = self.lookup_inflection_db(word)
            if db_hit:
                lemma, tag, note = db_hit
                return SplitComponent(
                    surface=word,
                    lemma=lemma,
                    morph_tag=tag,
                    morph_note=note,
                    dict_weight=self.stems.get(lemma, 2),
                    from_inflection_db=True,
                )

        if word[0] in ("ṣ", "ṇ") and wlen >= 2:
            alt = ("s" if word[0] == "ṣ" else "n") + word[1:]
            alt_comp = self.analyze_inflected_tail(alt, lang, allow_db=allow_db)
            if alt_comp:
                alt_comp.surface = word
                alt_comp.morph_note = (alt_comp.morph_note + "; retroflexion (ṣ/ṇ→s/n)").strip("; ")
                return alt_comp
        return None

    def _generate_splits_at(self, word: str, i: int, lang: str) -> List[Tuple[str, str, str]]:
        n = len(word)
        out: List[Tuple[str, str, str]] = []
        ch = word[i]
        left_pre = word[:i]
        right_post = word[i + 1 :]
        right_from_i = word[i:]

        if ch == "'" and i >= 1 and right_post:
            if left_pre.endswith("o"):
                out.append((left_pre[:-1] + "aḥ", "a" + right_post, "visarga+a→o'"))
                out.append((left_pre[:-1] + "as", "a" + right_post, "visarga+a→o'"))
            if left_pre.endswith("e"):
                out.append((left_pre, "a" + right_post, "pūrvarūpa (e+a→e')"))
            out.append((left_pre + "a", right_post, "elision (a+V→')"))
            out.append((left_pre + "ā", right_post, "elision (ā+V→')"))
            out.append((left_pre + "i", right_post, "elision (i+V→')"))
            return out

        if 1 <= i < n:
            out.append((left_pre, right_from_i, "samāsa"))
            r0 = right_from_i[0]
            if r0 == "ṣ" and len(right_from_i) >= 2:
                out.append((left_pre, "s" + right_from_i[1:], "ṣatva (s→ṣ)"))
            elif r0 == "ṇ" and len(right_from_i) >= 2:
                out.append((left_pre, "n" + right_from_i[1:], "ṇatva (n→ṇ)"))

        if i >= 1 and right_post:
            if ch == "ā":
                for lv, rv in (("a", "a"), ("a", "ā"), ("ā", "a"), ("ā", "ā")):
                    out.append((left_pre + lv, rv + right_post, f"savarṇa-dīrgha ({lv}+{rv}→ā)"))
            elif ch == "ī":
                for lv, rv in (("i", "i"), ("i", "ī"), ("ī", "i"), ("ī", "ī")):
                    out.append((left_pre + lv, rv + right_post, f"savarṇa-dīrgha ({lv}+{rv}→ī)"))
            elif ch == "ū":
                for lv, rv in (("u", "u"), ("u", "ū"), ("ū", "u")):
                    out.append((left_pre + lv, rv + right_post, f"savarṇa-dīrgha ({lv}+{rv}→ū)"))
            elif ch == "e":
                for lv, rv in (("a", "i"), ("a", "ī"), ("ā", "i"), ("ā", "ī")):
                    out.append((left_pre + lv, rv + right_post, f"guṇa ({lv}+{rv}→e)"))
                if lang in ("pali", "auto"):
                    out.append((left_pre + "a", "e" + right_post, "pāli elision (a+e→e)"))
            elif ch == "o":
                for lv, rv in (("a", "u"), ("a", "ū"), ("ā", "u"), ("ā", "ū")):
                    out.append((left_pre + lv, rv + right_post, f"guṇa ({lv}+{rv}→o)"))
                if starts_with_voiced(right_post):
                    out.append((left_pre + "aḥ", right_post, "visarga (aḥ+C→o)"))
                    out.append((left_pre + "as", right_post, "visarga (as+C→o)"))
            elif ch == "a" and i + 2 < n and word[i + 1] == "r":
                out.append((left_pre + "a", "ṛ" + word[i + 2 :], "guṇa (a+ṛ→ar)"))
                out.append((left_pre + "ā", "ṛ" + word[i + 2 :], "guṇa (ā+ṛ→ar)"))

            if i + 2 < n and ch == "a":
                nxt = word[i + 1]
                if nxt == "i":
                    r2 = word[i + 2 :]
                    for lv, rv in (("a", "e"), ("ā", "e"), ("a", "ai")):
                        out.append((left_pre + lv, rv + r2, f"vṛddhi ({lv}+{rv}→ai)"))
                elif nxt == "u":
                    r2 = word[i + 2 :]
                    for lv, rv in (("a", "o"), ("ā", "o"), ("a", "au"), ("ā", "au")):
                        out.append((left_pre + lv, rv + r2, f"vṛddhi ({lv}+{rv}→au)"))

            if ch == "y" and starts_with_vowel(right_post):
                out.append((left_pre + "i", right_post, "yaṇ (i+V→y)"))
                out.append((left_pre + "ī", right_post, "yaṇ (ī+V→y)"))
            elif ch == "v" and starts_with_vowel(right_post):
                out.append((left_pre + "u", right_post, "yaṇ (u+V→v)"))
                out.append((left_pre + "ū", right_post, "yaṇ (ū+V→v)"))
            elif ch == "r" and starts_with_vowel(right_post):
                out.append((left_pre + "ṛ", right_post, "yaṇ (ṛ+V→r)"))

            if ch == "d" and starts_with_voiced(right_post):
                out.append((left_pre + "t", right_post, "voicing (t→d)"))
            elif ch == "g" and starts_with_voiced(right_post):
                for orig_c in ("k", "c", "ś"):
                    out.append((left_pre + orig_c, right_post, f"voicing ({orig_c}→g)"))
            elif ch == "b" and starts_with_voiced(right_post):
                out.append((left_pre + "p", right_post, "voicing (p→b)"))

            if ch == "r" and starts_with_voiced(right_post):
                out.append((left_pre + "ḥ", right_post, "visarga (ḥ→r)"))
                out.append((left_pre + "s", right_post, "visarga (s→r)"))

            if ch in ("ś", "ṣ", "s"):
                out.append((left_pre + "ḥ", right_post, f"visarga (ḥ→{ch})"))
                out.append((left_pre + "s", right_post, f"sibilant ({ch})"))

            if ch in ("ṃ", "ṅ", "ñ", "ṇ", "n", "m"):
                out.append((left_pre + "m", right_post, f"nasal ({ch}→m)"))
                if ch == "n" and right_post[0] in ("n", "m"):
                    out.append((left_pre + "t", right_post, "nasal assim. (t+N→nN)"))
                elif ch == "ṅ" and right_post[0] in ("n", "m"):
                    out.append((left_pre + "k", right_post, "nasal assim. (k+N→ṅN)"))
                    out.append((left_pre + "c", right_post, "nasal assim. (c+N→ṅN)"))

            if ch == "c" and right_post.startswith("c"):
                out.append((left_pre + "t", right_post, "palatal assim. (t+c→cc)"))
                if right_post.startswith("ch"):
                    out.append((left_pre + "t", "ś" + right_post[2:], "palatal assim. (t+ś→cch)"))
            elif ch == "j" and right_post.startswith("j"):
                out.append((left_pre + "t", right_post, "palatal assim. (t+j→jj)"))
            elif ch == "l" and right_post.startswith("l"):
                out.append((left_pre + "t", right_post, "lateral assim. (t+l→ll)"))
            elif ch == "d" and right_post.startswith("dh"):
                out.append((left_pre + "t", "h" + right_post[2:], "aspiration (t+h→ddh)"))
                out.append((left_pre + "d", "h" + right_post[2:], "aspiration (d+h→ddh)"))

            if lang in ("pali", "auto") and ch == right_post[0] and ch not in VOWELS:
                out.append((left_pre, right_post, f"pāli gemination ({ch}{ch}→{ch})"))

        seen: Set[Tuple[str, str]] = set()
        deduped: List[Tuple[str, str, str]] = []
        for lf, rf, rule in out:
            if not lf or not rf or len(rf) >= n:
                continue
            if (lf, rf) not in seen:
                seen.add((lf, rf))
                deduped.append((lf, rf, rule))
        return deduped

    def _score_component(self, surface: str, lemma: str, weight: int, is_final: bool) -> float:
        eff_len = max(len(surface), len(lemma))
        score = (eff_len ** 1.48) + 1.35 * math.log2(weight + 1)
        slen = len(surface)
        if slen == 1:
            score -= 2.5 if surface in ("a", "ā") else 14.0
        elif slen == 2:
            score -= 1.2 if (surface in KNOWN_SHORT_VALID or lemma in KNOWN_SHORT_VALID) else 7.5
        if is_final and weight > 0:
            score += 1.0
        return score

    def split_word(
        self,
        iast_word: str,
        lang: str = "sanskrit",
        force_decompose: bool = False,
        max_parts: int = 8,
    ) -> SplitResult:
        word = norm_iast(iast_word)
        if not word:
            return SplitResult(original_iast=iast_word, is_split=False)

        ck = (word, lang, force_decompose)
        cached = self._split_cache.get(ck)
        if cached is not None:
            return cached

        res = self._split_word_uncached(word, lang, force_decompose, max_parts)
        if len(self._split_cache) > 8192:
            self._split_cache.clear()
        self._split_cache[ck] = res
        return res

    def _split_word_uncached(
        self,
        word: str,
        lang: str,
        force_decompose: bool,
        max_parts: int,
    ) -> SplitResult:
        if not force_decompose and "'" not in word:
            whole = self.analyze_inflected_tail(word, lang=lang, allow_db=True)
            if whole and whole.dict_weight > 0:
                return SplitResult(
                    original_iast=word,
                    is_split=False,
                    components=[whole],
                    sandhi_notes=[],
                    display_hyphenated=word,
                    score=self._score_component(whole.surface, whole.lemma, whole.dict_weight, True),
                )

        memo: Dict[Tuple[str, int], Optional[Tuple[float, List[SplitComponent]]]] = {}

        def dp(rem: str, depth: int) -> Optional[Tuple[float, List[SplitComponent]]]:
            if depth > max_parts or not rem:
                return None
            key = (rem, depth)
            if key in memo:
                return memo[key]

            best: Optional[Tuple[float, List[SplitComponent]]] = None

            if "'" not in rem and (not force_decompose or depth > 0):
                tail = self.analyze_inflected_tail(rem, lang=lang, allow_db=False)
                if tail and tail.dict_weight > 0:
                    best = (self._score_component(tail.surface, tail.lemma, tail.dict_weight, True), [tail])

            if depth < max_parts and len(rem) >= 3:
                for i in range(1, len(rem)):
                    for left_cand, right_rem, rule in self._generate_splits_at(rem, i, lang):
                        lemma, weight, cnote = self.compound_stem_weight(left_cand)
                        morph_tag, from_infl = "STEM", False

                        if weight <= 0 and rule != "samāsa":
                            ext = self.analyze_inflected_tail(left_cand, lang=lang, allow_db=False)
                            if ext and ext.dict_weight > 0:
                                lemma, weight = ext.lemma, ext.dict_weight
                                morph_tag, cnote, from_infl = ext.morph_tag, ext.morph_note, ext.from_inflection_db

                        if weight <= 0:
                            continue

                        sub = dp(right_rem, depth + 1)
                        if sub is None:
                            continue

                        sub_score, sub_comps = sub
                        penalty = 4.2 if rule == "samāsa" else 4.9
                        total = self._score_component(left_cand, lemma, weight, False) + sub_score - penalty

                        if best is None or total > best[0]:
                            best = (
                                total,
                                [SplitComponent(
                                    surface=left_cand,
                                    lemma=lemma,
                                    morph_tag=morph_tag,
                                    morph_note=cnote,
                                    sandhi_after=rule,
                                    dict_weight=weight,
                                    from_inflection_db=from_infl,
                                )] + sub_comps,
                            )

            memo[key] = best
            return best

        res = dp(word, 0)
        if res is None:
            return SplitResult(
                original_iast=word,
                is_split=False,
                components=[SplitComponent(surface=word, lemma=word, morph_tag="OOV", morph_note="no local compound/sandhi match")],
                display_hyphenated=word,
                score=0.0,
            )

        score, comps = res
        is_split = len(comps) > 1
        notes = [f"{c.surface} + {comps[i + 1].surface} ({c.sandhi_after})" for i, c in enumerate(comps[:-1])] if is_split else []
        return SplitResult(
            original_iast=word,
            is_split=is_split,
            components=comps,
            sandhi_notes=notes,
            display_hyphenated="-".join(c.surface for c in comps),
            score=score,
        )


def _fallback_hk_to_iast(s: str) -> str:
    for k, v in (
        ("RR", "ṝ"), ("lR", "ḷ"), ("lRR", "ḹ"),
        ("A", "ā"), ("I", "ī"), ("U", "ū"), ("R", "ṛ"),
        ("G", "ṅ"), ("J", "ñ"), ("T", "ṭ"), ("D", "ḍ"), ("N", "ṇ"),
        ("z", "ś"), ("S", "ṣ"), ("M", "ṃ"), ("H", "ḥ"),
    ):
        s = s.replace(k, v)
    return s


if __name__ == "__main__":
    import sys
    import time

    t0 = time.perf_counter()
    splitter = IndicSplitter()
    print(f"[IndicSplitter] Loaded {len(splitter.stems):,} stems in {(time.perf_counter() - t0)*1000:.1f} ms")
    if splitter.cache_path.exists():
        print(f"[IndicSplitter] Cache size: {splitter.cache_path.stat().st_size / 1048576:.2f} MB\n")

    try:
        from server.indic_translit import transliterate_indic
        def to_iast(txt: str) -> str:
            return transliterate_indic(txt).iast
    except Exception:
        to_iast = _fallback_hk_to_iast

    tests = [(" ".join(sys.argv[1:]), "sanskrit")] if len(sys.argv) > 1 else [
        ("samantaspharaNatviSe", "sanskrit"),
        ("dharmAkArasya", "sanskrit"),
        ("lokottarajJAnena", "sanskrit"),
        ("pratyutpannabuddhasammukhAvasthitasamAdhi", "sanskrit"),
        ("prAkRtasaktirapratibalaprajJo", "sanskrit"),
        ("so'ham", "sanskrit"),
        ("c'eva", "pali"),
        ("sammAsambuddhassa", "pali"),
    ]

    for raw, lang in tests:
        iast = to_iast(raw)
        ts = time.perf_counter()
        res = splitter.split_word(iast, lang=lang)
        cold_ms = (time.perf_counter() - ts) * 1000
        ts2 = time.perf_counter()
        _ = splitter.split_word(iast, lang=lang)
        hot_ms = (time.perf_counter() - ts2) * 1000
        parts = " + ".join(f"{c.surface}({c.lemma}:{c.morph_tag})" for c in res.components)
        print(f"{raw:42} -> {res.display_hyphenated:44} | cold={cold_ms:5.2f}ms hot={hot_ms:5.3f}ms | {parts}")