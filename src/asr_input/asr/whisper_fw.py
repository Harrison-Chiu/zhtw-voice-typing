"""faster-whisper engine implementation.

Unlike Qwen3-ASR (whose `context` is inert for script), Whisper's `initial_prompt`
biases output script AND punctuation: a short Traditional prompt with full-width
punctuation yields native Traditional output with punctuation. See
`experiments/experiment_whisper_prompt.py`.
"""

import numpy as np

from asr_input.asr.base import ASREngine


def decode_summary(segments) -> dict:
    """Per-segment values faster-whisper computes anyway; keeping them costs no inference.

    avg_logprob and the fallback temperature separate errors from clean short segments
    (docs/error-labels-plan.md section 3); the rest is kept for later analysis.
    """
    return {
        "segments": [
            {
                "start": round(seg.start, 2),
                "end": round(seg.end, 2),
                "avg_logprob": round(seg.avg_logprob, 4),
                "temperature": seg.temperature,
                "compression_ratio": round(seg.compression_ratio, 3),
                "no_speech_prob": round(seg.no_speech_prob, 4),
                "tokens": len(seg.tokens),
            }
            for seg in segments
        ]
    }


class _NBestModel:
    """Wraps the CTranslate2 Whisper model and asks beam calls for their other finished beams.

    faster-whisper reads only `sequences_ids[0]`, so its own text path is unchanged; the
    other hypotheses are kept for candidates (B9). Sampling calls (temperature fallback)
    already return several samples and are only recorded, not altered.
    """

    def __init__(self, inner, n: int) -> None:
        self._inner = inner
        self._n = n
        self.calls: list[dict] = []

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def generate(self, features, prompts, **kw):
        beam = "num_hypotheses" not in kw and kw.get("beam_size", 1) > 1
        if beam:
            kw["num_hypotheses"] = min(self._n, kw["beam_size"])
        res = self._inner.generate(features, prompts, **kw)
        try:
            self.calls.append({"beam": beam, "seqs": [list(x) for x in res[0].sequences_ids]})
        except Exception:
            pass
        return res


def alternatives_from_calls(calls: list[dict], raw: str, text_of, limit: int) -> list[str]:
    """Whole-segment alternative texts: each window's other hypotheses swapped into `raw`.

    Empty when a window fell back to sampling: the adopted text is then a sample, and the
    beam's alternatives are for a text that was not used.
    """
    if not calls or any(not c["beam"] for c in calls):
        return []
    out: list[str] = []
    for c in calls:
        texts = [text_of(seq) for seq in c["seqs"]]
        best = texts[0] if texts else ""
        if not best or best not in raw:
            continue
        for t in texts[1:]:
            alt = raw.replace(best, t, 1).strip() if t else ""
            if alt and alt != raw and alt not in out:
                out.append(alt)
    return out[:limit]


class WhisperFWEngine(ASREngine):
    def __init__(
        self,
        model_id: str = "large-v3-turbo",
        device: str = "cuda",
        compute_type: str = "float16",
        language: str | None = "zh",
        initial_prompt: str = "繁體中文，台灣用語。",
        hotwords: str | None = None,
        beam_size: int = 5,
        temperature: float | list[float] | tuple[float, ...] = (0.0, 0.2, 0.4, 0.6, 0.8, 1.0),
        candidates: int = 0,
    ) -> None:
        self.model_id = model_id
        self.device = device
        self.compute_type = compute_type
        self.language = language
        self.initial_prompt = initial_prompt
        self.hotwords = hotwords
        self.beam_size = beam_size
        self.temperature = temperature
        self.candidates = max(0, int(candidates))
        self._model = None
        self._nbest: _NBestModel | None = None
        self._tokenizer = None
        self.last_alternatives: list[str] = []

    def load(self) -> None:
        from faster_whisper import WhisperModel

        self._model = WhisperModel(
            self.model_id,
            device=self.device,
            compute_type=self.compute_type,
        )
        if self.candidates > 1:
            try:
                from faster_whisper.tokenizer import Tokenizer

                self._tokenizer = Tokenizer(
                    self._model.hf_tokenizer, True, task="transcribe", language=self.language
                )
                self._nbest = _NBestModel(self._model.model, self.candidates)
                self._model.model = self._nbest
            except Exception as exc:  # candidates are optional; transcription must not break
                print(f"候選字停用：{type(exc).__name__}: {exc}", flush=True)
                self._nbest = None

    def transcribe(self, audio: np.ndarray, sample_rate: int = 16000) -> str:
        if self._model is None:
            raise RuntimeError("Model not loaded. Call load() first.")

        self.last_decode = None
        self.last_alternatives = []
        if self._nbest is not None:
            self._nbest.calls = []
        segments, _ = self._model.transcribe(
            audio.astype(np.float32),
            language=self.language,
            beam_size=self.beam_size,
            temperature=self.temperature,
            initial_prompt=self.initial_prompt or None,
            hotwords=self.hotwords or None,
        )
        segments = list(segments)
        self.last_decode = decode_summary(segments)
        raw = "".join(seg.text for seg in segments).strip()
        if self._nbest is not None:
            try:
                eot = self._tokenizer.eot
                self.last_alternatives = alternatives_from_calls(
                    self._nbest.calls,
                    raw,
                    lambda seq: self._tokenizer.decode([t for t in seq if t < eot]).strip(),
                    self.candidates - 1,
                )
            except Exception:
                self.last_alternatives = []
        return raw

    def unload(self) -> None:
        if self._model is not None:
            self._nbest = None
            del self._model
            self._model = None
