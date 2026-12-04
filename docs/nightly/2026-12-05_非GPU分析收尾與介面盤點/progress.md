# 執行紀錄：2026-12-05 非 GPU 分析、收尾核對與介面盤點

- 開跑時間：2026-12-05 03:23:08
- 分支：`main`（嚴禁 GPU、嚴禁雲端 API、嚴禁播放音效、嚴禁寫入 `history.sqlite3` 或改動 `config.yaml`、嚴禁 `git push`）
- 步驟 0 完成：建立 `plan.md` 與 `progress.md`。

## 步驟 1：第 21 項（`hotwords` 要不要留）— D31 上線後真實紀錄離線盤點（2026-12-05 03:24:28）

- 腳本：`experiments/post_d31_hotwords_audit.py`（唯讀開啟 `data/logs/history.sqlite3`，全庫 `jobs=2979`、`segments=6237`，時間範圍 `2026-06-17T08:03Z` ～ `2026-12-04T18:54Z`）。
- 時期切分：以 `jobs.metadata_json` 首次出現 `streaming_config.min_segment_sec == 1.5` 的時間 `2026-10-26T09:41:33Z` 為 D31 起點（共 464 個 D31 jobs）：
  - `pre_0901`（`< 2026-09-01`）：`jobs=1852`、`segs=2876`、`audio=9.17h`、`transcribe=2039.2s`
    - 慢段（`>1.5s`）：`67/2876 (2.33%)`，佔轉錄時間 `220.2/2039.2s (10.80%)`，`<3s` 佔 42 段、`prompt-echo=7`。
  - `0901_to_d31`（`2026-09-01` ～ `2026-10-26T09:41Z`）：`jobs=663`、`segs=1853`、`audio=5.17h`、`transcribe=1208.0s`
    - 慢段（`>1.5s`）：`26/1853 (1.40%)`，佔轉錄時間 `98.2/1208.0s (8.13%)`，整段捨棄 12 段（`short_segment_hallucination`）、fallback 10（exhausted 6）、已採用訊號含 `prompt-echo=2`。
  - `post_d31`（`2026-10-26T09:41Z` ～ `2026-12-04T18:54Z`）：`jobs=464`、`segs=1508`、`audio=3.61h`、`transcribe=883.3s`
    - `<1.5s` 段比例從 `8.8%`（`0901_to_d31`）降至 `4.3%`（`23+42=65/1508`）。
    - 慢段（`>1.5s`）：僅 **`2/1508 (0.13%)`**，佔轉錄時間 **`6.3/883.3s (0.72%)`**（1 段被 D15/D16 捨棄、1 段 fallback 成功；**`fallback_exhausted=0`、`prompt-echo=0`**）。
    - 已採用訊號中 `char-repeat=1`、`phrase-repeat=1`（無 `dominant-char`）。
- 7 個 `hotwords`（`詞表 待辦 清單 聲學 標點 主分支 逗號`）出現頻率（已採用段）：
  - `post_d31`：任一 hotword 出現僅 **`6/1508 (0.40%)`**／`5/464` jobs（只有 `待辦:4`、`清單:3`，其餘 5 詞全部 `0` 次）；同時仍有同音誤寫 `待辦->代辦:2`、`待辦->帶辦:1`、`聲學->生學:1`。
  - 全庫 6237 段累計：`詞表:13`、`待辦:17`、`清單:25`、`聲學:0`、`標點:17`、`主分支:5`、`逗號:9`。
- 產物：`data/logs/review/hotwords_audit/post_d31_hotword_segments.json`（僅含 6 筆段 ID 與樣本座標，無逐字稿，供日後有 GPU 時跑有無 hotwords A/B 比較）與 `era_summary.json`。
- 小結：D31 上線後慢段比例從 `1.40%`（`8.13%` 耗時）大幅降到 `0.13%`（`0.72%` 耗時）且 `prompt-echo` 歸零；但目前 7 個 hotwords 在日常使用幾乎用不到（`0.40%`，且 `聲學` 歷史 0 次），後續可由 Harrison 決定是否精簡／移除或等有 GPU 時補 A/B（若要精簡，從 0 次或只在工作初期用到、目前日常不再提及的詞先刪風險最低）。

## 步驟 2：第 15 項（錯誤分級與對稱比對機制）— 現行說明 ＋ 對稱順序 diff 原型（2026-12-05 03:27:33）

- 新增 `src/asr_input/eval/diff_compare.py`、`tests/test_diff_compare.py`（9 passed）、`experiments/symmetric_diff_eval.py`；ruff format/check 全過。
- 寫入 `docs/error-labels-plan.md` 第 10 節：完整列出現行 0.5 比例制公式與合成反例、順序 diff 設計（11 個可開關類別、對調不放寬、多字重複迴圈歸入 `loop_or_extra` 不摺疊、N 來源對稱結構）。
- 快取音訊裁判驗證（`qwen/qwen3.8-omni-flash` M1+M2 一致，涵蓋 `< 3s` 段落；`錯=80, 乾淨=619`）：
  - `P2_+語尾助詞`、差異 `>= 2` 字：抓到 `78/80 (97.5%)`、誤標 `17/619 (2.7%)`。
  - 在 `tier_metric` 抽樣（`錯=74, 乾淨=62`）：舊比例 0.5 抓到 `45/74`，`P2_+語尾助詞 >= 2` 字抓到 **`73/74`**（誤標 `16/62`）。
  - 開啟容許同音字（`P3`）：`71/80`（誤標 `12/619`）；再加近音字（`P4`）：`69/80`（誤標 `10/619`）。
- 全體 747 段四來源對稱比對（`max_diff_chars=1`, `P2`）：`all_agree=603`、`single_outlier=64`（`fw:61, f3:2, qw:1`）、`split_groups=34`、`all_disagree=41`、`insufficient_sources=5`。
- 非逐字稿統計摘要寫至 `data/logs/review/diff_compare/eval_summary.json`。

## 步驟 3：H 線（來源家族：錯誤相關性分群）第 1 項試算（2026-12-05 03:30:33）

- 新增 `src/asr_input/eval/families.py`、`tests/test_families.py`（3 passed）、`experiments/source_families_trial.py`；ruff format/check 全過。
- 結果寫入 `experiments/results/source_families_trial_2026-12-05.json`（不含逐字稿），結論已寫入 `docs/source-families-plan.md` 第 8 節並更新 `docs/roadmap.md` H 線狀態為 `in-progress`。
- 關鍵數字（排除兩方皆正確段落、只看錯誤交集）：
  - ASR 五來源以外部音訊裁判 `om_cloud` M1 盲聽為參考：`fw–fr`（同模型錨點）距離 `0.218 [0.166, 0.276]`（`n_active=211, kappa=0.949`）；`qw–f3` 距離 `0.413 [0.277, 0.574]`（`n_active=46, kappa=0.894`）；獨立對 `aa–qw` `0.786`、`aa–f3` `0.821`、`fw–qw` `0.936`、`aa–fw` `0.940`、`f3–fw` `0.981`。在留一法（排除 `fr` 兩票劫持）與外部參考下穩定分出三族 `fw+fr | qw+f3 | aa`。
  - 納入音訊裁判的五來源嚴格共同段（`n=100`）：`om_cloud–qw` 距離 `0.842 [0.632, 1.000]`（`n_active=19`）；全體 `747` 段直接跑留一法時因缺值只剩 `fw` 單一參考會把距離假性拉低至 `0.491`，已標明此假象。`om_local` 與 `gemma_e4b` 目前交集太小，尚不足以分群。

## 步驟 4：第 20 項（常用測試段集合的命名與定義）（2026-12-05 03:31:34）

- 實測清點現有 10 個常用集合的精確筆數、組成、真值性質與檔案／腳本對應（`short-143`、`marks-gold-7`、`listener-core-44`、`breeze-mix-74`、`short-scan-747`、`tier-sample-170`、`judge-ctrl-dev/test/val`、`cand-pool-109`、`det-100`、`smoke-8min-file`）。
- 對照表與暫定標準命名已寫進 `docs/asr-benchmark-proposal.md` §2.3（待 Harrison 確認命名）。

## 步驟 5：階段 2 紀錄原則整理段 4 核對與殘留清理（2026-12-05 03:32:07）

- 逐項核對 `docs/nightly/2026-10-14_紀錄品質排查/report.md` 列出的 9 題：
  1. `feedback-no-show-widget`：位於全域 `CLAUDE.md`，故意不複製進公開 repo。
  2. `hotwords-experiment`（≤10 個上限）：已補進 `docs/decisions.md` D8（L146）。
  3. `numpy25-numba-librosa-conflict`（ffmpeg 繞法）：已補進 `CLAUDE.md` 注意事項（L285–288）。
  4. `smart-opencc-design`（不用比例門檻的理由）：已補進 `docs/decisions.md` D6（L126–129）。
  5. `test-audio-file`（`隊伍簡報日_8分鐘.m4a` 幻覺位置）：已補進 `CLAUDE.md` 注意事項（L305–308）。
  6. `whisper-initial-prompt-steers-script`（`initial_prompt` 管不到的部分）：已補進 `docs/decisions.md` D4（L96–98）。
  7. `worktree-venv-import-shadowing`（印 `asr_input.tray.__file__` 確認）：已補進 `CLAUDE.md` 注意事項（L289–292）。
  8. `pytest-setup`（A 組標題與 pytest 矛盾）：已於 `0c45156` 在 `CLAUDE.md` L42 修正為「1、2 動到程式碼才需要；3 每次都跑」。
  9. `whisper-hallucination-detection`：已在 `docs/decisions.md`（D15、D16、D25）與 `docs/roadmap.md` 完整接起。
- 兩處順手記的不一致核對：
  - `config.yaml:16` 註解「context 對簡繁無效」與 D10（特定措辭在部分短檔有效、整體不穩）表述較簡略；依自動任務規則不改 `config.yaml`，列入 `report.md` 提醒 Harrison。
  - `docs/index.html` L510「貼到游標位置或剪貼簿」與 L381「目前僅剪貼簿」內部矛盾，已補記進 `docs/index-html-gaps.md`。
- 已刪除根目錄未追蹤殘留檔 `grep.exe.stackdump`；依計畫保留專案外記憶資料夾與 `docs/worklog-2026-10-record-principles.md`，交由 Harrison 在 `report.md` 確認後再刪。

## 步驟 6：久遠介面待辦盤點與 Tray／操作體驗改進提案（2026-12-05 03:33:59）

- 盤點 5 類久遠介面待辦：D 線實機與 16×16 視覺驗收、E 線第 5 期歷史 Viewer（`scripts/build_log_viewer.py`）、TODO 第 16 項機制總覽、F 線 `docs/index.html` 翻新、E 線末延後 UI 點子。
- 唯讀統計 `history.sqlite3`（2979 jobs、77 活躍天、平均每天 38.7 次、最高 99 次；原生 SQLite 1429 筆中 `≥60s` 218 次、無語音／空輸出 66 次）＋ `launcher.log`（預載 136、卸載 130、no_speech 79、callback 警告 5）與原始碼檢視。
- 發現 `scripts/build_log_viewer.py`＋`history_store.py:analysis_entries()` 已存在 5 處實質落差（ASC 排序＋截斷 200 筆導致只看得到六月舊資料、播音播整檔忽略 `start_sample:end_sample`、被捨棄段 `processed_text` 空值回退成整筆 job 文字、缺一鍵複製、缺 9–10 月新欄位）。
- 撰寫 `docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/ui_tray_proposals.md`（分 Tier 1／Tier 2／Tier 3，每項附程式行號與實際 log 證據；未改任何生產程式碼）。

## 步驟 7：全面驗證、主檔同步與收工報告（2026-12-05 03:36:17）

- `.\.venv\Scripts\ruff.exe format --check`（57 檔全符合）與 `check`（All checks passed）通過。
- 沙盒 Python 3.13（`PYTHONPATH=src;.venv/Lib/site-packages`）跑過全部 16 個純 Python 測試檔：**`259 passed in 2.99s`**；另 18 個測試檔因依賴 Python 3.12 編譯之 C 擴充套件（`numpy`/`PIL`/`soundfile`）在沙盒無法載入，留待一般終端 `uv run pytest` 跑完整套件（本次未改動該 18 檔所測模組）。
- 已同步 `TODO.md`、`docs/roadmap.md`、`CHANGELOG.md`，並撰寫收工報告 `docs/nightly/2026-12-05_非GPU分析收尾與介面盤點/report.md`（含完整前後文的 6 項待決策題）。
