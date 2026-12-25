#!/usr/bin/env python3
"""
File 5: Classical Tibetan Hybrid Tokenizer
- Syllable-level Longest-Match Trie built from your local Tibetan MDX SQLite DBs
- Right-edge fused-suffix detachment (འི, འིས, འང, འོ, འམ, ས, ར) including འ-dropping
  (e.g. བྱང་ཆུབ་སེམས་དཔས -> བྱང་ཆུབ་སེམས་དཔའ + -ས [ERG])
- Protected roots & verb stems safeguard (never strips -ས from ཆོས / སེམས / བསྒོམས)
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, asdict
from pathlib import Path

import pyewts

ROOT_DIR = Path(__file__).resolve().parent.parent
TIBETAN_DB = ROOT_DIR / "data" / "dicts_tibetan.sqlite"
BUDDHIST_REF_DB = ROOT_DIR / "data" / "dicts_buddhist_ref.sqlite"
VERB_DB = ROOT_DIR / "data" / "verb_stems.sqlite"
GRAMMAR_KB_PATH = ROOT_DIR / "data" / "grammar_kb.json"
LEXICON_CACHE = ROOT_DIR / "data" / "tibetan_lexicon.cache"

EWTS = pyewts.pyewts()
TIBETAN_LETTER_RE = re.compile(r"[\u0F40-\u0FBC]")
SHAD_RE = re.compile(r"[\u0F0D\u0F0E\u0F11\u0F14]+")


@dataclass
class Token:
    surface: str            # Exact text as it appeared (without trailing tsheg)
    stem: str               # Normalized dictionary lookup stem (e.g. བྱང་ཆུབ་སེམས་དཔའ)
    affix: str = ""         # Detached fused suffix if any (e.g. ས, འི, ར)
    affix_role: str = ""    # ERG, GEN, LADON, CONC, FINAL, ALT_Q
    wylie: str = ""         # EWTS Wylie of stem (+ -affix)
    in_dict: bool = False   # Found in local MDX dictionaries or verb table
    is_verb_stem: bool = False
    is_particle: bool = False
    particle_role: str = ""
    is_punct: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


class TibetanTokenizer:
    def __init__(self) -> None:
        self.kb = json.loads(GRAMMAR_KB_PATH.read_text(encoding="utf-8"))
        self.protected_roots: set[str] = set(self.kb.get("protected_roots", []))
        self.fused_suffixes: list[dict] = self.kb.get("fused_suffixes", [])

        # Particle lookup map: form -> role
        self.particle_map: dict[str, str] = {}
        for role, info in self.kb.get("cases", {}).items():
            for f in info.get("forms", []):
                self.particle_map[f] = role
        for role, info in self.kb.get("particles", {}).items():
            for f in info.get("forms", []):
                self.particle_map.setdefault(f, role)

        self.verb_forms: set[str] = set()
        self.lexicon: set[str] = set()
        self.trie: dict = {}

        self._load_lexicon()

    def _load_lexicon(self) -> None:
        # Load verb stem forms
        if VERB_DB.exists():
            vconn = sqlite3.connect(f"{Path(VERB_DB).resolve().as_uri()}?mode=ro", uri=True)
            self.verb_forms = {r[0] for r in vconn.execute("SELECT DISTINCT form FROM verb_stems")}
            vconn.close()

        # Load Tibetan headwords (use cache if newer than DB)
        use_cache = (
            LEXICON_CACHE.exists()
            and TIBETAN_DB.exists()
            and LEXICON_CACHE.stat().st_mtime >= TIBETAN_DB.stat().st_mtime
        )

        if use_cache:
            words = [w for w in LEXICON_CACHE.read_text(encoding="utf-8").splitlines() if w]
        else:
            word_set: set[str] = set()
            for db_path in (TIBETAN_DB, BUDDHIST_REF_DB):
                if not db_path.exists():
                    continue
                conn = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)
                for (hw,) in conn.execute("SELECT DISTINCT headword_norm FROM entries"):
                    if hw and TIBETAN_LETTER_RE.search(hw) and hw.count("\u0F0B") <= 7:
                        word_set.add(hw)
                conn.close()
            words = sorted(word_set)
            LEXICON_CACHE.write_text("\n".join(words), encoding="utf-8")

        self.lexicon = set(words) | self.verb_forms | set(self.particle_map.keys())

        # Build syllable-level Trie
        trie: dict = {}
        for w in self.lexicon:
            node = trie
            for syl in w.split("\u0F0B"):
                if not syl:
                    continue
                node = node.setdefault(syl, {})
            node["#"] = True
        self.trie = trie

    def _split_fused_syllable(self, syl: str) -> list[tuple[str, str, str]]:
        """
        Return candidate (base_syllable, affix, affix_role) splits for a single syllable,
        handling a-chung (འ) elision before ས / ར (e.g. དཔས -> དཔའ + ས).
        """
        if syl in self.protected_roots or syl in self.verb_forms:
            return []
        candidates: list[tuple[str, str, str]] = []
        for rule in self.fused_suffixes:
            suf = rule["suffix"]
            if len(syl) > len(suf) and syl.endswith(suf):
                base = syl[: -len(suf)]
                if not TIBETAN_LETTER_RE.search(base):
                    continue
                candidates.append((base, rule["particle"], rule["role"]))
                # Classical a-chung elision: དཔའ + ས -> དཔས, དཔའ + འི -> དཔའི, དགའ + ར -> དགར
                if suf in ("ས", "ར", "འི", "འིས", "འང", "འོ", "འམ") and not base.endswith("འ"):
                    candidates.append((base + "འ", rule["particle"], rule["role"]))
        return candidates

    def _to_wylie(self, stem: str, affix: str = "") -> str:
        try:
            w = EWTS.toWylie(stem).strip()
            if affix:
                aw = EWTS.toWylie(affix).strip()
                return f"{w} -{aw}"
            return w
        except Exception:
            return ""

    def tokenize_clause(self, clause: str) -> list[Token]:
        """Segment one cleaned Classical Tibetan clause into Tokens."""
        clause = unicodedata.normalize("NFC", clause).replace("\u0F0C", "\u0F0B").strip()
        if not clause:
            return []

        # Split clause into chunks keeping punctuation (། / ༎) separate
        raw_parts = re.split(r"([\u0F0D\u0F0E\u0F11\u0F14]+)", clause)
        tokens: list[Token] = []

        for part in raw_parts:
            part = part.strip()
            if not part:
                continue
            if SHAD_RE.fullmatch(part):
                tokens.append(Token(surface=part, stem=part, wylie="/", is_punct=True))
                continue

            syllables = [s.strip() for s in re.split(r"[\u0F0B\s]+", part) if s.strip()]
            i = 0
            n = len(syllables)

            while i < n:
                # 1. Longest-match scan in syllable Trie (allowing fused suffix on the last syllable)
                best_end = -1
                best_stem = ""
                best_affix = ""
                best_role = ""

                node = self.trie
                matched_syls: list[str] = []

                for j in range(i, min(n, i + 8)):
                    syl = syllables[j]

                    # First check if a fused suffix on syllable j finishes a valid Trie word
                    # (Only prefer fused split if exact full word doesn't continue further or isn't protected)
                    fused_hit = None
                    if syl not in self.protected_roots:
                        for base_syl, affix, role in self._split_fused_syllable(syl):
                            if base_syl in node and "#" in node[base_syl]:
                                cand_stem = "\u0F0B".join(matched_syls + [base_syl])
                                if cand_stem not in self.protected_roots:
                                    fused_hit = (j + 1, cand_stem, affix, role)
                                    break

                    if syl in node:
                        node = node[syl]
                        matched_syls.append(syl)
                        if "#" in node:
                            cand_stem = "\u0F0B".join(matched_syls)
                            # Prefer exact match over fused split at same length
                            best_end = j + 1
                            best_stem = cand_stem
                            best_affix = ""
                            best_role = ""
                        elif fused_hit and fused_hit[0] > best_end:
                            best_end, best_stem, best_affix, best_role = fused_hit
                    else:
                        if fused_hit and fused_hit[0] > best_end:
                            best_end, best_stem, best_affix, best_role = fused_hit
                        break

                # 2. Emit matched token (or single-syllable fallback)
                if best_end > i:
                    surface = "\u0F0B".join(syllables[i:best_end])
                    stem = best_stem
                    affix = best_affix
                    affix_role = best_role
                    in_dict = True
                    next_i = best_end
                else:
                    syl = syllables[i]
                    surface = syl
                    stem = syl
                    affix = ""
                    affix_role = ""
                    in_dict = syl in self.lexicon
                    # Single-syllable unconditional fused suffix fallback (འི, འིས, འང, འོ, འམ)
                    for base_syl, cand_affix, cand_role in self._split_fused_syllable(syl):
                        rule = next((r for r in self.fused_suffixes if r["particle"] == cand_affix), None)
                        if rule and not rule.get("require_stem_hit", True):
                            stem = base_syl
                            affix = cand_affix
                            affix_role = cand_role
                            in_dict = base_syl in self.lexicon
                            break
                    next_i = i + 1

                is_particle = (not affix) and (stem in self.particle_map)
                p_role = self.particle_map.get(stem, "") if is_particle else ""
                is_verb = (stem in self.verb_forms) and (not is_particle)

                tokens.append(
                    Token(
                        surface=surface,
                        stem=stem,
                        affix=affix,
                        affix_role=affix_role,
                        wylie=self._to_wylie(stem, affix),
                        in_dict=in_dict,
                        is_verb_stem=is_verb,
                        is_particle=is_particle,
                        particle_role=p_role,
                    )
                )
                i = next_i

        return tokens


if __name__ == "__main__":
    tok = TibetanTokenizer()
    sample = "བྱང་ཆུབ་སེམས་དཔས་སེམས་ཅན་ཐམས་ཅད་ལ་སྙིང་རྗེ་བསྒོམས་སོ།"
    print(f"Input: {sample}\n")
    for t in tok.tokenize_clause(sample):
        flags = []
        if t.affix:
            flags.append(f"AFFIX=-{t.affix}({t.affix_role})")
        if t.is_particle:
            flags.append(f"PART={t.particle_role}")
        if t.is_verb_stem:
            flags.append("VERB_STEM")
        if not t.in_dict and not t.is_punct:
            flags.append("OOV")
        print(f"  {t.surface:<22} -> stem={t.stem:<20} | {t.wylie:<28} | {' '.join(flags)}")