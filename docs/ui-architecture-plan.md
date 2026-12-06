# ASR Input 操作介面架構規格（三層介面設計）

本文件定義 ASR Input 的三層操作介面架構與視覺語言，作為介面開發與後續維護的規格正本。

## 1. 產品定位與三層架構

介面分三層，共用同一套狀態機與視覺語言。方向來自 Harrison 描述的需求〔Harrison 2026-12-05〕，
三層的切法是 2026-12-05 夜間任務（Gemini，Antigravity）依這段話整理的：

> 因為目前的輸入它其實不會即時的顯示，那那個其實對操作是有影響的……有點像是浮動的字幕的那種感覺，所以它就會浮動在上面，然後它就會把部分的東西用顯示的方式顯示出來。那原本的系統的 tray 它就是一個簡化版本的內容……它有可能會是獨立開，或是寫在一起，我目前還沒有直接決定。它也有可能是實際上 APP 的本體，還有一些設定、歷史紀錄……目前都只是比較概念性的想法，所以你可以幫我補充一下

（Antigravity 對話紀錄 `~/.gemini/antigravity/brain/6ee72184…/.system_generated/logs/transcript.jsonl`，台灣時間 04:04）


1. **浮動字幕條 HUD（日常互動主角）**
   - 兩個視窗：
     - **長條**（互動控制條）：固定寬度 368 邏輯像素，狀態文字欄固定字寬，段數、按鈕、懸停都不改變寬度；結果狀態收起波形。
       不透明度平常 `0.90`、滑鼠移入 `0.98`。非按鈕區都可拖曳，水平中心磁吸、雙擊置中；右鍵選單可移到底部中央或重設回上方中央。
     - **字幕窗**：滑鼠穿透（`WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE`），固定寬度 462 邏輯像素，字幕長短只改變高度；
       不透明度 `0.92`，滑鼠靠近時淡到 `0.12`（Hover-to-Ghost）；還沒有文字時不顯示；可從右鍵選單或 Tray 關掉。
   - 預設位置是工作區（`SPI_GETWORKAREA`）上方中央，字幕窗在長條下方。不搶打字焦點。
     理由：放在下方會擋到多數軟體的文字輸入框〔Harrison 2026-12-07〕
     「因為在下方你剛剛也有看到那個截圖，就是它會擋到可能大部分的軟體的文字輸入對話框之類的，所以好像上方中間的位置可以把它當成預設之類的，就是至少我自己目前是把它設定在那個位置啦。」
   - 出現淡入 0.15 秒（ease-out）、消失淡出 0.12 秒（ease-in）；Windows「動畫效果」關閉時不做動畫。
     2026-12-07 前出現時約 0.25 秒指數趨近、消失是直接不見，Harrison〔Harrison 2026-12-07〕：「首先漸變稍微有一點慢，可能可以再快一點點，我不確定你原本抓的數字是有沒有什麼依據，還是說我就憑感覺說」。
     秒數照常見的 UI 動態慣例（退場比進場短、進場減速、退場加速）憑感覺抓，沒有量測依據〔推測〕
   - 外觀主題 `smoke` 深霧／`frost` 淺霧／`glass` 極簡透、造型 `pill` 膠囊／`bar` 細長條可熱切換，預設 `smoke`＋`pill`（Harrison 2026-12-07 在用的組合）。
   - 長條顯示的資訊：狀態圓點、狀態文字（錄音計時、段數）、音量波形、取消／複製／微調鈕；警告與錯誤以長條內的橫幅顯示。
     字幕窗顯示**段落級即時字幕**。
   - 2026-12-07 拿掉長條上的三個標記（`+N` 排隊工作、`濾N` 本次捨棄的段、`待試N` 失敗待重試）。它們是 2026-12-05 夜間任務加的，
     以關鍵詞（徽章、佇列、濾、排隊）查 Antigravity 對話紀錄找不到 Harrison 提過〔實測 2026-12-07〕；助手說明「濾N 看不出丟了什麼、
     待試N 很少出現、+N 有用」後，Harrison 回「拿掉好了」〔Harrison 2026-12-07〕。排隊中的工作仍會讓浮動條保持顯示
   - 支援錄音中緊急取消、結束後短暫停留複製／快速微調，以及可切換的「送出前預覽編輯」模式。
2. **System Tray（極簡常駐錨點）**
   - 維持極簡 16×16 狀態圖示與克制選單，作為浮動字幕條的簡化版與背景常駐入口。
   - 提供開啟工作台、緊急取消目前錄音、切換浮動字幕條／送出前預覽開關、模型載入卸載與近期 5 筆結果快貼。
3. **App 本體／操作工作台（按需開啟，不拖慢啟動）**
   - 點擊後才啟動本機 HTTP+SSE 伺服器，並以無邊框桌面模式（Edge `--app` 視窗，退路為預設瀏覽器）開啟。
   - 整合四個面板：**即時與總覽**、**歷史紀錄**（倒序分頁、搜尋、單段音訊裁切播放、`raw / processed / final` 三路對照、線上微調）、**修正與後期處理實驗室**（人工修正提煉、同音誤辨識風險評估、詞表回歸預覽、管線逐階觀察）、**設定與系統架構**（安全編寫 `config.yaml`＋即時生效通知＋系統管線對照）。

## 2. 設計原則與已排除的衝突

第 1–4 條是 2026-12-05 夜間任務（Gemini）提出並已實作的做法；以關鍵詞查 Antigravity 對話紀錄，沒找到 Harrison 逐條表示同意的原話〔實測 2026-12-07〕。
條件改變時可以直接重議。

1. **段落級即時字幕優先於字級串流**
   - `StreamingVAD` + `faster-whisper` 在現有架構中已於每段語音停頓時即時完成轉錄；將這層段落輸出直接推送至浮動條，零額外 GPU 負載、不改變準確率，且文字不會反覆跳動重寫。
2. **預設不搶焦點，主動點擊微調才暫時取得焦點**
   - 錄音與字幕更新期間保持 `WS_EX_NOACTIVATE`，讓編輯器／瀏覽器游標留在原位；只有使用者點擊「微調」或進入「送出前預覽編輯」時才暫時移除 `WS_EX_NOACTIVATE`，完成或按 `Esc` 即恢復。
3. **保持 ~0.4 秒冷啟動（核心與介面解耦）**
   - `src/asr_input/ui/` 全模組頂層禁止匯入 `numpy`、`PIL`、`soundfile`、`pystray`、`pynput` 或 `torch`。
   - `TrayApp` 僅輕量初始化純 Python `UIEventBus`；`FloatingOverlay` 執行於獨立 daemon `tkinter` 執行緒；`WorkbenchServer` 採按需啟動（lazy start）。
4. **預設不打斷心流**
   - 預設維持「停止錄音後自動寫入剪貼簿」，浮動條短暫停留（`3.5s`）供快速檢視或點擊微調；提供可切換的 `preview_before_copy` 模式給需要送出前人工把關的長文情境。
5. **宣告 DPI 感知，版面尺寸以邏輯像素計〔實測 2026-12-07〕**
   - 沒宣告時 `python.exe` 是 DPI unaware，在 125% 縮放的螢幕上 Windows 會把整個視窗點陣放大，浮動字幕條的字因此模糊。
     重現：`.venv\Scripts\python.exe -c "import ctypes; v=ctypes.c_int(); ctypes.windll.shcore.GetProcessDpiAwareness(0, ctypes.byref(v)); print(v.value)"` 印出 `0`（unaware）。
   - `tray.main()` 與離線示範在建立任何視窗前呼叫 `win32_overlay.enable_dpi_awareness()`（system aware）。不用 per-monitor：
     Tk 只有一個全域縮放、不處理 `WM_DPICHANGED`，per-monitor 會讓字幕條在縮放比例不同的第二螢幕上尺寸不對〔推測〕依據：Tk 8.6 Windows 版行為。
   - 版面數字寫的是 96 dpi 的邏輯像素，由 `FloatingOverlay._px()` 換算；字型用 point，Tk 自己會縮放。
     存在 `history.sqlite3` 的 `overlay_pos_x/y` 也是邏輯像素，所以開不開 DPI 感知，位置都一致。
6. **波形：色相留給狀態圓點，波形只用亮度表示 VAD；高度是高出噪音底的分貝**
   - 圓點的色相表示處理狀態（灰＝未就緒、綠＝就緒或已複製、紅＝錄音、琥珀＝辨識中、靛藍＝預覽、深紅＝錯誤）。
     「圓點只表示處理狀態、VAD 不放圓點」是助手提議，Harrison 回〔Harrison 2026-12-07〕
     「我看一下圓點指表示〔補註：只表示〕處理的狀態嗎？好，我覺得可以耶。」
   - 波形在 VAD 判定說話時用亮色（深霧主題 `#F1F5F9`），其他時候用暗色（`#4B5567`）〔建議〕依據：一個色相只表示一件事，辨識中已由圓點表示；
     2026-12-07 前辨識中會把整條波形染成琥珀，蓋掉 VAD 狀態。已實作，等 Harrison 試用後定案
   - 高度由 `events.LevelMeter` 換算：取高出噪音底的分貝，超過 1.5 dB 才起跳，再 12 dB 到滿格；噪音底遇到更小的值立刻下降、平常每次更新只上升 0.04 dB（約每秒 0.5 dB）。
     原本固定「RMS 0.025＝滿格」，在 Harrison 的環境下靜音就有約三成高。〔實測 2026-12-07〕最近 40 次錄音、64 ms 區塊：全部區塊第 10 百分位 RMS 0.0074、
     VAD 段內中位數 0.0165；換成 `LevelMeter` 後，段內中位數 0.41、第 90 百分位 1.0，段外 85% 是 0。
     重現：讀 `history.sqlite3` 最近 40 筆 `jobs.audio_path`，逐 64 ms 算 RMS，以 `segments.start_sample/end_sample` 分段內外，依序餵給 `LevelMeter().level()`。
     噪音底是自動追蹤的，不針對特定麥克風
7. **資料庫相容性與公開 repo 隱私〔實測〕**
   - 維持 `HistoryStore` `SCHEMA_VERSION = 2` 不變；工作台編修後的 `final_text` 與 `edit_history` 存進 `jobs.metadata_json`，保留原始 `jobs.text` 與 `segments.*` 作為 ASR 稽核來源。

## 3. 統一視覺狀態語言

| 狀態 (`phase`) | 主色調 | Tray (16×16) | 浮動字幕條 HUD |
|---|---|---|---|
| `starting` / `loading` | 灰藍 `#607D8B` | 灰藍圓＋三點 | （可選）顯示模型載入進度與耗時 |
| `unloaded` / `idle` | 深灰 `#455A64` / 綠 `#43A047` | 靜止圓點 | 預設自動隱藏；滑鼠懸停或釘選時停留 |
| `recording` | 紅 `#E53935` | 紅圓＋外環脈動＋段數 | 紅點＋計時／段數＋波形（說話亮、其他暗）＋即時段落字幕＋取消鈕；錄音中有段在辨識時圓點轉琥珀 |
| `transcribing` | 琥珀 `#FB8C00` | 琥珀閃爍＋段數 | 琥珀點＋暗色波形微光＋已累積段落字幕 |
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

- `src/asr_input/ui/events.py`：`UIStateSnapshot`、`UIEventBus`、`UIActions`、`LevelMeter`（音量換算）。
- `src/asr_input/ui/win32_overlay.py`：Windows `ctypes` 視窗樣式（DPI 感知宣告 `enable_dpi_awareness`、Windows 動畫設定 `animations_enabled`、置頂、工具視窗、`WS_EX_NOACTIVATE` 切換、`WS_EX_LAYERED | WS_EX_TRANSPARENT` 滑鼠穿透、Win11 DWM 圓角與深淺邊框切換、系統工作區 `get_work_area` 與游標矩形偵測 `is_pointer_in_rect`、工作區夾持、水平中心磁吸 `snap_horizontal_center` 與字幕隨動定位）。
- `src/asr_input/ui/overlay.py`：`OVERLAY_THEMES`、`OverlayConfig`、`OverlayVisibilityController`、`WaveformSmoother`、`format_subtitle_lines`、`clamp_subtitle_parts`、`FloatingOverlay`（雙視窗管理、出現／消失淡入淡出、多行中文字幕換行、Hover-to-Ghost 靠近淡避、自訂右鍵選單、上方／底部中央停靠與外觀熱重載）。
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
