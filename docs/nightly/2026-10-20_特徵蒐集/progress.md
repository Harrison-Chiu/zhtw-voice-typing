# 進度：2026-10-20 特徵蒐集

心跳 cron id：`548aae85`（`7,37 * * * *`）

## 11:39 定稿

- 零成本的 decode 記錄已實作、測試通過，跟本計畫同一個 commit；tray 重開後才生效
- 開跑時：tray 沒在跑、isaac-lab 沒有行程、GPU 已用 2251／8188 MiB（其他程式）；審核伺服器 pid 47284／49136 在跑
- 雲端花費，開跑前這週累計約 US$0.05

## 11:50 開跑

- 收工時間先估 16:00〔Harrison 2026-10-20〕「收工先估計今天下午四點，你現在就可以開始跑。」，心跳改為 `548aae85`（舊的 `ff8d9e5b` 已刪）

## 11:57 第 1、2 項：decode 驗證與低成本特徵的成本

〔實測〕`experiments/feature_cost.py --n 50`（歷史段隨機 50 段，seed 0；tray 沒在跑，GPU 上只有其他程式的 2.2 GB）：
- 第 1 項：50 段都有 decode；avg_logprob、tokens、temperature 型別都正常。4 段的 segment 結束時間超過音訊長度
  （其中一段 0.42 秒的音訊，FW 寫到 27 秒）。這不是記錄的 bug：是 FW 把文字放到音訊結束之後，
  本身就是幻覺候選訊號（7.3 的「時間戳覆蓋率」，反過來超過 1）。不用另存，從 decode 與 audio_sec 就算得出來
- 轉錄時間：中位 0.319 秒、p90 0.549 秒（音訊中位 7.7 秒、p90 23.9 秒）
- 每段增加時間 ÷ 轉錄時間（中位／p90）：
  - basic（有聲秒數、音節估計、訊噪比、削波、峰值因數）0.48%／0.90%
  - spectral（頻譜平坦度、高頻比例）1.26%／2.17%
  - pitch（自相關的有基頻比例）2.48%／4.70%
  - 三組合計 4.22%／7.71% → 都 ≤ 10%，加進 tray（`logging.audio_features`，新鍵，預設開）
  - word_timestamps 1.72%／5.83%，時間上 ≤ 10%，**但不加**：兩次都沒退回取樣的 47 段裡 1 段文字不同
    （faster-whisper 開 word_timestamps 時，視窗不是以單一時間戳結尾的話，用最後一個字的結束時間決定下一個窗從哪裡開始
    〔文件〕`.venv` 裡 faster-whisper 1.2.1 的 `transcribe.py` 約 1288–1291 行，收工時對照過；那 1 段是不是這個原因沒有逐段確認〔推測〕），
    等於改了 production 輸出，超出「只記錄」的範圍。交 Harrison 決定
- 特徵只用 numpy（沒有 librosa、torch），在轉錄 worker 裡、轉錄之後算；失敗時不影響轉錄
- tests：`tests/test_audio_features.py` 6 個，pytest 350 passed

## 12:1x 第 3 項：歷史段補算特徵

〔實測〕`experiments/segment_features.py --limit 747 --rerun`：有標籤的 747 段加上 FW 重現性驗證集，共 784 列，約 6 分鐘。
輸出 `data/logs/features/segment_features_2026-10-20.jsonl`、FW 重跑 `fw_rerun_2026-10-20.jsonl`（gitignore）
- 50 段先看分布時發現音節估計退化：舊版（固定門檻＋峰數）跟字數的 Spearman 只有 0.08。
  改成相對門檻（該段能量 p95 往下 15 dB、絕對下限 -50 dB）＋峰值顯著度 3 dB、最小間距 10 frame 後，
  87 段上 0.79；正常段每音節 1.12 字、幻覺段 4.25 字。改在 `src/asr_input/audio/features.py`，tray 用的是同一個函式
- 784 列的分布：音節中位 4、有聲秒數中位 1.39；`voiced_share` 中位 0.98（幾乎都是 1，鑑別力低）；
  `max_compression_ratio` 與自己算的 `zlib_ratio` 幾乎相同；RMS／VAD 欄位只有 tray 錄的 506 段有
- 沒擴到全部 4504 段：第 4 項看到音訊特徵單獨加進去沒幫助（見下），補算其餘段的價值不夠

## 12:1x 第 4 項：特徵對標籤

〔實測〕`experiments/feature_vs_labels.py --limit 747`。標籤只來自聽者，特徵都沒參與，不是循環論證。
基準（錯 91 vs 乾淨 639；對照：avg_logprob 56、kNN 距離 58、最短音訊 41，都是前 91 段抓到的錯數）：
- 單一特徵 AUC（前 91 抓到）：`mean_word_prob` 0.892（51）、`min_avg_logprob` 0.887（57）、`low_word_share` 0.858（52）、
  `audio_sec` 0.818（41）、`syllables` 0.807（39）、`max_temperature` 0.801（56）、`chars_per_syllable` 0.683
- 強錯 45 vs 乾淨 631：`chars_per_syllable` AUC 0.775，符合計畫預期的 > 0.75
- 邏輯迴歸 5 折、5 個切法平均（前 N 抓到／AUC；N＝錯數）：

  | 特徵組 | 基準 /91 | 強錯 /45 |
  |---|---|---|
  | avg_logprob 單一 | 56.0／0.882 | 25.4／0.896 |
  | 解碼摘要（tray 已存） | 60.0／0.911 | 29.2／0.905 |
  | 解碼＋音訊／DB 全部 | 55.4／0.887 | 22.0／0.870 |
  | 解碼＋音訊＋文字 | 57.2／0.881 | 26.4／0.891 |
  | 再加字詞機率（要 word_timestamps） | 61.2／0.912 | 29.4／0.941 |
  | 只有音訊／DB | 40.2／0.805 | 13.8／0.802 |
  | 解碼＋音節四項（chars_per_syllable、audio_sec、syllables、voiced_sec） | 60.6／0.922 | 29.0／0.953 |

- 把全部音訊特徵塞進去反而變差。換正則化（L2 C=0.05、L1 C=0.1／0.03）重跑，全部音訊仍不比只用解碼好；
  只加音節四項的那組在兩種看法都最好（強錯的 AUC 0.905→0.953），前 N 抓到的數量則跟解碼摘要差不多。
  〔推測〕多數音訊特徵（訊噪比、頻譜平坦度、峰值因數、有基頻比例）跟標籤無關，只加雜訊；依據：它們單獨的 AUC 0.39–0.62
- AUC 接近 0.5 的音訊特徵按來源分：有標籤的段全部來自 tray，改按「有沒有 RMS 欄位」（tray 新舊版）分開算，
  兩邊 AUC 相近（例：訊噪比 0.41／0.49、頻譜平坦度 0.62／0.62），不是來源混在一起造成的
- 排最前面 5 段的類型：`min_avg_logprob` 是 prompt 漏出 1、長句 3、外語 1；`mean_word_prob` 是外語 2、prompt 2、乾淨 1
- 結論：tray 已存的解碼摘要是現成最好的；音訊特徵裡只有音節估計（配上字數）有用，其他留在 log 但分析時不用。
  word_timestamps 的字詞機率在強錯上 AUC 再高 0.04，但會改 production 輸出（見 11:57），仍交 Harrison 決定

## 12:1x 第 5 項：無傷大雅的差異

- 對齊分類抽成 `src/asr_input/eval/harmless.py`（filler／variant／numeral／repeat／homophone／near-sound／other），
  `tests/test_harmless.py` 3 個。`experiments/label_robustness.py` 保留自己的副本，讓它當時的數字可重現
- 監控腳本 `experiments/label_tiers.py`：輸入聽者結果檔，印層級、寬鬆重算、各層編輯類別、同音詞對統計。
  重現 9.2 的層級完全一致（strong 45、split 27、boundary_error 18、spelling 1、clean 631、boundary_other 13、one 7、none 5）
- **a. 寬鬆正規化**：`metrics.loose_text`／`loose_cer`（語助詞、他她它、字形異體、阿拉伯數字→中文數字），
  `evaluate_pair` 多一欄 `loose_cer`，報告多一列，原始欄不動。〔實測〕重算層級變動 14 段：boundary_error→clean 4、
  strong→split 4、clean→one 2、split→strong 2、boundary_other→clean 1、spelling→clean 1。
  clean→one 是刪掉語助詞後分母變小、比率變大
- 各層編輯類別：強錯 45 段沒有一段「只差無害類」（other-replace 31、other-delete 16、同音 2 段次）；
  乾淨 631 段裡 30 段只差無害類，同音編輯 33 次
- **b. tray 字形規則**：OpenCC `t2tw` 掃全部 4504 段 FW 文字，42 段有差、共 8 個字。收 6 條（纔→才 20 段、羣→群 6、
  裏→裡 5、喫→吃 5、爲→為 4、污→汙 2），每段上下文都在終端看過改了沒錯（沒寫進檔案）。
  不收：祕→秘（教育部標準字是「祕」）、覈→核（不只是字形）。實作 `processing/tw_glyphs.py`，
  config 新鍵 `processing.tw_glyphs`（預設開），接在 OpenCC 之後；D27
- **c. 同音詞對（只統計）**：42 對（同音 36、近音 6）；兩個聽者在同一段都給出的 8 對；碰到現有 hotwords 的 2 對；
  出現段數：1 段的 37 對、2 段的 4 對、7 段的 1 對。多數是虛詞或語助詞，而且常是 FW 對、聽者錯，
  不適合直接當 hotwords。詞對在 `data/logs/features/homophone_candidates_2026-10-20.json`
- pytest 357 passed、ruff check 通過

## 12:2x 第 6 項：聽者重現性

〔實測〕`experiments/listener_checks.py repeat`：錯 10、乾淨 10（base 標籤，只抽兩個聽者當時都走雲端的段；
Qwen 有 230 段的文字是本機預標註，不同流程不算重現性），先 1 段再 20 段
- Qwen 20／20、AssemblyAI 20／20 正規化後跟上次相同，跨 0.5 門檻改變 0 → **通過**（標準 ≥ 18／20）
- Qwen 一開始連續兩次 45 秒逾時（舊掃描也有 32 次同樣逾時，成功的中位 1.05 秒）；逾時放寬到 120 秒後正常
- 花費：Qwen US$0.00023、AssemblyAI US$0.00258

## 12:2x 第 7 項：第三聽者

〔實測〕`experiments/listener_checks.py third`，`fish-audio/transcribe-1`，先 1、再 10、再全部 67 段（強錯 20、乾淨 20、答案未定 27）
- 輸出沒有說話者標記
- 強錯 20 段：第三聽者也 ≥ 0.5 的 20 → **通過**（標準 ≥ 18）
- 乾淨 20 段：第三聽者 ≥ 0.5 的 0 → **通過**（標準 ≤ 1）；20 段都跟 Qwen < 0.5
- 答案未定 27 段：計畫寫的「三家多數決」沒有意義——這層的定義就是兩個聽者都說 FW 錯、只是答案不同，
  不管第三家怎麼說，「錯」都已經是多數。改看第三聽者站在哪個答案：跟 Qwen 一致 16、跟 AssemblyAI 一致 2、
  都不一致 8、第三聽者跟 FW 一致（< 0.5）1。〔建議〕前 18 段可以升為強錯（答案有兩家支持），
  8 段維持答案未定，1 段改列邊界；還沒改凍結的層級，等 Harrison 看過
- 花費 US$0.0107。本場雲端合計約 US$0.0135

## 12:2x 第 8 項：人耳盲聽隊列（只產檔）

`experiments/blind_listen_queue.py` → `data/logs/review/candidates_blind_2026-10-20.json`（45 段）、
對照表 `blind_key_2026-10-20.json`；頁面另外產生在 `queue_blind_2026-10-20.html`，沒覆蓋現有的 `queue.html`，沒啟動伺服器
- 組成：9 種失效類型各 2–3 段（共 25）、強錯另 5、乾淨 10、可疑乾淨 5
- 可疑乾淨（9.4 的條件：T > 0、avg_logprob < -1.13、跟 Qwen 不同）在 747 段裡剛好 5 段，全收
- 已在 marks.json 的段排除，避免一打開就顯示已標記
- 音訊檔 45 段都在

## 12:3x 收工

- 結論補進 `docs/error-labels-plan.md`（7.6、第 8 節末、9.1、9.3 後）、`docs/roadmap.md`、`CHANGELOG.md`；D27 在 f87b714 已寫
- `report.md` 寫好
- 上面幾段的時間原本是估的，照 commit 時間改正（第 4、5 項 12:1x，第 6–8 項 12:2x）；第 11:50 段的舊寫法「（Harrison）」改成標記加原話
- pytest 357 passed（收工時沒動程式碼，ruff 不用跑）
- 來源標籤查證〔實測〕：`scripts/list_source_marks.py --since 21f0f9e^`，加上本場改到的 `docs/error-labels-plan.md` 與本資料夾三個檔，
  共 29 個標記（Harrison 8、其他 21；report.md 未進版控，另外手動列入），照 `scripts/prompts/verify-source-tags.md` 派兩個 Haiku 子代理，
  語料是 `scripts/extract_user_messages.py` 抽出的 439 則 Harrison 訊息（含 2026-10-20 的 24 則）。各混 2 題對照題，4 題都抓到
  - O 題：判非完整的 2 題都成立，已修：plan.md 第 4 項的〔推測〕補依據；progress.md 的 word_timestamps 機制改標〔文件〕，
    指向 `.venv` 裡 faster-whisper 1.2.1 的 `transcribe.py`。判完整的依固定種子抽 4 題重讀，都同意
  - H 題：判「超出原句」的 5 題，我同意 4 題並改寫（plan 與 progress 的「保底」「改為」改「先估」；10% 那條把助手補的處理方式跟原話分開；
    用量那條補完整句子，心跳接回註明是助手的安排）；c 的定義那題，標記只掛在原話支持的「只統計，不啟用」，沒改。判一致的 3 題重讀，都同意
