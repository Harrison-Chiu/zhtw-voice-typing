# Faster Whisper 客製化與優化計畫

## 目前到底是怎麼使用的

目前不是呼叫雲端 API，也不是只能使用不可修改的黑盒服務。實際堆疊是：

```text
ASR Input 自有程式
  └─ faster-whisper Python 套件（轉錄流程、解碼策略、VAD 介接）
       └─ CTranslate2 原生 runtime（C++/CUDA 高效推論）
            └─ large-v3-turbo CT2 模型權重（本機 Hugging Face cache）
```

- `faster-whisper`、`ctranslate2` 目前是安裝在 `.venv/Lib/site-packages` 的套件版本。
- `WhisperModel("large-v3-turbo")` 首次會下載已轉成 CTranslate2 格式的模型，之後從本機
  cache 載入；推論不需要雲端服務。
- 我們自己的 `WhisperFWEngine` 已直接控制 model、compute type、language、beam、
  temperature、initial prompt 與 hotwords，但只暴露上游參數的一小部分。
- faster-whisper 與 CTranslate2 都是可 fork、修改與重新安裝的開源專案。沒有必要為了
  「能修改」就先把原始碼複製進本 repo；應先用固定 Git revision dependency 或 editable
  fork，避免 vendor 後失去上游更新與 bug fix。

## 建議的修改層級

### L1：自有 adapter 與 config（優先）

不改上游原始碼，只在 `src/asr_input/asr/whisper_fw.py` 暴露更多參數與策略。

候選：

- `beam_size`、`patience`、`length_penalty`
- `temperature` fallback schedule
- `compression_ratio_threshold`、`log_prob_threshold`、`no_speech_threshold`
- `repetition_penalty`、`no_repeat_ngram_size`
- `condition_on_previous_text`、`prompt_reset_on_temperature`
- `hallucination_silence_threshold`
- `suppress_tokens`、`max_new_tokens`
- prompt/hotword 依內容或 segment tag 動態組合

門檻低、升級風險小，而且足以驗證多數解碼假設。所有參數必須經標準 benchmark，
不能依一兩段輸出手調。

### L2：自有調度與切段（最可能有產品收益）

仍使用原版 faster-whisper/CTranslate2，但修改我們餵資料的方式：

- 互動式單句維持 sequential，離線/佇列積壓才 dynamic batching。
- 以 VAD 後的獨立片段形成 batch，避免直接整個長檔 batching 造成漏段。
- adaptive batch size：依片段長度、目前 VRAM 與等待時間決定 1/2/4。
- length bucketing：長度相近的片段合批，減少 padding 浪費。
- ready gate：錄音與 VAD 先工作，模型背景載入完成後消化佇列。
- app idle unload、預載、模型 load state machine。
- ASR 與音訊解碼/後處理 pipeline 化，避免 GPU 等 CPU。

這一層比換推論 runtime 更符合目前短句 tray 的瓶頸與產品行為。

### L3：維護 faster-whisper fork（有明確缺口才做）

做法：fork 上游 repo，鎖定 commit，在獨立環境 `uv pip install -e <fork>`；本專案只保留
dependency revision 與 patch 說明，不直接複製整包 source。

可能理由：

- batched pipeline 與 sequential 的 prompt/hotword/切段行為不一致（逐項差異見
  [`faster-whisper-source-map.md`](faster-whisper-source-map.md) 第 2 節；2026-08-02 的
  batched 漏段比較因此條件不對等，需重跑才能下結論）。
- 需要取得上游未暴露的 token-level log probability 或 decoder diagnostics。
- 自訂 fallback 決策、segment merge、timestamp restoration。
- upstream bug 已定位且 patch 小，可同時送 PR 降低長期維護成本。

採用前要求：有最小重現案例、benchmark 證明收益、patch 可與上游定期 rebase。

### L4：修改 CTranslate2 C++/CUDA（高門檻、低優先）

只有 profiler 證明瓶頸在 runtime kernel 才進入：

- compute type / INT8-FP16 組合
- worker、queue、allocator 與非同步執行
- encoder/decoder kernel、fusion、CUDA graph 或記憶體配置
- 自編 CTranslate2 wheel 與 CUDA/cuDNN 相容矩陣

這層需要 C++、CUDA、CMake、wheel packaging 與跨版本驗證。RTX 4060 上可能有收益，但
維護成本遠高於調度與解碼參數，不應先做。

### L5：模型層（獨立研究線）

- 台灣中文/領域資料 fine-tuning 或 LoRA。
- glossary-aware fine-tuning，降低靠全域字典造成的誤傷。
- fine-tuned Transformers checkpoint 轉成 CTranslate2 格式後再進現有 runtime。
- 蒸餾、量化或不同模型 checkpoint。

最大門檻是可信訓練/驗證資料與退化測試，不是單純下載模型。之前 zh-TW 微調模型曾有
難段重複崩潰，因此這條必須最後用凍結 test set 驗證。

## 候選技術 Backlog

| 優先 | 技術 | 預期收益 | 主要風險 | Benchmark 重點 |
|---:|---|---|---|---|
| P0 | 解碼參數矩陣 | 降幻覺/重複、可能降延遲 | 漏字或不可重現 | CER、deletion、determinism、P95 |
| P0 | VAD 片段 dynamic batching | 離線吞吐提高 | 等待時間、漏段 | 短句 latency 與長檔 completeness |
| P0 | 個人詞彙規則回歸 | 保持已確認修正、監測未來誤傷 | 規則覆蓋不足 | glossary recall + false positive |
| P1 | int8_float16 / compute type | 降 VRAM、可能加速 | 品質或 kernel 差異 | CER、P95、VRAM |
| P1 | length bucketing | batch 效率提高 | scheduler 複雜度 | throughput、queue delay |
| P1 | prompt/hotword ablation | 專有詞、繁體與標點 | prompt 污染/重複 | glossary、CER、崩潰率 |
| P1 | fallback policy | 決定性與難段品質 | temperature=0 退化 | exact repeat、stress set |
| P1 | background load + ready gate | 首次使用體感改善 | 狀態競態、記憶體 | end-to-end、soak test |
| P2 | faster-whisper fork diagnostics | 可定位 batched 漏段 | fork 維護 | token/segment trace |
| P2 | HF SDPA/FlashAttention 對照 | 長檔吞吐 | Windows 安裝、8GB OOM | Pareto 圖、短句 P95 |
| P2 | fine-tune + CT2 conversion | 台灣詞彙/口音品質 | 資料、重複退化 | frozen test CER/MER |
| P3 | CTranslate2 runtime fork | kernel 級效能 | 高維護成本 | profiler + 全套回歸 |

## 建議執行順序

1. 先完成標準 benchmark v1 與 gold（2026-10-12 起改為 AI 主裁、人耳抽樣，見 roadmap「已確立共識」）；沒有量尺不開始大規模調參。
2. 跑 baseline 解碼參數矩陣，優先解決 temperature fallback 不決定性。
3. 做 VAD 後片段 dynamic batching prototype，只作離線模式，不動 tray 預設。
4. 測 compute type、HF SDPA；只有本機 Pareto 明顯勝出才測 FlashAttention。
5. 若 batched 漏段仍存在，建立 faster-whisper fork，加 diagnostics 並定位最小 patch。
6. 模型 fine-tuning 與 CTranslate2 runtime 修改維持獨立研究線，等前四步顯示上層已到瓶頸。

## 第一輪可驗收交付

- Benchmark v1：Smoke/Core manifest、雙 target gold、CER/MER 與 HTML dashboard。
- 參數實驗：baseline 加 8–12 組有理據的解碼設定，不做無界 grid search。
- Dynamic batching prototype：單句立即解碼，離線片段 batch 1/2/4，自動降級避免 OOM。
- 決策報告：品質–延遲–VRAM Pareto、逐段 regression、採用或不採用理由。

## 候選模型：Breeze-ASR-25 小型試用（2026-10-27）

小型支線，不重啟模型橫評〔Harrison 2026-10-27〕：「確實是小型測試，除非驚艷，不然就只是跑好玩的而已」；
有差異的話順便看微調可行性：「如果有差異可以看評估微調的可行性，如果跟原本 fw 比有特色的話」。
選 25 不選 26：26 是台語模型，跟本專案的華語輸入不同路線〔Harrison 2026-10-27〕：「好的理解，所以說選 25 來測試，不用 26」。

**做法**〔實測〕`experiments/breeze_asr25.py`（輸出在 `experiments/results/breeze_asr25/`，含逐字稿、gitignored）：
- 模型：官方 `MediaTek-Research/Breeze-ASR-25`（Whisper large-v2 微調，HF 權重是 fp16 的 3.09 GB safetensors），
  用 `ct2-transformers-converter --quantization float16` 轉成 CT2，跟 production 一樣 float16，放
  `D:\Harrison\Apps_saves\LLM\models\breeze\Breeze-ASR-25-ct2-float16\`，用 tray 同一個 `WhisperFWEngine` 載入
  （2026-12-08 清磁碟時已刪這份 CT2 檔與比較用的 Systran large-v2／v3 快取，重跑要重新轉換、下載）
- 跑法：每段直接 `engine.transcribe`，不走 RMS 重試、重切 fallback、D14／D16／D29／D30 捨棄，看模型原始行為；
  解碼參數同 production（zh、beam 5、temperature 那串）。三組：FW turbo（現行 prompt＋hotwords）、Breeze 不給 prompt、Breeze 給同樣 prompt
- 樣本是之前反覆測過的段（不是 gold）：`second_listener.build_set` 的 44 段已知標籤（已知幻覺 6、本機規則捨棄的 12、
  正常短段 19、Harrison 標過的 7）＋已有本機 Qwen3-ASR 文字的 3–10 秒、≥10 秒各 15 段（seed 0），共 74 段；
  另跑 `隊伍簡報日_8分鐘.m4a` 整檔（475 秒，不切段，faster-whisper 自己的 30 秒窗）
- 參考：Harrison 標過的 7 段用他的標記，其他用 Qwen3-ASR（另一個聽者，不是正確答案）；字差先 `eval.normalize`（去標點、語助詞），
  但不摺疊重複，以免把迴圈藏掉

**速度**〔實測〕RTX 4060，熱機後量（第一次呼叫不計）：

| | FW turbo | Breeze | Breeze＋prompt |
|---|---|---|---|
| VRAM（載入後增加） | 2.2 GB | 3.9 GB | 3.9 GB |
| 正常短段 19 段，每段中位數 | 0.26 秒 | 0.34 秒 | 0.35 秒 |
| ≥10 秒 21 段，中位數／最大 | 0.47／3.66 秒 | 1.32／2.51 秒 | 1.35／2.58 秒 |
| ≥10 秒段轉錄超過 1.5 秒 | 1/21 | 7/21 | 7/21 |
| 已知幻覺＋被捨棄的 18 段，中位數 | 3.3–3.5 秒 | 0.31–0.35 秒 | 0.33–0.34 秒 |
| 8 分鐘整檔 | 15.0 秒 | 40.2 秒 | 40.2 秒 |

正常段 Breeze 約慢 1.3 倍（短段）到 2.7–2.8 倍（長段與整檔）。large-v2 的解碼器 32 層、turbo 4 層，長段慢在這裡〔推測〕，依據：config 的 `decoder_layers`。
D14 的幻覺門檻是絕對 1.5 秒，換成 Breeze 的話，≥10 秒段有三分之一會被誤判；要用就得重訂門檻。

**準確度與崩潰**〔實測〕（錯字數／參考字數，跟 FW 比較近的段數）：

| 組 | FW turbo | Breeze | Breeze＋prompt |
|---|---|---|---|
| Harrison 標過的 7 段 | 7/400 | 12/400（2 好 3 差） | 12/400（2 好 3 差） |
| 正常短段 19 段 | 3/86 | 2/86（2 好 1 差） | 5/86（2 好 2 差） |
| 3–10 秒 15 段 | 24/386 | 24/386（4 好 3 差） | 20/386（4 好 2 差） |
| ≥10 秒 15 段 | 55/1208 | 53/1208（3 好 6 差） | 49/1208（5 好 5 差） |
| 已知幻覺 6 段 | 180/39 | 12/39（3 好 0 差） | 4/39（5 好 0 差） |
| 被捨棄的 12 段 | 197/17 | 12/17（10 好 1 差） | 11/17（10 好 1 差） |

- 正常段兩者差不多，樣本小（7 段標記、每組 15–19 段），看不出誰好
- FW 在已知幻覺段重跑還是迴圈：74 段裡重複類訊號（char-repeat、phrase-repeat、dominant-char）共響 7 次、回吐 1 次，20 段退回取樣溫度；
  Breeze 兩組重複類與回吐訊號都是 0，退回取樣 0–1 段。
  這批段是因為 FW 出錯才被挑出來的，對 FW 不公平；Breeze 的文字跟 Qwen 仍差很多（被捨棄的 12 段錯 11–12 字／17 字），只能說它沒有迴圈，不能說它聽對了
- 8 分鐘整檔三組都沒有迴圈、沒有退回取樣（最大壓縮比 FW 1.92、Breeze 1.44）；FW 跟 Breeze 逐字對齊差 306 字／1774 字（沒有參考，看不出誰對）

**輸出的特色**〔實測〕：
- **幾乎沒有標點**：Breeze 每 100 個漢字 0.1 個標點，給 prompt 也一樣；FW 8–11 個。直接當語音輸入會是一長串字，要另外補標點
- 原生繁體（74 段的漢字只有 1 個被 OpenCC 改；FW 5 個）
- 沒寫「呃／嗯」（FW 3 個）
- 給不給 prompt 差別不大，給了略好（3–10 秒、≥10 秒、幻覺段各少幾個錯字）

**結論**〔推測〕依據：上面三張表。沒有驚艷到要換：正常段準確度跟 FW 差不多，卻慢 1.3–2.8 倍、多用 1.7 GB VRAM、沒有標點。
有特色的是 FW 迴圈的段它不迴圈。

**微調可行性**〔推測〕依據：上面結果與助手的背景知識，都沒驗證：
- 「不迴圈」不一定是台灣資料微調帶來的，也可能來自底座 large-v2（turbo 是蒸餾過、解碼器剩 4 層）。要分開兩者，最便宜的對照是
  原版 large-v2 跑同一批幻覺段；如果原版也不迴圈，就跟微調無關
- 自己微調的前置：沒有 gold，只能拿 FW／Qwen 的輸出當偽標籤，會把它們的錯一起學進去；8 GB 卡全參數微調 turbo（809M）放不下，
  要用 LoRA／8-bit 之類的省記憶體做法；D3 的 zh-TW 微調模型有重複崩潰，任何微調都要過凍結錯誤集
- Breeze 的用法另一種想像：只拿來重轉 FW 迴圈或被 D14／D16 捨棄的短段（這類段 Breeze 每段約 0.3 秒）。但它聽對了沒有還不知道，要先用音訊裁判判

### 第二輪：原版 large-v2／v3、不給 prompt 的 turbo、本機 Qwen3-Omni 盲聽（2026-10-27）

起因〔Harrison 2026-10-27〕：「是說為什麼不是用 large v3 呀，不然你兩個都試試看？」「嗯，本機 llm 盲聽」；
也問了幻覺段兩邊各寫了什麼、VAD 有沒有判有聲音。

**做法**〔實測〕同一支腳本、同一批 74 段，加跑：
- `v2`／`v3`：官方 CT2 float16 版（`Systran/faster-whisper-large-v2`、`-large-v3`），各跑不給 prompt 與給同樣 prompt＋hotwords 兩組
- `fw_noprompt`：production turbo 不給 prompt／hotwords，看迴圈有多少是 prompt 帶出來的
- `omni`：本機 llama-server 跑 Qwen3-Omni-30B-A3B Q4_K_M 盲聽（`audio_judge.py` 的 BLIND_PROMPT，不給任何辨識文字），當第二個參考；
  它跟 Qwen3-ASR 在非幻覺段差 100 字／2080 字，兩者都不是正確答案
- `vad`：Silero 對每段單獨重算語音機率（冷啟動、不含前後文，只能粗看有沒有人聲）

**幻覺段長什麼樣**〔實測〕：18 段（已知幻覺 6＋被捨棄 12）裡 17 段短於 1.1 秒，Qwen3-ASR 與 Omni 盲聽幾乎都聽成一個字
（「嗯」「的」「就」）。其中 8 段 Silero 最高機率不到 0.2（正常短段 19 段全部 ≥0.98），也就是近乎沒有人聲的片段。
帶 prompt 的 turbo 在這些段寫出 prompt 與 hotwords 的字（「詞表」「繁體」「作詞」）或整串重複，每段 2–4 秒；
Breeze 多半寫空字串或一個短詞。

**各模型對 Omni 盲聽的差距**〔實測〕（差字數／Omni 字數）：

| 組 | FW | FW 無 prompt | Breeze | Breeze＋prompt | v2 | v2＋prompt | v3 | v3＋prompt |
|---|---|---|---|---|---|---|---|---|
| Harrison 標過的 7 段 | 26/406 | 21 | 19 | 19 | 20 | 28 | 34 | 19 |
| 正常短段 19 段 | 4/88 | 5 | 5 | 8 | 4 | 49 | 8 | 9 |
| 3–10 秒 15 段 | 26/396 | 22 | 27 | 21 | 24 | 36 | 27 | 58 |
| ≥10 秒 15 段 | 81/1232 | 72 | 70 | 69 | 76 | 179 | 92 | 257 |
| 已知幻覺 6 段 | 184/42 | 19 | 16 | 9 | 7 | 51 | 10 | 69 |
| 被捨棄 12 段 | 155/12 | 41 | 13 | 13 | 39 | 108 | 25 | 116 |

（7c891552e617 一段 Omni 沒有回可解析的答案，不計；Harrison 標過的 7 段對他的標記，FW 仍是最少的 7/400）

**讀到的事**〔實測〕：
- **迴圈是 prompt 帶出來的**：turbo 不給 prompt 時，74 段轉錄超過 1.5 秒只剩 1 段（給 prompt 19 段），重複與回吐訊號 0。
  代價是 16 段輸出簡體（OpenCC 會轉）、近乎無聲的段寫出「感谢观看」「明镜需要您的支持」這類影片字幕
- **原版 v2／v3 不給 prompt 也不迴圈，但同樣會寫字幕句**（「字幕志愿者」「多謝您收睇時局新聞」）；給 prompt 後更糟：
  近乎無聲的段幾乎都寫「字幕由 Amara.org 社群提供」，長段常只寫出開頭幾個字（v3＋prompt ≥10 秒段差 257 字）
- **Breeze 給不給 prompt 都沒有字幕句，也不迴圈**。同底座的 v2 有字幕句，所以這是微調帶來的，不是底座
- large-v3 沒有比 turbo 準：正常段差不多或更差，又慢、VRAM 多 1.7 GB

**對現行系統的意義**〔推測〕依據：上面結果與 D15／D16／D29 的現況。這 18 段都是 FW 出錯才被挑出來的舊段，現在已由 D16（捨棄極短子段）、
D29（捨棄回吐）、D31（短段併進下一段）處理，不再出現在輸出裡，所以這輪不改 production。
留下的知識：短而近乎無聲的段，現行 prompt＋hotwords 是迴圈的來源；拿掉 prompt 會換成字幕句幻覺，兩邊都要靠捨棄規則接住。
Breeze 是試過的模型裡唯一兩種都沒有的，如果之後要重新處理極短段（例如不捨棄、改重轉），它是候選；但它沒有標點、長段慢，不適合當主引擎。

**微調可行性的修正**：前面「不迴圈可能來自底座」那條，對照結果是：不迴圈主要是因為沒給 prompt（v2、v3、turbo 不給都不迴圈），
不寫字幕句才是 Breeze 微調的效果。

### 第三輪：拆開 initial_prompt 與 hotwords（2026-10-27）

起因〔Harrison 2026-10-27〕：「啊你說現在 fw 幻覺可能是 prompt 造成的嗎？這有點嚴重，有空可以先評估後確認要不要處理，畢竟可能在純虧損」。
同時要了一個對照頁：「你弄一個對比說服頁面的網頁給我好了，我之後有空看，比較完整的圖表跟統計對比，或是直接一字排開，讓我可以快速吸收跟理解」。

**做法**〔實測〕`experiments/breeze_asr25.py run --engines fw_nohot fw_hotonly`，同一批 74 段、同樣解碼設定；
對照頁由 `experiments/breeze_compare_page.py` 產生到 `experiments/results/breeze_asr25/compare.html`（含逐字稿，gitignore）。
現行系統的頻率由同一支腳本讀 `history.sqlite3` 每次嘗試的 `transcribe_sec` 與 `prompt_echo()` 算。

| turbo 設定 | 轉錄 >1.5 秒（段） | 18 段幻覺段多寫（字，對 Omni） | 簡體字 | 標點／100 漢字 | 其他 56 段對 Omni 差（字） |
|---|---|---|---|---|---|
| 兩者都給（現行） | 19 | 339 | 5 | 9.0 | 137 |
| 只給 hotwords | 16 | 329 | 5 | 0.7 | 129 |
| 只給 initial_prompt | 5 | 98 | 4 | 10.7 | 144 |
| 都不給 | 1 | 60 | 83 | 0.6 | 120 |

| 現行系統（tray 實際紀錄） | 段數 | 有嘗試轉錄 >1.5 秒的段 | 這些嘗試的時間／全部轉錄時間 | 有回吐嘗試的段 |
|---|---|---|---|---|
| 2026-09-01 到 D31 上線前 | 1853 | 30 | 197 s／1323 s（15%） | 3 |
| D31 上線後（2026-10-23 21:07 起，到 10-27） | 189 | 0 | 0 s／107 s | 0 |

**讀到的事**〔實測〕：
- 幻覺段的迴圈主要來自 hotwords。第二輪寫的「迴圈是 prompt 帶出來的」，拆開後是 hotwords 佔大半，initial_prompt 留下 5 段
- 標點來自 initial_prompt（只給 hotwords 時 0.7），簡體也是 initial_prompt 擋掉的（都不給時 83 字）。所以 initial_prompt 不是純虧損
- hotwords 的好處這批量不出來：74 段裡 Omni 聽到的文字含 hotwords 詞的只有 2 段；最後一欄四種設定的差距在 Omni 本身約 5% 的誤差內
- 現行系統 D31 上線後還沒出現慢段或回吐，但只有 189 段、4 天

**對現行系統的意義**〔推測〕依據：上面兩張表。D31 前，超過 1.5 秒的嘗試佔轉錄時間 15%
（第一張表顯示大半跟 hotwords 有關，但沒逐段拆過），D31 後目前沒有這筆代價。要不要拿掉 hotwords，取決於它在講到那些詞時幫了多少，這還沒量。待決定的事記在 `TODO.md` 第 21 項。

## 候選模型：Nemotron 3.5 Transcribe（2026-10-30 暫緩，2026-11-04 試 gold 後不展開）

起因〔Harrison 2026-10-30〕：「我看起來是滿心動的，但要看計算量以及繁體的支援程度。」
測試順序〔Harrison 2026-10-30〕：「那你先跑 gold 看一下，如果沒有嚴重問題再跑整個 74 測試集」。
兩條路都卡住後暫緩〔Harrison 2026-10-30〕：「那先暫緩，你記著就好，這邊收工」。
2026-11-04 雲端恢復後只跑 gold〔Harrison 2026-11-04〕：「我只是想要看看效果而已，你可以跑個 7 段的那個讓我看看對比的效果就好，很驚艷的話再展開」。
看完結果不展開〔Harrison 2026-11-04〕：「嗯，那應該沒料，你紀錄一下就可以了」。

**模型**〔文件〕NVIDIA 研究頁 <https://research.nvidia.com/labs/nemotron/NVIDIA-Nemotron-3.5-Transcribe/> 與 HF model card，2026-10-30 讀：
- 2026-10-28 發布。MoE，總參數 34B、每 token 啟用 4.3B（Mamba-2／Transformer 混合，底座 Nemotron-3.5 Lightning 30B-A3B），只有離線、沒有串流。
  跟之前雲端測過的 `nemotron-3.5-asr-streaming-multilingual-0.6b`（`docs/nightly/2026-10-20_幻覺標籤/progress.md` 雲端比較表）是不同模型
- 用指令控制轉錄：逐字／整理兩種模式、`Context terms:` 給專有名詞（官方報告專名 WER 12.2→2.2）、`Write <language> in <script>` 指定文字系統
- MTP（multi-token prediction，2 層、一次最多猜 8 個 token，走 vLLM）與 DFlash2 drafter 加速；H100 上 MTP2 的 RTFx 410，沒有不開 MTP 的速度
- 中文普通話在最低的「Supported」層級：FLEURS zh CER 8.62、ASCEND（中英夾雜）18.74；沒有台灣華語資料，也沒跟 Whisper 比。
  輸出是簡體〔實測 2026-11-04〕見下方 gold 7 段；OpenCC `s2t`（D6）可以處理
- 授權 OpenMDW-1.1

**這台跑不跑得動**〔文件〕model card 與 NeMo-Speech.cpp README，2026-10-30 讀；這台是 RTX 4060 8 GB（Ada）、32 GB RAM：
- 官方列的最小配置是 24 GB VRAM（GGUF IQ4_NL），預設 32 GB；BF16 權重 67.5 GB
- NVFP4（21.6 GB）只支援 Blackwell，這台不行
- 官方 GGUF repo 2026-10-30 回 401，還沒公開〔實測〕；Harrison 自己也進不去
- NeMo-Speech.cpp 只能整個 backend 選 `--device cuda|cpu|vulkan`，沒有部分層或 MoE 專家放 CPU 的選項，所以 IQ4_NL 在這台只能全跑 CPU
- 自己轉的路〔推測〕依據：上面幾點：下載 BF16 67.5 GB（加中間檔，放 E: 較寬）、在 Windows 編改過的 `llama-quantize`（不確定編得過）、
  轉成 IQ4_NL 後全 CPU 推論，估計每段數秒、32 GB RAM 吃緊。不划算，沒做

**雲端試跑（2026-10-30）**〔實測〕OpenRouter `nvidia/nemotron-3.5-transcribe`（DeepInfra bf16，每秒音訊 US$0.0000333，ZDR）：
`experiments/breeze_asr25.py` 加了 `nemotron35` 引擎、`--groups`、`--max-cost`，送 gold 7 段全部回
`400 Provider could not process the audio input (unsupported or malformed audio)`。另外用一段 gold 換格式試：WAV 16k mono、FLAC、OGG、MP3、
48 kHz、雙聲道、`language=zh`／`en`、2 秒合成 440 Hz 純音，全部 400；同一個 WAV 送 `nemotron-3.5-asr-streaming-multilingual-0.6b` 正常回文字。
判斷是 provider 端壞了，我們這邊修不了；失敗的請求沒有計費。

**gold 7 段（2026-11-04）**〔實測〕OpenRouter 不再回 400，7 段全部成功，花 US$0.0036。指令：

```bash
uv run python experiments/breeze_asr25.py run --engines nemotron35 --groups gold --max-cost 0.02
uv run python experiments/breeze_asr25.py report
```

`report` 的 gold 列（錯字／參考字數，參考是 Harrison 的標記，先轉繁體再比，所以簡體不算錯）：

| 引擎 | gold 7 段 | 扣掉輸出英文的 2 段 |
|------|-----------|---------------------|
| fw（現行 turbo） | 7/400 = 1.8% | 3/342 = 0.9% |
| breeze_prompt | 12/400 = 3.0% | 8/342 = 2.3% |
| nemotron35 | 188/400 = 47.0% | 19/342 = 5.6% |

「扣掉 2 段」那欄是從 `experiments/results/breeze_asr25/*.jsonl` 逐段的錯字數手算的，`report` 沒有這欄。
- 7 段裡 2 段（9.5 秒、5.0 秒）輸出英文翻譯，不是轉錄；5 秒那段的英文內容跟原話對不上。請求沒帶語言與指令，
  所以多半是它自己判斷成英文〔推測〕依據：預設請求不帶語言；沒用 `language=zh` 或 `Write ... in ...` 指令重送驗證
- 其他 5 段：簡體；口吃與重複照寫（例「我我」）；有一段句號切得很碎。少數字比 FW 對（FW 把同一個名詞寫錯字的段，它寫對）
- 7 段裡有 6 段比 FW 差、0 段比 FW 好（`report` 的 better／worse）
- 每段 1.2–2.5 秒是網路來回，不是模型速度

結論：不跑 74 段，也不另外試指定語言（扣掉英文段後仍比 FW 差，補試不太可能翻盤）。

**重議條件**：官方 GGUF 公開、這台跑得動（再評估 CPU 推論速度），或出現台灣華語表現明顯更好的版本。要補試指定語言或
`Context terms:`，只需重送 gold 那 2 段，費用不到 US$0.001。

## 候選模型：LFM3-Audio-2B（2026-11-11 試 gold，不展開）

起因〔Harrison 2026-11-11〕：「幫我看一下 LiquidAI 好像有一個版本的 LFM3 是可以用語音輸入的嗎？類似之前的流程我想要試試看他的測試？」
試跑理由〔Harrison 2026-11-11〕：「因為剛剛測試 LFM3-1.7B 是會使用繁體的，所以可以試試看。」
看完兩輪結果，助手建議不展開〔Harrison 2026-11-11〕：「好喔，那就可以紀錄跟收工了。」

**模型**〔文件〕HF model card <https://huggingface.co/LiquidAI/LFM3-Audio-2B>，2026-11-11 讀：
- 2026-10-27 發布，2B 端到端音訊語言模型，輸入文字或語音、輸出文字或語音；ASR 用 system prompt `Perform ASR in <language>.`（語言用英文名），
  或 `Perform ASR.` 讓模型自己判斷
- 語音語言列表有「Chinese」，沒分繁簡、沒提台灣；多語 ASR 只給 FLEURS 9 語平均 6.03%（含 zh），沒有中文單獨的數字。LiveASR（串流）只支援英文
- 授權 LFM Open License v1.0：年營收 1000 萬美元以上的組織不在授權範圍
- 格式有 BF16（transformers／vLLM）、GGUF（llama.cpp）、ONNX、MLX；卡片只有 transformers 的 ASR 範例，沒寫 GGUF 支援哪些音訊模式

**環境**〔實測 2026-11-11〕：要 `transformers>=5.20.2`，專案鎖 4.57.6，所以另建 `.venv-lfm3`（gitignore 已含 `.venv-*/`）：

```bash
uv venv .venv-lfm3 --python 3.12
uv pip install --python .venv-lfm3/Scripts/python.exe torch --index-url https://download.pytorch.org/whl/cu128
uv pip install --python .venv-lfm3/Scripts/python.exe "transformers>=5.20.2" accelerate librosa soundfile
```

裝到 torch 2.11.0+cu128、transformers 5.22.2。載入要 `trust_remote_code=True`（官方 repo 的模型與 processor 程式碼）。
沒裝 `causal_conv1d`，走 PyTorch 參考實作，下面的速度不是最佳值。

**gold 7 段**〔實測 2026-11-11〕bf16、greedy、只出文字（model card 的 ASR 設定），不走 OpenCC 與捨棄規則。指令：

```bash
uv run python experiments/lfm3_audio.py export
.venv-lfm3\Scripts\python.exe experiments/lfm3_audio.py run --engine lfm3
uv run python experiments/breeze_asr25.py report
```

`export` 在專案 venv 把 `breeze_asr25.py` 凍結的 gold 段寫成 wav（`experiments/results/lfm3_audio/`，gitignore），
`run` 在 `.venv-lfm3` 轉錄，寫進 `experiments/results/breeze_asr25/<engine>.jsonl`，跟其他引擎同一份 `report`。
錯字率算法同 Nemotron（參考先轉繁體再比，簡體不算錯）：

| 引擎（system prompt） | gold 7 段 | 比 FW 好／差（段） |
|------|-----------|---------------------|
| fw（現行 turbo） | 7/400 = 1.8% | — |
| lfm3（`Perform ASR in Chinese.`） | 37/400 = 9.2% | 1／6 |
| lfm3_trad（`... in Traditional Chinese.`） | 36/400 = 9.0% | 1／6 |
| lfm3_zhtw（`... in zh-TW.`） | 40/400 = 10.0% | 1／6 |
| lfm3_tw（`... in Taiwanese Mandarin.`） | 38/400 = 9.5% | 1／6 |

後三種寫法是 Harrison 提議試的〔Harrison 2026-11-11〕：「畢竟是語言模型嗎？如果你直接在語言寫 zh-tw 會怎麼樣？或是類似繁體的語言的話？」

- 四種寫法 7 段全是簡體（`report` 的 simplified-residual 7/7）。後三種跟 `Chinese` 的輸出有 4–6 段不同，差在個別用字，不是字體：
  prompt 有被讀到，但沒被當成「用繁體寫」〔推測〕依據：上表；沒查訓練細節
- 錯字一部分是它照寫「呃」「嗯」和口吃重複（Harrison 的標記沒寫這些）；扣掉這部分仍有同音亂字、開頭冒出英文、詞義寫錯
- 唯一比 FW 好的一段：FW 把同一個名詞寫錯字，它寫對
- VRAM 約 3.9 GB（FW 2.2 GB）；10 秒以上的段每段 4–7 秒（FW 中位數約 0.5 秒）

結論：不跑 74 段，也不試 llama.cpp（GGUF 只影響速度與 VRAM，量化不會讓準確度變好）。

**重議條件**：出現有台灣華語或繁體資料的版本，或官方公布中文單獨成績明顯優於 Whisper turbo。重跑只要上面三行指令，7 段約 1 分鐘，不花雲端費用（2026-12-08 清磁碟時已刪 `.venv-lfm3` 與模型快取，要先照「環境」重建，模型會重新下載）。

## 候選模型：Cohere Transcribe 2／Nano，與 Gemini 4 Hydrogen 盲聽（2026-12-08 試 gold，結果待 Harrison 看）

起因〔Harrison 2026-12-08〕：「https://cohere.com/blog/transcribe-2 要試試看嗎？是不是有新模型的測試流程？看看嗎？」
Gemini 4 一起跑〔Harrison 2026-12-08〕：「gold 驗證可以看看耶要不要考慮 Gemini 4 系列的嗎？目前好像還沒有用過對不對？」、「好，Gemini h 可以」

**模型**〔文件〕HF model card <https://huggingface.co/CohereLabs/cohere-transcribe-2.0>、Cohere 部落格 <https://cohere.com/blog/transcribe-2>，2026-12-08 讀：
- 2026-12-07 發布。2B 與 Nano（450M），conformer encoder-decoder，Apache 2.0，HF 免申請
- 14 語，中文寫「Chinese (Mandarin)」，沒提繁體或台灣華語。FLEURS 中文 CER：2B 6.84%、Nano 8.83%、whisper-large-v3-turbo 7.96%（卡片表上 Cohere 自己跑的數字）
- 沒有原生串流；不支援自由 prompt 與自訂詞彙，只有語言與 `verbatim`（保留贅詞、重複，預設）／`clean` 兩種模式；有字級時間戳
- 要 transformers git main 版

**環境**〔實測 2026-12-08〕：
- 雲端：OpenRouter 的 `cohere/transcribe-2`、`cohere/transcribe-2-nano` 只有 Cohere 一個端點，不在 ZDR 清單（`/api/v1/endpoints/zdr`），
  預設請求一律回 404。Harrison 同意放寬時講的是 gold 的內容〔Harrison 2026-12-08〕：「Gold 內容我記得沒有敏感資訊對不對？要不然就同意放寬」；
  助手讀過 7 段答案，沒有人名、聯絡方式、帳號或數字，所以只對這 7 段放寬，`breeze_asr25.py` 的 `NO_ZDR_GOLD_ONLY` 擋住其他組
- 本機另建 `.venv-cohere`（torch 2.11.0+cu128、transformers 從 git main 裝）：

```bash
uv venv .venv-cohere --python 3.12
uv pip install --python .venv-cohere/Scripts/python.exe torch --index-url https://download.pytorch.org/whl/cu128
uv pip install --python .venv-cohere/Scripts/python.exe "transformers[audio] @ git+https://github.com/huggingface/transformers" accelerate soundfile librosa
```

  模型設定預設會在載入時從 HF `kernels-community` 抓加速層，這台沒有 triton 會失敗；`experiments/cohere_local.py` 設 `USE_HUB_KERNELS=NO` 關掉，
  所以下面的速度是一般 PyTorch，不是最佳值
- Gemini 4 Hydrogen（`google/gemini-4-hydrogen`）走 ZDR，用 `experiments/audio_judge.py` 的盲聽提示詞，每段約 US$0.009，
  比按音訊 token 估的貴約百倍〔推測〕依據：只有它遠超出音訊 token 估價，可能計入思考 token，沒看 usage 明細

**gold 7 段**（指令）：

```bash
uv run python experiments/breeze_asr25.py run --engines cohere2 cohere2_nano gemini4h --groups gold --max-cost 0.05
.venv-cohere\Scripts\python.exe experiments/cohere_local.py run --engine cohere2_local
.venv-cohere\Scripts\python.exe experiments/cohere_local.py run --engine cohere2_nano_local
uv run python experiments/breeze_asr25.py report
```

〔實測 2026-12-08〕錯字率算法同 Nemotron、LFM3：

| 引擎 | gold 7 段 | 比 FW 好／差（段） |
|------|-----------|---------------------|
| fw（現行 turbo） | 7/400 = 1.8% | — |
| gemini4h | 12/400 = 3.0% | — |
| cohere2（雲端與本機 7 段輸出逐字相同） | 18/400 = 4.5% | 1／5 |
| cohere2_nano（雲端 33、本機 32） | 8.0–8.2% | 0／6 |

**這組數字偏向 FW**〔實測 2026-12-08〕：逐段對照後，gold 的寫法本身會讓 FW 佔便宜，見 `TODO.md` 第 25 項
- `marks-gold-7` 有 5 段的答案取自當時的 FW 輸出（[`asr-benchmark-proposal.md`](asr-benchmark-proposal.md) §2.3），其中一處同音錯字跟著進了 gold，
  Cohere 與 Gemini 寫對反而算錯
- gold 沒收口語重複（同一兩字說兩次），Cohere 預設 verbatim 與 Gemini 都照寫，各被算 4–6 個插入
- 扣掉這兩類後的字數〔推測〕依據：助手逐段讀文字，沒聽音訊：Gemini 4 剩 1–3 處（兩處是「或是／或者是」這類一字之差，看文字分不出誰對）、
  Cohere 2B 約 7 處（同音、漏字、異體字）、FW 7 處（同音錯字為主）、Nano 明顯最多
- 對本機 Qwen3-Omni 盲聽（另一個聽者，不是真值；`breeze_asr25.py report` 的第二張表）的差異：cohere2 7/406、gemini4h 7/406、fw 26/406、cohere2_nano 22/406

**速度**〔實測 2026-12-08〕gold 裡最長的一段從頭切成固定長度，各跑 5 次取中位數（`cohere_local.py speed --engine <名稱>`，
結果在 `experiments/results/cohere_local/speed.jsonl`，tray 關閉時量）：

| 片段長度 | 1 s | 3 s | 5 s | 8 s | 12 s | 20 s |
|----------|-----|-----|-----|-----|------|------|
| fw（beam 5、prompt＋hotwords） | 0.24 | 0.27 | 0.28 | 0.31 | 0.34 | 0.42 |
| cohere2_nano | 0.17 | 0.23 | 0.28 | 0.41 | 0.66 | 1.03 |
| cohere2 | 0.23 | 0.36 | 0.45 | 0.72 | 1.23 | 1.97 |

VRAM：fw 約 2.2 GB、Nano 約 1.0 GB、2B 約 4.3 GB。FW 幾乎不隨長度變慢（Whisper 一律補到 30 秒視窗）；Cohere 隨長度線性變慢，
Nano 只在 5 秒以下比 FW 快 0.03–0.07 秒。

**目前判斷**〔建議〕依據：上面兩張表，待 Harrison 看：
- 不換 production：2B 準確度在修正 gold 前看不出勝過 FW，又不能給 prompt／hotwords，比 FW 慢、VRAM 多一倍
- Nano 不當即時預覽：中文錯得最多，也只在短片段快一點；預覽要找原生串流的做法（`TODO.md` 第 26 項）
- 2B 與 Gemini 4 跟 FW 不同家，可以當重做 gold 時的候選聽者（第 25 項）

**重議條件**：gold 改版（第 25 項）後重算，2B 明顯勝過 FW；或出現台灣華語版本、支援 prompt／詞彙。
所有輸出都存在 `experiments/results/breeze_asr25/<engine>.jsonl`，改 gold 後重算不用再轉錄。
