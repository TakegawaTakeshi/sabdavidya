#!/usr/bin/env python3
"""
Śabdavidyā — File 10 (O(1) Optimized Drop-In): server/indic_analyzer.py
Two-Tab Ready Sanskrit & Pāli Analyzer with Zero-Token Sandhi & Compound Splitting.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from server.burmese_morph import (
    MYANMAR_RE,
    BurmeseParticle,
    clean_myanmar_token,
    get_burmese_particle,
    has_burmese_orthography,
    split_burmese_word,
)
from server.indic_splitter import (
    IndicSplitter,
    SplitComponent,
    SplitResult,
    _detect_db_schema,
    _is_inflection_dict_name,
    decode_db_text,
    norm_iast,
    tune_readonly_sqlite,
)
from server.indic_translit import (
    TranslitResult,
    ascii_fold,
    iast_to_hk,
    iast_to_ipa,
    transliterate_indic,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"

try:
    from opencc import OpenCC
    _CC = OpenCC("s2twp")
    def to_trad_zh(s: str) -> str:
        return _CC.convert(s) if s else ""
except Exception:
    def to_trad_zh(s: str) -> str:
        return s or ""


MORPH_META: Dict[str, Tuple[str, str, str]] = {
    "NOM/STEM":       ("詞幹/主格",       "Stem / Nominative",             "#2563eb"),
    "STEM":           ("詞幹",            "Stem",                          "#4f46e5"),
    "NOM":            ("主格",            "Nominative",                    "#2563eb"),
    "NOM.SG":         ("主格單數",        "Nominative Singular",           "#2563eb"),
    "NOM.SG.M":       ("主格單數(陽)",    "Nominative Singular (m.)",      "#2563eb"),
    "NOM.PL":         ("主格複數",        "Nominative Plural",             "#2563eb"),
    "NOM/VOC.PL":     ("主/呼格複數",     "Nominative / Vocative Plural",  "#2563eb"),
    "NOM/ACC.PL.N":   ("主/業格複數(中)", "Nom./Acc. Plural (n.)",         "#0284c7"),
    "NOM/ACC.PL.F":   ("主/業格複數(陰)", "Nom./Acc. Plural (f.)",         "#0284c7"),
    "NOM/ACC.DU":     ("主/業格雙數",     "Nom./Acc. Dual",                "#0284c7"),
    "NOM/ACC.SG":     ("主/業格單數",     "Nom./Acc. Singular",            "#0284c7"),
    "ACC":            ("賓格/業格",       "Accusative / Object",           "#0891b2"),
    "ACC.SG":         ("業格單數",        "Accusative Singular",           "#0891b2"),
    "ACC.SG.F":       ("業格單數(陰)",    "Accusative Singular (f.)",      "#0891b2"),
    "ACC.SG/NOM.N":   ("業格單/中性主",   "Acc. Sg. / Neut. Nom.",         "#0891b2"),
    "ACC.PL":         ("業格複數",        "Accusative Plural",             "#0891b2"),
    "INS":            ("具格",            "Instrumental",                  "#d97706"),
    "INS.SG":         ("具格單數",        "Instrumental Singular",         "#d97706"),
    "INS.SG.F":       ("具格單數(陰)",    "Instrumental Singular (f.)",    "#d97706"),
    "INS.PL":         ("具格複數",        "Instrumental Plural",           "#d97706"),
    "INS.PL.F":       ("具格複數(陰)",    "Instrumental Plural (f.)",      "#d97706"),
    "INS/ABL.PL":     ("具/從格複數",     "Inst./Abl. Plural",             "#d97706"),
    "INS/DAT/ABL.DU": ("具/與/從雙數",    "Inst./Dat./Abl. Dual",          "#d97706"),
    "COM":            ("共格/連詞",       "Comitative / With",             "#d97706"),
    "DAT":            ("與格",            "Dative",                        "#059669"),
    "DAT.SG":         ("與格單數",        "Dative Singular",               "#059669"),
    "DAT.SG.F":       ("與格單數(陰)",    "Dative Singular (f.)",          "#059669"),
    "DAT.PL":         ("與格複數",        "Dative Plural",                 "#059669"),
    "DAT/ABL.PL":     ("與/從格複數",     "Dative / Ablative Plural",      "#059669"),
    "DAT/ABL.PL.F":   ("與/從格複數(陰)", "Dat./Abl. Plural (f.)",         "#059669"),
    "ALL":            ("方向格",          "Allative / Toward",             "#059669"),
    "BEN":            ("目的/受益格",     "Benefactive / Purposive",       "#059669"),
    "CAUS":           ("原因格",          "Causal (Because of)",           "#ea580c"),
    "ABL.SG":         ("從格單數",        "Ablative Singular",             "#ea580c"),
    "ABL.PL":         ("從格複數",        "Ablative Plural",               "#ea580c"),
    "ABL":            ("從格",            "Ablative",                      "#ea580c"),
    "ABL/SUBJ":       ("主/從格",         "Subject / Ablative",            "#ea580c"),
    "ABL/GEN.SG":     ("從/屬格單數",     "Ablative / Genitive Singular",  "#dc2626"),
    "ABL/GEN.SG.F":   ("從/屬格單數(陰)", "Abl./Gen. Singular (f.)",       "#dc2626"),
    "GEN":            ("屬格",            "Genitive",                      "#dc2626"),
    "GEN.SG":         ("屬格單數",        "Genitive Singular",             "#dc2626"),
    "GEN.PL":         ("屬格複數",        "Genitive Plural",               "#dc2626"),
    "GEN/ABL.SG":     ("屬/從格單數",     "Genitive / Ablative Singular",  "#dc2626"),
    "GEN/DAT.SG":     ("屬/與格單數",     "Genitive / Dative Singular",    "#dc2626"),
    "GEN/DAT.PL":     ("屬/與格複數",     "Genitive / Dative Plural",      "#dc2626"),
    "GEN/LOC.DU":     ("屬/處格雙數",     "Genitive / Locative Dual",      "#dc2626"),
    "LOC":            ("處格",            "Locative",                      "#7c3aed"),
    "LOC.SG":         ("處格單數",        "Locative Singular",             "#7c3aed"),
    "LOC.SG.F":       ("處格單數(陰)",    "Locative Singular (f.)",        "#7c3aed"),
    "LOC.SG/ACC.PL":  ("處格單/業格複",   "Loc. Sg. / Acc. Pl.",           "#7c3aed"),
    "LOC.PL":         ("處格複數",        "Locative Plural",               "#7c3aed"),
    "LOC.PL.F":       ("處格複數(陰)",    "Locative Plural (f.)",          "#7c3aed"),
    "VOC.SG":         ("呼格單數",        "Vocative Singular",             "#db2777"),
    "VOC.SG/DU.F":    ("呼格單/雙(陰)",   "Vocative Sg. / Dual (f.)",      "#db2777"),
    "OBL.SG.F":       ("斜格單數(陰)",    "Oblique Singular (f.)",         "#9333ea"),
    "IND/NOM":        ("不變詞/敬禮詞",   "Indeclinable / Particle",       "#64748b"),
    "PL":             ("複數助詞",        "Plural Marker",                 "#6366f1"),
    "PL.V":           ("動詞複數",        "Plural Verb Marker",            "#be123c"),
    "HON":            ("尊稱詞尾",        "Honorific Suffix",              "#9333ea"),
    "EMPH":           ("強調助詞",        "Emphatic Particle",             "#64748b"),
    "POL":            ("禮貌助詞",        "Polite Marker",                 "#64748b"),
    "CONJ":           ("連詞/從句助詞",   "Conjunction / Clause Linker",   "#0d9488"),
    "REL":            ("定語/關係助詞",   "Relative / Attributive Marker", "#0d9488"),
    "NMLZ":           ("名詞化詞尾",      "Nominalizer",                   "#4f46e5"),
    "GER/ABS":        ("連續體/動副詞",   "Gerund / Absolutive",           "#0d9488"),
    "GER/PASS":       ("應當/被動助詞",   "Gerundive / Passive",           "#0d9488"),
    "ABS":            ("連續體/動副詞",   "Absolutive",                    "#0d9488"),
    "INF":            ("不定式",          "Infinitive",                    "#0d9488"),
    "POT":            ("能願助詞",        "Potential (Can)",               "#be123c"),
    "CAUS.V":         ("使役助詞",        "Causative / Optative",          "#be123c"),
    "PRES.1SG":       ("現在時一單",      "Present 1st Singular",          "#be123c"),
    "PRES.1PL":       ("現在時一複",      "Present 1st Plural",            "#be123c"),
    "PRES.2SG":       ("現在時二單",      "Present 2nd Singular",          "#be123c"),
    "PRES.2PL":       ("現在時二複",      "Present 2nd Plural",            "#be123c"),
    "PRES.3SG":       ("現在時三單",      "Present 3rd Singular",          "#be123c"),
    "PRES.3SG.MID":   ("現在時三單(中)",  "Present 3rd Sg. Middle",        "#be123c"),
    "PRES.3PL":       ("現在時三複",      "Present 3rd Plural",            "#be123c"),
    "FUT.1SG":        ("未來時一單",      "Future 1st Singular",           "#be123c"),
    "FUT.3SG":        ("未來時三單",      "Future 3rd Singular",           "#be123c"),
    "VERB.FIN":       ("動詞結尾",        "Literary Verb Final",           "#be123c"),
    "VERB.HON":       ("敬語動詞",        "Honorific Verb",                "#be123c"),
    "VERB.FUT":       ("未來時動詞",      "Future Verb",                   "#be123c"),
    "VERB.PERF":      ("完成時動詞",      "Perfective Verb",               "#be123c"),
    "VERB.PST":       ("過去時助詞",      "Past Auxiliary",                "#be123c"),
    "VERB.AUX":       ("動詞助詞",        "Verbal Auxiliary",              "#be123c"),
    "INFLECTED":      ("變格形",          "Inflected Form",                "#6366f1"),
    "OOV":            ("未收錄",          "Unlisted / OOV",                "#94a3b8"),
}

INDECLINABLES = {
    "namaḥ", "namas", "namo", "ca", "vā", "eva", "iva", "iti", "api", "tu", "hi",
    "na", "mā", "atha", "tathā", "yathā", "iha", "tatra", "yatra", "kutra",
    "oṃ", "om", "svāhā", "huṃ", "hūṃ", "phaṭ", "sādhu", "evam", "evaṃ",
}


def morph_display(tag: str, is_compound: bool = False) -> Tuple[str, str, str]:
    base_tag = tag.replace("CMPD/", "")
    zh, en, color = MORPH_META.get(base_tag, (base_tag, base_tag, "#6366f1"))
    if is_compound:
        return (f"複合詞·{zh}", f"Compound · {en}", "#7c3aed" if color == "#2563eb" else color)
    return (zh, en, color)


TAG_STRIP_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
CJK_SPAN_RE = re.compile(r"[\u4E00-\u9FFF][\u4E00-\u9FFF，、；：（）「」『』《》·．\-\s]{0,40}")
TIB_SPAN_RE = re.compile(r"[\u0F40-\u0FBC][\u0F00-\u0FFF\s]{1,60}")
CLAUSE_SPLIT_RE = re.compile(r"(?<=[।॥|。!?])\s+|\n+")

ZH_GRAMMAR_NOISE = {
    "陽", "陰", "中", "形", "動", "副", "代", "數", "感", "接", "前", "後",
    "陽性", "陰性", "中性", "形容詞", "動詞", "名詞", "副詞", "不變詞", "無變化詞",
    "單數", "複數", "主格", "業格", "具格", "與格", "從格", "屬格", "處格", "呼格",
    "巴利", "梵文", "梵語", "梵", "藏", "漢", "英", "見", "參見", "同", "亦作",
}


THAI_OR_MYANMAR_RE = re.compile(r"[\u0E00-\u0E7F\u1000-\u109F]")

# Exact section titles produced by pali_sanskrit_thai_english.mdx & burmese_pali_english.mdx
_UNIFIED_SECTION_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("Pāli → English & Sanskrit · Digital Pāḷi Dictionary", "en", "Digital Pāḷi Dictionary (DPD)"),
    ("Pāli → Thai & Sanskrit · PTS Bhumibol", "thai", "PTS Bhumibol (Pāli–Thai)"),
    ("Pāli → Thai & Sanskrit · E-Tipitaka", "thai", "E-Tipitaka (Pāli–Thai)"),
    ("Pāli → Thai · ThaiPaliNewGen", "thai", "ThaiPaliNewGen (Pāli–Thai)"),
    ("Sanskrit → Pāli & English Cognates · DPD", "en", "DPD (Sanskrit → Pāli Cognates)"),
    ("Thai → Pāli", "thai", "Thai → Pāli"),
    ("English → Pāli & Sanskrit · DPD", "_skip", ""),
    ("Pāli → Burmese & English · U Hote Sein", "myanmar", "U Hote Sein (Pāli–Burmese–EN)"),
    ("Burmese → English & Pāli · U Hote Sein", "myanmar", "U Hote Sein (Burmese–EN–Pāli)"),
    ("Burmese → English · Ornagai", "myanmar", "Ornagai (Burmese–EN)"),
    ("English → Burmese · MCF NLP", "_skip", ""),
    ("English → Burmese · Ornagai", "_skip", ""),
    ("Burmese & Pāli Equivalents · U Hote Sein", "_skip", ""),
)

_UNIFIED_SEC_RE = re.compile(
    "(?:" + "|".join(re.escape(title) for title, _, _ in _UNIFIED_SECTION_SPECS) + ")"
)
_UNIFIED_SEC_MAP: Dict[str, Tuple[str, str]] = {
    title: (bucket, label) for title, bucket, label in _UNIFIED_SECTION_SPECS
}
_DPD_SKT_RE = re.compile(r"\bSkt\s+([A-Za-zāīūṛṝḷḹṅñṭḍṇśṣṃḥ\-]{2,40})")


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    s = TAG_STRIP_RE.sub(" ", raw)
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return WS_RE.sub(" ", s).strip()


def classify_dict_bucket(dict_name: str, shard: str) -> str:
    low = (dict_name or "").lower()
    if any(k in low for k in ("myanmar", "burmese", "u hote sein", "ornagai", "緬")):
        return "myanmar"
    if any(k in low for k in ("thai", "bhumibol", "etipitaka", "泰")):
        return "thai"
    if _is_inflection_dict_name(low) or "dhātupāṭha" in low or "dhatupatha" in low:
        return "inflection"
    if any(k in low for k in ("佛光", "法相", "阿毗達磨", "天台", "法門名義", "岩波")):
        return "zh_commentary"
    if any(k in low for k in ("名義大集", "mahavyutpatti", "pentaglot", "四譯", "palimode", "梵英", "buddhism")):
        return "zh_multi"
    if shard == "buddhist_ref":
        return "zh_multi"
    return "en"


def _expand_unified_entry(shard_name: str, dname: str, hw: str, plain: str) -> List[dict]:
    """
    Split multi-section PTES (DPD + PTS Bhumibol + E-Tipitaka + ThaiPaliNewGen) and
    BPE (U Hote Sein) entries into dedicated English / Thai / Myanmar sub-entries,
    dropping colliding English->X reverse stubs.
    """
    matches = list(_UNIFIED_SEC_RE.finditer(plain))
    if not matches:
        return [{
            "shard": shard_name,
            "bucket": classify_dict_bucket(dname, shard_name),
            "dict": dname,
            "headword": hw,
            "plain_text": plain,
        }]

    out: List[dict] = []
    for idx, m in enumerate(matches):
        sec_title = m.group(0)
        bucket, label = _UNIFIED_SEC_MAP[sec_title]
        if bucket == "_skip":
            continue
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(plain)
        body = plain[start:end].strip(" |;")
        if not body:
            continue
        out.append({
            "shard": shard_name,
            "bucket": bucket,
            "dict": label,
            "headword": hw,
            "plain_text": body,
        })
    return out


def extract_sanskrit_cognates(entries: Sequence[dict]) -> List[str]:
    found: List[str] = []
    seen = set()
    for e in entries:
        if "dpd" not in (e.get("dict") or "").lower():
            continue
        for m in _DPD_SKT_RE.finditer(e.get("plain_text", "")):
            w = m.group(1).strip("- ,;.")
            if w and w.lower() not in seen:
                seen.add(w.lower())
                found.append(w)
                if len(found) >= 3:
                    return found
    return found


def extract_tibetan_equivalents(entries: Sequence[dict]) -> List[str]:
    found: List[str] = []
    seen = set()
    for e in entries:
        body = e.get("plain_text", "")
        for m in re.finditer(r"【藏】\s*([\u0F00-\u0FFF\s]{2,80})", body):
            t = m.group(1).strip().rstrip("། ")
            if t and t not in seen:
                seen.add(t)
                found.append(t)
        dlow = (e.get("dict") or "").lower()
        if not found and any(k in dlow for k in ("名義大集", "mahavyutpatti", "pentaglot", "四譯")):
            m = TIB_SPAN_RE.search(body)
            if m:
                t = m.group(0).strip().rstrip("། ")
                if t and t not in seen:
                    seen.add(t)
                    found.append(t)
    return found[:3]


def extract_zh_gloss(entries: Sequence[dict], fallback_label: str = "") -> str:
    candidates: List[str] = []

    def _clean(piece: str) -> List[str]:
        piece = to_trad_zh(piece)
        piece = re.sub(r"【[^】]{1,6}】", " ", piece)
        piece = re.sub(r"\([^)]{1,18}\)|（[^）]{1,18}）", "", piece)
        out = []
        for p in re.split(r"[，、；;。|/／\n]+", piece):
            p = p.strip(" ：:·．-—–「」『』《》")
            if not p or len(p) > 22 or p in ZH_GRAMMAR_NOISE:
                continue
            if re.search(r"[\u4E00-\u9FFF]", p):
                out.append(p)
        return out

    for e in entries:
        if e.get("bucket") in ("inflection", "thai", "myanmar"):
            continue
        m = re.search(r"【漢】\s*([^【\n]{1,60})", e.get("plain_text", ""))
        if m:
            candidates.extend(_clean(m.group(1)))

    for e in entries:
        if e.get("bucket") in ("inflection", "thai", "myanmar"):
            continue
        body = e.get("plain_text", "")
        if not re.search(r"[\u4E00-\u9FFF]", body):
            continue
        trimmed = re.sub(r"^【[^】]{1,40}】\s*", "", body)
        for m in CJK_SPAN_RE.finditer(trimmed[:240]):
            candidates.extend(_clean(m.group(0)))
        if len(candidates) >= 4:
            break

    uniq: List[str] = []
    seen = set()
    for c in candidates:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
        if len(uniq) >= 2:
            break
    return "／".join(uniq) if uniq else (f"[{fallback_label}]" if fallback_label else "")


def _clean_en_markup(raw: str) -> str:
    t = raw or ""
    t = re.sub(r"^【[^】]{1,45}】\s*,?\s*", "", t)
    t = re.sub(r"^(?:〔[^〕]{1,40}〕|〖[^〗]{1,25}〗|\[[^\]]{1,30}\]|[0-9]+>|>[○●•◆◇]|○|\s|,|:|-)+", "", t)
    t = re.sub(r"^[^\s,;:.]+(?:\s+〔[^〕]+〕)?(?:\s+\[[^\]]+\])?\s*:\s*", "", t)
    t = re.sub(r"[〔〕〖〗「」『』○●]", " ", t)
    # Trim DPD inline metadata tail (Skt / Gram / Root / Const / Comp / Syn) for crisp short glosses
    t = re.split(r"\s+(?:Skt\s+|Gram:|Root:|Const:|Comp:|Syn:|Ant:)", t, maxsplit=1)[0]
    t = re.sub(
        r"^(?:\([^)]{1,18}\)\s*|(?:prefix|sandhi|idiom|masc\.?|fem\.?|pron|card|pass|caus|comp|root|mfn\.|p\.p\.|adj\.?|adv\.?|ind\.?|ptp|ger|abs|inf|aor|fut|opt|imp|nt\.?|ad\.|mf\.|pl\.|sg\.|pr|pp|m\.|f\.|n\.)\b\s*[,;—\-]*\s*)+",
        "",
        t,
        flags=re.I,
    )
    return WS_RE.sub(" ", t).strip(" ,;:")


def extract_en_gloss(entries: Sequence[dict], fallback_label: str = "", lang: str = "sanskrit") -> str:
    if lang == "pali":
        preferred_order = ("digital pāḷi", "dpd", "pts", "palimode", "u hote sein", "monier", "macdonell", "bhsd", "梵英", "buddhism")
    else:
        preferred_order = ("monier", "macdonell", "bhsd", "梵英", "buddhism", "dpd", "digital pāḷi", "pts", "palimode")

    def _rank(e: dict) -> Tuple[int, int, int]:
        if e.get("bucket") in ("inflection", "thai"):
            return (99, 99, 0)
        dn = (e.get("dict") or "").lower()
        body = (e.get("plain_text") or "")[:140].lower()
        stub_pen = 1 if re.search(r"\bsee\.?\s*「?s\.v|\bn\.\s*of\s+a\b|\bname\s+of\s+a\b", body) else 0
        for idx, key in enumerate(preferred_order):
            if key in dn:
                return (stub_pen, idx, 0)
        if e.get("bucket") == "myanmar":
            return (stub_pen, 60, 0)
        return (stub_pen, 50, 0)

    for e in sorted(entries, key=_rank):
        if e.get("bucket") in ("inflection", "thai"):
            continue
        raw_txt = e.get("plain_text", "")
        if e.get("bucket") == "myanmar":
            # Pull clean English segment from U Hote Sein entries:
            # Pāli→Burmese–EN uses "— <English>", while Burmese→EN–Pāli starts with "<English> Pāli ..."
            m_en = re.search(r"—\s*([A-Za-z][^;।॥\u1000-\u109F]{2,90})", raw_txt)
            if m_en:
                body = _clean_en_markup(m_en.group(1))
            else:
                head_part = re.split(r"\bPāli\b", raw_txt, maxsplit=1)[0]
                body = _clean_en_markup(head_part)
                if not re.search(r"[A-Za-z]{3,}", body):
                    continue
        else:
            body = _clean_en_markup(raw_txt)
        if body and re.search(r"[A-Za-z]{3,}", body):
            return (body[:95].rstrip(" ,;:") + "…") if len(body) > 95 else body

    for e in entries:
        if e.get("bucket") not in ("inflection", "myanmar", "thai") and e.get("plain_text"):
            b = _clean_en_markup(e["plain_text"]) or e["plain_text"]
            return (b[:90] + "…") if len(b) > 90 else b

    if entries and entries[0].get("plain_text"):
        b = entries[0]["plain_text"]
        return (b[:90] + "…") if len(b) > 90 else b

    return f"[{fallback_label}]" if fallback_label else ""


def _short_en_gloss(s: str, max_len: int = 38) -> str:
    t = _clean_en_markup(s)
    t = re.split(r"[;。]|(?:\.\s+[A-Z])", t)[0].strip(" ,;:")
    return (t[:max_len].rstrip(" ,;:") + "…") if len(t) > max_len else t


def build_indic_exports(clause_orig: str, lp: dict, local_zh: str, local_en: str) -> dict:
    cols = len(lp["original"])
    header = "| " + " | ".join(lp["original"]) + " |"
    sep = "| " + " | ".join(["---"] * cols) + " |"
    rows = [
        "| " + " | ".join(lp["iast"]) + " |",
        "| " + " | ".join(lp["ipa"]) + " |",
        "| " + " | ".join(lp["grammar"]) + " |",
        "| " + " | ".join(lp["gloss_zh"]) + " |",
        "| " + " | ".join(lp["gloss_en"]) + " |",
    ]
    obsidian = (
        f"> [!quote] {clause_orig}\n\n"
        + "\n".join([header, sep] + rows)
        + f"\n\n- **繁體中文**：{local_zh}\n- **English**：{local_en}\n"
    )

    latex = (
        "\\begin{exe}\n  \\ex\n"
        f"  \\glll {' '.join(lp['iast'])} \\\\\n"
        f"        {' '.join(lp['grammar'])} \\\\\n"
        f"        {' '.join(lp['gloss_en'])} \\\\\n"
        f"  \\glt `{local_en}' / 「{local_zh}」\n"
        "\\end{exe}\n"
    )

    typst_items = ", ".join(
        f'("{o}", "{ia}", "{gr}", "{zh}", "{en}")'
        for o, ia, gr, zh, en in zip(
            lp["original"], lp["iast"], lp["grammar"], lp["gloss_zh"], lp["gloss_en"]
        )
    )
    typst = (
        f"// Śabdavidyā Indic Interlinear Gloss\n"
        f"#let gloss = ({typst_items})\n"
        f"// 繁中: {local_zh}\n"
        f"// EN: {local_en}\n"
    )
    return {"obsidian": obsidian, "latex": latex, "typst": typst}


class IndicAnalyzer:
    """O(1)-cached Sanskrit & Pāli philological analyzer for Tab 2 of Śabdavidyā."""

    def __init__(self, lookup: Any = None, data_dir: Optional[Path] = None):
        self.lookup_engine = lookup
        self.data_dir = Path(data_dir) if data_dir else DEFAULT_DATA_DIR
        self.splitter = IndicSplitter(data_dir=self.data_dir)
        self._shards: Dict[str, Tuple[sqlite3.Connection, dict, Dict[object, str]]] = {}
        self._open_shards()

    def _open_shards(self) -> None:
        mapping = {
            "sanskrit": self.data_dir / "dicts_sanskrit.sqlite",
            "pali": self.data_dir / "dicts_pali.sqlite",
            "buddhist_ref": self.data_dir / "dicts_buddhist_ref.sqlite",
        }
        for key, path in mapping.items():
            if not path.exists():
                continue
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
                self._shards[key] = (conn, schema, dict_map)
            except Exception:
                continue

    def _resolve_lang(self, lang_hint: str, tr: TranslitResult) -> str:
        if lang_hint in ("sanskrit", "pali"):
            return lang_hint
        if tr.lang_hint in ("sanskrit", "pali"):
            return tr.lang_hint
        if tr.source_script in ("burmese", "thai"):
            return "pali"
        return "sanskrit"

    def _shard_order(self, lang: str) -> Tuple[str, ...]:
        if lang == "pali":
            return ("pali", "buddhist_ref", "sanskrit")
        if lang == "sanskrit":
            return ("sanskrit", "buddhist_ref", "pali")
        return ("sanskrit", "pali", "buddhist_ref")

    @lru_cache(maxsize=4096)
    def _query_raw_entries(
        self,
        query_iast: str,
        lang: str = "sanskrit",
        limit: int = 25,
        raw_script: str = "",
    ) -> Tuple[dict, ...]:
        qnorm = norm_iast(query_iast)
        raw_clean = unicodedata.normalize("NFC", raw_script).strip(" \t\r\n।॥|.,;:!?။၊") if raw_script else ""
        if not qnorm and not raw_clean:
            return ()

        variants: List[str] = []
        if qnorm:
            variants.append(qnorm)
            for old_e, new_e in (("ṃ", "m"), ("m", "ṃ"), ("ḥ", "s"), ("s", "ḥ")):
                if qnorm.endswith(old_e):
                    variants.append(qnorm[:-1] + new_e)
        if raw_clean and THAI_OR_MYANMAR_RE.search(raw_clean) and raw_clean not in variants:
            variants.append(raw_clean)

        results: List[dict] = []
        seen_keys = set()

        def _append_rows(shard_name: str, rows: list, dict_map: dict, did_col: Optional[str]) -> None:
            for hw, body, dkey in rows:
                dname = dict_map.get(dkey, str(dkey or shard_name)) if did_col else str(dkey or shard_name)
                plain = strip_html(decode_db_text(body))
                if not plain:
                    continue
                for sub in _expand_unified_entry(shard_name, dname, str(hw), plain):
                    dedup = (sub["bucket"], sub["dict"], sub["headword"], sub["plain_text"][:60])
                    if dedup in seen_keys:
                        continue
                    seen_keys.add(dedup)
                    results.append(sub)

        for shard_name in self._shard_order(lang):
            if shard_name not in self._shards:
                continue
            conn, schema, dict_map = self._shards[shard_name]
            et, nc, hc, bc = schema["entry_table"], schema["norm_col"], schema["hw_col"], schema["body_col"]
            did_col, dname_col = schema["dict_id_col"], schema["dict_name_col"]
            if not bc:
                continue
            col_d = did_col or dname_col or "NULL"

            for v in variants:
                try:
                    rows = conn.execute(
                        f"SELECT {hc}, {bc}, {col_d} FROM {et} WHERE {nc} = ? LIMIT ?",
                        (v, limit),
                    ).fetchall()
                except Exception:
                    rows = []
                _append_rows(shard_name, rows, dict_map, did_col)

        # ASCII-folded fallback when user types diacritic-less Pāli/Sanskrit (e.g. nibbana -> nibbāna)
        if not results and qnorm and len(qnorm) >= 3 and qnorm.isascii():
            folded = ascii_fold(qnorm)
            for shard_name in self._shard_order(lang):
                if shard_name not in self._shards:
                    continue
                conn, schema, dict_map = self._shards[shard_name]
                et, hc, bc = schema["entry_table"], schema["hw_col"], schema["body_col"]
                did_col, dname_col = schema["dict_id_col"], schema["dict_name_col"]
                if not bc:
                    continue
                col_d = did_col or dname_col or "NULL"
                try:
                    rows = conn.execute(
                        f"SELECT {hc}, {bc}, {col_d} FROM {et} WHERE headword_ascii = ? LIMIT ?",
                        (folded, limit),
                    ).fetchall()
                except Exception:
                    rows = []
                _append_rows(shard_name, rows, dict_map, did_col)

        return tuple(results)

    @lru_cache(maxsize=2048)
    def _cross_link_zh_commentaries(self, zh_gloss: str, limit: int = 6) -> Tuple[dict, ...]:
        if not zh_gloss or zh_gloss.startswith("[") or "buddhist_ref" not in self._shards:
            return ()
        terms = [t.strip() for t in re.split(r"[／・、\s]+", zh_gloss) if len(t.strip()) >= 2]
        if not terms:
            return ()

        conn, schema, dict_map = self._shards["buddhist_ref"]
        et, nc, hc, bc = schema["entry_table"], schema["norm_col"], schema["hw_col"], schema["body_col"]
        did_col, dname_col = schema["dict_id_col"], schema["dict_name_col"]
        if not bc:
            return ()
        col_d = did_col or dname_col or "NULL"

        hits: List[dict] = []
        seen = set()
        for t in terms[:3]:
            try:
                rows = conn.execute(
                    f"SELECT {hc}, {bc}, {col_d} FROM {et} WHERE {nc} = ? LIMIT 4",
                    (t,),
                ).fetchall()
            except Exception:
                continue
            for hw, body, dkey in rows:
                dname = dict_map.get(dkey, str(dkey or "buddhist_ref")) if did_col else str(dkey or "buddhist_ref")
                if classify_dict_bucket(dname, "buddhist_ref") != "zh_commentary":
                    continue
                plain = strip_html(decode_db_text(body))
                dk = (dname, str(hw))
                if dk in seen:
                    continue
                seen.add(dk)
                hits.append({"dict": dname, "headword": str(hw), "plain_text": plain})
                if len(hits) >= limit:
                    return tuple(hits)
        return tuple(hits)

    def _get_verified(self, term_norm: str) -> Optional[dict]:
        if self.lookup_engine and hasattr(self.lookup_engine, "get_verified_term"):
            try:
                return self.lookup_engine.get_verified_term(term_norm)
            except Exception:
                return None
        return None

    def _enrich_component(self, comp: SplitComponent, lang: str, raw_script: str = "") -> dict:
        entries = list(self._query_raw_entries(comp.lemma, lang=lang, limit=20, raw_script=raw_script))
        if comp.surface != comp.lemma:
            surf_entries = self._query_raw_entries(comp.surface, lang=lang, limit=10)
            existing = {(e["bucket"], e["dict"], e["headword"]) for e in entries}
            for se in surf_entries:
                if (se["bucket"], se["dict"], se["headword"]) not in existing:
                    entries.append(se)

        tag = "IND/NOM" if comp.surface in INDECLINABLES else comp.morph_tag
        case_zh, case_en, color = morph_display(tag, is_compound=False)
        zh = extract_zh_gloss(entries, fallback_label=comp.lemma)
        en = extract_en_gloss(entries, fallback_label=comp.lemma, lang=lang)
        bo = extract_tibetan_equivalents(entries)
        skt = extract_sanskrit_cognates(entries) if lang == "pali" else []
        hk = iast_to_hk(comp.surface, is_pali=(lang == "pali"))
        ipa = iast_to_ipa(comp.surface)

        return {
            "original": comp.surface,
            "surface": comp.surface,
            "lemma": comp.lemma,
            "iast": comp.surface,
            "hk": hk,
            "ipa": ipa,
            "tag": tag,
            "case_zh": case_zh,
            "case_en": case_en,
            "color": color,
            "morph_note": comp.morph_note,
            "sandhi_after": comp.sandhi_after,
            "stem_candidates": [comp.lemma] if comp.lemma == comp.surface else [comp.surface, comp.lemma],
            "tibetan_equivalents": bo,
            "sanskrit_cognates": skt,
            "gloss_zh": zh,
            "gloss_en": en,
            "hits": len(entries),
            "has_reference": len(entries) > 0,
            "_raw_entries": entries,
        }

    @lru_cache(maxsize=4096)
    def _has_direct_script_entry(self, raw_script: str, lang: str = "pali") -> bool:
        raw_clean = unicodedata.normalize("NFC", raw_script).strip(" \t\r\n।॥|.,;:!?။၊") if raw_script else ""
        if not raw_clean or not THAI_OR_MYANMAR_RE.search(raw_clean):
            return False
        for shard_name in self._shard_order(lang):
            if shard_name not in self._shards:
                continue
            conn, schema, _ = self._shards[shard_name]
            et, nc = schema["entry_table"], schema["norm_col"]
            try:
                if conn.execute(f"SELECT 1 FROM {et} WHERE {nc} = ? LIMIT 1", (raw_clean,)).fetchone():
                    return True
            except Exception:
                continue
        return False

    def _is_known_myanmar_stem(self, cand_my: str, lang: str = "pali") -> bool:
        if self._has_direct_script_entry(cand_my, lang=lang):
            return True
        if not has_burmese_orthography(cand_my):
            cand_iast = norm_iast(transliterate_indic(cand_my, "burmese").iast)
            if cand_iast and cand_iast in self.splitter.stems:
                return True
        return False

    def _make_burmese_particle_comp(self, part: BurmeseParticle) -> dict:
        case_zh, case_en, color = morph_display(part.tag, is_compound=False)
        entry = {
            "shard": "pali",
            "bucket": "myanmar",
            "dict": "Burmese Grammar · 緬文語法助詞",
            "headword": part.form,
            "plain_text": f"[{part.tag}] {part.zh} — {part.en} ({part.note})",
        }
        return {
            "original": part.form,
            "surface": part.form,
            "lemma": part.form,
            "iast": part.form,
            "hk": part.form,
            "ipa": "",
            "tag": part.tag,
            "case_zh": case_zh,
            "case_en": case_en,
            "color": color,
            "morph_note": part.note,
            "sandhi_after": "",
            "stem_candidates": [part.form],
            "tibetan_equivalents": [],
            "sanskrit_cognates": [],
            "gloss_zh": part.zh,
            "gloss_en": part.en,
            "hits": 1,
            "has_reference": True,
            "_raw_entries": [entry],
        }

    def _enrich_burmese_stem(self, stem_my: str, lang: str) -> dict:
        stem_tr = transliterate_indic(stem_my, "burmese")
        stem_iast = norm_iast(stem_tr.iast)
        # Only query IAST alongside raw Myanmar if the stem looks like a real Pāli word (>=3 chars, no Burmese-only marks)
        query_iast = stem_iast if (not has_burmese_orthography(stem_my) and len(stem_iast) >= 3) else ""
        entries = list(self._query_raw_entries(query_iast, lang=lang, limit=20, raw_script=stem_my))
        tag = "STEM" if entries else "OOV"
        case_zh, case_en, color = morph_display(tag, is_compound=False)
        zh = extract_zh_gloss(entries, fallback_label=stem_my)
        en = extract_en_gloss(entries, fallback_label=stem_my, lang=lang)
        bo = extract_tibetan_equivalents(entries)
        skt = extract_sanskrit_cognates(entries) if lang == "pali" else []
        return {
            "original": stem_my,
            "surface": stem_my,
            "lemma": stem_my,
            "iast": stem_iast or stem_my,
            "hk": iast_to_hk(stem_iast, is_pali=True) if stem_iast else stem_my,
            "ipa": iast_to_ipa(stem_iast) if stem_iast else "",
            "tag": tag,
            "case_zh": case_zh,
            "case_en": case_en,
            "color": color,
            "morph_note": "Burmese/Pāli stem" if entries else "Burmese stem (unlisted)",
            "sandhi_after": "",
            "stem_candidates": [stem_my] + ([stem_iast] if query_iast and query_iast != stem_my else []),
            "tibetan_equivalents": bo,
            "sanskrit_cognates": skt,
            "gloss_zh": zh,
            "gloss_en": en,
            "hits": len(entries),
            "has_reference": len(entries) > 0,
            "_raw_entries": entries,
        }

    def _resolve_word_components(
        self,
        clean_iast: str,
        raw_script: str,
        lang: str,
    ) -> Tuple[SplitResult, List[dict], Optional[str]]:
        """
        Resolve a token into `(SplitResult, enriched_components, burmese_override_tag)`.
        Handles Burmese grammatical postposition/suffix splitting (e.g. မြတ်စွာဘုရားကို -> မြတ်စွာဘုရား + ကို)
        while preserving pure Pāli & Sanskrit analysis completely intact.
        """
        if raw_script and MYANMAR_RE.search(raw_script):
            raw_clean = clean_myanmar_token(raw_script)

            # 1. Direct standalone Burmese grammatical particle (e.g. user clicked chip `ကို`)
            standalone_part = get_burmese_particle(raw_clean)
            if standalone_part and (has_burmese_orthography(raw_clean) or clean_iast not in self.splitter.stems):
                pcomp = self._make_burmese_particle_comp(standalone_part)
                # Also attach any dictionary entries for this Myanmar form
                extra = list(self._query_raw_entries("", lang=lang, limit=10, raw_script=raw_clean))
                if extra:
                    pcomp["_raw_entries"].extend(extra)
                    pcomp["hits"] = len(pcomp["_raw_entries"])
                sr = SplitResult(
                    original_iast=raw_clean,
                    is_split=False,
                    components=[SplitComponent(surface=raw_clean, lemma=raw_clean, morph_tag=standalone_part.tag, morph_note=standalone_part.note)],
                    sandhi_notes=[],
                    display_hyphenated=raw_clean,
                )
                return sr, [pcomp], standalone_part.tag

            # 2. Check if Burmese postposition/suffix peeling applies:
            #    - Always try when word has Burmese-only orthography (unless whole word is already a known headword)
            #    - Also try on Pāli+Burmese hybrids (e.g. ဓမ္မကို) when Pāli splitter did not find an unsplit word
            try_burmese = has_burmese_orthography(raw_clean) and not self._has_direct_script_entry(raw_clean, lang=lang)
            pali_pre_res: Optional[SplitResult] = None
            if not try_burmese and not self._has_direct_script_entry(raw_clean, lang=lang):
                pali_pre_res = self.splitter.split_word(clean_iast, lang=lang)
                if pali_pre_res.is_split or (pali_pre_res.components and pali_pre_res.components[0].morph_tag == "OOV"):
                    try_burmese = True

            if try_burmese:
                bm = split_burmese_word(
                    raw_clean,
                    is_known_stem=lambda cand: self._is_known_myanmar_stem(cand, lang=lang),
                )
                if bm:
                    stem_my, particles, combined_tag = bm
                    stem_comp = self._enrich_burmese_stem(stem_my, lang=lang)
                    part_comps = [self._make_burmese_particle_comp(p) for p in particles]
                    all_comps = [stem_comp] + part_comps
                    disp = "-".join([stem_my] + [p.form for p in particles])
                    note = f"{stem_my} + {' + '.join(f'{p.form}({p.tag})' for p in particles)} (Burmese grammar)"
                    sr = SplitResult(
                        original_iast=disp,
                        is_split=True,
                        components=[
                            SplitComponent(surface=c["surface"], lemma=c["lemma"], morph_tag=c["tag"], morph_note=c["morph_note"])
                            for c in all_comps
                        ],
                        sandhi_notes=[note],
                        display_hyphenated=disp,
                    )
                    return sr, all_comps, combined_tag

            if pali_pre_res is not None:
                comps = [
                    self._enrich_component(c, lang=lang, raw_script=raw_script if not pali_pre_res.is_split else "")
                    for c in pali_pre_res.components
                ]
                return pali_pre_res, comps, None

        split_res = self._split_or_native(clean_iast, raw_script, lang=lang)
        comps = [
            self._enrich_component(c, lang=lang, raw_script=raw_script if not split_res.is_split else "")
            for c in split_res.components
        ]
        return split_res, comps, None

    def _split_or_native(self, clean_iast: str, raw_script: str, lang: str) -> SplitResult:
        # If user entered a native Thai/Burmese headword (e.g. นิพพาน, นิพฺพาน, နိဗ္ဗာန်, ပညာ)
        # that is NOT a direct IAST stem but IS an exact dictionary headword in its native script,
        # avoid bogus sandhi/compound splitting on the approximate transliteration.
        if raw_script and clean_iast not in self.splitter.stems and self._has_direct_script_entry(raw_script, lang=lang):
            return SplitResult(
                original_iast=clean_iast,
                is_split=False,
                components=[SplitComponent(surface=clean_iast, lemma=clean_iast, morph_tag="NOM/STEM", morph_note="native script headword")],
                sandhi_notes=[],
                display_hyphenated=clean_iast,
            )
        return self.splitter.split_word(clean_iast, lang=lang)

    def lookup_indic_rich(
        self,
        term: str,
        lang_hint: str = "auto",
        include_cross_refs: bool = True,
    ) -> dict:
        tr = transliterate_indic(term)
        lang = self._resolve_lang(lang_hint, tr)
        clean_iast = norm_iast(tr.iast)
        raw_script = term if THAI_OR_MYANMAR_RE.search(term or "") else ""

        verified = self._get_verified(clean_iast)
        split_res, comps, bm_tag = self._resolve_word_components(clean_iast, raw_script, lang=lang)

        buckets: Dict[str, List[dict]] = {
            "zh_multi": [],
            "en": [],
            "inflection": [],
            "thai": [],
            "myanmar": [],
            "zh_commentary": [],
        }
        seen_bucket = set()
        stem_candidates: List[str] = []
        tib_equivs: List[str] = []
        skt_cognates: List[str] = []

        for c in comps:
            if c["lemma"] not in stem_candidates:
                stem_candidates.append(c["lemma"])
            for t in c["tibetan_equivalents"]:
                if t not in tib_equivs:
                    tib_equivs.append(t)
            for sc in c.get("sanskrit_cognates", []):
                if sc not in skt_cognates:
                    skt_cognates.append(sc)
            for e in c["_raw_entries"]:
                b = e["bucket"]
                if b not in buckets:
                    continue
                hw_disp = (
                    f"{e['headword']} ← {c['surface']}"
                    if split_res.is_split and e["headword"].lower() != c["surface"]
                    else e["headword"]
                )
                key = (b, e["dict"], e["headword"], e["plain_text"][:50])
                if key in seen_bucket:
                    continue
                seen_bucket.add(key)
                buckets[b].append({
                    "dict": e["dict"],
                    "headword": hw_disp,
                    "plain_text": e["plain_text"],
                })

        en_prio = (
            ("digital pāḷi", "dpd", "pts", "palimode", "monier", "macdonell", "bhsd", "梵英", "buddhism")
            if lang == "pali"
            else ("monier", "macdonell", "bhsd", "梵英", "buddhism", "dpd", "digital pāḷi", "pts")
        )
        buckets["en"].sort(
            key=lambda item: next(
                (idx for idx, k in enumerate(en_prio) if k in (item["dict"] or "").lower()),
                50,
            )
        )
        th_prio = ("bhumibol", "e-tipitaka", "newgen", "thai → pāli")
        buckets["thai"].sort(
            key=lambda item: next(
                (idx for idx, k in enumerate(th_prio) if k in (item["dict"] or "").lower()),
                50,
            )
        )
        my_prio = ("u hote sein (pāli", "u hote sein (burmese", "burmese grammar", "pāli-myanmar", "ornagai")
        buckets["myanmar"].sort(
            key=lambda item: next(
                (idx for idx, k in enumerate(my_prio) if k in (item["dict"] or "").lower()),
                50,
            )
        )

        if bm_tag and split_res.is_split and comps:
            tag = bm_tag
            case_zh, case_en, _ = morph_display(tag, is_compound=False)
            stem_c = comps[0]
            part_tags = " + ".join(f"{c['surface']}({c['tag']})" for c in comps[1:])
            stem_zh = stem_c["gloss_zh"] if (stem_c["gloss_zh"] and not stem_c["gloss_zh"].startswith("[")) else ""
            best_zh = f"{stem_zh}（{case_zh}）" if stem_zh else f"{stem_c['surface']}（{case_zh}）"
            stem_en = _short_en_gloss(stem_c["gloss_en"], 64) or f"[{stem_c['surface']}]"
            best_en = f"{stem_en} [{tag}]"
            morph_note = f"{stem_c['surface']} + {part_tags}"
        elif split_res.is_split:
            final_c = comps[-1]
            tag = f"CMPD/{final_c['tag']}"
            case_zh, case_en, _ = morph_display(tag, is_compound=True)
            zh_parts = [c["gloss_zh"] for c in comps if c["gloss_zh"] and not c["gloss_zh"].startswith("[")]
            en_parts = [_short_en_gloss(c["gloss_en"]) for c in comps if c["gloss_en"]]
            best_zh = "・".join(zh_parts) if zh_parts else f"[{split_res.display_hyphenated}]"
            best_en = " + ".join(p for p in en_parts if p) or f"[{split_res.display_hyphenated}]"
            morph_note = "; ".join(split_res.sandhi_notes)
        else:
            c0 = comps[0] if comps else None
            tag = c0["tag"] if c0 else "OOV"
            case_zh, case_en, _ = morph_display(tag, is_compound=False)
            best_zh = c0["gloss_zh"] if c0 else f"[{clean_iast}]"
            best_en = c0["gloss_en"] if c0 else f"[{clean_iast}]"
            morph_note = c0["morph_note"] if c0 else ""

        if verified:
            best_zh = verified.get("gloss_zh") or best_zh
            best_en = verified.get("gloss_en") or best_en

        if include_cross_refs:
            for ch in self._cross_link_zh_commentaries(best_zh):
                key = ("zh_commentary", ch["dict"], ch["headword"], ch["plain_text"][:50])
                if key not in seen_bucket:
                    seen_bucket.add(key)
                    buckets["zh_commentary"].append(ch)

        comp_public = [{k: v for k, v in c.items() if k != "_raw_entries"} for c in comps]

        return {
            "query": split_res.display_hyphenated if bm_tag else clean_iast,
            "mode_tab": "indic",
            "lang": lang,
            "verified": verified,
            "best_zh": best_zh,
            "best_en": best_en,
            "morph": {"tag": tag, "case_zh": case_zh, "case_en": case_en, "note": morph_note},
            "is_compound_split": split_res.is_split,
            "display_hyphenated": split_res.display_hyphenated,
            "sandhi_notes": split_res.sandhi_notes,
            "components": comp_public,
            "stem_candidates": stem_candidates,
            "tibetan_equivalents": tib_equivs,
            "sanskrit_cognates": skt_cognates[:3],
            "entries": buckets,
        }

    def _analyze_token(self, orig_tok: str, iast_tok: str, lang: str) -> dict:
        clean_iast = norm_iast(iast_tok)
        hk = iast_to_hk(clean_iast, is_pali=(lang == "pali"))
        ipa = iast_to_ipa(clean_iast)
        verified = self._get_verified(clean_iast)
        raw_script = orig_tok if THAI_OR_MYANMAR_RE.search(orig_tok or "") else ""

        split_res, comps, bm_tag = self._resolve_word_components(clean_iast, raw_script, lang=lang)
        comp_public = [{k: v for k, v in c.items() if k != "_raw_entries"} for c in comps]

        if not split_res.is_split and comps:
            c0 = comps[0]
            zh = (verified or {}).get("gloss_zh") or c0["gloss_zh"]
            en = (verified or {}).get("gloss_en") or c0["gloss_en"]
            return {
                "original": orig_tok,
                "iast": clean_iast,
                "hk": hk,
                "ipa": ipa,
                "lemma": c0["lemma"],
                "display_form": c0["surface"] if bm_tag else clean_iast,
                "tag": c0["tag"],
                "case_zh": c0["case_zh"],
                "case_en": c0["case_en"],
                "color": c0["color"],
                "morph_note": c0["morph_note"],
                "stem_candidates": c0["stem_candidates"],
                "tibetan_equivalents": c0["tibetan_equivalents"],
                "gloss_zh": zh,
                "gloss_en": en,
                "hits": c0["hits"],
                "has_reference": bool(verified) or c0["has_reference"],
                "is_compound_split": False,
                "sandhi_notes": [],
                "components": comp_public,
            }

        if bm_tag and comps:
            stem_c = comps[0]
            tag = bm_tag
            case_zh, case_en, color = morph_display(tag, is_compound=False)
            stem_zh = stem_c["gloss_zh"] if (stem_c["gloss_zh"] and not stem_c["gloss_zh"].startswith("[")) else ""
            combined_zh = (verified or {}).get("gloss_zh") or (
                f"{stem_zh}（{case_zh}）" if stem_zh else f"{stem_c['surface']}（{case_zh}）"
            )
            stem_en = _short_en_gloss(stem_c["gloss_en"], 52) or f"[{stem_c['surface']}]"
            combined_en = (verified or {}).get("gloss_en") or f"{stem_en} [{tag}]"
            total_hits = sum(c["hits"] for c in comps)
            return {
                "original": orig_tok,
                "iast": clean_iast,
                "hk": hk,
                "ipa": ipa,
                "lemma": stem_c["lemma"],
                "display_form": split_res.display_hyphenated,
                "tag": tag,
                "case_zh": case_zh,
                "case_en": case_en,
                "color": color,
                "morph_note": "; ".join(split_res.sandhi_notes),
                "stem_candidates": [c["lemma"] for c in comps],
                "tibetan_equivalents": stem_c["tibetan_equivalents"][:3],
                "gloss_zh": combined_zh,
                "gloss_en": combined_en,
                "hits": total_hits,
                "has_reference": bool(verified) or total_hits > 0,
                "is_compound_split": True,
                "sandhi_notes": split_res.sandhi_notes,
                "components": comp_public,
            }

        final_c = comps[-1]
        tag = f"CMPD/{final_c['tag']}"
        case_zh, case_en, color = morph_display(tag, is_compound=True)

        zh_parts = [c["gloss_zh"] for c in comps if c["gloss_zh"] and not c["gloss_zh"].startswith("[")]
        en_parts = [p for p in (_short_en_gloss(c["gloss_en"]) for c in comps if c["gloss_en"]) if p]

        combined_zh = (verified or {}).get("gloss_zh") or (
            "・".join(zh_parts) if zh_parts else f"[{split_res.display_hyphenated}]"
        )
        combined_en = (verified or {}).get("gloss_en") or (
            " + ".join(en_parts) if en_parts else f"[{split_res.display_hyphenated}]"
        )
        if final_c["tag"] not in ("STEM", "NOM/STEM", "OOV", "IND/NOM"):
            combined_en = f"{combined_en} [{final_c['tag']}]"

        tib_equivs: List[str] = []
        for c in comps:
            for t in c["tibetan_equivalents"]:
                if t not in tib_equivs:
                    tib_equivs.append(t)

        total_hits = sum(c["hits"] for c in comps)
        return {
            "original": orig_tok,
            "iast": clean_iast,
            "hk": hk,
            "ipa": ipa,
            "lemma": split_res.display_hyphenated,
            "display_form": split_res.display_hyphenated,
            "tag": tag,
            "case_zh": case_zh,
            "case_en": case_en,
            "color": color,
            "morph_note": "; ".join(split_res.sandhi_notes)
            + (f" | final: {final_c['morph_note']}" if final_c["morph_note"] else ""),
            "stem_candidates": [c["lemma"] for c in comps],
            "tibetan_equivalents": tib_equivs[:3],
            "gloss_zh": combined_zh,
            "gloss_en": combined_en,
            "hits": total_hits,
            "has_reference": bool(verified) or total_hits > 0,
            "is_compound_split": True,
            "sandhi_notes": split_res.sandhi_notes,
            "components": comp_public,
        }

    def analyze(self, text: str, lang: str = "auto") -> dict:
        raw = (text or "").strip()
        if not raw:
            return {
                "transliteration": {},
                "script": "latin",
                "lang": "sanskrit",
                "indic_clauses": [],
                "missing_refs": [],
                "ai_tokens": 0,
            }

        tr_full = transliterate_indic(raw)
        resolved_lang = self._resolve_lang(lang, tr_full)

        raw_clauses = [c.strip() for c in CLAUSE_SPLIT_RE.split(raw) if c.strip()] or [raw]
        indic_clauses: List[dict] = []
        missing_refs: List[str] = []

        for ci, clause_orig in enumerate(raw_clauses, start=1):
            tr_c = transliterate_indic(clause_orig, source_script=tr_full.source_script)
            orig_words = [w for w in re.split(r"\s+", clause_orig) if w.strip("।॥|.,;:!?")]
            iast_words = [w for w in re.split(r"\s+", tr_c.iast.strip()) if w.strip("।॥|.,;:!?")]

            tokens: List[dict] = []
            n = max(len(orig_words), len(iast_words))
            for idx in range(n):
                ow = orig_words[idx] if idx < len(orig_words) else iast_words[idx]
                iw = iast_words[idx] if idx < len(iast_words) else transliterate_indic(ow, tr_full.source_script).iast
                tok = self._analyze_token(ow, iw, lang=resolved_lang)
                tokens.append(tok)
                if not tok["has_reference"]:
                    missing_refs.append(tok["iast"])

            lp = {
                "original": [t["original"] for t in tokens],
                "iast": [t["display_form"] for t in tokens],
                "hk": [t["hk"] for t in tokens],
                "ipa": [t["ipa"] for t in tokens],
                "grammar": [t["tag"] for t in tokens],
                "gloss_zh": [t["gloss_zh"] for t in tokens],
                "gloss_en": [_short_en_gloss(t["gloss_en"], 42) for t in tokens],
            }

            local_zh = " ".join(t["gloss_zh"] for t in tokens)
            local_en = " · ".join(_short_en_gloss(t["gloss_en"], 48) for t in tokens)
            lp["exports"] = build_indic_exports(clause_orig, lp, local_zh, local_en)

            indic_clauses.append({
                "index": ci,
                "original": clause_orig,
                "iast": tr_c.iast,
                "hk": tr_c.hk,
                "ipa": tr_c.ipa,
                "tokens": tokens,
                "leipzig": lp,
                "local_translation_zh": local_zh,
                "local_translation_en": local_en,
            })

        return {
            "transliteration": tr_full.to_dict(),
            "script": tr_full.source_script,
            "lang": resolved_lang,
            "indic_clauses": indic_clauses,
            "missing_refs": missing_refs,
            "ai_tokens": 0,
        }


if __name__ == "__main__":
    import sys
    import time

    t0 = time.perf_counter()
    analyzer = IndicAnalyzer()
    print(f"[Init] {(time.perf_counter()-t0)*1000:.1f} ms")
    sample = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else "प्रायः प्राकृतसक्तिरप्रतिबलप्रज्ञो जनः केवलम् ।"
    t1 = time.perf_counter()
    res = analyzer.analyze(sample, lang="sanskrit")
    cold = (time.perf_counter() - t1) * 1000
    t2 = time.perf_counter()
    _ = analyzer.analyze(sample, lang="sanskrit")
    hot = (time.perf_counter() - t2) * 1000
    print(f"[Analyze] cold={cold:.2f} ms | hot={hot:.2f} ms")
    for tok in res["indic_clauses"][0]["tokens"]:
        print(f"  {tok['original']:<26} -> {tok['display_form']:<32} [{tok['tag']:<13}] ZH:{tok['gloss_zh']} | EN:{tok['gloss_en']}")