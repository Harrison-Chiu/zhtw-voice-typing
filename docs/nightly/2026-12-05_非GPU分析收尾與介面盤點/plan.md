# 自動任務計畫：非 GPU 分析、收尾核對與介面／Tray 盤點（2026-12-05）

compact 或中斷接手時先讀這份，再讀同資料夾的 `progress.md`。
每完成一項即 append `progress.md`（時間戳用指令 `Get-Date -Format 'yyyy-MM-dd HH:mm:ss'` 產生）。

## 執行條件與邊界

1. **嚴禁使用 GPU**：GPU 留給隔壁專案；不載入 Whisper／Qwen／llama-server／torch／CUDA。
2. **純離線、零雲端費用**：不呼叫 OpenRouter 或任何外部 API。
3. **夜間不出聲**：不執行 `tray.py`、`test_alert_sound.py` 或任何播放警示音的腳本。
4. **不動 `config.yaml`、不寫入 `data/logs/history.sqlite3`**：所有 DB 查詢一律以唯讀 `file:data/logs/history.sqlite3?mode=ro` + `uri=True` 開啟。
5. **不外洩逐字稿與個人音訊路徑**：repo 內所有檔案（含本資料夾、`TODO.md`、`CHANGELOG.md`、`docs/*.md`）只寫統計數字、規則與合成例子；含逐字稿的中繼輸出只寫進 gitignore 的 `data/logs/review/` 或 `experiments/results/`。
6. **分支政策**：直接在 `main` 分段 commit，絕不 `git push`。
7. **不動生產環境 `tray.py` 行為**：介面與 Tray 改進只做實證盤點與具體提案，等 Harrison 確認再實作。
8. **沙盒環境限制**：沙盒內使用 `$env:PYTHONPATH='src;.venv/Lib/site-packages'` 配系統 Python 3.13.12 與 `.\.venv\Scripts\ruff.exe`，所有新增程式碼僅用標準函式庫 + `opencc` / `pypinyin` / `yaml`（不依賴為 Python 3.12 編譯的 `numpy`/`scipy`/`soundfile`/`PIL`/`pystray`）；測試報告需誠實列出實際跑過與因 C 擴充套件跳過的測試檔。

## 任務與預先定好的判準

1. **第 21 項（`hotwords` 要不要留）**：對唯讀 `history.sqlite3` 依 `min_segment_sec == 1.5` 與日期切出 `pre_0901`、`0901_to_1023`、`post_d31` 三時期，統計慢段（`transcribe_sec > 1.5`）、fallback、捨棄段、訊號命中率，以及 7 個 `hotwords` 與近音錯寫出現次數；目標是盤點 D31 後慢段／回吐是否已收斂、hotwords 日常真實使用頻率，並輸出段 ID 清單供日後有 GPU 時精準 A/B。
2. **第 15 項（錯誤分級與對稱比對機制）**：
   - 新增純 Python 模組 `src/asr_input/eval/diff_compare.py`：輕度正規化（不摺疊重複迴圈）、`difflib` 順序 diff（前後對調算錯）、差異片段類別可獨立開關（含 `homophone`、`near_sound`、`particle` 等）、絕對差異字數 `effective_chars`、所有來源對稱比對（`all_agree` / `single_outlier` / `split_groups` / `all_disagree`）。
   - 以既有快取 `tier_metric/sample.json` 與 `audio_judge/runs.jsonl` 驗證不同開關組合與門檻（`>= 1/2/3/4`）在各段長帶的抓到率與誤抓率；門檻與正式中文名稱留給 Harrison 最後拍板，不使用「強錯／弱錯／乾淨」等舊稱。
   - 現行機制說明與新設計寫進 `docs/error-labels-plan.md` 第 10 節。
3. **H 線第 1 項（來源家族：錯誤相關性分群）**：
   - 新增純 Python 模組 `src/asr_input/eval/families.py`：留一法／外部參考的錯誤相關性（排除兩方皆正確的段落）、bootstrap 95% 信賴區間、UPGMA 階層式分群樹與切分族對照表。
   - 在 ASR 五來源（`fw`、`fr`、`qw`、`aa`、`f3`）與快取音訊裁判跨來源試算，驗證 `fw`/`fr`（同模型錨點）、`aa`/`fw`（異廠錨點）與 `qw`/`f3` 的統計關係；結果記進 `docs/source-families-plan.md` 第 8 節並更新 `docs/roadmap.md`。
4. **第 20 項（常用測試段集合命名與定義）**：實測盤點各固定資料集精確筆數、抽樣方式與真值性質，寫進 `docs/asr-benchmark-proposal.md` §2.3，並更新 `TODO.md` 第 20 項。
5. **階段 2 收尾核對與清理**：逐項核對 `2026-10-14_紀錄品質排查/report.md` 9 題在 repo 的落點，查證 2 處順手記的不一致，刪除 `grep.exe.stackdump`；不擅自刪專案外記憶資料夾或 `worklog-2026-10-record-principles.md`。
6. **久遠介面待辦盤點與 Tray／操作體驗品味審視**：盤點 D/E/F/第 16 項介面待辦，結合 `tray.py`、`lifecycle.py`、`build_log_viewer.py` 與唯讀 `history.sqlite3`／`launcher.log` 的實際使用事件頻率，寫出分層具體提案 `ui_tray_proposals.md`。
7. **全面驗證與收工**：ruff format/check、純 Python pytest 全跑、同步 `TODO.md`／`docs/roadmap.md`／`CHANGELOG.md`、產出 `report.md`、確認 `git status` 無敏感檔案後收工（不 push）。
