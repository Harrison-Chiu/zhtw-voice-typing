# 收工報告：2026-12-09 夜間任務（gold 改版與全 log 偵測）

2026-12-09 04:56 開跑，2026-12-10 07:00 收工。逐項過程見同資料夾 `progress.md`（索引在開頭），計畫見 `plan.md`。
本檔只寫統計與結論，不含逐字稿。commit 都在 main，沒有 push。

## 結論

- **上線、預設開的兩項**（都照 Harrison「很有把握就直接預設打開」的原則，理由與實測在 `docs/decisions.md`）：
  - D33 整段含停頓 29.5 秒上限，切點往回 3 秒找最安靜處：≥ 30 秒的段 23 → 0、強制切在講話中 23/24 → 0/28（重播 36 個錄音）
  - D34 候選字：beam 的其他假設標成可點選的候選（微調框、字幕窗提示、工作台）。採用文字不變；GPU 成本 p50 0.23%、p95 9.72%、顯存 ≤ +181 MiB
- **找錯的方向改了**：10-21 後 202 段音訊裁判標籤上，段層級的錯主要跟段長走，decode 訊號與字元 n-gram 都分不出錯段；改走字層級候選（D34）。
  候選標出錯段約一半，標出的段約三分之一有用得上的候選
- **log 盤點多數是「不必改」**：接縫 1,463 個沒有辨識重複；停頓長短跟 FW 段尾「…」無關（第 19 項不能靠拉長靜音門檻）；
  前段文字接 prompt 只救極短幻覺段；重錄配對 7 對、修正紀錄 0、簡體殘留 0、hotwords 多寫只在 D29 前、D31 後 log 品質全過、常錯詞只有寫法偏好
- **修了**：工作台偶發測試（回 401／403 前先讀完本文）；工作台首頁 token 的 inline script 語法錯誤（75d53fb 起就有，靠 cookie 才沒壞）

## 各項結果

| 項目 | 結果 |
|---|---|
| B1 gold v2 | 計分模組與 7 段答案完成。FW 在 v1 排第 1（1.8%）、v2 排第 9（2.8%），但答案靠多家共識、偏向多數，不下排名結論；5 個時間窗待聽（見下） |
| B2 FW 轉錄機制 | 30 秒是模型習性；≥ 30 秒的段都多轉一窗、轉錄時間加倍 → D33（`docs/faster-whisper-source-map.md` §7） |
| B3 全 log 訊號 | 段層級訊號分不出錯段（`docs/error-labels-plan.md` 7.7）；TODO 第 29 項結案 |
| B4 波形／略過提示 | 停頓時波形漸暗、字幕窗「略過 N 段（原因）」；螢幕鎖定沒截圖 |
| B5 工作台偶發測試 | 修前 1/3 失敗、修後 20/20 |
| B6 README 草稿 | `README_draft.md`，未動 README.md |
| B7 TODO 瘦身 | 633 → 285 行，四大項原文搬到規格文件，搬移時逐行比對 |
| B8 浮動條主題截圖 | 卡住：螢幕鎖定截不到圖。腳本已備 `experiments/overlay_screenshots.py --all-themes` |
| B9 候選字 | D34，預設開 |
| 片段檢索 | `scripts/find_segments.py`：依條件撈段，輸出只有 key 與秒數 |
| 來源標籤查證 | 今晚新寫 34 處，對照題 4/4 抓到，改 2 處（1b91640） |

## 要 Harrison 動手或判斷的事

1. **README 草稿**（`docs/nightly/2026-12-09_gold改版與全log偵測/README_draft.md`）：整份採不採用；標題與 repo 名用 `asr-input` 還是 `zhtw-voice-typing`；LGPL 注意事項那句要不要留
2. **gold v2 的 5 個時間窗**（`data/logs/benchmark/gold_v2/listen_windows.json`，每個約 4 秒）：3 處各家分歧沒有多數、2 處檢查「共識判 FW 錯」對不對。
   目的是確認答案，之後模型比較靠它；AI 裁判已判過、判不出來的才留下，所以沒有替代方式
3. **英文大小寫**：289 個英文詞有 28 個出現不只一種寫法（agent／Agent、Github／GitHub 等）。要不要一份固定寫法表（後處理統一）
4. **TODO 第 17 項（逐字加逗號，已結案，36 行）**：沒有對應的規格文件。要開一份標點規格，還是併進 D28（密集段的逗號）當依據
5. **B8 主題截圖**：解鎖螢幕時跑 `uv run python experiments/overlay_screenshots.py --all-themes`，順便看新的「N 處可能聽錯」提示
6. **用幾天候選字後**：跑 `uv run python scripts/candidate_usage.py --since 2026-12-10`，看候選被保留／採用／改寫的比例，決定 D34 去留
7. 仍待決的舊項：TODO 第 11 項、第 12 項、第 21 項（hotwords 要不要留）

## 流程上的事

- gpu-run 的指令要用絕對路徑的 python：相對路徑 `.venv/Scripts/python.exe` 在 gpu-run 的 CreateProcess 找不到，第一次排到 GPU 時白白失敗
- game-ai 佔 GPU 到 05:00，GPU 項目只在它讓出時跑了一次（B9 成本，69 秒）
