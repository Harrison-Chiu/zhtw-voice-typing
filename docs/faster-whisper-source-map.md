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
