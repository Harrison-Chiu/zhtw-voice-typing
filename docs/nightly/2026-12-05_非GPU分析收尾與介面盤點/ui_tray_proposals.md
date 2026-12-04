# 久遠介面待辦盤點與 Tray／操作體驗改進提案（2026-12-05）

本文件盤點專案中累積已久的介面相關待辦，並從真實使用數據與原始碼審視日常 Tray 與本機檢視器的操作體驗。
**範圍邊界**：僅作盤點與設計提案，未修改任何生產環境 `tray.py` 或 `config.yaml` 行為；實作項目交由 Harrison 挑選確認後再動工（`CLAUDE.md`「計畫要追溯得到 Harrison 的話才算採用」）。

---

## 一、久遠前的介面待辦復原清單

以下各項原本散在不同路線（D／E／F）或延後清單，停滯多時，整理如下：

| 項目 | 所屬路線／位置 | 停滯時間與現況 | 還差什麼 |
|---|---|---|---|
| **Tray 實機與 16×16 視覺最終驗收** | D 線（`docs/roadmap.md` L232–262；2026-10-12 起列為不活躍） | 主要功能與自動化測試已上線且日常正常運作 | 16×16 主圓／數字／外環在 Windows 深淺工作列的最終視覺確認；受控實機情境 3/5/6/7（多 job FIFO、強制中斷復原、麥克風靜音與拔除） |
| **完整歷史檢視器（Viewer）** | E 線第 5 期（`docs/roadmap.md` L461–463）、`scripts/build_log_viewer.py` | 腳本停在 **2026-06-29** 設計，後續僅在 `history_store.py` 補了 `analysis_entries()` 相容輸出 | 已與現況嚴重脫節（見下節實測 5 項問題）；缺搜尋＋分頁、區段播音、一鍵複製、近年新欄位（捨棄原因、fallback、信心值） |
| **整 repo 機制總覽網頁** | `TODO.md` 第 16 項 | 2026-10-21 提出、10-23 定案排在**第 15 項（分級）之後** | 獨立一頁 HTML 呈現主線＋支線名詞區分與漂移自動檢查；尚未動工 |
| **對外展示頁 `docs/index.html` 翻新** | F 線（`docs/roadmap.md` L572–575、`docs/index-html-gaps.md`） | 停在 **2026-06-18（v0.1.0）** | 內容寫成舊預設 Qwen＋`s2twp`、列著未來才做 VAD／Tray、內部有剪貼簿 vs 游標矛盾；待 F 線決定對外發布時再翻新 |
| **延後 UI／輸出點子** | `docs/roadmap.md` L534–536 | 自 2026-06 起長期延後 | 直接貼到游標位置（`output.method: keyboard`）、浮動狀態／波形、信心詞高亮、OpenCC 差異標示、輸出前預覽編輯、Profile／App 感知 |

---

## 二、真實使用數據側寫〔實測 2026-12-05〕

唯讀查詢 `data/logs/history.sqlite3` 與檢視 `data/logs/launcher.log`＋`launcher.previous.log`（只計數量，不讀逐字稿）：

- **使用頻率高**：全庫 `2,979` 個 jobs（含 `1,429` 筆原生 SQLite ＋ `1,550` 筆舊 log 匯入），橫跨 `77` 個活躍日，**平均每天 `38.7` 次錄音**（近 14 個活躍日單日最高 **`99` 次**）。
- **單次錄音時長偏中長**：全部 `2,979` 筆中位數 `6.8s`、`p75=26.0s`、`p90=53.6s`、最長 `409.9s`；原生 SQLite `1,429` 筆裡 `≥ 60s` 達 **`218` 次**。
- **異常／邊界事件實況**：
  - 無語音／空輸出：原生 SQLite `66 / 1,429 (4.6%)`（近兩週 `8 / 322 (2.5%)`；全部紀錄累積 `no_speech` log `79` 次）。
  - 單段幻覺捨棄：`13` 段（均為 `short_segment_hallucination`）；`fallback` `17` 次（exhausted `7` 次）。
  - 麥克風與系統事件：callback gap `64` 個 jobs、status 事件 `5` 次、錯誤復原 `1` 筆、`launcher.log` 啟動復原 `2` 次；背景預載 Whisper `136` 次、自動／手動卸載 `130` 次；連續重疊錄音 `11` 次。

---

## 三、品味導向改進提案：Tray 與操作體驗

原則：**保留「無感、不搶焦點、按完就貼」的高頻工具心流**，只挑在每日約 40 次操作裡真正減少摩擦的改進，拒絕製造彈窗噪音或臃腫選單。

### Tier 1：低風險、高體感（日常馬上更有感）

1. **錄音緊急取消機制（`Esc` 或可設定取消鍵 ＋ Tray 選單「取消目前錄音」）**
   - **痛點證據**：目前 `tray.py:553-560` 只要按下快捷鍵開始錄音，就沒有「反悔取消」的路徑；再按一次快捷鍵會觸發 `end_capture()` → `STOP_CAPTURE` → 完整保存音訊並送進 Whisper，最後覆寫使用者的系統剪貼簿（而原生錄音有 `218` 次達 1 分鐘以上，講錯或誤觸時特別明顯）。
   - **建議改法**：在 `LifecycleMachine` 新增 `cancel_capture()`（若同時在預載模型則保留載入，只丟棄當次錄音），錄音中按指定取消鍵（預設可選不與遊戲／編輯器衝突的組合，或僅在 Tray 選單＋可選快捷鍵啟用）即停止擷取、不建立 job、不覆寫剪貼簿，並發一則極簡靜音通知「已取消本次錄音」。

2. **整段被捨棄／模型回空字串時的靜音通知回饋**
   - **痛點證據**：`tray.py:684-689` 只在 VAD 完全沒切出語音段時發通知；但在 `tray.py:1078-1084`，若 VAD 有切出段、最後全被 D16／D29（回吐）／D30（只有呃）捨棄或模型回傳空白，程式只 `print("（沒有辨識到文字）")`。在日常 `start_tray.vbs` 無視窗模式下，使用者完全看不到任何反應，按 `Ctrl+V` 才發現貼出的是前一次內容。
   - **建議改法**：`full_text.strip()` 為空且這次原本有收到語音段時，補發 `_silent_notify(self._tray, "未偵測到可用內容，已保留原剪貼簿", "ASR Input")`。

3. **消除狀態切換時的雙重 Icon 刷新 ＋ 補齊通知語系與錯誤脈絡**
   - **痛點證據**：
     - `tray.py:1342-1343` 在 `_refresh_state()` 內先呼叫 `_set_state(state)`（畫沒有計數器、沒有 queue 點、沒有警告符號的陽春 icon 並更新一次 Win32 `NIM_MODIFY`），緊接著下一行呼叫 `_update_runtime_icon()` 再覆蓋一次——每次狀態切換都重繪兩次 Win32 Tray handle。
     - `tray.py:729` 寫入復原檔失敗的通知標題仍是英文 `"ASR Input recording save failed"`，與全繁中通知不一致。
     - `tray.py:69` 錯誤狀態文案固定寫 `"啟動失敗（請查看通知）"`，但 Windows 氣泡通知數秒就自動收進通知中心；若能把最後一次 `snapshot.error` 或 `_setup_error` 的前 50 字放進選單停用列或 tooltip，不用翻 `launcher.log` 就看得見原因。
   - **建議改法**：合併 `_set_state` 與 `_update_runtime_icon` 為單一渲染路徑；統一英文殘留字串為繁中；在選單頂端狀態列或 tooltip 附帶目前快捷鍵（`self._hotkey_label`）與最後錯誤摘要。

4. **Tray「近期結果」細節微調與左鍵點擊行為確認**
   - **痛點證據**：
     - `_recent_menu_items`（`tray.py:774-779`）只顯示 `① 最新｜前 28 字…`，同一天錄幾十次時不易分辨是剛才還是兩小時前；點擊複製後也無確認回饋。
     - 實查 `.venv\Lib\site-packages\pystray\_win32.py:200-201`：Windows `pystray` 會在左鍵點擊 Tray 圖示時觸發標記 `default=True` 的選單項；目前 `tray.py` 沒有任何 `default=True`，左鍵點擊無反應。
   - **建議改法**：近期結果加上時間與字數（例：`① 12:48 (42字)｜前 24 字…`），點選複製後補一則簡短靜音通知；並可由 Harrison 決定左鍵點擊 Tray 圖示要「維持只靠右鍵開選單（防誤觸）」或「設一個預設動作（例如複製最新一筆／開始停止錄音）」。

---

### Tier 2：中規模實用升級（補齊久遠介面待辦）

5. **翻新 `scripts/build_log_viewer.py`＋修正 `history_store.analysis_entries()`（E 線第 5 期實用版）**
   - **現況實測落差（5 處）**：
     1. **永遠卡在最舊的 200 筆**：`history_store.py:326` 按 `ORDER BY j.created_at ASC` 排序，`build_log_viewer.py:288,323` 硬截 `slice(0, 200)`；目前資料量超過 6,200 列，打開網頁只看得到 2026-06 的舊資料，看不到最近幾個月的紀錄。
     2. **播音播整檔而非該段**：SQLite `audio_url` 指向整段 `audio/<job_id>.flac`（最長 409 秒），`build_log_viewer.py:379-386` 直接從 0 秒播放整檔，忽略 `segments.start_sample`／`end_sample`。
     3. **被捨棄段文字誤導**：`history_store.py:353` 寫 `"processed": row["processed_text"] or row["text"] or ""`，當某段被 D16／D29／D30 捨棄（`processed_text` 為空）時，會錯把整筆 job 的最後合併文字塞進該段的 `processed`！
     4. **缺少 9–10 月後的新訊號**：目前只跑 `search_logs.py` 的 9 個舊規則，看不到 `rejected_reason`、`fallback`／`fallback_exhausted`、`avg_logprob`／`temperature`、日期篩選，也沒有一鍵複製按鈕。
     5. **一次把全部 6,237 筆 JSON 塞進單一 HTML**：資料再大下去會拖慢瀏覽器初始化。
   - **建議改法**：將 `viewer` 改成輕量 Python 本機 HTTP server 模式（或分頁／延遲載入），預設**新到舊倒序**＋日期篩選＋一鍵複製；提供 `/clip?job=...&start=...&end=...` 即時切出 `start_sample:end_sample` 的 WAV 片段播放；修正 `processed_text` 空值回退邏輯，把 `rejected_reason` 與解碼摘要顯示成標籤。同時在 Tray 選單加一項「檢視歷史紀錄」（按了才起 server 或開啟頁面，平常不占常駐資源）。

6. **克制的 Tray 常用開關與「開啟設定檔」入口**
   - **痛點證據**：目前已有 `app_settings` 資料表儲存 `idle_unload_minutes`，但其他日常開關（如 `processing.drop_hesitations` 刪掉呃嗯、`processing.localize_tw_terms` 台灣用語、`microphone.alert_sound` 警示音）只能手動改 `config.yaml` 後重啟 tray；`config.yaml` 位置對一般啟動也不直覺。
   - **建議改法**：在 Tray 選單加「開啟設定檔（`config.yaml`）」，以及評估 1–2 個真的會臨時切換的開關（例如「警示音開關」或「刪掉呃／嗯」）；其餘低頻參數維持在 `config.yaml` 管理，避免 Tray 選單過度膨脹。

---

### Tier 3：刻意克制、暫不安排

- **浮動波形／即時文字預覽視窗**：維持現狀。語音輸入的優勢是眼睛留在原本編輯器裡不切換焦點；16×16 Tray 圖示外環與段數數字已能即時確認收音與進度。
- **`docs/index.html` 對外展示頁**：留待 F 線確定對外發布時再一起重做。
- **直接模擬鍵盤貼上（`output.method: keyboard`）**：待 D 線重啟或明確有跨視窗貼上痛點再處理。
