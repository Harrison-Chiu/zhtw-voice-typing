# 執行計畫：浮動字幕條與操作介面（2026-12-05）

本文件追蹤 2026-12-05 凌晨至中午自主推進的 3 層操作介面建置工程。
規格正本見 [`docs/ui-architecture-plan.md`](../../ui-architecture-plan.md)。

## 執行邊界與硬性規範

1. **零 GPU、零警示音、零雲端 API**：不載入 `torch`、`faster_whisper`、`ctranslate2`、`sounddevice` 實機麥克風，不觸發 `winsound`。
2. **零新增第三方依賴**：僅使用 Python 標準函式庫（`tkinter`、`ctypes`、`http.server`、`sqlite3`、`difflib`、`wave`、`threading`、`secrets`、`urllib`）與既有依賴（`pyyaml`、`opencc`，FLAC 音訊切片僅於函式內延遲匯入 `soundfile`）。不修改 `pyproject.toml` 或 `uv.lock`。
3. **純 Python 頂層匯入（`src/asr_input/ui/*`）**：保持啟動延遲 ~0.4s，且在沙盒 Python 3.13 + pytest 下可完整執行。
4. **公開 repo 隱私保護**：所有文件、測試、示範腳本僅使用合成台灣繁中例句，絕不寫入真實逐字稿或個人音訊路徑。
5. **資料庫與設定安全**：維持 `HistoryStore` `SCHEMA_VERSION = 2` 不變；編修後文字與編修歷史存於 `jobs.metadata_json`，保留原始 `jobs.text` 與 `segments.*`。測試一律使用 `tmp_path`。
6. **分支政策**：分段直接 commit 到 `main`（不執行 `git push`），每次 commit 前跑完 `ruff format`、`ruff check` 與 `pytest`。

## 里程碑檢查清單

- [x] M0：架構規格書 `docs/ui-architecture-plan.md` 與工作追蹤建立
- [x] M1：生命週期取消錄音、VAD/串流事件勾子、`UIEventBus` 與 `UIActions`
- [x] M2：無焦點置頂浮動字幕條 HUD（`win32_overlay.py`、`overlay.py`、`demo_overlay.py`）
- [x] M3：純 Python 歷史檢索倉儲、修正提取與詞表回歸、後期處理實驗室、安全設定編輯器
- [x] M4：本機操作工作台 HTTP+SSE 伺服器、原生感四合一離線 SPA 與 Edge `--app` 啟動器
- [x] M5：整合進 `TrayApp` + Tier 1 體驗升級 + `config.yaml` 安全補預設值
- [x] M6：沙盒全套驗證（ruff、pytest、headless overlay demo、workbench server 實測）
- [x] M7：同步 `roadmap.md`、`TODO.md`、`CHANGELOG.md`、`CLAUDE.md` 與產出收工報告
