# ASR Input — 執行入口

專案主路線、狀態、依賴與待決策的單一事實來源是
[`docs/roadmap.md`](docs/roadmap.md)。本檔不另存一份完整 backlog，避免計畫分叉。
來源標記照 CLAUDE.md「來源追溯」。2026-10-13 改寫：原本的【使用者】【推論】【查證】換成新標記，
Harrison 的決定附原話。

## 階段 2：紀錄原則整理

進行中。已定案事項、分段計畫與進度見 [`docs/worklog-2026-10-record-principles.md`](docs/worklog-2026-10-record-principles.md)；
2026-10-13 夜間任務做的部分見 [`docs/nightly/2026-10-13_紀錄原則與階段3/`](docs/nightly/2026-10-13_紀錄原則與階段3/)。

- 剩下段 4：確認每份記憶都有去處後刪記憶資料夾、刪工作檔、CHANGELOG 補條目。記憶的去處清單在夜間任務的 `report.md`，
  刪不刪由 Harrison 確認〔Harrison 2026-10-13〕：「嗯，記憶早上確認」
  - 2026-10-14 夜間任務用情境題逐份驗證：37 題答對 28，repo 還缺 7 題的內容、1 題自相矛盾，清單在
    [`docs/nightly/2026-10-14_紀錄品質排查/report.md`](docs/nightly/2026-10-14_紀錄品質排查/report.md)，補完才算每份都有去處
- 一併評估 Codex 約 2026-08-10 留下、從未提交也未經 Harrison 確認的方向提案（2026-10-12 清理 worktree 時只保留摘要，
  原文已隨 worktree 刪除）。提案者是 Codex〔推測〕，依據：提案只存在 Codex 的 worktree、從未提交（2026-10-12 清理時看到的）
  - A 線第一版 baseline 先用真實失敗案例（fallback、卡住、空輸出、漏段、爆量重複）量 severe-error、recovery、
    P50/P95、RTF、VRAM；文字品質只用 20–40 段小型 sentinel 當護欄，完整 gold 不擋工程 baseline。
    方向和 Harrison 2026-10-12 說的耳朵只當校驗或抽樣、「不要當作必經的阻礙」一致（roadmap「已確立共識」）
  - B 線可提早建立 faster-whisper 研究用 checkout，先做 diagnostics 與原始碼對照，不必等 A 線先證明有 bug；
    只有「產品正式依賴 fork」才需要 A 線的 benchmark 證據
  - 這次唯一補進 `main` 的成果是 [`docs/faster-whisper-source-map.md`](docs/faster-whisper-source-map.md)
    （原始碼閱讀結果），並在 2026-08-02 batched 比較結果加上「條件不對等」的補註

## 階段 3：log 與審核

順序是 Harrison 2026-10-12 提的（工作檔「記憶分類結果」節末），FLAC 在 2026-10-13 提前到跟 log 一起做
〔Harrison 2026-10-13〕：「flac 切，你就跟 log 一起弄」。2026-10-13 夜間任務的結果見該資料夾的 `report.md`。

1. ~~併入 c2d4 的 155 個孤兒 job~~：2026-10-13 完成，`scripts/merge_history_db.py`。
   裡面另有 1 筆主庫沒有的舊格式錄音，2026-10-14 用 `import_legacy_logs.py` 匯入。
   `data/logs/orphan_c2d4_2026-08/` 與 `~/.codex/worktrees/c2d4/` 已由 Harrison 刪除（2026-10-14 確認不在）
2. ~~匯入 2026-08-12 以前的舊 log~~（`data/logs/sessions/`、`transcripts.jsonl`）：2026-10-13 完成，
   `scripts/import_legacy_logs.py` 改成一次錄音一個 job
3. ~~FLAC 切換~~：2026-10-13 完成，新錄音直接寫 FLAC；既有 wav 與舊版逐段 wav 都已轉檔，決策見 `docs/decisions.md` D26。
   備份 `data/logs/wav_backup_2026-10-13/` Harrison 決定刪除；`data/logs/wav_backup_sessions_2026-10-13/` 還沒問
4. ~~CLI 版（`python -m asr_input.main`）也寫進 `history.sqlite3`~~：2026-10-13 完成，不再寫 `transcripts.jsonl`（避免之後匯入時重複）。
   沒有實機錄音驗證，先不測〔Harrison 2026-10-14〕：「CLI 版本，現在先不測好了，那個是順便改的。」
5. **錯誤掃描**：範圍涵蓋上面併入的幾批。起因〔Harrison 2026-10-12〕：
   > 「喔還有，目前最近啦，我覺得有時候準確率較低，我也不確定是不是什麼問題，所以說等一下新的六百多份如果你有觀察到異樣的話在跟我說，說不定可以監控到一些線索或模式嗎？」
   - 按時間拆的結果（2026-10-20）：短段錯誤率沒變差，10 月 12 日以後長段每秒字數少約一成；本機 Qwen 對照字數比 0.997，不是 FW 漏字（補 23）；每月隨機長段的 FW／Qwen 逐字差異 10 月下也沒變高（補 24），見
     `docs/nightly/2026-10-20_正規化/report.md`「補 18」「補 23」「補 24」
   - ~~「最近準確率較低」~~：2026-10-21 結案〔Harrison 2026-10-21〕：
     > 「幫我勾選掉準確率低的這個問題好了，我看應該是統計上不明顯，但因為個別事件有單次的幻覺吸引我的注意造成的偏誤，算是可以結案了，但也有收穫說我注意到的會是單次嚴重洩漏為主，而不會是統計特徵次數，所以之後我說幻覺嚴重可能要網這個方向去找。」〔補註：「網」應為「往」〕
     之後 Harrison 說「幻覺嚴重」時，先找單次嚴重的個案（一段噴出大量錯字），不先看整體比例
6. **離群偵測**：不靠人工標註找錯誤段，roadmap E 線「不靠人工標註的離群偵測」
7. **審核改為 AI 主裁、人耳抽樣**，吃第 5、6 項的結果。方向是 Harrison 2026-10-12 定的，原話見 roadmap「已確立共識」；
   人工抽查也併入這一系列〔Harrison 2026-10-12〕：
   > 「啊如人工抽查的就跟 api 排一起好了，那算是同一個系列的嘛。」
   - Claude 子代理不能直接聽音訊〔推測〕，依據：2026-10-06 版 API 文件的能力欄位沒有音訊輸入，沒有實際呼叫驗證。
     所以裁判讀的是本機 ASR 產出的文字與訊號
   - 三來源（FW production、FW `temperature=0`、Qwen3-ASR 1.7B）是助手提的組合，沿用 2026-09-03
     `experiments/preannotate_review_queue.py` 的做法；Harrison 的回應〔Harrison 2026-10-12〕：
     > 「雖然說現有的三個來源畢竟是挑過我覺得最好的三個嘛，所以說以你說的三個比對和加上信心跟其他訊號綜合出的應該是有潛力，就，這可以再討論啦」
   - 獨立性限制〔推測〕：三來源中兩個同為 faster-whisper，共同偏誤可能一致。依據：同一模型、同一權重，只差解碼設定。
     2026-10-22 併入「H 來源家族」第 4 項
   - 第三方來源〔Harrison 2026-10-12〕：雲端 STT 或能吃語音的 LLM 走 API，本機其他模型也算候選，先小型測試再挑。
     雲端會把音訊外送，做之前先問 Harrison〔推測〕。依據：音訊是 Harrison 本人的語音，repo 公開；改寫前的 TODO 把這句標為助手的推論
     > 「行呀，有可能會挑一些 stt 或是有語音的輸入的 llm 來當作其他的第三方，就到時候 api 路線來走⏎就會需要先小型測試之類的，本機的其他的也是，就是拿幾個測試用的錄音直接比對挑選之類的，到時候啦，看多樣性或可用性的效果。」
8. **C 線 VAD 評估改走不依賴人工標註的方法**。助手 2026-10-12 提了三種（下游端到端比較、合成資料、強制對齊），
   Harrison 的回應〔Harrison 2026-10-12〕：
   > 「c 有道理，下游端到端很有用呀，合成滿有趣的可以有空的話安排，對啦，應該說這邊的方法都不錯，最主要是到時候實作需要用不同的方式機差驗證說真的顯著有效那就可以這樣。」〔補註：「機差」即「交叉」〕
   > 「是沒錯，我其實現在沒有辦法分辨便是錯誤是 vad 還是模型本身辨識錯誤，所以說這部份確實需要你在比較內部的測試驗證，說不定是對延遲或正確率有改進呀對不對？」
9. **D 線列為不活躍**：Harrison 2026-10-12 的決定，原話見 roadmap D 線。
   用腳本補驗情境 3（連續 job）、5（強制中斷後復原）、7（退出／單一實例）是助手提的，列在 2026-10-13 夜間任務 B8，沒做（要對麥克風說話）。
   實機驗收先不做〔Harrison 2026-10-14〕：「實機驗收的現在也先不做。」
   - 〔實測 2026-10-12〕情境 1、2、4 日常使用已覆蓋（多次卸載後自動重載並繼續使用），情境 6 部分覆蓋；
     3 在 795 個 job 中只重疊過 1 次，5、7 沒有紀錄。查的是 `history.sqlite3`、`data/logs/launcher.log`
10. **Harrison 看三聽者診斷網頁**（2026-10-22：先不用看，改不改層級併入第 15 項，15 做完再用新層級重產網頁）（`data/logs/review/diagnosis_2026-10-20.html`，開頭有名詞與機制說明），之後決定：
    要不要依規則裁定或語意裁定改層級（例如答案未定升強錯）。「只差寫法」2026-10-22 定名為「等價」，程式與提示已改（夜間任務 E2）。
    做法與結果見 [`docs/error-labels-plan.md`](docs/error-labels-plan.md) 9.6、9.7。
    要看網頁是 Harrison 說的〔Harrison 2026-10-20〕：「我可能晚點才會看網頁，所以先待辦」
11. **自動任務「正規化」留下、還沒決定的事**（2026-10-21 整理，細節見 `docs/nightly/2026-10-20_正規化/report.md`）：
    - 層級規則要不要換：QW＋AA 改用新正規化重算，或 F3 併入 Qwen 家族投票（補 20–22；凍結層級不動，改的是之後的規則）。
      家族的部分 2026-10-22 併入「H 來源家族」第 2 項
    - 不到 1 秒的段在辨識端怎麼處理（D15 捨棄文字、RMS 重試要不要改）：重審後沒有理由改，09-01 後 <1 秒段沒有大量吐字（第 12 項、followup 第 3 節）
    - 3–10 秒與 ≥ 10 秒裡兩個 Haiku 裁判都說 FW 讀錯的段（`data/logs/review/disagreement_judge/**/fw_bad.json`）要不要人耳抽聽（2026-10-22：改由音訊裁判先判，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/plan.md` B 節）
    - LLM 裁判的結論與「審核候選規則」的採用，Harrison 看過再推進〔Harrison 2026-10-21〕：「llm 判的等我看過再推進」；要看的是第 10 項的診斷網頁
    - 語助詞先不拿掉〔Harrison 2026-10-21〕：「我沒有要直接拿掉語助詞，現階段還在評估」；先統計哪些有語意、有沒有比純文字分類更嚴謹的特徵。2026-10-22 再確認：「正規化規則的都是背景統計處理用的，目前都沒有要加入日常使用」
12. **自動任務「短段併段與語助詞」留下、還沒決定的事**（2026-10-21；收工後 Harrison 逐條回問，重審與決策路徑見
    `docs/nightly/2026-10-21_短段併段與語助詞/followup.md`，跟 report 衝突時以 followup 為準）
    - 開跑前 5 個問題已答完（GPU 預設可用、雲端每週 US$1、pypinyin 照用 `uv run --with`、這次可 push、優先順序不用答），見 followup 第 1 節
    - ~~VAD 併段~~：2026-10-22 撤回，理由是沒有必要（followup 第 1 節第 27 條）
    - ~~<3 秒段的迴圈要不要加機制~~：2026-10-22 定案，壓縮比、語速上限只當背景統計，不進日常（followup 第 1 節第 26 條、第 5 節）
    - 1–3 秒段不給 hotwords：撤回（09-01 後短段沒有熱詞回吐，followup 第 6 節）
    - 正規化比對要不要保留「嗎」或另算問句一致欄（嗎／嘛的差異約 171 處是問句判斷不同）
    - ~~「原本的策略」那題助手的理解待確認~~：2026-10-22 撤回，只是確認、沒有後續用途（followup 第 1 節第 25 條）
13. ~~Harrison 聽審核頁~~：2026-10-23 結案，舊頁不聽〔Harrison 2026-10-23〕：「嗯，之後如果有設計新的網頁再交給我之前舊的就不聽了」。案例要回答的問題已撤回或要重做，音訊裁判 10-22 判完 39 段。原本（案例試聽 42 段改由音訊裁判先判，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/plan.md` B 節；嚴重排行前 30 名混進長段的正常聽法差異，要重做）：`uv run python experiments/build_audit_page.py --serve` 後開 `http://127.0.0.1:9123/audit/index.html`
    （圖表、「呃」盲聽 40 段約 5–8 分鐘、案例試聽 42 段約 15 分鐘，回答寫進 `data/logs/review/audit/answers.json`）。
    「呃」盲聽 2026-10-22 已標完（呃組 19/20 聽到、對照 1/20，followup 第 11 節），案例試聽 42 段還沒聽；forced alignment 先不用（followup 第 7 節）
    要聽是 Harrison 說的〔Harrison 2026-10-21〕：「可以聽，那是會新的網頁嗎？啊你網頁可以細心考量一下嗎？讓他好用一點」
14. ~~Harrison 聽層級盲聽頁~~：2026-10-23 結案，舊頁不聽（同上一項的原話）。驗的是舊分級，舊分級要重做；音訊裁判 10-22 判完 44 段。原本（改由音訊裁判先判，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/plan.md` B 節）（`data/logs/review/queue_blind_2026-10-20.html`，45 段，`scripts/build_review_queue.py --serve`）：
    驗證層級可不可信（`docs/error-labels-plan.md` 9.3，通過標準「強錯聽起來是錯 ≥90%」）。2026-10-21 查到還沒有任何標記，原本沒列進 TODO
15. **層級指標改進**（2026-10-22 夜間任務 C 節，`docs/nightly/2026-10-22_音訊裁判層級逗號/plan.md`）：比例 0.5 跟長度綁在一起、正規化的 `repeat` 步摺掉重複迴圈、變數多又沒驗證；
    用絕對字數還是比例要討論。影響 2026-10-20 起所有用凍結層級算的 AUC 與比較（followup 第 2 節）。
    做法〔Harrison 2026-10-22 同意〕：規則先分差異類型（同音、語助詞、字形、多吐）→ AI 判邊緣段（判錯但只差 ≤2 字 37 段、判乾淨但差 ≥2 字 37 段）
    → 人耳只抽約 3 段驗 AI，不要人耳全聽（followup 第 31 條）。投票時同族怎麼算，見「H 來源家族」第 6 項。Harrison 說可以現在做，跟第 17 項誰先等他選（followup 第 33 條）起因〔Harrison 2026-10-21〕：
    > 「所以分類表格的問題還很大欸，首先是這根本不算是一個很穩健的指標，過多的變數，且 <50 的問題還是很大欸。或許應該要開一個主題來改進這問題」
    名稱也要換〔Harrison 2026-10-23〕（原話見 `docs/rule-sources.md`「注意事項」）：不用強錯／弱錯／乾淨；
    「主要問題是詞不精確，啊評估不精確跟穩健，以及嚴謹和對稱的問題你再解決一下」。
    「不對稱」指的是層級以 FW 為主角〔Harrison 2026-10-23〕：
    > 「因為不對稱指的是強錯跟弱錯這邊的標準是把F W當作主角，所以強錯表示F W錯得很嚴重，但是實際上如果你音訊的角度來看，如果多個辨識的來源是對稱的話，您要把大家都不同意當作最嚴重的狀況，然後有單一一個不同意是該來源不準確然後才是大家都沒有嚴重差異」
    > 「我其實不確定你說差異50 %以上的標準他的辨識的方法跟機制的具體流程或者是他的公式之類的這個我可能要知道才比較好調出如果有錯誤的地方」
    > 「那具體的數值還有機制有可能是接下來工作要安排的東西嗎？所以我先暫時在諮詢完成之前先給你去規劃，到時候資訊比較完整的時候再決定」
    （另說量化數字是不錯的方向，原句是語音輸入、語意待確認）
    - 現行公式〔實測〕（`experiments/second_listener.py` 的 `norm`、`disagreement`）：兩邊轉繁體、拿掉標點空白與呃／嗯／um／uh，
      算字元編輯距離 ÷ 較長那邊的字數，≥0.5 算不同意。前後對調會算差異：「今天天氣很好／天氣今天很好」0.667、
      「我們明天去台北開會／明天我們去台北開會」0.444；「對啊／對吧」0.5（「啊」不在拿掉的清單）；長段錯一個同音字約 0.08。
      所以長段量不到單字錯，但 1–2 字的段錯一個字就過 0.5
    - 規劃草稿〔建議〕（Harrison 說資訊完整時再決定）：
      1. 把現行機制寫成一份說明給 Harrison（公式、正規化步驟、門檻、例子），他看了再調
      2. 對稱比對：所有來源兩兩算差異，不以 FW 為主；每段記「全部互相不同／只有某一個來源不同（記哪個）／沒有嚴重差異」
      3. 每一對記量化數字：差幾個字（絕對）、比例、差異類型（同音、語助詞、字形、多吐、前後對調）
      4. 門檻用絕對字數還是比例，拿音訊裁判當參考比（10-22 E7：「絕對 ≥2 字」抓到 68/74、現行比例 45/74），人耳只抽約 3 段
      5. 上面定了再取名
    - 〔Harrison 2026-10-23〕對調算錯；比例可能不能用：
      > 「對調算錯啦⏎所以可能不能用比例算，你再評估要用字數或什麼。」
      > 「那當然你是不用現在去搓那個門檻的，但是你的機制要考量到它可以把基於語音辨識，這個應該要理論上順序的把握講的字去記錄下來的這一個機制下正確運作的方式以外的通通挑出來或者是可以辨識到。」
      > 「浪花數字值的就是門檻最後條現在要調整的是機制跟可以抓出理論上所有不合理的狀況，況且確保一般狀況不會被排除」〔補註：應為「量化數字值的就是門檻最後調」〕
      即：機制要能抓出「沒有照順序把說的字記下來」以外的所有狀況，同時一般狀況不被誤抓；門檻數字最後才調（Harrison 確認：「嗯，是」）
    - 〔Harrison 2026-10-23〕差異要分級、可開關（回答「四個例子只有同音字那個判得合理」）：
      > 「B 那這樣你說的沒錯，對啊吧應該也算音錯，就是說他是分級分成的，如果順序錯就跟完全錯是同一個概念他不能當作是可以容許的。但讀音錯是其中一個階段可以容許的，所以他有辦法開關去包含跟排除。」
      > 「我們目前做的應該是有點類似正規化的那些東西，所以你可以把裡面拿出來有可能現在做的機制有一些到時候也會融入到正規化裡面」
      即：順序錯＝完全錯，不容許；讀音錯（再／在、啊／吧）是可容許的一級，要能開關包含或排除；
      可以從現有正規化裡拿東西出來用，做出來的機制之後也可能併進正規化
    - 〔Harrison 2026-10-23〕比對機制的說法：
      > 「類似說順序 diff 啦，然後不添加前後對調的容許這樣子，這樣可能比較清楚」
      即：照順序逐字對齊（diff），對調的字照樣算差異，不另外放寬
    - 順序〔Harrison 2026-10-23〕：「逗號可以先做，然後再分級」，本項排在第 17 項之後
    - 範圍〔建議〕（依據：上面各條原話；未經 Harrison 確認的部分開工前再問）：
      先寫現行機制說明給 Harrison → 順序 diff 產出每對來源的差異片段 → 片段分級（順序錯、讀音錯、語助詞、字形、多吐、其他），
      每級可開關、記絕對字數 → 所有來源兩兩比對，段級分「全部不同／單一來源不同／沒有嚴重差異」→ 拿音訊裁判結果檢查
      「一般狀況不被誤抓、不合理的都抓得到」→ 門檻與名稱最後定。不改 tray 輸出；併進正規化另外問
16. **整 repo 的機制總覽**：Harrison 之後自己開〔Harrison 2026-10-21〕：
    > 「現行有多少機制？ㄟ啊，這下對話問好了，就我要開整 repo 的機制總覽這樣，幫我記一下我之後弄。」
17. **逐字加逗號**（2026-10-22 夜間任務 D 節，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/D_逗號.md`；成果派子代理或助手讀文字驗，不用人耳）〔Harrison 2026-10-22〕：
    > 「可以看到說剛剛的語音輸入，它會過不頻繁的添加標點符號嗎？就是逐字的添加逗號」〔補註：「過不頻繁」應為「過於頻繁」〕
    〔實測 2026-10-22〕那次錄音的一段（4.8 秒、7 字）FW 原始輸出是詞與詞之間用空格隔開，`processing/punct_norm.py` 的「CJK 空格 CJK → 逗號」
    規則把每個空格都換成逗號。全部 4544 段裡原始輸出有 ≥2 個這種空格的 278 段（約 6%），段長中位 6.7 秒、語速跟一般段差不多，
    不只出現在慢速講話。要查的是：哪些空格是真的停頓、哪些只是斷詞，什麼判斷能有效糾正
    轉換的理由〔Harrison 2026-10-22〕：「最主要是因為一般語音輸入並不會希望看到空格，就是那不是一個標準的使用方式，所以才會做轉換，但是目前看起來轉換的邏輯上也是有漏洞嘛，所以可能之後還要額外的去判斷」
    - 順序〔Harrison 2026-10-23〕：「逗號可以先做，然後再分級」，本項先於第 15 項
    - 10-22 夜間已做完 `D_逗號.md` 步驟 1–5〔實測〕（`progress.md`「D 步驟 3–4」、`report.md` 結論 6）：
      空格是 FW 在現行 hotwords 下的逗號（283 段 0 個全形逗號）；詞間隔時間分不出停頓（間隔 0 秒的空格 70% 在 nohot 有標點），
      時間戳做法不採用；稀疏段換逗號較自然（兩個 Haiku 盲判一致的 37 對裡 34 對）；密集段 63 段刪空格 26／換逗號 18／差不多 9，
      沒有明顯一邊好，其中 10 段是 hotwords 整串回吐（屬幻覺，不是標點問題）。夜間結論〔推測〕「不改 `punct_norm.py`」，Harrison 還沒表示意見
    - 2026-10-23 問 Harrison：(a) 接受夜間結論結案 (b) 只針對密集段（全部約 1.4%）再找做法，例如密集段刪空格、只在語助詞後留逗號，
      再換強一點的 AI 判讀起來自不自然 (c) 把 hotwords 回吐當幻覺轉到錯誤偵測處理。回答〔Harrison 2026-10-23〕：「b c 都做」
    - (b) 結果〔實測 2026-10-23〕`experiments/comma_spaces.py dense --write-pairs`、`dense-score`：密集段 63 段裡 14 段是幻覺
      （熱詞回吐 9、重複 3、轉錄 >1.5 秒 2），不是標點問題，另外處理；剩 49 段比四種寫法：現行（全部換逗號）、A（全部刪）、
      B（只在獨立語助詞如呃／嗯／對／好，或以嘛吧啦呢耶喔啊呀了結尾的詞後面留逗號）、C（B 再加：連接詞如因為／但是／並且前面、
      這一句已有 ≥3 字時留逗號）。
      - 兩個 Sonnet 盲判（提示 `scripts/prompts/comma-dense-naturalness.md`，47/49 題選得一樣）都選進「最自然」的：
        C 46、B 41、A 31、現行 8。C 輸的 3 段是現行較好（例如「然後，或者是說，它的」）
      - 對照「不給 hotwords 重跑時同位置有標點」：現行保留 24/24、誤加 87/87；C 保留 16/24、誤加 2/87；B 14/24、1/87
      - `punct_norm.py` 對密集段（≥2 個空格且平均 ≤3 字一個）改用 C，稀疏段維持換逗號〔Harrison 2026-10-23〕：「好，用 c」。
        〔實測〕全部 4729 段的 raw 重跑新舊 normalizer：輸出有變的 61 段全是密集段，跟實驗的 C 逐段一致（0 段不符）
    - (c) 結果〔實測 2026-10-23〕`experiments/comma_spaces.py echo`：輸出大半是熱詞的回吐全庫 9 段（多是「詞表 詞表 …」），
      9 段全部進了輸出；09-01 之後還有 2 段（10-07、10-13），兩段轉錄都 <1.5 秒，D14 的時間門檻抓不到。
      `signals.py` 的 `prompt-echo` 原本要 ≥2 種不同熱詞，報的 10 段裡 8 段是真的在講「標點」「待辦清單」的正常段，
      又漏掉單一熱詞重複；已改成「熱詞出現 ≥2 次且佔輸出漢字 ≥50%」，報 9 段全是回吐。`scan_error_candidates.py`
      對 08-12 以前沒存 asr_config 的 job 補當時 config 的 hotwords。以前用舊 `prompt-echo` 當陽性對照的分析（`experiments/ai_review.py`）
      是舊規則的結果
    - (c) 已定：暫時捨棄〔Harrison 2026-10-23〕：「暫時用捨棄的方式」。`streaming.py` 在延遲門檻之後再用 `signals.prompt_echo` 判，
      命中就比照 D16 不進輸出、保留音訊與嘗試紀錄（`rejected_reason` 是 `prompt_echo`）。原本的選項：tray 執行時遇到這種回吐要不要處理（目前會直接貼出「詞表，詞表，…」）。最簡單是比照 D16 捨棄文字、
      保留音訊與嘗試紀錄；另一種是不給 hotwords 重跑一次
    - (c) 不給 hotwords 重跑對不對〔實測 2026-10-23〕Harrison 問「熱詞，你剛剛有實驗看看嗎」，確認指的是不給熱詞重跑後說「你用 llm 試」。
      `experiments/comma_spaces.py echo-verify`：本機 Qwen3-Omni（Q4，llama-server）每段盲聽一次，跟 10-22 夜間任務的 nohot 重跑比。
      9 段實際說的多半只有一個字或語助詞；nohot 跟盲聽一致 3 段（含 10-13 那段）、近音 1 段，
      其餘 5 段仍是幻覺（4 段覆誦 initial_prompt 或「作詞・作曲」類，含 10-07 那段；1 段盲聽與有沒有說話的判讀都說沒有說話）。
      給文字讓它判（M2）不可信：把回吐文字當對照組，8 段有 4 段判「相符」，所以只採盲聽。單一模型、各跑一次，未經人耳

## H 來源家族

2026-10-22 開線，規格見 [`docs/source-families-plan.md`](docs/source-families-plan.md)（目的、現況、方法草案、驗證方式），
狀態見 roadmap「H — 來源家族」。開線〔Harrison 2026-10-22〕：
> 「可以開一個主線來做這個嗎？在待辦清單弄一組別，將有關的併入一起討論？」

下面是跟「哪些來源不獨立」有關、原本散在別處的項目，併到這裡一起討論；原處留一行指過來。

1. **先試算**〔建議〕：用現有本機資料（Qwen3-ASR、AssemblyAI、fish-audio、FW 兩版）算錯誤相關性與分群樹，
   看跟現行 `consensus.families()` 的結果（Qwen＋fish-audio 一族、AssemblyAI 一族）是否一致。不花雲端、不用 GPU
2. **F3（fish-audio）要不要併入 Qwen 家族投票**：原本在階段 3 第 11 項第一點。現行規則判同族，但兩者的關係沒查證
   （[`docs/error-labels-plan.md`](docs/error-labels-plan.md) 9.8「F3 跟 QW 不像獨立」）
   同族要有統計證據才能在投票上差別對待〔Harrison 2026-10-23〕：「家族嗯，但你只有猜測同一族目前，要實際偏袒前需要有證據統計。」
3. **音訊裁判 qwen-omni 跟 Qwen3-ASR 算一族一票**：2026-10-22 夜間任務的〔建議〕，要不要寫成決策等 Harrison 定
   （[`docs/nightly/2026-10-22_音訊裁判層級逗號/report.md`](docs/nightly/2026-10-22_音訊裁判層級逗號/report.md)「要 Harrison 判斷的事」第 3 條）
4. **三來源的獨立性限制**：FW production 與 FW `temperature=0` 同一模型，共同偏誤可能一致（階段 3 第 7 項）。
   在本線當「必須同族」的錨點
5. **本機音訊 LLM**：當成新的候選來源，加入前同樣要過分群。只規劃、還沒實做。起因〔Harrison 2026-10-22〕：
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
6. **層級指標改進**（階段 3 第 15 項）：投票規則要吃本線的族對照表；指標本身怎麼改仍在第 15 項討論，不搬過來
7. **下一步：本機 Gemma 4 跑音訊裁判開發集**（接第 5 項）。不排成自動任務，下一階段 Harrison 在場看著做〔Harrison 2026-10-22〕：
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

接回點（2026-10-23）：val 本機兩家跑完；雲端被 key 上限擋。待 Harrison：兩段式提案、雲端驗證 gold（暫緩）。
MOSS-Audio 不試〔Harrison 2026-10-23〕：「那算了」。下一步照 Harrison 排的順序：階段 3 第 17 項（逗號）→ 第 15 項（分級）
第 1–6 項都還沒開始實做；第 1 項（現有聽者資料試算分群）只用本機資料，要不要排自動任務還沒問

## 其他長期線

A／B／C／G 的狀態與前置見 [`docs/roadmap.md`](docs/roadmap.md)「狀態標示」表。近期沒有排：

- **A 評測基礎**：骨架已上線（`src/asr_input/eval/` + `scripts/run_benchmark.py`），gold 走階段 3 第 7 項的審核；
  dashboard 與 P95／VRAM 收集未做。規格見 [`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md)
- **B ASR／CT2**：A baseline 凍結後，先跑解碼參數與 fallback 決定性，再評估 compute type、dynamic batching 與 diagnostics
- **C VAD／音訊**：依 [`docs/vad-experiment-plan.md`](docs/vad-experiment-plan.md) 執行 E0–E6，評估方法照階段 3 第 8 項
- **G macOS**：Phase 0 已於 2026-09-03 完成，Phase 1 起需要實體 mac。規格見 [`docs/macos-port-plan.md`](docs/macos-port-plan.md)

D/E 可在獨立 worktree 平行準備，但需遵守 roadmap 的共享檔案與整合邊界；F 暫緩。
G-Phase 3 會動 `tray.py`，與 D 線衝突，不可同時進行。

## 待辦（非程式碼）

- **remote 已建立並公開**：`https://github.com/Harrison-Chiu/asr-input`（2026-09-01 推送，
  已用匿名 `ls-remote` 驗證為 public，遠端 121 檔無音訊／權重／log）。認證走既有的
  Git Credential Manager（HTTPS），本機未安裝 `gh`、`~/.ssh` 也沒有 GitHub 設定。
- **已完成**：repo 已改名為 `zhtw-voice-typing`，本機 remote URL 也已更新
  （2026-09-19 以 `git remote -v` 確認）。
- **待做（需在 GitHub 網頁操作，本機憑證只夠 push）**：
  1. 設定 About 的 description 與 topics（`speech-to-text` `whisper` `faster-whisper`
     `traditional-chinese` `zh-tw` `taiwan` `voice-input` `voice-typing` `asr` `offline`
     `local-first` `windows` `python`）——repo 搜尋比對名稱／description／topics，
     README 內文預設不在比對範圍

## 維護規則

- 未來方向只改 `docs/roadmap.md`。
- 專題參數與驗收只改其規格文件。
- 完成結果寫入 `CHANGELOG.md` 並從 roadmap 更新狀態。
- 設計決策寫進 `docs/decisions.md`；現行架構或日常會碰到的決策變更時才更新 `CLAUDE.md`。
