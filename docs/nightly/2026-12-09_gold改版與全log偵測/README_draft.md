# ASR Input

本地語音輸入工具。以 faster-whisper 在本機 NVIDIA GPU 上辨識語音，把簡體字形轉成繁體後複製到剪貼簿。
辨識在本機進行；預設不呼叫任何雲端服務。

## 功能

- **語音辨識** — faster-whisper（預設，large-v3-turbo）；可選 Qwen3-ASR。於 `config.yaml` 切換引擎（D1）
- **繁中字形轉換** — OpenCC `s2t`，另補台灣標準字形（纔→才、裏→裡 等，`processing.tw_glyphs`，D6、D27）
- **台灣詞彙在地化** — 預設關閉。`processing.localize_tw_terms: true` 啟用，詞表為 `data/tw_dict.yaml`（D6）
- **分段串流辨識** — VAD（Silero，ONNX Runtime）依靜音切段，逐段辨識。非逐字即時輸出，停止後一次複製（D13）
- **全域快捷鍵與系統匣** — `tray` 常駐，快捷鍵開始與停止錄音；閒置 30 分鐘卸載模型，下次錄音時重新載入
- **浮動字幕條（HUD）** — 置頂、不搶焦點的小型視窗，顯示錄音狀態與段落字幕。入口見 `ui/overlay.py`
- **操作工作台** — 本機 HTTP＋SSE 伺服器與單頁介面，提供歷史紀錄、修正、後處理實驗室與設定編輯。入口見 `ui/workbench.py`
- **幻覺防護** — 辨識耗時超過 1.5 秒時做 RMS 正規化與縮短靜音門檻重切（D14、D25）。重切後仍無效的極短段捨棄文字，保留音訊與各次嘗試（D15、D16）
- **取消錄音與複製前預覽** — `Ctrl+Shift+Backspace` 放棄本次錄音；系統匣選單可開「複製前預覽」，轉完先在浮動字幕條確認或微調再複製
- **轉錄紀錄** — `data/logs/history.sqlite3`；錄音以 FLAC 保存（D26）

## 近期行為

- 段落下限 1.5 秒：短於此的段併進下一段，停頓超過 3 秒才單獨送出（D31）
- 整段（含停頓）超過 29.5 秒就切（D33）
- 輸出只是提示詞回吐的段，或整段只有「呃」的段，不進輸出；音訊與嘗試紀錄仍保留（D29、D30）
- 段與段之間不是最後一段的段尾「……」改為「，」（D32，暫時）

完整決策與依據見 [`docs/decisions.md`](docs/decisions.md)。

## 系統需求

- Windows 10 或 11
- NVIDIA GPU（開發機為 RTX 4060 8 GB）。torch 使用 CUDA 12.4 版 wheel，依 `pyproject.toml` 的 `pytorch-cu124` 索引安裝
- Python 3.12 以上
- [uv](https://docs.astral.sh/uv/) 套件管理工具

## 安裝

```bash
git clone <repo-url>   # 〔待確認：clone 網址與資料夾名稱，見下方「跟現行版差在哪」第 1 條〕
cd <專案資料夾>
uv sync                # 建立 .venv 並安裝依賴
```

首次載入模型時會從 HuggingFace 下載模型權重（faster-whisper large-v3-turbo 約 3.4 GB），之後使用快取。

## 使用

```bash
uv run python -m asr_input.tray                             # 系統匣版（快捷鍵與浮動字幕條）
uv run python -m asr_input.tray --startup-mode autostart    # 開機啟動用：首次錄音時才載入模型
uv run python -m asr_input.main                             # CLI 版（終端機互動）
uv run python -m asr_input.ui.workbench                     # 操作工作台（獨立啟動）
uv run python -m asr_input.ui.demo_overlay                  # 離線示範浮動字幕條（不需 GPU 或麥克風）
```

### 桌面捷徑

```powershell
powershell -ExecutionPolicy Bypass -File scripts\create_desktop_shortcut.ps1
```

預設在桌面建立 ASR Input 捷徑，經由 `scripts/start_tray.vbs` 無視窗啟動。參數見該腳本。
無視窗版的輸出寫在 `data/logs/launcher.log`。

### 測試與檢查

```bash
uv run pytest           # 單元測試（tests/）
uv run ruff check src/  # lint
```

## 設定

- `config.yaml` — 引擎、裝置、語言、後處理與串流參數。各參數的說明寫在檔案註解內
- `data/tw_dict.yaml` — 台灣詞彙與已知修正的詞表
- `data/logs/` — 紀錄與音訊，不進版控

OpenRouter 雲端引擎預設停用。API key 只從環境變數或 Windows Credential Manager 讀取，不寫入 `config.yaml`。啟用方式見 `config.yaml` 的 OpenRouter 區塊。

## 文件

- 工作規則與架構摘要：[`CLAUDE.md`](CLAUDE.md)
- 設計決策（D 編號，含依據與重議條件）：[`docs/decisions.md`](docs/decisions.md)
- 路線圖與各線狀態：[`docs/roadmap.md`](docs/roadmap.md)；近期待辦：[`TODO.md`](TODO.md)
- 實驗腳本與結果說明：[`experiments/README.md`](experiments/README.md)
- 評測規格：[`docs/asr-benchmark-proposal.md`](docs/asr-benchmark-proposal.md)
- 浮動字幕條與操作介面架構：[`docs/ui-architecture-plan.md`](docs/ui-architecture-plan.md)
- 變更紀錄：[`CHANGELOG.md`](CHANGELOG.md)

## 技術棧

faster-whisper · Qwen3-ASR · OpenCC · PyTorch（CUDA） · ONNX Runtime · uv · ruff

## 授權

本專案以 [MIT License](LICENSE) 釋出。模型權重不隨 repo 散布，各自適用其上游授權。

`pystray` 與 `pynput` 為 LGPLv3。本專案以 pip 安裝且未修改其原始碼，因此不影響本專案的授權；若日後打包成單一執行檔散布，需另行確認 LGPL 的相應義務。〔待確認：此段依據原 README 授權段（2026-09-01 查得），請確認是否保留在對外 README〕

## 跟現行版差在哪、為什麼

1. **標題與 repo 名：未改，標〔待確認〕。** 標題保留「ASR Input」，與 `pyproject.toml` 的 `name = "asr-input"` 及本機資料夾一致。但 `git remote` 指向 `zhtw-voice-typing`，兩者不一致。要統一需由 Harrison 決定是改標題或改 remote 名。安裝段的 clone 網址也因此未填，改成佔位
2. **拿掉英文副標與英文導言**：屬宣傳句，不帶事實
3. **拿掉「為什麼有這個專案」整段**：敘事段，含冷啟動秒數、解碼倍數、回吐與標點等數字，會隨實作漂移。事實改連到 `docs/decisions.md`（D5、D13、D18、D19、D24）
4. **拿掉「作者每天用它跟 Claude Code 講話」**：個人敘述，與安裝或使用無關
5. **拿掉原「實驗數據都在 CLAUDE.md」**：錯誤。實驗與決策在 `docs/decisions.md`、`docs/roadmap.md`、`experiments/README.md`，改成「文件」一節的連結
6. **「143 筆人工標註」整句拿掉**：錯誤。依 `docs/roadmap.md`，那 143 筆是 Claude 逐筆標註，Harrison 未複核。原段落隨第 3 條一併移除。若要保留，應寫成「143 筆由 Claude 判讀，未經人工複核（見 `docs/roadmap.md`）」
7. **功能清單改為「名詞 — 技術說明」**：移除「狀態圖示」「非阻塞生命週期」等描述。前者的細節在 tray 程式與 CHANGELOG，後者的概念留在「分段串流辨識」與「全域快捷鍵與系統匣」
8. **新增浮動字幕條（HUD）與操作工作台**：現行版未提及。入口依 `ui/overlay.py`、`ui/workbench.py` 的 docstring
9. **新增「近期行為」一節**：列 D29–D33 的行為，每條一行並連到 D 編號。原文沒有這些內容，因此為新增
10. **功能清單的 VAD 描述更正**：原版未寫 VAD 實作；現行 VAD 走 ONNX Runtime 不 import torch（D13），草稿加上 `Silero，ONNX Runtime`
11. **系統需求**：保留 Windows、NVIDIA GPU、Python 3.12、uv。加上 CUDA 12.4 wheel 索引的說明（依 `pyproject.toml`）。GPU 的 8 GB 只標為開發機配置，不寫成最低需求
12. **安裝**：`cd asr-input` 改為 `cd <專案資料夾>`，clone 網址改佔位（見第 1 條）。首次下載「數 GB」改為「約 3.4 GB」（依 CLAUDE.md，實際大小依所選模型而異）
13. **桌面捷徑的參數表拿掉**：參數會變動，腳本是正本。改連到 `scripts/create_desktop_shortcut.ps1`
14. **OpenRouter 段縮短**：拿掉 keyring 指令與「雲端音訊會傳給 OpenRouter」等細節。預設停用這件事保留。細節指向 `config.yaml`
15. **「設定」一節新增**：`config.yaml`、`data/tw_dict.yaml`、`data/logs/` 的位置與用途（原文只提「設定在 config.yaml」）
16. **文件連結收斂**：移除 benchmark、faster-whisper 計畫、VAD E0–E6 等各別連結，改收進 `docs/` 與 `experiments/README.md`。這些檔名會隨實驗增減
17. **授權段**：依賴套件授權清單拿掉（會隨依賴變動），保留 MIT 與 LGPL 注意事項。LGPL 那句標〔待確認〕，請 Harrison 決定是否對外保留
18. **技術棧**：補上 ONNX Runtime、PyTorch（CUDA）標明版本來源，其他不變
19. **新增取消錄音與複製前預覽**：子代理初稿因未查證而略過；主代理查過 `tray.py`（`DEFAULT_CANCEL_HOTKEY = "ctrl+shift+backspace"`、系統匣選單的預覽勾選）後補上

---
〔夜間任務 2026-12-09 備註〕初稿由 Haiku 子代理照 CLAUDE.md「對外文件的寫法」寫，主代理複查並補第 19 條。
採用前要 Harrison 決定：標題與 repo 名（`asr-input` 對 `zhtw-voice-typing`）、LGPL 注意事項是否保留。
