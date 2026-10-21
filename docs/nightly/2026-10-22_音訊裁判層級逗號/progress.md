# 進度（2026-10-22 音訊裁判、層級指標、逐字加逗號）

- 03:21 開跑。心跳 cron id `9e2841e5`（`7,37 * * * *`），收工時刪。計畫 commit 80b6b74
- 用量：五小時視窗 36%，05:20 重置（之後 05:20–10:20 是最後一個視窗，留 30%）；週用量 43%，06:00 重置
- 雲端累計（開跑前）：US$0.057
- 03:24 A1 準備：診斷集的多聽者段都 <3 秒（210 段），所以加入 `long_segment_qwen.py` 的 Qwen 重跑（2727 段，≥3 秒），FW 跟 Qwen 一致（去標點後相似度 ≥0.95）的候選共 1429 段（<3 秒 210、3–10 秒 887、≥10 秒 332）。
  每組各抽 200（<3 秒全部 210 取 200），共 600 段送 4 個 Haiku 子代理做個資過濾（`scripts/prompts/pii-filter.md`）。pypinyin 不在 .venv，用 `uv pip install --python .venv` 裝了 0.55.0（沒改 pyproject；uv sync 會移除它）
- 03:24 A2 計分定義（看結果前寫定，程式 `experiments/audio_judge_run.py score`）：
  - N 誤報：M2 判決不是「相符」；M1 跟文字之間有連續 ≥2 個非語助詞的漢字差異（去標點、簡轉繁後比）
  - P 類抓到：M1＝盲聽文字在被改位置前後 1 字內跟被改文字不同（P5 用整段相似度 <0.5）；M2 判＝判決不是相符；
    M2 位＝判決不是相符且 not_said 有片段落在被改位置（P4 刪字、P5 整段沒有可指的片段，只看判決）；主見＝M2「聽到的內容」用 M1 的算法
  - A2 規則 2 的「任一抓到」＝M1 或 M2 位
  - 失敗或空回：錯誤、逾時或解析不到 JSON
- 03:25 個資過濾：600 段放行 596（不放行 4：第三方 2、私事 1、機構名稱 1）；Haiku 一次做完、數字核對過，不用升級。
  另用關鍵字（長數字、@、醫療、家人、感情、金錢、帳密、地址）掃放行的段：0 筆。放行清單 `controls/pii_ok.json`（含小測試 5 段，共 599）
- 03:25 A1 完成（`experiments/audio_judge_controls.py build`，seed 20261022）：對照 276 題（N、P1–P5 各 46：開發 6＋測試 40），長度 <3 秒 91、3–10 秒 94、≥10 秒 91；M3 6 題；沒有說話 36 段（開發 6、測試 30）
- 03:25 **計畫的缺陷**：A1「同時算現有 ASR 聽者在這些題上的抓到率」是循環的：對照題就是挑 FW 跟 Qwen 一致的段，Qwen 的文字等於原文，
  被改的地方一定不同（實際 Qwen 46/46、45/46）。所以「音訊裁判 vs ASR 聽者的覆蓋率」不能在對照題上比，改到 B 的真實段比
  （聽者跟 FW 不同的段，音訊裁判站哪一邊；以及聽者都跟 FW 一致、音訊裁判卻抓到的段）。對照題只用來量音訊裁判本身的誤報與抓到率

## 03:28 D 第二步：重跑 FW（有／無 hotwords）smoke 5 段
- `experiments/comma_spaces.py rerun`：照 config 的 FW 設定，三種跑法 hot（hotwords＋word_timestamps）、nohot（無 hotwords＋word_timestamps）、hot_nowt（hotwords、無 word_timestamps，只量時間）。
  〔實測〕前 5 段（segments.json 前 5 段）：hot 與 hot_nowt 的中文間空格數 5/5 段相同（4、9、2、6、4 個），nohot 5/5 段都是 0 個。
  耗時 hot 0.33–0.83 秒、nohot 0.34–0.62 秒、hot_nowt 0.31–0.59 秒。
- 空格處的詞間靜音（hot，word_timestamps）：25 個空格裡 9 個是 0.0 秒、其餘 0.02–0.34 秒，看不出「空格＝停頓」。
  只 5 段，結論等全部 283 段。
- 全部 283 段已在背景跑（`data/logs/review/comma/rerun.log`）。

## 03:32 A2 開發集結果與選模型
〔實測〕`experiments/audio_judge_run.py score --split dev`（開發集每類 6 題，N 6 題；M1 盲聽、M2 給文字判）。
inkling-small 慢，20 分鐘期限內只回 12/72，另行補記；其他 6 個 0 錯誤。

| 模型 | N 誤報 M2 | N 誤報 M1 | 失敗或空回 | P1–P5「任一」合計（滿分 30） | 開發集花費 US$ |
|---|---|---|---|---|---|
| mimo-v2.6-flash | 0/6 | 1/6 | 0/72 | 30 | 0.0055 |
| qwen3.8-omni-flash | 2/6 | 0/6 | 0/72 | 30 | 0.0135 |
| gemini-3.1-flash-lite | 1/6 | 2/6 | 0/72 | 30 | 0.0150 |
| mimo-v2.6-pro | 0/6 | 0/6 | 0/72 | 30 | 0.0195 |
| gemini-3.8-flash（只 M2） | 0/6 | — | 0/36 | 30（M2 判） | 0.0522 |
| gpt-audio-mini | 0/6 | 2/6 | 14/72 | 21 | 0.0215 |

- 細項：M2 只看判決時幾乎全抓；「M2 位置對」在 P1、P2（同音字）掉最多：mimo-v2.6-flash 3/6、2/6，qwen-omni 4/6、3/6，mimo-v2.6-pro 6/6、6/6。
  M2 的 heard 欄（主見）在 mimo-pro、qwen-omni、3.8 Flash 都 30/30。
- 照預先定的規則選：gpt-audio-mini 失敗 14/72（19%）>10% 淘汰；其餘全部 30 分同分，取便宜的 → 第 1 名 mimo-v2.6-flash，
  第 2 名取不同家族中最便宜的 qwen3.8-omni-flash（每次約 US$0.00019，3.1 Flash-Lite 約 0.00021）。
- 開發集天花板：6 個模型都 30/30，每類 6 題分不出高下，排名實際上只由價格決定。mimo-v2.6-pro 是開發集上唯一 N 誤報 0/0、M2 位置全對的，
  測試集若有餘額，〔建議〕加跑它當參考（不改預先定的 2 個）。
- qwen-omni 的 N 誤報 M2 2/6 剛好在淘汰線上；測試集門檻是 ≤5%，看測試集。
- 程式問題：`run` 結尾用 `os._exit`，導向檔案時最後一行（花費統計）沒 flush 就結束，所以 dev_fast.log 只有第一行。已加 flush。

## 03:32 A2 實驗性用法（只 mimo-v2.6-flash，開發集）
〔實測〕`audio_judge_run.py extra --models xiaomi/mimo-v2.6-flash --split dev`，76 次 US$0.0023。
- M3 多家改錯（6 題，兩份文字各放一個 P1／P2 的錯，答案是原文）：5/6 完全改回原文，剩 1 題跟原文差 3.6%。可以用，E9 照計畫做
- M5 挑可疑字：P1 6/6、P2 6/6 位置對；但 N（沒改過）6 題有 4 題也列了可疑字。只能當定位輔助，不能當有沒有錯的判斷
- M4 有沒有說話（開發集，靜音 6、說話 6）：12/12 對
- M4「呃」40 題，跟 Harrison 的標注一致 36/40。不一致：對照組 2 題模型說有、Harrison 說沒有；對照組 1 題 Harrison 說有、模型說沒有；
  呃組 1 題 Harrison 說沒有（他說明過那題是「欸」開頭）、模型說有。第 2 個模型（qwen-omni 無零資料保留）要先過個資檢查才送
- A3 測試集已開跑（2 模型 × 240 題 × M1＋M2 共 960 次，接著 M4 有沒有說話 30＋30 題）

## 03:36 B 準備：真實段與個資過濾
- `experiments/severe_rank.py` 另寫出分數 ≥3 的全部候選（`severe/ge3.json`）：169 段（計畫寫上限 300，實際沒到）
- `experiments/audio_judge_real.py keys`：B1 169、B2 案例 42（併段實驗只有 FW 有 8、09-01 後短段迴圈 4、嚴重前 30 30）、層級盲聽 45、
  Haiku 判 FW 讀錯 27，去重後 225 段
- 個資過濾（給沒有零資料保留的 qwen-omni）：225 段加「呃」40 題的段，去重 259 段，分 3 份派 Haiku 子代理（`scripts/prompts/pii-filter.md`）。
  3 份都一次完成、核對無缺漏：放行 247、不放行 12（人名 5、第三方 3、其他 3、私事 1）。沒有升級到 Sonnet。
  其中一份回報「學長」這類稱謂與代號式技術名稱判為放行
- mimo-v2.6-flash（零資料保留）跑 225 段 M1＋M2；qwen-omni 只跑放行的段，接著跑「呃」40 題的 M4

## 03:36 E2「等價」改名
- 程式與提示裡的「只差寫法」改成「等價」：three_way_diagnosis、judge_agreement、label_robustness、disagreement_patterns、normalize_eval、
  reduplication、`scripts/prompts/normalize-judge.md`、`semantic-match-judge.md`。讀舊結果檔的 judge_agreement、normalize_eval、reduplication
  把舊標籤對到新名稱
- 〔實測〕改名前後各跑一次 `three_way_diagnosis.py`：排序後逐行比，只差「等價」那列的欄寬，數字全同。重跑會寫出
  `diagnosis_2026-10-22.json`，`source_styles.load_sources` 會改讀最新那份，所以跑完把這次產生的 10-22 兩個檔刪了，維持讀 10-20
- `docs/error-labels-plan.md` 9.6、9.7 的現行說明改成「等價」；9.8 以後的實測段落與歷史紀錄保留舊名（9.7 註明）
