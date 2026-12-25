#!/usr/bin/env python3
"""
File 4 (Gatha-aware): Zero-token Tibetan OCR cleaner, verse/gatha & prose clause splitter,
input-mode detector (word vs OCR text), and broken-syllable checker.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from dataclasses import dataclass, asdict
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
TIBETAN_DB_PATH = ROOT_DIR / "data" / "dicts_tibetan.sqlite"

TIBETAN_CHAR_RE = re.compile(r"[\u0F00-\u0FFF]")
TIBETAN_LETTER_RE = re.compile(r"[\u0F40-\u0FBC]")
# Any syllable character (consonant, vowel mark, subjoined stack, or tsheg — excludes shad/head-marks)
SYL_CHAR = r"[\u0F40-\u0F84\u0F90-\u0FBC\u0F0B]"
SHAD_CHAR = r"[\u0F0D\u0F0E\u0F11\u0F14]"

BASE_CONSONANT_RE = re.compile(r"[\u0F40-\u0F6C]")
SUBJOINED_RE = re.compile(r"[\u0F90-\u0FBC]")
VOWEL_RE = re.compile(r"[\u0F71-\u0F84]")
CJK_RE = re.compile(r"[\u4E00-\u9FFF]")
LATIN_RE = re.compile(r"[A-Za-zāīūṛṝḷḹēōṃḥṅñṭḍṇśṣ]")

# Sanskrit-specific Tibetan letters/marks
SANSKRIT_BO_RE = re.compile(
    r"[\u0F4A-\u0F4E\u0F65\u0F71\u0F73\u0F75\u0F7B\u0F7D-\u0F84\u0F9A-\u0F9E\u0FB5]"
)

# Folio / page-number noise
FOLIO_NOISE_RE = re.compile(
    r"(?:^\s*(?:folio|fol\.?|p\.?|page|ཤོག)\s*\d+[ab]?\s*$|\[?\b\d{1,4}[ab]\b\]?)",
    re.IGNORECASE | re.MULTILINE,
)

# Opening Tibetan manuscript ornaments (yig mgo: ༄༅། །, ༆, ༈)
HEAD_MARK_RE = re.compile(r"^\s*[\u0F04-\u0F0A]+\s*(?:[\u0F0D\u0F0E\u0F11\u0F14]+\s*)*")

VALID_PREFIXES = set("གདབམའ")
VALID_SUFFIXES = set("གངདནབམའརལས")
VALID_POST_SUFFIXES = set("སད")


@dataclass
class SuspectSyllable:
    syllable: str
    reason: str
    suggestions: list[str]


@dataclass
class CleanResult:
    mode: str                 # "word" or "text"
    script: str               # "tibetan", "sanskrit_pali", "chinese", "mixed"
    raw_text: str
    cleaned_text: str
    clauses: list[str]
    suspects: list[SuspectSyllable]
    changes_made: list[str]
    is_verse: bool = False
    syllable_counts: list[int] | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def detect_script(text: str) -> str:
    bo = len(TIBETAN_LETTER_RE.findall(text))
    cjk = len(CJK_RE.findall(text))
    lat = len(LATIN_RE.findall(text))
    total = max(bo + cjk + lat, 1)
    if bo / total >= 0.45:
        return "tibetan"
    if lat / total >= 0.45:
        return "sanskrit_pali"
    if cjk / total >= 0.45:
        return "chinese"
    return "mixed"


def normalize_tibetan_ocr(raw_text: str) -> tuple[str, list[str]]:
    """Deterministic, zero-token cleanup for raw pasted Tibetan prose & gatha (ཚིགས་བཅད་) OCR."""
    changes: list[str] = []
    s = unicodedata.normalize("NFC", raw_text)

    # 1. Remove zero-width junk & BOM
    s2 = re.sub(r"[\u200B-\u200D\uFEFF\u00AD]", "", s)
    if s2 != s:
        changes.append("Removed invisible zero-width/BOM characters")
        s = s2

    # 2. Normalize non-breaking tsheg (0F0C) -> standard tsheg (0F0B)
    if "\u0F0C" in s:
        s = s.replace("\u0F0C", "\u0F0B")
        changes.append("Normalized non-breaking tshegs (༌ -> ་)")

    # 3. Strip isolated OCR folio / page tags
    s2 = FOLIO_NOISE_RE.sub(" ", s)
    if s2 != s:
        changes.append("Removed OCR folio/page markers")
        s = s2

    # 4. Strip leading manuscript head-marks (༄༅། །) so they don't become an empty clause
    s2 = HEAD_MARK_RE.sub("", s)
    if s2 != s and TIBETAN_LETTER_RE.search(s2):
        changes.append("Removed manuscript opening head-mark (༄༅།)")
        s = s2

    # 5. Join mid-clause OCR line breaks (NEVER join across a shad or a verse-opening །)
    s2 = re.sub(
        rf"(?<={SYL_CHAR})\s*\n(?!\s*\n)\s*(?=[\u0F40-\u0FBC])",
        "",
        s,
    )
    if s2 != s:
        changes.append("Joined mid-clause OCR line wraps")
        s = s2

    # 6. Collapse repeated tshegs and stray spaces next to tsheg
    s2 = re.sub(r"\u0F0B[\u0F0B\s]+", "\u0F0B", s)
    s2 = re.sub(r"[ \t]+\u0F0B", "\u0F0B", s2)
    if s2 != s:
        changes.append("Cleaned duplicate tshegs and stray spaces")
        s = s2

    # 7. Clean stray spaces right BEFORE a closing shad (e.g. "སོ །" -> "སོ།")
    s = re.sub(rf"(?<={SYL_CHAR})[ \t]+({SHAD_CHAR})", r"\1", s)

    # 8. Keep verse-opening shad snugly attached to the first letter of its pada:
    #    - At start of line: "^། གང་" -> "།གང་"
    #    - After a closing shad: "ཞིང་། ། དགེ" -> "ཞིང་། །དགེ"
    s = re.sub(r"(?m)^[ \t]*(\u0F0D)[ \t]+(?=[\u0F40-\u0FBC])", r"\1", s)
    s = re.sub(rf"(?<={SHAD_CHAR})[ \t]+(\u0F0D)[ \t]+(?=[\u0F40-\u0FBC])", r" \1", s)

    # 9. Insert space ONLY after a CLOSING shad (preceded by a Tibetan syllable char)
    #    followed directly by another Tibetan letter (prose: "སོ།དེ་" -> "སོ། དེ་"),
    #    NEVER after a verse-opening །!
    s = re.sub(rf"(?<={SYL_CHAR})({SHAD_CHAR})(?=[\u0F40-\u0FBC])", r"\1 ", s)

    # 10. Separate glued gatha boundaries "...ཞིང་།།དགེ་བ..." into "...ཞིང་། །དགེ་བ..."
    s = re.sub(rf"(?<={SYL_CHAR})(\u0F0D)(\u0F0D)(?=[\u0F40-\u0FBC])", r"\1 \2", s)

    s = re.sub(r"[ \t]{2,}", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip(), changes


def count_tibetan_syllables(clause: str) -> int:
    body = re.sub(r"[\u0F04-\u0F14]+", " ", clause)
    return len([x for x in re.split(r"[\u0F0B\s]+", body) if TIBETAN_LETTER_RE.search(x)])


def split_clauses(cleaned_text: str) -> tuple[list[str], bool, list[int]]:
    """
    Split cleaned Tibetan text into clauses/padas.
    Properly preserves gatha lines like '།.........།' without splitting off the leading '།'.
    """
    if not cleaned_text:
        return [], False, []

    clauses: list[str] = []
    for line in cleaned_text.splitlines():
        line = line.strip()
        if not line:
            continue
        # Split ONLY after a closing shad (one preceded by a Tibetan syllable char)
        parts = re.split(rf"(?<={SYL_CHAR}{SHAD_CHAR})[ \t]+(?=\u0F0D?[\u0F40-\u0FBC])", line)
        for p in parts:
            p = p.strip()
            # Drop empty or punctuation-only chunks (e.g. lone "།" or "༎")
            if p and TIBETAN_LETTER_RE.search(p):
                clauses.append(p)

    syl_counts = [count_tibetan_syllables(c) for c in clauses]

    # Detect gatha / verse: lines framed by །...། or >=2 lines with regular classical meter (7, 9, 11, 13 syls)
    framed = sum(1 for c in clauses if c.startswith("\u0F0D") and re.search(rf"{SHAD_CHAR}$", c))
    is_verse = bool(
        (framed >= 1 and framed == len(clauses))
        or (len(syl_counts) >= 2 and len(set(syl_counts)) == 1 and syl_counts[0] in (5, 7, 9, 11, 13))
    )
    return clauses, is_verse, syl_counts


def is_valid_tibetan_syllable(syl: str) -> tuple[bool, str]:
    if not syl or not TIBETAN_LETTER_RE.search(syl):
        return True, ""

    first = syl[0]
    if VOWEL_RE.match(first) or SUBJOINED_RE.match(first):
        return False, "Starts with combining vowel or subjoined stack (broken OCR glyph)"

    if not BASE_CONSONANT_RE.search(syl):
        return False, "Missing base Tibetan consonant"

    if SANSKRIT_BO_RE.search(syl):
        return True, ""

    vowels = [ch for ch in syl if ch in "\u0F72\u0F74\u0F7A\u0F7C"]
    if len(vowels) > 1:
        return False, "Multiple vowel marks stacked on one syllable"

    bases = BASE_CONSONANT_RE.findall(syl)
    if len(bases) > 4:
        return False, f"Too many base consonants ({len(bases)}) — possible missing tsheg (་)"

    if len(bases) == 4:
        if bases[0] not in VALID_PREFIXES or bases[-1] not in VALID_POST_SUFFIXES:
            return False, "Invalid 4-letter cluster — possible missing tsheg (་) or OCR typo"

    return True, ""


def suggest_from_dict(bad_syl: str, limit: int = 3) -> list[str]:
    if not TIBETAN_DB_PATH.exists() or len(bad_syl) < 2:
        return []
    # Skip leading stray vowel when choosing prefix for lookup
    clean_start = bad_syl.lstrip("\u0F71\u0F72\u0F74\u0F7A\u0F7C\u0F7E\u0F7F")
    if not clean_start:
        return []
    try:
        conn = sqlite3.connect(f"{Path(TIBETAN_DB_PATH).resolve().as_uri()}?mode=ro", uri=True)
        rows = conn.execute(
            """
            SELECT DISTINCT headword_norm
            FROM entries
            WHERE headword_norm LIKE ?
              AND headword_norm NOT LIKE '%་%'
              AND length(headword_norm) BETWEEN ? AND ?
            LIMIT 300
            """,
            (clean_start[0] + "%", max(1, len(clean_start) - 1), len(clean_start) + 1),
        ).fetchall()
        conn.close()
    except Exception:
        return []

    def edit_dist_le2(a: str, b: str) -> int:
        if abs(len(a) - len(b)) > 2:
            return 99
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            curr = [i]
            for j, cb in enumerate(b, 1):
                cost = 0 if ca == cb else 1
                curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
            prev = curr
        return prev[-1]

    scored = []
    for (hw,) in rows:
        d = edit_dist_le2(clean_start, hw)
        if 0 <= d <= 2:
            scored.append((d, hw))
    scored.sort(key=lambda x: (x[0], len(x[1])))
    return [hw for _, hw in scored[:limit]]


def find_suspect_syllables(cleaned_text: str) -> list[SuspectSyllable]:
    suspects: list[SuspectSyllable] = []
    seen: set[str] = set()
    tokens = re.split(r"[\u0F04-\u0F14\s]+", cleaned_text)
    for syl in tokens:
        syl = syl.strip()
        if not syl or syl in seen or not TIBETAN_LETTER_RE.search(syl):
            continue
        ok, reason = is_valid_tibetan_syllable(syl)
        if not ok:
            seen.add(syl)
            suspects.append(
                SuspectSyllable(
                    syllable=syl,
                    reason=reason,
                    suggestions=suggest_from_dict(syl),
                )
            )
    return suspects


def clean_input(raw_text: str) -> CleanResult:
    script = detect_script(raw_text)
    if script == "tibetan":
        cleaned, changes = normalize_tibetan_ocr(raw_text)
        clauses, is_verse, syl_counts = split_clauses(cleaned)
        suspects = find_suspect_syllables(cleaned)
        syl_total = sum(syl_counts)
        has_shad = bool(re.search(rf"{SHAD_CHAR}|\n", cleaned))
        mode = "word" if (syl_total <= 4 and not has_shad) else "text"
    else:
        cleaned = re.sub(r"\s+", " ", unicodedata.normalize("NFC", raw_text)).strip()
        changes = []
        clauses = [c.strip() for c in re.split(r"(?<=[.?!。！？])\s+", cleaned) if c.strip()]
        suspects = []
        is_verse = False
        syl_counts = []
        mode = "word" if len(cleaned.split()) <= 3 else "text"

    return CleanResult(
        mode=mode,
        script=script,
        raw_text=raw_text,
        cleaned_text=cleaned,
        clauses=clauses,
        suspects=suspects,
        changes_made=changes,
        is_verse=is_verse,
        syllable_counts=syl_counts,
    )


if __name__ == "__main__":
    gatha_inline = (
        "༄༅། །སྡིག་པ་ཅི་ཡང་མི་བྱ་ཞིང་། །དགེ་བ་ཕུན་སུམ་ཚོགས་པར་སྤྱད། "
        "།རང་གི་སེམས་ནི་ཡོངས་སུ་འདུལ། །འདི་ནི་སངས་རྒྱས་བསྟན་པ་ཡིན༎"
    )
    res = clean_input(gatha_inline)
    print(f"Gatha test -> is_verse={res.is_verse} | syllables={res.syllable_counts} | changes={res.changes_made}")
    for i, c in enumerate(res.clauses, 1):
        print(f"  {i}. {c}")

    single_pada = "།བྱང་ཆུབ་སེམས་དཔས་སེམས་ཅན་ཐམས་ཅད་ལ་སྙིང་རྗེ་བསྒོམས་སོ།"
    res2 = clean_input(single_pada)
    print(f"\nSingle pada -> clauses={len(res2.clauses)} | {res2.clauses}")