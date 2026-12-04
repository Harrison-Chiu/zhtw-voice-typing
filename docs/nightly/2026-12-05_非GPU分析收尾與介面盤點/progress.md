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
