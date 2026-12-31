# Śabdavidyā · སྒྲ་རིག་པ།

**English** | [繁體中文](README.zh-Hant.md)

**Offline-first philological workbench for Classical Tibetan, Sanskrit, and Pāli Buddhist texts** — runs locally on **Windows, macOS, and Linux (including ARM64 Chromebooks)** with **0 AI tokens by default** and an optional **Token-Saver Multi-Provider AI Assistant**.

---

## Core Features

### Tab 1 · Classical Tibetan (`བོད་སྐད།`)
- **OCR & Gāthā Cleaner**: Detects *tshigs bcad* verse meters and repairs common OCR confusions locally.
- **8-Case Grammar Bracketer & 4-Stem Verb Engine**: Parses case particles (`རྣམ་དབྱེ་བརྒྱད`) and resolves present / past / future / imperative verb stems (TVD + multi-dictionary lookup with POS-aware verb prioritization).
- **4-Line Interlinear Leipzig Gloss** with one-click export to **Obsidian**, **LaTeX**, and **Typst**.
- **Verified Corpus Memory**: Promote your own edited glosses & commentaries into `data/verified_corpus.sqlite` for instant 0-token reuse.

### Tab 2 · Sanskrit & Pāli (`संस्कृत / Pāli · 梵巴`)
- **Multi-Script Transliteration (0 tokens)**: Devanagari, Burmese, Thai, IAST, and Harvard-Kyoto → synchronized **IAST**, **Harvard-Kyoto**, and **IPA**.
- **Sandhi & Samāsa Compound Splitter**: Sub-millisecond DP/trie splitter with LRU cache covering vowel/visarga/consonant sandhi and multi-member Buddhist compounds (e.g., `samantaspharaṇatviṣe` → `samanta + spharaṇa + tviṣe [DAT.SG]`).
- **Unified Multi-Tradition Lookup**: Native support for **`pali_sanskrit_thai_english.mdx`** (DPD + PTS Bhumibol + E-Tipitaka + ThaiPaliNewGen + Thai→Pāli) and **`burmese_pali_english.mdx`** (U Hote Sein Burmese–Pāli–English), automatically routing entries into **English (DPD)**, **泰文巴利 (Thai)**, **緬文巴利 (Burmese)**, **繁中/多語**, and displaying **Sanskrit cognates (`梵文對應`)** & **Tibetan equivalents (`藏文對應`)**.

### Interactive Workbench UI
- **Floating Pop-up Dictionary**: Drag-select or double-click any word fragment in the analysis pane for an instant draggable dictionary pop-up with 0 ms client cache and **→ Sidebar** pin.
- **Clean Bilingual / English Toggle (`雙語` / `EN`)** & 3 reading themes (**Ivory**, **Sepia**, **Obsidian**).
- **Optional Multi-Provider AI Assistant (Token-Saver Engine)**:
  - **1-tap Local ↔ AI toggle** on the top badge (`Local · 0 Tokens` ↔ `✦ Gemini / Claude / ChatGPT / DeepSeek`).
  - **Per-clause `✨ AI Smooth & Commentary`** plus **`✨ AI Smooth All Clauses (N · 1 Call)`** single-request batch smoothing for multi-line verses.
  - Cuts token consumption by **~65–85%** via low-thinking defaults (`thinkingLevel: "low"`, `output_config.effort: "low"`, `reasoning_effort: "low"`), compact philological prompt packing, active-language output filtering, and permanent local SQLite draft caching (`data/runtime_cache.sqlite`).

---

## Quick Start (Windows · macOS · Linux)

**Prerequisite:** Python **3.10+** (no C compiler required — all core dependencies are pure Python).

### Windows
Double-click **`start.bat`**, or run in PowerShell / Command Prompt:
```powershell
py -3 sabdavidya.py run --open
```

### macOS
Double-click **`start.command`** (first time: right-click → *Open*), or run in Terminal:
```bash
python3 sabdavidya.py run --open
```

### Linux / Chromebook (Crostini)
Foreground:
```bash
python3 sabdavidya.py run --open
```
Or background daemon (start / stop / restart / status / logs):
```bash
./sabdavidya.sh start
# or cross-platform:
python3 sabdavidya.py start --open
python3 sabdavidya.py stop
```

Then open **`http://127.0.0.1:3189`** in your browser.

---

## Local Dictionary Setup (MDX → SQLite Shards)

Because third-party `.mdx` dictionaries are large and subject to their own licenses, dictionary binaries are **not included** in this repository. The workbench runs immediately out-of-the-box and automatically activates each dictionary shard once compiled:

1. Install the optional MDX builder packages:
   ```bash
   python3 sabdavidya.py setup --builder
   ```
2. Place your `.mdx` dictionary files in `data/mdx/`.
3. Inspect, build, and compact the SQLite shards:
   ```bash
   # Use .venv/Scripts/python.exe on Windows or .venv/bin/python3 on macOS/Linux
   .venv/bin/python3 scripts/inspect_mdx.py
   .venv/bin/python3 scripts/build_mdx_db.py
   .venv/bin/python3 scripts/rebuild_verbs.py
   .venv/bin/python3 scripts/compact_dicts.py --apply
   ```
   Compacting reduces SQLite shard size by **~46%** with zero functional loss.

---

## Optional AI Assistant Setup

All local analysis, dictionary lookup, verb resolution, transliteration, and sandhi/compound splitting always use **0 AI tokens**.

To enable **AI Smooth & Commentary** or **AI OOV Fallback**:
1. Click the top **`Local · 0 Tokens`** badge (or **`⚙`** next to it).
2. Choose **Gemini**, **Claude**, **ChatGPT (OpenAI)**, **DeepSeek**, or **Custom / Ollama**, paste your API key, click **Test Key**, then **Save & Activate**.
3. Tap the top badge anytime for a **1-tap toggle** between **Local 0-Token Mode** and **AI Mode**.

**Privacy & Data Isolation:**
- API keys are stored only locally on your machine in `data/ai_settings.json` (`chmod 600` on POSIX, git-ignored).
- AI drafts are cached locally in `data/runtime_cache.sqlite` and **never** overwrite your verified scholarship in `data/verified_corpus.sqlite`.

---

## Project Layout

```text
sabdavidya/
├── sabdavidya.py             # Universal launcher & setup CLI (Windows / macOS / Linux)
├── start.bat                 # Windows double-click launcher
├── start.command             # macOS double-click launcher
├── start.sh / sabdavidya.sh  # Linux / Chromebook launchers
├── requirements.txt          # Pure-Python runtime dependencies
├── requirements-build.txt    # Optional MDX-to-SQLite builder dependencies
├── client/
│   └── index.html            # Dual-mode workbench UI + pop-up dictionary + AI Token-Saver UI
├── server/
│   ├── main.py               # FastAPI server & REST API
│   ├── platform_utils.py     # Cross-platform SQLite URI & UTF-8 stdio helpers
│   ├── lookup.py             # Multi-shard O(1) SQLite lookup + POS-aware verb ranking
│   ├── tokenizer.py          # Classical Tibetan tokenizer + Wylie conversion
│   ├── grammar.py            # 8-case bracketer, 4-stem verbs & Leipzig gloss builder
│   ├── ocr_cleaner.py        # OCR cleaner & gāthā meter detector
│   ├── indic_translit.py     # Devanagari / Burmese / Thai / IAST / HK / IPA converter
│   ├── indic_splitter.py     # Sandhi & samāsa compound splitter (trie + DP + LRU)
│   ├── indic_analyzer.py     # Sanskrit & Pāli morphological analyzer
│   └── ai_gate.py            # Multi-provider zero-token-first AI gate + batch Token-Saver
├── scripts/
│   ├── inspect_mdx.py        # Generate data/mdx_manifest.json from data/mdx/*.mdx
│   ├── build_mdx_db.py       # Compile MDX files into sharded SQLite databases
│   ├── rebuild_verbs.py      # Build Tibetan 4-stem verb database from TVD + dicts
│   ├── compact_dicts.py      # Deduplicate & compact SQLite shards (-46% disk size)
│   ├── install_popup.py      # Idempotent floating pop-up dictionary UI installer
│   └── install_ai_ui.py      # Idempotent AI settings & Token-Saver UI installer
└── data/
    ├── grammar_kb.json       # Classical Tibetan grammar rules & case knowledge base
    ├── tvd_db.csv            # Tibetan Verb Dictionary 4-stem paradigm table
    ├── mdx_manifest.json     # Sample MDX dictionary shard manifest
    └── commentaries/         # Drop local .md / .txt commentary files for 0-token search
```
