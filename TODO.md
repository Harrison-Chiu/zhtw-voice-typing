# ASR Input — 執行入口

專案主路線、狀態、依賴與待決策的單一事實來源是
[`docs/roadmap.md`](docs/roadmap.md)。本檔不另存一份完整 backlog，避免計畫分叉。
來源標記照 CLAUDE.md「來源追溯」。2026-10-13 改寫：原本的【使用者】【推論】【查證】換成新標記，
Harrison 的決定附原話。

各項開頭標狀態（2026-12-09 起）：**進行中**、**待 Harrison 決定**、**排定**（寫明在哪做：這個對話、另開對話、某項之後）、
**本輪暫緩**（寫明等什麼條件，條件出現就接回來）、**不活躍**（長期不提，除非寫明的情況發生）、**未排**（有共識要做、還沒排時間）、**結案**。
另開對話做的事也留在本清單，標「排定：另開對話」。理由見文末「維護規則」。

## 階段 2：紀錄原則整理

**結案**（2026-12-09）。記憶資料夾（`~/.claude/projects/D--Harrison-code-test-asr-input/memory/`，37 份）與工作檔
`docs/worklog-2026-10-record-principles.md` 已刪；工作檔原文用 `git show 6938604:docs/worklog-2026-10-record-principles.md` 讀。
刪之前的核對見 [`docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/report.md`](docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/report.md)
（2026-10-14 情境題缺的 9 題都已在 repo 或全域 CLAUDE.md）。〔Harrison 2026-12-09〕：「喔好，記憶的可以結案了，可刪」

原本附在本階段的「Codex 約 2026-08-10 留下的方向提案」移到下方「其他長期線」，還沒評估。

## 階段 3：log 與審核

順序是 Harrison 2026-10-12 提的（工作檔「記憶分類結果」節末），FLAC 在 2026-10-13 提前到跟 log 一起做
〔Harrison 2026-10-13〕：「flac 切，你就跟 log 一起弄」。2026-10-13 夜間任務的結果見該資料夾的 `report.md`。

1. 〔結案〕~~併入 c2d4 的 155 個孤兒 job~~：2026-10-13 完成，`scripts/merge_history_db.py`。
   裡面另有 1 筆主庫沒有的舊格式錄音，2026-10-14 用 `import_legacy_logs.py` 匯入。
   `data/logs/orphan_c2d4_2026-08/` 與 `~/.codex/worktrees/c2d4/` 已由 Harrison 刪除（2026-10-14 確認不在）
2. 〔結案〕~~匯入 2026-08-12 以前的舊 log~~（`data/logs/sessions/`、`transcripts.jsonl`）：2026-10-13 完成，
   `scripts/import_legacy_logs.py` 改成一次錄音一個 job
3. 〔結案〕~~FLAC 切換~~：2026-10-13 完成，新錄音直接寫 FLAC；既有 wav 與舊版逐段 wav 都已轉檔，決策見 `docs/decisions.md` D26。
   兩份 wav 備份都已不在：`wav_backup_2026-10-13/` Harrison 10-13 決定刪；`wav_backup_sessions_2026-10-13/` 12-09 Harrison 同意刪時
   已不在 `data/logs/`，何時刪的沒紀錄（細節見 D26）
4. 〔結案〕~~CLI 版（`python -m asr_input.main`）也寫進 `history.sqlite3`~~：2026-10-13 完成，不再寫 `transcripts.jsonl`（避免之後匯入時重複）。
   沒有實機錄音驗證，先不測〔Harrison 2026-10-14〕：「CLI 版本，現在先不測好了，那個是順便改的。」
5. 〔結案〕**錯誤掃描**：範圍涵蓋上面併入的幾批。起因〔Harrison 2026-10-12〕：
   > 「喔還有，目前最近啦，我覺得有時候準確率較低，我也不確定是不是什麼問題，所以說等一下新的六百多份如果你有觀察到異樣的話在跟我說，說不定可以監控到一些線索或模式嗎？」
   - 按時間拆的結果（2026-10-20）：短段錯誤率沒變差，10 月 12 日以後長段每秒字數少約一成；本機 Qwen 對照字數比 0.997，不是 FW 漏字（補 23）；每月隨機長段的 FW／Qwen 逐字差異 10 月下也沒變高（補 24），見
     `docs/nightly/2026-10-20_正規化/report.md`「補 18」「補 23」「補 24」
   - ~~「最近準確率較低」~~：2026-10-21 結案〔Harrison 2026-10-21〕：
     > 「幫我勾選掉準確率低的這個問題好了，我看應該是統計上不明顯，但因為個別事件有單次的幻覺吸引我的注意造成的偏誤，算是可以結案了，但也有收穫說我注意到的會是單次嚴重洩漏為主，而不會是統計特徵次數，所以之後我說幻覺嚴重可能要網這個方向去找。」〔補註：「網」應為「往」〕
     之後 Harrison 說「幻覺嚴重」時，先找單次嚴重的個案（一段噴出大量錯字），不先看整體比例
6. 〔未排〕**離群偵測**：不靠人工標註找錯誤段，roadmap E 線「不靠人工標註的離群偵測」
7. 〔進行中（第 25 項 gold 改版是它的一部分）〕**審核改為 AI 主裁、人耳抽樣**，吃第 5、6 項的結果。方向是 Harrison 2026-10-12 定的，原話見 roadmap「已確立共識」；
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
8. 〔未排〕**C 線 VAD 評估改走不依賴人工標註的方法**。助手 2026-10-12 提了三種（下游端到端比較、合成資料、強制對齊），
   Harrison 的回應〔Harrison 2026-10-12〕：
   > 「c 有道理，下游端到端很有用呀，合成滿有趣的可以有空的話安排，對啦，應該說這邊的方法都不錯，最主要是到時候實作需要用不同的方式機差驗證說真的顯著有效那就可以這樣。」〔補註：「機差」即「交叉」〕
   > 「是沒錯，我其實現在沒有辦法分辨便是錯誤是 vad 還是模型本身辨識錯誤，所以說這部份確實需要你在比較內部的測試驗證，說不定是對延遲或正確率有改進呀對不對？」
9. 〔不活躍〕**D 線列為不活躍**：Harrison 2026-10-12 的決定，原話見 roadmap D 線。
   用腳本補驗情境 3（連續 job）、5（強制中斷後復原）、7（退出／單一實例）是助手提的，列在 2026-10-13 夜間任務 B8，沒做（要對麥克風說話）。
   實機驗收先不做〔Harrison 2026-10-14〕：「實機驗收的現在也先不做。」
   - 〔實測 2026-10-12〕情境 1、2、4 日常使用已覆蓋（多次卸載後自動重載並繼續使用），情境 6 部分覆蓋；
     3 在 795 個 job 中只重疊過 1 次，5、7 沒有紀錄。查的是 `history.sqlite3`、`data/logs/launcher.log`
10. 〔併入第 15 項〕**Harrison 看三聽者診斷網頁**（2026-10-22：先不用看，改不改層級併入第 15 項，15 做完再用新層級重產網頁）（`data/logs/review/diagnosis_2026-10-20.html`，開頭有名詞與機制說明），之後決定：
    要不要依規則裁定或語意裁定改層級（例如答案未定升強錯）。「只差寫法」2026-10-22 定名為「等價」，程式與提示已改（夜間任務 E2）。
    做法與結果見 [`docs/error-labels-plan.md`](docs/error-labels-plan.md) 9.6、9.7。
    要看網頁是 Harrison 說的〔Harrison 2026-10-20〕：「我可能晚點才會看網頁，所以先待辦」
11. 〔大多已併入別項，待 Harrison 確認能不能整條結案〕**自動任務「正規化」留下、還沒決定的事**（2026-10-21 整理，細節見 `docs/nightly/2026-10-20_正規化/report.md`）：
    - 層級規則要不要換：QW＋AA 改用新正規化重算，或 F3 併入 Qwen 家族投票（補 20–22；凍結層級不動，改的是之後的規則）。
      家族的部分 2026-10-22 併入「H 來源家族」第 2 項
    - 不到 1 秒的段在辨識端怎麼處理（D15 捨棄文字、RMS 重試要不要改）：重審後沒有理由改，09-01 後 <1 秒段沒有大量吐字（第 12 項、followup 第 3 節）
    - 3–10 秒與 ≥ 10 秒裡兩個 Haiku 裁判都說 FW 讀錯的段（`data/logs/review/disagreement_judge/**/fw_bad.json`）要不要人耳抽聽（2026-10-22：改由音訊裁判先判，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/plan.md` B 節）
    - LLM 裁判的結論與「審核候選規則」的採用，Harrison 看過再推進〔Harrison 2026-10-21〕：「llm 判的等我看過再推進」；要看的是第 10 項的診斷網頁
    - 語助詞先不拿掉〔Harrison 2026-10-21〕：「我沒有要直接拿掉語助詞，現階段還在評估」；先統計哪些有語意、有沒有比純文字分類更嚴謹的特徵。2026-10-22 再確認：「正規化規則的都是背景統計處理用的，目前都沒有要加入日常使用」
12. 〔待 Harrison 決定（只剩「嗎」一題）〕**自動任務「短段併段與語助詞」留下、還沒決定的事**（2026-10-21；收工後 Harrison 逐條回問，重審與決策路徑見
    `docs/nightly/2026-10-21_短段併段與語助詞/followup.md`，跟 report 衝突時以 followup 為準）
    - 開跑前 5 個問題已答完（GPU 預設可用、雲端每週 US$1、pypinyin 照用 `uv run --with`、這次可 push、優先順序不用答），見 followup 第 1 節
    - ~~VAD 併段~~：2026-10-22 撤回，理由是沒有必要（followup 第 1 節第 27 條）。2026-10-23 改量整體字差與接縫標點後採用，見 D31
    - ~~<3 秒段的迴圈要不要加機制~~：2026-10-22 定案，壓縮比、語速上限只當背景統計，不進日常（followup 第 1 節第 26 條、第 5 節）
    - 1–3 秒段不給 hotwords：撤回（09-01 後短段沒有熱詞回吐，followup 第 6 節）
    - 正規化比對要不要保留「嗎」或另算問句一致欄（嗎／嘛的差異約 171 處是問句判斷不同）
    - ~~「原本的策略」那題助手的理解待確認~~：2026-10-22 撤回，只是確認、沒有後續用途（followup 第 1 節第 25 條）
13. 〔結案〕~~Harrison 聽審核頁~~：2026-10-23 結案，舊頁不聽〔Harrison 2026-10-23〕：「嗯，之後如果有設計新的網頁再交給我之前舊的就不聽了」。案例要回答的問題已撤回或要重做，音訊裁判 10-22 判完 39 段。原本（案例試聽 42 段改由音訊裁判先判，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/plan.md` B 節；嚴重排行前 30 名混進長段的正常聽法差異，要重做）：`uv run python experiments/build_audit_page.py --serve` 後開 `http://127.0.0.1:9123/audit/index.html`
    （圖表、「呃」盲聽 40 段約 5–8 分鐘、案例試聽 42 段約 15 分鐘，回答寫進 `data/logs/review/audit/answers.json`）。
    「呃」盲聽 2026-10-22 已標完（呃組 19/20 聽到、對照 1/20，followup 第 11 節），案例試聽 42 段還沒聽；forced alignment 先不用（followup 第 7 節）
    要聽是 Harrison 說的〔Harrison 2026-10-21〕：「可以聽，那是會新的網頁嗎？啊你網頁可以細心考量一下嗎？讓他好用一點」
14. 〔結案〕~~Harrison 聽層級盲聽頁~~：2026-10-23 結案，舊頁不聽（同上一項的原話）。驗的是舊分級，舊分級要重做；音訊裁判 10-22 判完 44 段。原本（改由音訊裁判先判，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/plan.md` B 節）（`data/logs/review/queue_blind_2026-10-20.html`，45 段，`scripts/build_review_queue.py --serve`）：
    驗證層級可不可信（`docs/error-labels-plan.md` 9.3，通過標準「強錯聽起來是錯 ≥90%」）。2026-10-21 查到還沒有任何標記，原本沒列進 TODO
15. 〔排定：這個對話，gold 改版之後〕**層級指標改進**（2026-10-22）：比例 0.5 跟長度綁在一起、名稱與「以 FW 為主角」的不對稱要改。
    起因、做法與原話搬到 [`docs/error-labels-plan.md`](docs/error-labels-plan.md) 第 10.5 節（機制與新設計見 10.1–10.4）
16. 〔排定：第 15 項之後，Harrison 另開對話〕**整 repo 的機制總覽**：Harrison 之後自己開〔Harrison 2026-10-21〕：
    > 「現行有多少機制？ㄟ啊，這下對話問好了，就我要開整 repo 的機制總覽這樣，幫我記一下我之後弄。」
    - 2026-10-23 定的形式（助手提「一頁 HTML，主線加支線，節點連到程式碼與 D 編號」並問三件事）〔Harrison 2026-10-23〕：
      > 「是不用連結到程式碼，比較需要的是對應一些名詞或是機制功能的區分而已 / 就是我看該網頁講的東西你有辦法定位到我講的是什麼就好」
      > 「總覽可以先分開」（跟 `docs/index.html` 分開）／「嗯，可以自動檢查」（檢查頁面跟現況有沒有漂移）／「可以排在分級之後」（第 15 項之後）
      主線是錄音 → VAD 切段 → 辨識 → 幻覺檢查 → 後處理 → 輸出 → 寫進紀錄，支線如 RMS 正規化、重切 fallback、捨棄、離線錯誤掃描、審核與評測〔建議〕
17. 〔結案〕~~**逐字加逗號**~~：2026-10-23 完成，決策 D28（密集段的逗號）、D29（回吐捨棄）。（2026-10-22 夜間任務 D 節，見 `docs/nightly/2026-10-22_音訊裁判層級逗號/D_逗號.md`；成果派子代理或助手讀文字驗，不用人耳）〔Harrison 2026-10-22〕：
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
18. 〔結案〕**短段：VAD 避免切出過短的段、沒語意的段捨棄或不送辨識**（2026-10-23）：結論是 D30、D31、D32；
    實驗過程、數字與原話搬到 [`docs/vad-experiment-plan.md`](docs/vad-experiment-plan.md)「短段與接縫實驗」
19. 〔未排；2026-12-09 確認不能靠拉長靜音門檻，見 source-map §7.6〕**研究讓 VAD 切在句子結束處**（2026-10-23）。起因是第 18 項（短段）的接縫實驗：VAD 切點只有約 10% 是句子結束，
    FW 每段單獨轉，看不到後面還有話，就在段尾補「……」或「。」，接縫刪節號 45 組參考都不是、句號 22 組只對 9 組；
    段落下限（D31）只處理短段，長段的接縫還在；接縫刪節號改逗號（D32）是暫時補救，做出來後要檢討〔Harrison 2026-10-23〕：
    > 「要研究怎麼切在句尾」
20. 〔進行中（跟第 25 項一起）〕**常用測試段集合的命名與定義**（2026-10-27）。各實驗各自湊樣本（例：Breeze 試用的 74 段＝`second_listener` 的 44 段＋3–10 秒、
    ≥10 秒各 15 段），報告時數字每次不同、名稱不一，Harrison 聽到的段數對不起來。要定幾個固定集合的名字、組成與用途〔Harrison 2026-10-27〕：
    > 「74 段？我怎麼感覺每次聽到的數字都不一樣，之後可能要找時間命名定義一下。」
    - 2026-12-05 進度〔實測〕：已實測盤點 10 個既有實驗資料集的精確筆數、組成、真值性質與檔案對應，並提出暫定標準代號（`short-143`、`marks-gold-7`、`listener-core-44`、`breeze-mix-74`、`short-scan-747`、`tier-sample-170`、`judge-ctrl-*`、`cand-pool-109`、`det-100`、`smoke-8min-file`），對照表寫進 [`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md) §2.3，待 Harrison 確認命名
    - 2026-12-09 Harrison 問〔Harrison 2026-12-09〕：「代號嗎？為什麼會有 breeze 的名字嗎？當時？但這是需要考量什麼嗎？有需要我決定嗎？」
      `breeze-mix-74` 是因為這 74 段是 2026-10-27 試 Breeze-ASR-25 時由 `experiments/breeze_asr25.py` 湊出來的，之後拆 hotwords 也沿用。
      〔建議〕不用 Harrison 逐個決定，助手照兩條原則定，Harrison 有意見再改：代號寫內容不寫出處（例：`mix-74` 而不是 `breeze-mix-74`）；
      gold 加版本（`gold-v1-7`＝現在的 `marks-gold-7`，改版後 `gold-v2-…`）。gold 改版會重新定義主要的集合，所以跟第 25 項一起改
21. 〔待 Harrison 決定〕**hotwords 要不要留**（2026-10-27）。Breeze 支線拆 prompt 跑 74 段〔實測〕：turbo 的轉錄超過 1.5 秒段數，只給 hotwords 16、
    只給 initial_prompt 5、都不給 1（現行兩者都給 19）；initial_prompt 提供標點與繁體（D4），拿掉會換成簡體與字幕句。
    現行系統在 D31（VAD 段落下限 1.5 秒）上線後 189 段沒再出現慢段或回吐，上線前 1853 段裡有 30 段，佔轉錄時間 15%。
    hotwords 的好處沒量過：74 段裡 Omni 聽到含 hotwords 詞的只有 2 段。細節見
    [`docs/faster-whisper-customization-plan.md`](docs/faster-whisper-customization-plan.md)「第三輪」。起因〔Harrison 2026-10-27〕：
    > 「啊你說現在 fw 幻覺可能是 prompt 造成的嗎？這有點嚴重，有空可以先評估後確認要不要處理，畢竟可能在純虧損」

    - 2026-12-05 離線盤點〔實測〕（`experiments/post_d31_hotwords_audit.py`，唯讀查 `history.sqlite3` 6,237 段）：
      D31 生效（`2026-10-26T09:41Z`）後共 464 jobs、1,508 段（3.61 小時），慢段（`>1.5s`）從 D31 前的 `1.40%`（佔轉錄時間 `8.13%`）降至 **`0.13%`**（2/1508，佔 `0.72%`），`fallback_exhausted=0`、`prompt-echo=0`；7 個 hotwords 在 D31 後已採用段只出現 **`6/1508 (0.40%)`**（只有 `待辦:4`、`清單:3`，其餘 5 詞皆 0 次，`聲學` 全庫 6,237 段 0 次），同時仍有同音誤寫 `待辦->代辦` 等 4 例。已匯出這 6 段的無逐字稿索引（`data/logs/review/hotwords_audit/`），待 Harrison 決定直接刪／精簡或等有 GPU 時補跑這 6 段的有無 hotwords A/B
    - 2026-12-09 Harrison 問〔Harrison 2026-12-09〕：「欸，我怎麼記得熱詞會影響能力？所以後來都在搞前後處理方面的？這有記錯嗎？或你說的就是要實驗這問題看加一個有沒有差？或用後處理的？」
      對照紀錄〔文件〕：D8（2026-06-17，6 種設定 × 5 段）短詞 hotwords「最安全，微小改善」、長句有害，所以只放短詞；
      標點與繁體改走 initial_prompt 加後處理是 D4、D5、D6 的事，不是因為 hotwords。2026-10-27 第三輪查到短段幻覺的迴圈大半跟 hotwords 有關，
      D31 之後那類段幾乎沒了。所以記得的「會影響」是對的（長句會傷、短段會回吐），現在的問題是短詞的好處沒被量過、而這些詞很少講到。
      要回答的就是「加跟不加有沒有差」；「待辦→代辦」這種同音錯字也可以改用後處理的替換表，不靠 hotwords〔建議〕
22. 〔結案（不展開，重議條件見規格）〕**Nemotron 3.5 Transcribe 試跑，暫緩**（2026-10-30；2026-11-04 試 gold 後不展開）。NVIDIA 新的 34B（啟用 4.3B）離線 ASR，有指令控制轉錄與 MTP 加速。
    雲端 OpenRouter 這個模型對所有音訊回 400（provider 端壞了）；本機最小要 24 GB VRAM、NVFP4 只支援 Blackwell、官方 GGUF 還沒公開。
    恢復條件、重跑指令與要看的事見 [`docs/faster-whisper-customization-plan.md`](docs/faster-whisper-customization-plan.md)「候選模型：Nemotron 3.5 Transcribe」〔Harrison 2026-10-30〕：
    > 「那先暫緩，你記著就好，這邊收工」
    2026-11-04 雲端恢復，gold 7 段錯字率 47.0%（FW 1.8%）：2 段輸出英文翻譯，扣掉後仍是 5.6%（FW 0.9%），不展開〔Harrison 2026-11-04〕：
    > 「嗯，那應該沒料，你紀錄一下就可以了」
23. 〔結案〕**LFM3-Audio-2B 試跑，不展開**（2026-11-11）。LiquidAI 的 2B 端到端音訊語言模型，本機 `.venv-lfm3`（transformers 5.x）跑 gold 7 段：
    錯字率 9.2%（FW 1.8%），7 段裡 6 段比 FW 差；system prompt 改寫成 Traditional Chinese／zh-TW／Taiwanese Mandarin 仍全是簡體、錯字率 9.0–10.0%。
    結果、指令與重議條件見 [`docs/faster-whisper-customization-plan.md`](docs/faster-whisper-customization-plan.md)「候選模型：LFM3-Audio-2B」。
    助手建議不展開後〔Harrison 2026-11-11〕：
    > 「好喔，那就可以紀錄跟收工了。」
24. 〔結案〕**Cohere Transcribe 2／Nano 與 Gemini 4 Hydrogen 試 gold**（2026-12-08）。gold 7 段錯字率 FW 1.8%、Gemini 4 3.0%、
    Cohere 2B 4.5%、Nano 8.0–8.2%，但這組數字被 gold 的寫法拉向 FW（第 25 項）。速度：FW 各長度 0.24–0.42 秒，Nano 只在 5 秒以下快 0.03–0.07 秒，
    2B 全面較慢。結果、指令、ZDR 放寬範圍與重議條件見 [`docs/faster-whisper-customization-plan.md`](docs/faster-whisper-customization-plan.md)
    「候選模型：Cohere Transcribe 2／Nano」。〔建議〕不換 production、Nano 不當預覽、2B 與 Gemini 4 留作重做 gold 的候選聽者。Harrison 接受〔Harrison 2026-12-09〕：「24 項的接受你說的」
25. 〔進行中〕**gold 改版：區分錯誤與寫法偏好，讓之後的模型評估站得住**（2026-12-08）：五點做法 Harrison 2026-12-09 同意，
    起因、原話與〔建議〕搬到 [`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md) §3.4.1。
    2026-12-09 夜間任務做完第 1–4 步（B1），結果見 [`docs/nightly/2026-12-09_gold改版與全log偵測/`](docs/nightly/2026-12-09_gold改版與全log偵測/)
26. 〔排定：另開對話〕**FW 即時預覽的策略**（2026-12-08，Harrison 之後另開對話做）。說話中就先出字、說完再換成正式結果。不能用推測解碼：草稿要跟 FW 同一套 tokenizer。
    〔建議〕Cohere Nano 不適合，依據：中文錯得多、長片段比 FW 慢（第 24 項），非串流模型只能對變長的音訊反覆重跑。
    Harrison 原本問 Nano 能不能當草稿模型，看完說明後把這項排成待辦〔Harrison 2026-12-08〕：
    > 「如果你說沒有即時串流，所以理論上那種預覽應該是要去找有即時串流的模型才比較好用嗎？」
    > 「那即時預覽，你可以幫我測以及分析該怎麼用 fw 來即時預覽的策略嗎？阿要不這待辦好了，你將這對話有關的這階段做完，其他的我開新的對話弄」

    可接的線索：FW 每次呼叫 0.24–0.42 秒、幾乎不隨長度變（Whisper 補到 30 秒視窗，第 24 項的速度表）；
    `experiments/experiment_nemotron_streaming.py` 測過 Nemotron 原生串流（模型 `nvidia/nemotron-3.5-asr-streaming-0.6b` 還在 HF 快取）
27. 〔排定：這個對話，gold 改版的討論告一段落後〕**浮動字幕條 2026-12-07 留下的建議**（原本只記在 [`docs/roadmap.md`](docs/roadmap.md) D 線，規格見
    [`docs/ui-architecture-plan.md`](docs/ui-architecture-plan.md)）。Harrison 2026-12-09 的回覆：
    - 被捨棄的段在字幕窗暫時顯示灰字說明：還沒實作（`濾N` 標記 12-07 拿掉後就沒有任何顯示）〔實測〕。
      〔Harrison 2026-12-09〕：「嗯對，捨棄的顯示，目前是還沒有實裝這個功能嗎？」
    - 停頓時波形逐漸變暗、暗到底即切段：要做出來給他看效果〔Harrison 2026-12-09〕：「模型你可能做做看，我看看效果」
      〔補註：「模型」助手理解為「波形」，待確認〕
    - 主題／造型只留一組：〔Harrison 2026-12-09〕「主題有差嗎？還是說你預設我目前選的就好？還是你會建議刪嗎？我忘記當時怎麼說了」。
      12-07 的原話是「選項太多是確實」。〔建議〕刪到只剩 `smoke`＋`pill`，依據：每多一組，DPI、淡入淡出、深淺背景都要各驗一次，Harrison 只用這組
    - 長條常駐（平常淡色、懸停才恢復）〔Harrison 2026-12-09〕：「常駐是說淡色，然後懸停才恢復，可能是為了好看？或是因為當時有些動畫或狀態我沒有覺得很合理，但我忘記現在有沒有改善了」。
      用途 Harrison 自己也不確定；12-07 改了淡入淡出與固定寬度，可能已解決當時覺得不合理的地方。〔建議〕先用現在的版本，覺得還想常駐再做
    - 工作台測試偶發失敗（伺服器回 403 時沒讀完請求本文就關連線）：純 bug，直接修
28. 〔待 Harrison 決定：草稿已備〕**README 改版**〔Harrison 2026-12-09〕：「然後講到 github 的話要不要更新 readme 改得比較正常一點？我記得當時我沒有花時間修，好像可以改版嗎？」
    〔實測 2026-12-09〕README 最後改在 2026-09-01，跟現況有落差：標題仍是「ASR Input」（repo 已改名 `zhtw-voice-typing`）；
    「實驗數據都在 CLAUDE.md」（現在在 `docs/decisions.md`）；「143 筆真實短音訊，人工標註」（實際是 Claude 判讀、Harrison 沒複核，見 `docs/asr-benchmark-proposal.md` §2.3 `short-143`）；
    沒提浮動字幕條與工作台、D29–D32。照 CLAUDE.md「對外文件的寫法」，大段改寫先給草稿，不直接 commit。
    2026-12-09 夜間寫好草稿（284d238，未動 README.md），待決項見該夜 report
29. 〔結案：段層級訊號分不出錯段，改走字層級候選（第 30 項）〕**全 log 的訊號：從現有資料找出有用的訊號，新訊號開始記進紀錄**。不重跑全 log，重點是現有資料的收益；
    Harrison 的原話與步驟見 [`docs/nightly/2026-12-09_gold改版與全log偵測/plan.md`](docs/nightly/2026-12-09_gold改版與全log偵測/plan.md) B3。
    結果〔實測 2026-12-09〕：202 段日常裁判標籤上錯段主要跟段長走，decode 訊號分不出（`docs/error-labels-plan.md` 7.7）
30. 〔已上線，待使用回饋〕**介面標出沒把握的字、點了給候選**（類似 Apple 語音輸入），原話與評估範圍見同一份 plan B9。
    2026-12-09 做成 D34（預設開）；用幾天後跑 `scripts/candidate_usage.py` 看保留／採用／改寫比例再決定去留
31. 〔不活躍：Harrison 有興趣時才開〕**合成語音與辨識的雙向循環**（隔壁 `chimera-vocal-synth-play`）〔Harrison 2026-12-09〕：
    「但是我是覺得這個循環有機率不會轉起來啦。反正就是先作為一個可選的方案，或者是方向性的。選擇之一之類的。」
    中文 TTS 現況與本機可用的 Spark-TTS 見同一份 plan「不排進這場」；gold 裡合成語音的定位見 `docs/asr-benchmark-proposal.md` §3.4 第 5 點

## H 來源家族

2026-10-22 開線，規格見 [`docs/source-families-plan.md`](docs/source-families-plan.md)（目的、現況、方法草案、驗證方式），
狀態見 roadmap「H — 來源家族」。開線〔Harrison 2026-10-22〕：
> 「可以開一個主線來做這個嗎？在待辦清單弄一組別，將有關的併入一起討論？」

下面是跟「哪些來源不獨立」有關、原本散在別處的項目，併到這裡一起討論；原處留一行指過來。

1. ~~**先試算**~~：2026-12-05 完成〔實測〕（`src/asr_input/eval/families.py`、`experiments/source_families_trial.py`），結果記進 [`docs/source-families-plan.md`](docs/source-families-plan.md) 第 8 節。排除兩方皆正確段落、以外部音訊裁判 `om_cloud` M1 為參考時，`fw–fr` 距離 0.218、`qw–f3` 距離 0.413（`kappa=0.894`），顯著小於異廠錨點（`>= 0.786`），在切點 0.60 穩定分出 `fw+fr | qw+f3 | aa` 三族；另留一法需排除分身 `fr` 以免兩票劫持參考。Harrison 採納〔Harrison 2026-12-09〕：「嗯，分群可以」
2. 〔結案〕**F3（fish-audio）要不要併入 Qwen 家族投票**：2026-12-09 隨第 1 項採納，投票時 `qw+f3` 算同族。原本：原本在階段 3 第 11 項第一點。現行規則判同族，但兩者的關係沒查證
   （[`docs/error-labels-plan.md`](docs/error-labels-plan.md) 9.8「F3 跟 QW 不像獨立」）
   同族要有統計證據才能在投票上差別對待〔Harrison 2026-10-23〕：「家族嗯，但你只有猜測同一族目前，要實際偏袒前需要有證據統計。」
3. 〔待資料〕**音訊裁判 qwen-omni 跟 Qwen3-ASR 算一族一票**：2026-10-22 夜間任務的〔建議〕。第 1 項的試算沒有 qwen-omni，要照同樣方法算過才能定（Harrison 10-23：偏袒前要有統計證據）
   （[`docs/nightly/2026-10-22_音訊裁判層級逗號/report.md`](docs/nightly/2026-10-22_音訊裁判層級逗號/report.md)「要 Harrison 判斷的事」第 3 條）
4. **三來源的獨立性限制**：FW production 與 FW `temperature=0` 同一模型，共同偏誤可能一致（階段 3 第 7 項）。
   在本線當「必須同族」的錨點
5. 〔本輪暫緩：gold 要用雲端模型當共識來源時接回〕**本機音訊 LLM 當候選來源**：規劃與 2026-10-22–23 的實測原文已搬到
   [`docs/source-families-plan.md`](docs/source-families-plan.md) 第 9 節。現況：Gemma 4 E4B 開發集沒過，不當第二裁判；
   本機 Qwen3-Omni 主見 N 誤報 5/80、P 抓到 393/400；兩段式審核（本機掃、只把報出的段送雲端）是〔建議〕，Harrison 說晚點確認
6. **層級指標改進**（階段 3 第 15 項）：投票規則要吃本線的族對照表；指標本身怎麼改仍在第 15 項討論，不搬過來
7. 〔併入第 5 項〕**本機 Gemma 4 跑音訊裁判開發集**：結果與後續（Qwen3-Omni、驗證集、雲端費用估計）見規格第 9.2 節

接回點（2026-12-09）：
- 這個對話在做第 25 項（gold 改版），接著是第 15 項的規則逐條重審、第 27 項（浮動條）
- 2026-12-05 兩場自動任務的結果見 [`docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/report.md`](docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/report.md)、
  [`docs/nightly/2026-12-05_浮動字幕與操作介面/report.md`](docs/nightly/2026-12-05_浮動字幕與操作介面/report.md)；介面 12-05 已 commit，12-07 Harrison 實機試用後再修過一輪
- H 線本輪暫緩：兩段式審核與雲端驗證的 gold〔Harrison 2026-10-23〕「嚴格來說我還是會想要弄一個 gold 是有雲端驗證的，但先暫緩」。
  gold 改版（第 25 項）若要用雲端模型當共識來源，就是接回這條的時機

## 其他長期線

A／B／C／G 的狀態與前置見 [`docs/roadmap.md`](docs/roadmap.md)「狀態標示」表。近期沒有排：

- **A 評測基礎**：骨架已上線（`src/asr_input/eval/` + `scripts/run_benchmark.py`），gold 走階段 3 第 7 項的審核；
  dashboard 與 P95／VRAM 收集未做。規格見 [`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md)
- **B ASR／CT2**：A baseline 凍結後，先跑解碼參數與 fallback 決定性，再評估 compute type、dynamic batching 與 diagnostics
- **C VAD／音訊**：依 [`docs/vad-experiment-plan.md`](docs/vad-experiment-plan.md) 執行 E0–E6，評估方法照階段 3 第 8 項
- **G macOS**：Phase 0 已於 2026-09-03 完成，Phase 1 起需要實體 mac。規格見 [`docs/macos-port-plan.md`](docs/macos-port-plan.md)

- 〔未排〕**Codex 留下的方向提案**（2026-12-09 從階段 2 移過來；還沒評估，也沒問過 Harrison 要不要評估）：
  摘要：Codex 約 2026-08-10 留下、從未提交也未經 Harrison 確認的方向提案（2026-10-12 清理 worktree 時只保留摘要，
  原文已隨 worktree 刪除）。提案者是 Codex〔推測〕，依據：提案只存在 Codex 的 worktree、從未提交（2026-10-12 清理時看到的）
  - A 線第一版 baseline 先用真實失敗案例（fallback、卡住、空輸出、漏段、爆量重複）量 severe-error、recovery、
    P50/P95、RTF、VRAM；文字品質只用 20–40 段小型 sentinel 當護欄，完整 gold 不擋工程 baseline。
    方向和 Harrison 2026-10-12 說的耳朵只當校驗或抽樣、「不要當作必經的阻礙」一致（roadmap「已確立共識」）
  - B 線可提早建立 faster-whisper 研究用 checkout，先做 diagnostics 與原始碼對照，不必等 A 線先證明有 bug；
    只有「產品正式依賴 fork」才需要 A 線的 benchmark 證據
  - 這次唯一補進 `main` 的成果是 [`docs/faster-whisper-source-map.md`](docs/faster-whisper-source-map.md)
    （原始碼閱讀結果），並在 2026-08-02 batched 比較結果加上「條件不對等」的補註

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
- 各項開頭標狀態（定義見檔首）。另開對話做的事也列在這裡；暫緩要分「本輪暫緩」與「不活躍」〔Harrison 2026-12-09〕：
  「欸，現在就是另外開，你不應該把另外開獨立成待辦事項清單以外的東西，我覺得你的分法我無法理解，暫緩的你應該要區分說是該對話暫緩還是長期不提」
