# CLAUDE.md — ASR Input 專案引導

## 專案概述

本地語音輸入系統，在 RTX 4060（8GB VRAM）上以本地 ASR 引擎（預設 faster-whisper，可切換 Qwen3-ASR）辨識語音，
經 OpenCC 字形轉換輸出繁體中文；台灣詞彙本地化是獨立且預設關閉的選項。目標是日常語音輸入工具。

## 執行中和準備執行的重要記事

本檔每次都會自動載入，其他文件不一定會被讀到，所以這裡記下漏掉就會出錯的事項，每條一句話加指向。
各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「執行中和準備執行的重要記事」。

- repo 是公開的。`experiments/results/`、`data/logs/`、`data/test_audio/` 含 Harrison 本人的語音與逐字稿，
  已列入 `.gitignore`，不要 `git add`，也不要為了讓引用可驗證而把結果檔加回版控（2026-09-01 已用
  git-filter-repo 清過歷史）。新增會寫出轉錄文字的產物時，輸出路徑要落在這幾個目錄
- 審核方向是 AI 主裁、人耳抽樣（`docs/roadmap.md`「已確立共識」）。roadmap 與規格文件的舊寫法已於 2026-10-13 改掉；
  `CHANGELOG.md`、`docs/night-plan-*.md` 這類歷史紀錄裡的「人工 gold」「人工裁決」是當時的做法，不代表現況

## 快速指令

```bash
uv sync                              # 安裝依賴
uv run python -m asr_input.main      # 啟動 CLI（麥克風錄音→辨識）
uv run python -m asr_input.tray      # 啟動 System Tray 版（全域快捷鍵＋浮動字幕條）
uv run python -m asr_input.ui.workbench      # 獨立啟動操作工作台（歷史／修正／實驗室／設定）
uv run python -m asr_input.ui.demo_overlay   # 離線示範浮動字幕條 HUD（不需 GPU 或麥克風）
uv run python scripts/test_audio_file.py  # 用音檔測試（不需要麥克風）
uv run ruff check src/               # lint 檢查
uv run ruff format src/              # 格式化
uv run pytest                        # 跑 tests/ 單元測試
uv run python scripts/build_log_viewer.py --serve  # 產生 log 檢視器 + 啟動 HTTP server
```

注意：首次 `import torch` 需要 30-60 秒載入 CUDA，這是正常的。
模型首次載入會從 HuggingFace 下載約 3.4GB，之後有快取。

## 階段收尾流程

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「階段收尾流程」。

每個階段做完，依序執行（B 組視這次做了什麼挑需要的，不必每次硬湊）：

**A. 程式碼乾淨**（1、2 動到程式碼才需要；3 每次都跑）
1. `ruff format src/` — 自動排版
2. `ruff check src/` — 檢查，有報錯就修
3. `pytest` — 跑測試。每次都跑，省掉判斷「這次有沒有動到被測的程式碼」；2026-10-12 全部 `tests/` 約 15 秒

**B. 記錄更新**（repo 內檔案，會進同一個 commit；各檔職責見下方「文件職責分工」表）
4. `CHANGELOG.md` — 這次完成的事各加一條（倒序、一行＋commit hash；hash 在 commit 後補，或先寫 `(pending)` 下次補）
   - 補 hash 時**只填本次新增的那幾條**。檔案裡還有其他階段遺留的 `(pending)`，
     全域取代會把它們一起填成錯誤的 hash。用條目文字定位範圍，不要無差別 replace
5. `docs/roadmap.md` — 更新路線狀態與跨線依賴；`TODO.md` 只維護近期執行入口
6. `docs/decisions.md` — 有實驗結論或定下的做法，新增或改寫該條（附理由、來源）；日常會碰到的再同步一行到本檔「設計決策」
7. `CLAUDE.md`「目前狀態」— 功能落地、版本推進
8. 查本階段 commit 改到的所有來源標籤：`scripts/list_source_marks.py --since <本階段起點 commit>` 列出母體，
   照 `scripts/prompts/verify-source-tags.md` 派子代理查，主代理複查。只查本階段改到的，舊標記已在 2026-10-13 全量查過

**C. 封板**
9. `git status` 確認沒夾帶 `.m4a` / `.wav` / `.flac` / 模型權重
10. `git commit`（中文訊息，講清楚改了什麼）

學到的設計取捨、容易出錯的地方與慣例一律寫進 repo（本檔或 `docs/`），不用 repo 外的記憶系統。
理由：放在 repo 內才找得到、能用 git 版控

## 分支與回退政策

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「分支與回退政策」。

- **一律直接 commit 到主分支 `main`，不開分支**（2026-10-27 起，探索與試新引擎也一樣）。理由：做出來的東西終究會併進 main，
  只要 commit 切得清楚就不會亂；沿用「每階段就 commit」的習慣，線性歷史方便比較各階段 diff。
  2026-06-20 到 10-27 的舊規則是「三種情況才開分支」（可丟掉的探索、跨多 commit 的大功能、並排比較兩做法）
- **回退優先 `git revert`（非破壞、加反向 commit），少用 `reset --hard`**（會丟掉可能已被參照的工作）
- 此政策覆蓋 harness「在預設分支就先開分支」的反射

## 文件職責分工（單一真相來源，不重複）

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「文件職責分工」。

每類資訊只在**一處**維護，其他地方用連結指過去，避免多份抄寫各自漂移。
本表是唯一一份文件職責表（2026-10-12 併入原 roadmap 開頭的「文件責任」表）：

| 檔案 | 負責 | 不該放什麼 |
|------|------|-----------|
| `CLAUDE.md`（本檔） | 工作規則、重要記事、架構要點、日常會碰到的決策摘要 | 會變動的路線狀態（→roadmap）、決策的理由與來源（→decisions） |
| `docs/rule-sources.md` | 本檔工作規則的來源標記與 Harrison 原話 | 規則本身（→本檔） |
| `docs/decisions.md` | 設計決策**正本**（D 編號）：決定、依據、重議條件、來源與 Harrison 原話 | 待辦（→roadmap／TODO） |
| `docs/roadmap.md` | **主路線圖**：A–H 路線、優先順序、狀態、跨線依賴與待決策 | 專題參數（→各規格）、已完成項（→CHANGELOG） |
| `TODO.md` | **近期執行入口**：只連到 roadmap 與專題規格 | 第二份完整 backlog、專題參數 |
| `CHANGELOG.md` | **完成紀錄**（倒序、一條一行＋commit hash 指向細節） | 待辦、實作細節長文 |
| `docs/asr-benchmark-proposal.md` | A 線資料、gold、指標、runner 與報告規格 | — |
| `docs/faster-whisper-customization-plan.md` | B 線 faster-whisper／CT2 修改層級與候選技術 | — |
| `docs/faster-whisper-source-map.md` | B 線上游原始碼對照（sequential 與 batched 的差異） | — |
| `docs/error-labels-plan.md` | E 線錯誤標籤的把握、失效類型、工具清點、推測規劃與待討論點子 | 狀態與定案（→roadmap） |
| `docs/vad-experiment-plan.md` | C 線 E0–E6 實驗與取代 Silero 的 gate | — |
| `docs/macos-port-plan.md` | G 線 macOS 障礙清單、解法路線與待驗證未知數 | — |
| `docs/source-families-plan.md` | H 線來源家族（錯誤相關性分群）的目的、現況、方法草案與驗證方式 | 狀態與定案（→roadmap） |
| `docs/index-html-gaps.md` | `docs/index.html` 與現況的落差清單（F 線翻新前的輸入） | — |
| `docs/night-plan-*.md` | 2026-10-13 以前夜間自動任務的計畫（歷史快照） | 現況（→roadmap） |
| `docs/nightly/YYYY-MM-DD_主題/` | 自動任務的 `plan.md`、`progress.md`、`report.md`（見下方「自動任務」） | 現況（→roadmap）、決策（→decisions） |
| `README.md` | 人類上手：是什麼、怎麼裝、怎麼跑 | 會漂移的細節（架構、config 範例、功能清單）→ 改放連結 |
| `docs/index.html` | 對外展示的完整互動版（**待翻新**，見 TODO） | — |
| `experiments/README.md` | 實驗腳本說明，以及 clone 後為何看不到結果檔 | — |
| `pyproject.toml`（＋`uv.lock`） | 依賴、Python 版本、build 設定、ruff 與 pytest 設定 | — |
| `config.yaml` | 參數預設值；各參數的說明寫在該檔註解 | — |
| `src/asr_input/eval/signals.py`、`metrics.py` | 離線錯誤訊號、評測指標的定義 | — |
| `.gitignore` | 「不該 commit 的清單」的**強制執行處** | — |
| `.gitattributes` | 換行與二進位規則的**強制執行處**（跨平台一致，不依賴各機器的 `core.autocrlf`） | — |

**原則（正本位置）**：新增/修改文件前，先確認該資訊的「正本」在哪。已有正本就只改正本 + 他處放連結，**不要複製內容**。這是判斷型規範，靠遵守、無自動強制。

**原則（記錄寫法）**：寫記錄時要預設讀者對本次對話一無所知，所以以客觀事實與現狀為主。交代邏輯判斷時必須掌握的上下文資訊，讓讀者可以理解判斷的邏輯，並針對當下情境去調整。不必要寫當下才懂的辯解、給讀者不理解的強硬指令、或反駁沒人提過的誤解，這些在沒有上下文的狀況下會製造困惑。

### 來源追溯

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「來源追溯」。

2026-10-12 起適用。目的是讓沒有當時上下文的讀者（包括之後的助手）能自己判斷一條紀錄有多少把握、靠什麼成立。

**標來源**：結論與決定要標出「怎麼知道的」，附出處和日期。
- `〔實測〕` 自己跑過或看過。附重現方法：腳本放 `scripts/` 或 `experiments/`，或寫出指令和輸入檔。
  子代理查證也算：寫出範圍（查了哪些檔、哪些對話紀錄）和結果，提示指令存 `scripts/prompts/`
- `〔文件〕` 出自事後查得到原件的資料。附檔名或連結、位置
- `〔口述〕` 某人說的，事後查不到原件。附上是誰；轉述要寫出來源鏈（例：A → Harrison，YYYY-MM-DD）
- `〔推測〕` 推論，或沒查證過的背景知識。寫「依據：…」，前提被推翻時才搜尋得到受影響的推論
- `〔Harrison YYYY-MM-DD〕` Harrison 的決定或判斷，原話查得到。原文摘錄的位置見下方「Harrison 的原話」
- `〔建議〕` 提出了、還沒被採納的做法。其他標籤標的是「怎麼知道的」或「誰定的」，這個標的是「還沒被採納」
  這個狀態，所以可以並用，一樣附依據。被採納或否決之後，改寫成決策並附理由。理由：避免讀者把提案當成定案
- `〔原則實行前來源遺失〕` 2026-10-12 本原則實行前寫的內容。當時有來源（Harrison 說的、助手推的或查過的），
  但沒記下是哪一種，事後也查不出來；讀的時候要自己判斷能不能信

同時符合多種時，標證據最強的一種，其他列為佐證。只標到結論與決定的層級；整段來源一致就在段首標一次。
說明標籤本身時用 `` ` `` 包起來（如本段）。理由：以免跟實際標註混淆

**引用原文**（所有來源都適用）：
- 照錄，不改寫、不重新詮釋。理由：改寫會造成語意偏移
- 可以只摘相關的句子，但要保留猶豫、模糊的字句（「我不知道」「應該」「需要想一下」）。
  理由：條件改變時，讀者要靠這些字句判斷當時有多確定
- 中間不相干的整句可以用「……」省略；不截斷句子，不省略會改變語氣的部分
- 要補註時（例如語音輸入的辨識錯字）插在原文旁，用 `〔補註：…〕` 標明
- 不含個人資訊與語音辨識的逐字稿內容（repo 公開）

**Harrison 的原話**：
- 句尾寫 `〔Harrison YYYY-MM-DD〕`（台灣日期），原文摘錄寫在標記旁。CLAUDE.md 的工作規則為了精簡，各節開頭指向
  `docs/rule-sources.md` 的對應段落；那份檔裡每條規則有自己的標記，原文寫在標記旁
- 對話紀錄：Claude 在 `~/.claude/projects/<專案>/*.jsonl`，Codex 在 `~/.codex/sessions/`。
  紀錄的 `timestamp` 是 UTC，台灣 0–8 點的訊息日期要加一天
- 理由用他給的理由；助手補的另標 `〔推測〕`
- 用名字不用「使用者」：repo 公開，「使用者」容易被讀成本軟體的使用者

**附理由**：**規則和決策也要附理由**，或是指向寫著理由的地方。來源回答「怎麼知道、誰定的」，理由回答
「為什麼這樣做」。理由：之後如果兩條說法互相衝突，讀的人（包括之後的助手）才能依照理由和日期判斷哪一條還成立，
不會卡在兩條都沒有來源的硬性規定之間
- 有時效性或條件性的，標出時效或條件

**日期**：寫絕對日期；「明天」「最近」「最新」這類會隨時間改變意思的詞，要用就附上基準日期

### 對外文件的寫法

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「對外文件的寫法」。

README 與 `docs/` 的對外段落寫精簡的事實陳述，不要 AI 味與推銷味；目的是讓人感覺到價值，不是推銷。
功能清單維持「名詞標題 — 技術說明」的技術寫法，不口語化（2026-09-01 退回一版 README 時說的）

〔推測〕下面的判準是助手比對退回前後版本歸納的，依據是被點名的句子與改寫結果，2026-10-12 同意放入：
- 整句拿掉後不損失任何事實的修辭句就刪；不用比喻承擔事實的重量；不擬人、不寫敘事弧線；數字不加形容詞
- 功能清單不寫口號式標題或對讀者的體驗承諾
- 大段改寫先給草稿，不直接 commit〔原則實行前來源遺失〕

## 架構

模組化 pipeline，每個環節可獨立抽換：

```
麥克風 → AudioCapture → ASREngine → TextProcessing → Output
              │              │              │            │
        audio/capture.py  asr/qwen.py  processing/*  output/clipboard.py
```

串流模式（Tray 預設）：
```
麥克風 → StreamingVAD（即時切句）→ ASREngine（逐句辨識）→ Pipeline → 累積 → 一次複製
              │                          │                      │
    audio/streaming_vad.py          asr/whisper_fw.py     processing/*
                        ↑ 協調器: streaming.py ↑
```

### 關鍵檔案

只列容易出錯、或看檔名猜不到的事；其他檔案的職責以程式碼本身為準。

- `src/asr_input/platform/device.py` — device／compute_type 解析。config 明確指定就尊重，
  未指定才偵測 CUDA。**CUDA 探測必須維持惰性**——`import ctranslate2` 會連帶把 torch
  載進 `sys.modules`（冷啟 ~73s），不可在錄音路徑或 module import 時觸發
- `src/asr_input/asr/openrouter.py` — 預設停用的雲端 STT adapter，key 只讀環境變數／Credential Manager
- `src/asr_input/paths.py` — 以套件位置解析路徑，不依賴 cwd（可用 `ASR_INPUT_HOME` 環境變數覆寫）
- `src/asr_input/storage/flac_archive.py` — wav→FLAC 安全轉檔（寫完逐 sample 比對才算成功、不動原檔）。
  呼叫端是 `scripts/migrate_audio_to_flac.py`；新錄音由 history 直接寫 FLAC，不經這裡（D26）
- `src/asr_input/eval/manifest.py` — benchmark manifest 只放匿名 ID、標籤、時長、音訊 hash、split；音訊路徑與 gold 逐字稿只在 `data/logs/` 底下的私密對應檔，`validate_manifest()` 會拒絕帶路徑或逐字稿的項目
- `src/asr_input/eval/environment.py` — benchmark 環境指紋走 `nvidia-smi` CLI，不 import torch；不收集主機名與家目錄路徑
- `src/asr_input/ui/` — 三層介面層（`UIEventBus`、浮動字幕條 HUD、本機 HTTP+SSE 操作工作台）。**頂層維持純 Python 匯入**，不得在模組頂層匯入 `numpy`、`torch`、`soundfile` 或 `ctranslate2`，以維持 ~0.4s 冷啟動延遲；所有設定與歷史編修只寫進 `config.yaml`（保留註解＋`.bak`）或 `jobs.metadata_json`（不動 `SCHEMA_VERSION`）
- `scripts/scan_error_candidates.py`、`build_review_queue.py`、`run_benchmark.py` — 輸出寫到 `data/logs/review/`、`data/logs/benchmark/`（gitignore，內含逐字稿）
- `data/logs/history.sqlite3` — 2026-08-12 起 tray 的轉錄紀錄都在這裡（`jobs` → `segments` → `asr_attempts`），2026-10-13 起 CLI 版也寫這裡（`metadata_json` 的 `entry_point` 是 `cli`，一次錄音一段）。更早的 `data/logs/sessions/` 與 `transcripts.jsonl`
  已於 2026-10-13 用 `scripts/import_legacy_logs.py` 匯入：一次錄音一個 job，session 分段成為它的 segments，來源記在 `legacy_imports`
  〔實測 2026-10-20〕2026-09-01 以前走過 fallback 重切的 23 段，`segments.processed_text` 是空的，輸出在 `jobs.text`；
  逐段算字數或比對時要排除或改讀 `jobs.text`（`experiments/long_segment_qwen.py` 把它們分開算）
- 根目錄只放設定與文件，不放 `.py`。`scripts/` 放手動執行、可重複使用的工具；`experiments/` 放一次性實驗腳本，結果在 `experiments/results/`；`tests/` 放 pytest

### 擴展模式

新增 ASR 引擎：繼承 `asr/base.py:ASREngine`，實作 `load()`、`transcribe()`、`unload()`，再到 `asr/__init__.py:build_engine()` 加一個分支。
新增後處理步驟：繼承 `processing/pipeline.py:TextProcessor`，實作 `process()`，然後在 pipeline 中 `.add()` 即可。
新增輸出方式：同樣繼承 `TextProcessor`（目前設計如此，之後可能獨立介面）。

## 設計決策

有決策要查，讀正本 [`docs/decisions.md`](docs/decisions.md)（D1–D34，各條附理由、來源與重議條件）。
這裡只列還沒主動去讀決策時就會碰到的，以及專案核心的幾條：

- D1 預設引擎是 faster-whisper large-v3-turbo；Qwen3-ASR 1.7B 是可選的研究引擎
- D6 繁中預設只做 OpenCC `s2t` 字形轉換，保留實際說出的詞；`data/tw_dict.yaml` 只收不會改錯的辨識錯誤修正（`processing.fix_misrecognitions`，預設開，2026-12-12 起），不收同義詞
- D13 錄音路徑不 import torch（VAD 走 ONNX），否則 tray 啟動到可錄音會從約 0.4 秒變成十幾秒
- D14 幻覺門檻用絕對轉錄秒數（1.5 秒），不用轉錄時間÷音訊長度；要變更先用凍結錯誤集與正常對照組證明不退化
- D15／D16 短段偏慢不是不檢查：救不回來的極短段捨棄文字、保留音訊與嘗試紀錄
- D22 不為了決定性把 `temperature` 固定成 0：會讓絕對時間的幻覺偵測在部分短段失效
- D23 麥克風故障看有沒有資料流，不看音量；不針對特定裝置寫死
- D26 轉錄紀錄的音訊直接寫 FLAC（無損）；改有損要先過 codec 逐字交叉測試
- D27 OpenCC 之後補 6 個台灣標準字形（纔→才、裏→裡等，`processing.tw_glyphs`）；只收同詞同義、只差字形的字
- D28 FW 每個詞之間都有空格的「密集段」，空格只在語助詞、句尾助詞後與連接詞前換成逗號，其他刪掉；稀疏段照舊全部換逗號
- D29 輸出大半是 hotwords／initial_prompt 的段（回吐）比照 D16 捨棄文字；延遲門檻抓不到這種快段
- D30 整段只有「呃」的段比照 D16 捨棄文字；單獨的「嗯」可能是回答，保留
- D31 VAD 段落下限 1.5 秒（`streaming.min_segment_sec`）：短於就不切、接著併進下一段，停頓超過 3 秒才單獨送出
- D32 暫時：接起各段時，不是最後一段的段尾「……」改成「，」（`streaming.join_segments`）；逐段紀錄保留 FW 原樣
- D33 整段（含停頓）超過 29.5 秒就切（`streaming.max_total_sec`）：超過 30 秒 Whisper 會多轉一個視窗、時間加倍；切點往回 3 秒找最安靜處（`streaming.cap_search_sec`）
- D34 候選字：beam 的其他結果標成可點選的候選（`asr.candidates`，0 關閉）；只在微調框與工作台出現，不改輸出文字
- 環境、build 與程式碼風格（uv、Python 3.12、src layout、ruff）見 `pyproject.toml`

## 目前狀態

核心鏈路已驗證、日常使用中：辨識／簡轉繁／台灣用語／串流辨識／VAD 切段／標點正規化／全域快捷鍵／轉錄 log／單元測試。
主路線、各線狀態與待決策見 `docs/roadmap.md`，近期執行入口見 `TODO.md`。
本專案不編版本號，變更以 `CHANGELOG.md` 的日期與 commit 為準。`pyproject.toml` 的 0.1.0 只是打包必填欄位，
`src/asr_input/__init__.py` 的 `__version__` 沒有程式讀取。理由：目前只有 Harrison 自己用，沒有發佈，維護版本號
只會多一件會過時的事；開始有別人安裝發佈版（例如 macOS 版或公開釋出）時，再改用語意化版本加 git tag
（助手提議，Harrison 2026-10-12 同意，見 `docs/rule-sources.md`「目前狀態」）。本段 2026-06-17 起寫的「v0.2／v0.3」只是當時的里程碑稱呼，已拿掉

## 自動任務

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「自動任務」。

Harrison 不在時跑的長任務（夜間任務），做法照 `nightly` skill（`~/.claude/skills/nightly/`，repo 外）。本專案特有的：
- 放 `docs/nightly/YYYY-MM-DD_主題/`：`plan.md`（開跑前寫好，compact 後先讀）、`progress.md`（逐項 append）、`report.md`（收工報告）。
  資料夾名要含主題：只寫日期或階段，會跟之後的任務重名
- 可以自己階段性 commit，不 push；push 等 Harrison 看過
- 邊界：
  - progress／report 會進 repo，只寫統計與結論，不抄逐字稿；含逐字稿的產物寫進 `data/logs/` 或 `experiments/results/`
  - 寫 `data/logs/history.sqlite3` 之前先備份到 `data/logs/backup/`。理由：資料庫 git 管不到，備份是唯一的回退手段
  - 不改 `config.yaml` 既有值。理由：Harrison 回來會直接開 tray 用
  - GPU：Harrison 沒提到就預設可以用（2026-10-21 起）。tray 可以關，或確認短時間內沒在用就關；tray 閒置 30 分鐘會自動卸載模型
    （`launcher.log` 最後一行是「模型已卸載」），這時 VRAM 已釋放、不關也行〔推測〕依據：`tray._unload_model`；要量時間的項目仍要關，
    以免 Harrison 中途用 tray 干擾計時。別的專案（例如 isaac-lab）在用 GPU 時不要動它，排隊等。關掉的話收工時維持關閉，不替他重開
  - 雲端：每週 US$1 以內不用問（Harrison 設了每週限額）；照「注意事項」逐步擴大、轉了要有用途
  - 不出聲：tray 與測試腳本會播警示音，夜間 Harrison 在睡覺
- 子代理載入的是 session 開場時的 CLAUDE.md，不一定是磁碟上的現況：派子代理時把要它遵守的規則寫進提示
- 子代理先派 Haiku，做不到（回報不合格、漏做）才升級 Sonnet／Opus，升級的理由記進 progress。理由：省用量
- 收工時結論補到專案主檔：`docs/roadmap.md`（狀態）、`CHANGELOG.md`（完成）、`docs/decisions.md`（決策）

## 注意事項

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「注意事項」。

- 開發環境：Windows 11、RTX 4060。Claude Code Desktop 是 MSIX 打包，寫入行為見全域 CLAUDE.md
- 選題、提建議、下結論前先用第一性原則問：這個問題在現行系統（例如 2026-09-01 D15／D16 上線後的資料）還存在嗎、多常發生、
  對輸出有什麼影響、最簡單的解法是什麼。評估指標要對準要解決的那類錯（分母是目標錯誤，不是所有錯），不拿沒驗證過的標籤比 AUC。
  理由：純數值競爭容易有漏洞，也會把不是問題的事當題目；2026-10-21 的併段、短段不給 hotwords 都是問題在 09-01 後已不再出現
  （`docs/nightly/2026-10-21_短段併段與語助詞/followup.md` 第 9 節）
- 看不懂 Harrison 的問題就先問，不要用自己猜的意思作答
- 計畫要追溯得到 Harrison 的話才算採用；他沒回應的不當成同意，想做的就繼續問到他表達意見
- 錯誤分級不用「強錯／弱錯／乾淨」這類詞：不直觀，現在區分強弱的條件不對稱，「乾淨」只代表沒有大差異。
  新名稱與分級方式在 TODO 階段 3 第 15 項（層級指標改進）定；舊文件裡的用法是當時的名稱
- 問 Harrison 問題時，在同一則訊息裡直接寫出問題本身和需要的前後文，不要只寫編號或「見上面」。理由：他要上下翻找會分散注意力
- 對 Harrison 提到 TODO 編號、D 編號、路線字母這類代號時，附上它是什麼，例如「第 15 項（分級）」「D16（fallback 用盡後捨棄極短子段）」。
  理由：只有代號他要回想或去查才知道指什麼
- 要 Harrison 人耳聽之前，先說清楚目的、成果拿來做什麼、為什麼沒有替代方式（AI 裁判、多聽者、規則）；一次以幾段為限。理由：逐段校正比聽還久，他不可能聽二十幾分鐘；審核方向本來就是 AI 主裁、人耳抽樣
- 交給 Harrison 判斷的段落，先由 AI 讀文字（必要時用音訊裁判）判過，判得出來的不交給他；用「取前 N 名」挑段時，要確認後段不是被湊數補滿的。
  理由：2026-10-22 審核頁的嚴重排行固定取前 30 名，後半是長段裡正常的聽法差異，看文字就知道有內容，卻被送去給他聽
- 安裝套件時用 `--python .venv\Scripts\python.exe` 指定環境。〔實測 2026-10-12〕在 repo 目錄下 `uv pip`
  會自動用 `.venv`；在其他目錄執行會報「找不到虛擬環境」而不安裝；但若 shell 啟用了 conda，就會裝進
  `~/miniconda3` 的 base（Python 3.13，與 `.venv` 的 3.12 不相容）。目前沒有任何 shell 會自動啟用 conda
- numpy 不能升到 2.5：numba 不支援，`librosa` 會壞（檔案解碼路徑用到，麥克風路徑不受影響）。
  `pyproject.toml` 沒設上限，靠 `uv.lock` 鎖在 2.4.6
  〔原則實行前來源遺失〕2026-06-25 被 `-U transformers` 升到 2.5 時的繞法：評測腳本改用 ffmpeg 直接解碼成 16k mono
  （例：`experiments/eval_models_2026_06_29.py`），不經 librosa；`uv sync` 可還原 numpy，但會一起動到其他升級過的套件
- 在 git worktree 跑 pytest 或任何 import `asr_input` 的檢查，要加 `PYTHONPATH=<worktree>/src`：
  worktree 沒有自己的 `.venv`，借用主 checkout 的 `.venv` 時，editable install 會 import 到主 checkout 的
  程式碼，測試看似全綠卻沒驗到改動（2026-09-01 實測）。確認方法：
  `python -c "import asr_input.tray as t; print(t.__file__)"` 印出的路徑要落在 worktree 裡
- 追辨識錯誤先用 SQL 查 `data/logs/history.sqlite3` 的 `asr_attempts`（含 original／rms_normalize／resegment
  與 `adopted`），比跑 `scripts/search_logs.py` 快得多；原始音訊在 `data/logs/audio/<job_id>.flac`（2026-10-13 前是 `.wav`，以 `jobs.audio_path` 為準；
  2026-08-12 以前的錄音沒有整段音訊，只有逐段 FLAC，路徑在 `segments.metadata_json` 的 `legacy_audio_path`），
  可用 `start_sample`／`end_sample` 切出重跑。`data/logs/launcher.log` 是 cp950 編碼；shell 印中文要設
  `PYTHONIOENCODING=utf-8`
- 批量處理（送雲端、跑模型、評審）從一段開始逐步擴大，每一步看過結果再決定要不要擴大；能用本機分析或已有資料
  替代轉錄的先做。送雲端轉錄前要說得出轉完拿來做什麼。理由：轉完只得到好看的數字、沒有用途就不值得轉
- 會用 GPU 的指令（模型推論、評測、批次轉錄）經 `python D:/Harrison/code_test/gpu-queue/gpu_run.py run --label ... -- <指令>` 跑，
  佔很久的先 `post` 留言；先 `status` 看誰在用。理由：這台電腦好幾個專案共用一張 8GB 的卡，排隊才不會互搶 VRAM。
  只排得到經它啟動的指令，tray 不排隊（用法見該資料夾 README）
- 長時間 GPU 任務（例如模型評測）不要配用 `git log` 判斷進度的短週期排程：任務還沒 commit 時，排程會誤判成
  「沒做」而再開一個，兩個行程搶 VRAM 會 OOM〔原則實行前來源遺失〕
- 外部參考資料（例如某台機器的故障診斷紀錄）只取跟裝置無關的通用原則來改善一般體驗，不接手該案的工作，
  也不針對特定裝置寫死。理由：那可能只是這台電腦或特定設備才有的問題，過度針對會沒顧到其他狀況或後果；
  優先做通用的改善，例如更快通知沒錄到，避免浪費時間
- `data/test_audio/` 裡有測試音檔（.m4a / .wav），主要是 `隊伍簡報日_8分鐘.m4a`；不要 commit
  （.gitignore 已整個資料夾排除）
  〔原則實行前來源遺失〕這個檔約 475 秒，有已知會觸發幻覺的位置：第 14、19 段附近（轉錄秒數 >1.5 秒）。段號依當時的切段，
  切段參數改過後未必對得上
- 模型權重不進 git（.gitignore 已排除 *.safetensors 等）
