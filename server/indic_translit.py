#!/usr/bin/env python3
"""
File 9: Zero-dependency Indic Script Detector & Transliterator
Supports:
  - Input scripts: Devanagari, Burmese (Myanmar Pali), Thai (Thai Pali), IAST, Harvard-Kyoto (HK)
  - Output schemes: IAST, Harvard-Kyoto (HK), IPA (Classical Sanskrit / Pali), ASCII-folded
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, asdict

# Script Unicode ranges
RE_DEVA = re.compile(r"[\u0900-\u097F]")
RE_MYMR = re.compile(r"[\u1000-\u109F]")
RE_THAI = re.compile(r"[\u0E00-\u0E7F]")
RE_IAST_DIAC = re.compile(r"[āīūṛṝḷḹṅñṭḍṇśṣṃṁḥĀĪŪṚṜḶḸṄÑṬḌṆŚṢṂṀḤ]")
# Harvard-Kyoto signature: uppercase HK code letters inside a lowercase word (e.g. prajJApAramitA, bodhisattvaH)
RE_HK_HINT = re.compile(r"[a-z][AIURGJTNDzSMH]|[AIUR][a-z]|(?:RR|lR)")
# Sanskrit-exclusive letters (absent from Pali)
RE_SANSKRIT_ONLY = re.compile(r"[ऋॠऌॡऐऔशषःृॄॢॣैौ]|(?:ṛ|ṝ|ḹ|ś|ṣ|ḥ|ai|au)", re.IGNORECASE)


@dataclass
class TranslitResult:
    original: str
    source_script: str   # devanagari | burmese | thai | iast | hk | latin
    lang_hint: str       # sanskrit | pali | sanskrit_pali
    iast: str
    hk: str
    ipa: str
    ascii_folded: str

    def to_dict(self) -> dict:
        return asdict(self)


def ascii_fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn").lower()


# =====================================================================
# 1. DEVANAGARI -> IAST
# =====================================================================
DEVA_VOWELS = {
    "अ": "a", "आ": "ā", "इ": "i", "ई": "ī", "उ": "u", "ऊ": "ū",
    "ऋ": "ṛ", "ॠ": "ṝ", "ऌ": "ḷ", "ॡ": "ḹ", "ए": "e", "ऐ": "ai",
    "ओ": "o", "औ": "au", "ॐ": "oṃ",
}
DEVA_MATRAS = {
    "ा": "ā", "ि": "i", "ी": "ī", "ु": "u", "ू": "ū",
    "ृ": "ṛ", "ॄ": "ṝ", "ॢ": "ḷ", "ॣ": "ḹ", "े": "e", "ै": "ai",
    "ो": "o", "ौ": "au",
}
DEVA_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "ṅ",
    "च": "c", "छ": "ch", "ज": "j", "झ": "jh", "ञ": "ñ",
    "ट": "ṭ", "ठ": "ṭh", "ड": "ḍ", "ढ": "ḍh", "ण": "ṇ",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "ळ": "ḷ", "व": "v",
    "श": "ś", "ष": "ṣ", "स": "s", "ह": "h",
}
DEVA_SIGNS = {
    "ं": "ṃ", "ँ": "m̐", "ः": "ḥ", "ऽ": "'",
    "।": "|", "॥": "||",
    "०": "0", "१": "1", "२": "2", "३": "3", "४": "4",
    "५": "5", "६": "6", "७": "7", "८": "8", "९": "9",
}


def devanagari_to_iast(text: str) -> str:
    s = unicodedata.normalize("NFC", text)
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch in DEVA_CONSONANTS:
            out.append(DEVA_CONSONANTS[ch])
            nxt = s[i + 1] if i + 1 < n else ""
            if nxt == "\u094D":  # virama / halanta
                i += 2
            elif nxt in DEVA_MATRAS:
                out.append(DEVA_MATRAS[nxt])
                i += 2
            else:
                out.append("a")
                i += 1
        elif ch in DEVA_VOWELS:
            out.append(DEVA_VOWELS[ch])
            i += 1
        elif ch in DEVA_SIGNS:
            out.append(DEVA_SIGNS[ch])
            i += 1
        elif ch == "\u093C":  # nukta (ignore)
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


# =====================================================================
# 2. BURMESE / MYANMAR PALI -> IAST
# =====================================================================
MYMR_CONSONANTS = {
    "က": "k", "ခ": "kh", "ဂ": "g", "ဃ": "gh", "င": "ṅ",
    "စ": "c", "ဆ": "ch", "ဇ": "j", "ဈ": "jh", "ဉ": "ñ", "ည": "ññ",
    "ဋ": "ṭ", "ဌ": "ṭh", "ဍ": "ḍ", "ဎ": "ḍh", "ဏ": "ṇ",
    "တ": "t", "ထ": "th", "ဒ": "d", "ဓ": "dh", "န": "n",
    "ပ": "p", "ဖ": "ph", "ဗ": "b", "ဘ": "bh", "မ": "m",
    "ယ": "y", "ရ": "r", "လ": "l", "ဝ": "v", "သ": "s",
    "ဟ": "h", "ဠ": "ḷ",
    "အ": "",      # vowel carrier (inherent 'a' unless followed by vowel sign!)
    "ဿ": "ss",    # Great Sa (e.g. တဿ -> tassa)
    "ၐ": "ś", "ၑ": "ṣ",  # Sanskrit extension letters in Myanmar
}
MYMR_INDEP_VOWELS = {
    "ဣ": "i", "ဤ": "ī", "ဥ": "u", "ဦ": "ū", "ဧ": "e", "ဩ": "o", "ဪ": "au",
    "ၒ": "ṛ", "ၓ": "ṝ", "ၔ": "ḷ", "ၕ": "ḹ",
}
MYMR_MEDIALS = {"ျ": "y", "ြ": "r", "ွ": "v", "ှ": "h"}
MYMR_VOWELS = {
    "ါ": "ā", "ာ": "ā", "ိ": "i", "ီ": "ī", "ု": "u", "ူ": "ū",
    "ေ": "e", "ဲ": "ai", "ၖ": "ṛ", "ၗ": "ṝ", "ၘ": "ḷ", "ၙ": "ḹ",
}
MYMR_SIGNS = {
    "ံ": "ṃ", "း": "ḥ", "၊": ",", "။": ".",
    "၀": "0", "၁": "1", "၂": "2", "၃": "3", "၄": "4",
    "၅": "5", "၆": "6", "၇": "7", "၈": "8", "၉": "9",
}


def burmese_to_iast(text: str) -> str:
    s = unicodedata.normalize("NFC", text)
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        if ch in MYMR_CONSONANTS:
            # ည at word start or after virama is single ñ; medially it is geminate ññ (e.g. ပညာ -> paññā)
            if ch == "ည" and (i == 0 or s[i - 1] in (" ", "\n", "\t", "္", "၊", "။")):
                out.append("ñ")
            else:
                out.append(MYMR_CONSONANTS[ch])
            i += 1

            # Absorb any medials (ျ ြ ွ ှ)
            while i < n and s[i] in MYMR_MEDIALS:
                out.append(MYMR_MEDIALS[s[i]])
                i += 1

            # Check killer (asat ် / virama ္) or vowel signs
            if i < n and s[i] in ("\u1039", "\u103A"):  # ္ or ်
                # Handle Kinzi sequence (င်္ = င + ် + ္) without emitting vowel
                while i < n and s[i] in ("\u1039", "\u103A"):
                    i += 1
            elif i < n and s[i] in MYMR_VOWELS:
                # Special compound vowel: ေ + (ာ or ါ) -> o  (e.g. နမော -> namo)
                if s[i] == "ေ" and i + 1 < n and s[i + 1] in ("ာ", "ါ"):
                    out.append("o")
                    i += 2
                    # Sometimes followed by asat in ော + ် (rare)
                    if i < n and s[i] == "\u103A":
                        i += 1
                else:
                    out.append(MYMR_VOWELS[s[i]])
                    i += 1
                    # Handle ိ + ု -> o? (Myanmar Burmese only, not Pali; keep clean)
                    if i < n and s[i] in MYMR_VOWELS:
                        # e.g. rare combined matra
                        out.append(MYMR_VOWELS[s[i]])
                        i += 1
            else:
                out.append("a")
        elif ch in MYMR_INDEP_VOWELS:
            out.append(MYMR_INDEP_VOWELS[ch])
            i += 1
        elif ch in MYMR_SIGNS:
            out.append(MYMR_SIGNS[ch])
            i += 1
        elif ch in ("\u1039", "\u103A"):
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


# =====================================================================
# 3. THAI PALI / SANSKRIT -> IAST
# =====================================================================
THAI_CONSONANTS = {
    "ก": "k", "ข": "kh", "ค": "g", "ฆ": "gh", "ง": "ṅ",
    "จ": "c", "ฉ": "ch", "ช": "j", "ฌ": "jh", "ญ": "ñ",
    "ฏ": "ṭ", "ฐ": "ṭh", "ฑ": "ḍ", "ฒ": "ḍh", "ณ": "ṇ",
    "ต": "t", "ถ": "th", "ท": "d", "ธ": "dh", "น": "n",
    "ป": "p", "ผ": "ph", "พ": "b", "ภ": "bh", "ม": "m",
    "ย": "y", "ร": "r", "ล": "l", "ว": "v",
    "ศ": "ś", "ษ": "ṣ", "ส": "s", "ห": "h", "ฬ": "ḷ",
    "อ": "",  # vowel carrier (inherent 'a' unless paired with vowel sign)
}
THAI_PREPOSED = {"เ": "e", "โ": "o", "แ": "ai", "ไ": "ai", "ใ": "ai"}
THAI_POST_VOWELS = {"า": "ā", "ิ": "i", "ี": "ī", "ุ": "u", "ู": "ū", "ะ": "a"}
THAI_SIGNS = {
    "ํ": "ṃ", "ฤ": "ṛ", "ฦ": "ḷ", "ฯ": ".",
    "๐": "0", "๑": "1", "๒": "2", "๓": "3", "๔": "4",
    "๕": "5", "๖": "6", "๗": "7", "๘": "8", "๙": "9",
}


def thai_to_iast(text: str) -> str:
    s = unicodedata.normalize("NFC", text)
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        ch = s[i]

        # Preposed vowel (เ / โ / แ / ไ / ใ) precedes its consonant in Thai Unicode (e.g. โม -> mo)
        if ch in THAI_PREPOSED and i + 1 < n and s[i + 1] in THAI_CONSONANTS:
            pre_v = THAI_PREPOSED[ch]
            cons = s[i + 1]
            out.append(THAI_CONSONANTS[cons])
            i += 2
            # Sanskrit 'au' written as เ + C + า
            if pre_v == "e" and i < n and s[i] == "า":
                out.append("au")
                i += 1
            else:
                out.append(pre_v)
            continue

        if ch in THAI_CONSONANTS:
            out.append(THAI_CONSONANTS[ch])
            i += 1
            if i < n and s[i] in ("\u0E3A", "\u0E4E"):  # phinthu (ฺ) or yamakkan (virama)
                i += 1
            elif i < n and s[i] in THAI_POST_VOWELS:
                out.append(THAI_POST_VOWELS[s[i]])
                i += 1
            else:
                out.append("a")
        elif ch in THAI_SIGNS:
            # Handle ฤๅ -> ṝ
            if ch == "ฤ" and i + 1 < n and s[i + 1] == "ๅ":
                out.append("ṝ")
                i += 2
            else:
                out.append(THAI_SIGNS[ch])
                i += 1
        elif ch in ("\u0E3A", "\u0E4E", "\u0E4C"):  # stray phinthu / thanthakhat
            i += 1
        else:
            out.append(ch)
            i += 1
    return "".join(out)


# =====================================================================
# 4. IAST <-> HARVARD-KYOTO (HK)  &  IAST -> IPA
# =====================================================================
IAST_TO_HK_PAIRS = [
    ("ṝ", "RR"), ("ḹ", "lRR"),
    ("ā", "A"), ("ī", "I"), ("ū", "U"), ("ṛ", "R"),
    ("ṅ", "G"), ("ñ", "J"), ("ṭ", "T"), ("ḍ", "D"), ("ṇ", "N"),
    ("ś", "z"), ("ṣ", "S"), ("ṃ", "M"), ("ṁ", "M"), ("ḥ", "H"),
]

HK_TO_IAST_PAIRS = [
    ("lRR", "ḹ"), ("RR", "ṝ"), ("lR", "ḷ"),
    ("A", "ā"), ("I", "ī"), ("U", "ū"), ("R", "ṛ"),
    ("G", "ṅ"), ("J", "ñ"), ("T", "ṭ"), ("D", "ḍ"), ("N", "ṇ"),
    ("z", "ś"), ("S", "ṣ"), ("M", "ṃ"), ("H", "ḥ"), ("L", "ḷ"),
]


def iast_to_hk(text: str, is_pali: bool = False) -> str:
    s = text.lower()
    for src, dst in IAST_TO_HK_PAIRS:
        s = s.replace(src, dst)
    # Retroflex ḷ in Pali -> L; vocalic ḷ in Sanskrit -> lR
    s = s.replace("ḷ", "L" if is_pali else "lR")
    return s


def hk_to_iast(text: str) -> str:
    s = text
    for src, dst in HK_TO_IAST_PAIRS:
        s = s.replace(src, dst)
    return s


# Classical Sanskrit & Pali IPA table (ordered longest-first)
IPA_RULES = [
    # Homorganic nasal assimilation of anusvara before stops
    ("ṃk", "ŋk"), ("ṃg", "ŋɡ"), ("ṃc", "ɲtɕ"), ("ṃj", "ɲdʑ"),
    ("ṃṭ", "ɳʈ"), ("ṃḍ", "ɳɖ"), ("ṃt", "n̪t̪"), ("ṃd", "n̪d̪"),
    ("ṃp", "mp"), ("ṃb", "mb"),
    # Aspirated stops
    ("kh", "kʰ"), ("gh", "ɡʱ"), ("ch", "tɕʰ"), ("jh", "dʑʱ"),
    ("ṭh", "ʈʰ"), ("ḍh", "ɖʱ"), ("th", "t̪ʰ"), ("dh", "d̪ʱ"),
    ("ph", "pʰ"), ("bh", "bʱ"),
    # Diphthongs
    ("ai", "ɑɪ"), ("au", "ɑʊ"),
    # Long & vocalic vowels
    ("ā", "ɑː"), ("ī", "iː"), ("ū", "uː"),
    ("ṝ", "r̩ː"), ("ṛ", "r̩"), ("ḹ", "l̩ː"),
    ("e", "eː"), ("o", "oː"),
    # Single consonants & short vowels
    ("c", "tɕ"), ("j", "dʑ"), ("ṅ", "ŋ"), ("ñ", "ɲ"),
    ("ṭ", "ʈ"), ("ḍ", "ɖ"), ("ṇ", "ɳ"),
    ("t", "t̪"), ("d", "d̪"), ("n", "n̪"),
    ("ś", "ɕ"), ("ṣ", "ʂ"), ("ḷ", "ɭ"),
    ("v", "ʋ"), ("y", "j"), ("r", "ɾ"), ("g", "ɡ"),
    ("ṃ", "ŋ"), ("ṁ", "ŋ"), ("ḥ", "h"),
    ("a", "ɐ"),
]


def iast_to_ipa(iast_text: str) -> str:
    s = iast_text.lower().replace("ṁ", "ṃ")
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        matched = False
        for src, dst in IPA_RULES:
            if s.startswith(src, i):
                out.append(dst)
                i += len(src)
                matched = True
                break
        if not matched:
            out.append(s[i])
            i += 1
    return f"/{''.join(out)}/"


# =====================================================================
# 5. UNIFIED PUBLIC API
# =====================================================================
def detect_indic_script(text: str) -> str:
    if RE_DEVA.search(text):
        return "devanagari"
    if RE_MYMR.search(text):
        return "burmese"
    if RE_THAI.search(text):
        return "thai"
    if RE_IAST_DIAC.search(text):
        return "iast"
    if RE_HK_HINT.search(text):
        return "hk"
    return "latin"


def transliterate_indic(text: str, source_script: str | None = None) -> TranslitResult:
    raw = unicodedata.normalize("NFC", text).strip()
    script = source_script or detect_indic_script(raw)

    if script == "devanagari":
        iast = devanagari_to_iast(raw)
    elif script == "burmese":
        iast = burmese_to_iast(raw)
    elif script == "thai":
        iast = thai_to_iast(raw)
    elif script == "hk":
        iast = hk_to_iast(raw)
    else:
        iast = raw

    # Clean spacing around punctuation
    iast = re.sub(r"\s+", " ", iast).strip()

    # Language hint: Burmese/Thai are almost always Pali; Devanagari/IAST/HK check Sanskrit-only features
    if script in ("burmese", "thai"):
        lang_hint = "pali"
    elif RE_SANSKRIT_ONLY.search(raw) or RE_SANSKRIT_ONLY.search(iast):
        lang_hint = "sanskrit"
    else:
        lang_hint = "sanskrit_pali"

    is_pali = lang_hint == "pali"
    hk = iast_to_hk(iast, is_pali=is_pali)
    ipa = iast_to_ipa(iast)

    return TranslitResult(
        original=raw,
        source_script=script,
        lang_hint=lang_hint,
        iast=iast,
        hk=hk,
        ipa=ipa,
        ascii_folded=ascii_fold(iast),
    )


if __name__ == "__main__":
    samples = [
        ("Devanagari Sanskrit", "प्रज्ञापारमिता नमः सर्वज्ञाय।"),
        ("Devanagari Pali", "नमो तस्स भगवतो अरहतो सम्मासम्बुद्धस्स।"),
        ("Burmese Pali", "နမော တဿ ဘဂဝတော အရဟတော သမ္မာသမ္ဗုဒ္ဓဿ။"),
        ("Thai Pali", "นโม ตสฺส ภควโต อรหโต สมฺมาสมฺพุทฺธสฺส"),
        ("Harvard-Kyoto", "prajJApAramitA bodhisattvaH"),
    ]
    for label, text in samples:
        r = transliterate_indic(text)
        print(f"\n=== {label} ({r.source_script} -> {r.lang_hint}) ===")
        print("  ORIG:", r.original)
        print("  IAST:", r.iast)
        print("  HK  :", r.hk)
        print("  IPA :", r.ipa)