# ASR Input 標準化 Benchmark 提案

狀態：Phase 1／Phase 2 的程式部分已落地（2026-09-03），資料部分仍未開始；尚未取代既有
一次性實驗。

**實作位置與本提案不同**：提案寫的是把共通測量邏輯抽成 `experiments/benchmark/` 套件，
實際落在 `src/asr_input/eval/`（`metrics.py`／`manifest.py`／`environment.py`／`runner.py`），
CLI 為 `scripts/run_benchmark.py`。改放 `src/` 的理由是這些模組要被 `tests/` 匯入並隨
`pytest` 一起跑，而 `experiments/` 依專案慣例是一次性腳本、不進測試。以 `src/asr_input/eval/`
為準，本文件其餘章節提到 `experiments/benchmark/` 之處同此。

已完成：manifest schema 與驗證、環境指紋、指標（CER／MER／標點 F1／錯誤型態／重複／
決定性）、runner 與 Markdown 摘要、Smoke 層可執行。
未完成：**gold transcript**（需人聽音訊，是目前的阻塞點）、Smoke 20／Core 120 的實際抽樣、
多引擎預標註、VRAM sampler、P95 latency、ABBA 排程、HTML dashboard、baseline 與
`--compare-to` gate。

## 1. 要回答的決策

Benchmark 不只回答「哪個比較快」，而要能穩定回答：

1. 候選在本機 RTX 4060 的日常短句延遲是否真的更低？
2. 辨識品質的改善是否足以抵銷速度、顯存與維護成本？
3. 哪一類音訊改善或退步：短句、長句、中英混合、低音量、專有名詞、停頓？
4. 改動是否造成漏字、幻覺、重複、簡體輸出或標點退化？
5. 同一輸入能否重現；差異是真實效果還是抽樣／系統噪音？

## 2. 固定測試集

### 2.1 三層資料集

| 層級 | 建議規模 | 用途 | 每個候選預估本機時間 |
|---|---:|---|---:|
| Smoke | 20 段、約 3–5 分鐘音訊 | 開發中快速排除明顯退化 | 3–8 分鐘 |
| Core | 120–200 段、約 25–40 分鐘 | 正式 A/B、品質與效能報告 | 20–45 分鐘 |
| Stress/Long | 20–30 難段 + 3 個長檔 | 幻覺、重複、切段、batch 吞吐 | 15–30 分鐘 |

時間包含載入、暖機、重跑及產生報告；純 GPU 推論通常只占一部分。首次下載模型、
冷開機磁碟讀取與人工校對不計入日常 benchmark 時間，分開報告。

### 2.1.1 現有模型探索的音檔順序

目前候選模型的初輪探索固定先跑三個完整音檔：

1. `data/test_audio/中英錄音測試.m4a`
2. `data/test_audio/機器人展示，語音轉錄測試.m4a`
3. `data/test_audio/隊伍簡報日_8分鐘.m4a`

只有完整音檔 smoke 通過後，才進一步跑：

- `data/test_audio/segments/01_純中文長句_自我介紹.wav`
- `data/test_audio/segments/02_技術描述_開發平台.wav`
- `data/test_audio/segments/03_中英混合_Arduino.wav`
- `data/test_audio/segments/04_長段連續描述.wav`
- `data/test_audio/segments/05_數字混合_電池規格.wav`

上述五個 segment 是從 `隊伍簡報日_8分鐘.m4a` 切出的診斷片段，不是五個獨立來源；
它們用來定位完整音檔中已觀察到的中英混合、技術名詞、長段與數字問題。候選模型
不得只在 segments 上表現良好就視為通過完整音檔 smoke。

### 2.2 分層抽樣標籤

Core 集至少覆蓋：

- 時長：`<3s`、`3–10s`、`10–20s`、`20–30s`、`>30s`
- 內容：純中文、中英混合、數字/單位、專有名詞、人名、列舉
- 聲學：低 RMS、背景音、遠場、停頓/贅字、句尾漸弱
- 已知風險：fallback、幻覺、重複、漏句、簡繁混雜、歷史誤辨識

資料切分：

- `dev`：可用來調參。
- `test`：凍結，不用來選參數，只做最終比較。
- 新增真實 log 時只追加新版本，例如 `benchmark-v1.1`，不覆寫舊集合。

音訊因含個人語音，不進 Git；Git 只保存匿名 sample ID、標籤、時長、音訊 hash、
gold transcript 與允許的正規化規則。私密 manifest 在本機將 sample ID 對應到 log 路徑。

### 2.3 既有實驗資料集對照表與暫定標準命名〔實測／建議〕

針對多輪實驗重複取用、混合拼湊導致報告段數對不起來的問題（`TODO.md` 第 20 項），以下依 2026-12-05 實測各資料檔案整理標準代號與精確筆數（暫定命名待 Harrison 確認）：

| 暫定標準代號 | 精確筆數 | 組成與抽樣規則 | 真值／參考性質 | 檔案與建立腳本 | 建議用途 |
|---|---:|---|---|---|---|
| `short-143` | 143 | 2026-09-01 當時 `asr_attempts` 中全部 `< 3s` 嘗試（normal 135、hallucination 7、filler 1） | Claude 人工逐筆判讀，Harrison 未複核 | `tests/data/short_segment_cases.json`（`extract_short_segment_cases.py`） | D15／D16 短段幻覺門檻與回歸測試 |
| `marks-gold-7` | 7 | `marks.json` 10 筆人工標記中有逐字稿註記或標 `verdict=="ok"` 的 7 段（5 段取自可用原輸出） | 人標（非完全獨立盲寫，不可當完整 gold） | `data/logs/review/marks.json` | 雲／本機新模型快速 smoke 篩選（如 Nemotron、LFM3） |
| `listener-core-44` | 44（快取 47） | `second_listener.build_set`：已知幻覺 18（D15 標的 6 + 被擋 12）＋正常短段 19（快取 22）＋`marks-gold-7` | 混合（無統一逐字稿真值） | `experiments/second_listener.py`（快取 `results/second_listener/`） | 多聽者分歧校驗、幻覺／正常短段分離度 |
| `breeze-mix-74` | 74 | `listener-core-44`＋3–10s 隨機 15＋≥10s 隨機 15（有本機 Qwen 對照） | 7 段有標記，其餘僅以 Qwen 為第二聽者參考 | `experiments/breeze_asr25.py`（`results/breeze_asr25/items.json`） | 候選模型／prompt 拆解小規模對照 |
| `short-scan-747` | 747 | 歷史 `< 3s` 已採用段（2026-10-20；快取診斷表覆蓋 747 段、Qwen jsonl 774 行含對照） | 多聽者（FW/FR/QW/AA/F3）與部分音訊裁判快取，無統一真值 | `data/logs/review/diagnosis_2026-10-20.json`（`scan_short_segments.py`） | 離線訊號、錯誤分級（第 15 項）與來源家族（H 線）試算 |
| `tier-sample-170` | 170 | 由 `short-scan-747` 抽出的層級驗證集：邊緣判錯 ≤2 字 37＋判乾淨 ≥2 字 37＋分層 126（含重疊） | 音訊裁判 M1/M2 快取當代理參考 | `data/logs/review/tier_metric/sample.json`（`tier_metric.py`） | 第 15 項層級／差異指標對照 |
| `judge-ctrl-dev` / `test` / `val` | 36 / 240 / 240 | 合成對照題：每類 N、P1–P5 各 6 / 40 / 40 題（另有 `m3` 6 題、`silence` dev 6 / test 30） | **合成已知答案**（腳本依規則注入單字／刪減錯） | `data/logs/review/audio_judge/controls/items.json`（`audio_judge_controls.py`） | 音訊裁判模型準確度與主見門檻考試（dev 調、test/val 驗） |
| `cand-pool-109` | 109 | 2026-09-03 掃描 1425 段得候選 87＋同時長分布對照 22 | 僅含訊號標籤與三來源分歧排序 | `data/logs/review/candidates_20260903_015905.json`（`scan_error_candidates.py`） | 離線訊號與審核佇列設計 |
| `det-100` | 100 | 5 個時長帶各隨機 20 段 × 2 組解碼設定 × 5 次重跑（`records=200`） | 無文字真值（僅量逐字決定性） | `experiments/results/determinism_20260902_190524.json`（`measure_determinism.py`） | 解碼參數決定性驗證 |
| `smoke-8min-file` | 1 整檔 | 約 475 秒實機錄音（及切出的 5 段診斷音檔） | 無逐字稿真值 | `data/test_audio/隊伍簡報日_8分鐘.m4a`（§2.1.1） | 長檔穩定度與崩潰煙霧測試 |

報告數字時應直接引用上述代號（或寫明母體與抽樣條件），避免只寫「74 段」「44 段」造成比對混淆。

## 3. Gold transcript 與品質指標

### 3.1 Gold 製作

2026-10-12 起 gold 與審核改為 AI 主裁、人耳抽樣，人耳不當必經關卡（Harrison 的決定與原話見
`docs/roadmap.md`「已確立共識」，做法在 `TODO.md` 階段 3 第 7 項）。本節與 3.1.1 原本是人工裁決的設計，
2026-10-13 照新方向改寫。AI 裁判讀的是本機 ASR 產出的文字與訊號，不能直接聽音訊〔推測〕，依據同 TODO 該項。

1. 不以任何單一候選輸出直接當答案；由 AI 裁判比對多來源候選與訊號裁定。
2. 第一遍忠實稿；第二遍校正專有名詞、數字與標點，依據是候選間的分歧與 glossary，需要聽音訊才能確認的列入人耳抽樣。
3. 不清楚處以明確標記，不強猜；含糊樣本可排除在主 CER 外但保留壓力測試。
4. 同時保存兩個 target：
   - `verbatim`：包含贅字與口語重複，用來量模型忠實度。
   - `input_ready`：符合本產品需求的乾淨可貼上文字，用來量實際編輯成本。

### 3.1.1 AI 主裁與人耳抽樣

不需要人工聽完所有 log，也不能讓單一 ASR／語言模型直接產生並裁決自己的 gold。
做法是「多來源預標註 + 分歧取樣 + AI 裁決 + 人耳抽樣」：

1. 先用 production FW、另一組解碼設定，以及至少一個不同架構/後端產生候選稿。
2. 自動對齊候選，計算逐字分歧、數字、英文、專有名詞、低信心與異常重複標記。
3. AI 裁判整理候選、標記可疑位置、套用明確格式規則並裁定；候選都不可靠、只能憑文字猜的內容
   標為不確定並列入人耳抽樣，不強猜，也不能把任一候選直接升格為 gold。
4. 多來源完全一致、無風險標記的樣本可進低風險池，只抽驗 10–20%。
5. 有分歧、已知錯誤、數字/英文/專有名詞、低音量與候選採用決策會翻轉的樣本，由 AI 裁判
   重點處理，並優先列入人耳抽樣；抽樣時只重聽分歧時間窗，不必重聽整段。
6. 抽驗若發現低風險池錯誤率超過門檻（建議 1%），擴大抽驗，或該類標籤改由人耳全部複核。

人耳抽樣用來量 AI 裁決的錯誤率，不當每段必經的關卡。AI 裁判聽不到音訊，裁決可信度要靠人耳抽樣
與對照題來量，量法在 `TODO.md` 階段 3 第 7 項。

### 3.2 主指標

| 指標 | 定義 | 用途 |
|---|---|---|
| Strict CER | 原始輸出對 verbatim 的字元錯誤率 | 模型本體、標點與字形完整比較 |
| Normalized CER | 統一空白、標點與可接受字形後的 CER | 純內容正確率 |
| MER | CJK 以字、英文/數字以詞計算的混合錯誤率 | 中英混合不被英文拼字長度扭曲 |
| Input-ready CER | 完整 pipeline 對 input_ready target | 本產品最重要的最終品質 |

CER = `(替換 + 刪除 + 插入) / gold 字元數`。所有候選同時報 raw 與 processed，避免
後處理把模型問題遮住，或把後處理收益誤算成模型收益。

### 3.3 診斷指標

- Deletion / insertion / substitution rate：特別辨識「快但漏字」。
- Punctuation F1：逗號、句號、問號、頓號分開報。
- Glossary recall：指定專有名詞命中率，另報 false positive。
- Traditional consistency：簡體殘留率與 OpenCC 改動率。
- Hallucination rate：gold 無對應內容的連續插入，按段數與字數報。
- Repetition degeneration：連續 token 重複、最高單字占比、異常輸出長度比。
- Empty/failed segment rate。
- Determinism：同檔同參數 N 次的 unique output 數與 exact-match 比例。

不建議把單一語意相似度或 LLM 評分當主分數；它們可能忽略數字、否定詞、專有名詞
與實際需要修改的錯誤。可作輔助，但不能取代 CER/MER 與人工錯誤檢視。

### 3.4 gold v2：把寫法偏好從錯誤裡分出來

起因與 Harrison 的同意見 `TODO.md` 第 25 項（2026-12-09 同意「gold 加版本、兩個 target、差異先分類、多家共識、信賴區間」五點）。
2026-12-09 實作〔實測〕：計分在 `src/asr_input/eval/gold_v2.py`（標記語法、錯誤／偏好分類、`verbatim`／`input_ready`、
以 job 為塊的配對 bootstrap，測試 `tests/test_gold_v2.py`）；7 段答案 `gold-v2-7` 在 `data/logs/benchmark/gold_v2/`（私密），
重算用 `experiments/gold_v2_score.py`，結果見 `docs/nightly/2026-12-09_gold改版與全log偵測/progress.md` B1。
標記語法比下面第 1 點多一個 `{a|b}?`：來源分歧、還沒人聽過的地方，兩種都算對，另外計數。
**限制**：答案是用這些模型自己的輸出投票做的，跟多數一致的模型（例 Gemini）分數會偏好看；v1 偏向 FW，v2 偏向多數，
要靠人耳抽查共識處才能校正（第 4 點的偵測器也有同樣的盲點）。下面各點是原本的設計，依據照舊。

**1. 答案的寫法：一份逐字稿加標記，不另存兩份**
- 語助詞與口語重複在答案裡標成「可有可無」，例 `(呃)我們(我們)明天去`：模型寫了或省略都不算錯。
  這是 NIST sclite 的 optional word 做法（參考稿用括號標的字，系統刪掉算對）〔文件〕
  [sclite 說明](https://raw.githubusercontent.com/usnistgov/SCTK/master/doc/sclite.htm)「Optional Word Scoring」
- 只差寫法的地方標成「任選一個」，例 `{台|臺}`、`{三|3}`：對到其中一個就算對。多份參考稿合成一張網、取最接近的那條路徑算錯，
  是 Rev 2024 年的 style-agnostic 評估做法〔文件〕（[arXiv 2412.07937](https://arxiv.org/html/2412.07937v1)，只讀了摘要層級）
- `verbatim` 分數＝把所有「可有可無」當成必要；`input_ready` 分數＝把語助詞與重複當成不該出現。同一份標記算得出兩個 target，
  不用維護兩份逐字稿〔推測〕依據：上兩點的定義
- 同音錯字（再／在、待辦／代辦）不能標成任選，它就是錯

**2. 計分：對齊後每處差異分類，錯誤率只算錯誤**
- 對齊用 `src/asr_input/eval/diff_compare.py` 的順序 diff（第 15 項的模組），對調照算差異（Harrison 2026-10-23 的要求，見 `TODO.md` 第 15 項）
- 每處差異分：錯誤（同音錯字、漏詞、多詞、幻覺、順序錯）／偏好（贅詞修剪、重複保留、異體字、數字寫法、標點）。
  標記裡命中「可有可無」「任選」的自動算偏好，其他交規則與 AI 裁判
- 報表每個模型一列：錯誤率（主數字）＋錯誤依類型拆開的長條＋偏好的計數（每百字修掉幾個語助詞、保留幾次重複……），
  偏好那一欄就是「寫法習性」。逐段頁面用顏色標錯誤與偏好，一眼看得出差在哪

**3. 比較兩個模型：配對 bootstrap 信賴區間**
- 同一批段重抽一萬次，每次算兩個模型的錯誤率差，取 2.5%–97.5% 當 95% 區間；區間不含 0 才說有差。
  方法是 Bisani & Ney 2004〔文件〕（[作者頁](https://www-i6.informatik.rwth-aachen.de/~bisani/bootlog.html)）
- 同一次錄音切出來的段錯誤會相關，逐段重抽會讓區間偏窄；改以錄音（job）為單位整塊重抽（blockwise bootstrap）〔文件〕
  （[Liu et al., Meta](https://ar5iv.arxiv.org/html/1912.09508)，只讀了摘要層級）
- 7 段時區間會很寬，只看得出大差距〔推測〕依據：樣本數；要比細的差距得先擴到 20 段以上

**4. 用同一套機制挑出 FW 轉錯的段（不需要答案）**
- 對真實紀錄的每一段，拿其他來源（本機 Qwen3-ASR、本機 Qwen3-Omni 盲聽，必要時雲端）當參考，用第 1–2 點的分類比 FW；
  FW 跟其他家族共識之間有「錯誤」類差異的段就標出來。偏好類差異不報，所以贅詞修剪不會被當錯。
  這等於拿多來源共識當沒有答案時的參考，同類做法有 ROVER 與不靠答案的錯誤率預估（quality estimation）〔文件〕
  （[Jalalvand et al. 2015](https://preview.aclanthology.org/moar-dois/P15-1106.pdf)、[QE＋ROVER](https://ar5iv.labs.arxiv.org/html/1706.07238)，都只讀了摘要層級）
- gold v2 的用處是量這個偵測器準不準：gold 段上已知 FW 哪裡錯，看偵測器抓到幾成、誤報幾成
- 抓不到的：所有來源一起錯的地方。投票時同族算一票（H 線，2026-12-09 採納 `fw+fr | qw+f3 | aa` 分群）
- 跟現有東西的關係〔推測〕依據：各檔的用途：`signals.py` 的離線訊號看的是單一來源的異常（慢、重複、回吐），這裡看的是跨來源的內容差異，兩者互補；
  第 15 項的層級指標與本點是同一套差異分類

**5. 合成語音（已知文字 → TTS → 轉回文字）**
- 好處：答案完全已知、要多少有多少，專有名詞、數字、中英混合、同音詞可以照需要出題
- 限制：朗讀聲音沒有 Harrison 的口音、語助詞、停頓與麥克風環境，Whisper 的幻覺多發生在短段與雜音，合成語音測不到同一類錯〔推測〕依據：
  本專案追過的錯誤（D14–D16、D29–D31）都跟真實錄音的短段、停頓有關
- 用法〔建議〕：不進 gold 主分數，另列「合成壓力集」，數字不跟真實錄音平均，跟 C 線對合成變換的原則一樣
  （[`vad-experiment-plan.md`](vad-experiment-plan.md)「合成變換另列，不與原始真實錄音平均成單一分數」）。
  適合拿來驗第 2 點的計分程式（已知答案上分類對不對）與 hotwords 這類詞表題（「待辦」講十次轉對幾次）


#### 3.4.1 起因與 Harrison 的同意（原 TODO 階段 3 第 25 項）

2026-12-09 從 `TODO.md` 原文搬來（TODO 只留狀態與連結）。內文的「第 N 項」指 `TODO.md` 階段 3 的編號。

- 〔進行中（這個對話）〕**gold 改版：區分錯誤與寫法偏好，讓之後的模型評估站得住**（2026-12-08）。起因是第 24 項的逐段對照〔實測 2026-12-08〕：`marks-gold-7` 有 5 段的答案取自當時的 FW 輸出，
    連 FW 的同音錯字也收進去；又沒收口語重複，照實寫出重複的模型被算錯。Harrison 看完後問現行算法是不是要改〔Harrison 2026-12-08〕：
    > 「欸，照你的說法這是個很好的問題喔，或許之後新模型的評估不能用現在的算法欸，錯自〔補註：錯字〕率會有問題
    > 或許需要收版本嗎？類似說需要考量到這種讀的時候贅詞有的模型會自己修剪，這類的偏好差異而不是錯誤，欸，這樣的話你覺得有想法可以怎麼做嗎？如果是你主持的話要怎麼搞 gold 才合理嗎？
    > 甚至可以去分析說模型的個性嗎？類似 aa 的 AA-PersonalityBench 的感覺？」

    〔建議〕助手提的做法，Harrison 還沒表示意見。依據：第 24 項的逐段對照、[`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md) §3.1 原本的規格
    （不拿單一候選當答案、同時存 `verbatim` 與 `input_ready` 兩個 target），現有的 `marks-gold-7` 兩條都不符合：
    - **gold 加版本**：`marks-gold-7` 凍結成 v1，新版另給版本號；報告寫明用哪一版，不同版的數字不互比
    - **兩個 target**：`verbatim` 照錄重複與語助詞，量忠實度；`input_ready` 是可直接貼上的乾淨文字，量實際編輯成本。`verbatim` 模式的模型對前者、`clean` 模式對後者
    - **差異先分類再計分**：每處差異分成「錯誤」（同音錯字、漏詞、多詞、幻覺）與「寫法偏好」（贅詞修剪、重複保留、異體字、數字與標點寫法），
      錯字率只算錯誤；偏好另外統計，就是每個模型的「寫法習性」，也是 Harrison 說的模型個性。規則能判的用規則（相鄰重複、語助詞表、字形表），判不了的交 AI 裁判。
      2026-10-20 正規化任務已有各家寫法習性的初版統計（[`docs/nightly/2026-10-20_正規化/report.md`](docs/nightly/2026-10-20_正規化/report.md)「各家寫法習性」）。
      AA-PersonalityBench 的設計助手不清楚，沒查
    - **答案用多家共識做**：FW、Qwen3-ASR、Cohere 2B、Gemini 4（或 Qwen3-Omni）各轉一次，一致處直接收、分歧處交音訊裁判、裁判也定不了的才給 Harrison 聽該時間窗；同家族只算一票（H 線）
    - **比較附信賴區間**：配對 bootstrap（同一批段重抽一萬次，看兩個模型的錯字率差落在哪個範圍），段數少時差距要大過這個範圍才算數
    - 順序：先把現有 7 段改成 v2，用已存的各模型輸出重算（不用重新轉錄），看排名變不變；再擴到 Smoke 20 段。跟第 15 項（層級指標）、第 20 項（測試段命名）、A 線相關

    要做，另開新對話〔Harrison 2026-12-09〕：「我是覺得可以 gold 改版，那這也開新對話好了」。
    上面五點 Harrison 同意〔Harrison 2026-12-09〕：「這五點可以」「嗯好，信賴區間是個好主意」。同一則訊息另外要了三件事：
    - 統計方法〔Harrison 2026-12-09〕：「好喔，你幫我看一下有沒有要用什麼統計方法嗎？可以比較有效地呈現出這種文字差異之類的嗎？尤其是有考量到說贅詞修正或類似的偏好差異有考量的統計嗎？」
    - 用 gold 的機制挑 FW 轉錯的段〔Harrison 2026-12-09〕：「喔，尤其可以看一下有沒有機會做出可以憑 fw 的轉錄文字，用這 gold 的系統的什麼方式可以挑出有轉錯的段落的功能？」
    - 合成語音〔Harrison 2026-12-09〕：「是說有印象之前有提及合成語音的反向辨識，這是在這邊有提及過嗎？新的 gold 考慮有這類的測試嗎？」
      〔實測 2026-12-09〕查 repo 文件與 Claude 對話紀錄：沒有討論過「合成語音反向辨識」（拿已知文字合成語音再轉回來比）。相近的有兩處：
      2026-10-12 C 線 VAD 評估提過「合成資料」，Harrison 說「合成滿有趣的可以有空的話安排」（本檔第 8 項）；
      2026-11-22 Harrison 問 BlueMagpie（TTS 模型）適不適合放這裡，助手回「唯一和這裡有關的用法是合成測試音檔」但不建議搬進來
    - 三件事的〔建議〕寫在 [`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md) §3.4，等 Harrison 看
    重算的母體：`experiments/results/breeze_asr25/` 已有 20 種引擎設定的 gold 輸出，加上本機 Qwen3-ASR（`second_listener` 快取）與 Qwen3-Omni 盲聽（`audio_judge_run`）。
    〔實測 2026-12-09〕現行 v1 上，Whisper 家族（FW 各設定、Breeze、原版 v2／v3）在 1.8–6.8%，其他家 Qwen3-ASR 4.0%、Cohere 2B 4.5%、Qwen3-Omni 4.8%、Gemini 4 3.0%；
    〔推測〕Whisper 家族跟 FW 一樣會省略口語重複，v1 對它們有利，依據：第 24 項的逐段對照，只看了 FW、Cohere、Gemini 的輸出

## 4. 本機效能規範

### 4.1 固定環境

- 記錄 GPU、driver、Windows build、Python、CUDA、cuDNN、CTranslate2、模型 revision。
- 固定電源模式；正式 tray 路徑保持 EcoQoS opt-out。
- 每輪記錄 benchmark 前 GPU idle memory 與其他 GPU process。
- 同一輪禁止同時跑其他 GPU 工作；保留環境快照於結果 JSON。
- 音訊預先解碼成固定 16kHz mono float32，音訊 decode 時間另報，不混入 ASR latency。

### 4.2 測量項目

- Cold load：重開 process，至少 3 次；「重開機後首次冷讀」另列，不與 warm load 混合。
- Warm latency：暖機一次後每段至少 5 次，報 median、P90、P95、P99。
- End-to-end latency：快捷鍵結束/切句到剪貼簿完成，包含 VAD、ASR、後處理。
- RTF：`推論秒數 / 音訊秒數`；另顯示 realtime-x = `1 / RTF`。
- Throughput：離線 batch 才報總音訊分鐘/牆鐘分鐘。
- Peak VRAM：用 `nvidia-smi` 100ms 取樣；同時保留 total 與扣除 idle 後 delta。
- CPU RAM、CPU 使用率、功耗：第二階段加入，先不阻擋 v1。

### 4.3 降低量測偏差

- 候選執行順序隨機或採 ABBA 交錯，避免溫度與 OS cache 單向偏差。
- 速度比較採 paired samples；報相對差值與 bootstrap 95% confidence interval。
- 單次差異小於約 5–10% 時，不先宣稱優化，除非信賴區間明確且 P95 也改善。
- 每個 backend 在 fresh process 跑，避免前一模型殘留 VRAM/DLL/cache 影響下一個。

## 5. 結果呈現

每次 run 產生 machine-readable JSON、Markdown 摘要與單一 HTML dashboard。

建議圖表：

1. **品質–延遲 Pareto 圖**：X=P95 latency，Y=input-ready CER，泡泡大小=VRAM。
2. **各時長 latency box plot**：看短句是否真的變快，而非被長檔總吞吐掩蓋。
3. **錯誤類型堆疊圖**：替換/刪除/插入/幻覺/重複。
4. **標籤 heatmap**：候選 × 中英混合、低音量、專有名詞等分層 CER。
5. **逐段差值圖**：每段相對 baseline 改善/退步，點擊可看 gold 與兩邊輸出。
6. **重跑控制圖**：P50/P95 latency、CER、版本與日期，抓長期 regression。

Dashboard 預設先顯示結論與 gate，仍可展開逐段全文，避免只看總平均。

## 6. 採用 Gate

針對互動式 tray 候選，建議全部符合才替換預設：

- Input-ready CER 不劣於 baseline 超過 0.5 個百分點，且 95% CI 不顯示實質退步。
- Hallucination、嚴重重複、空輸出不能增加。
- 3–20 秒主力區間 P95 latency 至少改善 10%，或品質有明顯提升可接受等速。
- Peak VRAM 不超過 7 GiB，保留桌面與 VAD 安全餘裕。
- Test 集所有 critical glossary 與數字案例無新嚴重錯誤。
- Windows 啟動、卸載、背景模式與 30 分鐘 soak test 通過。

離線 batch 模式另設 gate：可用較高 VRAM，主看 throughput，但同樣不得以漏段換速度。

## 7. 建置順序

### Phase 1：規格與資料（先做）

- 定義 manifest schema、normalization version、sample hash 與 config fingerprint。
- 從 697 個既有 session 中分層抽 Smoke 20、Core 120；雙 target gold 照 3.1.1 的 AI 主裁、人耳抽樣製作。
- 把既有 `eval_models_2026_06_29.py`、`test_streaming.py`、codec 與 backend benchmark
  的共通測量邏輯抽成 `experiments/benchmark/` 套件。

### Phase 2：Runner 與指標

- fresh-process backend adapter：FW sequential、FW batched、HF SDPA；之後再加其他引擎。
- CER/MER、標點、glossary、簡繁、幻覺、重複與 determinism。
- 環境快照、VRAM sampler、重跑、隨機/ABBA 排程、JSON schema 驗證。

### Phase 3：報告與回歸

- 產生 Markdown + 可互動 HTML dashboard。
- 保存 baseline release，加入 `--compare-to` 與 gate exit code。
- Smoke 可日常執行；Core/Stress 在引擎、模型、VAD 或解碼參數改動時執行。

## 8. 預估投入

- Runner/資料格式/基本指標：1–2 天。
- 第一版 120 段 gold：多引擎預標註約 30–60 分鐘機器時間；人工集中審核約 1.5–3
  小時。若要求每段雙人完整重聽，才會上升到 4–8 小時。（以上是 2026-10-12 前人工裁決時的估計；
  改成人耳抽樣後，人工時間取決於抽樣比例）
- HTML dashboard 與 paired statistics：1–2 天。
- 第一輪正式 baseline + 候選報告：半天。

最小可用版本約 2–3 個工作天；完整 v1 約 4–5 個工作天。最大成本不是 GPU 跑的
時間，而是建立可信、凍結且能代表真實使用情境的 gold transcript。
