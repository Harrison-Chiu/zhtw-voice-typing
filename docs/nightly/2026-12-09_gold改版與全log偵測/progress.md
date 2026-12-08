# 進度紀錄：2026-12-09 自動任務

逐項 append。只寫統計與結論，不抄逐字稿。時間戳用指令產生。

## 索引（現況，每項做完更新）

| 項目 | 狀態 | 一句結論 | 細節 |
|---|---|---|---|
| B1 gold v2 | 完成 1–4 步 | FW v1 第1→v2 第9；答案偏向多數，不下排名結論；5 個時間窗待聽 | 紀錄「B1」 |
| B2 FW 轉錄機制 | 完成 | 30 秒是模型習性；≥30 秒的段都多轉一窗、時間加倍，強制切要改 | 紀錄「B2」、source-map §7 |
| B3 全 log 訊號 | 第 1、2 步完成 | 舊裁判標籤早於 decode 紀錄，只評得到便宜訊號（都弱）；10-21 後的段沒有標籤 | 05:13、05:16 兩段 |
| B9 候選字 | 未開始 | | |
| B4 波形／略過提示 | 未開始 | | |
| B5 工作台測試 | 未開始 | | |
| B8 主題 | 未開始 | | |
| B6 README 草稿 | 未開始 | | |
| B7 TODO 瘦身 | 未開始 | | |
| 燈塔2 整段上限 D33 | 完成 | ≥30 秒段 23→0，預設開 29.5 秒 | 紀錄「燈塔 2：整段長度上限」 |

## 紀錄

### 2026-12-09 04:56 開跑
- 收工 2026-12-10 07:00（06:00 後收尾）
- GPU：game-ai 經 gpu-run 持有到約 12-10 05:00，不中斷；GPU 項目排隊，準確率小實驗可用 CPU（見 plan「邊界」）
- tray 已不在執行
- 心跳 cron id `4ab0ef21`（`13,43 * * * *`，session 限定）

### 2026-12-09 05:05 B1 gold v2 完成第 1–4 步
- 計分模組 `src/asr_input/eval/gold_v2.py`＋測試 `tests/test_gold_v2.py`（12 項）：標記答案 `( )` 可有可無（自動分語助詞／重複／口頭禪）、`{a|b}` 任選、`{a|b}?` 未聽過的分歧；
  對答案網格做編輯距離對齊；差異分錯誤（替換／漏／多）與偏好（保留／省略可有可無、多加語助詞、多加重複、異體寫法）；
  同一份標記算出錯誤率、verbatim、input_ready；配對 bootstrap 以 job 為塊
- 答案 `gold-v2-7`（私密，`data/logs/benchmark/gold_v2/gold-v2-7.json`）：用既有 20 組輸出＋本機 Omni 盲聽投票，同家族算一票；
  400 個必要字，5 處跨家族沒有多數 → 標 `{a|b}?`，兩種都算對。沒重新轉錄（GPU 被 game-ai 佔用，也不需要）
- 重算（`experiments/gold_v2_score.py`，20 組全有 7 段）：
  - FW（現行設定）v1 錯誤率 1.8% 排第 1 → v2 2.8% 排第 9；Gemini 4 v1 3.0% 第 8 → v2 0.0% 第 1；Cohere 2B 4.5% → 0.8%
  - FW 的 11 個錯：7 個看文字就確定（頑力、刺猥×2、題案、閘述×2 等同音錯字），4 個靠共識（「或者是」寫成「或是」×2、多一個「的」、少一個「的」）
  - 「或者是→或是」兩段都只出現在帶 initial_prompt 的 FW（不帶 prompt 的 fw_noprompt 兩段都寫「或者是」）〔推測〕prompt 可能讓 FW 縮短連接詞，待聽音確認
  - bootstrap（7 塊）：Gemini 比 FW 低 2.8 點，95% 區間 [-5.6, -1.1]；但答案是這些輸出投出來的，跟多數一致的模型天生占便宜，**不能據此說誰比較好**
- 限制：v1 偏向 FW（5 段答案取自 FW 輸出），v2 偏向多數；兩版都不是獨立的真值
- 要 Harrison 聽的 5 個時間窗（`data/logs/benchmark/gold_v2/listen_windows.json`，每個約 4 秒）：3 處未定的分歧＋2 處檢查「共識判 FW 錯」對不對。列進 report
- 規格 `asr-benchmark-proposal.md` §3.4 改成已實作並寫限制
- 全部測試通過；`test_ui_overlay.py::test_bar_and_subtitle_widths_stay_fixed_across_states` 第一次跑失敗、單獨跑與重跑全過 → 另一個偶發測試，記給 B5 一起看

### 2026-12-09 05:09 B2 FW 轉錄機制（讀原始碼＋CPU 小實驗＋log 統計）
- 寫進 `docs/faster-whisper-source-map.md` §7（機制附原始碼行號、30 秒限制的實驗、log 實況、對設計的影響表）
- 30 秒是模型的習性、不是引擎的限制：CT2 接受 15 秒、5 秒的輸入不報錯，encoder 時間跟長度成正比（CPU 12.6→4.6→1.4 秒），但輸出變差（5 秒出現迴圈與簡體字）
  （`experiments/encoder_length_probe.py`，CPU，因為 GPU 被 game-ai 佔用）
- FW 處理長音訊不重疊、不投票：沒轉完的尾巴在下一窗重轉，前文當 prompt。`initial_prompt` 對模型來說是「上一段說過的話」
- **可以直接改的問題**：≥30 秒的段 20/20 都轉兩個視窗（第二窗只有 1–5 秒），轉錄時間加倍（中位數 1.14 vs 0.57 秒）。
  原因是 VAD 強制切只數語音 sample、不數停頓，加上特徵抽取尾端補 160 sample。D31 後 1.2% 的段（26/2093）。
  → 排進燈塔 2：強制切改用整段長度、上限略低於 30 秒，配合任務池第 21 項（切在能量最低處），用 vad_replay 在現有 log 驗證（不用 GPU）

### 2026-12-09 05:13 燈塔 2：整段長度上限（D33，預設開）
- 追溯：燈塔 2「照 Whisper 的 30 秒機制重新設計切段」、任務池第 21 項；B2 發現 ≥30 秒的段都多轉一窗。結果給 Harrison 的 tray 用
- `StreamingVAD` 加 `max_total_sec`（含停頓的整段長度，到了就切），`streaming.max_total_sec: 29.5` 新鍵加進 config.yaml（既有值沒動），tray 兩處讀取，預設 29.5
- 重播驗證（`experiments/total_cap_replay.py`，CPU）：D31 後 36 個有長段的錄音，≥30 秒的段 23→0，總段數 291→294，最長 29.50 秒，22 個錄音切點有變
- 測試 2 項（`tests/test_streaming_vad_events.py`），全部測試通過；決策 D33、CLAUDE.md 設計決策加一行
- 還沒做：說話中到上限仍切在字中間（任務池第 21 項：切在能量最低處）

### 2026-12-09 05:13 斷點（五小時視窗 77%、週用量 11%，08:30 重置）
- 下一步：B3 第 1 步（盤點現有不用重跑的訊號與已知對錯的段），再做第 2 步評估。B3 要用 B1 的 `gold_v2` 分類當標準之一
- 一個五小時視窗約週用量 10–11%（實測：從 1% 到 11% 用掉 77% 視窗），跟 Harrison 的印象一致

### 2026-12-09 05:13 B3 第 1 步：盤點（唯讀 SQL）
- `history.sqlite3`：3,156 錄音、6,822 段（19.6 小時）、5,138 次嘗試
- 每段已記、不用重跑的：decode 指標（`avg_logprob`、`temperature`、`compression_ratio`、`no_speech_prob`、tokens、時間戳句子；2,371 次嘗試，2026-10-21 起）；
  音訊特徵 `audio_features`（clip_ratio、crest、flatness、high_band、pitched_ratio、snr_db、syllables、voiced_sec；2,318 段）；rms、轉錄秒數、fallback 經過、原始與處理後文字
- 新發現可直接算的：一段之內的視窗數（同窗句子共用 decode 值，B2 用過）；時間戳最後一句結束到音訊結尾的空白（p50 0.04 秒、p90 0.16 秒、最大 2.06 秒）
- 工作台修正紀錄：jobs 裡 0 筆（還沒有人工修正資料可用）
- 已知對錯的標準：gold v2 7 段；`data/logs/review/tier_validate/judge.json`（層級抽樣的 AI 裁判）、`audio_judge/`（音訊裁判）、`short/`（短段）
- 下一步（第 2 步）：讀 tier_validate／audio_judge 的格式，把每段的現有訊號對上裁判結果，分「即時可用」「事後分析」兩種寫評估表

## 05:16 B3 第 2 步：現有紀錄訊號對裁判標籤

- 〔實測〕`experiments/recorded_signals_eval.py`：tier_validate 音訊裁判 736 段（錯 80、乾淨 619、分歧 37 不計）
  **全部早於 2026-10-21**，沒有 decode 值也沒有 audio_features，所以這份標籤評不到 tray 現在記的 decode 訊號。
  只能評的三個便宜訊號都弱（取前 20%＝140 段）：轉錄秒數抓 39/80（49%）、每秒字數 32/80、音訊短 30/80
- decode 訊號已有重跑版本的評估，不重做：error-labels-plan §3 用 fw_confidence 重跑，avg_logprob 前 91 段抓 56/91、kNN 58、任一 72
- 缺口：10-21 之後有 decode 紀錄的 2,371 段沒有任何裁判標籤。要評「即時可用」的 decode 訊號，得先替這批段做裁判
  （AI 主裁，雲端或本機音訊裁判），或接受 §3 的重跑結果當近似（重跑有取樣，跟當時不一定相同）
- 下一步（第 3 步）：值得開始記的候選＝逐字機率（word_timestamps，B9 候選字也要用）、kNN 距離（純文字、本機秒級、可事後算不必記）。
  word_timestamps 的成本要 GPU 量，game-ai 佔卡到約 05:00 後才排
