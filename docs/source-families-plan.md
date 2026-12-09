# H 線：來源家族（錯誤相關性分群）

狀態與跨線依賴見 [`roadmap.md`](roadmap.md)「H — 來源家族」；近期要討論的事見 `TODO.md`「H 來源家族」。
本檔放目的、現況、方法草案與待討論點。

開線〔Harrison 2026-10-22〕：
> 「嗯嗯，錯誤的相關性統計分群方式，看這可以獨立做出一個系統？
> 可以開一個主線來做這個嗎？在待辦清單弄一組別，將有關的併入一起討論？」

起因是同一天 Harrison 問到家族分類〔Harrison 2026-10-22〕：
> 「欸，你目前有家族分類的功能嗎？我記得說想要區分不同模型的家族之類的，但沒有印象有實做過？
> 像是 eq bench 的 creative writing v3 有家族分群的功能，這我們可以用來參考嗎？」

## 1. 要解決的問題

多來源投票（層級、gold、音訊裁判的共識）預設每個來源是獨立的一票。兩個來源如果出自同一個模型或同一家族，
錯會一起出現，兩票其實只有一票的證據，會灌出假共識。已經碰到的例子：

- 〔實測 2026-10-20〕fish-audio 跟 Qwen3-ASR 原文完全相同的比例跟 FW 對自己重跑同一量級；加 fish-audio 後「答案未定→強錯」的 18 段裡 15 段靠這兩家一致
  （[`error-labels-plan.md`](error-labels-plan.md) 9.8「F3 跟 QW 不像獨立」）
- 〔實測 2026-10-22〕音訊裁判 qwen-omni 跟 Qwen3-ASR 同一家，174 段裡比 mimo 更常站 Qwen3-ASR 那邊（44 對 36），分不出是同族相關還是 Qwen3-ASR 比較準
  （[`nightly/2026-10-22_音訊裁判層級逗號/report.md`](nightly/2026-10-22_音訊裁判層級逗號/report.md)「B 真實段」）
- 〔推測〕FW production 跟 FW `temperature=0` 是同一個模型、同一份權重，共同偏誤一致（`TODO.md` 階段 3 第 7 項「獨立性限制」）

## 2. 現況

〔實測 2026-10-20〕`src/asr_input/eval/consensus.py` 的 `families()`：兩個聽者原文完全相同的比例 ≥ 0.8 × FW 對重跑的比例，就併成一族（遞移合併），
結果交給 `tier(families=...)`，同族只算一票。結果 Qwen＋fish-audio 一族、AssemblyAI 一族（error-labels-plan 9.8「同族一票」）。

限制：
- 〔推測〕「完全相同率」把「都準」跟「同族」混在一起：兩個都很準的模型本來就常寫得一樣，不必同族。依據：相同率包含兩邊都寫對的段；沒實際量過影響多大
- 只是一條門檻、二分（同族或不同族），沒有程度，也看不到誰跟誰比較近
- 只管 ASR 聽者；音訊裁判（qwen-omni、mimo）、文字裁判（Haiku、Sonnet）沒納入
- 只在實驗腳本用（`experiments/correlated_sources.py`、`proposed_tiers.py` 等），凍結層級沒用

## 3. 獨立成一個系統的範圍〔建議〕

依據：上面的例子裡，輸入都只是「同一批項目、每個來源各一份輸出」，跟 ASR 本身無關。

- 輸入：每個項目（段）、每個來源的輸出文字，加一份參考（共識或 gold）
- 輸出：兩兩來源的距離（含樣本數與信賴區間）、分群樹、族對照表（直接給 `consensus.tier(families=...)` 用）
- 適用對象：ASR 聽者、音訊裁判、LLM 文字裁判，之後加的本機模型也一樣
- 先放在 repo 內的獨立模組與 CLI（例如 `src/asr_input/eval/families.py`＋`scripts/`），介面穩定後再考慮拆成獨立套件

## 4. 方法草案〔建議〕

依據：第 2 節的限制；都還沒試算過。

- **錯誤相關性取代完全相同率**：只看至少一方跟參考不同的位置，算兩方「錯在同一處、錯成同一個內容」的比率，
  再跟「兩方各自獨立犯錯」的期望值比（類似 kappa 的校正）。都寫對的段不算進去，避免把準確當成同族
- **參考的循環**：共識是這些來源投出來的，拿它判誰錯會循環。算 A、B 這一對時，參考只用 A、B 以外的來源（留一法）
- **錨點**：FW 對自己重跑是「同一模型」的上限；已知不同公司的模型對（例如 AssemblyAI 對 Qwen3-ASR）當下限參考
- **分群**：用兩兩距離做階層式分群，畫成樹，新來源看它掛在哪一枝；族對照表由樹在某個高度切出來，切點用錨點定
- **粒度**：先以段為單位（段內有沒有同一個錯），再看要不要細到字的位置（需要字對齊，`eval/metrics.py` 已有 Levenshtein 對齊）

## 5. 參考：EQ-Bench Creative Writing v3

〔推測〕依據：助手的背景知識，還沒查證頁面與原始碼。EQ-Bench 的家族圖來自 Sam Paech 的 slop-forensics：
找每個模型特別常用的詞與片語當指紋，用演化樹（系統發生樹）的方法分群。

- 可以借的：「指紋＋分群樹」的架構、用樹呈現親疏而不是一條門檻
- 不能直接用的：它比的是自由寫作的風格；轉錄的輸出受音訊約束、風格空間小，詞頻指紋大概分不開。指紋要換成第 4 節的錯誤相關性

## 6. 驗證方式〔建議〕

依據：關係已知的來源對可以當答案，不需要人工標註。

- 必須同族：FW production 對 FW 重跑、FW production 對 FW `temperature=0`
- 疑似同族：Qwen3-ASR 對 qwen-omni（同一家）、Qwen3-ASR 對 fish-audio（現行規則判同族，關係沒查證）
- 應該分開：不同公司的模型
- 現有資料能先算的：Qwen3-ASR、AssemblyAI、fish-audio、FW 兩版（< 3 秒 747 段與 105 段分歧段，error-labels-plan 9.2、9.8），只用本機資料、不花雲端

## 7. 待討論

- 參考用共識還是等 gold（A 線）；用共識時留一法夠不夠
- 族要不要分程度（例如同族算 0.5 票），還是維持二分
- 文字裁判（LLM 讀文字）跟音訊裁判算不算「來源」：它們看的輸入不同，錯的機制也不同
- 本機音訊 LLM（`TODO.md`「H 來源家族」第 5 項）如果加入，同樣要先過這套分群

---

## 8. 2026-12-05 本機資料試算結果〔實測〕

依第 4、6 節草案實作純 Python 模組 `src/asr_input/eval/families.py`（單元測試 `tests/test_families.py` 3/3 通過）與試算腳本 `experiments/source_families_trial.py`（統計輸出見 `experiments/results/source_families_trial_2026-12-05.json`，不含逐字稿）。

**計算定義**：以步驟式正規化（`eval/normalize.py`，排除 `repeat` 步，OpenCC `s2t`）後，只看至少一方偏離參考 `R` 的段（`n_active`），算雙方同時偏離且寫出相同錯誤內容的比例 `identical_error_jaccard = n_same_error / n_active`，距離 `distance = 1 - identical_error_jaccard`，並附 500 次 bootstrap 95% 信賴區間與錯誤相關 Cohen's κ。

### 8.1 ASR 五來源（`fw`, `fr`, `qw`, `aa`, `f3`）

- **留一法參考的重要限制**：若把同模型重跑的 `fr`（FW 重跑）跟 `fw` 一起放進 `ref_pool`，算 `(qw, aa)` 或 `(qw, f3)` 時 `fw`＋`fr` 會拿兩票劫持共識，把 `aa–qw` 距離假性拉近到 `0.464`。排除分身 `fr` 投票，或改用外部音訊裁判 `qwen/qwen3.8-omni-flash` M1 盲聽（`om_cloud`）當參考後，偏差消失。
- **以外部音訊裁判 `om_cloud` M1 盲聽為參考（`實驗 1b`）**：

| 來源對 | `n_common` | `n_active` | 同錯 `n_same` | `id_jacc` | `kappa` | `distance` [95% CI] |
|---|---:|---:|---:|---:|---:|---|
| `fw`–`fr`（同模型錨點） | 740 | 211 | 165 | 0.782 | 0.949 | **0.218** [0.166, 0.276] |
| `qw`–`f3`（Qwen vs fish-audio） | 125 | 46 | 27 | 0.587 | 0.894 | **0.413** [0.277, 0.574] |
| `aa`–`qw` | 138 | 56 | 12 | 0.214 | 0.503 | **0.786** [0.667, 0.880] |
| `aa`–`f3` | 100 | 56 | 10 | 0.179 | 0.492 | **0.821** [0.714, 0.917] |
| `fw`–`qw` | 735 | 219 | 14 | 0.064 | 0.372 | **0.936** [0.903, 0.969] |
| `aa`–`fw`（異廠錨點） | 138 | 100 | 6 | 0.060 | 0.288 | **0.940** [0.890, 0.980] |
| `f3`–`fw` | 125 | 106 | 2 | 0.019 | 0.071 | **0.981** [0.952, 1.000] |

- **結論**：
  1. 即使排除「兩者都寫對」的段落、只看至少一方偏離參考的錯誤段，`qw` 與 `f3` 仍呈現顯著的同錯相關（`id_jacc=0.587, kappa=0.894`，95% CI `[0.277, 0.574]` 與獨立對 `[0.667, 0.980]` 完全不重疊），在留一法（`n=105` 及全體覆蓋）與外部參考三組試驗、切點 `0.60` 下皆穩定分出三族：**`fw+fr`｜`qw+f3`｜`aa`**。這補齊了 Harrison 2026-10-23 要求的「先有統計證據再在投票上併族」。
  2. 新方法通過合成測試驗證（`tests/test_families.py`）：兩個都很準、只各自偶爾犯獨立錯誤的模型，在舊 `consensus.families()` 會因「都準」被誤併，在新法保持 `distance = 1.0`。

### 8.2 納入快取音訊裁判（`實驗 2` 與 `2b`）

- 快取 M1 盲聽覆蓋：`om_cloud` 740、`mimo` 177、`gemma_e4b` 91、`om_local` 90。
- **跨覆蓋假象警示**：若在全體 `747` 段直接跑留一法（`實驗 2`），因 `aa`/`f3`/`mimo` 多數段為缺值，`(om_cloud, qw)` 在約 500 段只剩 `fw` 單一參考；只要 `fw` 錯，兩個正確模型就會被算成「同錯」，把 `om_cloud`–`qw` 距離假性拉低至 `0.491`。
- 改在五來源共有段（`fw, qw, aa, f3, om_cloud` 共 `n=100`，`實驗 2b`）檢查：
  - `f3`–`qw`：`0.278` [0.067, 0.474]（`n_active=18`）
  - `aa`–`om_cloud`：`0.800` [0.667, 0.902]（`n_active=40`）
  - `om_cloud`–`qw`：`0.842` [0.632, 1.000]（`n_active=19`）
  - `fw`–`om_cloud`：`0.940` [0.894, 0.988]（`n_active=84`）
  - `om_local` 與 `gemma_e4b` 因與多聽者交集僅 3–90 段、有效錯誤交集 `n_active` 多在 0–53 且同錯 0–1 次，目前快取資料尚不足以對音訊裁判下同族結論（需日後累積共同段）。

## 9. 本機音訊 LLM 當候選來源（2026-10-22–23）

2026-12-09 從 `TODO.md` H 線第 5、7 項原文搬來（TODO 只留狀態與連結，見 CLAUDE.md「文件職責分工」）。
內文的「第 5 項」「第 7 項」「階段 3 第 N 項」指 `TODO.md` 的編號。

### 9.1 起因、這台已有的模型與規劃（原 H 第 5 項）

- **本機音訊 LLM**：當成新的候選來源，加入前同樣要過分群。只規劃、還沒實做。起因〔Harrison 2026-10-22〕：
   > 「語言模型，支援語音的，比較好 prompt 就是類似雲端 api 的用法呀，但本機的？」

   不以 Qwen 系列為主〔Harrison 2026-10-22〕：
   > 「本機這樣聽起來先不要以 qwen-omni 為主好了，畢竟如果同群的話，要不看看 gemma 或有其他模型可以的嗎？」

   這台已有的〔實測 2026-10-22〕（只列檔案與讀 GGUF 標頭，沒載入模型）：
   - 模型 `D:\Harrison\Apps_saves\LLM\models\`：Gemma 4 E2B、E4B（Q4_K_M）、12B（QAT Q4_0），三個的 mmproj 標頭都有
     `clip.has_audio_encoder` 與 `clip.audio.*` 欄位，即附音訊編碼器。另有 gpt-oss-20b、granite-4.0-h-tiny、一個 7B 微調模型，都沒有音訊
   - 推論引擎：LM Studio 0.4.16（`lms` CLI 在 `~/.cache/lm-studio/bin/`）、Ollama 0.11.4；沒有單獨裝 llama.cpp
   - GPU RTX 4060 8 GB、RAM 32 GB

   規劃〔建議〕：
   - 第一候選 Gemma 4 E4B，已在本機、不用下載；12B（約 6.7 GB）在 8 GB 上偏緊，E4B 不行再試
   - 〔實測 2026-10-22〕LM Studio 0.4.16 的 OpenAI 相容 server 不收音訊：載入 Gemma 4 E4B 後送 `input_audio`，回 400，
     content 只接受 `text` 與 `image_url`（重現：`lms server start`、`lms load gemma-4-e4b-it`，照 `audio_judge.py` 的格式送一段 wav）。
     改走 llama.cpp 的 `llama-server`：官方 multimodal 文件說它經 `/chat/completions` 支援音訊、標為實驗性〔文件〕（經網路搜尋的摘要，沒逐字讀原頁；下一項已實測）
     [llama.cpp docs/multimodal.md](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md)。
   - 〔實測 2026-10-22〕llama-server 跑 Gemma 4 E4B 的音訊可以用：llama.cpp b11804（Windows CUDA 13.4 版，裝在 `D:\Harrison\Apps_saves\llama.cpp\`），
     `llama-server -m gemma-4-E4B-it-Q4_K_M.gguf --mmproj mmproj-gemma-4-E4B-it-BF16.gguf --jinja -ngl 99 -c 8192 --port 8080`，
     照 `audio_judge.py` 的格式送 `input_audio`（wav base64）就會回應，log 有 audio 實驗性的警告。`隊伍簡報日_8分鐘.m4a` 第 60–72 秒切出的 12 秒片段，回應約 1 秒；
     GPU 總用量約 7.2 GB（含其他程式約 2.7 GB）。只試了這一段：FW 寫錯的一個同音字它寫對了，但漏了開頭和結尾幾個字、型號裡錯一個字，
     單段看不出好壞，要跑開發集才算數。測試腳本在 scratchpad，沒進 repo
   - 注意：用 `python -I` 跑時 `PYTHONIOENCODING` 會被忽略，輸出變成 cp950，要另外轉碼
     附帶：`lms` 記錄的安裝位置是已不存在的舊路徑，要先手動開一次 LM Studio 才能用 CLI
     Ollama 0.11.4 版本較舊，〔推測〕不支援 Gemma 4 的音訊，依據：版本早於 Gemma 4，沒查證
   - `experiments/audio_judge.py` 照 OpenAI 格式送 `input_audio`，接本機 server 只換 URL 與模型名；先跑 10-22 開發集（每類 6 題）對照雲端
   - 家族上的注意〔推測〕：Gemma 跟雲端的 Gemini 同一家，可能共用音訊編碼器，依據：同公司，沒查證；10-22 選上的雲端裁判是 qwen-omni 與 mimo，跟 Gemma 不同家。
     其他開源音訊 LLM 不少是拿 Whisper 編碼器或 Qwen 底座拼的（例如 MiniCPM-o、Kimi-Audio），依據：助手的背景知識，沒查證；
     這類會跟 FW 或 Qwen3-ASR 相關，選來源時要先查架構，再用本線的分群確認
   - 音訊編碼器的出身〔推測〕，依據：助手的背景知識，都沒查證：自家訓練的有 Gemma 4（Google）、Phi-4-multimodal（Microsoft，官方語言含中文）、
     Granite Speech（IBM，以英文為主）、Qwen3-Omni（自家 AuT，但 30B 放不下）；從 Whisper 來的有 Qwen2-Audio／Qwen2.5-Omni、Voxtral、Kimi-Audio、MiniCPM-o。
     本機要找跟 FW 獨立的來源，候選是 Gemma 4 與 Phi-4-multimodal。Harrison 的方向〔Harrison 2026-10-22〕：
     > 「我印象 gemma 4 跟 gemini 3.x 系列的沒有很像，但要看語音的表現這樣。⏎啊畢竟 gemini 貴呀，就算一樣也如果有類似表現的話可以用於大範圍批量掃描之類的。嗯⏎嗯，所以可以多試試看不同的表現，目前懷疑編碼器很好，但畢竟還沒有實測，有測出結論的話會有用。⏎所以我才問有名的呀，像是 gemma 的音訊就是自己訓練的嘛，可能誰也有嗎？要看看」

     即 Gemma 跟 Gemini 像不像，Harrison 的印象是不太像，要看音訊上的實測；就算像，Gemma 便宜（本機）也能拿來做大範圍掃描
   - AssemblyAI 沒有開源模型，只能走付費 API，本機跑不了〔推測〕，依據：助手的背景知識

### 9.2 開發集、測試集與驗證集的實測（原 H 第 7 項）

- **下一步：本機 Gemma 4 跑音訊裁判開發集**（接第 5 項）。不排成自動任務，下一階段 Harrison 在場看著做〔Harrison 2026-10-22〕：
   > 「llama 先不要當作自動任務好了，就下階段我看著進行」

   步驟〔建議〕：
   1. `experiments/audio_judge.py` 加 `--url`（預設維持 OpenRouter），本機時不送 API key、模型名照 llama-server 的設定
   2. 起 llama-server（指令見第 5 項），GPU 要先確認 tray 已卸載模型或關掉
   3. 跑 2026-10-22 夜間任務的開發集（每類 6 題），主見與盲聽兩種問法都跑，跟雲端 6 個模型的結果對照
      （開發集與規則見 [`docs/nightly/2026-10-22_音訊裁判層級逗號/progress.md`](docs/nightly/2026-10-22_音訊裁判層級逗號/progress.md)「A2」）
   4. 開發集過了再上測試集（每類 40 題），門檻沿用 10-22 的（N 誤報 ≤5%、P2／P4 ≥90%、P3／P5 ≥95%、重跑一致 ≥90%）；
      測試集缺「幾乎沒聲音＋看似合理的文字」那類（10-22 report「這場的問題」），要不要先補由 Harrison 定
   5. E4B 可以的話再比 E2B（較快）與 12B（較準但 8 GB 偏緊）；之後再看 Phi-4-multimodal
   - 輸出含逐字稿，寫到 `data/logs/review/` 或 `experiments/results/`；repo 內只記統計

   **開發集結果（2026-10-22 晚，Harrison 在場）**〔實測〕：E4B 沒過，照步驟 4 不上測試集。
   - 做法：步驟 1 沒照原案加 `--url`，改成模型名以 `local/` 開頭就送本機（`audio_judge.py` 的 `LOCAL_URL`，可用環境變數
     `ASR_JUDGE_LOCAL_URL` 改），這樣 `audio_judge_run.py` 的快取、計分不用改；名稱結尾 `-nothink` 會關掉思考。
     llama-server 用 `-np 1`（單一 slot，長段拿得到整個 8192 context），其餘指令同第 5 項。重現：
     `uv run python experiments/audio_judge_run.py run --models local/gemma-4-e4b-q4km --split dev --workers 1`，再 `score --split dev`
   - Gemma 4 碰到音訊題會先思考（隱藏的英文推理約 1,500 字、每次約 500 token），開著思考每次 M1 中位數 6.7 秒、M2 13.7 秒；
     關掉約 1 秒。開發集 72 次都沒有失敗或解析不到 JSON

   | 設定 | N 誤報：M1 盲聽 | N 誤報：主見 | 主見抓到 P1／P2／P3／P4／P5（各 6 題） | M2 判決抓到 P1–P5 合計 |
   |---|---|---|---|---|
   | E4B 開思考 | 3/6 | 1/6 | 5／6／6／5／5 | 20/30 |
   | E4B 關思考 | 4/6 | 0/6 | 5／5／4／3／5 | 4/30 |
   | qwen3.8-omni-flash（10-22，對照） | 0/6 | 0/6 | 6／6／6／6／6 | 30/30 |
   | mimo-v2.6-pro（10-22，對照） | 0/6 | 0/6 | 6／6／6／6／6 | 30/30 |

   - 解讀〔推測〕依據：上表與助手讀過的 N 6 題輸出。盲聽的 N 誤報不是格式差異，是內容字詞聽錯（名詞換成發音相近的別的詞），
     所以 E4B 當獨立聽者太吵；給了文字時又容易照抄（關思考時 M2 幾乎都判「相符」，抓到 4/30），兩種問法都靠不住。
     開思考比較好但還是不夠，而且慢到每段 7–14 秒
   - 量化是不是原因（Harrison 問，選了只試官方版）：改用 Google 官方 QAT 版 `google/gemma-4-E4B-it-qat-q4_0-gguf`
     （權重 5.15 GB＋它附的 mmproj 0.99 GB，放 `D:\Harrison\Apps_saves\LLM\models\gemma\gemma-4-E4B-it-qat-q4_0-gguf\`）。
     模型卡說 QAT 是訓練時就考慮 Q4 量化，品質接近 bfloat16〔文件〕上述 README 第 25 行。上表的 Q4_K_M 是 lmstudio-community 版（檔案大小對得上）

   | 設定（開發集，各 6 題） | N 誤報：M1 盲聽 | N 誤報：主見 | 主見抓到 P1／P2／P3／P4／P5 | M2 判決抓到 P1–P5 合計 |
   |---|---|---|---|---|
   | Q4_K_M 開思考（同上表） | 3/6 | 1/6 | 5／6／6／5／5 | 20/30 |
   | QAT Q4_0 開思考 | 3/6 | 0/6 | 6／6／6／6／5 | 27/30 |
   | QAT Q4_0 關思考 | 3/6 | 0/6 | 5／5／6／5／4 | 10/30 |

   - 〔實測〕QAT 開思考每次 M1 中位數 7.6 秒、M2 13.1 秒，72 次無失敗；VRAM 約 4.3 GB（總用量 7.1 GB 減掉其他程式的 2.8 GB）
   - 解讀〔推測〕依據：上表，每類只有 6 題，差 1–2 題可能只是雜訊。給了文字的兩種問法（主見、M2 判決）QAT 明顯比 Q4_K_M 好，
     量化看起來有影響；盲聽三種設定都是 3–4/6 誤報，是模型本身聽寫能力的上限，不是量化造成的。
     QAT 開思考的主見只差 P5 一題就過開發集（門檻 95% 在 6 題等於要全對）
   - 模型卡另外寫到〔文件〕同一份 README：音訊支援 E2B、E4B、12B；12B 是「Unified」架構，沒有獨立的音訊編碼器，原始波形直接投影進語言模型。
     建議 sampling 是 temperature 1.0、top_p 0.95、top_k 64（我們沿用雲端的 temperature 0），並給了 ASR 用的英文提示範本。這兩點都還沒試
   - 下一步要 Harrison 選〔建議〕：(a) QAT 開思考直接上測試集（480 次，約 80 分鐘，本機不花錢），用測試集的 40 題判主見過不過；
     (b) 試 12B（QAT 版也有，8 GB 能不能放下要算）；(c) 停在這裡，雲端 qwen-omni 主見照用。E2B 更小，先不跑

   - Harrison 2026-10-23 選了 (a) 與 (b)：「好呀，你可以測試測試集的」「喔所以有 12B 的 qat 版本，那你也可以測試一下。」
   - 〔實測〕QAT E4B 開思考的速度（llama-server log 255 次）：prompt 處理中位數約 2,370 tok/s，生成中位數 67 tok/s（p10–p90 66–69）；
     每次生成中位數 867 token（大多是隱藏的思考），所以一次 M2 約 13 秒。12B 也要照這樣統計（Harrison 要求）。
     算法：llama-server log 的 `prompt eval time`／`eval time` 兩行的 tokens per second 與 token 數
   - 測試集的 M2 有 3 次超過 `audio_judge_run.run` 每次 60 秒的上限而逾時；跑完後重送一次（快取會跳過成功的），仍逾時就算進「失敗或空回」
   - 12B 已下載（`google/gemma-4-12B-it-qat-q4_0-gguf`：權重 6.98 GB＋mmproj 0.18 GB，放
     `D:\Harrison\Apps_saves\LLM\models\gemma\gemma-4-12B-it-qat-q4_0-gguf\`）。8 GB 卡放不下全部，要調 `-ngl` 部分放 CPU，
     模型名用 `local/gemma-4-12b-qat-q4_0`；先只跑開發集，速度可能很慢

   - 〔實測〕測試集結果（每類 40 題，2026-10-23；指令 `audio_judge_run.py score --split test --models local/gemma-4-e4b-qat-q4_0
     qwen/qwen3.8-omni-flash xiaomi/mimo-v2.6-flash`）。480 次跑了 88 分鐘；第一輪 4 次逾時，重送後 1 次仍逾時，算進失敗

   | 模型＋用法 | N 誤報 | P1 | P2 | P3 | P4 | P5 | 過門檻 |
   |---|---|---|---|---|---|---|---|
   | Gemma 4 E4B QAT 主見 | 4/40 | 36/40 | 38/40 | 39/40 | 38/40 | 37/40 | 沒過（N、P5） |
   | Gemma 4 E4B QAT M1 盲聽 | 18/40 | 40/40 | 40/40 | 39/40 | 39/40 | 40/40 | 沒過（N） |
   | Gemma 4 E4B QAT M2 判決 | 8/40 | 31/40 | 38/40 | 38/40 | 37/40 | 37/40 | 沒過 |
   | qwen3.8-omni-flash 主見 | 2/40 | 40/40 | 40/40 | 40/40 | 39/40 | 40/40 | 過 |
   | mimo-v2.6-flash 主見 | 1/40 | 39/40 | 40/40 | 37/40 | 36/40 | 40/40 | 沒過（P3、P4） |

   - 解讀〔推測〕依據：上表。E4B QAT 主見的 N 誤報 10%（門檻 5%）、P5 92.5%（門檻 95%），兩項都差 1–2 題；
     開發集看起來接近過，是 6 題太少看不出來。盲聽 N 誤報 45%，跟開發集的一半一致，E4B 不能當盲聽裁判
   - 〔實測〕測試集這輪的速度（log 479 次）：prompt 中位數 2,190 tok/s，生成中位數 67.5 tok/s（p10–p90 65.8–69.9），
     每次生成中位數 641 token（p90 1,003、最多 1,388）。統計腳本是 scratchpad 的一次性腳本，算法同上
   - 12B（2026-10-23）：llama-server 不給 `-ngl`，讓它自動決定放多少層在 GPU；VRAM 總用量 7.1–7.3 GB（其他程式約 1.1 GB），
     GPU 使用率約 41%，表示有一部分在 CPU 上算。生成約 18.5 tok/s，是 E4B 的四分之一多一點；思考 1,000 token 以上就超過 60 秒，
     所以 `audio_judge_run.py run` 加了 `--per-call`（每次呼叫逾時秒數，預設照舊 60），12B 用 240

   - 〔實測〕12B 開發集停掉：放寬到 240 秒後，連續 3 次 M2 都生成 4,000 token 以上還沒結束（llama-server log 的 `n_tokens`），一題都沒完成。
     〔推測〕依據：模型卡建議 temperature 1.0、top_p 0.95、top_k 64，我們用 temperature 0，思考可能陷入重複。還沒驗證
   - llama.cpp 官方 `docs/multimodal.md`（2026-10-23 讀）列為可輸入音訊的：Gemma 4 E2B／E4B（12B 沒列，但本機 b11804 載得起 12B 的音訊 mmproj）、
     Qwen2.5-Omni 3B／7B、Qwen3-Omni-30B-A3B（Instruct／Thinking）、Voxtral Mini 3B、Ultravox 1B／8B、Qwen3-ASR 0.6B／1.7B
   - Harrison 2026-10-23 選兩個都做：「兩個都做，先試第 1 步，Qwen3-Omni 可以開始下載」
     「你也可以呃就是你說調整預設嘛，以及可能把它的思考強度降低嘛，就幾個實驗」
     「Qwen3-Omni-30B-A3B 因為它的大小肯定是裝不下在g p u的顯存，但是我不確定它實際運作到底會不會因為它的架構而比較快嗎？反正這個也是要實驗看看的」
   - 〔實測〕12B 的幾組調整（開發集每類 1 題；探測腳本是 scratchpad 的一次性腳本，送的是 M2 提示）：
     - 整個放進 GPU（`-ngl 99 -c 6144 -ctk q8_0 -ctv q8_0 --no-mmproj-offload`，VRAM 7.5 GB）：生成反而降到 11 tok/s、prompt 150 tok/s，
       〔推測〕依據：VRAM 只剩約 0.7 GB，可能溢出到共用記憶體。思考到 2,500 token 上限還沒結束；思考內容反覆寫「我沒有音訊」
     - 關思考、只叫它聽寫 3 段：一段說沒有音訊，一段答成無關的物理內容，一段聽寫的字跟原文大多對不上
     - 部分放 CPU＋模型卡 sampling（temperature 1.0、top_p 0.95、top_k 64）＋`--reasoning-budget 512`：思考會停，約 19 tok/s、每次 30 秒，
       但 6 題裡 N 被判「沒有說話」、P1 判「相符」、P2 的 heard 重複同一個字到 1,500 token 上限、P5 回答「你還沒提供音訊」
     - 結論〔推測〕依據：上面三組都顯示它聽不到或聽不清內容，問題在音訊理解，不在 sampling 或思考長度。llama.cpp 官方文件的音訊模型
       只列 Gemma 4 E2B／E4B；12B 的音訊是「Unified」架構（模型卡），llama.cpp 的支援可能還不完整。12B 不再試
   - 〔實測〕Qwen3-Omni-30B-A3B Instruct（`ggml-org/Qwen3-Omni-30B-A3B-Instruct-GGUF`：Q4_K_M 18.56 GB＋mmproj Q8_0 1.33 GB，
     放 `D:\Harrison\Apps_saves\LLM\models\qwen\Qwen3-Omni-30B-A3B-Instruct-GGUF\`）。llama-server 不給 `-ngl`，`--fit` 自動把
     MoE 專家層放 CPU、其餘放 GPU，VRAM 總用量約 7.0 GB（其他程式約 0.9 GB），系統記憶體 32 GB 夠用。
     模型名 `local/qwen3-omni-30b-a3b-q4km`。Instruct 版不思考
     - 速度（開發集 78 次）：生成中位數 37.5 tok/s（p10–p90 34.6–38.6），prompt 中位數 86 tok/s（專家在 CPU，比 E4B 的 2,190 慢很多），
       每次生成中位數 47 token；72 次 4 分鐘，平均約 3.4 秒一次，比 E4B 開思考的 13 秒快
     - 開發集（每類 6 題）：

   | 模型＋用法 | N 誤報 | P1 | P2 | P3 | P4 | P5 |
   |---|---|---|---|---|---|---|
   | Qwen3-Omni 本機 主見 | 0/6 | 5/6 | 6/6 | 6/6 | 6/6 | 5/6 |
   | Qwen3-Omni 本機 M1 盲聽 | 2/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
   | Qwen3-Omni 本機 M2 判決 | 0/6 | 1/6 | 1/6 | 2/6 | 1/6 | 3/6 |

     - 解讀〔推測〕依據：上表。M2 判決幾乎都答「相符」，跟雲端 qwen-omni 一樣不能用判決欄；主見與盲聽比 E4B 好。
       它跟 Qwen3-ASR 同一家公司；兩者錯誤是否相關沒有證據（「一族一票」只是上面第 3 項的〔建議〕，Harrison 還沒定），不能先當成同族

   - 〔實測〕Qwen3-Omni 本機測試集（每類 40 題，480 次 31 分鐘，1 次失敗；指令 `score --split test --models local/qwen3-omni-30b-a3b-q4km
     local/gemma-4-e4b-qat-q4_0 qwen/qwen3.8-omni-flash xiaomi/mimo-v2.6-flash`）。速度（log 557 次）：生成中位數 38.1 tok/s，
     prompt 中位數 90 tok/s，每次生成中位數 50 token

   | 模型＋用法 | N 誤報 | P1 | P2 | P3 | P4 | P5 | 過門檻 |
   |---|---|---|---|---|---|---|---|
   | Qwen3-Omni 本機 主見 | 4/40 | 38/40 | 39/40 | 39/40 | 39/40 | 39/40 | 沒過（只差 N） |
   | Qwen3-Omni 本機 M1 盲聽 | 9/40 | 40/40 | 40/40 | 40/40 | 39/40 | 40/40 | 沒過（N） |
   | Gemma 4 E4B QAT 主見 | 4/40 | 36/40 | 38/40 | 39/40 | 38/40 | 37/40 | 沒過（N、P5） |
   | qwen3.8-omni-flash（雲端）主見 | 2/40 | 40/40 | 40/40 | 40/40 | 39/40 | 40/40 | 過 |

   - 〔實測〕重跑一致性（`stability --models local/qwen3-omni-30b-a3b-q4km`，測試集 30 題）：主見抓到與否 30/30 一樣、判決 28/30，過 90% 門檻
   - 〔實測〕N 類的主見誤報逐題對照（4 個模型，測試集 N 40 題）：本機 Qwen3-Omni 的 4 題裡，2 題四個模型的主見都報、或除了一家都報；
     另 2 題只有它的主見報，但三個模型的盲聽也聽出跟文字不同。N 類的文字是 FW 和 Qwen3-ASR 一字不差的段，沒有人工確認過
   - 解讀〔推測〕依據：上兩點。本機 Qwen3-Omni 主見照預先定的門檻差 N 兩題沒過；但這幾題可能是 N 標錯（兩家 ASR 一起錯），
     不是裁判誤報。要確認得有人聽這 4 段，或換一個判法；不能事後改門檻讓它過。M2 判決欄幾乎都答「相符」，不能用

   - 〔建議〕聽之前先定好怎麼用結果（Harrison 2026-10-23 同意聽、要了頁面：「好啊，給我頁面」）：Harrison 判定文字不對的段，
     對所有模型一律移出 N 類（不改門檻、不改成 P 類），重新計分；判定文字正確的，照原樣算誤報。頁面與音訊在
     `data/logs/review/audio_judge/n_check/`（gitignored），`.claude/launch.json` 的 `n-check` 起本機靜態 server

   - 〔Harrison 2026-10-23〕人耳結果：第 1 段文字錯（備註「回到檔案總管」但這一題算難，要靠上下文語意），第 2–4 段文字正確。
     第 1 段四個模型的主見與盲聽都報不符，但沒有一個聽出「檔案總管」；第 2 段（文字正確）本機 Qwen3-Omni、E4B、雲端 qwen 三家的主見都誤報
   - 〔實測〕第 1 段移出 N 後重算（測試集 N 39 題）：主見 N 誤報 本機 Qwen3-Omni 3/39、E4B 3/39、雲端 qwen 1/39、mimo 0/39；
     本機 Qwen3-Omni 單獨仍沒過。〔推測〕依據：4 段只有 1 段是標錯，先前「誤報多半是 N 標錯」的猜測大致不成立
   - 〔實測〕兩個裁判都報不符才算（本機 Qwen3-Omni 主見＋另一個）：＋雲端 qwen 主見 N 1/39、P1–P5 38/39/39/39/39，過；
     ＋E4B 主見 N 1/39、P5 36/40，差 P5 沒過；＋mimo 主見 N 0/39、P3 36/40，差 P3 沒過；＋各家盲聽 N 2–3/39，沒過。
     注意：這是看過測試集後才挑組合，挑中的那個要用新資料再驗一次才算數

   - 〔Harrison 2026-10-23〕「(b) 用新資料驗證本機加第二個裁判」
   - 驗證集 val（開跑前登記，2026-10-23）：`audio_judge_controls.py build-val`，seed 20261023，規則同 dev／test，只用 dev／test／M3
     都沒用過的放行段（316 段），每類 40 題共 240 題，附加在 `controls/items.json`（建之前備份成 `items.before_val.json`）。
     長度分布 <3 秒 79、3–10 秒 84、≥10 秒 77
     - 主要候選：本機 Qwen3-Omni 主見＋雲端 qwen3.8-omni-flash 主見，兩個都報才算（測試集唯一過門檻的組合）
     - 次要：本機 Qwen3-Omni 主見＋E4B 主見、＋mimo 主見；另列本機 Qwen3-Omni 單獨與各模型單獨
     - 門檻不變（`GATES`）。計分 `score --split val --models … --pair local/qwen3-omni-30b-a3b-q4km`
     - N 類照第 1 段的規則：組合報的 N 段給 Harrison 聽，判定文字錯的對所有模型一律移出 N；原始數字一併列出
     - 本機與雲端 qwen 是同一家公司的模型，錯誤是否相關要量（看兩者的 N 誤報與 P 漏抓重疊多少），不預設
     - 四個模型都跑全部 240 題（雲端兩家估計共 US$0.07），重疊才有資料可算

   - 〔實測〕雲端兩家在 val 一題都沒送成：OpenRouter 回 402「This request requires at least $0.50 in balance for audio」
     （`openrouter_key_limit`，這把 key 本週剩的額度不到 US$0.50）。要調上限或等重置，Harrison 決定
   - 〔實測〕本機 Qwen3-Omni 單獨（val 240 次，0 失敗）：主見 N 1/40、P1–P5 39/40/40/40/39，過門檻（測試集是 N 4/40 沒過）

   - 〔實測〕E4B（val 240 次，0 失敗）：主見 N 3/40、P1–P5 35/37/37/40/32，沒過。本機 Qwen3-Omni 主見＋E4B 主見都報：
     N 1/40、P1–P5 35/37/37/40/31，沒過（跟測試集一樣卡在 P 漏抓）。指令 `score --split val --models
     local/qwen3-omni-30b-a3b-q4km local/gemma-4-e4b-qat-q4_0 --pair local/qwen3-omni-30b-a3b-q4km`
   - 解讀〔推測〕依據：上兩點與測試集。本機 Qwen3-Omni 單獨兩份資料合計 N 主見誤報 5/80（6.3%，測試集第 1 段標錯移出後 4/79），
     P 抓到 393/400；門檻 5% 在兩份之間，40 題一份的抽樣誤差蓋得過兩份的差。E4B 當第二裁判會多漏抓，不能用

   - 〔實測〕OpenRouter 這把 key 送音訊時要求剩餘額度 ≥US$0.50（上面 402 的訊息），即每週上限裡有 0.50 是音訊用不到的保留額；
     只加 0.1 解不開
   - 〔Harrison 2026-10-23〕不想為了跑完 val 調上限：「你一臉就想要跑測試集跑完就沒了的樣子對嗎？⏎有沒有不浪費的用法？
     你知道如果你可以發揮線上的最大價值的話我實際上是不需要設定上限的你知道嗎？⏎目前的使用方法效率太低了」；
     要有雲端驗證的 gold，但先暫緩：「嚴格來說我還是會想要弄一個 gold 是有雲端驗證的，但先暫緩」
   - 〔建議〕兩段式（Harrison 說晚點確認）：本機 Qwen3-Omni 主見免費掃真實段，只把它報不符的段送雲端第二裁判。
     依據：「兩個都報才算」時，本機沒報的段雲端答什麼都不影響結果；真實資料錯的段少，雲端量小；每筆雲端回答都是那段的審核結果，
     同時量到本機與雲端在真實資料上的重疊（H 線要的）；本機多報只是雲端多看一段，N 5% 門檻的重要性下降。
     第二裁判傾向 mimo：每次約 US$0.00009（雲端 qwen 0.00027）、有 ZDR 可送沒過個資篩選的段、跟本機 Qwen 不同家；
     缺點是單獨時 P3／P4 漏抓較多（測試集組合 P3 36/40）。先掃哪批真實段待定，助手提的是階段 3 第 5 項的候選段，先 20 段
     - 合成對照題上兩段式省不到錢：每類 5/6 是 P 類，本機幾乎都會報
   - 現有幾份資料（〔實測〕`controls/items.json` 與 `runs.jsonl` 計數，2026-10-23）：
     - 開發集 dev：36 題（每類 6）。各模型 M1、M2 都跑
     - 測試集 test：240 題（每類 40）。「480 次」是 240 題 × M1 盲聽＋M2 判決兩種問法
     - 重跑一致性：測試集裡抽 30 題（每類 5）再跑一次 M2
     - 驗證集 val：240 題（每類 40），2026-10-23 新建。本機 Qwen3-Omni、E4B 的 M2 跑完；雲端 qwen 只有 18 題 M2、80 段 M1
       是先前跑真實段時就有的快取（val 的段沒進過 dev／test，但部分在 10-22 的真實段裡送過雲端），mimo 幾乎沒有
     - 另有 M3 6 題、M4 沒說話判斷 36 段
   - 雲端費用估計（〔實測〕單價取測試集實際花費，段長平均 7.6 秒；〔推測〕依據：按音訊長度線性外推）：
     - 單價：雲端 qwen M2 US$0.00027／次（0.0022／音訊分鐘）、M1 0.00012；mimo M2 0.00009（0.0007／分鐘）、M1 0.00007
     - 補完 val 的 M2：雲端 qwen 222 次約 0.061、mimo 240 次約 0.022，合計約 US$0.08（加上 key 要留 0.50）
     - 全部轉錄紀錄（`history.sqlite3` 4,729 段、8.5 小時）各跑一次 M2：雲端 qwen 約 1.1（但沒 ZDR，只能送個資篩過的段）、
       mimo 約 0.36；兩段式只送本機報的段，若報出一成約 0.15

   - 本機其他候選（〔文件〕2026-10-23 讀 llama.cpp `docs/multimodal.md` 與 HF 模型卡）：
     - llama.cpp 官方列的音訊模型只有 Ultravox、Voxtral-Mini-3B、Qwen3-ASR、Qwen2.5-Omni、Qwen3-Omni、Gemma 4 E2B／E4B；
       Gemma 4 的 MoE（26B A4B）與 31B 只收文字和影像，Gemma 沒有可用的 MoE 音訊模型
     - MOSS-Audio-4B-Instruct（OpenMOSS，Apache-2.0，2026-04 發布）：卡片說音訊編碼器「train a dedicated encoder from scratch」，
       LLM 底座是 Qwen3-4B；BF16 約 10.4 GB 放不進 8 GB；要裝它 GitHub 的套件（torch 2.9.1＋cu128），不在 llama.cpp 官方清單，
       只有第三方 GGUF `cstr/MOSS-Audio-4B-Instruct-GGUF`（沒查能不能跑音訊）。卡片的中文 CER 多數比 Qwen3-Omni 差
       （AISHELL-1 2.26 對 0.95、Fleurs 8.13 對 4.84），沒提繁中或台灣
     - 〔推測〕依據：上面。編碼器獨立是它唯一的賣點，底座仍是 Qwen；不走 llama.cpp 時要另開環境、跑 transformers，通常比 llama.cpp 慢
   - Ollama（〔實測〕0.11.4，沒有模型，安裝目錄是 ggml 的 DLL，即跟 llama.cpp 共用底層函式庫）：比 Gemma 4 舊，不用它
