# 進度：2026-10-13 夜間任務

計畫見同資料夾 `plan.md`。每做完一項 append 一段；時間用指令產生。

- 心跳 cron id：`5bf03dea`（`7,37 * * * *`，session 限定）
- 防睡眠：`request_keep_awake(session_idle)`，session 閒置約 5 分鐘後失效；碰到用量上限停住時電腦可能睡著，心跳就接不回來

## 早上要看

（夜間判斷不了、用保守做法處理的項目寫這裡）

要刪的東西（都沒刪，等 Harrison 決定）：
- 記憶資料夾 36 份：去處清單在 `docs/worklog-2026-10-record-principles.md`「段 4 前的去處核對」，只做到關鍵字層級的核對（A8）
- `data/logs/orphan_c2d4_2026-08/` 與 `~/.codex/worktrees/c2d4/`：155 個 job 已併入主庫並逐列比對（B1）
- `data/logs/wav_backup_2026-10-13/`（942 MiB）：轉成 FLAC 前的 wav，抽 28 個逐 sample 比對 0 不符（B3）
- 舊 `data/logs/sessions/*/seg_*.wav`：沒轉 FLAC。B7 審核母體的 213 段舊音訊讀的就是這些檔，刪之前要先決定舊段音訊的去處

要 Harrison 動手的：
- B8 D 線情境 3、5、7：要真的對麥克風說話，夜裡跑不了（05:10 那條）
- B7 盲聽包 24 段（可用／有錯／無法判斷各 8，順序打亂、不附結論）：
  `uv run python scripts/build_review_queue.py --input data/logs/review/candidates_listen_2026-10-13.json --serve`。
  答案鍵在 `data/logs/review/ai_review_2026-10-13/listen_key.json`，聽完再對；這是估 AI 主裁漏抓率的唯一來源

夜間的保守判斷（可能要改）：
- B7 陽性對照改成「三來源裡有詞表回吐或同字連續 6 次以上」，原設計（已捨棄段的 production 文字）不成立，理由見 B7 計分那條
- B7 覆核有 1 題（不到 1 秒、只有英文的輸出）主代理傾向判無法判斷，1 題長段沒有定論；都照兩個裁判的合併結果計分，沒改
- A7 沒補：D14「早期實測」、D16、D17、D20 只有 commit 指向沒有腳本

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
- 04:45 A6 完成（`d643f4f` roadmap、`cf5913f` TODO、`0630db8` 規格文件、`cc0b903` 其他）：roadmap／TODO 舊標籤換新、A2 複查要改的範圍與語氣全部照改；E 線與 D14 重複的只留指向；D 線標為 deferred；離群偵測以〔建議〕放進 roadmap E 線；規格文件的人工 gold／人工標註改成 AI 主裁、人耳抽樣；night-plan 兩份加歷史快照註記。〔實測〕TODO 6 段、roadmap 4 段新引文逐字比對語料全部找到
- 04:51 B4 完成（`3a5d0da`）：CLI 每次錄音在 `history.sqlite3` 建一個 job（`metadata_json.entry_point = cli`），寫一段 segment（含 `transcribe_sec`，離群偵測與幻覺分析用得到），引擎丟例外就記 failed；音訊保留規則跟 tray 一樣看 `logging.mode`。不再寫 `transcripts.jsonl`：已全部匯入，繼續寫的話之後重跑匯入會多出重複 job。`scripts/test_audio_file.py` 不傳 history，測試音檔不進主庫。新增 5 則測試，全部測試通過。沒有實機錄音驗證（不出聲、tray 關閉中）
- 05:00 A7 完成：〔實測〕查證 `fd90bb9` 以來新增的來源標記。範圍：`scripts/list_source_marks.py --since fd90bb9` 162 筆標記，併成 147 個區塊（Harrison 標記 77、其他標籤 70），語料是對話紀錄裡 Harrison 的 625 則訊息。做法照 `scripts/prompts/verify-source-tags.md`：Haiku 子代理 5 批（H 3 批、O 2 批）、只給題目文字不開檔，混入對照題 11 題（H 6、O 5，答案在 scratchpad，代理看不到），題序用固定種子洗牌；主代理覆核全部非「一致／完整」與 20% 種子抽樣（種子 20261013）。
  - 對照題 10/11 抓到。漏的 1 題是把 TODO「第三方來源」的引文換成同區塊另一則 Harrison 原話，代理判一致——換成內容相近的真引文時，代理只比對了引文存在與否，沒有比對引文跟主張是否對應
  - 抽樣 15 題（H 9、O 6）主代理全部同意
  - H 類代理標了 31 條非一致，主代理採納 17 條並改文件；不採納的 14 條多是主張靠助手當時的提案成立，而語料只有 Harrison 的訊息（4 條改查助手原文確認：92f9fe31 第 1500 行附近的版本號提案、2f8d3777 第 283 行「例如 3s」、301df61b 的 ONNX 是第 2 項）
  - O 類代理標了 34 條缺附件，主代理採納 8 條（D5、D11 兩條、D13、D19 兩條、D26 的重現方法），其餘 26 條的腳本寫在同一條決策的「來源」欄，抽取區塊時沒帶到；7 條「非標記」判斷正確（抽取規則誤中）
  - 另外機械比對 H 區塊的 143 個引文片段與語料，不符 5 個：2 個是 `〔補註〕` 內含括號造成的比對誤差、1 個是 〔文件〕 引自全域 CLAUDE.md（逐字相符）、1 個是概念用語不是引文、1 個是本次修改時把轉述加了引號（已改）
  - 改的內容：rule-sources 截斷的引文補完整、「沿用」改「參考」、附理由那條的歸屬、nightly 資料夾那條、檔名那條（原話講的是檔名不是資料夾名）、記錄寫法原則的改動寫明逐字差異；TODO「雲端外送要同意」改標 〔推測〕（改寫前的 TODO 標的是助手推論）、「人耳不當必經關卡」轉述移出引號；roadmap「表點」補 07-31 04:01 原話、多來源比對改成助手的做法；decisions D2 指向過期的 TODO 項次改正、D6 詞表例子改指 `data/tw_dict.yaml`、D6 讀音理由改成隔天補充、D25「假陽性」改回原意（D22 的引用一起改）、D23 方向的猶豫保留、決策檔頭的標籤說明加反引號。新增 `experiments/measure_flac_encode.py`（D26 的量測，重跑 0.29–0.31 ms／秒音訊，與原數字一致）
  - 沒改：D14 的「早期實測」、D16、D17、D20 只有 commit 指向沒有腳本，屬於原則實行前的紀錄，留給之後補；O1-16（rule-sources「CHANGELOG 格式」標〔原則實行前來源遺失〕）主代理判為標籤合適
  - 方法上的問題（寫進報告「這場的問題」）：區塊抽取以 bullet 為單位，決策條目層級的「來源」欄不在題目裡，造成 O 類大量假缺附件；H 類的語料只有 Harrison 的訊息，「助手提議、Harrison 同意」型主張代理無法核對
- 05:02 A8 完成：記憶 36 份逐份核對去處，33 份在 repo 有對應、3 份不需要（清單寫在工作檔「段 4 前的去處核對」）；資料夾沒刪，列進「早上要看」。CHANGELOG 補 10-12、10-13 兩節（commit 時直接寫 hash，沒有 `(pending)`）
- 05:06 B5 完成：〔實測〕`scripts/scan_error_candidates.py --seed 20261013 --out data/logs/review/scan_2026-10-13.json`。全庫 4219 段（jobs 2344，含 B1 併入 155、B2 匯入 1394），候選 270（6.4%），對照組 67。最多的訊號：no-comma-long 135（130 只有它）、slow-transcription 84、short-audio-slow 53、processed-missing 35；empty-output、near-silent 0 命中
- 05:06 B6 完成：〔實測〕`experiments/outlier_detection.py`（預期寫在檔頭；結果 `experiments/results/outlier_detection_2026-10-13.json`）。7 個特徵（log 音訊長度、log 轉錄秒數、每秒字數、zlib 壓縮比、相異字比例、標點密度、英數字比例；DB 沒有 avg_logprob／no_speech_prob），robust z 標準化，各取前 5%（211 段）
  - isolation forest：候選 78/211（37%，全庫 6.4% 的 5.8 倍）、轉錄 >1.5s 61/84；kNN（k=10）：候選 85/211（40%，6.3 倍）、>1.5s 62/84。兩法重疊 127/211
  - 預期「大量落在既有訊號」部分成立：轉錄偏慢、短段偏慢（iso 52/53）、phrase-repeat（14/17）、rejected-segment（iso 12/12）抓得到；no-comma-long 幾乎抓不到（6/135），合理，沒逗號的長段在這些特徵上不特別
  - 沒被候選的離群段 iso 133、kNN 126，主要由標點密度高驅動（iso 93）。主代理在本機讀了實際輸出（不抄進 repo）：多數是 2–4 字的極短句；其中 11 段是 <1.5 秒音訊、輸出整句是英文（D15 已知漏抓的那一類），全庫這類共 19 段、掃描只標到 8 段，漏掉的 11 段兩法都抓到。其餘是中文填充詞與短句，看起來是真實語音
  - 結論只到「挑到什麼、跟誰重疊」：是不是錯誤交給 B7。D15 143 筆的交叉檢查沒做（那批是 asr_attempts，與 segments 對應要另寫），roadmap 已註明
- 05:10 B8 延到早上（沒做）：情境 3、5、7 要用真的 tray 按快捷鍵錄音。查過能不能不出聲地跑：`microphone.alert_sound` 可關，但不能改 `config.yaml` 既有值；用 `ASR_INPUT_HOME` 指到另一份設定與資料夾可以隔離設定和資料庫，但情境 3（連續 job FIFO）要有能辨識出文字的語音輸入，夜裡沒有人說話、也沒有虛擬音源，錄到的是靜音，只會觸發「沒錄到語音」的路徑，驗不到要驗的事。列進「早上要看」
- 05:22 B7 進行中：〔實測〕母體 `experiments/build_review_pool.py` → 525 段（候選 270、只被離群挑到 188、對照 67；舊段 213 段改用 `legacy_audio_path` 的分段 wav，長度與 DB 全部相符；音訊共 5276 秒，沒有段因缺音訊被丟）。三來源 `experiments/preannotate_review_queue.py`（smoke 6 段 53 秒、沒 OOM；全量約 11 分鐘）：候選平均分歧 1.69 vs 對照 0.08（normalized CER）。出題 `experiments/ai_review.py build`：170 題（候選 60、離群 40、對照 40、陽性對照 15、陰性對照 15，種子 20261013），兩個 Haiku 裁判各自打亂題序與 A/B/C
- 05:26 B7 裁判計分（`experiments/ai_review.py score`，結果 `data/logs/review/ai_review_2026-10-13/summary.json`）：〔實測〕兩裁判 170 題全答、無缺漏。Cohen's κ：production 判定 0.75、三來源合計 0.72。兩裁判不一致的判「無法判斷」後，production 判有錯：候選 12/60（20%）、只被離群挑到 2/40（5%）、對照 4/40（10%）；陽性對照 10/15 有錯（2 可用、3 無法判斷）、陰性對照 15/15 可用。各訊號（候選內、n 小）：phrase-repeat 4/4、dominant-char 3/3、short-audio-slow 5/9、slow-transcription 5/14、no-comma-long 3/30、truncated 0/6。各來源被判有錯的比例：production 16%、fw_pinned 21%、qwen 3%
  - 還沒做：主代理覆核（陽性對照沒抓到的 5 題、對照組判有錯的 4 題、離群判有錯的 2 題，加種子 20%）、盲聽包（`ai_review.py listen`）、報告
- 05:26 B7 主代理覆核（只看文字，跟裁判一樣不能聽；在本機讀，不抄進 repo）：
  - 陽性對照的設計有誤：`rejected-segment` 段在 DB 裡存的 production 文字是短而通順的字詞，幻覺在被捨棄的那次嘗試、不在存下的文字；`prompt-echo` 的 2 段是正常句子剛好含 hotword。所以 production 沒被判有錯的 5 題，主代理同意裁判（3 題無法判斷、2 題可用）。改用「三來源裡有詞表／編曲回吐或同字連續 6 次以上」當陽性對照：25 份文字，裁判 25/25 判有錯
  - 對照組判有錯的 4 題、離群判有錯的 2 題：主代理 6/6 同意，都是同音字錯誤（qwen 的版本通順、production 不通），既有訊號原理上抓不到這類錯
  - 種子 20% 抽樣 34 題：同意 32 題；1 題裁判判可用、主代理判無法判斷（<1 秒的英文短輸出，就是 B6 那一類，沒有音訊分不出來）；1 題長段判有錯，前 50 字看不出理由，未定
  - 盲聽包：`experiments/ai_review.py listen` → `data/logs/review/candidates_listen_2026-10-13.json`（不含陽性與陰性對照，依最終判定分層各抽最多 8 段，打亂順序，不帶裁判結論與訊號；對照答案在 `ai_review_2026-10-13/listen_key.json`）。開法：`uv run python scripts/build_review_queue.py --input data/logs/review/candidates_listen_2026-10-13.json --serve`
- 05:30 收工。停止條件：目標做完（A1–A8、B1–B7 完成，B8 延到早上），沒到 09:00 保底時間。心跳 `5bf03dea` 已刪。收尾做了：「早上要看」、`report.md`、roadmap E 線狀態、CHANGELOG。盲聽包用 `build_review_queue.py` 實際產生過一次：24 段的音檔都在（11 段是舊段 wav），開啟時要加 `--serve`（原本寫的指令漏了，已補）；這次產生會覆寫 `data/logs/review/queue.html`（可重新產生的頁面）。tray 維持關閉
