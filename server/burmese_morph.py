#!/usr/bin/env python3
"""
Śabdavidyā — server/burmese_morph.py
Zero-token Burmese (Myanmar) grammatical postposition & suffix splitter for Burmese Nissaya
and mixed Pāli–Burmese Buddhist texts (e.g., မြတ်စွာဘုရားကို -> မြတ်စွာဘုရား + ကို).

Guarantees:
- Never alters pure Pāli words in Myanmar script (e.g. နမော, တဿ, ဘဂဝတော, သမ္မာသမ္ဗုဒ္ဓဿ, ဂစ္ဆာမိ).
- Preserves the longest dictionary-attested compound stem (e.g. မြတ်စွာဘုရား, သံဃာတော်, တရားတော်).
- Supplies accurate built-in philological glosses & Leipzig tags for Burmese grammatical particles.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

MYANMAR_RE = re.compile(r"[\u1000-\u109F]")
# Characters/medials/marks used in Burmese orthography but absent from pure Pāli in Myanmar script
BURMESE_ONLY_RE = re.compile(r"[\u103A\u1037\u1038\u103B\u103C\u103D\u103E\u1032\u104C\u104D\u104E\u104F]")
MY_PUNCT_STRIP = " \t\r\n।॥|.,;:!?။၊()[]{}「」『』\"'‘’“”-"


@dataclass(frozen=True)
class BurmeseParticle:
    form: str
    tag: str
    zh: str
    en: str
    note: str
    kind: str  # "case" | "case_short" | "gen_or_fin" | "case_or_verb" | "verb" | "verb_aux" | "emph" | "pl" | "hon" | "nmlz"


# Ordered longest-first at matching time so compound particles never half-peel
BURMESE_PARTICLES: Tuple[BurmeseParticle, ...] = (
    # Multi-syllable case / purposive / conjunction / verb markers
    BurmeseParticle("အလို့ငှာ", "BEN", "為了／目的助詞", "for the sake of (purposive)", "Burmese purposive postposition", "case"),
    BurmeseParticle("သော်လည်း", "CONJ", "雖然／然而", "although / even though", "Burmese concessive conjunction", "verb"),
    BurmeseParticle("တော်မူ", "VERB.HON", "敬語動詞助詞", "honorific verb auxiliary", "Burmese honorific verbal auxiliary", "verb_aux"),
    BurmeseParticle("လတ္တံ့", "VERB.FUT", "將來時助詞", "will / shall (literary future)", "Burmese literary future marker", "verb"),
    BurmeseParticle("အတွက်", "BEN", "為了／關於", "for / on account of", "Burmese benefactive postposition", "case"),
    BurmeseParticle("သဖြင့်", "CONJ", "因為／由於", "because / by reason of", "Burmese causal clause marker", "verb"),
    BurmeseParticle("ကြောင့်", "CAUS", "因為／由於", "because of (causal)", "Burmese causal postposition", "case"),
    BurmeseParticle("အဖို့", "BEN", "為了／份額", "for / destined for", "Burmese purposive postposition", "case"),
    BurmeseParticle("ဖြင့်", "INS", "以／藉由（具格）", "by means of / with (instrumental)", "Burmese instrumental postposition", "case"),
    BurmeseParticle("နှင့်", "COM", "與／和（共格）", "with / and (comitative)", "Burmese comitative/conjunction postposition", "case"),
    BurmeseParticle("လျှင်", "CONJ", "若／當……時", "if / when (conditional)", "Burmese conditional marker", "verb"),
    BurmeseParticle("လျက်", "CONJ", "正當……時／兼", "while / simultaneously", "Burmese simultaneous participle marker", "verb"),
    BurmeseParticle("သော်", "CONJ", "當……時／若", "when / if (literary)", "Burmese temporal/conditional marker", "verb"),
    BurmeseParticle("ခြင်း", "NMLZ", "名詞化（……之事）", "act of / -ing (nominalizer)", "Burmese verbal nominalizer", "nmlz"),
    BurmeseParticle("သည်", "NOM", "主格／陳述助詞", "subject / nominative / declarative marker", "Burmese subject/declarative particle", "case_or_verb"),
    BurmeseParticle("သည့်", "REL", "定語助詞（實然）", "relative / attributive marker (realis)", "Burmese creaky-tone relative marker", "verb"),
    BurmeseParticle("မည့်", "REL", "未來定語助詞", "future relative / attributive marker", "Burmese future relative marker", "verb"),
    BurmeseParticle("လည်း", "EMPH", "亦／也", "also / even (additive)", "Burmese additive focus particle", "emph"),
    BurmeseParticle("တွင်", "LOC", "於／之中（處格）", "in / within / among (locative)", "Burmese locative postposition", "case"),
    BurmeseParticle("သို့", "ALL", "向／往（方向格）", "toward / to / into (allative)", "Burmese allative postposition", "case"),
    BurmeseParticle("အား", "DAT", "於／予（與格）", "to / for (dative)", "Burmese dative postposition", "case"),
    BurmeseParticle("ကို", "ACC", "賓格／對象助詞", "object / accusative marker (to)", "Burmese accusative/object postposition", "case"),
    BurmeseParticle("မှာ", "LOC", "於／在（處格）", "at / in / as for (locative/topic)", "Burmese locative/topic postposition", "case"),
    BurmeseParticle("ဝယ်", "LOC", "於／在（古文處格）", "at / in (literary locative)", "Burmese literary locative postposition", "case"),
    BurmeseParticle("တို့", "PL", "複數助詞（等／們）", "plural marker", "Burmese plural suffix", "pl"),
    BurmeseParticle("များ", "PL", "複數助詞（諸／眾）", "plural marker (many)", "Burmese plural suffix", "pl"),
    BurmeseParticle("တော်", "HON", "尊稱詞尾（聖／尊）", "honorific suffix (sacred/royal)", "Burmese honorific nominal suffix", "hon"),
    BurmeseParticle("ရှင်", "HON", "尊者／主（尊稱）", "Lord / Venerable (honorific)", "Burmese honorific title suffix", "hon"),
    BurmeseParticle("သော", "REL", "之／的（定語助詞）", "adjectival / relative marker", "Burmese literary relative marker", "verb"),
    BurmeseParticle("ပြီး", "CONJ", "既已／之後", "after / having done (completive)", "Burmese completive marker", "verb"),
    BurmeseParticle("မည်", "VERB.FUT", "將／未來時助詞", "will / shall (future)", "Burmese future/irrealis marker", "verb"),
    BurmeseParticle("ပြီ", "VERB.PERF", "已／完成助詞", "already / perfective marker", "Burmese perfective verb-final marker", "verb"),
    BurmeseParticle("အံ့", "VERB.FUT", "將（古文未來）", "will / shall (literary future)", "Burmese literary future marker", "verb"),
    BurmeseParticle("ကုန်", "PL.V", "動詞複數助詞", "plural verb marker (literary)", "Burmese literary plural verbal auxiliary", "verb_aux"),
    BurmeseParticle("နိုင်", "POT", "能／可以", "can / able to (potential)", "Burmese potential verbal auxiliary", "verb_aux"),
    BurmeseParticle("အပ်", "GER/PASS", "應當／堪受", "ought to be / worthy of (passive/gerundive)", "Burmese literary passive/gerundive auxiliary", "verb_aux"),
    BurmeseParticle("ခဲ့", "VERB.PST", "過去／經歷助詞", "past / prior-action marker", "Burmese past/experiential auxiliary", "verb_aux"),
    BurmeseParticle("လေ", "VERB.AUX", "語氣助詞", "euphonic / narrative verb particle", "Burmese narrative verb auxiliary", "verb_aux"),
    BurmeseParticle("စေ", "CAUS.V", "令／使（使役）", "let / cause to (causative/optative)", "Burmese causative/optative auxiliary", "verb_aux"),
    BurmeseParticle("ပင်", "EMPH", "即／正是", "indeed / even (emphatic)", "Burmese emphatic particle", "emph"),
    BurmeseParticle("သာ", "EMPH", "唯／僅", "only / merely (restrictive)", "Burmese restrictive particle", "emph"),
    BurmeseParticle("မျှ", "EMPH", "僅／乃至", "merely / as much as", "Burmese extent particle", "emph"),
    BurmeseParticle("မှု", "NMLZ", "名詞化（……之事）", "state / deed of (nominalizer)", "Burmese nominalizer", "nmlz"),
    BurmeseParticle("ပါ", "POL", "禮貌助詞", "polite verb marker", "Burmese polite verbal particle", "verb_aux"),
    BurmeseParticle("မှ", "ABL", "從／自（從格）", "from / out of (ablative)", "Burmese ablative postposition", "case_short"),
    BurmeseParticle("၌", "LOC", "於／在（古文處格）", "at / in / on (literary locative)", "Burmese literary locative postposition", "case"),
    BurmeseParticle("၍", "CONJ", "而／然後（連詞）", "and / having done (literary)", "Burmese literary conjunctive particle", "verb"),
    BurmeseParticle("၏", "GEN", "屬格／句末動詞助詞", "of (genitive) / literary verb-final", "Burmese genitive / verb-final marker", "gen_or_fin"),
    BurmeseParticle("က", "ABL/SUBJ", "主格／從格助詞", "subject / from (agentive/ablative)", "Burmese subject/ablative postposition", "case_short"),
)

# Sort strictly longest-first so longer particles always match before shorter tails
BURMESE_PARTICLES_SORTED: Tuple[BurmeseParticle, ...] = tuple(
    sorted(BURMESE_PARTICLES, key=lambda p: len(p.form), reverse=True)
)
BURMESE_PARTICLE_MAP: Dict[str, BurmeseParticle] = {p.form: p for p in BURMESE_PARTICLES}

# Particles that unmistakably identify Burmese grammar even when the remaining stem is OOV
_STRONG_UNMISTAKABLE_KINDS = frozenset({"case", "verb", "gen_or_fin", "case_or_verb", "pl", "nmlz"})
_VERB_AUX_KINDS = frozenset({"verb", "verb_aux"})


def clean_myanmar_token(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").strip(MY_PUNCT_STRIP)


def has_burmese_orthography(text: str) -> bool:
    return bool(BURMESE_ONLY_RE.search(text or ""))


def get_burmese_particle(form: str) -> Optional[BurmeseParticle]:
    return BURMESE_PARTICLE_MAP.get(clean_myanmar_token(form))


def _resolve_combined_tag(particles: List[BurmeseParticle]) -> Tuple[str, List[BurmeseParticle]]:
    """
    Disambiguate `၏` (GEN on nouns vs VERB.FIN after verb auxiliaries) and compute
    a crisp overall Leipzig tag for the whole Burmese word (e.g. ACC.SG, DAT.PL, VERB.FIN).
    """
    refined = list(particles)
    has_pl = any(p.kind == "pl" for p in refined)
    has_verb_aux = any(p.kind in _VERB_AUX_KINDS for p in refined[:-1])

    # Disambiguate trailing `၏`: verb-final after `ပါ`/`တော်မူ`/`ကုန်`/`ခဲ့`/`လေ`/`နိုင်`/`အပ်`/`စေ`
    if refined and refined[-1].form == "၏" and has_verb_aux:
        refined[-1] = BurmeseParticle(
            form="၏",
            tag="VERB.FIN",
            zh="句末動詞助詞",
            en="literary declarative verb ending",
            note="Burmese literary verb-final marker",
            kind="verb",
        )

    outer = refined[-1]
    if outer.tag == "ACC":
        return ("ACC.PL" if has_pl else "ACC.SG"), refined
    if outer.tag == "DAT":
        return ("DAT.PL" if has_pl else "DAT.SG"), refined
    if outer.tag == "GEN":
        return ("GEN.PL" if has_pl else "GEN.SG"), refined
    if outer.tag == "NOM":
        if has_verb_aux:
            return "VERB.FIN", refined
        return ("NOM.PL" if has_pl else "NOM.SG"), refined
    if outer.tag == "LOC":
        return ("LOC.PL" if has_pl else "LOC.SG"), refined
    if outer.tag == "ABL":
        return ("ABL.PL" if has_pl else "ABL.SG"), refined
    if outer.tag == "INS":
        return ("INS.PL" if has_pl else "INS.SG"), refined
    if outer.tag == "VERB.FIN" and any(p.tag == "VERB.HON" for p in refined):
        return "VERB.HON", refined
    return outer.tag, refined


def split_burmese_word(
    raw_token: str,
    is_known_stem: Callable[[str], bool],
    max_layers: int = 4,
) -> Optional[Tuple[str, List[BurmeseParticle], str]]:
    """
    Split a Burmese (or Pāli+Burmese Nissaya) token into `(stem, [particles...], combined_tag)`.
    Returns `None` if the token should not be split (already a known headword or no valid peel).
    """
    w = clean_myanmar_token(raw_token)
    if not w or not MYANMAR_RE.search(w) or len(w) < 2:
        return None

    # Never split a word that is already an exact dictionary headword or standalone particle
    if w in BURMESE_PARTICLE_MAP or is_known_stem(w):
        return None

    rem = w
    peeled_rev: List[BurmeseParticle] = []
    seen_forms: set[str] = set()
    word_is_burmese = has_burmese_orthography(w)

    for _ in range(max_layers):
        matched: Optional[BurmeseParticle] = None
        for part in BURMESE_PARTICLES_SORTED:
            if not rem.endswith(part.form) or len(rem) <= len(part.form):
                continue
            cand_stem = rem[: -len(part.form)]
            if not MYANMAR_RE.search(cand_stem):
                continue
            # Avoid peeling the same particle twice
            if part.form in seen_forms:
                continue
            # Short 1-char ambiguous particles (`က`, `မှ`) require an attested stem
            if part.kind == "case_short" and not is_known_stem(cand_stem):
                continue
            # Inner honorifics/auxiliaries like `ပါ`/`ရှင်`/`တော်` should only peel if either
            # the stem is attested OR we already peeled an outer verb/case particle
            if part.kind in ("hon", "verb_aux", "emph") and not peeled_rev and not is_known_stem(cand_stem):
                continue
            # Prevent peeling `ပါ`/`သာ`/`သော` off pure Pāli words unless stem is attested
            if not word_is_burmese and not is_known_stem(cand_stem):
                continue
            matched = part
            break

        if not matched:
            break

        peeled_rev.append(matched)
        seen_forms.add(matched.form)
        rem = rem[: -len(matched.form)]

        # Stop immediately once we reach the longest attested dictionary compound (e.g. မြတ်စွာဘုရား, သံဃာတော်, တရားတော်)
        if is_known_stem(rem):
            break

    if not peeled_rev:
        return None

    stem_known = is_known_stem(rem)
    particles = list(reversed(peeled_rev))

    if not stem_known:
        # Allow unattested literary Burmese verb/noun stem (e.g. ဆည်းကပ် in ဆည်းကပ်ပါ၏)
        # ONLY if the word has unmistakable Burmese orthography and clear grammatical suffix(es)
        if not word_is_burmese or len(rem) < 2:
            return None
        has_strong = any(p.kind in _STRONG_UNMISTAKABLE_KINDS for p in particles)
        if not has_strong:
            return None

    combined_tag, refined_particles = _resolve_combined_tag(particles)
    return rem, refined_particles, combined_tag
