#!/usr/bin/env python3
"""
File 7a (POS-Aware + Gatha + Nominalizer Disambiguation): Classical Tibetan Grammar Analyzer
- POS-aware noun vs. verb lookup (e.g. ཆོས་སྟོན -> 'teach/show', སྟོན་གྱི་དུས -> 'autumn')
- Context-aware disambiguation for པར / བར / པས / བས / པའི / བའི / པའོ / བའོ
- Phrase Case Bracketing (8 Cases + Adverbializer + Periphrastic VP fusion)
- 4-Stem Verb Transformation Indication (PRS/PST/FUT/IMP + ཐ་དད་པ་/ཐ་མི་དད་པ་)
- 4-Line Leipzig Interlinear Gloss + Obsidian / LaTeX / Typst exports
- Zero-token Local Skeleton Translation (Traditional Chinese & English)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from server.ocr_cleaner import clean_input
from server.tokenizer import TibetanTokenizer, Token
from server.lookup import LocalLookupEngine

ROOT_DIR = Path(__file__).resolve().parent.parent
GRAMMAR_KB_PATH = ROOT_DIR / "data" / "grammar_kb.json"

TENSE_LABELS = {
    "PRS": ("現在時", "ད་ལྟ་བ", "PRS"),
    "PST": ("過去時", "འདས་པ", "PST"),
    "FUT": ("未來時", "མ་འོངས་པ", "FUT"),
    "IMP": ("祈使式", "སྐུལ་ཚིག", "IMP"),
}

# Modal / periphrastic auxiliary verbs that take a preceding [V + པར/བར] complement
COMPLEMENT_AUX_VERBS = {
    "བྱ": ("FUT.OBL", "應當／將作", "should / to be done"),
    "བྱེད": ("PRS.CAUS", "正作／使之", "actively does / causes"),
    "བྱས": ("PST.CAUS", "已作／使之", "did / caused"),
    "འགྱུར": ("FUT.INCH", "將會成為", "will become"),
    "གྱུར": ("PST.INCH", "已成為", "became"),
    "འཚལ": ("DESID/OBL", "願／欲／應當", "wish / ought to"),
    "འདོད": ("DESID/ASSERT", "主張／欲", "assert / wish to"),
    "རིགས": ("OBL", "應理／合宜", "is logical / ought to"),
    "ནུས": ("POT", "能夠", "is able to"),
    "སྲིད": ("POSS", "可能", "may / is possible"),
    "གསུངས": ("QUOT.PST", "宣說", "taught / stated"),
    "བཤད": ("QUOT", "解說", "explained"),
    "ཤེས": ("EPIST", "了知", "know to be"),
    "མཐོང": ("PERC", "現見", "see to be"),
}

PRINTING_CONTEXT_WORDS = {"ཁང", "གཞི", "རྒྱག", "བརྐོས", "བསྐྲུན", "ཤིང", "སྣག", "དེབ"}

PARTICLE_SHORT_ZH = {
    "ERG": "作格／由",
    "GEN": "的",
    "LADON": "於／對",
    "DAT": "對／為",
    "LOC": "在／於",
    "ACC": "向／受",
    "COND": "若／時",
    "ABL": "從／自",
    "CVB.SEQ": "之後",
    "CAUS": "因為",
    "NMLZ_ADV": "地（副詞化）",
    "NMLZ_COMP": "（補語）",
    "NMLZ_GEN": "的（定語）",
    "NMLZ_FIN": "也（句末）",
    "VOC": "呼",
    "CONT": "而／即",
    "CONC": "雖然／亦",
    "FINAL": "（句末）",
    "CONJ": "與／和",
    "ALT_Q": "或／嗎",
    "SIM": "且／並",
    "QUOT": "云",
    "TOPIC": "至於",
    "INDEF": "一／願",
    "FOCUS": "唯／僅",
    "NOM": "者／之",
    "NEG_NPST": "不",
    "NEG_PST": "未／勿",
    "COP_NEG": "無／非",
    "COP": "是／有",
}

PARTICLE_SHORT_EN = {
    "ERG": "by/ERG",
    "GEN": "of",
    "LADON": "to/in",
    "DAT": "to/for",
    "LOC": "in/at",
    "ACC": "to/OBJ",
    "COND": "if/when",
    "ABL": "from",
    "CVB.SEQ": "after",
    "CAUS": "because",
    "NMLZ_ADV": "-ly (ADV)",
    "NMLZ_COMP": "to (COMP)",
    "NMLZ_GEN": "that/of",
    "NMLZ_FIN": "FIN",
    "VOC": "O!",
    "CONT": "and/thus",
    "CONC": "although/also",
    "FINAL": "FIN",
    "CONJ": "and",
    "ALT_Q": "or/Q",
    "SIM": "while/and",
    "QUOT": "QUOT",
    "TOPIC": "TOP",
    "INDEF": "a/IMP",
    "FOCUS": "only",
    "NOM": "NMLZ",
    "NEG_NPST": "not",
    "NEG_PST": "did-not",
    "COP_NEG": "not/without",
    "COP": "is/exists",
}


def tidy_en_gloss(raw: str) -> str:
    s = re.sub(r"\[[^\]]*\]?", "", raw).strip(" ;:,.-")
    if len(s) > 28:
        s = s[:28].rstrip() + "…"
    return s


class TibetanGrammarAnalyzer:
    def __init__(self, tokenizer: TibetanTokenizer | None = None, lookup: LocalLookupEngine | None = None) -> None:
        self.kb = json.loads(GRAMMAR_KB_PATH.read_text(encoding="utf-8"))
        self.tokenizer = tokenizer or TibetanTokenizer()
        self.lookup = lookup or LocalLookupEngine()

        self.role_meta: dict[str, dict] = {}
        for role, info in self.kb.get("cases", {}).items():
            self.role_meta[role] = info
        for role, info in self.kb.get("particles", {}).items():
            self.role_meta[role] = info

    def reload_kb(self) -> None:
        self.kb = json.loads(GRAMMAR_KB_PATH.read_text(encoding="utf-8"))

    def _enrich_token(self, tok: Token, prev_tok: dict | None, next_tok: Token | None = None) -> dict:
        if tok.is_punct:
            return {
                **tok.to_dict(),
                "pos": "PUNCT",
                "verb": None,
                "dict_summary": None,
                "grammar_note": None,
                "gloss_zh": "",
                "gloss_en": "",
                "leipzig_tag": "",
                "has_reference": True,
            }

        stem = tok.stem
        wylie = tok.wylie
        # Auto-recover a-chung (འ) elision if the འ form has stronger dictionary support
        if tok.affix and not stem.endswith("འ"):
            cand_a = stem + "འ"
            d_base = self.lookup.lookup_tibetan(stem, include_cross_refs=False)
            d_a = self.lookup.lookup_tibetan(cand_a, include_cross_refs=False)
            if d_a["hit_count"] > d_base["hit_count"]:
                stem = cand_a
                wylie = self.tokenizer._to_wylie(stem, tok.affix)

        # 1. Standalone particle
        if tok.is_particle:
            role = tok.particle_role
            meta = self.role_meta.get(role, {})
            prev_is_verb = bool(prev_tok and prev_tok.get("pos") == "VERB")
            refined_role = role
            if role == "ABL" and stem == "ནས" and prev_is_verb:
                refined_role = "CVB.SEQ"
            elif role == "LADON" and stem == "ན" and prev_is_verb:
                refined_role = "COND"
            elif role == "ERG" and prev_tok and prev_tok.get("stem") in ("པ", "བ"):
                refined_role = "CAUS"

            return {
                **tok.to_dict(),
                "stem": stem,
                "wylie": wylie,
                "pos": "PART",
                "particle_role": refined_role,
                "base_role": role,
                "verb": None,
                "dict_summary": {
                    "best_zh": PARTICLE_SHORT_ZH.get(refined_role, ""),
                    "best_en": PARTICLE_SHORT_EN.get(refined_role, ""),
                    "hit_count": 1,
                },
                "grammar_note": {
                    "role": refined_role,
                    "bo_name": meta.get("bo_name", ""),
                    "zh_name": meta.get("zh_name", ""),
                    "en_name": meta.get("en_name", ""),
                    "leipzig": meta.get("leipzig", refined_role),
                    "color": meta.get("color", "#64748b"),
                    "commentary_zh": meta.get("commentary_zh", ""),
                    "commentary_en": meta.get("commentary_en", ""),
                },
                "gloss_zh": PARTICLE_SHORT_ZH.get(refined_role, stem),
                "gloss_en": PARTICLE_SHORT_EN.get(refined_role, refined_role),
                "leipzig_tag": meta.get("leipzig", refined_role),
                "has_reference": True,
            }

        # 2. Check 4-stem verb paradigm
        verb_info = self.lookup.lookup_verb(stem) if (tok.is_verb_stem or "\u0F0B" not in stem) else None

        # Detect nominal context (e.g. སྟོན་གྱི་དུས -> GEN forces noun 'autumn' instead of verb 'teach')
        next_forces_noun = bool(
            next_tok and next_tok.is_particle and next_tok.particle_role in ("GEN", "CONJ")
        )
        is_verb_pos = bool(verb_info and not tok.affix and not next_forces_noun)

        if is_verb_pos and verb_info:
            prev_role = prev_tok.get("particle_role", "") if prev_tok else ""
            tenses = verb_info["matched_tenses"]
            if prev_role == "NEG_NPST":
                for t in ("PRS", "FUT"):
                    if t in tenses:
                        verb_info["primary_tense"] = t
                        verb_info["disambiguation_note"] = "Disambiguated by preceding མི་ (Present/Future negation)"
                        break
            elif prev_role == "NEG_PST":
                for t in ("PST", "IMP"):
                    if t in tenses:
                        verb_info["primary_tense"] = t
                        verb_info["disambiguation_note"] = "Disambiguated by preceding མ་ (Past/Prohibitive negation)"
                        break

            pt = verb_info["primary_tense"]
            zh_t, bo_t, _ = TENSE_LABELS.get(pt, (pt, pt, pt))
            tr = verb_info["transitivity"]
            tr_zh = "他動・自主" if tr == "ཐ་དད་པ་" else ("自動・非自主" if tr == "ཐ་མི་དད་པ་" else "未標")
            paradigm_str = " / ".join(
                f"{lbl}:{val or '—'}"
                for lbl, val in (
                    ("現", verb_info["present"]),
                    ("過", verb_info["past"]),
                    ("未", verb_info["future"]),
                    ("命", verb_info["imperative"]),
                )
            )
            verb_info["tense_zh"] = f"{zh_t}（{bo_t}）"
            verb_info["transitivity_zh"] = f"{tr}（{tr_zh}）" if tr != "unknown" else "—"
            verb_info["transformation_summary"] = (
                f"{zh_t} {bo_t} ({stem}) ← 原形 {verb_info['lemma']} ｜ {paradigm_str} ｜ {verb_info['transitivity_zh']}"
            )
        else:
            verb_info = None

        # 3. Dictionary lookup (POS-aware: prefers verb senses when in verbal position)
        lemma = verb_info["lemma"] if (is_verb_pos and verb_info) else ""
        dres = self.lookup.lookup_tibetan(
            stem, verb_lemma=lemma, prefer_verb=is_verb_pos, include_cross_refs=False
        )

        pos = "VERB" if is_verb_pos else "NOUN"
        best_zh = dres["best_zh"] or (verb_info.get("lemma", "") if verb_info else "")
        best_en = tidy_en_gloss(dres["best_en"]) if dres["best_en"] else ""

        affix_meta = self.role_meta.get(tok.affix_role, {}) if tok.affix_role else None
        leipzig = f"V.{verb_info['primary_tense']}" if pos == "VERB" and verb_info else "N"
        if tok.affix_role:
            leipzig += f"-{affix_meta.get('leipzig', tok.affix_role) if affix_meta else tok.affix_role}"

        return {
            **tok.to_dict(),
            "stem": stem,
            "wylie": wylie,
            "pos": pos,
            "verb": verb_info,
            "dict_summary": {
                "best_zh": best_zh,
                "best_en": best_en,
                "hit_count": dres["hit_count"],
                "verified": bool(dres["verified"]),
            },
            "affix_note": (
                {
                    "role": tok.affix_role,
                    "bo_name": affix_meta.get("bo_name", ""),
                    "zh_name": affix_meta.get("zh_name", ""),
                    "en_name": affix_meta.get("en_name", ""),
                    "color": affix_meta.get("color", "#d97706"),
                    "commentary_zh": affix_meta.get("commentary_zh", ""),
                    "commentary_en": affix_meta.get("commentary_en", ""),
                }
                if affix_meta
                else None
            ),
            "grammar_note": None,
            "gloss_zh": best_zh or f"[{stem}]",
            "gloss_en": best_en or f"[{stem}]",
            "leipzig_tag": leipzig,
            "has_reference": bool(dres["has_reference"] or verb_info),
        }

    def _disambiguate_nominalizer_particles(self, tokens: list[dict]) -> list[dict]:
        """
        Pass 2: Context-aware disambiguation for fused nominalizer+particle homographs:
          - པར / བར (NMLZ + ལ་དོན་ ར -> adverbializer / verbal complementizer, NOT 'print' or 'middle')
          - པས / བས (NMLZ + ERG ས -> causal converb 'because')
          - པའི / བའི (NMLZ + GEN འི -> relative clause / attributive)
          - པའོ / བའོ (NMLZ + FIN འོ -> declarative sentence final)
        """
        n = len(tokens)
        for i, t in enumerate(tokens):
            if t["is_punct"]:
                continue
            surf = t["surface"]
            prev = tokens[i - 1] if i > 0 and not tokens[i - 1]["is_punct"] else None
            nxt = tokens[i + 1] if i + 1 < n and not tokens[i + 1]["is_punct"] else None

            prev_is_pred = bool(
                prev and (prev["pos"] == "VERB" or prev.get("particle_role") in ("COP", "COP_NEG"))
            )
            nxt_is_pred = bool(
                nxt and (nxt["pos"] == "VERB" or nxt.get("particle_role") in ("COP", "COP_NEG"))
            )
            prev_is_gen = bool(
                prev and (prev.get("particle_role") == "GEN" or prev.get("affix_role") == "GEN")
            )

            # --- 1. པར / བར (pa-r / ba-r) ---
            if surf in ("པར", "བར"):
                is_printing = surf == "པར" and bool(nxt and nxt["stem"] in PRINTING_CONTEXT_WORDS)
                is_interval = surf == "བར" and (
                    prev_is_gen or bool(nxt and nxt["stem"] in ("དུ", "ལ", "ན", "སྐབས"))
                )
                if not is_printing and not is_interval and (prev_is_pred or nxt_is_pred or prev is not None):
                    is_aux_comp = bool(nxt and nxt["stem"] in COMPLEMENT_AUX_VERBS)
                    role = "NMLZ_COMP" if is_aux_comp else "NMLZ_ADV"
                    base_nom = "པ" if surf == "པར" else "བ"
                    zh_name = (
                        f"名詞化＋ལ་དོན་・補語標記（{base_nom}་＋ར་）"
                        if is_aux_comp
                        else f"名詞化＋ལ་དོན་・副詞化標記（{base_nom}་＋ར་）"
                    )
                    en_name = (
                        "Nominalizer + La-don (Verbal Complementizer)"
                        if is_aux_comp
                        else "Nominalizer + La-don (Adverbializer)"
                    )
                    t.update(
                        {
                            "stem": surf,
                            "affix": "ར",
                            "affix_role": "LADON",
                            "pos": "PART",
                            "is_particle": True,
                            "particle_role": role,
                            "base_role": "LADON",
                            "verb": None,
                            "leipzig_tag": "NMLZ-COMP" if is_aux_comp else "NMLZ-ADV",
                            "gloss_zh": PARTICLE_SHORT_ZH[role],
                            "gloss_en": PARTICLE_SHORT_EN[role],
                            "has_reference": True,
                            "grammar_note": {
                                "role": role,
                                "bo_name": f"{base_nom}་＋ར་（མིང་མཐའ་＋ལ་དོན་）",
                                "zh_name": zh_name,
                                "en_name": en_name,
                                "leipzig": "NMLZ-COMP" if is_aux_comp else "NMLZ-ADV",
                                "color": "#059669",
                                "commentary_zh": (
                                    f"此處 {surf} 為名詞化詞綴「{base_nom}་」與 ལ་དོན་「ར་」的合寫，並非獨立名詞"
                                    + ("（「印刷／模版」）。" if surf == "པར" else "（「中間」）。")
                                    + "接於動詞或否定存在詞（如 མེད་）後，構成副詞修飾（「…地」）或接於助動詞前構成動詞補語（如 གྲུབ་པར་འཚལ「願／應當成立」）。"
                                ),
                                "commentary_en": (
                                    f"Here {surf} is the fused nominalizer {base_nom} + la-don -r (NOT the noun "
                                    + ("'print'). " if surf == "པར" else "'interval'). ")
                                    + "After a verb/copula it forms an adverbial ('-ly / without') or a verbal complement before modal/auxiliary verbs."
                                ),
                            },
                        }
                    )
                    continue

            # --- 2. པས / བས (Causal Converb: པ/བ + ས) ---
            if surf in ("པས", "བས") and prev_is_pred:
                base_nom = "པ" if surf == "པས" else "བ"
                t.update(
                    {
                        "stem": surf,
                        "affix": "ས",
                        "affix_role": "ERG",
                        "pos": "PART",
                        "is_particle": True,
                        "particle_role": "CAUS",
                        "base_role": "ERG",
                        "verb": None,
                        "leipzig_tag": "NMLZ-CAUS",
                        "gloss_zh": PARTICLE_SHORT_ZH["CAUS"],
                        "gloss_en": PARTICLE_SHORT_EN["CAUS"],
                        "has_reference": True,
                        "grammar_note": {
                            "role": "CAUS",
                            "bo_name": f"{base_nom}་＋ས་（བྱེད་སྒྲ་རྒྱུ་མཚན་）",
                            "zh_name": f"原因副動詞（{surf}「因為…故」）",
                            "en_name": "Causal Converb ('because / since')",
                            "leipzig": "NMLZ-CAUS",
                            "color": "#d97706",
                            "commentary_zh": f"{base_nom}་（名詞化）＋ ས་（第三格作格）接於動詞後，表原因「因為…之故」。",
                            "commentary_en": f"Fused nominalizer {base_nom} + ergative -s after a predicate: causal converb ('because / since').",
                        },
                    }
                )
                continue

            # --- 3. པའི / བའི (Relative Clause / Attributive: པ/བ + འི) ---
            if surf in ("པའི", "བའི") and prev_is_pred:
                base_nom = "པ" if surf == "པའི" else "བ"
                t.update(
                    {
                        "stem": surf,
                        "affix": "འི",
                        "affix_role": "GEN",
                        "pos": "PART",
                        "is_particle": True,
                        "particle_role": "NMLZ_GEN",
                        "base_role": "GEN",
                        "verb": None,
                        "leipzig_tag": "NMLZ-GEN",
                        "gloss_zh": PARTICLE_SHORT_ZH["NMLZ_GEN"],
                        "gloss_en": PARTICLE_SHORT_EN["NMLZ_GEN"],
                        "has_reference": True,
                        "grammar_note": {
                            "role": "NMLZ_GEN",
                            "bo_name": f"{base_nom}་＋འི་（འབྲེལ་སྒྲ་）",
                            "zh_name": f"名詞化屬格・關係子句標記（{surf}「…的」）",
                            "en_name": "Nominalized Genitive / Relative Clause Linker",
                            "leipzig": "NMLZ-GEN",
                            "color": "#2563eb",
                            "commentary_zh": "將前方動詞短語名詞化並以第六格屬格連接後方中心名詞（「…的」）。",
                            "commentary_en": "Nominalizes the preceding predicate and links it attributively to the following noun.",
                        },
                    }
                )
                continue

            # --- 4. པའོ / བའོ (Sentence-final nominalizer) ---
            if surf in ("པའོ", "བའོ") and prev_is_pred:
                t.update(
                    {
                        "stem": surf,
                        "affix": "འོ",
                        "affix_role": "FINAL",
                        "pos": "PART",
                        "is_particle": True,
                        "particle_role": "NMLZ_FIN",
                        "base_role": "FINAL",
                        "verb": None,
                        "leipzig_tag": "NMLZ-FIN",
                        "gloss_zh": PARTICLE_SHORT_ZH["NMLZ_FIN"],
                        "gloss_en": PARTICLE_SHORT_EN["NMLZ_FIN"],
                        "has_reference": True,
                    }
                )
        return tokens

    def _chunk_phrases(self, tokens: list[dict]) -> list[dict]:
        """
        Group tokens into Classical Tibetan right-edge phrases:
          - NP + Case Particle (ERG, GEN, LADON, ABL, TOPIC)
          - Adverbial Phrase (... + མེད་ + པར)
          - Unified Periphrastic Verb Phrase (V + པར/བར + AUX, e.g. གྲུབ་པར་འཚལ)
          - Unmarked NP (Case 1 ABS)
        """
        phrases: list[dict] = []
        buf: list[dict] = []

        def flush_buf(role: str, label_zh: str, label_en: str, color: str, case_info: dict | None = None) -> None:
            if not buf:
                return
            phrases.append(
                {
                    "role": role,
                    "label_zh": label_zh,
                    "label_en": label_en,
                    "color": color,
                    "case_info": case_info,
                    "tokens": list(buf),
                    "tibetan": "་".join(t["surface"] for t in buf if not t["is_punct"]),
                    "wylie": " ".join(t["wylie"] for t in buf if not t["is_punct"]),
                }
            )
            buf.clear()

        n = len(tokens)
        i = 0
        while i < n:
            t = tokens[i]
            if t["is_punct"]:
                flush_buf("ABS", "第一格・體性／主賓語", "Case 1 · Absolutive", "#475569")
                i += 1
                continue

            # Check for [COP / COP_NEG + པར/བར] adverbial modifier (e.g. ལྟོས་པ་ + མེད་ + པར)
            if (
                t["pos"] == "PART"
                and t.get("particle_role") in ("COP", "COP_NEG")
                and i + 1 < n
                and tokens[i + 1].get("particle_role") in ("NMLZ_ADV", "NMLZ_COMP")
            ):
                buf.append(t)
                buf.append(tokens[i + 1])
                flush_buf(
                    "ADV",
                    "副詞短語（ལ་དོན་ པ་＋ར་ 副詞化）",
                    "Adverbial Phrase (NMLZ + La-don)",
                    "#059669",
                    tokens[i + 1].get("grammar_note"),
                )
                i += 2
                continue

            # Fused case suffix on a noun
            if t["pos"] != "PART" and t.get("affix_role") in ("ERG", "GEN", "LADON", "CONC", "FINAL", "ALT_Q"):
                buf.append(t)
                r = t["affix_role"]
                meta = self.role_meta.get(r, {})
                flush_buf(
                    r,
                    meta.get("zh_name", r),
                    f"{meta.get('case_no', '')} · {meta.get('en_name', r)}".strip(" ·"),
                    meta.get("color", "#d97706"),
                    t.get("affix_note"),
                )
                i += 1
                continue

            # Standalone particle
            if t["pos"] == "PART":
                r = t["particle_role"]
                if r in ("NEG_NPST", "NEG_PST"):
                    flush_buf("ABS", "第一格・體性／主賓語", "Case 1 · Absolutive", "#475569")
                    buf.append(t)
                    i += 1
                    continue

                if r == "NMLZ_ADV":
                    buf.append(t)
                    flush_buf(
                        "ADV",
                        "副詞短語（ལ་དོན་ པ་/བ་＋ར་ 副詞化）",
                        "Adverbial Phrase (NMLZ-ADV)",
                        "#059669",
                        t.get("grammar_note"),
                    )
                    i += 1
                    continue

                if r == "NMLZ_GEN":
                    buf.append(t)
                    flush_buf(
                        "GEN",
                        "第六格屬格・關係子句（…的）",
                        "Case 6 · Relative Clause (NMLZ-GEN)",
                        "#2563eb",
                        t.get("grammar_note"),
                    )
                    i += 1
                    continue

                if r in (
                    "ERG", "GEN", "LADON", "ABL", "TOPIC", "CONJ", "CAUS",
                    "COND", "CVB.SEQ", "CONT", "CONC", "FINAL", "NMLZ_FIN", "QUOT", "SIM", "ALT_Q",
                ):
                    buf.append(t)
                    meta = self.role_meta.get(t.get("base_role", r), {})
                    if r == "CVB.SEQ":
                        lbl_zh, lbl_en = "順序副動詞（ནས་「…之後」）", "Sequential Converb ('after doing')"
                    elif r == "COND":
                        lbl_zh, lbl_en = "條件／時間子句（ན་「若…時」）", "Conditional / Temporal ('if / when')"
                    elif r == "CAUS":
                        lbl_zh, lbl_en = "原因副動詞（པས་「因為…」）", "Causal Converb ('because')"
                    else:
                        lbl_zh = meta.get("zh_name", r)
                        lbl_en = f"{meta.get('case_no', '')} · {meta.get('en_name', r)}".strip(" ·")
                    flush_buf(r, lbl_zh, lbl_en, meta.get("color", "#0891b2"), t.get("grammar_note"))
                    i += 1
                    continue

                if r in ("COP", "COP_NEG"):
                    flush_buf("ABS", "第一格・體性／主賓語", "Case 1 · Absolutive", "#475569")
                    buf.append(t)
                    meta = self.role_meta.get(r, {})
                    flush_buf("VP", meta.get("zh_name", "繫詞謂語"), meta.get("en_name", "Copula Predicate"), "#16a34a", t.get("grammar_note"))
                    i += 1
                    continue

                buf.append(t)
                i += 1
                continue

            # Verb token: check for Periphrastic [V + པར/བར + AUX] construction
            if t["pos"] == "VERB":
                if not (len(buf) == 1 and buf[0].get("particle_role") in ("NEG_NPST", "NEG_PST")):
                    flush_buf("ABS", "第一格・體性／主賓語", "Case 1 · Absolutive", "#475569")
                buf.append(t)

                # Case A: V + པར/བར + Modal/Auxiliary Verb
                if (
                    i + 2 < n
                    and tokens[i + 1].get("particle_role") in ("NMLZ_COMP", "NMLZ_ADV")
                    and tokens[i + 2]["stem"] in COMPLEMENT_AUX_VERBS
                ):
                    comp_tok = tokens[i + 1]
                    aux_tok = tokens[i + 2]
                    buf.append(comp_tok)
                    buf.append(aux_tok)
                    i += 2
                    if i + 1 < n and tokens[i + 1].get("particle_role") in ("FINAL", "NMLZ_FIN"):
                        buf.append(tokens[i + 1])
                        i += 1
                    aux_tag, aux_zh, aux_en = COMPLEMENT_AUX_VERBS[aux_tok["stem"]]
                    v = t.get("verb")
                    flush_buf(
                        "VP",
                        f"複合動詞謂語（V＋{comp_tok['surface']}＋{aux_tok['stem']}：{aux_zh}）",
                        f"Periphrastic Verb ({aux_tag}: {aux_en})",
                        "#be123c",
                        {"verb": v, "aux": aux_tok.get("verb")},
                    )
                    i += 1
                    continue

                # Case B: V + པར/བར (Adverbialized verb modifying a following non-aux verb)
                if i + 1 < n and tokens[i + 1].get("particle_role") == "NMLZ_ADV":
                    buf.append(tokens[i + 1])
                    flush_buf(
                        "ADV",
                        f"副詞化動詞短語（V＋{tokens[i + 1]['surface']}）",
                        "Adverbialized Verb Phrase (V + NMLZ-ADV)",
                        "#059669",
                        tokens[i + 1].get("grammar_note"),
                    )
                    i += 2
                    continue

                # Case C: Standard finite verb (+ optional trailing FINAL particle)
                if i + 1 < n and tokens[i + 1].get("particle_role") in ("FINAL", "NMLZ_FIN"):
                    buf.append(tokens[i + 1])
                    i += 1
                v = t["verb"]
                tense_zh = v["tense_zh"] if v else "動詞"
                tr_zh = v["transitivity_zh"] if v else ""
                flush_buf(
                    "VP",
                    f"動詞謂語・{tense_zh} {tr_zh}".strip(),
                    f"Verb ({v['primary_tense'] if v else 'V'} ← {v['lemma'] if v else t['stem']})",
                    "#be123c",
                    {"verb": v},
                )
                i += 1
                continue

            buf.append(t)
            i += 1

        flush_buf("ABS", "第一格・體性／主賓語", "Case 1 · Absolutive", "#475569")

        # Post-pass: Contextually refine ABS (Subject vs Object) and LADON (DAT vs LOC)
        has_erg = any(p["role"] == "ERG" for p in phrases)
        has_abs = any(p["role"] == "ABS" for p in phrases)
        vp = next((p for p in phrases if p["role"] == "VP"), None)
        vp_is_vt = bool(
            vp and any((t.get("verb") or {}).get("transitivity") == "ཐ་དད་པ་" for t in vp["tokens"])
        )

        for p in phrases:
            if p["role"] == "ABS":
                if has_erg or vp_is_vt:
                    p["sub_role"] = "OBJ"
                    p["label_zh"] = "第一格・直接受詞（受事）"
                    p["label_en"] = "Case 1 · Absolutive (Direct Object)"
                else:
                    p["sub_role"] = "SUBJ"
                    p["label_zh"] = "第一格・主語（無標記）"
                    p["label_en"] = "Case 1 · Absolutive (Subject)"
            elif p["role"] == "LADON":
                if has_erg and has_abs and vp_is_vt:
                    p["sub_role"] = "DAT"
                    p["label_zh"] = "ལ་དོན་・第四格為格（對象／受益者）"
                    p["label_en"] = "Case 4 · Dative / Recipient (ལ་དོན་)"
                elif vp and any(t["stem"] in ("ཡོད", "མེད", "གནས", "བཞུགས") for t in vp["tokens"]):
                    p["sub_role"] = "LOC"
                    p["label_zh"] = "ལ་དོན་・第七格依格（處所「在…」）"
                    p["label_en"] = "Case 7 · Locative (ལ་དོན་)"
                else:
                    p["sub_role"] = "LADON"

        return phrases

    def _build_local_skeleton(self, phrases: list[dict]) -> tuple[str, str]:
        """Zero-token deterministic SOV -> Traditional Chinese & English skeleton translation."""
        def phrase_text(p: dict, lang: str) -> str:
            key = "gloss_zh" if lang == "zh" else "gloss_en"
            toks = [t for t in p["tokens"] if not t["is_punct"] and t.get("particle_role") not in ("FINAL", "NMLZ_FIN")]

            # Periphrastic VP: [V + པར/བར + AUX]
            if (
                p["role"] == "VP"
                and len(toks) >= 3
                and toks[-2].get("particle_role") in ("NMLZ_COMP", "NMLZ_ADV")
                and toks[-1]["stem"] in COMPLEMENT_AUX_VERBS
            ):
                main_v = toks[0]
                _, aux_zh, aux_en = COMPLEMENT_AUX_VERBS[toks[-1]["stem"]]
                if lang == "zh":
                    return f"{aux_zh}{main_v.get('gloss_zh', main_v['stem'])}"
                return f"{aux_en} {main_v.get('gloss_en', main_v['stem'])}"

            # [... + མེད་ + པར] adverbial phrase
            if (
                p["role"] == "ADV"
                and len(toks) >= 2
                and toks[-1].get("particle_role") == "NMLZ_ADV"
                and toks[-2].get("stem") == "མེད"
            ):
                inner = toks[:-2]
                if lang == "zh":
                    inner_s = "".join(t.get("gloss_zh", "") for t in inner)
                    return f"無{inner_s}地" if inner_s else "無…地"
                inner_s = " ".join(t.get("gloss_en", "") for t in inner)
                return f"without {inner_s}".strip()

            parts = []
            for t in toks:
                if t["pos"] == "PART" and t["particle_role"] in ("ERG", "LADON", "ABL", "TOPIC", "NMLZ_COMP"):
                    continue
                val = t.get(key, "").strip()
                if t["pos"] == "VERB" and t.get("verb"):
                    t_tag = t["verb"]["primary_tense"]
                    val = f"{val}[{TENSE_LABELS[t_tag][0] if lang == 'zh' else t_tag}]"
                if val:
                    parts.append(val)
            return ("" if lang == "zh" else " ").join(parts)

        agents, modifiers, recipients, objs, verbs, others = [], [], [], [], [], []
        for p in phrases:
            r = p["role"]
            zh = phrase_text(p, "zh")
            en = phrase_text(p, "en")
            if not zh and not en:
                continue
            if r == "ERG":
                agents.append((zh, en))
            elif r == "ADV":
                modifiers.append((zh, en))
            elif r == "LADON":
                sub = p.get("sub_role", "LADON")
                prep_zh = "對" if sub == "DAT" else ("在" if sub == "LOC" else "於")
                prep_en = "toward/for" if sub == "DAT" else ("in/at" if sub == "LOC" else "to/at")
                recipients.append((f"{prep_zh}{zh}", f"{prep_en} {en}"))
            elif r == "ABL":
                recipients.append((f"從{zh}", f"from {en}"))
            elif r == "ABS":
                if p.get("sub_role") == "SUBJ" and not agents:
                    agents.append((zh, en))
                else:
                    objs.append((zh, en))
            elif r == "VP":
                verbs.append((zh, en))
            else:
                others.append((zh, en))

        zh_seq = [x[0] for x in agents + others + modifiers + recipients + verbs + objs]
        en_seq = [x[1] for x in agents + verbs + objs + recipients + modifiers + others]

        zh_out = " ".join(zh_seq).strip()
        en_out = " ".join(en_seq).strip()
        if zh_out and not zh_out.endswith("。"):
            zh_out += "。"
        if en_out and not en_out.endswith("."):
            en_out += "."
        return zh_out, en_out

    def _build_leipzig(self, tokens: list[dict], local_zh: str, local_en: str) -> dict:
        bo_cells, wy_cells, gr_cells, zh_cells, en_cells = [], [], [], [], []
        for t in tokens:
            if t["is_punct"]:
                continue
            if t.get("affix") and t["pos"] != "PART":
                bo_cells.append(f"{t['stem']}-{t['affix']}")
                wy_cells.append(t["wylie"].replace(" -", "-"))
            else:
                bo_cells.append(t["surface"])
                wy_cells.append(t["wylie"])
            gr_cells.append(t["leipzig_tag"] or t["pos"])
            zh_cells.append(t["gloss_zh"] or t["surface"])
            en_cells.append(t["gloss_en"] or t["surface"])

        ex_bo = " ".join(bo_cells)
        ex_wy = " ".join(wy_cells)
        ex_gr = " ".join(gr_cells)
        ex_zh = " ".join(zh_cells)
        ex_en = " ".join(en_cells)

        obsidian = (
            "```gloss\n"
            f"\\ex {ex_bo}\n"
            f"\\gla {ex_wy}\n"
            f"\\glb {ex_gr}\n"
            f"\\glc {ex_zh} / {ex_en}\n"
            f"\\ft {local_zh} | {local_en}\n"
            "```"
        )
        latex = (
            "\\ex\n\\begingl\n"
            f"\\gla {ex_bo} //\n"
            f"\\glb {ex_wy} //\n"
            f"\\glc {ex_gr} //\n"
            f"\\glft {local_zh} ({local_en}) //\n"
            "\\endgl\n\\xe"
        )
        typst = (
            '#import "@preview/leipzig-glossing:0.5.0": example\n'
            "#example(\n"
            f'  header: [{ex_bo}],\n'
            f'  source: "{ex_wy}",\n'
            f'  morphemes: "{ex_gr}",\n'
            f'  translation: "{local_zh} / {local_en}",\n'
            ")"
        )
        return {
            "tibetan": bo_cells,
            "wylie": wy_cells,
            "grammar": gr_cells,
            "gloss_zh": zh_cells,
            "gloss_en": en_cells,
            "exports": {"obsidian": obsidian, "latex": latex, "typst": typst},
        }

    def analyze(self, raw_text: str) -> dict:
        cleaned = clean_input(raw_text)

        if cleaned.script != "tibetan":
            indic = self.lookup.lookup_indic(cleaned.cleaned_text)
            return {
                "mode": cleaned.mode,
                "script": cleaned.script,
                "clean": cleaned.to_dict(),
                "clauses": [],
                "indic_lookup": indic,
                "missing_refs": [] if indic["has_reference"] else [cleaned.cleaned_text],
                "ai_tokens_used": 0,
            }

        analyzed_clauses = []
        all_missing: list[str] = []

        for idx, clause_text in enumerate(cleaned.clauses, start=1):
            raw_tokens = self.tokenizer.tokenize_clause(clause_text)
            enriched: list[dict] = []
            for ti, tok in enumerate(raw_tokens):
                nxt = raw_tokens[ti + 1] if ti + 1 < len(raw_tokens) else None
                enriched.append(self._enrich_token(tok, enriched[-1] if enriched else None, nxt))

            # Pass 2: Context-aware disambiguation for པར / བར / པས / བས / པའི / བའི
            enriched = self._disambiguate_nominalizer_particles(enriched)

            for et in enriched:
                if not et["has_reference"] and et["stem"] not in all_missing:
                    all_missing.append(et["stem"])

            phrases = self._chunk_phrases(enriched)
            local_zh, local_en = self._build_local_skeleton(phrases)
            leipzig = self._build_leipzig(enriched, local_zh, local_en)

            analyzed_clauses.append(
                {
                    "index": idx,
                    "tibetan": clause_text,
                    "tokens": enriched,
                    "phrases": phrases,
                    "leipzig": leipzig,
                    "local_translation_zh": local_zh,
                    "local_translation_en": local_en,
                }
            )

        return {
            "mode": cleaned.mode,
            "script": "tibetan",
            "clean": cleaned.to_dict(),
            "clauses": analyzed_clauses,
            "missing_refs": all_missing,
            "ai_tokens_used": 0,
        }


if __name__ == "__main__":
    analyzer = TibetanGrammarAnalyzer()
    for sample in (
        "ལྟོས་པ་མེད་པར་གྲུབ་པར་འཚལ།",
        "ཆོས་སྟོན།",
        "སྟོན་གྱི་དུས།",
        "བྱང་ཆུབ་སེམས་དཔས་སེམས་ཅན་ཐམས་ཅད་ལ་སྙིང་རྗེ་བསྒོམས་སོ།",
    ):
        out = analyzer.analyze(sample)
        c = out["clauses"][0]
        print(f"\n================ {c['tibetan']} ================")
        for p in c["phrases"]:
            print(f"  [{p['tibetan']}]  ->  {p['label_zh']}  |  {p['label_en']}")
            for t in p["tokens"]:
                if t.get("verb"):
                    print(f"      ↳ Verb: {t['verb']['transformation_summary']}")
        lp = c["leipzig"]
        print("  GRM:", " | ".join(lp["grammar"]))
        print("  ZH :", " | ".join(lp["gloss_zh"]))
        print("  EN :", " | ".join(lp["gloss_en"]))
        print("  Local 繁中:", c["local_translation_zh"])
        print("  Local EN  :", c["local_translation_en"])