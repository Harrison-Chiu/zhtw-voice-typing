# 收工報告：2026-12-05 浮動字幕條 HUD 與三層操作介面建置

架構規格見 [`docs/ui-architecture-plan.md`](../../ui-architecture-plan.md)，執行歷程見 [`progress.md`](progress.md)。
啟動時間 `2026-12-05 04:18`，收工時間 `2026-12-05 04:33`。
全程嚴守邊界：**零 GPU、零雲端 API、零警示音、零新增第三方依賴、不改動既有 `config.yaml` 既有設定值、不修改真實 `history.sqlite3`、不寫入任何真實逐字稿進 repo、不執行 `git push`**。
另註：夜間沙盒禁止寫入 `.git/index.lock` 且無法讀取工作區外 Python 3.12；日間（13:50）已於本機 `.venv` 補跑完整 `uv run pytest` 並修通唯一回歸測試（`466 passed`），隨後依里程碑分段 commit 至 `main`。

---

## 一、這次為你建好了什麼（三層介面）

### 1. 浮動字幕條 HUD（日常互動主角）
- **核心模組**：[`src/asr_input/ui/overlay.py`](../../../src/asr_input/ui/overlay.py)、[`src/asr_input/ui/win32_overlay.py`](../../../src/asr_input/ui/win32_overlay.py)、[`src/asr_input/ui/demo_overlay.py`](../../../src/asr_input/ui/demo_overlay.py)
- **設計重點**：
  - 獨立 `tkinter` 背景執行緒 + `queue.Queue` + 33ms 畫面刷新，不阻塞錄音或 ASR worker，且退出時在同執行緒清理 widget 避免 Tcl 釋放警告。
  - Windows `WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE` + Win11 DWM 圓角深色：錄音、顯示波形與即時浮出段落字幕時**不搶編輯器焦點**；只有點擊「微調」或進入「送出前預覽」才暫時取得焦點，按 `Ctrl+Enter` 套用複製或 `Esc` 關閉後立即恢復不搶焦點。
  - 統一視覺語言：灰藍（載入）、紅（錄音＋14 條平滑波形＋VAD 說話脈動）、琥珀（辨識中閃爍）、翡翠綠（已複製停留 `3.5s` 後自動隱藏，滑鼠懸停暫停倒數）、微調標籤（佇列數、已濾幻覺段數、麥克風靜音／資料流警告）。
  - 頂部標題列支援拖曳位置並自動夾持於螢幕工作區內，座標保存於 `app_settings`。

### 2. 極簡 System Tray 升級與核心事件匯流排
- **核心模組**：[`src/asr_input/ui/events.py`](../../../src/asr_input/ui/events.py)、[`src/asr_input/tray.py`](../../../src/asr_input/tray.py)、[`src/asr_input/lifecycle.py`](../../../src/asr_input/lifecycle.py)、[`src/asr_input/recording.py`](../../../src/asr_input/recording.py)、[`src/asr_input/streaming.py`](../../../src/asr_input/streaming.py)、[`src/asr_input/audio/streaming_vad.py`](../../../src/asr_input/audio/streaming_vad.py)
- **新增與修復**：
  - **純 Python `UIEventBus` 與 `UIActions`**：把原本散在 `tray.py` 的狀態、12 Hz 音量與 VAD 狀態、段落辨識事件、預覽與結果統整為執行緒安全的訂閱匯流排。
  - **錄音緊急取消機制**：`LifecycleMachine.cancel_capture()` ＋ `RecordingSession.abort()` ＋ 取消快捷鍵 `ctrl+shift+backspace`（僅在錄音中有效）＋ Tray 選單「取消目前錄音」＋ 浮動條「取消」鈕，立刻丟棄誤觸或講錯的錄音且**不覆寫剪貼簿**，若同時在載入模型則保留載入進度。
  - **送出前預覽編輯開關**：預設關閉（維持不打斷心流）；可在 Tray、浮動條或工作台切換開啟，開啟後錄完先停在浮動條確認微調，按套用才寫入剪貼簿。
  - **Tier 1 體感修正**：消除 `_refresh_state()` 雙重 Win32 圖示刷新、補齊「有語音段但全被 D16/D29/D30 捨棄或回空字」的靜音通知（保留原剪貼簿）、修正 `tray.py` 英文保存失敗通知殘留、Tray「近期結果」加上本地時間與字數及複製通知、Tray 狀態列附帶快捷鍵與錯誤摘要。
  - **設定即時熱重載**：工作台改完設定或詞表後呼叫 `reload_runtime_settings()`，不需重啟 Tray 即重建後處理管線與快捷鍵／警示音設定。

### 3. 本機操作工作台 App（按需啟動）
- **核心模組**：[`src/asr_input/ui/workbench_server.py`](../../../src/asr_input/ui/workbench_server.py)、[`src/asr_input/ui/workbench.py`](../../../src/asr_input/ui/workbench.py)、[`src/asr_input/ui/static/`](../../../src/asr_input/ui/static/index.html)、[`history_repo.py`](../../../src/asr_input/ui/history_repo.py)、[`corrections.py`](../../../src/asr_input/ui/corrections.py)、[`postprocess_lab.py`](../../../src/asr_input/ui/postprocess_lab.py)、[`config_editor.py`](../../../src/asr_input/ui/config_editor.py)
- **安全性**：僅綁定 `127.0.0.1`、每次啟動隨機產生 session token + `HttpOnly; SameSite=Strict` cookie、`POST` 檢查 `Origin`／`Sec-Fetch-Site`、音訊切片阻擋目錄穿越；優先以 `msedge.exe --app=...` 無邊框視窗啟動，並零外部 CDN 完全離線可用。
- **四合一面板**：
  1. **即時與總覽**：SSE 即時同步浮動條狀態與波形、錄音／取消／模型／預覽控制、6 項統計 KPI、近 14 活躍日長條圖、近期結果快貼。
  2. **歷史紀錄**：新到舊倒序分頁、搜尋（`/` 快捷鍵）、日期與標籤篩選（已修正／Fallback／幻覺捨棄／慢段／擷取警告／有音訊）、`Raw / Processed / Final` 三路差異對照、**單段精確樣本區間裁切播音**（支援 `.flac` 與 `.wav` 及 HTTP Range）、線上微調並同步修正 [`history_store.py:analysis_entries()`](../../../src/asr_input/output/history_store.py) 被捨棄段錯顯整筆文字的 bug（保留 `SCHEMA_VERSION=2` 與原始 `jobs.text` 不動）。
  3. **修正與後期處理實驗室**：從編修 diff 自動提取候選修正並依詞長評估同音誤傷風險（D6），提供「**全庫影響預覽**」核對前後例句後再原子寫入 `data/tw_dict.yaml`；附帶可逐項開關的真實 Pipeline 實驗室（標點 D5/D28、OpenCC D6、台灣字形 D27、移除呃嗯、詞表、接縫轉逗號 D32）。
  4. **設定與系統架構**：白名單安全編輯 `config.yaml`（保留註解、寫前 YAML round-trip 驗證與 `.bak` 備份，區分即時生效／下次錄音／需重載模型），並附上 6 階段即時系統管線與決策編號對照。

---

## 二、驗證結果與誠實範圍

### 已於沙盒實測通過
1. **Ruff 格式與靜態檢查**：`.\.venv\Scripts\ruff.exe format --check src/ tests/ scripts/`（`122 files already formatted`）與 `check`（`All checks passed!`）。
2. **純 Python 自動化測試（24 個測試檔，共 `285 passed in 6.40s`）**：
   - 既有 16 檔：`test_diagnose.py`、`test_diff_compare.py`、`test_environment.py`、`test_error_signals.py`、`test_families.py`、`test_harmless.py`、`test_lifecycle.py`、`test_manifest.py`、`test_metrics.py`、`test_normalize.py`、`test_opencc_conv.py`、`test_platform_layer.py`、`test_punct_norm.py`、`test_runner.py`、`test_single_instance.py`、`test_tw_terms.py`。
   - 新增 8 檔：`test_ui_events.py`、`test_ui_overlay.py`、`test_ui_corrections.py`、`test_ui_history_repo.py`、`test_ui_postprocess_lab.py`、`test_ui_config_editor.py`、`test_ui_workbench_server.py`、`test_tray_ui_integration.py`。
3. **Headless 浮動字幕條示範**：`python -m asr_input.ui.demo_overlay --headless --speed 10.0` 完整走過 6 階段且 0 例外、0 Tcl 警告。
4. **真實 `data/logs/history.sqlite3` 唯讀整合實測**：在沙盒啟動 `WorkbenchServer` 連向既有資料庫驗證唯讀查詢——`/api/stats` HTTP 200（`2,979` jobs / `6,237` segments，`0.541s`）、`/api/jobs?page=1&page_size=5` HTTP 200（`0.272s`）、`/api/jobs/<id>` HTTP 200、`/api/settings` HTTP 200（`17` 項）、`/api/architecture` HTTP 200（`6` 階段）、`/api/tw-dict` HTTP 200（`25` 條規則）。

### 已於本機 `.venv`（Python 3.12）補跑全套回歸通過
1. **完整自動化測試（全部 42 個測試檔，共 `466 passed in 7.68s`）**：
   - 首輪 `uv run pytest`（`465 passed, 1 failed in 18.53s`）抓出 `tests/test_main_pipeline.py::test_tw_dict_path_from_config_is_honoured` 因 `build_text_pipeline()` 抽離至 `processing/pipeline.py` 後仍 monkeypatch `asr_input.main.PROJECT_ROOT` 而失敗；修正改為 patch `asr_input.config.PROJECT_ROOT` 後重跑全數通過（含原沙盒略過的 `test_tray_bootstrap.py`、`test_history_store.py`、`test_recording.py`、`test_streaming_queue.py`、`test_streaming_vad_events.py` 等 18 個含 C 擴充套件測試檔）。

### 待桌面實機人工驗收
- 真機 Edge `--app` 視窗開啟、非 headless 置頂浮動條視覺呈現、以及真實麥克風錄音與 `Ctrl+Shift+Backspace` 取消熱鍵手感，需於桌面實際操作驗收。

---

## 三、起床後可直接試用與驗收的指令

1. **先看浮動字幕條實際畫面與動畫（安全無副作用、免 GPU 免麥克風）**：
   ```powershell
   uv run python -m asr_input.ui.demo_overlay
   ```
2. **單獨開操作工作台（看真實 2,979 筆歷史紀錄、單段播音、實驗室與設定）**：
   ```powershell
   uv run python -m asr_input.ui.workbench
   ```
3. **啟動完整新版 Tray（會帶出浮動字幕條、工作台入口與 `Ctrl+Shift+Backspace` 緊急取消）**：
   ```powershell
   uv run python -m asr_input.tray
   ```
4. **檢視分段 commit 紀錄（未執行 `git push`）**：
   ```powershell
   git log -n 10 --oneline
   ```
