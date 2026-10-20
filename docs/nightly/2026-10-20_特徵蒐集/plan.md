# 自動任務計畫：2026-10-20 特徵蒐集

做法照 `nightly` skill 與 CLAUDE.md「自動任務」；這份只寫這場特有的。
compact 或被心跳接回來時，先讀這份，再讀同資料夾的 `progress.md`，從下一項接著做。
背景與名詞（強錯、乾淨、寫法、同音異字、聽法不同）見 `docs/error-labels-plan.md` 第 7–9 節。

## 狀態

2026-10-20 11:4x 定稿，12:0x 開跑。Harrison 在同一段對話裡定的方向〔Harrison 2026-10-20〕：
> 「嗯嗯零成本的都存到 log ，低成本的評估看也可以存 就類似說搜集更多 robust 的特徵來之後分析之類的 以及可以監控到無傷大雅的，然後看有沒有辦法轉換」
> 「轉換三個都想要，但c不用直接啟用，先統計」
> 「什麼時候做？現在安排，我預計今天下午將用量用完後使用重置券，所以等一下的自動任務不用預留用量」
> 「嗯好，10%以下就加」

「轉換三個」指助手提的 a、b、c（見下方第 4 項）。「10%以下」指低成本特徵每段增加的時間 ≤ 轉錄時間的 10%。

開跑前已完成（同一個 commit）：零成本的解碼資訊（avg_logprob、temperature、compression_ratio、no_speech_prob、
token 數、每個 segment 的起訖）跟著每次嘗試存進 `asr_attempts.metadata_json` 的 `decode`；tray 重開後才生效。

## 目標

1. 讓之後的錯誤分析有更多、更穩的特徵可用：日常使用就記下來的（零成本＋低成本），以及歷史段補算的
2. 知道哪些特徵對第 9 節的分層標籤有用，哪些沒用
3. 無傷大雅的差異能持續量，能轉換的轉換掉
4. 把 `docs/error-labels-plan.md` 9.3 的機器檢查（聽者重現性、第三聽者）跑完

## 範圍與收工

- 類型：有截止目標，下面各項做完就收工
- 收工時間：先估 2026-10-20 16:00〔Harrison 2026-10-20〕「收工先估計今天下午四點，你現在就可以開始跑。」
  只有約 4 小時，做不完的留到下次，report 寫明停在哪裡。順序照清單，第 3、4 項太久時先縮到有標籤的 747 段
- 停止條件（任一觸發就收在斷點、寫進度、刪心跳、寫 `report.md`）：過了保底時間；清單做完；
  本場 OpenRouter 花費到 US$0.30
- 用量：不預留〔Harrison 2026-10-20〕「我預計今天下午將用量用完後使用重置券，所以等一下的自動任務不用預留用量」。用完被停下時，心跳在重置後會接回來（助手的安排）
- 雲端費用：這週 US$1 上限，不用問〔Harrison 2026-10-20〕「你這週就一美元可以花，不用問我」。
  開跑前這週累計約 US$0.05

## 規則（這場特別要守的）

- 批量從一段開始逐步擴大，每一步看過結果再決定要不要擴大；能用本機或已有資料替代轉錄的先做；
  送雲端前說得出轉完拿來做什麼（CLAUDE.md「注意事項」）
- 只用 ZDR endpoint（模型表見 `docs/nightly/2026-10-20_幻覺標籤/progress.md` 開頭）
- 白天 Harrison 可能在用 tray：**不關 tray**。GPU 項目在可用 VRAM ≥ 3 GB 時跑；量時間的項目要在 tray 沒在轉錄時量，
  並在進度裡寫明當時 GPU 上還有什麼。〔推測〕依據：前一場授權關 tray 的前提是 Harrison 在睡覺；
  large-v3-turbo 約 1.5–2 GB，8 GB 卡兩份放得下
- 審核伺服器（pid 47284／49136）與 isaac-lab 的行程不動
- 不改 `config.yaml` 既有值；新增鍵可以。不出聲；不 push；不重開 tray
- 逐字稿、詞對照（含實際說的詞）只寫進 `data/logs/` 或 `experiments/results/`；progress／report 只寫統計與結論
- 寫 `data/logs/history.sqlite3` 之前先備份到 `data/logs/backup/`。這場預設不寫資料庫：補算的特徵寫成
  `data/logs/features/` 底下的檔案
- 改到 `src/` 的項目：照 CLAUDE.md「階段收尾流程」A 組（ruff format、ruff check、pytest），一項一個 commit
- 下比較性結論前照 `~/.claude/skills/nightly/experiments.md`：跑之前寫預期，指標只拿來篩選，下結論前讀實際輸出

## 任務清單

每項寫了「為什麼做」「預期」與「出現什麼訊號就換路」。

### 1. 用真的模型確認 decode 有存到（本機 GPU，幾分鐘）

- 拿 `data/test_audio/` 或 history 裡的一段，用 `WhisperFWEngine` 跑一次，看 `last_decode` 的值合理
  （avg_logprob 為負、end ≤ 音訊秒數、tokens > 0）；再用 `StreamingSession.start_from_segments` 跑一段，
  確認 attempt 帶 `decode`。不寫進 history.sqlite3
- 為什麼：單元測試用的是假模型，沒驗到 faster-whisper 實際物件的欄位
- 換路訊號：欄位缺或型別不對（例如 temperature 是 None）→ 先修 `decode_summary` 再往下

### 2. 低成本特徵：量成本，≤ 10% 的加進 log

候選（`docs/error-labels-plan.md` 7.2、7.4）：
- 音訊（numpy，不 import librosa／torch）：音節數估計（能量包絡峰數）、有聲秒數、訊噪比估計、頻譜平坦度、
  高頻能量比例、削波比例、峰值因數
- 基頻有無：只考慮純 numpy 的自相關法；librosa 的 pyin 不進 tray〔推測〕依據：librosa import 會帶 numba，冷啟慢
- `word_timestamps=True` 的字層級機率：成本要量，預期最可能超過 10%

做法：
- 先寫成獨立函式，在 50 段歷史音訊上量每段時間，對照同段的轉錄時間（`asr_attempts.transcribe_sec` 或重跑量）。
  比的是中位數與 p90 兩個
- ≤ 10% 的加進 tray：在轉錄 worker 拿到音訊之後算（不在錄音路徑，D13），存進 attempt 或 segment 的 metadata，
  新增 config 鍵控制開關（預設開）
- 10% 以下就加〔Harrison 2026-10-20〕「嗯好，10%以下就加」。超過的不加，把量到的數字寫進 progress，交 Harrison 決定（助手的安排，原話沒說超過時怎麼辦）
- 預期：純訊號處理的每段 < 5 ms，遠低於 10%；`word_timestamps` 未知
- 換路訊號：某特徵在不同段上時間差很大（p90 超過中位數 5 倍）→ 用 p90 判斷，不用中位數

### 3. 歷史段補算特徵（本機，寫檔不寫資料庫）

- 輸出 `data/logs/features/segment_features_<日期>.jsonl`，每段一列：段的 key、第 2 項的音訊特徵、
  第 7.1 節已在資料庫的欄位（RMS、VAD 機率、位置、間隔、同 job 的相對值）
- FW 解碼值（avg_logprob 等）：已有 `fw_confidence.py` 重跑的 784 段；全部 4504 段重跑要 GPU。
  先做有標籤的 747 段＋第 2 項加的新特徵，看第 4 項的結果有用再擴到全部。
  注意重跑有取樣，跟當時的文字不一定相同（第 9.1 節 FW 重現性）；重跑結果要記重跑文字的 hash
- 規模：先 50 段確認格式與值的分布（畫直方圖或印分位數，看有沒有全 0、全相同這種退化），再 747、再全部

### 4. 特徵對標籤的分析（本機）

- 母體：第 9.2 節的分層。主要比較「強錯 45 vs 乾淨 631」，次要「錯 91 vs 乾淨 639」
- 每個特徵：AUC（兩個方向取大的，寫出方向）、取前 N 段抓到的錯數（N＝錯的段數）
- 對照組：avg_logprob（56／91）、kNN 距離（58／91）、最短音訊（41／91），出自 2026-10-20 幻覺標籤夜間任務
- 組合：logistic regression，5 折交叉驗證，標準化；看比 avg_logprob 單獨好多少
- 預期：音節數 vs 字數抓「極短段出長句」這類，AUC 應該 > 0.75；訊噪比、頻譜平坦度對換詞型沒什麼用〔推測〕依據：極短段出長句時，字數遠多於音訊裡估得到的音節；訊噪比、平坦度量的是錄音品質，跟聽成哪個詞無關（收工查證時補寫）
- 換路訊號：某特徵 AUC 接近 0.5 但分布明顯有兩群 → 先看是不是不同來源（tray／CLI／legacy）造成的，按來源分開算
- 讀實際輸出：AUC 最高的三個特徵，各看 5 段被它排最前面的段的類型（只寫類型，不寫內容）

### 5. 無傷大雅的差異：監控與 a、b、c 三種轉換

先把 `experiments/label_robustness.py` 的對齊分類（寫法／同音異字／聽法不同）抽成
`src/asr_input/eval/` 底下的模組並加測試，之後有新的聽者結果就能重跑同一套量尺。pypinyin 不加成專案依賴：
同音判斷的部分保持在 `uv run --with pypinyin` 才跑的腳本裡〔推測〕依據：只有分析時用到，tray 用不到

- **a. 指標正規化（啟用）**：`src/asr_input/eval/metrics.py` 加寬鬆正規化（語助詞、異體與代名詞、數字），
  評測報告同時給原始與寬鬆兩欄，不改掉原始欄。用它重算第 9.2 節的全部層級，記錄變動數（第 9.3 節「寬鬆正規化重算」）
- **b. tray 輸出的寫法規則（啟用，有條件）**：只收「同一個詞、同一個意思、只差字形」的規則，例如 裏→裡。
  條件：(1) 臺灣教育部標準字明確 (2) 在全部 4504 段的 FW 文字裡找不到改了會錯的例子 (3) 符合 D6（不刪實際說出的字）。
  所以語助詞（刪了就不是實際說的）、她／它→他（會改意思）、數字（方向不明，阿拉伯或中文都有人要）只統計不轉。
  實作成 `TextProcessor`，新 config 鍵開關（預設開），寫 D27 進 `docs/decisions.md`
  - 換路訊號：符合條件的規則 0 條（例如 OpenCC 已處理）→ 不寫程式，只寫統計與原因
- **c. 同音異字 → hotwords／替換候選（只統計，不啟用）**〔Harrison 2026-10-20〕「c不用直接啟用，先統計」：
  把 FW 對聽者的同音、近音替換彙整成（FW 的詞 → 聽者的詞）出現次數，兩個聽者都同意的另外列。
  詞對照寫在 `data/logs/features/homophone_candidates_<日期>.json`；progress 只寫對數、次數分布、跟現有 hotwords 重疊多少
- 監控：寫一個可重跑的報告腳本，輸入聽者結果檔，輸出各層級數量；第 9 項的新聽者資料也用它算

### 6. 聽者重現性（雲端，< US$0.01）

第 9.3 節第 1 列：錯 10 段、乾淨 10 段，Qwen（`qwen/qwen3-asr-1.7b`）與 AssemblyAI 各重送一次。
- 通過標準（2026-10-20 先寫，不改）：正規化後每家 ≥ 18／20 跟上次相同；沒過的話，標籤變動的段改列邊界
- 先送 1 段確認流程，再送其餘

### 7. 第三聽者（雲端，約 US$0.01；第 6 項正常才做）

答案未定 27 段＋強錯抽 20＋乾淨抽 20，送 `fish-audio/transcribe-1`（ZDR、2026-10-20 模型表裡準度與本機相當、
跟 AssemblyAI 不同家）。它會夾說話者標記的是 pro 版；transcribe-1 也要檢查輸出有沒有標記，有就去掉再算。
- 通過標準（先寫，不改）：強錯 20 段裡第三家也 ≥ 0.5 至少 18；乾淨 20 段裡第三家 ≥ 0.5 最多 1；
  答案未定的段由三家多數決改層級
- 先送 1 段，再 10，再其餘

### 8. 人耳盲聽的準備（不跑）

第 9.3 節第 3 列要 Harrison 聽。這場只產出隊列檔（`scripts/build_review_queue.py` 的輸入格式），
放 `data/logs/review/`，不啟動伺服器（現有的審核伺服器 pid 47284／49136 不動）。
抽樣規則照第 9.3 節；可疑乾淨段照第 9.4 節。

### 9. 收工

- `report.md`：做了什麼、通過標準的結果（照實寫，沒過的也寫）、10% 以上沒加的特徵與數字、要 Harrison 決定的事、「這場的問題」
- 結論補到 `docs/error-labels-plan.md`（第 7–9 節的結果）、`docs/roadmap.md`、`CHANGELOG.md`、`docs/decisions.md`（D27）
- 收尾流程步驟 8：`scripts/list_source_marks.py --since <本場起點 commit>`，照 `scripts/prompts/verify-source-tags.md` 派子代理查
- 刪心跳

## 心跳

CronCreate 每 30 分鐘（`7,37 * * * *`，id `548aae85`），id 寫在 `progress.md`。
