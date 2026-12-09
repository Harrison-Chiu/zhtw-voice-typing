# Faster Whisper／CTranslate2 B0 Source Map

> **來源與把握度**：Codex 約 2026-08-10 在 `codex/abc-benchmark-runtime` worktree 撰寫，當時
> 未提交；2026-10-12 清理該 worktree 時補進 `main`。內容是閱讀 faster-whisper 1.2.1／
> CTranslate2 4.8.0 原始碼的結果，2026-10-12 確認本機安裝版本仍相同，但表中逐項行為未重新
> 核對；套件升級後「強制」那幾列需要重查。文中提到的 `experiments/benchmark/` 原型沒有進
> `main`（A 線後來改用 `src/asr_input/eval/` 重做），所以第 6 節的介面位置不適用，只參考其
> 欄位清單。B 線計畫本身仍以 `docs/faster-whisper-customization-plan.md` 為準。

基線：faster-whisper 1.2.1、CTranslate2 4.8.0、ASR Input branch
`codex/abc-benchmark-runtime`。本文件記錄可由原始碼重現的責任與差異，不把候選訊號寫成
已確認 bug。

## 1. Production call path

```text
microphone/file
  → StreamingVAD (Silero 32 ms frames + project millisecond state machine)
  → queue.Queue (one ASR worker, FIFO)
  → WhisperFWEngine.transcribe
  → faster_whisper.WhisperModel.transcribe (sequential, built-in VAD default off)
  → generate_segments
  → generate_with_fallback (temperature schedule + decode thresholds)
  → ctranslate2.models.Whisper.generate
  → string-only ASREngine result
```

若 `StreamingSession` 觀察到絕對轉錄時間超過門檻，且音訊長度符合條件，產品層另做：

```text
original attempt
  → RMS normalize + retranscribe
  → still slow: replay saved VAD probabilities with shorter silence thresholds
  → transcribe sub-segments and adopt the last/recovered result
```

這與 faster-whisper 的 decode fallback 不同：上游依 compression ratio／average log probability
等門檻切換 temperature；本專案依牆鐘時間推測異常，再改音訊或切段。結果 schema 必須把
兩層 attempt 分開，不能都只記成 `fallback=true`。

## 2. Sequential 與 batched 的實際差異

| 項目 | `WhisperModel.transcribe` | `BatchedInferencePipeline.transcribe` | B0 判斷 |
|---|---|---|---|
| built-in VAD 預設 | `False` | `True` | 舊 benchmark 未固定，結論需重跑 |
| 長檔且 VAD off | 可按 30 秒 seek | 無 clip timestamps 時會拒絕 | raw parity 先用預切短段 |
| temperature list | 逐一執行 threshold fallback | 強制 `temperature[:1]` | 行為確實不等價 |
| previous text | 參數預設 `True` | 接受參數但 options 強制 `False` | parity 必須先固定 `False` |
| timestamps | `without_timestamps=False` | 預設 `True` | raw parity 固定 `True` |
| max initial timestamp | 參數有效 | options 強制 `0.0` | timestamp 實驗需獨立處理 |
| hallucination silence | 傳入 options | options 強制 `None` | batched 目前忽略此能力 |
| prompt reset | 參數有效 | options 強制 `0.5` | 非零 temperature 才需單獨驗證 |
| segment diagnostics | Segment + TranscriptionInfo | Segment + TranscriptionInfo | 現有 adapter/benchmark 多數丟棄 |

上述「強制」是 1.2.1 source 的實際 options 建構結果。它可能是 batched 的設計限制或待補
能力；只有 corrected parity 和 targeted case 能裁決是否為產品問題。

## 3. Responsibility map

| 責任 | 現有 owner | 上游能力 | 決策 |
|---|---|---|---|
| real-time onset/end/切句 | `StreamingVAD` | faster-whisper offline Silero | 產品仍由 C 評估；上游 VAD 是獨立候選 |
| offline clip collection | 專案先切獨立 utterance | batched collect_chunks/clip timestamps | raw parity 不混用；integration 另測 |
| decode fallback | 未自行實作 | sequential temperature loop | B 保存 structured decision，研究 batched parity |
| slow/hallucination recovery | RMS normalize + resegment | compression/logprob/hallucination options | 保持兩層 trace，不先互相取代 |
| queue | 單一 Python FIFO worker | CT2 internal worker queue | worker 數增加不會自動讓單一呼叫變快 |
| batching | production 無 | batched feature stack + CT2 generate | 先以外部已切短句測完整性與 backlog |
| model lifecycle | D/E lifecycle | model constructor/destructor | B 不接手 Tray/lifecycle，只提供 load/worker成本 |
| diagnostics | session log 部分欄位 | Segment、TranscriptionInfo、generation scores | B1 先補 experiment result，再決定 production API |

## 4. CTranslate2 boundary

`WhisperModel(..., cpu_threads, num_workers)` 分別傳到 CT2 `intra_threads` 與 `inter_threads`。
上游說明只有多個 Python thread 同時呼叫 `transcribe()` 時，`num_workers>1` 才提供真正
平行，代價是更多記憶體。目前 ASR Input 只有一個 transcription worker，因此單獨提高
`num_workers` 不是有效的單句加速假設。

CT2 4.8.0 的 Whisper 公開：

- batched `features`／`prompts`；
- `generate(..., asynchronous=True)`；
- `num_workers` 與 `num_queued_batches`；
- beam/sampling/repetition/timestamp/no-speech generation options。

因此 B2 先比較 app queue、multi-utterance scheduler、CT2 internal queue 三層等待時間；
沒有 profiler 證據前不修改 CT2 kernel。

## 5. Corrected parity matrix

### P0 — Raw backend parity

- 同一批外部預切、`<30s` 的 16 kHz mono utterances；
- sequential/batched 都設 `vad_filter=False`；
- temperature 固定 `0.0`、`condition_on_previous_text=False`、
  `without_timestamps=True`；
- language、beam、prompt、hotwords、compute type、model revision 完全相同；
- 比較 raw output、segment coverage、determinism、latency、RTF、VRAM。

這組只回答 decode/backend 差異，不回答 built-in VAD 或 temperature fallback。

### P1 — Built-in VAD candidate

- 固定 backend/decode 與明確 `VadOptions`；
- VAD off、sequential VAD on、batched VAD on 分開；
- 報 speech coverage、漏段、boundary、下游文字與成本；
- gold 與裁決沿用 C，不以 Silero 自身 decision 當 truth。

### P2 — Fallback/internal patch

- sequential temperature schedule 作 reference；
- batched 1.2.1 現況與 experimental fallback patch 作 on/off；
- 保存每次 temperature、threshold、avg logprob、compression ratio、no-speech probability、
  adopted attempt；
- 使用 A Failure Core + targeted synthetic cases，不做無界 grid search。

### P3 — Multi-utterance throughput

- 使用相同外部 VAD segments；
- batch 1/2/4、length buckets、CT2 workers 分開改一項；
- 同時報 queue delay、完整性、P95、throughput、VRAM 與 OOM rollback。

## 6. B1 最小介面

先在 `experiments/benchmark/adapters/` 定義 detailed result，不直接破壞 production
`ASREngine.transcribe() -> str`：

- sample/run/config/environment ID；
- raw/processed output；
- segment start/end/tokens 與上游 diagnostics；
- decode attempt 與 product recovery attempt 分層；
- adopted result、exception/timeout 與 performance metrics。

等 A1 證明哪些 diagnostics 對產品故障定位必要，再擴充 production adapter。這避免 B0
為了取得資料就先改 D/E 正在整合的 lifecycle/event API。

## 7. 轉錄機制與對設計的影響（2026-12-09）

起因是 Harrison 2026-12-09 問 30 秒視窗是模型還是引擎的限制、VAD 要不要針對它設計（原話見
`docs/nightly/2026-12-09_gold改版與全log偵測/plan.md` B2）。版本：faster-whisper 1.2.1、CTranslate2 4.8.0（本機 `.venv`）。
以下行號是 `.venv/Lib/site-packages/faster_whisper/` 裡的檔案。

### 7.1 機制〔文件〕（讀原始碼）

- **30 秒視窗**：特徵抽取固定 `chunk_length=30`（`feature_extractor.py:10–17`），每個視窗用 `pad_or_trim` 補零或截到 3000 個 mel frame
  （`audio.py:111`，10 ms 一個 frame）。特徵抽取另外在音訊尾端補 160 個 sample（`feature_extractor.py:198`），所以剛好 30.0 秒的音訊是 3001 frame，會多出一個視窗
- **超過 30 秒怎麼接**（sequential，`transcribe.py:1157–1215`、`1034–1099`）：從 `seek` 取 3000 frame 轉一次；輸出以完整時間戳結尾就跳一整窗，
  否則跳到最後一個完整時間戳，沒轉完的尾巴在下一窗重轉。**不重疊、不投票**；前面的文字當下一窗的 prompt（`condition_on_previous_text` 預設開，本專案沒改）
- **prompt 的排法**（`get_prompt`，`transcribe.py:1532–1565`）：`<|startofprev|>` ＋ hotwords（最多 223 token）＋「前文」（最多最後 223 token）
  ＋ `<|startoftranscript|><|zh|><|transcribe|>`。`initial_prompt` 是放進「前文」的開頭（`transcribe.py:1140` 附近），
  所以對模型來說它就是「上一段說過的話」；本專案每段單獨轉，前文只有 `initial_prompt`，看不到上一段真正的內容
- **temperature fallback**：本專案用預設門檻 `compression_ratio_threshold=2.4`、`log_prob_threshold=-1.0`、`no_speech_threshold=0.6`
  （`transcribe.py:274–276`），溫度序列 0.0–1.0（`asr/whisper_fw.py`）；溫度超過 0.5 時前文會被清掉（`prompt_reset_on_temperature`）
- **時間戳**：本專案的呼叫沒有設 `without_timestamps`，所以有時間戳 token；`decode_summary` 記下的 `segments` 就是這些時間戳切出的句子，
  同一個視窗裡的句子共用 `avg_logprob`／`temperature`／`compression_ratio`（這三個值是整窗算的）

### 7.2 30 秒是模型還是引擎的限制〔實測〕

CPU（int8，8 threads）上把一段 5 秒的 gold 音訊用三種長度送進 CT2 的 encoder（`experiments/encoder_length_probe.py`），
**CT2 都接受、沒有報錯**；encoder 的時間跟長度成正比，但輸出變差：

| 送進 encoder 的長度 | encoder 時間（CPU） | 輸出 |
|---|---|---|
| 30 秒（3000 frame，正常） | 12.6 s | 跟正式 FW 一樣 |
| 15 秒 | 4.6 s | 兩個字變了 |
| 5 秒（不補零） | 1.4 s | 重複片段（迴圈）、出現簡體字 |

所以「一定要 30 秒」是**模型**的習性（訓練時每個視窗都補到 30 秒），引擎允許更短。縮短可以省 encoder 時間，代價是準確率；
GPU 上 encoder 佔一次轉錄的比例沒量（GPU 被別的專案佔用），補到 10–20 秒這類折衷值沒試。whisper.cpp 的 `audio_ctx` 是同一類做法〔推測〕依據：背景知識，沒查證

### 7.3 實際 log 裡的狀況〔實測〕（唯讀查 `history.sqlite3`）

- 有 decode 紀錄的採用嘗試 2,335 筆（2026-10-21 起）：一個視窗 2,313、兩個視窗 22
- **長度 ≥ 30 秒的 20 筆全部轉了兩個視窗**，第二窗只有 1–5 秒音訊；轉錄時間中位數 1.14 秒，單窗是 0.57 秒（兩倍）
- 超過 30 秒的原因：`StreamingVAD` 的強制切只數「語音」的 sample（`audio/streaming_vad.py` `_speech_samples`，約第 254 行），
  段落中間的停頓不算，所以整段可以到 37 秒。D31 之後 2,093 段裡有 26 段 ≥ 29.5 秒（1.2%）
- 2026-10-21 起 temperature 升溫的嘗試 17 筆

### 7.4 對設計的影響

| 現行設計 | 跟機制的關係 | 結論 |
|---|---|---|
| 強制切 30 秒（`max_segment_sec`） | 只數語音，整段常超過 30 秒，再加上尾端補的 160 sample，就會多一個視窗、轉錄時間加倍 | 要改：以整段長度（含停頓）算，上限略低於 30 秒〔建議〕，見任務池第 21 項 |
| 每段單獨轉、不帶前一段文字 | Whisper 長音訊本來就把前文當 prompt；本專案只給固定的 `initial_prompt` | 研究題：帶上一段文字（任務池第 17 項）。注意溫度 > 0.5 時前文會被清掉 |
| `initial_prompt`「繁體中文，台灣用語。」 | 模型把它當成上一段的話，會影響寫法 | gold v2 看到帶 prompt 的 FW 兩段都把「或者是」寫成「或是」，不帶 prompt 的沒有〔推測〕待聽音確認 |
| D14 絕對秒數門檻 1.5 秒 | 兩窗的段中位數 1.14 秒，離門檻比單窗近 | 修好強制切後兩窗段消失，這個風險跟著消失 |
| 短段補零到 30 秒 | 短段的 encoder 輸入大半是靜音 | 研究題：補到較短的長度（7.2）、或補前一段音訊當上下文（任務池第 18 項） |
| 接縫（D32 段尾刪節號） | 每段各轉，模型不知道後面還有話 | 研究題：接縫重疊與投票（任務池第 19、20 項）；FW 本身沒有這種機制 |

### 7.5 實驗：前一段文字接進 prompt〔實測 2026-12-09〕

`experiments/prev_prompt.py`。對照 Whisper 自己長音訊時把前一窗文字當 prompt 的做法：每段辨識時，現行 initial_prompt 後面接上
同一錄音前一段輸出的最後 40 字，跟現行 prompt 比。樣本：音訊裁判段（9.3 節）裡有前一段的，錯 50、乾淨 51；跟裁判聽到的文字比編輯距離；CPU int8。

| | 段數 | 前文較好／較差 | 編輯距離合計（現行 → 前文） |
|---|---|---|---|
| 全部 | 101 | 19／15 | 369 → 160 |
| 兩邊都沒走溫度退回 | 66 | 6／10 | 68 → 69 |

- 總量的下降幾乎都來自 1 秒以下、現行 prompt 會寫出幻覺的極短段（單段 150 → 2、30 → 0），前文把它拉回正常
- 一般段沒有收益（6 好 10 差，合計持平）；回吐 3 → 4 段，時間比 0.88（CPU 共用，只是旁證）
- 現況：D31（2026-11-20 起）把短於 1.5 秒的段併進下一段，之後 1,475 段裡短於 1.5 秒的只剩 61 段（4%，停頓超過 3 秒單獨送出的）。
  前文能幫的情境大多已被 D31 消掉
- 判斷：不採用。重議條件：短段又變多（例如改了 D31），或極短段的幻覺在新 log 裡重新出現

### 7.6 接縫錯誤有多常見〔實測 2026-12-09〕

`experiments/seam_stats.py`。D31 之後（2026-10-26 起）同一錄音相鄰兩個保留段的接縫：

| 接縫 | 數量 | 前段結尾「…」 | 後段開頭重複前段結尾 ≥ 2 字 |
|---|---|---|---|
| 停頓處 | 1,455 | 530（36.4%） | 8（0.5%） |
| 緊接（< 0.1 秒，強制切） | 8 | 1 | 0 |

- 8 個重複逐一看過（只在本機，不進 repo）：全是停頓 0.3–10 秒後 Harrison 自己重講一個詞，不是辨識重複
- 「…」是 Whisper 判斷句子沒講完，已由 D32 在接起時改成「，」；不是漏字
- 強制切的接縫幾乎不存在（D33 上線前也只有 8 個），加上同晚的強制切點改動（D33「切點」），強制切又落在停頓處
- 判斷：接縫重疊加投票（燈塔 2 延伸例）在現行切段下沒有目標錯誤，不做。重議條件：改成固定長度切段，或長段（≥ 25 秒）變多
- 切在句尾能不能靠多等一下（TODO 階段 3 第 19 項）〔實測 2026-12-09，`experiments/seam_stats.py` 同一批接縫依停頓長短分組〕：前段結尾是「…」的比例
  停頓 0.4–1 秒約 42%、1–2 秒 34–42%、2–5 秒 33–36%、5 秒以上仍有 26%；句號類 21–36%，看不出隨停頓變長而增加。
  FW 的「…」跟停頓長短無關，拉長靜音門檻不會讓切點變成句尾；要判句尾得看文字（D32 現在就是看文字補救）
