# 執行紀錄：2026-12-05 浮動字幕與操作介面

- 啟動時間：2026-12-05 04:18
- 分支：`main`（不執行 `git push`；沙盒內零 GPU／零音效／零外部 API）
- 目標：依 Harrison 2026-12-05 確認的三層介面方向（浮動字幕條 HUD ＋ 極簡 Tray ＋ 按需操作工作台），分階段實作並完成驗證。

## 2026-12-05 04:19 — Milestone 0 完成
- 建立規格書 `docs/ui-architecture-plan.md`、工作計畫 `plan.md` 與紀錄 `progress.md`。
- 註記：沙盒環境禁止寫入 `.git/index.lock`，所有檔案變更保留於工作樹待最後由 Harrison 檢視與 commit。

## 2026-12-05 04:20 — Milestone 1 實作中
- `lifecycle.py` 加入 `EffectKind.CANCEL_CAPTURE` 與 `cancel_capture()`、`streaming_vad.py` 加入 `in_speech`／`current_speech_sec`、`recording.py` 加入 `abort()` 與 `on_vad_state`、`streaming.py` 加入 `on_segment_event`。
- 新增 `src/asr_input/ui/__init__.py`、`src/asr_input/ui/events.py` 與 `tests/test_ui_events.py`。
- 驗證：ruff format/check 通過；`pytest` 111 passed。

## 2026-12-05 04:22 — Milestone 2 實作中
- 新增 `src/asr_input/ui/win32_overlay.py`、`src/asr_input/ui/overlay.py`、`src/asr_input/ui/demo_overlay.py` 與 `tests/test_ui_overlay.py`。
- 修正 Tk 跨執行緒釋放警告（`_clear_widget_refs()` 於 Tk 執行緒結束前釋放元件參考），驗證 26 passed（0 警告）。

## 2026-12-05 04:22 — Milestone 3 實作中
- 修復 `history_store.py:analysis_entries()` 被捨棄／空白段錯顯整筆 job 文字的落差，並建置純 Python 歷史倉儲、修正提取、詞表回歸預覽、後期處理實驗室與安全設定編輯器。
- 驗證：`test_ui_corrections.py`、`test_ui_history_repo.py`、`test_ui_postprocess_lab.py`、`test_ui_config_editor.py` 與既有測試合計 34 passed。

## 2026-12-05 04:24 — Milestone 4 實作中
- 建置 `src/asr_input/ui/workbench_server.py`、`src/asr_input/ui/workbench.py` 與 `src/asr_input/ui/static/{index.html,app.css,app.js}`。
- 驗證：`test_ui_workbench_server.py` 涵蓋 401 權限擋下、403 Origin 阻擋、cookie+token、音訊裁切、修正升格寫入詞表、實驗室與 SSE 串流，全數通過（35 passed）。

## 2026-12-05 04:26 — Milestone 5 實作中
- 整合 `UIEventBus`、`FloatingOverlay`、`WorkbenchServer`、`cancel_capture`、送出前預覽與 Tier 1 Tray 體感優化進 `tray.py`，並安全補齊 `config.yaml` 預設鍵。
- 抽離純 Python `build_text_pipeline()` 至 `processing/pipeline.py`、維持 `_update_runtime_icon()` 零參數相容測試、保護測試 stub 不蓋掉真實套件；`tests/test_tray_ui_integration.py` 等 40 passed。

## 2026-12-05 04:30 — Milestone 6 全套驗證中
- 執行全套純 Python pytest（24 檔）、ruff 全域檢查、headless 浮動條示範與真實 DB 唯讀操作工作台健康檢測。
- 實測結果：
  - `.\.venv\Scripts\ruff.exe format --check src/ tests/ scripts/`：`122 files already formatted`。
  - `.\.venv\Scripts\ruff.exe check src/ tests/ scripts/`：`All checks passed!`。
  - 24 個純 Python 測試檔（含既有 16 檔＋新增 8 檔）：`285 passed in 6.40s`。
  - `python -m asr_input.ui.demo_overlay --headless --speed 10.0`：完整走過 6 階段且無 Tk／`Tcl_AsyncDelete` 警告。
  - 真實 `data/logs/history.sqlite3` 唯讀工作台 API 實測：`/api/stats` 200（`2979 jobs / 6237 segments`, `0.541s`）、`/api/jobs` 200（`0.272s`）、`/api/jobs/<id>` 200、`/api/settings` 200（17 項）、`/api/architecture` 200（6 階段）、`/api/tw-dict` 200（25 條）。

## 2026-12-05 04:32 — Milestone 7 文件同步與收工報告
- 同步 `docs/ui-architecture-plan.md`、`docs/roadmap.md`、`TODO.md`、`CHANGELOG.md`、`CLAUDE.md` 並產出 `report.md`。

## 2026-12-05 13:50 — 本機 `.venv` 完整測試補跑與分段 commit 收尾
- 於本機 `.venv`（Python 3.12）跳出沙盒補跑完整 `uv run pytest`：
  - 首輪（`465 passed, 1 failed in 18.53s`）抓到 `tests/test_main_pipeline.py::test_tw_dict_path_from_config_is_honoured` 因 `build_text_pipeline()` 抽離至 `processing/pipeline.py` 後仍 monkeypatch `asr_input.main.PROJECT_ROOT` 而失敗。
  - 將該測試改為 patch `asr_input.config.PROJECT_ROOT` 後，重驗 `ruff format --check`（122 files）、`ruff check`（All checks passed!）與 `uv run pytest`：**`466 passed in 7.68s`**（涵蓋全部 42 個測試檔，包含原沙盒略過的 18 檔含 C 擴充套件測試）。
- 依 M0–M7 里程碑分段 commit 至 `main`（不執行 `git push`）。
