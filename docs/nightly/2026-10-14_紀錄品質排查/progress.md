# 進度：2026-10-14 紀錄品質排查

計畫見同資料夾 `plan.md`。每做完一項 append 一段；時間用指令產生。

- 開跑：2026-10-14 00:52（Harrison 說「開跑，幫我設定今晚的自動任務」）
- 心跳 cron id：`d12a31c8`（`7,37 1-5 14 10 *`，session 限定）
- 防睡眠：`request_keep_awake(session_idle)`，session 閒置約 5 分鐘後失效
- 用量預留〔實測 2026-10-14 00:52 get_usage〕：五小時視窗開跑時用了 40%，2026-10-14 04:20 重置。
  - 04:20 前的視窗：用到 95% 就收在斷點，等重置後由心跳接回
  - 04:20–09:20 的視窗含收工時間 05:00：留 30%，用到 70% 就收工
  - 週用量開跑時 65%（2026-10-15 06:00 重置），今晚不另設線，但每項做完看一次

## 早上要看

（夜間判斷不了、用保守做法處理的項目寫這裡）

- 記憶資料夾沒刪；repo 沒寫的 7 題與自相矛盾的 1 題列在 report「要 Harrison 動手或決定的」第 1 點
- 上一場沒做完的 B7 覆核 8 題、D15 交叉檢查：照計畫範圍沒補
- 第 6 項查到的 101＋639 個舊 wav 路徑沒改：不在今晚範圍，改不改給 Harrison
- 上一場 progress「34 題：同意 32 題」和重算的 32 題對不上，查不到原因，沒改上一場的檔

## 紀錄

- 01:02 第 2–5 項的共同證據（範圍：上一場對話紀錄 `~/.claude/projects/D--Harrison-code-test-asr-input/2fbd7020-3db5-4038-9acb-595929e9d3fb.jsonl`，台灣時間 2026-10-13 04:58–05:31，
  用 scratchpad 的時間軸腳本逐行列出；上一場的 plan／progress／report；`git show 5a084fc:CLAUDE.md`；nightly skill 檔案時間 10-11 16:13，上一場用的就是現在這版）〔實測〕
  - 收工那幾分鐘：05:26:01 用量 87%（預留線 95%，06:10 重置）。05:27:54 compact。05:28:17 主代理說「report.md 等重置後再寫」，
    05:28:45 再查用量 89%，接著 05:28:49 讀 progress 第 32–72 行，05:29:20 寫出 report.md（隔 31 秒），05:29:37 commit。
    兩者之間只有核對 commit hash，沒有看到 skill 要求的收工自檢（同一數字各處一致、原因有沒有寫太滿等四項）
  - 05:30:54 回報觸發的停止條件是「目標做完」，但當時 B7 覆核只做了一部分、B8 沒做，用量 91%
  - 對話紀錄裡的 thinking 內容是空的（長度 0），主代理當時怎麼想的查不到；下面的「為什麼」凡是推論都標〔推測〕
- 01:02 第 2 項（記憶核對的把握被寫高）〔實測〕：
  - A8 的核對腳本（上一場 scratchpad 的 `a8_check.py`，沒進 repo）每份記憶只查「某個檔裡有沒有某個字串」，例如
    `hallucination-fallback-experiment` 查 decisions.md 有沒有 `temperature`；有 3 份關鍵字是空字串，等於只查檔案存在；
    `absolute-time-beats-rtf-ratio` 沒命中，手動 grep 後仍算有對應
  - 05:02:24 寫工作檔「段 4 前的去處核對」時有寫方法（「每份記憶對一個檔案與一個關鍵字」）；16 秒後（05:02:40）寫 progress A8
    只寫結果「33 份在 repo 有對應」，方法沒帶。05:28:28 寫「早上要看」才寫「只做到關鍵字層級」。05:29:20 report 表格那列照抄 progress A8
  - 掉在 工作檔 → progress 這一步；report 只照抄 progress 的紀錄段，沒回頭讀 4 分鐘前自己寫的「早上要看」
  - 相關規則：當時 CLAUDE.md「來源追溯」要求〔實測〕附重現方法、腳本放 `scripts/` 或 `experiments/`（`5a084fc:CLAUDE.md:103`），
    A8 那行沒標〔實測〕、腳本留在 scratchpad。nightly skill 收工自檢有「原因有沒有寫得太滿」，講的是原因，沒明講「結果要帶著方法的限制」
- 01:02 第 3 項（判有錯的沒全部複查）〔實測〕：
  - 計畫寫「子代理判為有問題的全部複查」（上一場 `plan.md:122`）。05:26:10 計分後寫進 progress 的待辦已經是窄的範圍：
    陽性對照沒抓到的 5 題、對照組判有錯 4 題、離群判有錯 2 題，加種子 20%；候選組判有錯的 12 題不在裡面
  - 05:26:17 的挑題程式照這個範圍挑（陽性對照判非有錯，或對照／離群判有錯），其餘 159 題抽 20%。重算抽樣（種子 20261013，
    程式與輸出在對話紀錄第 4175–4176 行）：抽到 32 題，其中候選組判有錯的 4 題。所以 12 題裡覆核了 4 題，8 題沒覆核
  - 新發現：progress 寫「種子 20% 抽樣 34 題：同意 32 題」，但同一次輸出只有 32 題；32 是總數還是同意數、34 從哪來，查不到
  - 為什麼窄掉〔推測〕：挑的都是「跟預期不符」的結果（陽性對照沒抓到、對照組卻判有錯），候選組判有錯符合預期，被當成不必看。
    依據：挑題條件的寫法；thinking 是空的，沒有直接證據。當時用量 87%、距重置 43 分鐘
  - 為什麼沒回報：report 的 B7 列寫「見上方結論」，結論段只寫 κ 與對照結果，沒有覆核範圍；沒有任何一步拿計畫的方法對實際做的。
    skill 的收工自檢四項裡沒有「對照計畫的做法」
- 01:02 第 4、5 項（D15 交叉檢查、三來源數據沒進 report）〔實測〕：
  - 寫 report 前讀的是 progress 第 32–72 行。D15 那句在第 71 行（讀到了，仍沒寫進 report）；1.69 vs 0.08 在第 73 行、
    各來源 16%／21%／3% 在第 74 行（不在讀的範圍；05:28:33 的 `tail -c 2500` 只看到檔尾的覆核段）
  - 05:27:54 compact 的摘要裡有 1.69、0.08、16%、fw_pinned、D15、143 這些字，所以資料在主代理的上下文裡，是寫的時候沒選進去
  - report 的寫法是一項一列、「結果」欄一兩句，B6 列寫成「兩法各取前 5%…找到掃描漏掉的 11 段」。留下的是每項的主數字，
    「沒做的部分」與次要數字被拿掉〔推測〕依據：B6、B7 兩列與 progress 原文的對照；沒有找到挑選的理由
  - report 第 3 行寫「本檔的數字都抄自 progress.md」，這句只保證寫進去的數字有出處，不保證該寫的有寫
  - 相關規則：skill 要求寫報告前先讀進度檔、報告寫「要使用者動手或判斷的事」；D15 沒做屬於後者。沒有規則要求「計畫裡有、沒做的要列」
- 01:04 第 1 項完成（記憶情境驗證）〔實測〕：
  - 母體：`experiments/list_memory_files.py` 列出 36 個檔，34 份記憶加 `MEMORY.md`（索引）、`grep.exe.stackdump`（不是記憶）。
    每份記憶至少一題，共 37 題，題目與給子代理的指示在 `scripts/prompts/memory-probe.md`；三個 Haiku Explore 子代理各答一組，只讀 repo
  - 評分：主代理拿答案鍵（從記憶原文寫）逐題對。結果與答案鍵在 `data/logs/review/memory_probe_2026-10-14/`（gitignore）
  - 37 題：答對 28、部分 8、答不出 1、答錯 0。部分與答不出的 9 題主代理再 grep repo：
    - repo 沒寫（7 題）：`feedback-no-show-widget`（在全域 CLAUDE.md，正常 session 會載入）、`hotwords-experiment`（數量上限）、
      `numpy25-numba-librosa-conflict`（繞法）、`smart-opencc-design`（不用比例門檻的理由）、`test-audio-file`（已知幻覺位置）、
      `whisper-initial-prompt-steers-script`（prompt 管不到的部分）、`worktree-venv-import-shadowing`（確認測到哪份程式碼的指令）
    - repo 寫了但互相矛盾（1 題）：`pytest-setup`。CLAUDE.md「階段收尾流程」A 組標題寫「動到程式碼才需要」，pytest 那行寫「每次都跑」，
      子代理推成只改文件可以跳過
    - repo 寫了、子代理沒拼起來（1 題）：`whisper-hallucination-detection`（decisions.md D25、D16 與 roadmap 都有）
  - 記憶內容已過時、repo 是新版的有 3 份（`roadmap-next-steps`、`pytest-setup` 的秒數、`short-segment-hallucination-fix` 的標註者），子代理答的是 repo 的新版
  - 三個子代理都回報：開場內容裡沒有 repo 的 CLAUDE.md，也沒有 MEMORY.md；CLAUDE.md 是自己讀檔讀到的。
    這跟 CLAUDE.md「自動任務」寫的「子代理載入的是 session 開場時的 CLAUDE.md」不一致〔實測〕依據：三個 Explore 型子代理的自述，
    沒有用其他型別的子代理對照
  - 汙染風險：第 1、3 組 grep 時命中 `scripts/prompts/memory-probe.md`（只有題目）與今晚資料夾的 plan／progress（當時還沒有答案），都說沒開啟。
    下次把題目檔放在子代理讀不到的地方再派〔建議〕
  - 記憶資料夾沒刪，給 Harrison 決定；要補進 repo 的是上面 repo 沒寫的 7 題（列進 report）
- 01:08 第 6 項（轉 FLAC 後盲聽包路徑壞掉）〔實測〕。範圍：本 session 對話紀錄
  （`999a57ae-16ea-442f-ae58-af5902037234.jsonl`，2026-10-13 23:05–10-14 00:31）、上一場對話紀錄（2fbd7020，B3 那段 04:13–04:19）、
  `scripts/migrate_audio_to_flac.py`、上一場 `plan.md` B3；現況用 scratchpad 腳本掃 `data/logs/review/` 與 `experiments/results/` 的 JSON／HTML 裡的 `.wav` 路徑
  - 轉檔腳本的設計假設「音檔路徑只存在資料庫」：docstring 寫「Convert the wav files referenced by history jobs to FLAC, then point the DB at them」，
    只改 `jobs.audio_path` 與 `segments` 的 `legacy_audio_path`，wav 搬進備份資料夾。審核母體、盲聽包這類 JSON 是產生當下從資料庫抄出的路徑快照，不會跟著改
  - 兩次轉檔查的範圍都是「讀音訊的程式」，不是「存了路徑的檔案」：
    - 上一場 B3（10-13 04:13–04:19）grep 的是 `src`、`scripts` 的讀檔函式與 MIME，計畫 B3 也寫「所有讀音訊的地方（審核佇列、重跑腳本、檢視器、`enforce_audio_budget()`）都要能讀 `.flac`」
    - 本 session 舊分段轉檔（10-13 23:47–23:49）只 grep `*.py`（`legacy_audio_path|seg_\d|audio_file`）；轉完的驗證只查資料庫引用（1802 段指向 FLAC、0 缺檔、抽 60 段逐點比對），沒掃 `data/logs/review/`
  - 線索其實在：上一場 progress「早上要看」寫「B7 審核母體的 213 段舊音訊讀的就是這些檔，刪之前要先決定舊段音訊的去處」，
    本 session 23:05 讀過。23:28 主代理跟 Harrison 解釋成「這是附帶的資訊，不是重點」，把它讀成「這些檔有人用」，沒讀成「有檔案存著這些路徑」〔推測〕依據：該句回覆原文與之後的轉檔步驟
  - 10-14 00:29 讀上一場 progress 才發現盲聽包 11 段指向已搬走的 wav，修了盲聽包（11 段）與母體檔（213 段）。當時同一個 grep 也列出其他檔，沒有處理
  - 現況（01:08 掃描）：路徑還指向 `.wav`、wav 已不在、同名 `.flac` 在的：
    - `data/logs/review/candidates_20260903_015905.json`：101 個路徑（整段 job 音訊，B3 轉檔後壞的）。`build_review_queue.py` 預設取檔名排序最後一份（現在是 `candidates_pool_2026-10-13.json`），不會自動讀到它
    - `data/logs/review/queue.html`：11 個，是 10-13 05:30 產生的舊頁面；`--serve` 每次都會重新產生，照 progress 的指令跑不受影響
    - `experiments/results/` 9 個 2026-07～09 的實驗結果檔，共 639 個；另 `experiment_comma_params.json` 2 個只有檔名（`seg_000.wav`）、對不到位置
    - wav 備份資料夾 10-14 00:29 已由 Harrison 刪除，這些路徑只能改副檔名接回 FLAC
  - 相關規則：nightly skill 收工自檢的「改了一個東西，用到它的其他結果有沒有跟著重跑」最接近，但寫的是「結果重跑」、位置在收工，
    轉檔是在互動中做的。CLAUDE.md 與 D26 沒有「搬動或改名檔案前，先找出所有存著這個路徑的檔案」這類規則
  - 〔建議〕（不改檔，列進 report）：轉檔或搬檔前，先在 `data/logs/`、`experiments/results/` 全文搜尋舊路徑，列出命中的檔案再決定要不要一起改；
    `migrate_audio_to_flac.py` 的 docstring 寫明它只改資料庫。剩下 101＋639 個舊路徑要不要改，給 Harrison 決定
- 01:10 收工。停止條件：清單做完（第 1–6 項都有紀錄）。用量 59%（01:08 get_usage），沒到 05:00。心跳 `d12a31c8` 已刪。
  report 寫好後照 skill 自檢一輪：數字對過 progress（37／28／8／1／0、12→4、101＋639）；改了一處「compact 後 31 秒」的錯誤寫法（31 秒是讀完 progress 到寫出 report，compact 到寫出約 1.5 分鐘）
