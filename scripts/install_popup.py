#!/usr/bin/env python3
"""
Śabdavidyā — scripts/install_popup.py
Idempotently adds a floating Pop-up Dictionary Tab (+ 0 ms client-side lookup cache)
to `client/index.html` without touching any existing layout, themes, or handlers.

Usage:
  python3 scripts/install_popup.py          # install or upgrade (auto-backups client/index.html.bak)
  python3 scripts/install_popup.py --remove # cleanly remove the pop-up injection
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

CSS_START = "/* SABDA_POPUP_CSS_START */"
CSS_END = "/* SABDA_POPUP_CSS_END */"
BODY_START = "<!-- SABDA_POPUP_BODY_START -->"
BODY_END = "<!-- SABDA_POPUP_BODY_END -->"

POPUP_CSS = f"""{CSS_START}
    /* Floating Pop-up Dictionary Tab */
    .sabda-popup {{
      position: fixed;
      z-index: 90;
      width: min(460px, calc(100vw - 24px));
      max-height: min(62vh, 520px);
      display: none;
      flex-direction: column;
      background: var(--surface);
      color: var(--text);
      border: 1.5px solid var(--accent);
      border-radius: 10px;
      box-shadow: 0 14px 36px rgba(0, 0, 0, 0.24);
      overflow: hidden;
    }}
    .sabda-popup.open {{ display: flex; }}
    .sabda-popup-hdr {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      padding: 8px 11px;
      background: var(--surface-alt);
      border-bottom: 1px solid var(--border);
      cursor: move;
      user-select: none;
    }}
    .sabda-popup-title-wrap {{
      display: flex;
      align-items: baseline;
      gap: 7px;
      min-width: 0;
      flex: 1;
      flex-wrap: wrap;
    }}
    .sabda-popup-term {{
      font-weight: 700;
      font-size: 1.08rem;
      color: var(--accent);
      font-family: var(--font-bo), var(--font-indic), var(--font-sans);
      word-break: break-word;
    }}
    .sabda-popup-badge {{
      font-size: 0.7rem;
      font-weight: 700;
      padding: 1px 6px;
      border-radius: 999px;
      background: var(--accent-soft);
      color: var(--accent);
      border: 1px solid var(--border);
    }}
    .sabda-popup-actions {{
      display: flex;
      align-items: center;
      gap: 4px;
      flex-shrink: 0;
    }}
    .sabda-popup-btn {{
      padding: 2px 7px;
      font-size: 0.73rem;
      font-weight: 600;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      cursor: pointer;
    }}
    .sabda-popup-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
    .sabda-popup-meta {{
      padding: 6px 11px;
      font-size: 0.78rem;
      background: var(--accent-soft);
      border-bottom: 1px solid var(--border);
      line-height: 1.45;
    }}
    .sabda-popup-tabs {{
      display: flex;
      gap: 4px;
      flex-wrap: wrap;
      padding: 7px 11px 6px;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }}
    .sabda-popup-tab {{
      padding: 3px 8px;
      font-size: 0.75rem;
      border-radius: 6px;
      border: 1px solid var(--border);
      background: var(--surface-alt);
      color: var(--text);
      cursor: pointer;
    }}
    .sabda-popup-tab.active {{
      background: var(--accent);
      color: #fff;
      border-color: var(--accent);
    }}
    .sabda-popup-body {{
      padding: 8px 12px 12px;
      overflow-y: auto;
      font-size: 0.85rem;
      line-height: 1.55;
    }}
    .sabda-popup-entry {{
      border-bottom: 1px dashed var(--border);
      padding: 7px 0;
    }}
    .sabda-popup-entry:last-child {{ border-bottom: none; }}
    .sabda-popup-dict {{
      font-weight: 700;
      font-size: 0.78rem;
      color: var(--accent);
      margin-bottom: 2px;
    }}
    .sabda-popup-text {{
      white-space: pre-wrap;
      word-break: break-word;
    }}
    .sabda-popup-cmpds {{
      display: flex;
      flex-wrap: wrap;
      gap: 5px;
      margin-top: 5px;
    }}
    .sabda-popup-chip {{
      padding: 1px 7px;
      font-size: 0.75rem;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      cursor: pointer;
      font-family: var(--font-mono);
    }}
    .sabda-popup-chip:hover {{ border-color: var(--accent); color: var(--accent); }}
    .sabda-popup-empty {{
      color: var(--muted);
      font-size: 0.83rem;
      padding: 6px 0;
    }}
{CSS_END}"""

POPUP_BODY = f"""{BODY_START}
<div id="sabdaWordPopup" class="sabda-popup" role="dialog" aria-label="Dictionary Pop-up">
  <div id="sabdaPopupHdr" class="sabda-popup-hdr">
    <div class="sabda-popup-title-wrap">
      <span id="sabdaPopupTerm" class="sabda-popup-term"></span>
      <span id="sabdaPopupBadge" class="sabda-popup-badge"></span>
    </div>
    <div class="sabda-popup-actions">
      <button type="button" class="sabda-popup-btn" id="sabdaPopupPin" title="Send to Right Inspector">→ Sidebar</button>
      <button type="button" class="sabda-popup-btn" id="sabdaPopupCopy" title="Copy selected word">Copy</button>
      <button type="button" class="sabda-popup-btn" id="sabdaPopupClose" title="Close (Esc)">✕</button>
    </div>
  </div>
  <div id="sabdaPopupMeta" class="sabda-popup-meta" style="display:none;"></div>
  <div id="sabdaPopupTabs" class="sabda-popup-tabs"></div>
  <div id="sabdaPopupBody" class="sabda-popup-body"></div>
</div>
<script>
(() => {{
  const popup = document.getElementById("sabdaWordPopup");
  const hdr = document.getElementById("sabdaPopupHdr");
  const termEl = document.getElementById("sabdaPopupTerm");
  const badgeEl = document.getElementById("sabdaPopupBadge");
  const metaEl = document.getElementById("sabdaPopupMeta");
  const tabsEl = document.getElementById("sabdaPopupTabs");
  const bodyEl = document.getElementById("sabdaPopupBody");
  const pinBtn = document.getElementById("sabdaPopupPin");
  const copyBtn = document.getElementById("sabdaPopupCopy");
  const closeBtn = document.getElementById("sabdaPopupClose");
  const leftPane = document.getElementById("leftPane");
  if (!popup || !leftPane) return;

  const RE_TIB = /[\u0F00-\u0FFF]/;
  const RE_INDIC_SCRIPT = /[\u0900-\u097F\u1000-\u109F\u0E00-\u0E7F]/;
  const RE_IAST = /[āīūṛṝḷḹēōṃḥṅñṭḍṇśṣĀĪŪṚṜḶḸĒŌṂḤṄÑṬḌṆŚṢ]/;
  const RE_CJK = /[\u4E00-\u9FFF]/;
  const RE_LATIN_WORD = /^[A-Za-zāīūṛṝḷḹēōṃḥṅñṭḍṇśṣĀĪŪṚṜḶḸĒŌṂḤṄÑṬḌṆŚṢ'\\-]+$/;

  const lookupCache = new Map();
  const MAX_CACHE = 500;
  let popupData = null;
  let popupQuery = "";
  let popupTab = "";
  let clickPopupOn = localStorage.getItem("sabda_click_popup") === "1";
  let lastLeftClick = {{ x: 0, y: 0, ts: 0 }};
  let suppressNextClickUntil = 0;
  let selTimer = null;

  function escHtml(s) {{
    if (typeof esc === "function") return esc(s);
    return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }}

  function cacheSet(key, val) {{
    if (lookupCache.size >= MAX_CACHE) {{
      lookupCache.delete(lookupCache.keys().next().value);
    }}
    lookupCache.set(key, val);
  }}

  // Inject toolbar toggle pill cleanly without modifying existing HTML
  const toolbar = document.querySelector("header .toolbar");
  if (toolbar && !document.getElementById("sabdaPopupToggle")) {{
    const pill = document.createElement("button");
    pill.id = "sabdaPopupToggle";
    pill.type = "button";
    pill.className = "pill" + (clickPopupOn ? " active" : "");
    pill.title = "Toggle pop-up dictionary on word click (text drag-select always opens pop-up)";
    const syncLbl = () => {{
      pill.textContent = clickPopupOn ? "Pop-up: ON" : "Pop-up: Select";
      pill.classList.toggle("active", clickPopupOn);
    }};
    syncLbl();
    pill.addEventListener("click", () => {{
      clickPopupOn = !clickPopupOn;
      localStorage.setItem("sabda_click_popup", clickPopupOn ? "1" : "0");
      syncLbl();
      if (!clickPopupOn) closePopup();
    }});
    toolbar.appendChild(pill);
  }}

  // Thin fetch wrapper: 0 ms client cache for /api/lookup + auto-popup on #leftPane word click
  const origFetch = window.fetch.bind(window);
  window.fetch = async function(input, init) {{
    const urlStr = typeof input === "string" ? input : (input && input.url) || "";
    const method = (init && init.method ? init.method : "GET").toUpperCase();

    if (urlStr.startsWith("/api/verify") && method === "POST") {{
      lookupCache.clear();
      return origFetch(input, init);
    }}

    const isLookup = method === "GET" && urlStr.startsWith("/api/lookup?");
    if (isLookup && lookupCache.has(urlStr)) {{
      const cached = lookupCache.get(urlStr);
      maybeOpenForClick(cached);
      return new Response(JSON.stringify(cached), {{
        status: 200,
        headers: {{ "Content-Type": "application/json" }},
      }});
    }}

    const resp = await origFetch(input, init);
    if (isLookup && resp.ok) {{
      try {{
        const data = await resp.clone().json();
        cacheSet(urlStr, data);
        maybeOpenForClick(data);
      }} catch (_) {{}}
    }}
    return resp;
  }};

  function maybeOpenForClick(data) {{
    if (!clickPopupOn) return;
    const now = Date.now();
    if (now < suppressNextClickUntil) return;
    if (now - lastLeftClick.ts > 1600) return;
    const q = data.stem || data.query || "";
    showPopupData(data, q, lastLeftClick.x, lastLeftClick.y);
  }}

  function cleanSelection(raw) {{
    let s = String(raw || "").replace(/\\s+/g, " ").trim();
    s = s.replace(/^[\\s\\u0F0B\\u0F0C\\u0F0D\\u0F0E\\u0F11\\u0F14।॥။၊.,;:!?()\\[\\]{{}}【】〔〕「」『』"'“”‘’·•]+/, "");
    s = s.replace(/[\\s\\u0F0B\\u0F0C\\u0F0D\\u0F0E\\u0F11\\u0F14।॥။၊.,;:!?()\\[\\]{{}}【】〔〕「」『』"'“”‘’·•]+$/, "");
    return s;
  }}

  function detectSelectionMode(text) {{
    if (RE_TIB.test(text)) return "tibetan";
    if (RE_INDIC_SCRIPT.test(text) || RE_IAST.test(text)) return "indic";
    if (RE_CJK.test(text)) return "search";
    const modeNow = typeof currentMode === "string" ? currentMode : "tibetan";
    if (modeNow === "indic" && RE_LATIN_WORD.test(text)) return "indic";
    return "search";
  }}

  function countEntries(d) {{
    if (!d) return 0;
    if (d.mode_tab === "search") return (d.hits || []).length;
    const e = d.entries || {{}};
    let n = 0;
    for (const k of Object.keys(e)) {{
      if (Array.isArray(e[k])) n += e[k].length;
    }}
    n += (d.local_commentaries || []).length;
    return n;
  }}

  async function lookupSelection(text, x, y) {{
    const mode = detectSelectionMode(text);
    const langNow = typeof indicLang === "string" ? indicLang : "auto";
    termEl.textContent = text;
    badgeEl.textContent = mode === "tibetan" ? "藏文" : (mode === "indic" ? "梵巴" : "檢索");
    metaEl.style.display = "none";
    tabsEl.innerHTML = "";
    bodyEl.innerHTML = `<div class="sabda-popup-empty">Searching…</div>`;
    openPopupAt(x, y);

    try {{
      let data = null;
      if (mode === "tibetan" || mode === "indic") {{
        const url = mode === "tibetan"
          ? `/api/lookup?mode=tibetan&term=${{encodeURIComponent(text)}}`
          : `/api/lookup?mode=indic&term=${{encodeURIComponent(text)}}&lang=${{encodeURIComponent(langNow)}}`;
        if (lookupCache.has(url)) {{
          data = lookupCache.get(url);
        }} else {{
          const r = await origFetch(url);
          if (r.ok) {{
            data = await r.json();
            cacheSet(url, data);
          }}
        }}
      }}

      // Fallback to global FTS5 search if direct lookup has 0 hits or if CJK/English text was selected
      if (!data || countEntries(data) === 0) {{
        const sUrl = `/api/search?q=${{encodeURIComponent(text)}}`;
        let sData = lookupCache.get(sUrl);
        if (!sData) {{
          const sr = await origFetch(sUrl);
          if (sr.ok) {{
            sData = await sr.json();
            cacheSet(sUrl, sData);
          }}
        }}
        if (sData && (sData.hits || []).length > 0) {{
          data = {{ mode_tab: "search", query: text, hits: sData.hits }};
        }}
      }}

      if (data) {{
        showPopupData(data, text, x, y);
      }} else {{
        bodyEl.innerHTML = `<div class="sabda-popup-empty">No dictionary entries found for "${{escHtml(text)}}".</div>`;
      }}
    }} catch (err) {{
      bodyEl.innerHTML = `<div class="sabda-popup-empty">Lookup error: ${{escHtml(err.message || err)}}</div>`;
    }}
  }}

  function openPopupAt(clientX, clientY) {{
    popup.classList.add("open");
    const pad = 12;
    const rect = popup.getBoundingClientRect();
    const w = rect.width || 440;
    const h = Math.min(rect.height || 340, window.innerHeight * 0.62);
    let left = clientX + 14;
    let top = clientY + 18;
    if (left + w + pad > window.innerWidth) left = Math.max(pad, window.innerWidth - w - pad);
    if (left < pad) left = pad;
    if (top + h + pad > window.innerHeight) {{
      const above = clientY - h - 18;
      top = above >= pad ? above : Math.max(pad, window.innerHeight - h - pad);
    }}
    popup.style.left = `${{Math.round(left)}}px`;
    popup.style.top = `${{Math.round(top)}}px`;
  }}

  function closePopup() {{
    popup.classList.remove("open");
  }}

  function showPopupData(d, queryText, x, y) {{
    popupData = d;
    popupQuery = queryText || d.stem || d.query || "";
    termEl.textContent = d.mode_tab === "indic" ? (d.query || popupQuery) : (d.stem || popupQuery);

    if (d.mode_tab === "indic") {{
      badgeEl.textContent = d.verified ? "梵巴 · Verified" : "梵巴";
    }} else if (d.mode_tab === "tibetan") {{
      badgeEl.textContent = d.verified ? "藏文 · Verified" : "藏文";
    }} else {{
      badgeEl.textContent = `全文檢索 (${{(d.hits || []).length}})`;
    }}

    // Meta strip (verb stems / Indic morph / compound sub-chips / verified summary)
    const metaLines = [];
    if (d.verified && (d.verified.gloss_zh || d.verified.gloss_en)) {{
      metaLines.push(`<div><b>Verified:</b> ${{escHtml([d.verified.gloss_zh, d.verified.gloss_en].filter(Boolean).join(" / "))}}</div>`);
    }}
    if (d.mode_tab === "tibetan" && d.verb) {{
      const v = d.verb;
      const stems = [v.present && `現:${{v.present}}`, v.past && `過:${{v.past}}`, v.future && `未:${{v.future}}`, v.imperative && `命:${{v.imperative}}`].filter(Boolean).join(" · ");
      const tr = v.transitivity && v.transitivity !== "unknown" ? ` (${{v.transitivity}})` : "";
      metaLines.push(`<div><b>動詞${{escHtml(tr)}}:</b> <span class="bo-text">${{escHtml(stems)}}</span></div>`);
    }}
    if (d.mode_tab === "indic") {{
      const m = d.morph || {{}};
      const morphBits = [m.tag, m.case_zh, m.case_en].filter(Boolean).join(" · ");
      if (morphBits) metaLines.push(`<div><b>Grammar:</b> ${{escHtml(morphBits)}}</div>`);
      if (d.tibetan_equivalents && d.tibetan_equivalents.length) {{
        metaLines.push(`<div><b>藏文對應:</b> <span class="bo-text">${{escHtml(d.tibetan_equivalents.slice(0, 4).join(" / "))}}</span></div>`);
      }}
      if (d.components && d.components.length > 1) {{
        const chips = d.components.map(c => {{
          const target = c.lemma || c.surface || "";
          return `<button type="button" class="sabda-popup-chip" data-subterm="${{escHtml(target)}}">${{escHtml(c.surface || target)}} → ${{escHtml(target)}}</button>`;
        }}).join("");
        metaLines.push(`<div class="sabda-popup-cmpds">${{chips}}</div>`);
      }}
    }}
    if (metaLines.length) {{
      metaEl.innerHTML = metaLines.join("");
      metaEl.style.display = "block";
    }} else {{
      metaEl.style.display = "none";
    }}

    // Build tabs
    const tabs = getTabsForData(d);
    if (!tabs.some(t => t.id === popupTab && t.count > 0)) {{
      const firstNonEmpty = tabs.find(t => t.count > 0);
      popupTab = firstNonEmpty ? firstNonEmpty.id : (tabs[0] ? tabs[0].id : "");
    }}
    renderPopupTabsAndBody(tabs);
    pinBtn.style.display = d.mode_tab === "search" ? "none" : "inline-block";
    openPopupAt(x, y);
  }}

  function getTabsForData(d) {{
    if (d.mode_tab === "search") {{
      return [{{ id: "hits", label: "檢索結果", count: (d.hits || []).length }}];
    }}
    const e = d.entries || {{}};
    if (d.mode_tab === "indic") {{
      return [
        {{ id: "zh_multi", label: "繁中/多語", count: (e.zh_multi || []).length }},
        {{ id: "en", label: "English", count: (e.en || []).length }},
        {{ id: "inflection", label: "變格/詞根", count: (e.inflection || []).length }},
        {{ id: "thai", label: "泰文巴利", count: (e.thai || []).length }},
        {{ id: "myanmar", label: "緬文巴利", count: (e.myanmar || []).length }},
        {{ id: "comm", label: "佛學註疏", count: (e.zh_commentary || []).length + (d.local_commentaries || []).length }},
      ];
    }}
    return [
      {{ id: "zh", label: "繁中", count: (e.zh || []).length }},
      {{ id: "en", label: "English", count: (e.en || []).length }},
      {{ id: "bo", label: "藏釋", count: (e.bo_commentary || []).length }},
      {{ id: "comm", label: "佛學/註疏", count: (e.multilingual || []).length + (e.zh_commentary || []).length + (e.sa_ref || []).length + (d.local_commentaries || []).length }},
    ];
  }}

  function renderPopupTabsAndBody(tabs) {{
    tabsEl.innerHTML = tabs.map(t =>
      `<button type="button" class="sabda-popup-tab ${{popupTab === t.id ? "active" : ""}}" data-ptab="${{t.id}}">${{escHtml(t.label)}} (${{t.count}})</button>`
    ).join("");

    const d = popupData;
    if (!d) return;

    const renderEntries = (arr, extraCls = "") => {{
      if (!arr || !arr.length) return `<div class="sabda-popup-empty">No entries in this tab.</div>`;
      return arr.map(it => `
        <div class="sabda-popup-entry">
          <div class="sabda-popup-dict">${{escHtml(it.dict)}} <span style="font-weight:400; color:var(--muted);">(${{escHtml(it.headword || "")}})</span></div>
          <div class="sabda-popup-text ${{extraCls}}">${{escHtml(it.plain_text || it.short_gloss || "")}}</div>
        </div>`).join("");
    }};

    if (d.mode_tab === "search") {{
      const hits = d.hits || [];
      bodyEl.innerHTML = hits.length
        ? hits.map(h => `
          <div class="sabda-popup-entry">
            <div class="sabda-popup-dict">${{escHtml(h.dict || h.title || "")}} <span style="font-weight:400; color:var(--muted);">(${{escHtml(h.headword_raw || h.headword || "")}})</span></div>
            <div class="sabda-popup-text">${{escHtml(h.short_gloss || h.plain_text || "")}}</div>
          </div>`).join("")
        : `<div class="sabda-popup-empty">No matching dictionary entries.</div>`;
      return;
    }}

    const e = d.entries || {{}};
    if (d.mode_tab === "indic") {{
      if (popupTab === "zh_multi") bodyEl.innerHTML = renderEntries(e.zh_multi);
      else if (popupTab === "en") bodyEl.innerHTML = renderEntries(e.en);
      else if (popupTab === "inflection") bodyEl.innerHTML = renderEntries(e.inflection);
      else if (popupTab === "thai") bodyEl.innerHTML = renderEntries(e.thai, "indic-text");
      else if (popupTab === "myanmar") bodyEl.innerHTML = renderEntries(e.myanmar, "indic-text");
      else {{
        let out = renderEntries(e.zh_commentary);
        if ((d.local_commentaries || []).length) {{
          out += d.local_commentaries.map(c =>
            `<div class="sabda-popup-entry"><div class="sabda-popup-dict">${{escHtml(c.file)}}</div><div class="sabda-popup-text">${{escHtml(c.excerpt)}}</div></div>`
          ).join("");
        }}
        bodyEl.innerHTML = out;
      }}
      return;
    }}

    if (popupTab === "zh") bodyEl.innerHTML = renderEntries(e.zh);
    else if (popupTab === "en") bodyEl.innerHTML = renderEntries(e.en);
    else if (popupTab === "bo") bodyEl.innerHTML = renderEntries(e.bo_commentary, "bo-text");
    else {{
      const combined = [].concat(e.multilingual || [], e.zh_commentary || [], e.sa_ref || []);
      let out = renderEntries(combined);
      if ((d.local_commentaries || []).length) {{
        out += d.local_commentaries.map(c =>
          `<div class="sabda-popup-entry"><div class="sabda-popup-dict">${{escHtml(c.file)}}</div><div class="sabda-popup-text">${{escHtml(c.excerpt)}}</div></div>`
        ).join("");
      }}
      bodyEl.innerHTML = out;
    }}
  }}

  // Tab switch & compound sub-chip clicks inside popup
  tabsEl.addEventListener("click", (e) => {{
    const btn = e.target.closest("[data-ptab]");
    if (!btn || !popupData) return;
    popupTab = btn.getAttribute("data-ptab");
    renderPopupTabsAndBody(getTabsForData(popupData));
  }});

  metaEl.addEventListener("click", (e) => {{
    const chip = e.target.closest("[data-subterm]");
    if (!chip) return;
    const sub = chip.getAttribute("data-subterm");
    if (!sub) return;
    const r = popup.getBoundingClientRect();
    lookupSelection(sub, r.left, r.top);
  }});

  pinBtn.addEventListener("click", () => {{
    if (!popupData || popupData.mode_tab === "search") return;
    try {{
      if (typeof currentTerm !== "undefined") currentTerm = popupData.stem || popupData.query || popupQuery;
      if (typeof currentLookupData !== "undefined") currentLookupData = popupData;
      if (typeof renderInspector === "function") renderInspector();
    }} catch (_) {{}}
  }});

  copyBtn.addEventListener("click", () => {{
    const txt = termEl.textContent || popupQuery;
    if (!txt) return;
    if (navigator.clipboard) navigator.clipboard.writeText(txt).catch(() => {{}});
    copyBtn.textContent = "Copied!";
    setTimeout(() => {{ copyBtn.textContent = "Copy"; }}, 900);
  }});

  closeBtn.addEventListener("click", closePopup);

  // Track clicks on #leftPane & prevent drag-selection from triggering parent onclick
  leftPane.addEventListener("click", (e) => {{
    if (Date.now() < suppressNextClickUntil) {{
      e.stopPropagation();
      e.preventDefault();
      return;
    }}
    if (popup.classList.contains("open") && !e.target.closest(".tok-chip, .lp-col, .phrase-box, .cmpd-chip, [onclick]")) {{
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed) closePopup();
    }}
    lastLeftClick = {{ x: e.clientX, y: e.clientY, ts: Date.now() }};
  }}, true);

  // Drag / highlight text selection inside #leftPane -> instant pop-up lookup
  leftPane.addEventListener("mouseup", (e) => {{
    clearTimeout(selTimer);
    selTimer = setTimeout(() => {{
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed) return;
      if (!leftPane.contains(sel.anchorNode) || !leftPane.contains(sel.focusNode)) return;
      const cleaned = cleanSelection(sel.toString());
      if (!cleaned || cleaned.length > 80) return;
      suppressNextClickUntil = Date.now() + 450;
      let px = e.clientX;
      let py = e.clientY;
      try {{
        const r = sel.getRangeAt(0).getBoundingClientRect();
        if (r && (r.width > 0 || r.height > 0)) {{
          px = r.left;
          py = r.bottom;
        }}
      }} catch (_) {{}}
      lookupSelection(cleaned, px, py);
    }}, 45);
  }});

  // Dismiss on Esc or outside click
  document.addEventListener("keydown", (e) => {{
    if (e.key === "Escape" && popup.classList.contains("open")) closePopup();
  }});
  document.addEventListener("mousedown", (e) => {{
    if (!popup.classList.contains("open")) return;
    if (popup.contains(e.target)) return;
    if (leftPane.contains(e.target)) return; // allow clicking/selecting next word smoothly
    closePopup();
  }});

  // Draggable popup header
  let dragState = null;
  hdr.addEventListener("mousedown", (e) => {{
    if (e.target.closest("button")) return;
    const r = popup.getBoundingClientRect();
    dragState = {{ dx: e.clientX - r.left, dy: e.clientY - r.top }};
    e.preventDefault();
  }});
  document.addEventListener("mousemove", (e) => {{
    if (!dragState) return;
    const x = Math.max(6, Math.min(window.innerWidth - 80, e.clientX - dragState.dx));
    const y = Math.max(6, Math.min(window.innerHeight - 40, e.clientY - dragState.dy));
    popup.style.left = `${{Math.round(x)}}px`;
    popup.style.top = `${{Math.round(y)}}px`;
  }});
  document.addEventListener("mouseup", () => {{ dragState = null; }});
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
    parser = argparse.ArgumentParser(description="Install/remove floating Pop-up Dictionary Tab in client/index.html")
    parser.add_argument("--remove", action="store_true", help="Remove the pop-up block cleanly")
    parser.add_argument("--target", type=Path, default=INDEX_HTML, help="Path to client/index.html")
    args = parser.parse_args()

    target = args.target
    if not target.exists():
        raise FileNotFoundError(f"Could not find {target}")

    backup = target.with_suffix(".html.bak")
    if not backup.exists():
        shutil.copy2(target, backup)
        print(f"[Popup] Saved one-time backup -> {backup}")

    raw = target.read_text(encoding="utf-8")
    cleaned = strip_existing(raw)

    if args.remove:
        target.write_text(cleaned, encoding="utf-8")
        print(f"✓ Removed pop-up dictionary block from {target}")
        return

    m_style = re.search(r"\n([ \t]*</style>)", cleaned)
    m_body = re.search(r"\n([ \t]*</body>)", cleaned)
    if not m_style or not m_body:
        raise RuntimeError("Could not locate </style> or </body> anchor in client/index.html")

    updated = cleaned[: m_style.start()] + "\n" + POPUP_CSS + "\n" + m_style.group(1) + cleaned[m_style.end() :]
    m_body = re.search(r"\n([ \t]*</body>)", updated)
    updated = updated[: m_body.start()] + "\n" + POPUP_BODY + "\n" + m_body.group(1) + updated[m_body.end() :]
    target.write_text(updated, encoding="utf-8")
    print(f"✓ Installed Pop-up Dictionary Tab + 0ms client cache into {target}")
    print("  Refresh your browser with Ctrl+Shift+R (no server restart needed).")


if __name__ == "__main__":
    main()