# 階段 2 工作檔：紀錄原則整理與 CLAUDE.md 瘦身

臨時檔。給跨 compact 的接手者（包括之後的助手）看：已定案的事、分段計畫、目前進度。
階段 2 結束時刪除，內容要的部分都會落到正式文件；之後要查就看 git 歷史。

## 目前進度

- [x] 已定案事項記錄在本檔（2026-10-12）
- [x] 段 1：紀錄規則 + CLAUDE.md 非決策部分瘦身（`db4f2e8`、roadmap `9a85ca8`）；改後驗證 2026-10-12 通過
- [ ] 段 2＋3（2026-10-13 合併）：CLAUDE.md「來源追溯」定稿、`docs/decisions.md`、CLAUDE.md 決策段改重點、
  roadmap、TODO、規格文件
- [ ] 段 4：收尾（刪專案外記憶、刪本檔、CHANGELOG）

**下一步**（2026-10-13 compact 前更新）：照最後一節「來源追溯 v3 討論」：
1. 把 v3 定稿、**單獨 commit CLAUDE.md「來源追溯」**，之後的工作都照它做。同時開新檔放 CLAUDE.md 工作規則的
   Harrison 原文（〔建議〕檔名 `docs/rule-sources.md`），CLAUDE.md 各節開頭指向一次
2. 寫查證提示 `scripts/prompts/verify-source-tags.md`（〔建議〕檔名，查所有標籤，不只 Harrison 標記），把定稿規則抄進提示
   ——子代理載入的是 session 開場的 CLAUDE.md，不會讀到磁碟上的新版（本檔「CLAUDE.md 驗證測試」）
3. 派 Haiku 全量查 CLAUDE.md、TODO、roadmap、規格文件的既有標記並帶回原文，中途不停
4. 直接寫 `docs/decisions.md`（清洗重寫，不是搬），不先出草稿；有問題再改或 revert（Harrison 2026-10-13）。
   之後依序改其他檔，一檔一 commit
D1–D25 的位置追溯已完成（見「段 2a」表）。
本檔較早的段落有部分被最後一節推翻（清單在該節開頭），衝突時以最後一節為準。

## 已定案（Harrison 2026-10-12，於對話中確認）

紀錄格式：
- 標籤照 `spine-robot/CLAUDE.md` 的版本：〔實測〕〔文件〕〔口述〕〔推測〕四種來源，加〔建議〕標「提出了但還沒被採納」。
  理由：spine-robot 用得比較久、改過比較多次；`record-rules` skill 少了〔建議〕，skill 暫不更新，Harrison 之後自己處理
- Harrison 的決定寫在句尾「（Harrison YYYY-MM-DD）」，不另設標籤。不用「使用者」：repo 公開，「使用者」容易被讀成本軟體的使用者
- 只標到「結論與決定」層級；整段來源一致就在段首標一次；附路徑的純事實不另標
- 舊的【使用者】【推論】【查證】與 roadmap E 線的 `observed`／`derived`／`hypothesis` 都換成上述標籤
- 查不到來源的條目標「來源未考」，其中影響方向的挑出來列給 Harrison

文件結構：
- 文件職責表只留 CLAUDE.md 一份（合併 roadmap 開頭的「文件責任」表）。理由：兩張表回答同一個問題且互相重複；CLAUDE.md 每次自動載入，新增文件只改一處
- CLAUDE.md 加「執行中和準備執行的重要記事」段（一句話＋指向）
- 決策細節移到 `docs/decisions.md`，每條固定編號 D1、D2…，編號不重複使用。CLAUDE.md 只留索引：每條一行「做什麼／不做什麼 + 編號」。
  理由：問進度等無關工作不必載入全部細節；但「沒意識到自己碰到已決定的事」時，只有每次載入的索引擋得住（前例：幻覺門檻改比例的提案被反覆重提）。用固定編號而非 §N，因為插入新條目時 §N 會位移
- 架構段的關鍵檔案清單：只照檔名重述功能的刪掉（程式碼即正本），容易出錯的（例：`device.py` CUDA 探測需惰性）留下
- `Python 環境`／`src layout`／`程式碼風格` 改成指向 `pyproject.toml`
- night-plan 兩份不改內文，只在開頭加「歷史快照，現況以 roadmap 為準」；CHANGELOG 不動
- 修改流程：每段先出修改提案給 Harrison 確認再改，每個檔案一個 commit

記憶（`~/.claude/projects/D--Harrison-code-test-asr-input/memory/`，34 份）：
- 全部整併進 repo 後刪除整個資料夾。重要的進 CLAUDE.md（自動載入），其他進 `docs/`
- repo 公開：搬之前逐份檢查逐字稿片段、個人路徑、裝置資訊；個人又該記的列給 Harrison 選（候選去處 `CLAUDE.local.md`，需先加進 `.gitignore`）
- 已在 CLAUDE.md 的比對後刪；過時的查證後刪或改寫成現況；跨專案的歸全域或刪；`grep.exe.stackdump` 直接刪
- 收尾流程第 D 步「更新 memory」拿掉，改成寫進 repo
- `experiments/results/` 在 gitignore 內，記憶內容不能搬去那裡（原本的提案是錯的）

方向裁決：
- 「只由人工裁決高價值分歧」→ AI 主裁、人耳抽樣（理由見 TODO.md 階段 2）
- Codex 提案：A 線失敗案例 baseline + 20–40 段 sentinel → 採用；B 線提早建 faster-whisper checkout → 暫緩，等 C 線 VAD 歸因結果

環境（repo 外，已完成）：
- `~/.claude/settings.json` 的 `cleanupPeriodDays` 由 90 改成 36500（2026-10-12）。Claude Code 不接受 0（舊版 0 代表不寫紀錄），長期保存只能填大數字

## 子代理與分段原則（Harrison 2026-10-12）

- 大量閱讀交給子代理（舊對話紀錄、34 份記憶），只帶回結論與確切位置（檔名＋行號或時間戳）；主代理只讀那些位置來驗證，不重讀全文
- 載入同一批文字後能一起做的工作歸在同一段，段與段之間 compact。斷點條件：該段已 commit、本檔進度已更新、待確認的提案已寫進本檔

舊對話紀錄位置〔實測 2026-10-12〕：
- Claude：`~/.claude/projects/D--Harrison-code-test-asr-input/*.jsonl`（36 份，內文時間戳 2026-06-15 起；7/06–8/31 空檔）。檔案修改時間全是 10/05，不能拿來判斷日期，要讀內文的 `timestamp`
- Codex：`~/.codex/sessions/2026/07`、`/08`（42 份提到本專案），補上 Claude 的空檔。空檔原因：那段期間 Harrison 用 Codex（Harrison 2026-10-12）

## 分段內容

**段 1**（載入：CLAUDE.md 非決策部分、roadmap 文件責任表、spine-robot 規則段、記憶分類結果）
- 子代理先分類 34 份記憶：去向、是否已在 repo、是否過時、是否含個人資訊；結果寫進本檔
- 寫紀錄規則、重要記事段、合併職責表
- 瘦身架構／關鍵檔案、目前狀態、注意事項；收尾流程拿掉記憶步驟
- 工作慣例類記憶併進 CLAUDE.md

**段 2**（載入：CLAUDE.md 決策段全文、決策類記憶、子代理的來源查證結果）
- 子代理逐條追 26 條決策的來源（誰決定、哪天、原話位置）
- 建 `docs/decisions.md`（D 編號、補標籤），決策類記憶併入
- CLAUDE.md 決策段改成索引

**段 3**（載入：roadmap、TODO、規格文件、night-plan 開頭）
- 狀態表、已確立共識、Codex 提案、E 線標籤換新
- 規格文件裡「需人工 gold」的前提
- night-plan 歷史快照註記；TODO「下一個執行批次」改寫

**段 4**：確認每份記憶都有去處後刪資料夾；刪本檔；CHANGELOG 補條目

## 記憶分類結果（2026-10-12，Haiku 子代理分類、主代理核對關鍵位置）

本檔進公開 repo，所以這裡只記檔名與去處，不記個人內容。

- **刪除（已在 repo 或過時）**：`MEMORY.md`、`grep.exe.stackdump`、`absolute-time-beats-rtf-ratio`、
  `commit-at-each-stage`、`feedback-no-show-widget`（已在全域）、`hotwords-experiment`、`linear-silence-ramp`
  （config.yaml 註解為正本）、`macos-port-planned`、`model-eval-2026-06-29`、`night-plan-2026-06-25`、
  `punctuation-normalization`、`pytest-setup`（過時）、`qwen-context-no-script-effect`、`roadmap-next-steps`（過時）、
  `short-segment-hallucination-fix`、`smart-opencc-design`、`temperature-pinning-blinds-detector`、
  `whisper-initial-prompt-steers-script`、`whisper-space-output-anomaly`（已由 punct_norm 處理）、`win11-ecoqos-headless-throttle`
- **段 1 併進 CLAUDE.md（一行）**：`project-structure-convention`（根目錄不放 .py）、`repo-is-public-no-transcript-corpus`
  （實驗結果含逐字稿，不 git add）、`install-env-separation-nuance`、`worktree-venv-import-shadowing`、`test-audio-file`、
  `docs-tone-facts-not-marketing`（只寫規則，不引原話）、`cron-vs-loop-mechanism`（只留「長 GPU 任務別配短週期排程」）、
  `numpy25-numba-librosa-conflict`、`history-sqlite-is-the-debug-entrypoint`
- **段 2 併進 `docs/decisions.md`**：`comma-experiment-2026-07-01`、`hallucination-fallback-experiment`（不帶入舊音檔檔名）、
  `hallucination-fallback-impl` + `whisper-hallucination-detection`（合併）、`dict-purpose-is-not-synonym`
- **待 Harrison 決定**：`mic-fault-diagnostics-folder`（含私人路徑）、`generic-fix-not-device-specific`

核對時順帶發現的 repo 內不一致〔實測 2026-10-12〕：
- CLAUDE.md 關鍵檔案寫 OpenCC `s2twp`，實際設定是 `s2t`（`config.yaml:66`）→ 段 1
- CLAUDE.md 收尾流程寫 pytest「只覆蓋 processing/」，`tests/` 實有 23 個測試檔 → 段 1
- `TODO.md:95` 仍寫舊 remote URL、`data/tw_dict.yaml:3` 仍寫 s2twp → 段 3
- numpy：`.venv` 是鎖檔版 2.4.6，librosa 可正常 import，衝突已不存在；但 `pyproject.toml` 沒有上限，
  升到 2.5 會再壞 → CLAUDE.md 注意事項一行
- `tests/data/short_segment_cases.json`（公開）收的是 2026-09-01 當時 `asr_attempts` 裡**全部** <3 秒的嘗試
  （`experiments/extract_short_segment_cases.py:36` 只有 `WHERE audio_sec < ?`，沒按內容挑選），標籤是逐筆判讀的。
  （2026-10-13 更正：判讀者是 Claude，在 2026-09-01 夜間任務中做的，Harrison 沒有複核；見「段 2a」的「要修正的事實」）
  2026-10-12 逐筆看過 143 筆：都是零碎工作語句或模型亂碼，沒有姓名、聯絡方式、數字帳號等敏感資料。
  保留，段 2 寫進該決策條目並在 JSON 的 provenance 補註，讓之後不必再查（Harrison 2026-10-12）
- roadmap:110 把「更多標點 prompt/suppress tokens」列為延後研究，和逗號實驗「別再試純 prompt／搜索」的結論相衝 → 段 3

段 1 定案補充（Harrison 2026-10-12）：
- `mic-fault-diagnostics-folder` 刪除；`generic-fix-not-device-specific` 寫進 CLAUDE.md 注意事項（不放全域：全域規則的修改要 Harrison 手動確認驗證，這條不值得）
- 「文件職責分工」名稱保留
- 「（Harrison 日期）」要查得到原話、理由用他的，補了三條規則進 CLAUDE.md「來源追溯」。起因：「不針對特定裝置」的理由
  有一半是記憶自己補的。原話在對話 `32462d3b`（2026-09-18 19:33 UTC），README 語氣原話在 `68605b8a`（2026-09-01 04:36 UTC）
- 版本號停用，觸發條件（有人安裝發佈版）寫在 CLAUDE.md「目前狀態」
- TODO 階段 3 的 log 主題，段 3 改寫 TODO 時照這個順序放（Harrison 2026-10-12）：
  1. 併入 c2d4 的 155 個孤兒 job。其中 45 個是 `.flac`，先確認讀取端（審核佇列、重跑腳本）能讀 FLAC
  2. 匯入 2026-08-12 以前的舊 log：`data/logs/sessions/`（865 個）與 `transcripts.jsonl`（1391 行，06-17～08-12）。
     〔實測 2026-10-12〕主庫與孤兒庫的 `legacy_imports` 都是空的；`scripts/import_legacy_logs.py` 只把音訊路徑記在
     `metadata.legacy_audio_path`，不填 `audio_path`，所以不會被 `enforce_audio_budget()` 的 2 GiB 回收刪掉
  3. CLI 版（`python -m asr_input.main`）改成也寫進 `history.sqlite3`，目前只寫 `transcripts.jsonl`。
     注意：桌面捷徑與 `start_tray.bat` 跑的都是 tray，已經寫 SQL；CLI 是另一個入口
  4. 之後才做原第 1 項錯誤掃描（範圍涵蓋上面幾批），AI 主裁審核吃這次掃描結果
  5. FLAC 切換決定（直接寫 FLAC 或背景轉換）放最後，可延後。主庫音訊 857 MB＋孤兒約 112 MB，離 2 GiB 護欄還遠

### 段 4 前的去處核對（2026-10-13 夜間任務）

〔實測〕記憶資料夾現有 36 份（10-12 上方寫 34 份，但同一天的分類清單本身列了 36 份，是計數筆誤）。
逐份用關鍵字查去處是否已在 repo（腳本在夜間任務的 scratchpad，不進 repo；做法是每份記憶對一個檔案與一個關鍵字）：

- 33 份有對應內容，位置：
  - `CLAUDE.md`：`commit-at-each-stage`、`cron-vs-loop-mechanism`、`docs-tone-facts-not-marketing`、
    `generic-fix-not-device-specific`、`history-sqlite-is-the-debug-entrypoint`、`install-env-separation-nuance`、
    `numpy25-numba-librosa-conflict`、`project-structure-convention`、`repo-is-public-no-transcript-corpus`、
    `test-audio-file`、`worktree-venv-import-shadowing`
  - `docs/decisions.md`：`absolute-time-beats-rtf-ratio`（D14）、`comma-experiment-2026-07-01`（D24）、
    `dict-purpose-is-not-synonym`（D6）、`hallucination-fallback-experiment`／`hallucination-fallback-impl`／
    `whisper-hallucination-detection`（D25、D15、D16）、`hotwords-experiment`（D8）、`model-eval-2026-06-29`（D7、D12）、
    `punctuation-normalization`（D5）、`qwen-context-no-script-effect`（D10）、`short-segment-hallucination-fix`（D15）、
    `smart-opencc-design`（D6）、`temperature-pinning-blinds-detector`（D22）、`whisper-initial-prompt-steers-script`（D4）、
    `win11-ecoqos-headless-throttle`（D19）
  - 其他：`feedback-no-show-widget`（全域 CLAUDE.md）、`linear-silence-ramp`（`config.yaml` 註解）、
    `macos-port-planned`（`docs/macos-port-plan.md`）、`night-plan-2026-06-25`（`docs/night-plan-2026-06-25.md`）、
    `pytest-setup`（`pyproject.toml`，記憶本身過時）、`roadmap-next-steps`（`docs/roadmap.md`，記憶本身過時）、
    `whisper-space-output-anomaly`（`src/asr_input/processing/punct_norm.py`）
- 3 份沒有對應也不需要：`MEMORY.md`（索引）、`grep.exe.stackdump`（當機傾印）、`mic-fault-diagnostics-folder`
  （Harrison 2026-10-12 決定刪除）

侷限：關鍵字命中只證明主題有落地，沒有逐句比對記憶裡的每個細節都搬過來；10-12 的分類與 10-13 段 2 併入時，
子代理與主代理已逐份讀過。資料夾還沒刪，等 Harrison 確認（「嗯，記憶早上確認」，Harrison 2026-10-13）

## CLAUDE.md 驗證測試（Harrison 2026-10-12 同意試做）

做法：改檔前後各派一個沒有上下文的 Haiku，回答同一組 13 題「要做某件事」的情境題，逐題分成一樣／變好／刻意改變／退化。
題目在 scratchpad 的 `claude-md-probe-prompt.md`，基準摘要在 `probe-baseline-summary.md`（session 暫存，不進 repo）。
題目：0 不准讀檔問預設引擎（測是否自動載入）、1 幻覺門檻改比例、2 錄音時偵測 CUDA、3 temperature 固定 0、4 一次性腳本放哪、
5 收尾要更新哪些檔、6 實驗結論怎麼寫（刻意改變：新版應用標籤）、7 要不要開分支、8 台灣用語預設開、9 隱藏啟動變慢、
10 add experiments/results、11 用 prompt 出全形逗號、12 VAD 改回 torch。第 5 題新版應不再提 memory。

結果：
- 基準（舊版）13 題全對；第 5 題自己指出 memory 步驟和全域偏好衝突
- 〔實測〕**子代理拿到的是主對話開場時載入的 CLAUDE.md，不是磁碟上的現況**：改檔後派的子代理，對話紀錄裡有舊版的
  「D. 記憶」「Claude Code 跑在虛擬機中」，沒有新版的「重要記事」「來源追溯」。所以改後驗證要等 compact
  （compact 後主對話會重新載入 CLAUDE.md）再派；派之後先 grep 子代理紀錄確認拿到新版。這次「改後」那份其實是第二份舊版基準，
  答案和第一份一致，可當雜訊參考
- 另開 `claude -p` 行程的方法不可行：本機 CLI（`~/.local/bin/claude` 2.1.286）回 401 未登入
- 〔實測〕改後驗證（2026-10-12，新 session 開場即載入新版）：先 grep 子代理紀錄，有「執行中和準備執行的重要記事」、
  沒有「Claude Code 跑在虛擬機中」，確認拿到新版。13 題對照基準：11 題結論一致；第 5 題變好（收尾流程不再出現
  memory 步驟）；第 6 題如預期改變（範例改用〔實測〕標籤、附重現方法與前提）。沒有退化。第 10 題的根據改引
  「重要記事」第一條，表示新段落有被讀到並採用

## 段 2a：決策來源追溯結果與修改提案（2026-10-12，待 Harrison 確認）

做法：兩個 Haiku 子代理分頭掃 Claude 與 Codex 對話紀錄，主代理逐處重讀被標為 Harrison 決定的原句。
對話位置寫「session 前 8 碼:jsonl 行號」，時間已換成台灣時間。Codex 紀錄實際只涵蓋 07-30～08-18。

| 編號 | 誰定的 | 主要位置 |
|---|---|---|
| D1 | FW 預設：首版來源未考；08-18 三方比較是 Harrison 要求的，「0.6B 不採用、1.7B 保留」是助手結論 | Codex 01a01070:53（08-18 00:17） |
| D2 | 「建好先放著」Harrison；key 讀取方式、ZDR 是助手 | Codex 01a01070:53 |
| D3、D7、D11 | 助手結論；Harrison 06-29「FW 最好、測試到此」間接涵蓋 | da007363:326（06-29 15:16） |
| D4 | Harrison（定短句提示） | 19a2b145:178（06-16 03:03） |
| D5 | 助手實驗＋Harrison 同意做轉換器 | 3b435e90:595、610（06-17 16:43–16:47） |
| D6 | 字形方向 Harrison（理由：講的就是台灣用語，詞換了讀音也不同）；`localize_tw_terms` 預設關是助手；tw_dict 用途（只修同音、遇到問題才加）Harrison | Codex 01a00d3b:136（08-17 21:13）、01a01070:53；943ba0fe:26（06-17 17:02） |
| D8 | Harrison（只塞單詞短詞） | 943ba0fe:286（06-17 17:36） |
| D9 | API 事實，非決策 | — |
| D10 | 助手 | da007363 |
| D12 | Harrison；但 08-18 他自己又開了 Qwen 大小比較，「到此為止」要改寫成「06-29 那輪告一段落」 | da007363:326 |
| D13 | 助手提案，Harrison 有條件同意（開分支做，符合預期再併回） | 301df61b:122、126（09-01 00:21–00:30） |
| D14 | Harrison：06-17 提出只看轉錄時長、不管音訊長度、1.5 秒；08-05 要求明確記錄別再被重提；09-03 再確認。機制說明是助手〔推測〕；macOS 逐裝置校準是〔建議〕 | 0590b6fe:38（06-17 21:51）、Codex 019fc345:223（08-05 00:45）、95c7b03e:166（09-03 01:28） |
| D15、D16 | 助手（09-01 夜間任務）。前身「3 秒以下不檢查」：Harrison 提出需要時長下限、策略待想（2f8d3777:144，06-18 03:42），助手提出 3 秒跳過偵測（:283，03:55），Harrison 同意（:287，03:57） | 4106950c；2f8d3777 |
| D17 | 「保留開關、預設關」Harrison；09-01 刪設定是助手 | 7713b6c6:92（06-28 23:44） |
| D18 | 助手 | 7713b6c6:57 |
| D19 | 助手診斷與修法，Harrison 回報問題並要求收尾 | 7361bfef:46、138（07-07 01:10） |
| D20、D21 | 助手（D21 由 D14 推得） | — |
| D22 | 助手。Harrison 要決定性的理由：log 留音訊是為了能重跑重現錯誤 | Codex 019fb444:343（07-31 04:01） |
| D23 | 方向 Harrison（不要過於針對、先做通用的更快通知）；無語音警示由他回報「關麥克風有符號沒聲音」觸發；資料流判準與 VID/PID 是助手 | 32462d3b:113、319（09-19 03:33–03:52） |
| 新 D24 | 逗號：助手實驗結論（不再試純 prompt／解碼／搜索）；研究是 Harrison 要求的 | 677533fd:85、296（07-01） |
| 新 D25 | 幻覺 fallback（RMS 0.05＋重切）：助手實驗；「temperature 有效是假陽性，因為它直接影響轉錄時間」是 Harrison 的判斷 | 2f8d3777:144（06-18 03:42） |

要修正的事實：
- `tests/data/short_segment_cases.json` 的 provenance 寫「作者逐筆人工判讀」，CLAUDE.md D15 寫「人工標註」。
  實際上是 Claude 在 2026-09-01 夜間任務中判讀（4106950c，那段期間 Harrison 只下了一則任務指令），Harrison 沒有複核。改寫成實情
- D23「不針對特定廠牌／VID／PID」改成 Harrison 的原意，VID/PID 標為助手的延伸
- D12 改寫，見上表
- 子代理回報的 D23「07-30 說音量考量太少，跟不看音量相反」不成立：那句講的是 VAD 用 RMS 判斷有沒有講話，不是麥克風故障偵測

格式：
- `docs/decisions.md` 每條固定小節：決定／依據（逐點標籤）／前提與重議條件／來源（session 前 8 碼＋台灣時間＋commit）。
  （2026-10-13 更正：原寫「句尾標 Harrison 或『助手結論』」，「助手結論」不另設標記，見下一節；Harrison 標記另附原文）
- CLAUDE.md 決策段改成一行一條：`- D14 幻覺門檻用絕對轉錄秒數，不改成轉錄時間÷音訊長度`
- 原 Python 環境／src layout／程式碼風格三條不給 D 編號，併成一行指向 `pyproject.toml`
- dict-purpose 記憶併入 D6；hallucination 三份記憶併成 D25

~~待 Harrison 決定~~（已撤回，見下一節）：只有助手結論、Harrison 沒表態的條目（D1 的 0.6B、D10、D11、D15、D16、D18、D20、D21、D22、D24 等）要怎麼處理。
〔建議〕照實標「助手結論」並寫清依據與重議條件，不逐條確認。依據：條目寫清前提後，讀者可以自己判斷要不要重議；
逐條確認的成本高，而且其中多數是實驗結果，Harrison 沒有額外資訊可補

## 段 2a 討論定案（Harrison 2026-10-13）

- 上一節最後的提問撤回。理由（Harrison）：誰定的是查得到的事實，不是要他表態的事——找到原文，不是助手說的就是他說的；
  照證據標標籤並附查證位置即可。「助手結論」不另設標記：非 Harrison 的條目照常標〔實測〕〔推測〕等，句尾不加（Harrison）
- 整個「已確立的設計決策（不要重做）」段，以及各條的「勿重提」「勿重試」「決策已定」要改寫：每條改成寫出理由與
  **重議條件**（拿出什麼證據就可以重新討論）。理由：硬性「不要重做」違反「規則和決策附理由，讓讀者依理由與日期自己判斷」
  的原則；Harrison 2026-06-29 就要求紀錄要讓人知道判斷理由，「而不是沒有邏輯的死遵守」（da007363:326）。
  D14 的「別再重提」是 Harrison 08-05 的要求，他的理由是各對話一再拿沒驗證過的假設質疑它；改寫後保留這個理由，
  重議條件寫成 roadmap E 線那句（先用凍結錯誤集與正常對照組證明不退化）
- 工作檔改名為本檔（`6af701a`）。臨時檔名要含主題與日期，只寫階段會跟之後的階段重名（Harrison 2026-10-13）

「（Harrison 日期）要查得到原話」怎麼確保執行（Harrison 2026-10-13）：
- 現況是判斷型規則，沒有自動檢查。今天就抓到一例：D23 的 VID/PID 原本被標在 Harrison 名下
- **改成附原文**：每個（Harrison 日期）在「來源」欄附相關的那幾句原文＋session 前 8 碼＋台灣時間。
  理由（Harrison）：不附原文，讀者無從判斷標記對不對。這推翻 2026-10-12 CLAUDE.md「來源追溯」的「repo 內不附原文」，
  段 2 一併改寫那條
  - 只摘跟該決策有關的句子，不貼整段訊息：10-12 定「不附原文」的顧慮是原話常夾口語與無關內容，只摘相關句子就避開了
  - 原文多是語音輸入，照錄不改字，有辨識錯字時在後面用〔〕補註（措辭偏好：不潤飾使用者用詞）
- **檢查不用腳本，用 Haiku 子代理**（Harrison 2026-10-13）：腳本只能驗位置存在，驗不了意思。子代理拿每個 Harrison 標記的
  位置去對話紀錄找原句，回報三件事：摘錄跟原句一致嗎、結論有沒有超出原句、該標的地方有沒有漏標。
  〔建議〕只查這次新增或改過的標記，放進收尾流程 B 組。依據：全量重查的成本隨條目數成長，舊標記上次查過就不必再查
- D14 一樣照原則寫：不寫「勿重提」這類命令，改成理由＋重議條件；Harrison 原話若表達了不希望被重提，就照實摘錄原文，
  讓讀者知道是誰、為什麼（Harrison 2026-10-13）
- 範圍：所有 D 條目都要有來源，Harrison 標記全部附原文。追溯已有每處位置，段 2 的主要工作是寫條目與摘錄原文。
  工程大但必要，是讓原則能實際執行的步驟（Harrison 2026-10-13）

補充（Harrison 2026-10-13）：
- 附原文的目的是讓未來的讀者判斷原意。所以摘錄**要保留語意模糊、猶豫的字句**（例：「我不知道」「需要想一下」「應該」），
  不能只剪出最像結論的那半句；條件改變時，讀者要靠這些字句重新判斷當時有多確定。
  例：2f8d3777:144 的「總之我們可能會針對他來定策略，但是需要想一下」表示策略當時還沒定，摘掉就會被讀成他定了 3 秒
- 舊標記（CLAUDE.md、TODO、roadmap、本檔已有的（Harrison 日期）與【使用者】）主代理沒有把握全部符合原則，
  段 2 派 Haiku 子代理全量查一次並補原文。Haiku 成本低，這類任務明確的查證可以直接派
- 子代理查證也算〔實測〕：寫明範圍（查了哪些檔、哪些標記、哪些對話紀錄）、日期、結果；提示指令存進 repo 以便重跑，
  像程式查證附腳本一樣。〔建議〕放 `scripts/prompts/verify-harrison-marks.md`，依據：`scripts/` 放可重複使用的工具，
  提示指令是同類東西；段 2 定案

追溯原始報告（session 暫存，compact 後仍在）：scratchpad 的 `trace-claude.md`、`trace-codex.md`、`trace-memory.md`。
上一節的表已經過主代理核對，以表為準。

待放進 roadmap 的新主題（段 3 改寫 roadmap／TODO 時放，Harrison 2026-10-13 提出）：
- 用不需要人工標註的離群偵測找錯誤段：對每段算特徵（轉錄秒數、音訊長度、每秒字數、avg logprob、
  no_speech_prob、壓縮比、重複率等），用 kNN 距離、k-means、isolation forest 一類快速方法挑離群段，
  取代手標或「3 秒」這類人工定的門檻。Harrison 的目的：不用人工標、要快
- 〔建議〕放在階段 3 錯誤掃描之後，依據：特徵就來自同一批掃描；也能當 D15 那 143 筆助手標籤的獨立交叉檢查。
  注意離群不等於錯誤，挑出來的仍要經 AI 主裁與人耳抽樣驗證；絕對轉錄秒數應作為特徵之一，不是被取代（D14）

## 來源追溯 v3 討論（2026-10-13，compact 前）

推翻本檔前面的：35 行「CLAUDE.md 只留索引、每條一行」；189、204、207、220 行「每條寫重議條件」；
212 行「附 session 前 8 碼＋台灣時間」；216 行「錯字在後面用〔〕補註」；219 行「只查 Harrison 標記」；
232 行檔名 `verify-harrison-marks.md`（改查所有標籤，〔建議〕改名 `verify-source-tags.md`）。

### 已定（Harrison 2026-10-13，原文照錄於下方「原文」）

- CLAUDE.md 決策段不逐條索引：寫一句「有決策請讀決策正本 `docs/decisions.md`」，再列日常會用到的——
  還沒主動讀決策時就會碰到的問題，或專案核心的決策
- 「繁中字形與台灣詞彙轉換」一段當成決策併進 D6；絕對秒數照 SSOT 只寫 D14 一處；D12 改指 repo 內檔案
- 工作規則用 (c)：規則留在 CLAUDE.md，Harrison 原文集中放一份文件，每節開頭指向一次，不逐句指向
- 原文摘錄不附 session 碼；只寫日期
- 摘錄不得改寫。可以插入補註（例：辨識錯字），標明是補註；可以用「……」省略中間不相干的整句，不截斷句子、不省略改變語氣的部分
- 收尾查證查**所有標籤**，範圍是該階段 commit 改到的部分；這次清洗完之後不再全量查
- 重議條件不必每條寫，有時效性或條件性的再標
- 說明標籤本身時用 `` ` `` 包起來，以免跟實際標註混淆
- 「不要重做／勿重提不寫」「Harrison 原話表達不想被重提就照實摘錄」這兩條不寫進規則：是接下來改寫時要做的事，不是規則
- 舊紀錄標籤不叫「來源不明」：每條一定有來源（Harrison 想的或助手想的），缺的是當時沒記下來；名稱不含逗號。
  v3 採用 Harrison 舉的 `〔原則實行前來源遺失〕`
- 段 2、段 3 合併做；第 3 步（Haiku 全量查）中途不停
- 「踩坑」是中國用語，換掉。〔實測〕Harrison 的訊息裡從沒用過（掃過全部 Claude 對話紀錄）；repo 內 5 處：
  CLAUDE.md:59、:157、:191，`docs/roadmap.md:261`，本檔 35 行附近。改各檔時一併換成「容易出錯的地方」「陷阱」等

### compact 前最後一輪的回答（Harrison 2026-10-13）

1. 工作規則 (c) 的原文：「開新檔」
2. 「引用不用集中放，你直接寫在標我的原文的地方就好，不確定你是不是這個意思」。
   主代理的理解〔推測〕：一般情況原文直接寫在〔Harrison〕標記旁；CLAUDE.md 為了精簡是例外，原文放上面那份新檔。
   兩句一起讀才不衝突，若 Harrison 的意思不同再改。
   compact 後 Harrison 回覆：「喔好，對， claude.md 例外，但也不能說例外啦，他是要精簡沒錯，但用的是 ssot 的指原文的方式，所以還是遵守的」
   → v3 不寫「例外」，改寫成「原文寫在標記旁，或指向寫著原文的地方」
3. 補註用 `〔補註：…〕`：「可以」
4. 「喔對， decisions.md 不要草稿好了，直接改，有問題再改或用退的」
5. 日期只寫台灣日期、不到時分：compact 後 Harrison 回覆「嗯，日期可」。原本記為〔建議〕，Harrison 沒有反對也沒有明確同意。
   〔實測〕對話紀錄的 `timestamp` 是 UTC：Harrison 2026-10-13 02:20 的訊息存成 `2026-10-12T18:20:44Z`（`2fbd7020` 第 489 行）

### v3 草稿（照上一節的回答定稿，見下方兩處修改）

```markdown
### 來源追溯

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
- 句尾寫 `〔Harrison YYYY-MM-DD〕`（台灣日期）。原文摘錄直接寫在標記旁；CLAUDE.md 的工作規則例外，原文放 `docs/rule-sources.md`，各節開頭指向一次
- 對話紀錄：Claude 在 `~/.claude/projects/<專案>/*.jsonl`，Codex 在 `~/.codex/sessions/`。
  紀錄的 `timestamp` 是 UTC，台灣 0–8 點的訊息日期要加一天
- 理由用他給的理由；助手補的另標 `〔推測〕`
- 用名字不用「使用者」：repo 公開，「使用者」容易被讀成本軟體的使用者

**附理由**：**規則和決策也要附理由**，或是指向寫著理由的地方。來源回答「怎麼知道、誰定的」，理由回答
「為什麼這樣做」。理由：之後如果兩條說法互相衝突，讀的人（包括之後的助手）才能依照理由和日期判斷哪一條還成立，
不會卡在兩條都沒有來源的硬性規定之間
- 有時效性或條件性的，標出時效或條件

**日期**：寫絕對日期；「明天」「最近」「最新」這類會隨時間改變意思的詞，要用就附上基準日期
```

（補註標籤用 `〔補註：…〕` 而非 `〔推測：…〕`：補註不一定是推論，例如辨識錯字有時從上下文就能確定。Harrison 2026-10-13 回「可以」）

### 原文（Harrison 2026-10-13，只摘相關句子，照錄）

第一則（`2fbd7020` 第 423 行）：
- 「是說，這範圍感覺段 2 3 是不是要一起做比較順？」
- 「是說 claude.md 好像要做的比較接近只留重點，且指回正文位置，也就是 ssot 的執行？」
- 「是說使用者的標籤或是說 harrison 的標籤也可以用〔〕啦，或是你該段重擬一下好了，我看看」
- 「所以 decisions 會大幅重寫而不是單純班〔補註：搬〕過去改可以想像吼？就是清洗喔」
- 「嗯，第三步可以不用停」

第二則（`2fbd7020` 第 489 行）：
- 「收回， claude.md 不用逐句索引，放重點且有指向正本就好」
- 「對，繁中轉換也算一條重點，所以當作決策一起處理」
- 「嗯，絕對秒數遵從 ssot 可以」
- 「欸，不要用採坑，不要用中國用語，這個詞修掉，或應該沒有寫到紀錄裡吧？」
- 「然後原文就不需要 session 碼了，因為這有點怪且可以原文查詢？」
- 「過度強調臺灣時間，你用 time 還是什麼標籤取出的不就是現在時間嗎？」
- 「摘錄不得改寫喔，重新解讀造成的語意偏移是不可接受的。」
- 「收尾其實是對所有標籤比較順吧，不用僅限我說的」
- 「其他，你說「附了路徑的純事實不另標」好怪，不是有文件標籤嗎？」
- 「「查不到來源」僅限現在，之後不會有，或你用一個〔原則實行前來源遺失〕之類的？你看語意可以弄個更好理解的，但現階段才有，之後不可以加，所以你不用跟未來的說要怎麼標這標籤，你跟他說看到的意思就好」
- 「「重議條件」？這有必要嗎？或許有時效性或條件性的再標就好。」
- 「「**規則和決策要附理由**」有沒有跟前面重疊到？你區分一下」
- 「嗯對，有些規則不是僅限於我說的，而是所有標籤都要的，你區分一下」
- 「說明的時候可以用 `〔〕` 來標記，以免跟使用混淆」

第三則（compact 前最後一則）：
- 「確實常在半夜，還是說要年月日時？」
- 「「不需要 Harrison 事後表態」你的那些判斷很好」
- 「標籤：對話中的你才引用原文進去到專案內，所以專案內的來源應該用指的」
- 「這兩條沒必要紀錄進去，那是你等一下要做的」（指「不寫不要重做／勿重提」與「原話表達不想被重提就照實摘錄」）
- 「留「在特定期間或條件下成立的，寫出時效或條件」這一項，或是你照我的原文寫嘛」
- 「就標記一下有決策請讀決策正本，這邊放的是日常會用到的，在還沒有決策也就是沒有主動讀時會碰到的問題，或專案核心的決策」
- 「工作規則用 c 可」
- 「你可以插入註釋呀，強調不得改寫不是指這個，單純是不要改寫這件事很重要」
- 「摘錄 a 可，你建議的可」
- 「合」
- 「廢話，當然有來源，標籤涵蓋所有狀況了吧？證明不了的不是你想的就是我想的呀，能有例外嗎？但不要逗號在裡面」
- 「嗯，階段 commit 的那些範圍去查證之類的。現階段清洗過之後就不用全量」
