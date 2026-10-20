# 進度：2026-10-20 特徵蒐集

心跳 cron id：`548aae85`（`7,37 * * * *`）

## 11:39 定稿

- 零成本的 decode 記錄已實作、測試通過，跟本計畫同一個 commit；tray 重開後才生效
- 開跑時：tray 沒在跑、isaac-lab 沒有行程、GPU 已用 2251／8188 MiB（其他程式）；審核伺服器 pid 47284／49136 在跑
- 雲端花費，開跑前這週累計約 US$0.05

## 11:50 開跑

- 收工時間改為 16:00（Harrison），心跳改為 `548aae85`（舊的 `ff8d9e5b` 已刪）

## 11:57 第 1、2 項：decode 驗證與低成本特徵的成本

〔實測〕`experiments/feature_cost.py --n 50`（歷史段隨機 50 段，seed 0；tray 沒在跑，GPU 上只有其他程式的 2.2 GB）：
- 第 1 項：50 段都有 decode；avg_logprob、tokens、temperature 型別都正常。4 段的 segment 結束時間超過音訊長度
  （其中一段 0.42 秒的音訊，FW 寫到 27 秒）。這不是記錄的 bug：是 FW 把文字放到音訊結束之後，
  本身就是幻覺候選訊號（7.3 的「時間戳覆蓋率」，反過來超過 1）。不用另存，從 decode 與 audio_sec 就算得出來
- 轉錄時間：中位 0.319 秒、p90 0.549 秒（音訊中位 7.7 秒、p90 23.9 秒）
- 每段增加時間 ÷ 轉錄時間（中位／p90）：
  - basic（有聲秒數、音節估計、訊噪比、削波、峰值因數）0.48%／0.90%
  - spectral（頻譜平坦度、高頻比例）1.26%／2.17%
  - pitch（自相關的有基頻比例）2.48%／4.70%
  - 三組合計 4.22%／7.71% → 都 ≤ 10%，加進 tray（`logging.audio_features`，新鍵，預設開）
  - word_timestamps 1.72%／5.83%，時間上 ≤ 10%，**但不加**：兩次都沒退回取樣的 47 段裡 1 段文字不同
    （faster-whisper 開 word_timestamps 時用最後一個字的結束時間決定下一個窗從哪裡開始〔推測〕依據：讀過的上游行為，
    這次沒對照原始碼），等於改了 production 輸出，超出「只記錄」的範圍。交 Harrison 決定
- 特徵只用 numpy（沒有 librosa、torch），在轉錄 worker 裡、轉錄之後算；失敗時不影響轉錄
- tests：`tests/test_audio_features.py` 6 個，pytest 350 passed
