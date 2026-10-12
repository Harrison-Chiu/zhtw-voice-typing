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
- `~/.codex/worktrees/c2d4/` 與 `data/logs/orphan_c2d4_2026-08/` 在其中 155 個 job 併入主資料庫並驗證之前
  不可刪除（見 `TODO.md` 階段 3 第 5 項）
- 階段 2（紀錄原則整理）進行中，進度與定案見 `docs/worklog-2026-10-record-principles.md`；階段 2 結束時刪除本條
- 審核方向已改為 AI 主裁、人耳抽樣。roadmap 與規格文件裡「需人工 gold」「只由人工裁決」是舊寫法，
  改寫前以 `TODO.md` 階段 2 為準

## 快速指令

```bash
uv sync                              # 安裝依賴
uv run python -m asr_input.main      # 啟動 CLI（麥克風錄音→辨識）
uv run python -m asr_input.tray      # 啟動 System Tray 版（全域快捷鍵）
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

**A. 程式碼乾淨**（動到程式碼才需要）
1. `ruff format src/` — 自動排版
2. `ruff check src/` — 檢查，有報錯就修
3. `pytest` — 跑測試（每次都跑；2026-10-12 全部 `tests/` 約 15 秒）

**B. 記錄更新**（repo 內檔案，會進同一個 commit；各檔職責見下方「文件職責分工」表）
4. `CHANGELOG.md` — 這次完成的事各加一條（倒序、一行＋commit hash；hash 在 commit 後補，或先寫 `(pending)` 下次補）
   - 補 hash 時**只填本次新增的那幾條**。檔案裡還有其他階段遺留的 `(pending)`，
     全域取代會把它們一起填成錯誤的 hash。用條目文字定位範圍，不要無差別 replace
5. `docs/roadmap.md` — 更新路線狀態與跨線依賴；`TODO.md` 只維護近期執行入口
6. `CLAUDE.md`：
   - 「已確立的設計決策」— 有實驗結論／決定不重做的做法
   - 「目前狀態」— 功能落地、版本推進

**C. 封板**
7. `git status` 確認沒夾帶 `.m4a` / `.wav` / 模型權重
8. `git commit`（中文訊息，講清楚改了什麼）

學到的設計取捨、踩坑與慣例一律寫進 repo（本檔或 `docs/`），不用 repo 外的記憶系統。
理由：放在 repo 內才找得到、能用 git 版控

## 分支與回退政策

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「分支與回退政策」。

- **預設：直接 commit 到主分支 `main`**（小步、漸進：bugfix、調參、文件、單一明確功能）。沿用「每階段就 commit」的習慣，線性歷史方便比較各階段 diff
- **開分支（符合任一才開）**：① 可能整包丟掉的探索（試新引擎、大重構）② 跨多 commit、要做完才有意義的大功能 ③ 想並排比較兩做法 → 完成用 `git merge --no-ff` 合回 `main`
- **回退優先 `git revert`（非破壞、加反向 commit），少用 `reset --hard`**（會丟掉可能已被參照的工作）
- 此政策覆蓋 harness「在預設分支就先開分支」的反射

## 文件職責分工（單一真相來源，不重複）

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「文件職責分工」。

每類資訊只在**一處**維護，其他地方用連結指過去，避免多份抄寫各自漂移。
本表是唯一一份文件職責表（2026-10-12 併入原 roadmap 開頭的「文件責任」表）：

| 檔案 | 負責 | 不該放什麼 |
|------|------|-----------|
| `CLAUDE.md`（本檔） | 工作規則、重要記事、架構要點、設計決策**正本** | 會變動的路線狀態（→roadmap） |
| `docs/rule-sources.md` | 本檔工作規則的來源標記與 Harrison 原話 | 規則本身（→本檔） |
| `docs/roadmap.md` | **主路線圖**：A–G 路線、優先順序、狀態、跨線依賴與待決策 | 專題參數（→各規格）、已完成項（→CHANGELOG） |
| `TODO.md` | **近期執行入口**：只連到 roadmap 與專題規格 | 第二份完整 backlog、專題參數 |
| `CHANGELOG.md` | **完成紀錄**（倒序、一條一行＋commit hash 指向細節） | 待辦、實作細節長文 |
| `docs/asr-benchmark-proposal.md` | A 線資料、gold、指標、runner 與報告規格 | — |
| `docs/faster-whisper-customization-plan.md` | B 線 faster-whisper／CT2 修改層級與候選技術 | — |
| `docs/faster-whisper-source-map.md` | B 線上游原始碼對照（sequential 與 batched 的差異） | — |
| `docs/vad-experiment-plan.md` | C 線 E0–E6 實驗與取代 Silero 的 gate | — |
| `docs/macos-port-plan.md` | G 線 macOS 障礙清單、解法路線與待驗證未知數 | — |
| `docs/index-html-gaps.md` | `docs/index.html` 與現況的落差清單（F 線翻新前的輸入） | — |
| `docs/night-plan-*.md` | 夜間自動任務當時的計畫（歷史快照） | 現況（→roadmap） |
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

只列容易踩坑、或看檔名猜不到的事；其他檔案的職責以程式碼本身為準。

- `src/asr_input/platform/device.py` — device／compute_type 解析。config 明確指定就尊重，
  未指定才偵測 CUDA。**CUDA 探測必須維持惰性**——`import ctranslate2` 會連帶把 torch
  載進 `sys.modules`（冷啟 ~73s），不可在錄音路徑或 module import 時觸發
- `src/asr_input/asr/openrouter.py` — 預設停用的雲端 STT adapter，key 只讀環境變數／Credential Manager
- `src/asr_input/paths.py` — 以套件位置解析路徑，不依賴 cwd（可用 `ASR_INPUT_HOME` 環境變數覆寫）
- `src/asr_input/storage/flac_archive.py` — wav→FLAC 安全轉檔。**目前無 production 呼叫端**，只是把 roadmap 要求的安全規則寫成可測行為
- `src/asr_input/eval/manifest.py` — benchmark manifest 只放匿名 ID、標籤、時長、音訊 hash、split；音訊路徑與 gold 逐字稿只在 `data/logs/` 底下的私密對應檔，`validate_manifest()` 會拒絕帶路徑或逐字稿的項目
- `src/asr_input/eval/environment.py` — benchmark 環境指紋走 `nvidia-smi` CLI，不 import torch；不收集主機名與家目錄路徑
- `scripts/scan_error_candidates.py`、`build_review_queue.py`、`run_benchmark.py` — 輸出寫到 `data/logs/review/`、`data/logs/benchmark/`（gitignore，內含逐字稿）
- `data/logs/history.sqlite3` — 2026-08-12 起 tray 的轉錄紀錄都在這裡（`jobs` → `segments` → `asr_attempts`）。更早的 `data/logs/sessions/` 與 `transcripts.jsonl` 尚未匯入（`legacy_imports` 表是空的，2026-10-12 查）
- 根目錄只放設定與文件，不放 `.py`。`scripts/` 放手動執行、可重複使用的工具；`experiments/` 放一次性實驗腳本，結果在 `experiments/results/`；`tests/` 放 pytest

### 擴展模式

新增 ASR 引擎：繼承 `asr/base.py:ASREngine`，實作 `load()`、`transcribe()`、`unload()`，再到 `asr/__init__.py:build_engine()` 加一個分支。
新增後處理步驟：繼承 `processing/pipeline.py:TextProcessor`，實作 `process()`，然後在 pipeline 中 `.add()` 即可。
新增輸出方式：同樣繼承 `TextProcessor`（目前設計如此，之後可能獨立介面）。

## 已確立的設計決策（不要重做）

- **ASR 引擎**：**預設使用 faster-whisper large-v3-turbo**。Qwen3-ASR 1.7B 保留為可選的高忠實度研究引擎；0.6B 不採用。2026-08-18 同五段 warm-cache benchmark：FW / Qwen 0.6B / Qwen 1.7B 平均 RTF 約 0.031 / 0.139 / 0.145，GPU 增量約 2.4 / 2.3 / 4.6 GiB。1.7B 中文實詞偶有明顯勝點（彈匣、結構支架），但中英混合專名仍輸 FW（ArduCopter、PWM），且較慢、較吃顯存並保留較多贅詞；不足以取代預設。原始輸出見 `experiments/results/qwen_size_benchmark_20260818_003516.json`
- **OpenRouter 雲端 adapter**：已建好但預設停用。key 只讀 `OPENROUTER_API_KEY` 或 Windows Credential Manager，不接受 config 明文；預設要求 ZDR，並保留最近一次 usage/cost。它用於快速篩選雲端 STT，不代表同名本地模型品質
- **whisper-turbo zh-TW 微調評測（不採用）**：測 `JacobLinCool/whisper-large-v3-turbo-common_voice_19_0-zh-TW`，走 transformers pipeline `chunk_length_s=30`。原生繁體+原生全形標點（贏 baseline 的 raw），但出現大量單字重複、專有名詞錯更多、句界漏併。**2026-06-29 重測 segments 釐清**：短句（~10-16s）品質其實≈baseline，唯一明顯弱點是易掉句末標點；但**單段 27.7s（<30s，不觸發分塊）也會崩潰成「量量量」重複數百次** → 重複退化**不純是分塊造成**（先前「與分塊有關」的假設只對一半，模型本身在難段也會塌）。淘汰理由正確版＝**相對 baseline 無增益 + 崩潰風險**，非模型本體品質差。baseline（faster-whisper + VAD + 短 prompt + 後處理）更穩，不值得為它做 CT2 轉檔或另建 VAD 路徑。腳本 `experiments/test_hf_whisper_zhtw.py`、`experiments/run_4a_segments.py`，輸出 `experiments/results/whisper_zhtw_segments_2026-06-29.json`
- **Whisper initial_prompt 能引導繁體+標點（已證實）**：短繁體句+全形標點（`繁體中文，台灣用語。`）→ 輸出原生 0% 簡體 + 帶標點。prompt 字體決定輸出字體、prompt 標點決定輸出標點，兩者獨立。詳見 `experiments/experiment_whisper_prompt.py`。這跟 Qwen 的 context 完全相反
- **標點全形化靠後處理，不靠 prompt（已證實，勿重試）**：三輪實驗（v1-v3）測試了 15+ 種 prompt、hotwords、suppress_tokens。結論：長 prompt 可提高全形率但引入亂碼/幻覺；hotwords 對多 token 標點無效；suppress 半形逗號會被句號取代。最穩方案是短 prompt + `PunctuationNormalizer` 後處理（看前後字元判斷中英文語境）。實驗結果見 `experiments/results/experiment_punct_v2.json`、`experiments/results/experiment_punct_v3.json`、`experiments/results/experiment_viewer.html`
- **繁中轉換策略（2026-08-18 修訂）**：語音輸入的預設責任是忠實轉錄，因此 OpenCC 改用純字形 `s2t`；`接口→介面`、`支持→支援`、`設備→裝置` 等語體本地化與 `data/tw_dict.yaml` 改為獨立 `localize_tw_terms` 選項、預設關閉。模型層繁體 prompt 仍只能輔助。OpenCC 智慧偵測保留：白名單排除「台」等台灣常用異體，其餘有簡體字才觸發轉換
- **Fun-ASR-Nano 評測結論（已對版實測·不採用，2026-06-29 翻案）**：先前（2026-06-25）以為「funasr 版本卡關」是誤判。真因是 **Fun-ASR-Nano 是 LLM-ASR（SenseVoice encoder + Qwen3-0.6B backbone），HF 模型快照裡沒有 `model.py`**，通用 `pip install funasr`（1.3.14，版本其實符合官方要求 `funasr>=1.3.0`）的 AutoModel 找不到 `FunASRNano` 類別 → 退化用 CTC 路徑硬載 model.pt → 噴 `miss key ctc_decoder.*` 並輸出單字重複垃圾。**那些 `miss key` 警告是無害紅鯡魚**（LLM-ASR 前向不用 CTC head，正常能跑的版本一樣會印）。**修法**：clone 官方 repo `github.com/FunAudioLLM/Fun-ASR`，用 `.venv-funasr` + `AutoModel(..., remote_code="<repo>/model.py")` 指向 repo 的 model.py（內含 FunASRNano 實作）。修好後輸出乾淨、短句辨識最準、RTF~0.23。限制：**原生簡體**需 OpenCC、`language`/`hotword` 引導繁體不穩健（見下）。結論：可用但相對 baseline 無增益，不採用。腳本 `experiments/test_funasr_nano_v2.py`、`experiments/probe_funasr_scaffold.py`
- **Hotwords 實驗結論（已證實）**：短詞 hotwords（`"詞表 待辦 清單"`）最安全不影響品質；長句 hotwords 會導致標點全變句號、重複句、幻覺。擴充 initial_prompt 也有副作用（如「開發平台→開發平臺」）。詳見 `experiments/results/experiment_hotwords.json`
- **Qwen3-ASR API**：引導文字用 `context` 參數（不是 `prompt`），音訊可傳 `(np.ndarray, sample_rate)` tuple
- **Qwen context 對繁簡引導：有界、措辭/內容相依（2026-06-29 更正舊「零效果」結論）**：舊結論（`experiment_context.py` 11 組探針 byte 相同、簡體 23.7%）只對了一半——那 11 組探針正好都落在無效措辭。重測發現 `context="請以繁體中文輸出"`（system prompt）能把簡體率從 ~0.24-0.37 壓到 ~0（兩短檔一致、確定性）。但**極度依賴確切措辭**：語意等價的「請輸出繁體中文」「裸關鍵詞」「正體」「英文指令」皆失效，「以繁體中文輸出」「請用繁體中文」只半效。且**內容相依**：某些音訊段（如自我介紹段）頑固抗拒、維持簡體。另證實 **context 不是 prefix 槽**（塞半句前文完全不被覆誦 echo=False）、不做台灣用語在地化、領域熱詞偏置只有邊際效果。`language` 參數限固定 30 種、只有 `Chinese` 無繁體。→ 可引導但不穩健，簡轉繁仍以 OpenCC 為主。腳本 `experiments/steer_qwen_traditional.py`、`steer_qwen_variants.py`、`probe_context_purpose.py`
- **繁體引導能力排名（2026-06-29，跨模型實驗）**：就「讓模型原生輸出繁體」這軸，**FW initial_prompt（最穩，跨段全 0% 簡體）≫ Qwen context（措辭+內容相依）> Fun-ASR language（內容相依，最佳 probe 也僅部分檔）**。跨模型收斂觀察（兩個獨立 LLM-ASR 同向）：① 都有**內容/聲學相依的字體先驗**，prompt 只能部分扭轉，有些段頑固抗拒（但抗拒的段因模型而異，別把某段標成普世難段）；② 引導指令**要用繁體字寫「繁體」**才可能觸發（「正體」「繁体」「英文」弱/無效）。**Fun-ASR 內部 scaffolding 字體有影響**（單變因 A/B 證實）：把 model.py `get_prompt` 的簡體鷹架（`语音转写成`/`热词列表`）換繁體，能讓 language 值搞不定的抗拒段 seg01 簡體率 0.296→0.074，但非萬靈丹（seg03 仍全抗拒）。**侷限**：樣本小（每實驗 2-3 段）、單一指標（OpenCC s2t 簡體率）、未量字準確度，勿外推到任意音訊
- **四引擎評測總結（2026-06-29，模型測試告一段落）**：受測 baseline faster-whisper / whisper-zh-TW(4a) / Qwen3-ASR / Fun-ASR-Nano(4b)。**結論：FW 整體最佳，維持預設，模型橫向比較到此為止**。理由（憑原文判讀，限這幾段）：FW 原生繁體、自動清掉講者贅字/重複（語音輸入要的乾淨）、英文詞最準（ArduCopter/PWM；Fun-ASR 會拆成「P W N」「DO CAPTURE」）、從不崩潰。候選只有**小贏**：Qwen/Fun-ASR 人名列舉用頓號「、」較正確、逐字忠實（保留「呃」與單位「伏」）——但這對「語音輸入要乾淨可用」反是缺點。4a 因崩潰風險出局。沒有任一候選夠強到值得換。完整原始輸出見 `experiments/results/*2026-06-29*`，記憶 `~/.claude/.../memory/model-eval-2026-06-29.md`
- **VAD 走 ONNX Runtime，錄音路徑不 import torch（2026-09-01）**：`vad.backend` 預設 `onnx`，torch JIT 保留為退路。動機是啟動延遲——tray 的快捷鍵要等 VAD 就緒，而啟動時 torch 只為了 VAD 被載入（faster-whisper 走 CTranslate2、Silero 跑 CPU）。實測 `import torch` 是冷啟動最大單項成本（長時間閒置後首次 18.1s、OS 檔案快取熱時 1.7s）；換 onnx 後 tray 到「可錄音」約 0.4s 且 `torch` 完全不在 `sys.modules`。兩後端是同一份權重的不同 runtime，非換模型：`experiments/compare_vad_backends.py` 於 498 秒實際音檔上逐窗機率最大差 4.7e-06、門檻決策零翻轉、切段邊界完全相同（8 分鐘檔 32/32 段），推論快約 2.2×。**踩坑**：v5 ONNX 圖不是「512 樣本進、機率出」——必須把前一窗尾端 64 樣本（16 kHz）接在前面，否則輸出看似合理但無意義（實測 mean abs diff 0.81、完全切不出段）；上游在 `silero_vad/utils_vad.py:OnnxWrapper.__call__` 做這件事
- **幻覺門檻用絕對轉錄時間，不得改成 transcribe/audio 比例（決策已定，勿重提）**：`streaming.hallucination_threshold_sec: 1.5` 的單位是**絕對秒數**，不是 RTF。`docs/roadmap.md` E 線明文「不得只因理論上可能受負載影響，就改用 transcribe/audio ratio、弱化或移除這個訊號；若要變更，必須先以凍結錯誤集與正常對照組證明不退化」。機制上的理由：失敗模式是 beam search 卡進重複迴圈，**跑掉的解碼時間由 max token 長度決定，與輸入音訊長度幾乎無關**，除以音訊長度等於把訊號本身 normalize 掉。以既有實測點驗算，比例訊號兩個方向都比絕對時間差——長段幻覺被大分母稀釋而漏抓（21.8s 音訊／2.5s 轉錄 → 0.11；25.2s／3.5s → 0.14），正常短段又因固定開銷被誤殺（0.3s 音訊花 0.4s → 1.3）。**歷史陷阱**：`docs/macos-port-plan.md` 曾在 B1 與 Phase 2 兩處把「RTF 相對化」列為建議做法，導致此提案被反覆重新提起；2026-09-03 已撤回並改名為「門檻的裝置校準」。macOS CPU int8 讓正常段普遍超過 1.5s 是真問題，但解法是**把絕對秒門檻移進 device profile、逐裝置重量基準**，不是改用比例
- **短段幻覺改成「分級門檻」而非「不檢查」（2026-09-01）**：`streaming.min_hallucination_audio_sec`（3.0s）原本是偵測開關——3 秒以下完全不檢查，任何輸出都直接進剪貼簿。真實 log 顯示這會漏掉最明顯的一類錯誤：0.26s 音訊轉錄 3.33s 並吐回 config 裡的 hotwords（「希望等待辦 清單 詞表…」）、0.42s→3.61s 的多語亂碼、1.03s→1.57s 的「呰 呰 呰 呰 呰。」。現在該值只切分「還救得回來／救不回來」：**>= 門檻** → 偵測到偏慢就 RMS 正規化 + 重切；**< 門檻** → 仍跑 RMS 正規化，但極短音訊沒有第二個靜音間隙、重切產生不了新切分，所以仍偏慢就**捨棄該段文字**，原音訊／各次嘗試／CLI 警告／`hallucination-rejected` label 全部保留。判斷依據是凍結回歸集 `tests/data/short_segment_cases.json`（143 筆真實 <3s 嘗試、人工標註）：判為可用的輸出最慢 1.24s，7 筆明顯幻覺有 6 筆 >= 1.57s，既有 1.5s 門檻在這份資料上零誤殺。**已知漏抓**：0.80s→1.03s 的 `Duh.`，延遲落在正常範圍，靠延遲訊號抓不到。**刻意不做**：較長的偏慢段仍然採用，丟掉數十秒真實內容的代價高於留下一段可疑文字。重現腳本 `experiments/replay_short_segment_hallucination.py`、結果 `experiments/results/short_segment_hallucination_2026-09-01.md`
- **fallback 用盡後不再照單全收（2026-09-01）**：`_fallback_transcribe()` 在所有切分門檻用盡時回傳最後一組結果，其中仍偏慢的子段過去一律採用，這是 job 364bdc50 剪貼簿出現「作詞・作曲・編曲，男高等部分方向政府，強行固定中文名字。」的直接來源（那兩個子段是 0.29s→3.21s 與 0.52s→3.45s）。現在套用同一條分級規則：仍偏慢且短於 `min_hallucination_audio_sec` 的子段 `adopted=False` + `rejected=True`，不併入輸出；同時補上 fallback 段 stat 的 `raw`/`processed`，修正 `segments` 表 `processed_text` 為 NULL、檢視器顯示成「30 秒音訊、文字空白」的問題
- **CUDA 暖機已移除（空轉，2026-06-28 關閉／2026-09-01 刪除）**：tray 啟動原有 `torch.zeros(1).to(cuda)` 暖機，本意是提前觸發 CUDA context 初始化以縮短首次推論延遲。但 faster-whisper 推論走 CTranslate2（自帶獨立 CUDA 初始化，不共用 PyTorch context）、Silero VAD 跑在 CPU → 進程內沒有任何 PyTorch GPU 工作會用到這個 context，暖機純空轉（實測 ~0.1s）。2026-06-28 先改由 config `startup.cuda_warmup` 控制、預設 `false`，保留開關給未來；但暖機呼叫本身在後續重構中被拿掉，設定只剩讀進 `tray.py` 一個沒人用的屬性。2026-09-01 VAD 改走 ONNX、錄音路徑完全不 import torch 後，該開關連可預期的用途都沒了，**已刪除 `startup` config 區塊與 `self._cuda_warmup`**。日後若真的改用 PyTorch-based ASR 引擎或讓 VAD 上 GPU，再依當時情況重新實作即可（一行暖機，不值得為它留死設定）。
- **tray 首次載入 ~27s 的歸因（已測，2026-06-28）**：啟動計時顯示瓶頸全在「載 Whisper」（暖機僅 0.1s、載 VAD ~1.2s）。大宗是**首次冷讀磁碟**——CTranslate2/cuDNN 等原生 DLL（隨 `import faster_whisper` 載入）+ ~2GB 權重檔（`WhisperModel()` 建構時讀進 GPU）。卸載→重載快很多，因 DLL 已常駐進程、權重已進 OS 檔案快取、CT2 已初始化，只剩「把已快取權重再讀進 GPU」。細分腳本 `experiments/profile_cold_start.py`（熱快取下各階段總和 ~9.5s，遠低於冷啟的 27.7s；要量真冷啟須重開機後第一件事就跑）
- **無頭啟動被 Win11 EcoQoS 節流（已測+已修，2026-07-07）**：`start_tray.vbs` 以 `WindowStyle 0`（隱藏、無前景視窗）啟動 → Win11 把本行程判為背景並套 EcoQoS（效率模式），把驅動 CUDA 的多執行緒趕到 E-core／降頻。實測（同段音訊重複解碼）：隱藏啟動 faster-whisper 中位數 **~1.1s（抖 0.7–1.4s）**，`start_tray.bat`（前景終端）不受影響。修法：`tray.py:main()` 開頭呼叫 `_optout_ecoqos()`，用 `SetProcessInformation(ProcessPowerThrottling, EXECUTION_SPEED 控制 + StateMask=0)` 明確關閉節流 → 隱藏啟動 **~0.46s（快 2.4×、變異幾乎歸零）**，前景啟動無害。**只 EcoQoS opt-out 就夠**，`timeBeginPeriod(1)` 拆開單測完全無效（已排除）。診斷陷阱：**單執行緒 tight-loop CPU 探針測不到**（頻率不變、仍在 P-core），因為節流打的是多執行緒／驅動 GPU 的那批，要用真實解碼 workload 才量得到
- **benchmark 評分對象要與 gold 同一階段（2026-09-03 實測）**：`scripts/run_benchmark.py` 的 `--stage` 預設 `processed`，也就是評分使用者實際拿到的文字（含標點正規化與 OpenCC）。起因是 runner 一開始只評分引擎原始輸出，而 log 裡的既有文字是後處理過的：同一批 5 段短音訊，raw 對 processed gold 是 Strict CER 7.96%／標點 recall 0.556，補上後處理後是 1.77%／1.0，差額幾乎全是後處理本來就負責的標點與字形。要比較引擎本身才用 `--stage raw`，且 gold 也必須是未後處理的。stage 會記進結果 JSON 的 engine 欄位，避免事後分不清兩種數字。另注意 `normalized_cer` 可能高於 `strict_cer`（實測 1.92% vs 1.77%）——正規化移除標點使分母變小，錯誤數更少但比率更高，這是定義使然
- **benchmark 的速度數字不參與品質判斷**：`runner.py` 的 `speed.realtime_factor` 只是吞吐量報告。幻覺判斷一律用絕對轉錄時間（見上方短段幻覺分級門檻），不得改用 transcribe/audio 比例
- **不要為了決定性把 `temperature` 固定成 0（2026-09-03 實測）**：production 的 fallback 階梯
  `(0.0, 0.2, …, 1.0)` 在 100 段種子分層隨機樣本（五個時長帶各 20 段，選取不看標籤）上
  97/100 逐字一致，不一致的 3 段全落在 <1s 帶；固定 `temperature=(0.0,)` 後 100/100 一致。
  但**決定性不等於品質**：那 3 段內容全是幻覺，pinned 只是把它們變成穩定的幻覺，三段的
  輸出都是 config hotwords 被整串回吐（「詞表 詞表 詞表…」）。更關鍵的副作用是耗時——
  fallback 的重試才是時間來源，pinned 讓 29 段中 12 段的轉錄時間從 >=1.5 秒掉到門檻以下，
  其中 2 段正是 production 靠 `hallucination-rejected` 擋掉的，也就是**固定 temperature 會讓
  絕對時間幻覺偵測在部分短段失效**。可作為 codec／回歸實驗的受控條件，不可當 production
  改善提案；若要提，先補短段幻覺的替代偵測訊號。腳本 `experiments/measure_determinism.py`，
  結果 JSON 含逐字稿留在 gitignore 的 `experiments/results/`
- **麥克風可用性看「有沒有資料流」，不看音量（2026-09-19）**：判定擷取故障的唯一訊號是
  callback 是否持續送進 frame（`recording.py` 的 `callback_count`），不是振幅。理由是兩者
  對應不同狀況：安靜的房間會持續產生 callback、內容是靜音，這是正常情形，只能提示
  「可能靜音」（既有的 `microphone.near_zero_rms` 路徑）；而擷取管線本身停止供應資料時，
  使用者講得再大聲也不會有任何 frame。把「音量為零」當故障會把沒說話誤判成壞掉，
  反之只看裝置狀態則會漏掉整類「裝置查詢全部正常但一個 byte 也沒有」的故障——
  這類故障在音訊裝置上確實存在（USB isochronous 傳輸設計上沒有重傳與錯誤回報，
  卡住時作業系統各層都不會察覺）。門檻以秒計（`microphone.no_data_warning_sec` 1.0 提醒、
  `no_data_error_sec` 3.0 停止並保留），與輪詢頻率脫鉤。
  **警示音的標準不是「裝置壞了沒」，而是「這次錄音是不是白費、使用者現在還來得及補救」**
  ——涵蓋兩種情況（2026-09-19 實測補上第二種）：① 資料流中斷；
  ② 裝置正常但整段錄音從第一個 sample 起就一直近零（麥克風被關掉或靜音最常見）。
  第二種原本只有工作列符號、沒有聲音：實測關掉麥克風錄了 9.4 秒與 14.7 秒，
  log 顯示 `0 個語音片段`、watchdog 完全沒觸發，使用者要盯著工作列才會發現。
  判斷條件是「這次錄音從未有過高於門檻的音量」，所以講到一半停頓不會響；
  每次錄音最多響一次，可用 `microphone.alert_on_no_speech` 關閉。
  刻意不做的事：不針對特定廠牌／VID／PID 判斷，也不內建呼叫作業系統層級的裝置重置——
  那屬於個別機器的硬體問題，不是這個應用程式該替使用者決定的事
- **Python 環境**：uv 管理（鎖檔 `uv.lock`），Python 3.12，PyTorch CUDA 12.4 透過 `[tool.uv.sources]` 從 pytorch-cu124 index 安裝
- **src layout**：程式碼在 `src/asr_input/` 下，hatchling build backend
- **程式碼風格**：ruff（設定在 `pyproject.toml`，取代 black+flake8），line-length 100，規則集 E/F/I/UP/B/SIM；測試用 pytest

## 繁中字形與台灣詞彙轉換

ASR 模型若輸出簡體，預設只經 **OpenCC `s2t`** 做字形轉換，保留實際說出的地區詞彙。
設定 `processing.localize_tw_terms: true` 才會再套用 `data/tw_dict.yaml` 的台灣詞彙與既有修正。
字形與語體分層可避免 ASR 在沒有聲學證據時改寫使用者措辭。

## 目前狀態

核心鏈路已驗證、日常使用中：辨識／簡轉繁／台灣用語／串流辨識／VAD 切段／標點正規化／全域快捷鍵／轉錄 log／單元測試。
主路線、各線狀態與待決策見 `docs/roadmap.md`，近期執行入口見 `TODO.md`。
本專案不編版本號，變更以 `CHANGELOG.md` 的日期與 commit 為準。`pyproject.toml` 的 0.1.0 只是打包必填欄位，
`src/asr_input/__init__.py` 的 `__version__` 沒有程式讀取。理由：目前只有 Harrison 自己用，沒有發佈，維護版本號
只會多一件會過時的事；開始有別人安裝發佈版（例如 macOS 版或公開釋出）時，再改用語意化版本加 git tag
（助手提議，Harrison 2026-10-12 同意，見 `docs/rule-sources.md`「目前狀態」）。本段 2026-06-17 起寫的「v0.2／v0.3」只是當時的里程碑稱呼，已拿掉

## 注意事項

各條規則的來源與 Harrison 原話見 [`docs/rule-sources.md`](docs/rule-sources.md)「注意事項」。

- 開發環境：Windows 11、RTX 4060。Claude Code Desktop 是 MSIX 打包，寫入行為見全域 CLAUDE.md
- 安裝套件時用 `--python .venv\Scripts\python.exe` 指定環境。〔實測 2026-10-12〕在 repo 目錄下 `uv pip`
  會自動用 `.venv`；在其他目錄執行會報「找不到虛擬環境」而不安裝；但若 shell 啟用了 conda，就會裝進
  `~/miniconda3` 的 base（Python 3.13，與 `.venv` 的 3.12 不相容）。目前沒有任何 shell 會自動啟用 conda
- numpy 不能升到 2.5：numba 不支援，`librosa` 會壞（檔案解碼路徑用到，麥克風路徑不受影響）。
  `pyproject.toml` 沒設上限，靠 `uv.lock` 鎖在 2.4.6
- 在 git worktree 跑 pytest 或任何 import `asr_input` 的檢查，要加 `PYTHONPATH=<worktree>/src`：
  worktree 沒有自己的 `.venv`，借用主 checkout 的 `.venv` 時，editable install 會 import 到主 checkout 的
  程式碼，測試看似全綠卻沒驗到改動（2026-09-01 實測）
- 追辨識錯誤先用 SQL 查 `data/logs/history.sqlite3` 的 `asr_attempts`（含 original／rms_normalize／resegment
  與 `adopted`），比跑 `scripts/search_logs.py` 快得多；原始音訊在 `data/logs/audio/<job_id>.flac`（2026-10-13 前是 `.wav`，以 `jobs.audio_path` 為準），
  可用 `start_sample`／`end_sample` 切出重跑。`data/logs/launcher.log` 是 cp950 編碼；shell 印中文要設
  `PYTHONIOENCODING=utf-8`
- 長時間 GPU 任務（例如模型評測）不要配用 `git log` 判斷進度的短週期排程：任務還沒 commit 時，排程會誤判成
  「沒做」而再開一個，兩個行程搶 VRAM 會 OOM〔原則實行前來源遺失〕
- 外部參考資料（例如某台機器的故障診斷紀錄）只取跟裝置無關的通用原則來改善一般體驗，不接手該案的工作，
  也不針對特定裝置寫死。理由：那可能只是這台電腦或特定設備才有的問題，過度針對會沒顧到其他狀況或後果；
  優先做通用的改善，例如更快通知沒錄到，避免浪費時間
- `data/test_audio/` 裡有測試音檔（.m4a / .wav），主要是 `隊伍簡報日_8分鐘.m4a`；不要 commit
  （.gitignore 已整個資料夾排除）
- 模型權重不進 git（.gitignore 已排除 *.safetensors 等）
