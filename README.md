# zhtw-voice-typing

Windows 上的本機語音輸入工具，輸出繁體中文。按快捷鍵說話，在自己的 NVIDIA GPU 上辨識，結果複製到剪貼簿。

Local voice typing for Traditional Chinese (Taiwan) on Windows, running faster-whisper on your own NVIDIA GPU.

## 功能

- **本機語音辨識** — faster-whisper large-v3-turbo，在本機 GPU 執行；可在 `config.yaml` 換成 Qwen3-ASR
- **繁體字形轉換** — OpenCC `s2t` 只轉字形、不改用詞，另補台灣標準字形（纔→才、裏→裡）
- **辨識錯誤修正表** — `data/tw_dict.yaml`，只收實際出現過、不會改錯的錯字
- **分段辨識** — Silero VAD 依停頓切段，邊錄邊辨識，停止後整段一次複製
- **系統匣常駐與全域快捷鍵** — `Ctrl+Shift+Space` 開始／停止，`Ctrl+Shift+Backspace` 取消；閒置 30 分鐘釋放顯示記憶體
- **浮動字幕條** — 置頂、不搶焦點的長條與文字框，顯示錄音狀態與已辨識的文字；可在複製前微調
- **候選字** — 沒把握的字標底線，點了列出其他辨識結果
- **幻覺防護** — 短段辨識異常耗時（多半是生出沒說過的字）時重新處理，救不回來的段捨棄文字、保留音訊
- **操作工作台** — 瀏覽器開啟的本機頁面：歷史紀錄、修正、後處理比較、設定
- **轉錄紀錄** — SQLite 與 FLAC 無損音訊，只存在本機 `data/logs/`

## 現況

- 作者本人日常使用：2026-06 至 2026-12 約 3,200 筆錄音、19 小時
- 啟動到可錄音約 0.4 秒（錄音路徑不載入 PyTorch）
- 只在 Windows 11 與 RTX 4060 上測過；macOS 尚未支援

## 系統需求

- Windows 10／11
- NVIDIA GPU（開發機為 RTX 4060 8 GB）
- Python 3.12、[uv](https://docs.astral.sh/uv/)

## 安裝

```powershell
git clone https://github.com/Harrison-Chiu/zhtw-voice-typing.git
cd zhtw-voice-typing
uv sync
```

第一次載入模型時從 HuggingFace 下載權重（large-v3-turbo 約 1.6 GB），之後使用快取。

## 使用

```powershell
uv run python -m asr_input.tray
```

系統匣出現圖示後，按 `Ctrl+Shift+Space` 開始說話，再按一次停止，文字複製到剪貼簿。

桌面捷徑與開機自動啟動：`scripts\create_desktop_shortcut.ps1`，參數見腳本開頭。

其他入口：

| 指令 | 用途 |
|---|---|
| `uv run python -m asr_input.main` | 終端機版 |
| `uv run python -m asr_input.ui.workbench` | 操作工作台 |
| `uv run python -m asr_input.ui.demo_overlay` | 浮動字幕條離線示範（不需 GPU 與麥克風） |

## 設定

`config.yaml`，各參數的說明寫在檔案註解。

OpenRouter 雲端引擎預設停用；API key 只從環境變數或 Windows 認證管理員讀取，不寫進設定檔。

## 文件

- [`docs/decisions.md`](docs/decisions.md) — 設計決策與依據
- [`docs/roadmap.md`](docs/roadmap.md) — 路線圖
- [`CHANGELOG.md`](CHANGELOG.md) — 變更紀錄
- [`CLAUDE.md`](CLAUDE.md) — 開發規則與架構摘要（寫給 AI 助手）

## 授權

[MIT](LICENSE)。模型權重不隨 repo 散布，各自適用上游授權。

依賴中的 `pystray` 與 `pynput` 是 LGPLv3，本專案以 pip 安裝、未修改原始碼；若打包成單一執行檔散布，要另外處理 LGPL 的義務。
