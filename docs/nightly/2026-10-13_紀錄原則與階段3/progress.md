# 進度：2026-10-13 夜間任務

計畫見同資料夾 `plan.md`。每做完一項 append 一段；時間用指令產生。

- 心跳 cron id：`5bf03dea`（`7,37 * * * *`，session 限定）
- 防睡眠：`request_keep_awake(session_idle)`，session 閒置約 5 分鐘後失效；碰到用量上限停住時電腦可能睡著，心跳就接不回來

## 早上要看

（夜間判斷不了、用保守做法處理的項目寫這裡）

## 紀錄

- 04:04 開跑。起始 commit `fd90bb9`；tray 行程已不在（Harrison 關閉）；來源追溯 v3 已於開跑前定稿（`fd90bb9`）
- 04:11 A2 先於 A1：rule-sources.md 要放查證過的原文，所以先查。已加 `scripts/extract_user_messages.py`（`0b58d47`，語料 610 則 Harrison 訊息，留在 scratchpad 不進 repo）、`scripts/list_source_marks.py`（`c36cae9`，全部預設文件 80 行命中，含「使用者」指軟體使用者的誤中）、查證提示 `scripts/prompts/verify-source-tags.md`。派兩批 Haiku：第一批 22 題（標給 Harrison 的 17 條＋5 題對照：改日期、改歸屬、相反兩題、捏造一題），第二批 16 題（CLAUDE.md 沒標來源的工作規則 12 條＋對照：已知為真 2 題、捏造 2 題）；題序以固定種子洗牌（20261013／20261014），答案鍵留在 scratchpad
- 04:13 B1 完成：新增 `scripts/merge_history_db.py`（不覆寫既有 id、複製不搬移音檔並比對 sha256、每個併入的 job 寫一筆 `legacy_imports`（`orphan_c2d4_2026-08:<job_id>`）、寫入前用 SQLite backup API 備份主庫）。〔實測〕先在主庫複本試跑：jobs 155／segments 304／corpus_labels 64／asr_attempts 305 全數一致，`EXCEPT` 逐列比對 0 差異，重跑待合併 0 個。正式套用備份在 `data/logs/backup/history_before_merge_orphan_c2d4_2026-08_20261013_041258.sqlite3`，四表計數一致、integrity_check ok、foreign_key_check 0。主庫現為 950 個 job。孤兒資料夾與 `~/.codex/worktrees/c2d4/` 都沒動，刪不刪由 Harrison 決定（列入早上要看）
  - 發現：孤兒音檔有 45 個已是 FLAC（2026-08-05～08-06），之後 110 個是 wav，代表那個 worktree 的程式碼曾直接寫 FLAC。主庫因此第一次有 FLAC，讀取端（tray 重跑、benchmark、preannotate）都走 soundfile／librosa，可讀；檢視器 HTTP 的 MIME 留到 B3 驗
- 04:17 B2 完成：發現原 `import_legacy_logs.py` 把 session 的每一段和 transcripts 的每一行都各建成一個 job，但兩份描述同一批錄音：〔實測〕transcripts.jsonl 1391 行＝每次錄音一行（2026-06-17～08-12），session.jsonl 1802 行＝828 個 session 的分段，其中 825 個在最後一段後 10 秒內有對應的 transcripts 行；兩者與主庫既有 job 在 2 分鐘內都沒有重疊。照原設計會多出 1802 個重複 job，B5／B6 的統計會被灌水。改成 session 併入對應 job 的 segments（`HistoryStore.import_legacy_entry` 加 `segments` 參數；`analysis_entries` 優先讀 segment 層的 `legacy_audio_path`／`legacy_source_key`；`search_logs.py --legacy` 跳過已匯入的行），補一則測試。先在主庫複本試跑，重跑 0 筆；全部測試通過。正式匯入前備份 `data/logs/backup/history_before_legacy_import_20261013.sqlite3`。主庫現為 jobs 2344／segments 4219（新增 1394 個 job、1802 段），integrity ok
  - 37 個 session 資料夾只有 `session_meta.json`、沒有分段紀錄，沒匯入
- 04:19 B3 完成：〔實測〕FLAC 編碼約每秒音訊 0.3 ms（5.8 s→1.7 ms、23.5 s→7.1 ms、208 s→67 ms，各 5 次中位數），大小約 wav 的 0.47–0.54 → 直接寫 FLAC（`cb838fe`，空錄音仍寫 wav，補測試）。既有檔案用新腳本 `scripts/migrate_audio_to_flac.py` 轉：905 個 wav job → 888 個轉成 FLAC（每個都經 `flac_archive.convert_to_flac` 逐 sample 驗證）、17 個 0 frame 保留 wav；984 MB → 511 MB，22 秒。wav 搬到 `data/logs/wav_backup_2026-10-13/`（942 MiB，沒刪），轉檔前主庫備份 `data/logs/backup/history_before_flac_20261013_041843.sqlite3`。事後抽 28 個 FLAC 跟備份 wav 逐 sample 比對 0 不符；DB 指向的檔案 0 個不存在。瀏覽器（內建 Chromium）透過 `http.server` 載入 FLAC（Content-Type `audio/x-flac`）成功讀到時長，檢視器播放可用；`canPlayType("audio/x-flac")` 回空字串但實際能載入，所以不改 MIME
  - 沒轉：舊 `data/logs/sessions/*/seg_*.wav`（舊版逐段音檔，B2 匯入後由 segment metadata 指向），留待決定
- 04:23 A2 完成（Haiku 查證＋主代理複查）。〔實測〕範圍：第一批 22 題（17 條標給 Harrison 的＋5 題對照）、第二批 16 題（12 條沒標來源的工作規則＋4 題對照），語料為 Claude／Codex 對話紀錄中 Harrison 打的訊息。提示在 `scripts/prompts/verify-source-tags.md`
  - 對照題：第一批 5 題全部判為非一致、說明理由都對，但判定類別只有 3 題對（改日期的判成「找不到」、改歸屬的判成「超出原句」）；第二批 4 題有 3 題完全對，「日期只寫到日」這題（已知為真）判成「超出原句」，原因是 Harrison 回的「日期可」是在回答助手的提問，而語料不收助手訊息。結論：Haiku 抓得出「不一致」，但類別不可靠，**類別由主代理複查決定**；只看 Harrison 原話、看不到助手提問的題目，Haiku 一律偏向「超出原句」
  - 判定數：第一批 一致 3／超出 14／相反 3／找不到 2；第二批 一致 3／超出 4／歸屬或日期錯 4／相反 2／找不到 3。非一致的全部複查；一致的 6 題抽複查 2 題（第二批 15、16，原話與主張相符）
  - 複查發現語料漏洞：AskUserQuestion 的回答是 tool_result，原本的 `extract_user_messages.py` 不收，共漏 4 則（32462d3b:113、68605b8a:109、68605b8a:923、95c7b03e:166）。CLAUDE.md:281「不針對特定裝置」的原話就是其中 32462d3b:113（2026-09-19），Haiku 因此判「超出原句」。已改 extractor 一併收這類回答
  - 複查後要改的（A1／A4／A6 照這份改）：
    - 助手提出、Harrison 同意（改寫成「助手提議，Harrison YYYY-MM-DD 同意」並附同意那句）：收尾流程的具體工具（2026-06-19）、分支政策與 revert 規則（2026-06-20「claude.md 你的建議可行」）、CHANGELOG 格式、不編版本號與其理由（2026-10-12 那三項提案）、用「Harrison」稱呼與「使用者會被誤讀」的理由（2026-10-12 助手給 (a)(b) 兩案，Harrison 回「可以叫我 Harrison」）、對外文件判準（已標〔推測〕，補上同意出處）、README 那列職責（2026-10-12「修改的提案沒什麼問題」）
    - Harrison 自己提的：每階段 commit（2026-06-16）、單一事實來源（2026-08-02 用這個詞）、記錄寫法原則（2026-06-28，原文幾乎就是現行條文）、原文寫在標記旁（2026-10-13）、不針對特定裝置（2026-09-19）
    - 範圍或語氣要修：TODO:47-49 拿掉了「多模態」的限定；TODO:88-89 拿掉了「說不定」「但我忘記了」；TODO:73-75 拿掉了「有可能會」「到時候啦」；TODO:81-83 的「情境 3、5、7」不是原話；TODO:76-78 的「主方法」「強制對齊為輔」不是原話；TODO:68-69 三來源的名單是助手補的；roadmap:47 外參原話只是那次修正，沒說是全域個人規則
    - CLAUDE.md:60：決定（記憶搬進 repo）有原話（2026-10-12 15:20 那則），理由「找得到、git 版控」出自全域 `~/.claude/CLAUDE.md` 的個人偏好，原話在本專案語料找不到，標〔文件〕指全域檔
    - TODO:44「先列清單給他確認再改」：已被 2026-10-13「檔案都你直接改，有問題我再改」取代
    - 長時間 GPU 任務不配短週期排程（CLAUDE.md 注意事項）：不是 Harrison 的決定，是事故經驗，來源未考；Harrison 自己常設 15–30 分鐘心跳，這條只限 GPU 長任務、用 git log 判斷進度的情境
- 04:26 A1 完成（`a04b76b`）：`docs/rule-sources.md` 依 CLAUDE.md 各節列規則、標記與原話；CLAUDE.md 各節開頭指向它，節內舊格式的「（Harrison 日期）」移除（正本在 rule-sources）。〔實測〕54 段引文用腳本逐字比對語料，0 段找不到。另把 extractor 漏收 AskUserQuestion 的修正 commit 為 `49851b4`
- 04:32 A3 完成（`891544e`）：`docs/decisions.md` D1–D26。D26 是新增的 FLAC 決策；繁中轉換段併進 D6；D12 改寫成「06-29 那輪告一段落」；D15 標籤改成 Claude 判讀、Harrison 未複核；D23 VID/PID 改標為助手延伸。〔實測〕44 段長度 ≥10 的引號內文字逐字比對語料，Harrison 原話全部找到（找不到的 10 段都是非引文的術語或釋義）。為守「不含逐字稿」，原 CLAUDE.md 裡引用的幻覺輸出文字與測試音檔裡的專名改成一般描述
- 04:35 A4 完成：CLAUDE.md「已確立的設計決策」改成指向 decisions.md 的摘要、收尾加第 8 步（查本階段所有標籤）、新增「自動任務」節；rule-sources.md 補「自動任務」節與第 8 步、decisions 正本兩條（引文皆對過語料，同一段原話已在「來源追溯」的就只指過去）
- 04:36 A5 完成：`tests/data/short_segment_cases.json` provenance 的 labeling 改成「Claude 2026-09-01 夜間任務逐筆判讀、Harrison 未複核」，補 selection（全收 <3s、2026-10-12 看過無敏感資料、Harrison 決定保留）；同一錯誤在 extractor／測試 docstring、CHANGELOG:164、roadmap:345 一併更正。pytest 全過
