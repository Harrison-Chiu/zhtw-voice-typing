# 收工報告：2026-12-05 非 GPU 分析、收尾核對與介面盤點

計畫見 [`plan.md`](plan.md)，各步驟實測細節與時間戳見 [`progress.md`](progress.md)。
開跑時間 `2026-12-05 03:23:08`，收工時間 `2026-12-05 03:36:17`。
全程遵守約束：**不使用 GPU、不呼叫雲端 API、不出聲、不動 `config.yaml`、唯讀存取 `history.sqlite3`、不寫逐字稿進 repo、不 `git push`、不動生產 `tray.py` 行為**。

---

## 一、各項結論與驗證範圍

| 項目 | 結論摘要 | 方法與分母 | 沒做的部分／限制 |
|---|---|---|---|
| **1. 第 21 項：`hotwords` 要不要留**（`df337cb`） | D31（VAD 下限 1.5 秒）上線後慢段（`>1.5s`）從 `1.40%`（佔轉錄時間 `8.13%`）降至 **`0.13%`（`2/1508`，佔 `0.72%`）**，`fallback_exhausted=0`、`prompt-echo=0`；7 個 hotwords 在 D31 後已採用段只出現 **`6/1508 (0.40%)`**（`待辦:4`、`清單:3`，其餘 5 詞 0 次；`聲學` 全庫 6,237 段 0 次），且仍有 4 例同音誤寫。 | `experiments/post_d31_hotwords_audit.py` 唯讀查全庫 `2,979 jobs / 6,237 segments`（`pre_0901`: 2,876 段、`0901_to_d31`: 1,853 段、`post_d31`: 1,508 段，以 `min_segment_sec=1.5` 首次出現 `2026-10-26T09:41Z` 切分）。匯出 6 段無逐字稿索引至 `data/logs/review/hotwords_audit/`。 | 因禁止用 GPU，未跑這 6 段「有／無 hotwords」的實際重轉 A/B 比較。 |
| **2. 第 15 項：錯誤分級與對稱比對**（`babd2a4`） | 完成現行 0.5 比例制公式與反例說明，並實作純 Python 對稱順序 diff 模組 `src/asr_input/eval/diff_compare.py`（11 個可獨立開關類別、前後對調不放寬、多字重複迴圈不摺疊、絕對差異字數、`all_agree`/`single_outlier`/`split_groups`/`all_disagree` 四態）。快取音訊裁判上，`P2_+語尾助詞 >= 2 字` 抓到 **`78/80 (97.5%)`**、誤標 `17/619 (2.7%)`；`tier_metric` 抽樣抓到 **`73/74`**（舊 0.5 比例為 `45/74`）。 | `tests/test_diff_compare.py` 9/9 通過；`experiments/symmetric_diff_eval.py` 對 `diagnosis_2026-10-20.json` 747 段與 `qwen/qwen3.8-omni-flash` M1+M2 一致快取（錯 80、乾淨 619、分歧 37 不計；`tier_metric` 抽樣錯 74、乾淨 62）。明細與補充表見 `docs/error-labels-plan.md` 第 10 節。 | 1. 音訊裁判快取僅覆蓋 `< 3s` 段落，`>= 3s` 長段尚無同款音訊裁判對照。<br>2. 目標規則本身是「≥2 個連續非語助詞漢字」，故門檻 `>=2` 與 `>=3` 之間會有明顯落差。<br>3. 門檻數字、預設容許組合與正式中文名稱保留給 Harrison 定。 |
| **3. H 線第 1 項：來源家族試算**（`27c75cf`） | 實作純 Python `src/asr_input/eval/families.py`（排除兩方皆正確段，改用錯在同一內容的 Jaccard 距離＋bootstrap 95% CI＋UPGMA 分群樹）。以外部音訊裁判 `om_cloud` M1 為參考時，`fw–fr`（同模型錨點）距離 **`0.218`** [0.166, 0.276]（`kappa=0.949`）、`qw–f3` 距離 **`0.413`** [0.277, 0.574]（`kappa=0.894`, `n_active=46`），顯著小於異廠對（`>= 0.786`），在切點 `0.60` 穩定分出 **`fw+fr \| qw+f3 \| aa`** 三族。 | `tests/test_families.py` 3/3 通過；`experiments/source_families_trial.py` 跑 ASR 五來源（`common5 n=105`、全體覆蓋、外部參考）與納入音訊裁判的跨來源試算。結果寫入 `docs/source-families-plan.md` 第 8 節、`docs/roadmap.md` H 線改 `in-progress`。 | 1. 留一法若把 `fr` 放進 `ref_pool` 會劫持投票，已實測對照。<br>2. 納入音訊裁判時，若全體 747 段直接留一法會因缺值只剩 `fw` 單一參考而把 `om_cloud–qw` 假性拉近到 `0.491`；在嚴格五者共有段（`n=100`）則為 `0.842 [0.632, 1.000]`。<br>3. `om_local`（90 段）與 `gemma_e4b`（91 段）有效錯誤交集過小，尚不足以下結論。 |
| **4. 第 20 項：常用測試段集合定義**（`c35526d`） | 實測清點 10 個既有實驗集合的精確筆數、抽樣規則、真值性質與對應腳本，補進 `docs/asr-benchmark-proposal.md` §2.3 並擬定標準代號（`short-143`、`marks-gold-7`、`listener-core-44`、`breeze-mix-74`、`short-scan-747`、`tier-sample-170`、`judge-ctrl-*`、`cand-pool-109`、`det-100`、`smoke-8min-file`）。 | 逐檔讀取 JSON／JSONL 計數，無推測。 | 暫定代號待 Harrison 確認後成為後續報告統一用詞。 |
| **5. 階段 2 收尾核對與清理**（`5aae882`） | 2026-10-14 報告列的 9 題皆已核對完畢：8 題已在 repo（`CLAUDE.md`、`docs/decisions.md` D4/D6/D8/D15/D16/D25、`docs/roadmap.md`），`feedback-no-show-widget` 在全域 `CLAUDE.md`。已刪根目錄 `grep.exe.stackdump`；補記 `docs/index.html` L510 vs L381 矛盾至 `docs/index-html-gaps.md`。 | 逐項核對檔案行號。 | 1. 依計畫**未刪**專案外記憶資料夾與 `docs/worklog-2026-10-record-principles.md`，待確認後再刪。<br>2. `config.yaml:16` 註解「context 對簡繁無效」比 D10 結論略簡略，因禁止改 `config.yaml` 留待確認。 |
| **6. 久遠介面待辦與 Tray／操作品味提案**（`95a40d3`） | 盤點 5 類久遠介面待辦；唯讀統計 2,979 jobs（77 活躍天、平均 `38.7` 次／天、最高 `99` 次／天；原生 SQLite 1,429 筆中 `≥60s` 達 `218` 次、無語音／空輸出 `66` 次）。發現 `scripts/build_log_viewer.py`＋`history_store.py:analysis_entries()` 已存在 5 處實質退化（ASC 排序截斷前 200 筆只看得到六月、播音播整檔忽略 `start_sample:end_sample`、被捨棄段錯顯示整 job 文字、缺複製鈕與新欄位）。寫成 Tier 1／2／3 提案 [`ui_tray_proposals.md`](ui_tray_proposals.md)。 | 讀完 `tray.py`、`lifecycle.py`、`pystray/_win32.py`、`scripts/search_logs.py`、`scripts/build_log_viewer.py`、`history_store.py`，並唯讀統計 `history.sqlite3` 與 `launcher.log`。 | 依規則未修改任何生產程式碼，待挑選要實作的項目。 |

### 程式碼品質與測試驗證說明（誠實範圍）

- **Ruff**：`.\.venv\Scripts\ruff.exe format --check`（57 檔全符合）與 `check`（All checks passed）通過，涵蓋 `src/`、本次新增的 `tests/` 與 `experiments/`。
- **Pytest（沙盒 Python 3.13 + `PYTHONPATH=src;.venv/Lib/site-packages`）**：
  - **已執行且全部通過（16 檔、共 `259 passed in 2.99s`）**：`test_diagnose.py`、`test_diff_compare.py`（新）、`test_environment.py`、`test_error_signals.py`、`test_families.py`（新）、`test_harmless.py`、`test_lifecycle.py`、`test_manifest.py`、`test_metrics.py`、`test_normalize.py`、`test_opencc_conv.py`、`test_platform_layer.py`、`test_punct_norm.py`、`test_runner.py`、`test_single_instance.py`、`test_tw_terms.py`。
  - **沙盒內因 C 擴充套件（Python 3.12 編譯之 `numpy`/`PIL`/`soundfile` 在沙盒 Python 3.13 無法載入）未執行的 18 檔**：`test_api_judge.py`、`test_audio_features.py`、`test_decode_logging.py`、`test_flac_archive.py`、`test_history_store.py`、`test_import_legacy_logs.py`、`test_join_segments.py`、`test_main_history.py`、`test_main_pipeline.py`、`test_migrate_audio_to_flac.py`、`test_openrouter_asr.py`、`test_recording.py`、`test_search_logs_repository.py`、`test_short_segment_hallucination.py`、`test_streaming_queue.py`、`test_streaming_vad_events.py`、`test_tray_bootstrap.py`、`test_vad_backend.py`（請在一般終端跑一次 `uv run pytest` 作為完整回歸確認；本次完全沒有改動這 18 檔所測的任何模組）。

---

## 二、要 Harrison 拍板／勾選的事

（以下每題附完整前後文與編號說明，直接回覆選擇即可）

1. **第 21 項（`hotwords` 要不要留）**
   - **背景**：先前 10-27 擔心 `config.yaml` 裡的 7 個 `hotwords`（`詞表 待辦 清單 聲學 標點 主分支 逗號`）是引發 FW 幻覺迴圈的主因，怕是純虧損。昨晚唯讀查了 10-26 上線 **D31（VAD 段落下限 1.5 秒）** 之後的 `1,508` 段日常錄音：慢段（`>1.5s`）已降到 **`0.13%`（2/1508）**、熱詞回吐（`prompt-echo`）為 **`0`**；但這 7 個詞在整個 D31 後也只出現了 **`6/1508 (0.40%)`**（只有 `待辦:4`、`清單:3`，`聲學` 全庫 6,237 段出現 `0` 次），且依然出現 `待辦->代辦` 等 4 例錯字。
   - **選項**：(a) 直接清空或精簡成你現在真的常講的詞；(b) 先補跑那 6 段「有／無 hotwords」的 GPU A/B 比較再定；(c) D31 後已幾乎不觸發慢段，維持現狀先不動。

2. **第 15 項（錯誤分級與對稱比對機制）**
   - **背景**：我們完成了現行 0.5 比例制的說明與新的對稱順序 diff 模組（`src/asr_input/eval/diff_compare.py`，前後對調算錯、不摺疊長重複迴圈、各差異類型可獨立開關、不以 FW 當主角，詳細對照表在 `docs/error-labels-plan.md` 第 10 節）。在 `< 3s` 音訊裁判快取上，「容許基礎寫法＋句尾助詞（`嗎/嘛`）」且「有效差異 `>= 2` 字」抓到 **78/80 (97.5%)**、誤標 **17/619 (2.7%)**；若同時容許同音字則降為抓到 71/80、誤標 12/619。
   - **請拍板三件事**：
     1. **預設容許開關**：主指標要「把同音字（`再/在`）算差異（即 `P2_+語尾助詞`）」、還是「另加一個容許同音字的層級欄位並排呈現」？
     2. **暫定門檻**：是否先採用 `effective_chars >= 2`（即 `max_diff_chars = 1`）作為 `< 3s` 原型門檻（或先保留可調參數，等之後補長段音訊裁判再定死）？
     3. **正式中文名稱**：四種對稱結構（目前程式暫名 `all_agree` / `single_outlier` / `split_groups` / `all_disagree`）你想定成什麼中文名稱（例如：「無明顯差異／單一來源偏離／意見分歧／全部不同」）？確認後即可接著安排 **第 16 項（整 repo 機制總覽網頁）**。

3. **H 線第 1 項（來源家族：錯誤相關性分群）**
   - **背景**：先前只用「原文完全相同率 ≥ 0.8 × FW 重跑」把 `Qwen3-ASR` 與 `fish-audio` 併成一族，但缺少排除「兩者都寫對」的統計證據。昨晚用新模組（`src/asr_input/eval/families.py`）排除都寫對的段、改用錯在同一內容的 Jaccard 距離重算：以外部音訊裁判 `om_cloud` 為參考，`fw–fr`（同模型錨點）距離 **0.218**、`qw–f3` 距離 **0.413**（`kappa=0.894`），明顯小於異廠對（`0.786`–`0.981`），在切點 `0.60` 穩定分出 `fw+fr | qw+f3 | aa` 三族。
   - **請問**：是否採納這套錯誤相關性分群模組取代舊的 `consensus.families()` 原文相同率，並正式承認 `Qwen3-ASR` 與 `fish-audio` 在投票上同族（一族一票）？

4. **階段 2 收尾（紀錄原則整理與工作檔刪除）**
   - **背景**：2026-10-14 報告列的 9 題記憶去處已完成 9/9 核對（8 處已在 repo 補齊、`feedback-no-show-widget` 留在全域 `CLAUDE.md`），根目錄 `grep.exe.stackdump` 也已清除。另外 `config.yaml:16` 註解「`context 對簡繁無效`」比 D10（特定措辭在部分短檔有效、整體不穩）略簡略，是否要順手改註解？
   - **請問**：是否同意現在刪除專案外的記憶資料夾（`~/.claude/projects/D--Harrison-code-test-asr-input/memory/`）與工作檔 [`docs/worklog-2026-10-record-principles.md`](../../worklog-2026-10-record-principles.md)，正式結束階段 2？

5. **久遠介面待辦與 Tray／操作體驗改進挑選**
   - **背景**：詳細盤點與證據寫在 [`ui_tray_proposals.md`](ui_tray_proposals.md)。日常平均每天錄音 38.7 次，目前最明顯的體感與歷史工具落差集中在 Tier 1 與 Tier 2：
     - **Tier 1（低風險高體感）**：(1) 錄音取消機制（誤觸或長錄音講錯時不送辨識、不覆寫剪貼簿）；(2) 整段被 D16／D29／D30 捨棄或辨識為空時發一則靜音通知（目前背景無聲無息）；(3) 消除 `_set_state`＋`_update_runtime_icon` 雙重 Win32 刷新、修中文通知殘留（`tray.py:729`）與選單／tooltip 顯示快捷鍵及最後錯誤摘要；(4) 近期結果加時間／字數與複製確認，以及決定左鍵點擊 Tray 圖示是否綁預設動作（目前無作用）。
     - **Tier 2（補齊 E 線第 5 期歷史 Viewer）**：翻新已嚴重脫節的 `scripts/build_log_viewer.py`（改新到舊倒序＋分頁、依 `start_sample:end_sample` 播單段音訊、修掉被捨棄段錯顯整 job 文字的 bug、加一鍵複製與 9–10 月新欄位）＋評估 Tray 開啟 Viewer／`config.yaml` 或 1–2 個常用開關。
   - **請問**：你想把哪些項目排進下次實作清單？

6. **遠端同步（`git push`）**
   - **背景**：目前 `main` 領先 `origin/main` 76（原本）＋ 本次夜間 commits，全部未推送，待你確認後再決定要不要推上 GitHub。
