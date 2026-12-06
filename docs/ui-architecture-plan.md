# ASR Input 操作介面架構規格（三層介面設計）

本文件定義 ASR Input 的三層操作介面架構與視覺語言，作為介面開發與後續維護的規格正本。

## 1. 產品定位與三層架構

依使用者確認的方向〔Harrison 2026-12-05〕，介面分為三個職責清楚的層級，共用同一套狀態機與視覺語言：

1. **浮動字幕條 HUD（日常互動主角）**
   - 採**雙視窗分離架構**：互動控制條（固定寬度 368 邏輯像素，狀態文字、按鈕、段數與懸停都不改變寬度；結果狀態收起波形、高對比預設不透明度 `0.90`、滑鼠移入平滑提升至 `0.98`，全條非按鈕區可拖曳並支援水平中心磁吸／雙擊置中／無邊框深色主題右鍵選單與頂部或底部中央快速停靠）＋ 獨立浮動字幕窗（套用 `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE` **滑鼠穿透**與像素精確換行 `tk.Label`，固定寬度 462 邏輯像素、字幕長短只改變高度，高對比閱讀預設 `0.92`，支援 **Hover-to-Ghost 滑鼠靠近自動淡避至 `0.12`** 方便檢視或點擊下方畫面、沒文字時完全隱藏、並支援右鍵選單或 Tray 即時開關字幕顯示）。
   - 提供可熱切換的外觀主題（預設 `smoke` 深霧／`frost` 淺霧／`glass` 極簡透）與造型（預設 `pill` 極簡膠囊／`bar` 細長方條），並維持工作區感知（`SPI_GETWORKAREA`）的預設底部中央或頂部中央且不搶打字焦點。
   - 提供完整版視覺導引（即時音量波形、VAD 語音脈動、辨識中琥珀色閃爍、麥克風靜音／無資料警告、排隊徽章）與**段落級即時字幕**。
   - 支援錄音中緊急取消、結束後短暫停留複製／快速微調，以及可切換的「送出前預覽編輯」模式。
2. **System Tray（極簡常駐錨點）**
   - 維持極簡 16×16 狀態圖示與克制選單，作為浮動字幕條的簡化版與背景常駐入口。
   - 提供開啟工作台、緊急取消目前錄音、切換浮動字幕條／送出前預覽開關、模型載入卸載與近期 5 筆結果快貼。
3. **App 本體／操作工作台（按需開啟，不拖慢啟動）**
   - 點擊後才啟動本機 HTTP+SSE 伺服器，並以無邊框桌面模式（Edge `--app` 視窗，退路為預設瀏覽器）開啟。
   - 整合四個面板：**即時與總覽**、**歷史紀錄**（倒序分頁、搜尋、單段音訊裁切播放、`raw / processed / final` 三路對照、線上微調）、**修正與後期處理實驗室**（人工修正提煉、同音誤辨識風險評估、詞表回歸預覽、管線逐階觀察）、**設定與系統架構**（安全編寫 `config.yaml`＋即時生效通知＋系統管線對照）。

## 2. 設計原則與已排除的衝突

1. **段落級即時字幕優先於字級串流〔建議〕**
   - `StreamingVAD` + `faster-whisper` 在現有架構中已於每段語音停頓時即時完成轉錄；將這層段落輸出直接推送至浮動條，零額外 GPU 負載、不改變準確率，且文字不會反覆跳動重寫。
2. **預設不搶焦點，主動點擊微調才暫時取得焦點〔建議〕**
   - 錄音與字幕更新期間保持 `WS_EX_NOACTIVATE`，讓編輯器／瀏覽器游標留在原位；只有使用者點擊「微調」或進入「送出前預覽編輯」時才暫時移除 `WS_EX_NOACTIVATE`，完成或按 `Esc` 即恢復。
3. **保持 ~0.4 秒冷啟動（核心與介面解耦）〔建議〕**
   - `src/asr_input/ui/` 全模組頂層禁止匯入 `numpy`、`PIL`、`soundfile`、`pystray`、`pynput` 或 `torch`。
   - `TrayApp` 僅輕量初始化純 Python `UIEventBus`；`FloatingOverlay` 執行於獨立 daemon `tkinter` 執行緒；`WorkbenchServer` 採按需啟動（lazy start）。
4. **預設不打斷心流〔建議〕**
   - 預設維持「停止錄音後自動寫入剪貼簿」，浮動條短暫停留（`3.5s`）供快速檢視或點擊微調；提供可切換的 `preview_before_copy` 模式給需要送出前人工把關的長文情境。
5. **宣告 DPI 感知，版面尺寸以邏輯像素計〔實測 2026-12-07〕**
   - 沒宣告時 `python.exe` 是 DPI unaware，在 125% 縮放的螢幕上 Windows 會把整個視窗點陣放大，浮動字幕條的字因此模糊。
     重現：`.venv\Scripts\python.exe -c "import ctypes; v=ctypes.c_int(); ctypes.windll.shcore.GetProcessDpiAwareness(0, ctypes.byref(v)); print(v.value)"` 印出 `0`（unaware）。
   - `tray.main()` 與離線示範在建立任何視窗前呼叫 `win32_overlay.enable_dpi_awareness()`（system aware）。不用 per-monitor：
     Tk 只有一個全域縮放、不處理 `WM_DPICHANGED`，per-monitor 會讓字幕條在縮放比例不同的第二螢幕上尺寸不對〔推測〕依據：Tk 8.6 Windows 版行為。
   - 版面數字寫的是 96 dpi 的邏輯像素，由 `FloatingOverlay._px()` 換算；字型用 point，Tk 自己會縮放。
     存在 `history.sqlite3` 的 `overlay_pos_x/y` 也是邏輯像素，所以開不開 DPI 感知，位置都一致。
6. **資料庫相容性與公開 repo 隱私〔實測〕**
   - 維持 `HistoryStore` `SCHEMA_VERSION = 2` 不變；工作台編修後的 `final_text` 與 `edit_history` 存進 `jobs.metadata_json`，保留原始 `jobs.text` 與 `segments.*` 作為 ASR 稽核來源。

## 3. 統一視覺狀態語言

| 狀態 (`phase`) | 主色調 | Tray (16×16) | 浮動字幕條 HUD |
|---|---|---|---|
| `starting` / `loading` | 灰藍 `#607D8B` | 灰藍圓＋三點 | （可選）顯示模型載入進度與耗時 |
| `unloaded` / `idle` | 深灰 `#455A64` / 綠 `#43A047` | 靜止圓點 | 預設自動隱藏；滑鼠懸停或釘選時停留 |
| `recording` | 紅 `#E53935` | 紅圓＋外環脈動＋段數 | 展開波形脈動＋計時／段數＋即時段落字幕＋取消鈕 |
| `transcribing` | 琥珀 `#FB8C00` | 琥珀閃爍＋段數 | 琥珀呼吸燈＋辨識中狀態＋已累積段落字幕 |
| `stopping` | 白圈＋紅/琥珀 | 白色外框收斂環 | 顯示「尾段收斂中…」並等待最後片段 |
| `copied` | 翡翠綠 `#43A047` | 回綠 | 顯示「已複製 · N 字」與複製／微調／工作台鈕，停留後淡出 |
| `preview` | 靛藍 `#5C6BC0` | 待機綠 | 展開內嵌編輯框，待確認套用後再寫入剪貼簿 |
| `empty` | 灰 `#607D8B` | 回待機 | 短暫提示「未偵測到可用內容，已保留原剪貼簿」後自動隱藏 |
| `warning` / `error` | 琥珀 / 深紅 `#C62828` | `!` / `×` | 頂部顯眼警告條（例：未偵測到聲音／可能靜音、資料流中斷） |

## 4. 模組拆分與資料流

```text
RecordingSession (on_level / on_vad_state / on_segment / on_status)
  └─▶ StreamingSession (on_transcribing / on_partial / on_segment_event / on_segment_done)
        └─▶ TrayApp (LifecycleMachine + HistoryStore + Pipeline)
              │
              ├──▶ UIEventBus (純 Python 執行緒安全狀態快照與事件匯流排)
              │      ├──▶ FloatingOverlay (獨立 Tk 執行緒, queue.Queue + after(33ms))
              │      └──▶ WorkbenchServer (/api/events SSE 即時推送)
              │
              └──◀ UIActions (統一動作分派：錄音/取消/模型/預覽/複製/編修/重載設定)
```

- `src/asr_input/ui/events.py`：`UIStateSnapshot`、`UIEventBus`、`UIActions`。
- `src/asr_input/ui/win32_overlay.py`：Windows `ctypes` 視窗樣式（DPI 感知宣告 `enable_dpi_awareness`、置頂、工具視窗、`WS_EX_NOACTIVATE` 切換、`WS_EX_LAYERED | WS_EX_TRANSPARENT` 滑鼠穿透、Win11 DWM 圓角與深淺邊框切換、系統工作區 `get_work_area` 與游標矩形偵測 `is_pointer_in_rect`、工作區夾持、水平中心磁吸 `snap_horizontal_center` 與字幕隨動定位）。
- `src/asr_input/ui/overlay.py`：`OVERLAY_THEMES`、`OverlayConfig`、`OverlayVisibilityController`、`WaveformSmoother`、`format_subtitle_lines`、`clamp_subtitle_parts`、`FloatingOverlay`（高對比雙視窗管理、多行 CJK 字幕精確換行、Hover-to-Ghost 靠近自動淡避、自訂主題化右鍵選單、頂部／底部中央停靠與外觀熱重載）。
- `src/asr_input/ui/demo_overlay.py`：純離線無 GPU 腳本化示範程式（支援 `--headless`、`--theme`、`--style`、`--opacity`）。
- `src/asr_input/ui/corrections.py`：`difflib` 修正片段提取、風險提示、`data/tw_dict.yaml` 原子讀寫。
- `src/asr_input/ui/history_repo.py`：純 Python `sqlite3` 唯讀／編修倉儲、規則全庫影響預覽、`.wav`/`.flac` 區段音訊裁切。
- `src/asr_input/ui/postprocess_lab.py`：呼叫真實後處理管線產生逐步驟 diff 追蹤。
- `src/asr_input/ui/config_editor.py`：`SETTINGS_SCHEMA`、保留註解的安全寫入與 `.bak` 備份。
- `src/asr_input/ui/workbench_server.py` 與 `static/{index.html,app.css,app.js}`：本機 HTTP+SSE 伺服器與四合一工作台前端。
- `src/asr_input/ui/workbench.py`：Edge `--app` 桌面視窗啟動與獨立 CLI 入口。

## 5. 本機伺服器安全邊界

- 僅綁定 `127.0.0.1`（預設 `port: 0` 隨機可用埠），不對區網或外部開放。
- 每次啟動產生隨機 session token（`secrets.token_urlsafe(24)`）；`GET /?token=<tok>` 驗證後設定 `HttpOnly; SameSite=Strict` cookie，所有 `/api/*` 要求有效 cookie 或 `X-ASR-Token` 標頭，未授權回傳 `401`。
- 寫入型 `POST` 端點檢查 `Origin`／`Sec-Fetch-Site` 僅允許本機同源請求，防範跨站請求偽造。
- 音訊切片端點 `/api/audio/clip` 解析路徑後驗證必須位於 `history.sqlite3` 所在資料目錄下，阻擋路徑穿越。

## 6. 實作狀態與啟動方式〔實測 2026-12-05〕

三層介面已全部落地實作並通過純 Python 單元／整合測試：

```bash
# 1. 離線腳本化示範浮動字幕條（無需 GPU、無需麥克風，可見完整動畫與字幕浮出）
uv run python -m asr_input.ui.demo_overlay

# 2. 獨立啟動操作工作台（以 Edge --app 視窗開啟四合一介面，連線既有 history.sqlite3 與 config.yaml）
uv run python -m asr_input.ui.workbench

# 3. 啟動整合版 System Tray（自動啟用浮動字幕條、錄音緊急取消 Ctrl+Shift+Backspace 與工作台入口）
uv run python -m asr_input.tray
```
