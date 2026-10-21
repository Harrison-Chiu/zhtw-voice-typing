# 進度：2026-10-21 短段併段與語助詞

計畫見同資料夾 `plan.md`。心跳 cron id：`aa0ca4ba`（`17,47 14-21 21 10 *`，session-only）。

- 13:35 準備：Harrison 說「你先挑安排能跑的，我等等回來再回答」，GPU、雲端、push 都還沒回答，這場先只用 CPU、US$0
- 13:3x（約）〔實測〕CPU int8 FW 每段約 5 秒、跟段長幾乎無關（1.9／7.9／3.4 秒音訊各 5.1／5.2／5.1 秒），A 用 CPU 做得完，不必等 GPU
- 13:41 **A 開跑**（背景，`experiments/short_merge.py --run`，log 在 `data/logs/review/short_merge/run_lt1.log`）
  - 母體跟計畫寫的不一樣：診斷檔（`source_styles.load_sources`）裡 <1 秒的是 150 段；前一場訊號表的 171 是全部 history 的 <1 秒段，差的 21 段沒進診斷母體，原因沒查；
    其中 64 段是 2026-08-12 以前、沒有整段音訊，接不到相鄰段；1 段單獨成段 → 可併 **85 例**（併前一段 74、併下一段 11）
  - 2 例 smoke test 通過；「多出字」改成只取 M 在 N 對到範圍外、短段那一側的字（範圍內的差算 N 被改寫）
- 13:51 **D 完成**〔實測〕`uv run --with pypinyin python experiments/component_cost.py`，每項取 3 輪最快，跑的時候 A 同時佔 CPU，數字偏高：
  - 訊號掃描 `scan_segment` 原本 **22.7 ms／段**（4504 段，平均 46.2 字），逐訊號拆開看，22.5 ms 是 `detect_simplified` 每次呼叫都重建 OpenCC 轉換器；
    改成建一次（`functools.cache`）後 **160 µs／段**。4504 段改前改後命中完全相同（468 筆），ruff、pytest 通過
  - 層級判定 `tier`（含正規化）：9.2 原規則 129 µs／段、家族＋空白聽者 106 µs／段；`families` 整批 747 段一次 0.3 ms
  - 拼音 `lazy_pinyin`：194 µs／段
  - 合起來（正規化 0.11 + 訊號 0.16 + tier 0.11 + 拼音 0.19 ms）每段不到 1 ms，相對每段轉錄的秒級時間可以忽略；修正前訊號掃描一項就 22 ms
