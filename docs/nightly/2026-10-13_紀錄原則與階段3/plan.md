# 夜間任務計畫：2026-10-13 紀錄原則整理收尾與階段 3

本專案第一場照 `nightly` skill 跑的自動任務，所以這份寫完整；之後每場的 plan 只寫跟這場不同的地方。
compact 或被心跳接回來時，先讀這份，再讀同資料夾的 `progress.md`，對照 `git log` 從下一項接著做。

階段 2 的定案、追溯結果與原文都在 `docs/worklog-2026-10-record-principles.md`，本檔不重抄，用到時去讀。
夜間做計畫外的調整時，寫進 `progress.md` 並附理由。

## 範圍與收工

- 類型：有截止目標。下面 A、B 兩組做完就收工；做不完的照順序留到下一場
- 保底收工時間：2026-10-13 09:00〔Harrison 2026-10-13〕
  > 「嗯好，0900，我猜應該不會這麼久啦，啊，還是說排，你看 todo ，把階段三跟數據分析的拿進來」
- 停止條件（任一觸發就收在斷點、寫進度、刪心跳、寫 `report.md`）：
  1. 過了 09:00
  2. A、B 全部完成
  3. 用量到預留線：照 nightly skill，最後一個五小時視窗之前每個視窗留約 5%，最後一個視窗（含 09:00 的那個）留 30%
     〔Harrison 2026-10-13〕「上限照舊，最後一視窗多少的，你看 nightly skill 的寫法」。
     〔實測〕開跑前（03:44）`get_usage`：五小時已用 15%、06:10 重置；週用量 47%、10-15 05:59 重置。
     所以 06:10 之前的視窗留 5%，06:10–11:10 那個是最後一個視窗，留 30%
- 不另開分支，直接 commit 到 `main`（CLAUDE.md「分支與回退政策」：文件改寫、單一明確功能）

## 授權與邊界

Harrison 2026-10-13 的回覆（原文照錄）：
- 「嗯對，所以檔案都你直接改，有問題我再改，嘿，應該是不會輕易 revert 啦」〔Harrison 2026-10-13〕
- 「嗯，記憶早上確認」〔Harrison 2026-10-13〕
- 「嗯，你可以階段性 commit 讓我有修改紀錄可以讀，啊不用 push 沒錯」〔Harrison 2026-10-13〕
- 「嗯，不用等我，畢竟是夜間自動任務嘛」〔Harrison 2026-10-13〕

所以：
- 檔案直接改，不先出提案（推翻工作檔第 43 行「每段先出修改提案」）。一檔一 commit，階段性 commit，不 push
- 專案外的記憶資料夾（`~/.claude/projects/D--Harrison-code-test-asr-input/memory/`）今晚不刪，只核對每份的去處列成清單
- 判斷不了就選保守做法，記進 `progress.md` 的「早上要看」，不停下來

有具體風險根據的邊界：
- repo 公開。`experiments/results/`、`data/logs/`、`data/test_audio/` 不 `git add`；含逐字稿的產物只寫進這幾個目錄。
  本資料夾的 progress／report 進 repo，只寫統計與結論，不抄逐字稿（CLAUDE.md「重要記事」）
- `~/.codex/worktrees/c2d4/` 與 `data/logs/orphan_c2d4_2026-08/` 不刪（CLAUDE.md「重要記事」；併入驗證後也留給 Harrison 決定）
- 寫主資料庫 `data/logs/history.sqlite3` 之前先備份。依據：備份是唯一的回退手段，git 管不到
- 不改 `config.yaml` 既有值。依據：Harrison 早上會直接用 tray
- tray 已由 Harrison 關閉、交給這場使用（「tray 給你了」），收工時維持關閉，不替他重開；開跑時先確認行程已不在

## 環境

- `.venv`（Python 3.12），一律 `uv run` 或 `.venv/Scripts/python.exe`；印中文設 `PYTHONIOENCODING=utf-8`
- 〔實測〕`.venv` 有 scikit-learn 1.9.0、soundfile（libsndfile 1.2.2，可讀 FLAC）
- 子代理拿到的是 session 開場載入的 CLAUDE.md（工作檔「CLAUDE.md 驗證測試」），所以給子代理的提示要把定稿規則抄進去

## 順序與理由

先 A 後 B。理由〔推測〕：B 會產生新紀錄（資料庫併入、掃描結果），要照 A 定稿的規則寫；
B 也會改 TODO 階段 3，A6 會整份改寫 TODO，先 A 才不會改兩次。

### A. 階段 2 收尾（段 2＋3 與段 4 準備）

細節以工作檔「來源追溯 v3 討論」為準（推翻清單在該節開頭）。

- **A1** 開 `docs/rule-sources.md`：CLAUDE.md 各節工作規則的 Harrison 原文，每條規則一個標記、原文寫在標記旁。
  CLAUDE.md 各節開頭指向對應段落。原文來源：工作檔「原文」一節、對話紀錄（大量閱讀交給 Haiku 子代理，主代理只讀回報的位置驗證）
- **A2** 寫 `scripts/prompts/verify-source-tags.md`（查所有標籤，規則抄進提示），派 Haiku 全量查 CLAUDE.md、TODO、roadmap、
  規格文件既有標記並帶回原文，中途不停。結果標〔實測〕附範圍
- **A3** 直接寫 `docs/decisions.md`（D1–D25，清洗重寫，不出草稿）。格式與要修正的事實見工作檔「段 2a」
- **A4** CLAUDE.md：決策段改成「有決策請讀 `docs/decisions.md`」＋日常會碰到與專案核心的重點；繁中段併進 D6；
  換掉「踩坑」；Python 環境／src layout／程式碼風格併一行指向 `pyproject.toml`；收尾流程 B 組加「查本階段 commit 改到的所有標籤」；
  職責表加 `docs/decisions.md`、`docs/rule-sources.md`、`docs/nightly/`；加「自動任務」一節（見下方「寫進 CLAUDE.md 的慣例」）
- **A5** `tests/data/short_segment_cases.json` provenance 改成實情（Claude 在 2026-09-01 夜間任務判讀，Harrison 未複核），跑 pytest
- **A6** roadmap、TODO、規格文件：舊標籤換新、E 線與 D14 重複的只留 D14、roadmap:110 與 D24 的衝突、roadmap:261「踩坑」、
  加離群偵測主題（工作檔「待放進 roadmap 的新主題」）、TODO 階段 3 照工作檔第 125 行的順序、night-plan 兩份開頭加歷史快照註記
- **A7** 用新的收尾步驟查今晚 A 組 commit 改到的所有標籤（Haiku，同一份提示）
- **A8** 段 4 準備：逐份核對 36 份記憶的去處列清單（不刪）；CHANGELOG 補條目。工作檔等 Harrison 早上確認記憶後才刪

走錯的訊號：子代理回報的原文跟主代理重讀的對不上 → 該條改用主代理自己讀到的，並在 progress 記下；
某條決策查不到原文 → 標 `〔原則實行前來源遺失〕`，影響方向的列進「早上要看」。

### B. 階段 3（TODO 階段 3，順序照工作檔第 125 行，Harrison 2026-10-12 定；FLAC、審核、D 線是 10-13 加的）

開跑前 Harrison 的回覆（原文照錄）〔Harrison 2026-10-13〕：
> 「行，我關 tray」「flac 切，你就跟 log 一起弄」「欸？裁核？你是原本打算不做嗎？」「tray 給你了」
> 「畢竟像 haiku 的掃描你有概念要怎麼做嗎？是有科學性的喔，不是丟給他就完工的喔，有概念吼？」
> 「自動後要做的你也要標，或是我驗收什麼的後續有啥你也要規劃進去，至少你要知道你做的方向目的之類的」

所以 tray 已關、GPU 可用，「不跑 GPU」那條邊界撤銷。每項寫出目的，驗收與後續見下方「早上驗收與後續」。

- **B1 併入 c2d4 的 155 個孤兒 job**。目的：08-05～08-12 的資料回到主庫，之後的掃描與審核才完整。
  先確認讀取端（審核佇列、重跑腳本、檢視器）能讀那 45 個 `.flac`；備份主庫；寫併入腳本（`scripts/`），
  id 衝突時不覆寫主庫既有列；併完逐表比對筆數、抽查內容與音訊可讀。孤兒資料夾不刪
- **B2 匯入 2026-08-12 以前的舊 log**（`data/logs/sessions/` 865 個、`transcripts.jsonl` 1391 行），用既有的
  `scripts/import_legacy_logs.py`。目的同 B1。先在備份副本上試跑看筆數與重複，再跑主庫
- **B3 FLAC 切換**。目的：音訊佔空間，FLAC 無損。照 Harrison「flac 切」，直接寫 FLAC 或背景轉換由我定：
  先量 30 秒音訊的編碼耗時，夠小就在寫檔處直接寫 FLAC（少一個背景元件），理由記進 `docs/decisions.md` 新條目。
  既有 wav 用 `storage/flac_archive.py` 的安全轉檔，逐檔驗證解碼後樣本完全相同；原 wav 搬到
  `data/logs/wav_backup_2026-10-13/`，不刪，由 Harrison 早上決定。所有讀音訊的地方（審核佇列、重跑腳本、檢視器、
  `enforce_audio_budget()`）都要能讀 `.flac`，補測試
- **B4 CLI 版也寫進 `history.sqlite3`**（目前只寫 `transcripts.jsonl`）。目的：兩個入口的紀錄在同一處。補測試
- **B5 錯誤掃描**：`scripts/scan_error_candidates.py` 跑全庫（含併入的），結果在 `data/logs/review/`（gitignore）。
  目的：給 B6、B7 的候選與對照組
- **B6 離群偵測分析**（照 nightly skill `experiments.md`）。目的：Harrison 要不用人工標、要快的找錯方法
  （工作檔「待放進 roadmap 的新主題」）
  - 問題：kNN 距離、isolation forest 挑出的離群段，跟既有訊號（B5、絕對轉錄秒數）重疊多少，有沒有挑到既有訊號漏掉的段
  - 特徵：轉錄秒數、音訊長度、每秒字數、avg logprob、no_speech_prob、壓縮比、重複率等（有欄位才用）
  - 先寫預期：離群段應該大量落在既有訊號已標的段；若幾乎不重疊，代表特徵在抓別的東西（例如講話方式），要讀實際輸出才能判斷
  - 離群不等於錯誤；是不是錯誤交給 B7 判斷，本項只寫「挑到什麼、跟誰重疊」
- **B7 AI 主裁審核**（TODO 階段 3 第 2 項）。目的：取代「人工裁決是必經關卡」，人耳只抽樣校驗
  （Harrison 2026-10-12，見 TODO 階段 2）。細節原本待討論，今晚的做法見下方「審核與查證的方法」。
  雲端第三方來源不做：音訊會外送，要 Harrison 同意（TODO 階段 3 第 2 項）
- **B8 D 線腳本驗收**（TODO 階段 3 第 4 項，情境 3 連續 job、5 強制中斷後復原、7 退出／單一實例）。
  目的：補驗後把 D 線列為不活躍。tray 會出警示音，Harrison 在睡覺：先查 config 能不能不出聲地跑，不行就留到早上
- 不做：FLAC 以外的 TODO 項目都在上面；D 線以外的 roadmap 路線不動

走錯的訊號：
- B1／B2 併入後筆數對不上 → 用備份還原，記下原因，跳過所有寫主庫的項目，先做 B4、B6（用現有資料）
- B3 有任何一檔解碼後樣本不同 → 停止轉換，已轉的保留 wav 原檔，記下
- B7 的陽性對照抓不到（見下）→ 審核結果不採信，只交出方法與失敗紀錄

## 審核與查證的方法

子代理是量測工具，不是答案。共通做法：
- **母體由腳本列舉**，不讓子代理自己找範圍。例：A2 的標記清單用 grep 產生、編號；B7 的段清單由 B5／B6 產生。
  這樣「有沒有漏」可以由筆數核對
- **埋陽性對照**：混進答案已知的題目，子代理不知道哪幾題是。抓不到對照，就不能信它其他題的「沒問題」
- **主代理複查**：子代理判為有問題的全部複查，判為沒問題的依固定種子隨機抽一部分複查，算出兩者一致率
- **提示存檔**：存 `scripts/prompts/`，結果寫明範圍、筆數、對照結果、一致率，標〔實測〕

A2 標記查證：
- 母體：CLAUDE.md、TODO、roadmap、規格文件裡的 Harrison 標記與舊標籤，腳本列成編號清單，分批派 Haiku
- 每題回報：原句位置、照錄的原文（保留猶豫字句）、判定（一致／結論超出原句／歸屬錯／找不到）
- 陽性對照：約 5 題改過的假標記（改字、改歸屬、改日期），混在清單裡
- 複查：非「一致」全部；「一致」抽 20%

B7 AI 主裁：
- 三來源照 Harrison 挑的：production（資料庫既有文字）、FW `temperature=0`、Qwen3-ASR 1.7B，用
  `experiments/preannotate_review_queue.py` 重跑。先拿幾段 smoke test 估 GPU 時間，再定樣本量
- 樣本：B5 候選 ∪ B6 離群 ∪ 對照組（沒有訊號觸發、依時長配對抽樣）。對照組用來估漏抓
- 遮蔽：裁判看到的三份文字打亂順序、匿名成 A/B/C，不告訴它哪份是 production；不給訊號，避免裁判只是附和訊號
- 兩個 Haiku 獨立裁判（順序各自打亂），算一致率（Cohen's κ）；兩者不一致的判「無法判斷」
- 陽性對照：production 已經 `hallucination-rejected` 的段、D15 裡明顯的幻覺（例：hotwords 回吐）。
  陰性對照：三來源完全一致的短句
- 先寫預期：訊號標過的段「有錯」比例應高於對照組；若沒有，訊號或裁判至少一個沒用，兩種都要寫進報告
- 交出人耳抽樣包：依裁判結果分層隨機抽（有錯、可用、無法判斷各數段），不附裁判結論（盲聽），
  列 job／段 id 與音訊位置。Harrison 聽完的結果就是裁判準確度的估計
- 逐字稿只放 `data/logs/review/`；report 只寫統計

## 早上驗收與後續

Harrison 要看或動手的（report 會再列一次實際狀況）：
1. `progress.md`「早上要看」：判斷不了、用保守做法處理的項目
2. 記憶清單：確認每份記憶的去處，同意後刪資料夾（段 4）
3. 規則與決策的 diff：`docs/rule-sources.md`、`docs/decisions.md`、CLAUDE.md 決策段（挑了哪些當重點）
4. 人耳抽樣包（B7）：盲聽、標可用／有錯。結果回填後才知道 AI 主裁的準確度，決定能不能當審核主線
5. 確認資料：B1／B2 併入的筆數、B3 的 wav 備份資料夾，確認後再刪 wav 備份與孤兒資料夾
6. 段 4 收尾：刪工作檔、刪 CLAUDE.md「重要記事」的階段 2 那條
7. tray 維持關閉，要用時自己開

後續方向（依今晚結果決定）：
- 人耳抽樣的準確度夠 → AI 主裁成為審核主線，人耳只抽樣；不夠 → 看錯在哪類段，再決定加來源（含雲端，要同意）或改裁判方式
- 離群偵測有找到既有訊號漏掉的錯 → 特徵加進錯誤掃描；沒有 → 記下哪些特徵沒用
- 審核結果是 A 線 gold 與 E 線訊號 precision／recall 的輸入（TODO「下一個執行批次」第 5 項）
- C 線 VAD 歸因（TODO 階段 3 第 3 項）今晚不做，要等審核有可信的錯誤集

## 寫進 CLAUDE.md 的慣例（A4 一起加）

照 nightly skill `init.md`，本專案特有的部分：
- 放哪裡：`docs/nightly/YYYY-MM-DD_主題/`，`plan.md`、`progress.md`、`report.md`
- commit：可自己 commit，階段性 commit、一檔一 commit；不 push〔Harrison 2026-10-13〕
- 邊界：上面「有具體風險根據的邊界」
- 環境：上面「環境」
- 專案主檔：結論補到 `docs/roadmap.md`（狀態）、`CHANGELOG.md`（完成）、`docs/decisions.md`（決策）

## 心跳

`CronCreate` recurring，`7,37 * * * *`（避開整點半點），cron id 寫進 `progress.md`。指示原文：

> 夜間自動任務心跳。先跑 `date`。若已過 2026-10-13 09:00，或 `docs/nightly/2026-10-13_紀錄原則與階段3/progress.md`
> 記著已收工，就收工：刪掉這個心跳（CronDelete，id 在 progress.md）、確認 report.md 已寫。否則讀同資料夾的 plan.md 與
> progress.md，對照 `git log`，從下一個未完成的項目接著做，不重做已完成的；做完一項就 append progress.md。
