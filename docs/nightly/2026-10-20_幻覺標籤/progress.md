# 進度：2026-10-20 幻覺標籤

心跳 cron id：`4ca25284`（`17,47 4-11 * * *`）

## 03:51 開跑

- 0 關 tray：最後一筆 job 2026-10-19 02:02（UTC 10-18 18:02），閒置；結束 pid 46220／44960。
  GPU 3556 → 3399 MiB，其餘是 isaac-lab 的訓練（pid 54720／48832 仍在跑），GPU 項目排隊
- 用量：5 小時視窗 71%（07:09 重置），週用量 83%（10-22 05:59 重置）。週 90% 收工
- 雲端花費，開跑前這週累計約 US$0.025（q744 比較 US$0.0112、第二聽者 AssemblyAI US$0.0134、MAI 計價試探 US$0.00003）

## OpenRouter 轉錄頁面 26 個模型（2026-10-20 `/api/v1/models?output_modalities=transcription` 共 26 個）

〔實測 2026-10-20〕同一段：q744（marks.json 有 Harrison 逐字稿的 9.5 秒段，39 字），
`scripts/compare_transcribers.py --key ce28d6fa11ed5389b095f5f253cecd83:0 --gold-from-mark`，
結果在 `data/logs/review/transcriber_compare/`。本機 production／fw_pinned／qwen 都是 5.1%（2 字錯）。
一段只有 39 字，1 字 ≈ 2.6%，差一兩個字不代表整體準度差異。

| # | 模型 | ZDR | CER | 費用 US$ | 選／不選的理由 |
|---|---|---|---|---|---|
| 1 | assemblyai/universal-3-6-pro | 有 | 2.6% | 0.00079 | 這段最準；第二聽者實驗用它（17/18 vs 1/19）。保留為雲端主聽者 |
| 2 | assemblyai/universal-3-5-pro | 有 | 10.3% | 0.00079 | 同家舊版，價格一樣、這段較差，沒理由用 |
| 3 | elevenlabs/scribe-v2 | 有 | 15.4% | 0.00058 | 錯 6 字 |
| 4 | elevenlabs/scribe-v2-medical | 有 | 15.4% | 0.00058 | 醫療版，輸出同 scribe-v2 |
| 5 | fish-audio/transcribe-1-pro | 有 | 35.9%（去掉 `<\|speaker:0\|>` 標記後 5.1%） | 0.001 | 會夾說話者標記，要另外清；比 transcribe-1 貴沒多得什麼 |
| 6 | fish-audio/transcribe-1 | 有 | 5.1% | 0.001 | 跟本機一樣準、和 AssemblyAI 不同家。候選的第三聽者 |
| 7 | microsoft/mai-transcribe-2 | 有 | 7.7% | 0.00028 | 計價每小時 US$0.10（1 秒試探實付 US$0.0000278） |
| 8 | microsoft/mai-transcribe-1.5 | 有 | 5.1% | 0.001 | 準，但每小時 US$0.36，比 transcribe-2 貴 3.6 倍 |
| 9 | google/chirp-3 | 有 | 5.1% | 0.00267 | 準，但最貴（AssemblyAI 的 3.4 倍）；每個字中間輸出空格 |
| 10 | deepgram/nova-3 | 有 | 15.4%（不給 `language=zh` 回空白） | 0.00068 | 錯 6 字 |
| 11 | nvidia/nemotron-3.5-asr-streaming-multilingual-0.6b | 有 | 20.5% | 0.00003 | 便宜但錯 8 字，回應 6.7 秒 |
| 12 | nvidia/parakeet-tdt-0.6b-v3 | 有 | 空白 | 0.00024 | 不支援中文 |
| 13 | mistralai/voxtral-small-24b-2507-stt | 有 | 15.4% | 0.00048 | 錯 6 字 |
| 14 | mistralai/voxtral-mini-3b-2507 | 有 | 23.1% | 0.00016 | 錯 9 字 |
| 15 | mistralai/voxtral-mini-transcribe | 名單有，實際 404 | — | — | 唯一能過 ZDR 的 endpoint 被「區域加價」篩掉，另一個沒有 ZDR；不放寬 |
| 16 | qwen/qwen3-asr-1.7b | 有 | 5.1% | 0.00007 | 和本機 Qwen 同模型。GPU 被佔時當 Qwen 的替代，本場第 2 項用它 |
| 17 | qwen/qwen3-asr-0.6b | 有 | 10.3% | 0.00003 | 小一號，較差 |
| 18 | openai/whisper-large-v3 | 有 | 48.7% | 0.00007 | 輸出被截斷，跟本機 FW 結果不同，原因未查；和本機同家族，當第二聽者也不獨立 |
| 19 | openai/whisper-large-v3-turbo | 有 | 33.3% | 0.00003 | 同上（本機 production 就是這個模型） |
| 20 | google/gemini-3.5-transcribe | 無 | 沒測 | — | 沒有 ZDR endpoint |
| 21 | meta/muse-voice-transcribe-1.0 | 無 | 沒測 | — | 沒有 ZDR endpoint |
| 22 | x-ai/grok-stt-1.0 | 無 | 沒測 | — | 沒有 ZDR endpoint |
| 23 | openai/gpt-transcribe | 無 | 沒測 | — | 沒有 ZDR endpoint |
| 24 | openai/gpt-4o-transcribe | 無 | 沒測 | — | 沒有 ZDR endpoint |
| 25 | openai/gpt-4o-mini-transcribe | 無 | 沒測 | — | 沒有 ZDR endpoint |
| 26 | openai/whisper-1 | 無 | 沒測 | — | 沒有 ZDR endpoint；且是 Whisper 家族 |

20–26 不測的原因只有一個：音訊是 Harrison 本人的聲音，2026-10-20 定的是只走 ZDR。要放寬要 Harrison 決定，
他睡前沒有放寬，這場不送。

選法：第二聽者要的是「跟本機獨立、中文準」，價格差在這個量級（每段不到 US$0.003）不是重點。
1 號 AssemblyAI 已驗證；6 號 fish transcribe-1 是準度相當的第三家，留作「兩個雲端互相比」時用；
16 號雲端 Qwen 是本機 Qwen 的替代。

## 03:57 第 1、2 項：Qwen 當第二聽者

〔實測 2026-10-20〕`experiments/second_listener.py --model qwen/qwen3-asr-1.7b --preannotation-source qwen`
（新選項：先拿 preannotation 檔已有的 Qwen 輸出，缺的才送雲端同模型）。
- 第 1 項（免費）：44 段裡 32 段已有本機 Qwen 輸出（18 段幻覺全有、正常 7 段、gold 7 段）。
  幻覺 17/18 分歧 ≥ 0.5，正常 0/7
- 第 2 項：缺的 12 段正常段送雲端 qwen3-asr-1.7b，US$0.0002。前 3 段雲端 45 秒逾時，重試成功
  - 逾時時 `OpenRouterASREngine` 丟的是沒包起來的 `TimeoutError`（讀回應時 socket 逾時，不是 URLError），
    腳本只接 RuntimeError 所以整支停掉。改成包成 RuntimeError，加測試 `test_read_timeout_becomes_runtime_error`。
    tray 用雲端引擎時也會碰到同樣的問題（雲端引擎預設停用）
- 結果：幻覺 17/18、正常 1/19，**過關**（門檻 ≥ 16/18、≤ 2/19）
- 跟 AssemblyAI 逐段交叉：44 段的「≥ 0.5」判定兩個聽者**完全一致**（兩個都標 18 段、都不標 26 段）
  - 沒被標出的那段幻覺（門檻擋下）兩邊都聽到同一個英文詞，跟 AssemblyAI 那次的推測一致
  - 被標出的那段正常段：AssemblyAI 和 Qwen 都聽成同一句、跟 FW 差一個詞，兩者彼此分歧 0。
    比較像 FW 在這段錯了、而不是聽者誤報〔推測〕依據：兩個不同家的模型獨立聽出同一句；沒人耳確認。
    這段在 short_segment_cases.json 標的是 normal（2026-09-01 Claude 判的），標籤可能要改
- 決定：第 4 項的聽者用 Qwen。理由：分得一樣開；已有輸出的段不必重轉；GPU 被隔壁佔著時雲端同模型
  每段約 US$0.00002。AssemblyAI 留給「Qwen 跟 FW 分歧」的段做第二次確認（兩個聽者都不同才算強候選）

## 04:02 第 4 項第一步（50 段）＋第 5 項評審驗證

**第 4 項 50 段**〔實測〕`experiments/scan_short_segments.py --limit 50`（新腳本：被採用、< 3 秒、
processed_text 非空的段 771 段扣掉驗證用的 44 段，固定種子洗牌取前 N 段）。17 段用 preannotation 已有的 Qwen，
33 段送雲端 Qwen，US$0.0005。分歧分布：< 0.2 有 36 段、0.2–0.5 有 6 段、≥ 0.5 有 8 段（其中 ≥ 0.8 有 4 段）。
主代理讀了這 8 段的兩邊輸出（終端，不寫進 repo）：
- 明顯是 FW 錯的 4 段：0.6 秒段 FW 出一整句、0.8 秒段 FW 出不存在的英文詞、英文術語被 FW 寫成音譯怪字、
  一個四字片語被 FW 寫成別的詞
- 看不出誰對的 4 段：2 字以內的短句差 1 字（分歧 0.5 是因為分母小）、開頭一個字兩邊寫法不同
- 判讀：分歧 ≥ 0.5 抓到的不只幻覺，也有同音錯字；極短句差 1 字就到 0.5，會混進雜訊

**第 5 項：先驗證 AI 評審**。`scripts/api_judge.py` 之前只跑過 plan（估費用）、沒實際送過，
不知道它判得準不準，所以先拿 Harrison 在 marks.json 標過的 10 段驗（1 段 → 其餘 9 段）。
〔實測〕`api_judge.py send --marks --pre data/logs/review/preannotation_20261012_212150.json --run judge_marks10`，
gemini-3.8-flash，US$0.0295（1 段回覆 JSON 格式壞掉）。
- 每段約 US$0.003，比 plan 估的貴 5 倍以上：大部分是推理 token（第一段 963 個輸出 token 裡 739 個是推理）
- 跟 Harrison 的標記比（production）：一致 5 段，不一致 3 段（Harrison 可用／評審有錯 2，Harrison 有錯／評審可用 1），
  Harrison 標無法判斷的 1 段評審判有錯
- 27 個候選的評語裡有 5 個說「多出時間戳／時間標記」，主代理查了其中 3 段送出的文字，裡面沒有任何時間戳。
  有一段 production 和 fw_pinned 文字完全相同，評審只在 production 那邊說多了時間標記
- 判讀：這個評審現在不能單獨當確認標籤的依據。一致率 5/8，還會編出不存在的錯誤。
  原因沒查（提示詞、模型、推理設定都有可能）〔推測〕
- 換路：第 5 項改成用**第二個獨立聽者**確認。44 段驗證裡 AssemblyAI 和 Qwen 的判定逐段一致，
  兩個不同家的聽者都跟 FW 不同、彼此又相同，比評審可靠，也便宜（AssemblyAI 每秒 US$0.000083）

## 04:03 第 5 項（改版）：AssemblyAI 確認 50 段的候選

〔實測〕`scan_short_segments.py --limit 50 --model assemblyai/universal-3-6-pro --preannotation-source none
--confirm qwen__qwen3-asr-1.7b+pre-qwen.jsonl --controls 8`：Qwen 標出的 8 段＋8 段沒標出的對照，US$0.0019。
- 對照 8 段：AssemblyAI 也都 < 0.5，兩聽者彼此相同。這 8 段裡沒看到 Qwen 漏掉的
- 被標出的 8 段：
  - 兩個聽者都跟 FW 分歧 ≥ 0.5：6 段。其中 5 段兩聽者聽出同一句；1 段是 0.6 秒的段 FW 出一整句、
    AssemblyAI 空白、Qwen 一個字，比較像幻覺
  - AssemblyAI 跟 FW 一樣、只有 Qwen 不同：1 段（Qwen 自己錯）
  - AssemblyAI 0.33：1 段（AssemblyAI 也聽成跟 FW 不同的詞，只是字數少，分歧沒到 0.5）
- 判讀：Qwen 單獨標出的，6/8 有第二個聽者支持。主代理讀過 6 段的三方輸出，都像 FW 真的錯了；
  其中 1 段像幻覺，其餘是同音或近音的錯〔推測〕依據：兩家模型獨立聽出相同內容；沒有人耳確認
- 擴大到 200 段的理由：第一步的候選有六成以上被獨立確認，對照沒有漏報，雲端費用每 50 段不到 US$0.003


## 04:05 第 6 項（試跑）：離群分數對不對得上兩聽者的標籤（50 段）

〔實測〕`experiments/outlier_vs_listener.py --limit 50`。標籤：Qwen 與 AssemblyAI 都 ≥ 0.5 → 錯；
Qwen < 0.5（有問 AssemblyAI 的也 < 0.5）→ 乾淨；只有一個聽者不同的不算。特徵沿用 `outlier_detection.py`，
isolation forest 與 kNN 平均距離在全庫 4504 段上擬合，只在有標籤的段上算 AUC。
- 有標籤 48 段：錯 6、乾淨 42。錯的只有 6 段，下面的數字只當方向，不當結論
- isolation forest 0.80、kNN 平均距離 0.91；單一特徵 cps 0.77、log_dt 0.73、log_audio 0.18（反向：越短越容易錯）
- 監督式 kNN（留一）0.69，比非監督差，正例太少〔推測〕
- 等 200 段的標籤再看

## 04:10 第 3 項：排隊等 GPU

isaac-lab 的訓練還在跑（d5b 每輪約 9 分鐘，之後排了 d5c），照規則不動它。
`experiments/fw_confidence.py` 寫好了：用 config.yaml 的設定重跑 FW，讀 avg_logprob／no_speech_prob／compression_ratio，
對 44 段驗證集＋200 段掃描的標籤算 AUC。背景排隊腳本等 `w16-d5c.log` 出現 `# d5c end`、而且沒有 isaac-lab 的
python 行程連續 2 分鐘才開跑；11:30 還沒輪到就放棄，留到下次。
- 選擇不跟 isaac 同時跑：VRAM 看起來夠（8 GB 用了 3.3 GB，FW 約 2 GB），但對方訓練的峰值不知道，
  OOM 會弄壞別人的工作。也沒改用 CPU：信心值跟 production 的 cuda float16 不同，比出來的 AUC 不能直接套回 tray〔推測〕

## 04:15 第 4–6 項：擴大到 200 段

〔實測〕`scan_short_segments.py --limit 200`（雲端 Qwen 136 段＋preannotation 64 段，累計 US$0.0020）：
有輸出 198 段；分歧 < 0.2 有 153、0.2–0.5 有 20、≥ 0.5 有 25。
〔實測〕AssemblyAI 確認 `--confirm ... --controls 20`（累計 US$0.0046）：
- 對照 20 段：兩聽者都 < 0.5，沒有漏報
- 被標出的 25 段：兩聽者都 ≥ 0.5 有 22 段（兩聽者彼此相同 11、彼此也不同 11），只有 Qwen ≥ 0.5 有 3 段
- 主代理在終端讀了 25 段的輸出，看得出的類型：
  - 1 秒左右的段 FW 輸出英文短句或感嘆詞（聽者聽到的是一兩個中文字）
  - FW 把 config.yaml 的 hotwords 重複輸出好幾次，其中一段還混了別的 hotword：hotwords 洩漏成幻覺
  - 同一個字重複十次左右
  - 0.3 秒的段 FW 出一長串字
  - 其餘是同音或近音的錯
  〔推測〕依據：只讀了文字，沒有人耳
- 兩聽者彼此也不同的 11 段多是 1 秒以下、聽者各聽到一兩個不同的字；FW 的輸出跟兩邊都不像，
  所以還是算 FW 錯，但「正確答案」不確定〔推測〕

〔實測〕`outlier_vs_listener.py --limit 200`：有標籤 195 段（錯 22、乾淨 173；乾淨的大多只有 Qwen 看過，
AssemblyAI 只查了 20 段對照，都乾淨）。
- AUC：kNN 平均距離 0.956、isolation forest 0.918；單一特徵 log_audio 0.099（反過來看 0.90）、log_dt 0.80
- 只看音訊長短就有 0.90，所以另比「取前 22 段時抓到幾段錯」：最短音訊 12、isolation forest 14、kNN 距離 17
- 監督式 kNN（留一）0.83，前 10%（19 段）裡 12 段是錯的（全體錯誤率 11%）
- 判讀：kNN 距離比只看長短多抓 5 段，方向成立；但錯的只有 22 段，差距在誤差範圍裡也說不定〔推測〕

擴大到全部 747 段（< 3 秒、有文字、不含 44 段驗證集）的理由：
- 用途：錯誤標籤增加到 80 段左右，才能判斷 kNN 距離贏短音訊是不是真的；這些標籤也是逃過 1.5 秒門檻的錯，
  可以當之後改門檻用的凍結錯誤集
- 費用：Qwen 每 200 段約 US$0.002，AssemblyAI 確認每 45 段約 US$0.003，全部估 US$0.015 以內

## 04:50 第 4–6 項：全部 747 段

〔實測〕`scan_short_segments.py --limit 747`（雲端 Qwen 累計 US$0.0072；preannotation 230 段）：
有輸出 722 段，另 25 段雲端逾時（45 秒）沒結果，背景重送中。分歧 < 0.2 有 548、0.2–0.5 有 72、≥ 0.5 有 102。
〔實測〕AssemblyAI 確認 `--confirm ... --controls 40`（累計 US$0.0147）：
- 對照 40 段：兩聽者都 < 0.5，沒有漏報
- 被標出的 102 段：兩聽者都 ≥ 0.5 有 90 段（彼此相同 59、彼此不同 31），只有 Qwen ≥ 0.5 有 12 段
- 估計：有輸出的 722 段裡約 90 段（12%）FW 輸出被兩個聽者否定。這些段都已經被 tray 採用，
  也就是 1.5 秒門檻沒擋到〔推測〕依據：兩聽者一致；沒有人耳

〔實測〕`outlier_vs_listener.py --limit 747`：有標籤 710 段（錯 90、乾淨 620）。
- AUC：kNN 平均距離 0.871、isolation forest 0.852；log_audio 0.181（反過來看 0.82）、log_dt 0.71、cps 0.62
- 取前 90 段時抓到的錯：最短音訊 41、isolation forest 45、kNN 距離 58
- 監督式 kNN（留一）0.79，比非監督的 kNN 距離差；前 10%（71 段）裡 45 段是錯的
- 判讀：
  - 200 段時的 AUC 0.956 是樣本小造成的偏高，747 段降到 0.87
  - kNN 距離贏只看音訊長短的差距在擴大後還在（58 比 41），方向可信〔推測〕依據：錯誤數從 22 增到 90，差距沒縮
  - 監督式沒有比非監督好：標籤只有 90 個正例，特徵也只有 7 個，近鄰投票吃不到額外資訊〔推測〕
  - 這些特徵只看文字長度、時間、字元組成，不看音訊；抓到的是「文字跟長度不搭」的段。
    同音錯字（文字看起來正常）抓不到，要靠第二聽者或 FW 自己的信心值〔推測〕

## 04:55 逾時的 25 段重送

〔實測〕重送後 742／747 段有 Qwen 輸出（剩 5 段仍逾時），≥ 0.5 從 102 變 103 段；新的 1 段 AssemblyAI 也確認，
兩聽者都 ≥ 0.5 共 91 段。雲端累計 Qwen US$0.0072＋AssemblyAI US$0.0148。
`outlier_vs_listener.py --limit 747`：有標籤 730 段（錯 91、乾淨 639），AUC 與前 91 段的抓錯數跟 04:50 相同
（kNN 距離 0.871／58、isolation forest 0.852／45、最短音訊 41）。結論不變

## 06:28 階段 3：FW 信心值

isaac-lab 的 d5c 06:16 結束、沒有 isaac 的 python 行程後才開跑。`fw_confidence.py --limit 747` 重跑 784 段，
06:27 跑完；GPU 已釋出。另有一個舊的排隊迴圈沒停乾淨，同時跑了 `--limit 200`，結果檔有重複列，讀檔時同 key 取最後一筆，數字不受影響。

〔實測〕`fw_confidence.py --limit 747 --report-only`：有欄位 766 段（錯 108＝掃描 91＋驗證集已知幻覺 17，乾淨 658），重跑沒有輸出 1 段。
AUC：min_avg_logprob 0.115（反過來看 0.885）、max_temperature 0.821、max_compression_ratio 0.398、max_no_speech_prob 0.500。

〔實測〕只看掃描標籤的 730 段（錯 91、乾淨 639），跟 04:55 的離群分數同一組，用 scratchpad 的一次性腳本算：
- AUC：min_avg_logprob 0.124（反過來 0.876）、max_temperature 0.794
- 取前 91 段抓到的錯：avg_logprob 最低 56、temperature 最高 54、compression_ratio 18；對照 kNN 距離 58、最短音訊 41
- temperature > 0（有退回取樣）的 97 段裡 59 段是錯
- 重跑文字跟 production 相同（分歧 < 0.5）的 694 段（錯 63）上，avg_logprob AUC 0.151（反過來 0.849），
  所以不是「重跑換了文字」造成的
- no_speech_prob 在 1018 筆裡全部是 0.0，沒有資訊。〔推測〕原因沒查；可能是 faster-whisper 在給了 initial_prompt 或 hotwords 時
  沒算這個值，依據只有「全為 0」這一點

判讀：
- avg_logprob 單獨就跟 kNN 距離差不多（56 比 58），而且是 tray 本來就算出來、只是沒存的值〔實測〕
- 兩者看的東西不同（一個看解碼信心，一個看文字形狀與長度），合起來可能更好，這次沒算〔推測〕
- 重跑有取樣，個別段的欄位跟當時 production 不一定相同（D22）〔推測〕

## 06:30 收工

到這裡計畫內的三個階段都做完。收工步驟 8（來源標籤子代理查證）為了省用量沒跑，寫在 report.md。
