# Śabdavidyā · སྒྲ་རིག་པ།（聲明學佛典文獻工作台）

[English](README.md) | **繁體中文**

**離線優先的古典藏文、梵文與巴利文佛典語文學工作台** — 原生跨平台支援 **Windows、macOS 與 Linux（含 ARM64 Chromebook）**，預設全程 **0 AI Token** 運作，並內建可選的 **省 Token 多模型 AI 輔助引擎**。

---

## 核心功能

### 分頁 1 · 古典藏文（`བོད་སྐད།`）
- **OCR 校對與偈頌偵測（`ཚིགས་བཅད`）**：自動辨識偈頌音節格律，並在本地端修正常見 OCR 辨識錯誤。
- **八格語法切分與動詞四時態解析**：解析藏文八格助詞（`རྣམ་དབྱེ་བརྒྱད`），並結合 TVD 動詞庫與多部藏文辭典（詞性感知、動詞優先排序）解析現在／過去／未來／命令四時態詞幹。
- **萊比錫四行語法對照（Leipzig Gloss）**：一鍵匯出 **Obsidian**、**LaTeX** 與 **Typst** 格式。
- **個人審定語料庫（Verified Corpus）**：將您親自審訂的釋義與註釋寫入 `data/verified_corpus.sqlite`，日後分析自動以 0 Token 優先採用。

### 分頁 2 · 梵文與巴利文（`संस्कृत / Pāli · 梵巴`）
- **多文字即時轉寫（0 Token）**：支援天城體（Devanagari）、緬文（Burmese）、泰文（Thai）、IAST 與 Harvard-Kyoto 輸入，同步輸出 **IAST**、**Harvard-Kyoto** 與 **IPA（國際音標）**。
- **連聲（Sandhi）與複合詞（Samāsa）拆解引擎**：毫秒級 DP／Trie 拆解器搭配 LRU 快取，精準切分元音／止聲／輔音連聲與佛教長複合詞（例：`samantaspharaṇatviṣe` → `samanta + spharaṇa + tviṣe [DAT.SG]`）。
- **多傳統整合查詞**：原生支援 **`pali_sanskrit_thai_english.mdx`**（DPD + 泰皇普密蓬 PTS + E-Tipitaka + ThaiPaliNewGen + 泰巴對照）與 **`burmese_pali_english.mdx`**（U Hote Sein 緬巴英大辭典），自動分流至 **English (DPD)**、**泰文巴利**、**緬文巴利**、**繁中/多語** 分頁，並同步顯示 **梵文對應** 與 **藏文對應**。

### 互動式閱讀介面
- **懸浮彈出辭典視窗**：在分析區拖選或雙擊任何字詞片段，即可即時開啟可拖曳的懸浮辭典卡（內建 0 ms 前端快取），並可一鍵 **→ Sidebar** 釘選至右側欄。
- **簡潔介面切換**：支援 **雙語／EN** 快速切換與 3 種護眼主題（**Ivory**、**Sepia**、**Obsidian**）。
- **可選多模型 AI 助手（省 Token 引擎）**：
  - 頂部徽章 **一鍵切換本地／AI 模式**（`Local · 0 Tokens` ↔ `✦ Gemini / Claude / ChatGPT / DeepSeek`）。
  - 每一句頂端皆提供 **`✨ AI Smooth & Commentary`**，多句偈頌更支援 **`✨ AI Smooth All Clauses (N · 1 Call)`** 單次批次潤飾，兼具跨句語境與低耗量。
  - 透過預設低思考強度（`thinkingLevel: "low"` / `output_config.effort: "low"` / `reasoning_effort: "low"`）、精簡語文學提示封裝、依顯示語言略過隱藏語種，以及本地 SQLite 永久草稿快取（`data/runtime_cache.sqlite`），大幅節省 **65–85% Token** 而不減精準與流暢度。

---

## 快速開始（Windows · macOS · Linux）

**環境需求：** Python **3.10+**（所有核心套件皆為純 Python，無須安裝 C 編譯器）。

### Windows
直接雙擊 **`start.bat`**，或在 PowerShell／命令提示字元執行：
```powershell
py -3 sabdavidya.py run --open
```

### macOS
直接雙擊 **`start.command`**（首次執行請按右鍵 →「打開」），或在終端機執行：
```bash
python3 sabdavidya.py run --open
```

### Linux / Chromebook（Crostini）
前景啟動：
```bash
python3 sabdavidya.py run --open
```
或背景常駐管理（啟動／停止／重啟／狀態／日誌）：
```bash
./sabdavidya.sh start
# 或使用跨平台啟動器：
python3 sabdavidya.py start --open
python3 sabdavidya.py stop
```

啟動後於瀏覽器開啟 **`http://127.0.0.1:3189`** 即可使用。

---

## 本地辭典建置（MDX → SQLite 分片）

因第三方 `.mdx` 辭典檔案龐大且各有授權規範，本儲存庫**不包含**辭典二進位檔。工作台開箱即可執行，建置好辭典分片後會自動啟用：

1. 安裝可選的 MDX 建置相依套件：
   ```bash
   python3 sabdavidya.py setup --builder
   ```
2. 將您的 `.mdx` 辭典檔放入 `data/mdx/` 目錄。
3. 依序執行檢視、建置、動詞庫重建與壓縮腳本：
   ```bash
   # Windows 請改用 .venv\Scripts\python.exe；macOS/Linux 使用 .venv/bin/python3
   .venv/bin/python3 scripts/inspect_mdx.py
   .venv/bin/python3 scripts/build_mdx_db.py
   .venv/bin/python3 scripts/rebuild_verbs.py
   .venv/bin/python3 scripts/compact_dicts.py --apply
   ```
   壓縮步驟可在零功能損耗下減少約 **46%** 的 SQLite 磁碟空間。

---

## 可選 AI 助手設定

所有本地查詞、語法剖析、動詞詞幹解析、多文字轉寫與連聲／複合詞拆解均永遠消耗 **0 AI Token**。

如需啟用 **AI 潤飾與註釋（AI Smooth & Commentary）** 或 **缺詞補全（AI OOV Fallback）**：
1. 點擊頁面右上角的 **`Local · 0 Tokens`** 徽章（或其旁的 **`⚙`** 設定鈕）。
2. 選擇 **Gemini**、**Claude**、**ChatGPT (OpenAI)**、**DeepSeek** 或 **Custom / Ollama**，貼上 API Key，點擊 **Test Key** 測試後按下 **Save & Activate**。
3. 日後隨時點擊頂部徽章即可 **一鍵切換**「本地 0 Token 模式」與「AI 模式」。

**隱私與資料隔離保證：**
- API Key 僅儲存於您的本機 `data/ai_settings.json`（POSIX 權限 `chmod 600`，且已列入 `.gitignore`）。
- AI 生成之草稿僅快取於 `data/runtime_cache.sqlite`，**絕不覆寫**您在 `data/verified_corpus.sqlite` 中親自審定的學術語料。

---

## 專案結構

```text
sabdavidya/
├── sabdavidya.py             # 跨平台啟動與環境設定工具（Windows / macOS / Linux）
├── start.bat                 # Windows 雙擊啟動檔
├── start.command             # macOS 雙擊啟動檔
├── start.sh / sabdavidya.sh  # Linux / Chromebook 啟動與背景管理腳本
├── requirements.txt          # 純 Python 核心執行相依套件
├── requirements-build.txt    # 可選 MDX 轉 SQLite 辭典建置相依套件
├── client/
│   └── index.html            # 雙模式工作台介面 + 懸浮查詞窗 + 省 Token AI 介面
├── server/
│   ├── main.py               # FastAPI 伺服器與 REST API
│   ├── platform_utils.py     # 跨平台 SQLite 唯讀 URI 與 Windows UTF-8 終端輔助
│   ├── lookup.py             # 多分片 O(1) SQLite 查詞與動詞優先排序引擎
│   ├── tokenizer.py          # 古典藏文分詞與 Wylie 轉寫器
│   ├── grammar.py            # 藏文八格剖析、四時態動詞與萊比錫對照生成器
│   ├── ocr_cleaner.py        # 藏文 OCR 校正與偈頌格律偵測器
│   ├── indic_translit.py     # 天城體 / 緬文 / 泰文 / IAST / HK / IPA 轉寫器
│   ├── indic_splitter.py     # 梵巴連聲與複合詞拆解器（Trie + DP + LRU）
│   ├── indic_analyzer.py     # 梵文與巴利文形態語法分析器
│   └── ai_gate.py            # 多模型零 Token 優先閘道與單次批次省 Token 引擎
├── scripts/
│   ├── inspect_mdx.py        # 掃描 data/mdx/*.mdx 並產生 data/mdx_manifest.json
│   ├── build_mdx_db.py       # 將 MDX 辭典編譯為多分片 SQLite 資料庫
│   ├── rebuild_verbs.py      # 整合 TVD 與辭典建立藏文四時態動詞庫
│   ├── compact_dicts.py      # SQLite 分片去重與瘦身壓縮（省約 46% 空間）
│   ├── install_popup.py      # 冪等式懸浮辭典視窗 UI 安裝腳本
│   └── install_ai_ui.py      # 冪等式 AI 設定與省 Token UI 安裝腳本
└── data/
    ├── grammar_kb.json       # 古典藏文八格與虛詞語法知識庫
    ├── tvd_db.csv            # 藏文動詞四時態變化表（TVD）
    ├── mdx_manifest.json     # MDX 辭典分片設定範例
    └── commentaries/         # 可放置本機 .md / .txt 註疏檔供 0-Token 檢索
```
