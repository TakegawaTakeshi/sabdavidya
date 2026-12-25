#!/usr/bin/env python3
"""
Step S3: Śabdavidyā (སྒྲ་རིག་པ།) — Dual-Mode Local FastAPI Workbench
Tab 1: Classical Tibetan (OCR/Gatha cleaner, 8-case bracketer, 4-stem verbs, 9 Tibetan MDX + 佛光/法相)
Tab 2: Sanskrit & Pali (Devanagari / Burmese / Thai / IAST / HK -> IAST / HK / IPA + morphology + MDX shards)
AI Gate: Strict 0-token default; multi-provider Token-Saver engine (single + batch smooth).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from server.ai_gate import AIGate
from server.grammar import TibetanGrammarAnalyzer
from server.indic_analyzer import IndicAnalyzer
from server.lookup import (
    BUDDHIST_REF_DB,
    PALI_DB,
    SANSKRIT_DB,
    TIBETAN_DB,
    VERB_DB,
    LocalLookupEngine,
)
from server.tokenizer import TibetanTokenizer

ROOT_DIR = Path(__file__).resolve().parent.parent
CLIENT_INDEX = ROOT_DIR / "client" / "index.html"
COMMENTARY_DIR = ROOT_DIR / "data" / "commentaries"

app = FastAPI(title="Śabdavidyā · Classical Tibetan, Sanskrit & Pāli Workbench")

lookup_engine = LocalLookupEngine()
tokenizer = TibetanTokenizer()
tibetan_analyzer = TibetanGrammarAnalyzer(tokenizer=tokenizer, lookup=lookup_engine)
indic_analyzer = IndicAnalyzer(lookup=lookup_engine)
ai_gate = AIGate()


class AnalyzeRequest(BaseModel):
    text: str
    mode: str = "tibetan"      # "tibetan" | "indic"
    indic_lang: str = "auto"   # "auto" | "sanskrit" | "pali"


class VerifyRequest(BaseModel):
    term_norm: str
    gloss_zh: str = ""
    gloss_en: str = ""
    case_override: str = ""
    verb_override: str = ""
    commentary: str = ""


class OOVRequest(BaseModel):
    clause_tibetan: str
    missing_terms: list[str]
    known_tokens: list[dict] = []
    lang_mode: str = "tibetan"


class SmoothRequest(BaseModel):
    clause_tibetan: str
    phrases_summary: list[dict] = []
    local_zh: str = ""
    local_en: str = ""
    lang_mode: str = "tibetan"
    output_lang: str = "both"   # "both" | "zh" | "en"
    detail: str = ""            # "" (use saved) | "concise" | "full"


class SmoothBatchItem(BaseModel):
    index: int = 0
    clause_tibetan: str
    phrases_summary: list[dict] = []
    local_zh: str = ""
    local_en: str = ""


class SmoothBatchRequest(BaseModel):
    clauses: list[SmoothBatchItem]
    lang_mode: str = "tibetan"
    output_lang: str = "both"
    detail: str = ""


class AIConfigRequest(BaseModel):
    provider: str = ""         # "gemini" | "claude" | "openai" | "deepseek" | "custom" | ""
    model: str = ""
    api_key: str = ""          # "" or "__KEEP__" preserves existing saved key
    base_url: str = ""
    clear_key: bool = False
    disable: bool = False
    thinking_effort: str = ""  # "low" | "medium" | "high"
    smooth_detail: str = ""    # "concise" | "full"


class AITestRequest(BaseModel):
    provider: str
    model: str = ""
    api_key: str = ""
    base_url: str = ""


class AIModelsRequest(BaseModel):
    provider: str
    api_key: str = ""
    base_url: str = ""


def search_local_commentary_files(term: str, limit: int = 5) -> list[dict]:
    """Search user-dropped .md / .txt commentary files in data/commentaries/ (0 tokens)."""
    if not term or len(term) < 2 or not COMMENTARY_DIR.exists():
        return []
    hits: list[dict] = []
    for path in sorted(COMMENTARY_DIR.glob("*")):
        if path.suffix.lower() not in (".md", ".txt"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        idx = text.lower().find(term.lower())
        if idx != -1:
            start = max(0, idx - 120)
            end = min(len(text), idx + len(term) + 260)
            hits.append({"file": path.name, "excerpt": text[start:end].strip()})
            if len(hits) >= limit:
                break
    return hits


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(CLIENT_INDEX)


@app.get("/api/status")
def get_status() -> dict:
    shards = {}
    for name, path in (
        ("tibetan", TIBETAN_DB),
        ("buddhist_ref", BUDDHIST_REF_DB),
        ("sanskrit", SANSKRIT_DB),
        ("pali", PALI_DB),
    ):
        if path.exists():
            conn = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)
            cnt = conn.execute("SELECT SUM(entry_count) FROM dicts").fetchone()[0] or 0
            dicts = conn.execute("SELECT COUNT(*) FROM dicts").fetchone()[0] or 0
            conn.close()
            shards[name] = {"ready": True, "dicts": dicts, "entries": cnt}
        else:
            shards[name] = {"ready": False, "dicts": 0, "entries": 0}

    verb_count = 0
    if VERB_DB.exists():
        vc = sqlite3.connect(f"{Path(VERB_DB).resolve().as_uri()}?mode=ro", uri=True)
        verb_count = vc.execute("SELECT COUNT(*) FROM verb_paradigms").fetchone()[0] or 0
        vc.close()

    return {
        "shards": shards,
        "verb_paradigms": verb_count,
        "ai_configured": ai_gate.is_configured(),
        "ai_provider": ai_gate.active_provider if ai_gate.is_configured() else None,
        "ai_model": ai_gate.model if ai_gate.is_configured() else None,
        "ai_thinking_effort": ai_gate.thinking_effort,
        "ai_smooth_detail": ai_gate.smooth_detail,
    }


@app.post("/api/analyze")
def analyze_text(req: AnalyzeRequest) -> dict:
    if req.mode == "indic":
        return {"mode_tab": "indic", **indic_analyzer.analyze(req.text, lang=req.indic_lang)}
    return {"mode_tab": "tibetan", **tibetan_analyzer.analyze(req.text)}


@app.get("/api/lookup")
def lookup_term(
    term: str = Query(..., min_length=1),
    mode: str = Query("tibetan"),
    lemma: str = Query(""),
    lang: str = Query("auto"),
) -> dict:
    if mode == "indic":
        res = indic_analyzer.lookup_indic_rich(term, lang_hint=lang, include_cross_refs=True)
        res["mode_tab"] = "indic"
        res["local_commentaries"] = search_local_commentary_files(term)
        return res

    verb = lookup_engine.lookup_verb(term)
    effective_lemma = lemma or (verb["lemma"] if verb else "")
    res = lookup_engine.lookup_tibetan(
        term,
        verb_lemma=effective_lemma,
        prefer_verb=bool(verb),
        include_cross_refs=True,
    )
    res["mode_tab"] = "tibetan"
    res["verb"] = verb
    res["local_commentaries"] = search_local_commentary_files(term)
    return res


@app.post("/api/verify")
def save_verified(req: VerifyRequest) -> dict:
    saved = lookup_engine.save_verified_term(
        term_norm=req.term_norm,
        gloss_zh=req.gloss_zh,
        gloss_en=req.gloss_en,
        case_override=req.case_override,
        verb_override=req.verb_override,
        commentary=req.commentary,
    )
    return {"ok": True, "verified": saved}


@app.get("/api/search")
def global_search(q: str = Query(..., min_length=1)) -> dict:
    return {"query": q, "hits": lookup_engine.global_search(q, limit=30)}


@app.get("/api/ai/config")
def get_ai_config() -> dict:
    return ai_gate.get_public_config()


@app.post("/api/ai/config")
def update_ai_config(req: AIConfigRequest) -> dict:
    try:
        return ai_gate.update_config(
            provider=req.provider,
            model=req.model,
            api_key=req.api_key,
            base_url=req.base_url,
            clear_key=req.clear_key,
            disable=req.disable,
            thinking_effort=req.thinking_effort,
            smooth_detail=req.smooth_detail,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/ai/test")
def test_ai_config(req: AITestRequest) -> dict:
    return ai_gate.test_connection(
        provider=req.provider,
        model=req.model,
        api_key=req.api_key,
        base_url=req.base_url,
    )


@app.post("/api/ai/models")
def list_ai_models(req: AIModelsRequest) -> dict:
    return ai_gate.list_remote_models(
        provider=req.provider,
        api_key=req.api_key,
        base_url=req.base_url,
    )


@app.post("/api/ai/oov")
def ai_resolve_oov(req: OOVRequest) -> dict:
    return ai_gate.resolve_missing_refs(
        req.clause_tibetan,
        req.missing_terms,
        req.known_tokens,
        lang_mode=req.lang_mode,
    )


@app.post("/api/ai/smooth")
def ai_smooth_translate(req: SmoothRequest) -> dict:
    return ai_gate.smooth_translate_and_comment(
        req.clause_tibetan,
        req.phrases_summary,
        req.local_zh,
        req.local_en,
        lang_mode=req.lang_mode,
        output_lang=req.output_lang,
        detail=req.detail,
    )


@app.post("/api/ai/smooth_batch")
def ai_smooth_batch(req: SmoothBatchRequest) -> dict:
    return ai_gate.smooth_batch(
        clauses=[c.model_dump() for c in req.clauses],
        lang_mode=req.lang_mode,
        output_lang=req.output_lang,
        detail=req.detail,
    )
