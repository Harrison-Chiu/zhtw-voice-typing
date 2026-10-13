# 夜間任務計畫：2026-10-14 紀錄品質排查

做法照 `nightly` skill 與 CLAUDE.md「自動任務」；這份只寫跟上一場
（[`2026-10-13_紀錄原則與階段3/plan.md`](../2026-10-13_紀錄原則與階段3/plan.md)）不同的地方。
compact 或被心跳接回來時，先讀這份，再讀同資料夾的 `progress.md`，對照 `git log` 從下一項接著做。

## 狀態

2026-10-14 00:45 定稿，等 Harrison compact 後開跑（設心跳、建 `progress.md`）。

任務清單只放 Harrison 審過的項目〔Harrison 2026-10-13〕：
> 「今天的夜間自動任務你也開一個資料夾並佈置他的任務清單。不要隨意亂寫任務進去，我……審查過的才可以加入這樣子。」

清單是 Harrison 2026-10-14 確認的〔Harrison 2026-10-14〕：
> 「匯入，那 5 點也列進今晚的排查，預計五點前收工」

## 主題

排查上一場夜間任務的紀錄（`progress.md`、`report.md`）為什麼寫得不好〔Harrison 2026-10-13〕：
> 「因為簡單來說就是昨天的自動執行任務的記錄檔案你也知道寫得不好嗎？那我有點想要來排查錯誤。當然實際上我也知道，最可疑的應該就是 claude.md 目前還是寫得不太好，但要不要現階段修改還未決定」

起因是 Harrison 讀 report 時對不上他記得的安排：上一場計畫的 B6 寫明用 kNN 與 isolation forest，實際也做了，
但 report 只寫「兩法」〔實測〕（對照上一場 `plan.md` B6 與 `report.md`「各項結果」表）。
2026-10-14 對話中主代理比對計畫、進度與報告，另找出下面「任務清單」第 2–6 項。

## 範圍與收工

- 類型：有截止目標。下面各項做完就收工
- 收工時間：2026-10-14 05:00〔Harrison 2026-10-14〕「預計五點前收工」
- 停止條件（任一觸發就收在斷點、寫進度、刪心跳、寫 `report.md`）：過了 05:00；清單做完；用量到預留線
  （照 nightly skill，含 05:00 的那個五小時視窗留 30%，之前的視窗留約 5%；開跑時用 `get_usage` 看重置時間再定）
- 「排查」的範圍是找出每一項為什麼會發生、證據在哪、跟哪條規則或做法有關。
  沒做完的工作（例如補覆核、補 D15 交叉檢查）不在範圍內，沒被審過，不補做；要補的列進 report 給 Harrison 決定
- CLAUDE.md、nightly skill、`scripts/prompts/` 都不改。查到可能的改法寫成〔建議〕放進 report，
  依據：Harrison 說 CLAUDE.md「要不要現階段修改還未決定」，nightly skill 要改先跟他討論（skill 本身的規定）

## 任務清單

1. **記憶情境驗證**：專案外的記憶資料夾（`~/.claude/projects/D--Harrison-code-test-asr-input/memory/`，36 份）
   刪除前，用子代理跑情境題，確認記憶內容都已寫進 repo、只讀 repo 就答得出來〔Harrison 2026-10-13〕：
   > 「然後記憶你說目前還沒有安排紙袋〔補註：「子代理」〕裡的重新情境驗證嗎？那顯然就是驗證過後才刪之類的」
   - 參考：10-12 有一組 13 題情境題（`docs/worklog-2026-10-record-principles.md`「CLAUDE.md 驗證測試」），
     但那組測的是 CLAUDE.md 改寫前後，不是逐份記憶，題目也只在舊 session 的 scratchpad。上一場 A8 的去處核對
     （同檔「段 4 前的去處核對」）只到關鍵字層級。所以題目要新寫：每份記憶至少一題，母體由腳本列出記憶檔清單
     （2026-10-14 資料夾內 36 個檔），筆數可核對
   - 子代理只能讀 repo，不能讀記憶資料夾（不然驗不到）；主代理拿記憶原文對答案
   - 題目與提示存 `scripts/prompts/`，結果寫明範圍、題數、答對數，標〔實測〕
   - 記憶資料夾今晚不刪，結果給 Harrison 決定
2. **記憶核對的把握被寫高**：上一場 `progress.md`「早上要看」寫「只做到關鍵字層級的核對」，`report.md` 寫成
   「33 份在 repo 有對應」，限制沒帶過去。查從 progress 到 report 的哪一步掉了，以及有沒有規則要求帶上限制
3. **主代理沒複查所有判有錯的題**：上一場 `plan.md`「審核與查證的方法」寫「子代理判為有問題的全部複查」，
   實際候選組判有錯 12 題，只覆核了落在 20% 抽樣裡的；report 沒寫這個落差。查為什麼沒照計畫、為什麼沒回報
4. **D15 那 143 筆的交叉檢查沒做**：B6 計畫有、progress 與 roadmap 有記，report 沒寫。查 report 的內容是怎麼挑的
5. **三個模型交叉比對的數據沒進 report**：三來源的分歧（候選 1.69 vs 對照 0.08）、各來源被判有錯的比例
   （production 16%、fw_pinned 21%、qwen 3%）只在 progress。查原因（同第 4 項）
6. **轉 FLAC 後盲聽包的路徑壞掉**：2026-10-13 晚上對話中，舊逐段 wav 轉成 FLAC 並刪掉 wav 後，
   `data/logs/review/candidates_listen_2026-10-13.json` 有 11 段還指向 `.wav`，B7 母體檔 213 段同樣。
   2026-10-14 已改成 `.flac` 並驗證 24 段可讀（原檔備份在 `data/logs/backup/`）。查轉檔時為什麼沒查到其他引用音檔路徑的檔案

第 2–6 項的共同材料：上一場的 `plan.md`、`progress.md`、`report.md`，當時的 CLAUDE.md（`git show <commit>:CLAUDE.md`），
nightly skill（`~/.claude/skills/nightly/`），對話紀錄（`~/.claude/projects/D--Harrison-code-test-asr-input/*.jsonl`，
上一場約 2026-10-13 03:44–05:30 台灣時間，jsonl 的 timestamp 是 UTC）。第 6 項的對話是這份計畫寫成時的同一個 session。

## 邊界

- CLAUDE.md「自動任務」的邊界照舊。今晚的項目只讀檔、派子代理，不用 GPU、不寫主資料庫〔推測〕依據：清單沒有要跑模型或改資料的項目
- progress／report 進 repo，不抄逐字稿與記憶內容裡的個人資訊；含這些的產物寫進 `data/logs/`
- 可以階段性 commit，不 push
