#!/usr/bin/env python3
"""
Śabdavidyā — scripts/install_ai_ui.py (v4 · Token-Saver Edition)
Idempotently activates the AI Assistant UI in `client/index.html`:
1. 1-tap Local <-> AI toggle on the top "Local · 0 Tokens" badge + compact `⚙` settings button
   supporting Gemini, Claude, ChatGPT (OpenAI), DeepSeek, and Custom/Ollama.
2. Token-Saver controls in the `⚙` Settings modal:
   - Thinking Effort: Low (Recommended · -70% tokens) / Medium / High
   - Commentary Style: Concise (Smooth + key notes) / Full
3. Automatic language-targeted output: injects `output_lang` from the active UI language pill (`繁中` / `EN` / `Both`)
   into every `/api/ai/smooth` request so unused languages are never generated.
4. Per-clause header `✨ AI Smooth & Commentary` on BOTH Tibetan and Sanskrit/Pāli clauses, plus
   `✨ AI Smooth All Clauses (N · 1 Call)` using `POST /api/ai/smooth_batch` for single-call multi-clause smoothing.

Usage:
  python3 scripts/install_ai_ui.py          # install or upgrade (coexists with install_popup.py)
  python3 scripts/install_ai_ui.py --remove # cleanly remove AI UI injection
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        try:
            _s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

ROOT_DIR = Path(__file__).resolve().parent.parent
INDEX_HTML = ROOT_DIR / "client" / "index.html"

CSS_START = "/* SABDA_AI_CSS_START */"
CSS_END = "/* SABDA_AI_CSS_END */"
BODY_START = "<!-- SABDA_AI_BODY_START -->"
BODY_END = "<!-- SABDA_AI_BODY_END -->"

AI_CSS = f"""{CSS_START}
    /* Hide unused 繁中-only pill (keep 雙語 & EN) without breaking setLang() references */
    header .toolbar button[onclick*="'zh'"],
    header .toolbar button[onclick*='"zh"'],
    #langZh,
    #lang-zh {{
      display: none !important;
    }}

    /* Clickable Top AI / Token Badge */
    header .token-badge {{
      cursor: pointer;
      transition: transform 0.12s, box-shadow 0.12s, border-color 0.12s;
      user-select: none;
    }}
    header .token-badge:hover {{
      box-shadow: 0 0 0 2px var(--accent-soft);
      border-color: var(--accent);
    }}
    header .token-badge.ai-active {{
      background: #e0f2fe;
      color: #075985;
      border-color: #7dd3fc;
    }}
    [data-theme="obsidian"] header .token-badge.ai-active {{
      background: #102a3d;
      color: #7dd3fc;
      border-color: #0369a1;
    }}

    /* Floating AI Assistant Settings Modal */
    .sabda-ai-backdrop {{
      position: fixed;
      inset: 0;
      z-index: 120;
      display: none;
      align-items: center;
      justify-content: center;
      background: rgba(0, 0, 0, 0.48);
      padding: 16px;
    }}
    .sabda-ai-backdrop.open {{ display: flex; }}
    .sabda-ai-modal {{
      width: min(560px, 96vw);
      max-height: 90vh;
      overflow-y: auto;
      background: var(--surface);
      color: var(--text);
      border: 1.5px solid var(--border);
      border-radius: 12px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.32);
    }}
    .sabda-ai-hdr {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding: 12px 16px;
      background: var(--surface-alt);
      border-bottom: 1px solid var(--border);
    }}
    .sabda-ai-hdr h3 {{
      margin: 0;
      font-size: 1rem;
      color: var(--accent);
    }}
    .sabda-ai-body {{
      padding: 14px 16px 16px;
      font-size: 0.86rem;
    }}
    .sabda-ai-hint {{
      font-size: 0.78rem;
      color: var(--muted);
      margin: 0 0 12px;
      line-height: 1.45;
    }}
    .sabda-ai-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(112px, 1fr));
      gap: 8px;
      margin-bottom: 14px;
    }}
    .sabda-ai-card {{
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 2px;
      padding: 9px 10px;
      border-radius: 8px;
      border: 1.5px solid var(--border);
      background: var(--bg);
      color: var(--text);
      cursor: pointer;
      text-align: left;
      transition: 0.12s;
    }}
    .sabda-ai-card:hover {{ border-color: var(--accent); }}
    .sabda-ai-card.selected {{
      border-color: var(--accent);
      background: var(--accent-soft);
    }}
    .sabda-ai-card-name {{
      font-weight: 700;
      font-size: 0.86rem;
      display: flex;
      align-items: center;
      gap: 5px;
    }}
    .sabda-ai-card-vendor {{
      font-size: 0.71rem;
      color: var(--muted);
    }}
    .sabda-ai-dot {{
      display: inline-block;
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--ok);
    }}
    .sabda-ai-field {{
      margin-bottom: 11px;
    }}
    .sabda-ai-field label {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 0.78rem;
      font-weight: 700;
      margin-bottom: 4px;
    }}
    .sabda-ai-field label a {{
      font-weight: 500;
      color: var(--accent);
      text-decoration: none;
    }}
    .sabda-ai-field label a:hover {{ text-decoration: underline; }}
    .sabda-ai-row {{
      display: flex;
      gap: 6px;
      align-items: center;
    }}
    .sabda-ai-two-col {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 10px;
      margin-bottom: 11px;
      padding: 9px 10px;
      border-radius: 8px;
      background: var(--surface-alt);
      border: 1px solid var(--border);
    }}
    @media (max-width: 520px) {{ .sabda-ai-two-col {{ grid-template-columns: 1fr; }} }}
    .sabda-ai-input, .sabda-ai-select {{
      width: 100%;
      padding: 7px 9px;
      border-radius: 7px;
      border: 1px solid var(--border);
      background: var(--bg);
      color: var(--text);
      font-family: var(--font-mono);
      font-size: 0.82rem;
    }}
    .sabda-ai-status {{
      display: none;
      padding: 8px 10px;
      border-radius: 7px;
      font-size: 0.8rem;
      margin-bottom: 12px;
      line-height: 1.45;
    }}
    .sabda-ai-status.ok {{
      display: block;
      background: #dcfce7;
      color: #166534;
      border: 1px solid #86efac;
    }}
    .sabda-ai-status.err {{
      display: block;
      background: #fee2e2;
      color: #991b1b;
      border: 1px solid #fca5a5;
    }}
    .sabda-ai-status.info {{
      display: block;
      background: var(--surface-alt);
      color: var(--text);
      border: 1px solid var(--border);
    }}
    [data-theme="obsidian"] .sabda-ai-status.ok {{ background: #143322; color: #86efac; border-color: #166534; }}
    [data-theme="obsidian"] .sabda-ai-status.err {{ background: #3b1515; color: #fca5a5; border-color: #991b1b; }}
    .sabda-ai-footer {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      flex-wrap: wrap;
      padding-top: 8px;
      border-top: 1px solid var(--border);
    }}
    .sabda-ai-draft {{
      margin-top: 10px;
      padding: 10px 12px;
      border-radius: 8px;
      background: var(--surface-alt);
      border: 1px solid var(--border);
      border-left: 4px solid var(--warn);
      font-size: 0.88rem;
      line-height: 1.55;
    }}
    .sabda-ai-draft-hdr {{
      font-size: 0.74rem;
      font-weight: 700;
      color: var(--warn);
      margin-bottom: 5px;
    }}
    .sabda-clause-hdr {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .sabda-clause-hdr-btn {{
      flex-shrink: 0;
      border-color: var(--accent);
      color: var(--accent);
      background: var(--accent-soft);
    }}
    .sabda-clause-hdr-btn:hover {{
      background: var(--accent);
      color: #fff;
    }}
    .sabda-smooth-all-bar {{
      display: flex;
      align-items: center;
      justify-content: flex-end;
      gap: 8px;
      margin-bottom: 10px;
    }}
{CSS_END}"""

AI_BODY = f"""{BODY_START}
<div id="sabdaAiBackdrop" class="sabda-ai-backdrop" role="dialog" aria-modal="true" aria-label="AI Assistant Settings">
  <div class="sabda-ai-modal">
    <div class="sabda-ai-hdr">
      <h3>✨ AI Assistant Settings (Zero-Token Until Triggered)</h3>
      <button type="button" class="btn sm" id="sabdaAiClose">✕</button>
    </div>
    <div class="sabda-ai-body">
      <p class="sabda-ai-hint">
        All local dictionary, grammar, sandhi &amp; compound analyses always use <b>0 AI tokens</b>.
        Keys are saved locally in <code>data/ai_settings.json</code> (chmod 600) and drafts are cached in <code>runtime_cache.sqlite</code>.
      </p>

      <div id="sabdaAiGrid" class="sabda-ai-grid"></div>

      <div class="sabda-ai-field">
        <label>
          <span>API Key <span id="sabdaAiSavedHint" style="font-weight:400; color:var(--ok);"></span></span>
          <a id="sabdaAiKeyLink" href="#" target="_blank" rel="noopener" style="display:none;">Get API Key ↗</a>
        </label>
        <div class="sabda-ai-row">
          <input id="sabdaAiKey" class="sabda-ai-input" type="password" autocomplete="off" placeholder="Paste API key..." />
          <button type="button" class="btn sm" id="sabdaAiEye" title="Show / Hide">Show</button>
          <button type="button" class="btn sm" id="sabdaAiClearKey" title="Remove stored key for this provider" style="display:none;">Clear</button>
        </div>
      </div>

      <div class="sabda-ai-field">
        <label>
          <span>Model</span>
          <button type="button" class="btn sm" id="sabdaAiFetchModels">↻ Fetch Models</button>
        </label>
        <div class="sabda-ai-row" style="margin-bottom:6px;">
          <select id="sabdaAiModelSelect" class="sabda-ai-select"></select>
        </div>
        <input id="sabdaAiModelInput" class="sabda-ai-input" type="text" placeholder="Or type any exact model ID..." />
      </div>

      <div class="sabda-ai-field" id="sabdaAiBaseWrap" style="display:none;">
        <label><span>Base URL (OpenAI-Compatible)</span></label>
        <input id="sabdaAiBaseUrl" class="sabda-ai-input" type="text" placeholder="http://127.0.0.1:11434/v1" />
      </div>

      <div class="sabda-ai-two-col">
        <div class="sabda-ai-field" style="margin-bottom:0;">
          <label for="sabdaAiEffort"><span>⚡ Thinking Effort</span></label>
          <select id="sabdaAiEffort" class="sabda-ai-select">
            <option value="low">Low (Recommended · -70% tok)</option>
            <option value="medium">Medium (Balanced)</option>
            <option value="high">High (Deepest Reasoning)</option>
          </select>
        </div>
        <div class="sabda-ai-field" style="margin-bottom:0;">
          <label for="sabdaAiDetail"><span>📝 Commentary Style</span></label>
          <select id="sabdaAiDetail" class="sabda-ai-select">
            <option value="concise">Concise (Smooth + key notes)</option>
            <option value="full">Full (Detailed philology)</option>
          </select>
        </div>
      </div>
      <p class="sabda-ai-hint" style="margin-top:-6px; margin-bottom:10px;">
        💡 <b>Token Saver:</b> Switching the top display pill to <b>EN</b> automatically skips generating Chinese output (-40% output tokens), and <b>Smooth All Clauses</b> batches all lines into 1 call.
      </p>

      <div id="sabdaAiStatus" class="sabda-ai-status"></div>

      <div class="sabda-ai-footer">
        <div style="display:flex; gap:6px; flex-wrap:wrap;">
          <button type="button" class="btn sm" id="sabdaAiTest">Test Key</button>
          <button type="button" class="btn sm" id="sabdaAiDisable">Local Only (Off)</button>
        </div>
        <div style="display:flex; gap:6px;">
          <button type="button" class="btn sm" id="sabdaAiCancel">Cancel</button>
          <button type="button" class="btn primary sm" id="sabdaAiSave">Save &amp; Activate</button>
        </div>
      </div>
    </div>
  </div>
</div>
<script>
(() => {{
  const backdrop = document.getElementById("sabdaAiBackdrop");
  const closeBtn = document.getElementById("sabdaAiClose");
  const cancelBtn = document.getElementById("sabdaAiCancel");
  const gridEl = document.getElementById("sabdaAiGrid");
  const keyInput = document.getElementById("sabdaAiKey");
  const eyeBtn = document.getElementById("sabdaAiEye");
  const clearKeyBtn = document.getElementById("sabdaAiClearKey");
  const savedHint = document.getElementById("sabdaAiSavedHint");
  const keyLink = document.getElementById("sabdaAiKeyLink");
  const modelSel = document.getElementById("sabdaAiModelSelect");
  const modelInput = document.getElementById("sabdaAiModelInput");
  const fetchModelsBtn = document.getElementById("sabdaAiFetchModels");
  const baseWrap = document.getElementById("sabdaAiBaseWrap");
  const baseInput = document.getElementById("sabdaAiBaseUrl");
  const effortSel = document.getElementById("sabdaAiEffort");
  const detailSel = document.getElementById("sabdaAiDetail");
  const statusEl = document.getElementById("sabdaAiStatus");
  const testBtn = document.getElementById("sabdaAiTest");
  const disableBtn = document.getElementById("sabdaAiDisable");
  const saveBtn = document.getElementById("sabdaAiSave");
  const leftPane = document.getElementById("leftPane");
  if (!backdrop) return;

  const PROVIDER_ORDER = ["gemini", "claude", "openai", "deepseek", "custom"];
  let aiConfig = null;
  let selectedProvider = localStorage.getItem("sabda_last_ai_provider") || "gemini";
  let sessionTokens = 0;
  let togglingMode = false;

  function escHtml(s) {{
    if (typeof esc === "function") return esc(s);
    return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }}

  function getUiOutputLang() {{
    if (typeof currentLang === "string" && (currentLang === "zh" || currentLang === "en" || currentLang === "both")) {{
      return currentLang;
    }}
    return "both";
  }}

  function getBadgeEl() {{
    return document.querySelector("header .token-badge");
  }}

  function findSavedProvider() {{
    if (!aiConfig || !aiConfig.providers) return "";
    const pref = localStorage.getItem("sabda_last_ai_provider") || selectedProvider || "";
    if (pref && aiConfig.providers[pref]) {{
      const p = aiConfig.providers[pref];
      if (p.has_key || (!p.requires_key && p.saved_base_url)) return pref;
    }}
    for (const id of PROVIDER_ORDER) {{
      const p = aiConfig.providers[id];
      if (p && p.has_key) return id;
    }}
    return "";
  }}

  function ensureGearButton() {{
    const badge = getBadgeEl();
    if (!badge || document.getElementById("sabdaAiGearBtn")) return;
    const gear = document.createElement("button");
    gear.id = "sabdaAiGearBtn";
    gear.type = "button";
    gear.className = "pill";
    gear.textContent = "⚙";
    gear.title = "AI Assistant Settings (Provider / Model / Token Saver)";
    gear.style.padding = "4px 8px";
    gear.addEventListener("click", () => openModal(""));
    badge.insertAdjacentElement("afterend", gear);
  }}

  function renderHeaderBadge() {{
    const badge = getBadgeEl();
    if (!badge) return;
    ensureGearButton();
    const isConf = Boolean(aiConfig && aiConfig.configured);
    const label = isConf ? (aiConfig.active_label || "AI") : "Local";
    const model = isConf ? (aiConfig.active_model || "") : "";
    const effort = (aiConfig && aiConfig.thinking_effort) || "low";
    const savedId = findSavedProvider();
    const savedLabel = savedId && aiConfig && aiConfig.providers[savedId] ? aiConfig.providers[savedId].label : "";
    badge.textContent = isConf
      ? `✦ ${{label}} · ${{sessionTokens}} Tokens`
      : `Local · ${{sessionTokens}} Tokens`;
    badge.classList.toggle("ai-active", isConf);
    if (isConf) {{
      badge.title = `AI Active: ${{label}} (${{model}} · effort=${{effort}}) — Tap to switch to Local 0-Token Mode (click ⚙ for settings)`;
    }} else if (savedLabel) {{
      badge.title = `Local 0-Token Mode — Tap to switch ON ${{savedLabel}} (click ⚙ for settings)`;
    }} else {{
      badge.title = "Local 0-Token Mode — Tap to set Gemini / Claude / ChatGPT / DeepSeek API key";
    }}
  }}

  function addSessionTokens(n) {{
    const add = Number(n) || 0;
    if (add <= 0) return;
    if (typeof window.updateTokenBadge === "function") {{
      window.updateTokenBadge(add);
    }} else {{
      sessionTokens += add;
      renderHeaderBadge();
    }}
  }}

  // Keep provider label intact even when existing updateTokenBadge(n) is called
  if (typeof window.updateTokenBadge === "function") {{
    const origUpdate = window.updateTokenBadge;
    window.updateTokenBadge = function(added) {{
      const n = Number(added) || 0;
      if (n > 0) sessionTokens += n;
      try {{ origUpdate(added); }} catch (_) {{}}
      renderHeaderBadge();
    }};
  }}

  function setStatus(kind, msg) {{
    statusEl.className = "sabda-ai-status" + (kind ? " " + kind : "");
    statusEl.textContent = msg || "";
  }}

  function populateProviderGrid() {{
    if (!aiConfig || !aiConfig.providers) return;
    gridEl.innerHTML = PROVIDER_ORDER.filter(id => aiConfig.providers[id]).map(id => {{
      const p = aiConfig.providers[id];
      const dot = p.has_key ? `<span class="sabda-ai-dot" title="API key saved"></span>` : "";
      const sel = id === selectedProvider ? " selected" : "";
      return `<button type="button" class="sabda-ai-card${{sel}}" data-provider="${{id}}">
        <span class="sabda-ai-card-name">${{escHtml(p.label)}} ${{dot}}</span>
        <span class="sabda-ai-card-vendor">${{escHtml(p.vendor)}}</span>
      </button>`;
    }}).join("");
  }}

  function populateProviderForm(pid) {{
    if (!aiConfig || !aiConfig.providers || !aiConfig.providers[pid]) return;
    selectedProvider = pid;
    const p = aiConfig.providers[pid];
    populateProviderGrid();

    keyInput.value = "";
    keyInput.type = "password";
    eyeBtn.textContent = "Show";
    if (p.has_key) {{
      keyInput.placeholder = `Saved: ${{p.masked_key}} (leave blank to keep)`;
      savedHint.textContent = `· Saved (${{p.masked_key}})`;
      clearKeyBtn.style.display = "inline-block";
    }} else {{
      keyInput.placeholder = p.key_placeholder || "Paste API key...";
      savedHint.textContent = "";
      clearKeyBtn.style.display = "none";
    }}

    if (p.key_url) {{
      keyLink.href = p.key_url;
      keyLink.style.display = "inline";
    }} else {{
      keyLink.style.display = "none";
    }}

    const savedModel = p.saved_model || p.default_model || "";
    const labels = p.model_labels || {{}};
    const models = Array.from(new Set([savedModel, ...(p.models || [])].filter(Boolean)));
    modelSel.innerHTML = models.map(m => `<option value="${{escHtml(m)}}">${{escHtml(labels[m] || m)}}</option>`).join("");
    modelSel.value = savedModel;
    modelInput.value = savedModel;

    baseWrap.style.display = pid === "custom" ? "block" : "none";
    baseInput.value = p.saved_base_url || p.default_base_url || "";

    if (effortSel) effortSel.value = aiConfig.thinking_effort || "low";
    if (detailSel) detailSel.value = aiConfig.smooth_detail || "concise";
  }}

  async function loadConfig() {{
    try {{
      const r = await fetch("/api/ai/config");
      if (!r.ok) return;
      aiConfig = await r.json();
      if (aiConfig.active_provider && aiConfig.providers[aiConfig.active_provider]) {{
        selectedProvider = aiConfig.active_provider;
        localStorage.setItem("sabda_last_ai_provider", selectedProvider);
      }}
      renderHeaderBadge();
      enableAllAiButtons();
    }} catch (_) {{}}
  }}

  async function toggleLocalAiMode() {{
    if (togglingMode) return;
    if (!aiConfig) await loadConfig();
    if (!aiConfig) {{
      openModal("");
      return;
    }}
    togglingMode = true;
    try {{
      if (aiConfig.configured) {{
        if (aiConfig.active_provider) {{
          localStorage.setItem("sabda_last_ai_provider", aiConfig.active_provider);
        }}
        const r = await fetch("/api/ai/config", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ disable: true }}),
        }});
        if (r.ok) {{
          aiConfig = await r.json();
          renderHeaderBadge();
        }}
      }} else {{
        const target = findSavedProvider();
        if (!target) {{
          openModal("Select an AI provider (Gemini, Claude, ChatGPT, or DeepSeek) and paste your API key to activate.");
          return;
        }}
        const r = await fetch("/api/ai/config", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify({{ provider: target, api_key: "__KEEP__" }}),
        }});
        if (r.ok) {{
          aiConfig = await r.json();
          selectedProvider = target;
          localStorage.setItem("sabda_last_ai_provider", target);
          renderHeaderBadge();
          enableAllAiButtons();
        }}
      }}
    }} finally {{
      togglingMode = false;
    }}
  }}

  async function openModal(hintMsg) {{
    await loadConfig();
    if (aiConfig) populateProviderForm(selectedProvider);
    setStatus(hintMsg ? "info" : "", hintMsg || "");
    backdrop.classList.add("open");
  }}

  function closeModal() {{
    backdrop.classList.remove("open");
  }}

  // Bind top badge = 1-tap Local <-> AI toggle
  const badge = getBadgeEl();
  if (badge) {{
    badge.addEventListener("click", () => toggleLocalAiMode());
  }}

  gridEl.addEventListener("click", (e) => {{
    const card = e.target.closest("[data-provider]");
    if (!card) return;
    setStatus("", "");
    populateProviderForm(card.getAttribute("data-provider"));
  }});

  modelSel.addEventListener("change", () => {{
    modelInput.value = modelSel.value;
  }});

  eyeBtn.addEventListener("click", () => {{
    const show = keyInput.type === "password";
    keyInput.type = show ? "text" : "password";
    eyeBtn.textContent = show ? "Hide" : "Show";
  }});

  closeBtn.addEventListener("click", closeModal);
  cancelBtn.addEventListener("click", closeModal);
  backdrop.addEventListener("mousedown", (e) => {{
    if (e.target === backdrop) closeModal();
  }});
  document.addEventListener("keydown", (e) => {{
    if (e.key === "Escape" && backdrop.classList.contains("open")) closeModal();
  }});

  fetchModelsBtn.addEventListener("click", async () => {{
    setStatus("info", `Fetching available models for ${{selectedProvider}}…`);
    fetchModelsBtn.disabled = true;
    try {{
      const r = await fetch("/api/ai/models", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          provider: selectedProvider,
          api_key: keyInput.value.trim() || "__KEEP__",
          base_url: baseInput.value.trim(),
        }}),
      }});
      const d = await r.json();
      if (d.ok && Array.isArray(d.models) && d.models.length) {{
        const p = (aiConfig && aiConfig.providers && aiConfig.providers[selectedProvider]) || {{}};
        const labels = p.model_labels || {{}};
        const cur = modelInput.value.trim();
        const list = Array.from(new Set([cur, ...d.models].filter(Boolean)));
        modelSel.innerHTML = list.map(m => `<option value="${{escHtml(m)}}">${{escHtml(labels[m] || m)}}</option>`).join("");
        modelSel.value = cur || list[0];
        setStatus("ok", `Loaded ${{d.models.length}} models from ${{selectedProvider}}.`);
      }} else {{
        setStatus("err", d.error || "Could not fetch model list.");
      }}
    }} catch (err) {{
      setStatus("err", String(err.message || err));
    }} finally {{
      fetchModelsBtn.disabled = false;
    }}
  }});

  testBtn.addEventListener("click", async () => {{
    const model = modelInput.value.trim() || modelSel.value;
    setStatus("info", `Testing ${{selectedProvider}} (${{model}})…`);
    testBtn.disabled = true;
    try {{
      const r = await fetch("/api/ai/test", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          provider: selectedProvider,
          model,
          api_key: keyInput.value.trim() || "__KEEP__",
          base_url: baseInput.value.trim(),
        }}),
      }});
      const d = await r.json();
      if (d.ok) {{
        if (d.tokens_used) {{
          sessionTokens += Number(d.tokens_used) || 0;
          renderHeaderBadge();
        }}
        setStatus("ok", `✓ Connected to ${{d.model}} (${{d.latency_ms}} ms · ${{d.tokens_used || 0}} tokens). Click "Save & Activate" to use it.`);
      }} else {{
        setStatus("err", `Connection failed: ${{d.error || "Unknown error"}}`);
      }}
    }} catch (err) {{
      setStatus("err", `Connection error: ${{err.message || err}}`);
    }} finally {{
      testBtn.disabled = false;
    }}
  }});

  clearKeyBtn.addEventListener("click", async () => {{
    const r = await fetch("/api/ai/config", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{ provider: selectedProvider, clear_key: true }}),
    }});
    if (r.ok) {{
      aiConfig = await r.json();
      populateProviderForm(selectedProvider);
      renderHeaderBadge();
      setStatus("info", `Cleared saved key for ${{selectedProvider}}.`);
    }}
  }});

  disableBtn.addEventListener("click", async () => {{
    const r = await fetch("/api/ai/config", {{
      method: "POST",
      headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{
        disable: true,
        thinking_effort: effortSel ? effortSel.value : "low",
        smooth_detail: detailSel ? detailSel.value : "concise",
      }}),
    }});
    if (r.ok) {{
      aiConfig = await r.json();
      renderHeaderBadge();
      setStatus("info", "Switched to Local-Only (0 Tokens). Your saved keys are kept for later.");
      setTimeout(closeModal, 600);
    }}
  }});

  saveBtn.addEventListener("click", async () => {{
    const p = aiConfig && aiConfig.providers && aiConfig.providers[selectedProvider];
    const enteredKey = keyInput.value.trim();
    if (p && p.requires_key && !enteredKey && !p.has_key) {{
      setStatus("err", `Please paste your ${{p.label}} API key before saving.`);
      keyInput.focus();
      return;
    }}
    const model = modelInput.value.trim() || modelSel.value;
    saveBtn.disabled = true;
    try {{
      const r = await fetch("/api/ai/config", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          provider: selectedProvider,
          model,
          api_key: enteredKey || "__KEEP__",
          base_url: baseInput.value.trim(),
          thinking_effort: effortSel ? effortSel.value : "low",
          smooth_detail: detailSel ? detailSel.value : "concise",
        }}),
      }});
      const d = await r.json();
      if (r.ok) {{
        aiConfig = d;
        localStorage.setItem("sabda_last_ai_provider", selectedProvider);
        populateProviderForm(selectedProvider);
        renderHeaderBadge();
        enableAllAiButtons();
        setStatus("ok", `✓ Saved ${{aiConfig.active_label}} (${{aiConfig.active_model}} · effort=${{aiConfig.thinking_effort}}).`);
        setTimeout(closeModal, 650);
      }} else {{
        setStatus("err", d.detail || "Failed to save AI settings.");
      }}
    }} catch (err) {{
      setStatus("err", String(err.message || err));
    }} finally {{
      saveBtn.disabled = false;
    }}
  }});

  // Intercept /api/ai/smooth to auto-inject UI `output_lang` (zh/en/both) for token savings,
  // and auto-open settings modal if any AI endpoint reports `unconfigured`.
  const prevFetch = window.fetch.bind(window);
  window.fetch = async function(input, init) {{
    const urlStr = typeof input === "string" ? input : (input && input.url) || "";
    let effInit = init;
    if (urlStr === "/api/ai/smooth" && init && typeof init.body === "string") {{
      try {{
        const bodyObj = JSON.parse(init.body);
        if (bodyObj && !bodyObj.output_lang) {{
          bodyObj.output_lang = getUiOutputLang();
          effInit = Object.assign({{}}, init, {{ body: JSON.stringify(bodyObj) }});
        }}
      }} catch (_) {{}}
    }}
    const resp = await prevFetch(input, effInit);
    if (resp.ok && (urlStr.startsWith("/api/ai/smooth") || urlStr.startsWith("/api/ai/oov"))) {{
      try {{
        const data = await resp.clone().json();
        if (data && data.status === "unconfigured") {{
          openModal("Select an AI provider (Gemini, Claude, ChatGPT, or DeepSeek) and save your API key to activate AI Smooth & Commentary.");
        }} else if (data && data.tokens_used && typeof window.updateTokenBadge !== "function") {{
          sessionTokens += Number(data.tokens_used) || 0;
          renderHeaderBadge();
        }}
      }} catch (_) {{}}
    }}
    return resp;
  }};

  let mutating = false;

  function renderDraftHtml(d) {{
    const lang = getUiOutputLang();
    const tokLbl = d.source === "cache_zero_token" ? "0 tokens · cache" : `${{d.tokens_used || 0}} tokens`;
    let html = `<div class="sabda-ai-draft-hdr">AI DRAFT (${{escHtml(d.source || d.model || "AI")}} · ${{tokLbl}})</div>`;
    if (lang !== "en" && d.translation_zh) html += `<div><b>繁中譯文：</b>${{escHtml(d.translation_zh)}}</div>`;
    if (lang !== "zh" && d.translation_en) html += `<div><b>EN:</b> ${{escHtml(d.translation_en)}}</div>`;
    if (lang !== "en" && d.commentary_zh) html += `<div style="margin-top:5px; color:var(--muted);"><b>註釋：</b>${{escHtml(d.commentary_zh)}}</div>`;
    if (lang !== "zh" && d.commentary_en) html += `<div style="margin-top:3px; color:var(--muted);"><b>Note:</b> ${{escHtml(d.commentary_en)}}</div>`;
    return html;
  }}

  function buildIndicTokenSummary(c) {{
    return (c.tokens || []).map(t => ({{
      original: t.original,
      iast: t.iast,
      tag: t.tag,
      gloss_zh: t.gloss_zh,
      gloss_en: t.gloss_en,
      components: (t.components || []).map(cp => ({{
        form: cp.form,
        lemma: cp.lemma,
        tag: cp.tag,
        gloss_zh: cp.gloss_zh,
        gloss_en: cp.gloss_en,
      }})),
    }}));
  }}

  function buildTibetanPhraseSummary(c) {{
    return (c.phrases || []).map(p => ({{
      role: p.role_en || p.case_en || p.role || "",
      tokens: (p.tokens || []).filter(t => !t.is_punct).map(t => ({{
        stem: t.stem,
        gloss_zh: t.gloss_zh,
        gloss_en: t.gloss_en,
        verb: t.verb ? {{ primary_tense: t.verb.primary_tense, lemma: t.verb.lemma }} : null,
      }})),
    }}));
  }}

  // Ensure AI Smooth buttons are active on EVERY clause (both top clause header & bottom actions)
  function enableAllAiButtons() {{
    if (!leftPane || mutating) return;
    mutating = true;
    try {{
      leftPane.querySelectorAll("button").forEach(btn => {{
        const oc = btn.getAttribute("onclick") || "";
        if (oc.includes("Smooth") || btn.textContent.includes("AI Smooth")) {{
          btn.disabled = false;
        }} else if (oc.includes("OOV") && !btn.textContent.includes("(0)")) {{
          btn.disabled = false;
        }}
      }});
      injectIndicSmoothButtons();
      injectClauseHeaderSmoothButtons();
      injectSmoothAllBar();
    }} finally {{
      mutating = false;
    }}
  }}

  function injectIndicSmoothButtons() {{
    if (!leftPane) return;
    leftPane.querySelectorAll(".clause-actions").forEach(bar => {{
      if (bar.querySelector(".sabda-indic-smooth-btn")) return;
      const typstBtn = bar.querySelector('button[onclick*="copyIndicExport"]');
      if (!typstBtn) return;
      const m = (typstBtn.getAttribute("onclick") || "").match(/copyIndicExport\\((\\d+)/);
      if (!m) return;
      const ci = Number(m[1]);
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn sm sabda-indic-smooth-btn";
      btn.textContent = "✨ AI Smooth & Commentary";
      btn.addEventListener("click", () => runIndicAiSmooth(ci, bar, btn));
      bar.appendChild(btn);
    }});
  }}

  function injectClauseHeaderSmoothButtons() {{
    if (!leftPane) return;
    leftPane.querySelectorAll(".card").forEach(card => {{
      const h2 = card.querySelector("h2");
      const bar = card.querySelector(".clause-actions");
      if (!h2 || !bar || h2.querySelector(".sabda-clause-hdr-btn")) return;

      const tibBtn = bar.querySelector('button[onclick*="callAISmooth"]');
      const indBtn = bar.querySelector(".sabda-indic-smooth-btn");
      let mode = "";
      let ci = -1;
      if (tibBtn) {{
        const m = (tibBtn.getAttribute("onclick") || "").match(/callAISmooth\\((\\d+)/);
        if (m) {{ mode = "tibetan"; ci = Number(m[1]); }}
      }} else if (indBtn) {{
        const typstBtn = bar.querySelector('button[onclick*="copyIndicExport"]');
        const m = typstBtn && (typstBtn.getAttribute("onclick") || "").match(/copyIndicExport\\((\\d+)/);
        if (m) {{ mode = "indic"; ci = Number(m[1]); }}
      }}
      if (!mode || ci < 0) return;

      h2.classList.add("sabda-clause-hdr");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "btn sm sabda-clause-hdr-btn";
      btn.setAttribute("data-smooth-mode", mode);
      btn.setAttribute("data-smooth-ci", String(ci));
      btn.textContent = "✨ AI Smooth & Commentary";
      btn.addEventListener("click", async () => {{
        if (!aiConfig || !aiConfig.configured) {{
          openModal("Choose Gemini, Claude, ChatGPT, or DeepSeek and save your API key to activate AI Smooth & Commentary.");
          return;
        }}
        if (mode === "tibetan") {{
          if (typeof window.callAISmooth === "function") {{
            btn.disabled = true;
            try {{
              await window.callAISmooth(ci);
              const out = document.getElementById(`ai-out-bo-${{ci}}`);
              if (out) out.scrollIntoView({{ behavior: "smooth", block: "nearest" }});
            }} finally {{
              btn.disabled = false;
            }}
          }} else if (tibBtn) {{
            tibBtn.click();
          }}
        }} else {{
          await runIndicAiSmooth(ci, bar, btn);
        }}
      }});
      h2.appendChild(btn);
    }});
  }}

  function ensureIndicOutBox(ci) {{
    const hdrBtn = leftPane && leftPane.querySelector(`.sabda-clause-hdr-btn[data-smooth-mode="indic"][data-smooth-ci="${{ci}}"]`);
    const card = hdrBtn ? hdrBtn.closest(".card") : null;
    if (!card) return null;
    const bar = card.querySelector(".clause-actions");
    let outBox = card.querySelector(`.sabda-indic-smooth-out[data-ci="${{ci}}"]`);
    if (!outBox && bar) {{
      outBox = document.createElement("div");
      outBox.className = "sabda-ai-draft sabda-indic-smooth-out";
      outBox.setAttribute("data-ci", String(ci));
      bar.insertAdjacentElement("beforebegin", outBox);
    }}
    return outBox;
  }}

  function injectSmoothAllBar() {{
    if (!leftPane) return;
    const existing = leftPane.querySelector(".sabda-smooth-all-bar");
    const hdrBtns = Array.from(leftPane.querySelectorAll(".card h2 .sabda-clause-hdr-btn"));
    if (hdrBtns.length < 2) {{
      if (existing) existing.remove();
      return;
    }}
    if (existing) return;

    const wrap = document.createElement("div");
    wrap.className = "sabda-smooth-all-bar";
    const allBtn = document.createElement("button");
    allBtn.type = "button";
    allBtn.className = "btn sm sabda-clause-hdr-btn";
    allBtn.textContent = `✨ AI Smooth All Clauses (${{hdrBtns.length}} · 1 Call)`;
    allBtn.title = "Batch all clauses into a single token-saving AI request with cross-clause context";
    allBtn.addEventListener("click", () => runBatchSmoothAll(allBtn));
    wrap.appendChild(allBtn);
    const firstCard = leftPane.querySelector(".card");
    if (firstCard) leftPane.insertBefore(wrap, firstCard);
  }}

  async function runBatchSmoothAll(allBtn) {{
    if (!aiConfig || !aiConfig.configured) {{
      openModal("Choose Gemini, Claude, ChatGPT, or DeepSeek and save your API key to activate AI Smooth & Commentary.");
      return;
    }}
    const hdrBtns = Array.from(leftPane.querySelectorAll(".card h2 .sabda-clause-hdr-btn"));
    if (!hdrBtns.length) return;
    const mode = hdrBtns[0].getAttribute("data-smooth-mode") || "tibetan";
    const outputLang = getUiOutputLang();

    let clausesPayload = [];
    if (mode === "indic") {{
      const list = (typeof tabState !== "undefined" && tabState.indic && tabState.indic.analysis && tabState.indic.analysis.indic_clauses) || [];
      clausesPayload = list.map((c, ci) => ({{
        index: ci,
        clause_tibetan: c.original || c.iast || "",
        phrases_summary: buildIndicTokenSummary(c),
        local_zh: c.local_translation_zh || "",
        local_en: c.local_translation_en || "",
      }}));
    }} else {{
      const list = (typeof tabState !== "undefined" && tabState.tibetan && tabState.tibetan.analysis && tabState.tibetan.analysis.clauses) || [];
      clausesPayload = list.map((c, ci) => ({{
        index: ci,
        clause_tibetan: c.tibetan || "",
        phrases_summary: buildTibetanPhraseSummary(c),
        local_zh: c.local_translation_zh || "",
        local_en: c.local_translation_en || "",
      }}));
    }}
    if (!clausesPayload.length) return;

    allBtn.disabled = true;
    const origTxt = allBtn.textContent;
    allBtn.textContent = `Batch smoothing ${{clausesPayload.length}} clauses (1 call)…`;

    // Show loading banner in every clause
    clausesPayload.forEach(cl => {{
      if (mode === "indic") {{
        const box = ensureIndicOutBox(cl.index);
        if (box) box.innerHTML = `<div class="sabda-ai-draft-hdr">Batch smoothing all clauses (1 token-saving call)…</div>`;
      }} else {{
        const box = document.getElementById(`ai-out-bo-${{cl.index}}`);
        if (box) box.innerHTML = `<div class="sabda-ai-draft"><div class="sabda-ai-draft-hdr">Batch smoothing all clauses (1 token-saving call)…</div></div>`;
      }}
    }});

    try {{
      const r = await fetch("/api/ai/smooth_batch", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          clauses: clausesPayload,
          lang_mode: mode,
          output_lang: outputLang,
        }}),
      }});
      const d = await r.json();
      if (d.tokens_used) addSessionTokens(d.tokens_used);

      if (d.status === "unconfigured") {{
        clausesPayload.forEach(cl => {{
          if (mode === "indic") {{
            const box = ensureIndicOutBox(cl.index);
            if (box) box.remove();
          }} else {{
            const box = document.getElementById(`ai-out-bo-${{cl.index}}`);
            if (box) box.innerHTML = "";
          }}
        }});
        return;
      }}

      if (d.status === "error" && (!Array.isArray(d.items) || !d.items.length)) {{
        const errHtml = `<div class="sabda-ai-draft-hdr">AI ERROR</div><div>${{escHtml(d.message || "Batch smooth failed")}}</div>`;
        clausesPayload.forEach(cl => {{
          if (mode === "indic") {{
            const box = ensureIndicOutBox(cl.index);
            if (box) box.innerHTML = errHtml;
          }} else {{
            const box = document.getElementById(`ai-out-bo-${{cl.index}}`);
            if (box) box.innerHTML = `<div class="sabda-ai-draft">${{errHtml}}</div>`;
          }}
        }});
        return;
      }}

      (d.items || []).forEach(item => {{
        const ci = Number(item.index);
        const inner = item.status === "error"
          ? `<div class="sabda-ai-draft-hdr">AI ERROR</div><div>${{escHtml(item.message || "Unknown error")}}</div>`
          : renderDraftHtml(item);
        if (mode === "indic") {{
          const box = ensureIndicOutBox(ci);
          if (box) box.innerHTML = inner;
        }} else {{
          const box = document.getElementById(`ai-out-bo-${{ci}}`);
          if (box) box.innerHTML = `<div class="sabda-ai-draft">${{inner}}</div>`;
        }}
      }});
    }} catch (err) {{
      const errHtml = `<div class="sabda-ai-draft-hdr">AI ERROR</div><div>${{escHtml(err.message || err)}}</div>`;
      clausesPayload.forEach(cl => {{
        if (mode === "indic") {{
          const box = ensureIndicOutBox(cl.index);
          if (box) box.innerHTML = errHtml;
        }} else {{
          const box = document.getElementById(`ai-out-bo-${{cl.index}}`);
          if (box) box.innerHTML = `<div class="sabda-ai-draft">${{errHtml}}</div>`;
        }}
      }});
    }} finally {{
      allBtn.textContent = origTxt;
      allBtn.disabled = false;
    }}
  }}

  async function runIndicAiSmooth(ci, bar, btn) {{
    if (!aiConfig || !aiConfig.configured) {{
      openModal("Choose Gemini, Claude, ChatGPT, or DeepSeek and save your API key to activate AI Smooth & Commentary.");
      return;
    }}
    const analysis = typeof tabState !== "undefined" && tabState.indic ? tabState.indic.analysis : null;
    const c = analysis && analysis.indic_clauses ? analysis.indic_clauses[ci] : null;
    if (!c) return;

    const card = bar.closest(".card") || bar.parentElement;
    let outBox = card.querySelector(`.sabda-indic-smooth-out[data-ci="${{ci}}"]`);
    if (!outBox) {{
      outBox = document.createElement("div");
      outBox.className = "sabda-ai-draft sabda-indic-smooth-out";
      outBox.setAttribute("data-ci", String(ci));
      bar.insertAdjacentElement("beforebegin", outBox);
    }}
    outBox.innerHTML = `<div class="sabda-ai-draft-hdr">Generating AI Smooth &amp; Commentary…</div>`;
    outBox.scrollIntoView({{ behavior: "smooth", block: "nearest" }});
    btn.disabled = true;

    try {{
      const r = await fetch("/api/ai/smooth", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: JSON.stringify({{
          clause_tibetan: c.original || c.iast || "",
          phrases_summary: buildIndicTokenSummary(c),
          local_zh: c.local_translation_zh || "",
          local_en: c.local_translation_en || "",
          lang_mode: "indic",
          output_lang: getUiOutputLang(),
        }}),
      }});
      const d = await r.json();
      if (d.tokens_used) addSessionTokens(d.tokens_used);

      if (d.status === "error") {{
        outBox.innerHTML = `<div class="sabda-ai-draft-hdr">AI ERROR</div><div>${{escHtml(d.message || "Unknown error")}}</div>`;
      }} else if (d.status === "unconfigured") {{
        outBox.remove();
      }} else {{
        outBox.innerHTML = renderDraftHtml(d);
      }}
    }} catch (err) {{
      outBox.innerHTML = `<div class="sabda-ai-draft-hdr">AI ERROR</div><div>${{escHtml(err.message || err)}}</div>`;
    }} finally {{
      btn.disabled = false;
    }}
  }}

  if (leftPane) {{
    const mo = new MutationObserver(() => enableAllAiButtons());
    mo.observe(leftPane, {{ childList: true, subtree: true }});
  }}

  // Initial sync on load
  document.querySelectorAll("header .toolbar button, header .toolbar .pill").forEach(el => {{
    if (el.textContent && el.textContent.trim() === "繁中") el.style.display = "none";
  }});
  if (typeof currentLang === "string" && currentLang === "zh" && typeof window.setLang === "function") {{
    try {{ window.setLang("both"); }} catch (_) {{}}
  }}

  loadConfig();
}})();
</script>
{BODY_END}"""


def strip_existing(text: str) -> str:
    text = re.sub(
        r"\n?" + re.escape(CSS_START) + r".*?" + re.escape(CSS_END) + r"\n?",
        "\n",
        text,
        flags=re.S,
    )
    text = re.sub(
        r"\n?" + re.escape(BODY_START) + r".*?" + re.escape(BODY_END) + r"\n?",
        "\n",
        text,
        flags=re.S,
    )
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description="Install/remove AI Assistant Settings Modal & Token-Saver Smooth UI in client/index.html")
    parser.add_argument("--remove", action="store_true", help="Remove the AI UI block cleanly")
    parser.add_argument("--target", type=Path, default=INDEX_HTML, help="Path to client/index.html")
    args = parser.parse_args()

    target = args.target
    if not target.exists():
        raise FileNotFoundError(f"Could not find {target}")

    backup = target.with_suffix(".html.ai.bak")
    if not backup.exists():
        shutil.copy2(target, backup)
        print(f"[AI-UI] Saved one-time backup -> {backup}")

    raw = target.read_text(encoding="utf-8")
    cleaned = strip_existing(raw)

    if args.remove:
        target.write_text(cleaned, encoding="utf-8")
        print(f"✓ Removed AI Assistant UI block from {target}")
        return

    m_style = re.search(r"\n([ \t]*</style>)", cleaned)
    m_body = re.search(r"\n([ \t]*</body>)", cleaned)
    if not m_style or not m_body:
        raise RuntimeError("Could not locate </style> or </body> anchor in client/index.html")

    updated = cleaned[: m_style.start()] + "\n" + AI_CSS + "\n" + m_style.group(1) + cleaned[m_style.end() :]
    m_body = re.search(r"\n([ \t]*</body>)", updated)
    updated = updated[: m_body.start()] + "\n" + AI_BODY + "\n" + m_body.group(1) + updated[m_body.end() :]
    target.write_text(updated, encoding="utf-8")
    print(f"✓ Installed AI Assistant Token-Saver UI (v4) into {target}")
    print("  Next: ./sabdavidya.sh restart  and hard-refresh browser (Ctrl+Shift+R).")


if __name__ == "__main__":
    main()
