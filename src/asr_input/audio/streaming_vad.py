"""Real-time streaming VAD using Silero VAD v5.

Processes audio chunk-by-chunk and fires a callback when a complete speech
segment is detected (i.e., speech followed by sufficient silence).
"""

from __future__ import annotations

import sys
from collections.abc import Callable

import numpy as np

from asr_input.audio.events import VADDecisionEvent
from asr_input.audio.vad_backend import VadModel, as_vad_model


class StreamingVAD:
    """Feed audio chunks in; get speech segments out via callback.

    Silero VAD v5 expects 512-sample chunks at 16 kHz (32 ms each).
    We accept arbitrary chunk sizes from the microphone and internally
    buffer/split them into 512-sample windows for the model.

    Silence trigger ramps linearly from silence_trigger_ms down to
    silence_min_ms between ramp_start_sec and ramp_end_sec of accumulated
    speech, in 100ms steps.

    A segment shorter than min_segment_sec is not cut at the silence trigger:
    it keeps accumulating and merges into the next speech, unless the silence
    reaches hold_max_gap_ms (then it is emitted alone). Merging short segments
    into the next one was closer to the reference than cutting them
    (TODO 階段 3 第 18 項, D31). 0 disables it.
    """

    SILERO_CHUNK_SAMPLES = 512  # 32 ms at 16 kHz

    def __init__(
        self,
        on_speech_segment: Callable[[np.ndarray, list[float]], None],
        sample_rate: int = 16000,
        threshold: float = 0.5,
        min_speech_ms: int = 250,
        silence_trigger_ms: int = 1000,
        silence_min_ms: int = 300,
        ramp_start_sec: float = 10.0,
        ramp_end_sec: float = 25.0,
        speech_pad_ms: int = 100,
        max_segment_sec: float = 30.0,
        min_energy: float = 0.005,
        min_segment_sec: float = 0.0,
        hold_max_gap_ms: int = 3000,
        max_total_sec: float = 0.0,
        cap_search_sec: float = 0.0,
        verbose: bool = False,
        on_decision_event: Callable[[VADDecisionEvent], None] | None = None,
    ) -> None:
        self._on_speech_segment = on_speech_segment
        self._sample_rate = sample_rate
        self._threshold = threshold
        self._min_speech_samples = int(min_speech_ms * sample_rate / 1000)
        self._silence_trigger_ms = silence_trigger_ms
        self._silence_min_ms = silence_min_ms
        self._ramp_start_samples = int(ramp_start_sec * sample_rate)
        self._ramp_end_samples = int(ramp_end_sec * sample_rate)
        self._speech_pad_samples = int(speech_pad_ms * sample_rate / 1000)
        self._max_segment_samples = int(max_segment_sec * sample_rate)
        # Cap on the whole segment, pauses included (0 = off). `max_segment_sec` counts speech
        # only, so a segment with pauses could pass 30 s and cost Whisper a second window
        # (docs/faster-whisper-source-map.md §7.3).
        self._max_total_samples = int(max_total_sec * sample_rate)
        # D33 cut point: look back this far for the quietest window instead of cutting mid-word
        self._cap_search_windows = int(cap_search_sec * sample_rate / self.SILERO_CHUNK_SAMPLES)
        self._min_energy = min_energy
        self._min_segment_samples = int(min_segment_sec * sample_rate)
        self._hold_max_gap_samples = int(hold_max_gap_ms * sample_rate / 1000)
        self._holding = False
        self._verbose = verbose
        self._on_decision_event = on_decision_event
        self._total_fed_samples = 0

        self._model: VadModel | None = None

        # Buffering state
        self._pending: np.ndarray = np.array([], dtype=np.float32)
        self._speech_buf: list[np.ndarray] = []
        self._speech_probs: list[float] = []
        self._in_speech = False
        self._silence_samples = 0
        self._speech_samples = 0
        # Pre-speech ring buffer for padding
        self._pre_buf: list[np.ndarray] = []
        self._pre_buf_samples = 0
        self._pre_probs: list[float] = []
        self._segment_count = 0

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    @property
    def current_speech_sec(self) -> float:
        return self._speech_samples / self._sample_rate if self._in_speech else 0.0

    @property
    def pause_progress(self) -> float:
        """How far the current pause is toward cutting the segment, 0.0 to 1.0 (read-only).

        0 while speaking or outside a segment. The target is the silence trigger, or the
        merge gap (`min_segment_sec` hold) when the segment so far is too short to cut; for
        the overlay, which dims the waveform as a pause approaches the cut (roadmap D 線).
        """
        if not self._in_speech or self._silence_samples <= 0:
            return 0.0
        kept = sum(len(w) for w in self._speech_buf) - max(
            0, self._silence_samples - self._speech_pad_samples
        )
        if self._holding or (self._min_speech_samples <= kept < self._min_segment_samples):
            target = self._hold_max_gap_samples
        else:
            target = self._current_silence_trigger()
        return min(1.0, self._silence_samples / max(1, target))

    def load(self, model) -> None:
        """Accept a `VadModel` backend, or a bare torch JIT model for callers
        that still hand over `torch.hub.load(...)` output directly."""
        self._model = as_vad_model(model)

    def reset(self) -> None:
        """Reset state for a new streaming session."""
        self._pending = np.array([], dtype=np.float32)
        self._speech_buf.clear()
        self._speech_probs.clear()
        self._in_speech = False
        self._holding = False
        self._silence_samples = 0
        self._speech_samples = 0
        self._pre_buf.clear()
        self._pre_buf_samples = 0
        self._pre_probs.clear()
        self._total_fed_samples = 0
        self._segment_count = 0
        if self._model is not None:
            self._model.reset_states()

    def feed(self, chunk: np.ndarray) -> None:
        """Feed an audio chunk from the microphone. May trigger callback."""
        if self._model is None:
            raise RuntimeError("StreamingVAD not loaded.")

        flat = chunk.flatten().astype(np.float32)
        self._total_fed_samples += len(flat)
        self._pending = np.concatenate([self._pending, flat])

        while len(self._pending) >= self.SILERO_CHUNK_SAMPLES:
            window = self._pending[: self.SILERO_CHUNK_SAMPLES]
            self._pending = self._pending[self.SILERO_CHUNK_SAMPLES :]
            self._process_window(window)

    def flush(self) -> None:
        """Flush any remaining speech at end of session."""
        if self._in_speech and self._speech_buf:
            self._emit_segment()
        if len(self._pending):
            start = self._total_fed_samples - len(self._pending)
            rms = float(np.sqrt(np.mean(self._pending**2)))
            self._emit_decision_event(
                "discard",
                start,
                self._total_fed_samples,
                "unprocessed_tail_below_silero_window",
                rms,
                [],
            )
            self._pending = np.array([], dtype=np.float32)

    @staticmethod
    def resegment(
        audio: np.ndarray,
        probs: list[float],
        silence_trigger_ms: int,
        sample_rate: int = 16000,
        threshold: float = 0.5,
        min_speech_ms: int = 250,
        speech_pad_ms: int = 100,
        min_energy: float = 0.005,
    ) -> list[np.ndarray]:
        """Re-segment audio using pre-computed VAD probabilities.

        Replays the same state-machine logic with a different silence threshold.
        No model needed — works purely from the stored prob sequence.
        """
        collected: list[np.ndarray] = []

        def _collect(seg: np.ndarray, _probs: list[float]) -> None:
            collected.append(seg)

        chunk_size = StreamingVAD.SILERO_CHUNK_SAMPLES
        vad = StreamingVAD(
            on_speech_segment=_collect,
            sample_rate=sample_rate,
            threshold=threshold,
            min_speech_ms=min_speech_ms,
            silence_trigger_ms=silence_trigger_ms,
            silence_min_ms=silence_trigger_ms,
            speech_pad_ms=speech_pad_ms,
            max_segment_sec=len(audio) / sample_rate + 1,
            min_energy=min_energy,
        )

        n_chunks = len(probs)
        for i in range(n_chunks):
            start = i * chunk_size
            end = min(start + chunk_size, len(audio))
            if start >= len(audio):
                break
            window = audio[start:end]
            if len(window) < chunk_size:
                window = np.pad(window, (0, chunk_size - len(window)))
            vad._apply_vad_decision(probs[i], window)
        vad.flush()

        return collected

    def _current_silence_trigger(self) -> int:
        """Return the effective silence trigger based on how long speech has accumulated.

        Linear ramp from silence_trigger_ms to silence_min_ms between
        ramp_start and ramp_end, quantized to 100ms steps.
        """
        if self._speech_samples <= self._ramp_start_samples:
            ms = self._silence_trigger_ms
        elif self._speech_samples >= self._ramp_end_samples:
            ms = self._silence_min_ms
        else:
            ramp_range = self._ramp_end_samples - self._ramp_start_samples
            progress = (self._speech_samples - self._ramp_start_samples) / ramp_range
            delta = self._silence_min_ms - self._silence_trigger_ms
            ms = self._silence_trigger_ms + progress * delta
        ms = round(ms / 100) * 100
        return int(ms * self._sample_rate / 1000)

    def _status_line(self, text: str) -> None:
        """Overwrite the current line with a status message (no newline)."""
        sys.stdout.write(f"\r  {text:<72}")
        sys.stdout.flush()

    def _clear_status(self) -> None:
        """Clear the status line before printing a result."""
        sys.stdout.write("\r" + " " * 76 + "\r")
        sys.stdout.flush()

    def _process_window(self, window: np.ndarray) -> None:
        prob = self._model(window, self._sample_rate)
        self._apply_vad_decision(prob, window)

    def _apply_vad_decision(self, prob: float, window: np.ndarray) -> None:
        is_speech = prob >= self._threshold

        if is_speech:
            if not self._in_speech:
                self._in_speech = True
                self._silence_samples = 0
                self._speech_samples = 0
                if self._pre_buf:
                    self._speech_buf.extend(self._pre_buf)
                    self._speech_probs.extend(self._pre_probs)
                    self._pre_buf.clear()
                    self._pre_buf_samples = 0
                    self._pre_probs.clear()
            self._speech_buf.append(window)
            self._speech_probs.append(prob)
            self._speech_samples += len(window)
            self._silence_samples = 0

            if self._verbose and self._speech_samples % (self._sample_rate // 2) < len(window):
                speech_sec = self._speech_samples / self._sample_rate
                trigger_ms = self._current_silence_trigger() * 1000 // self._sample_rate
                self._status_line(f"[語音] {speech_sec:.1f}s | 門檻 {trigger_ms}ms")

            if self._over_total():
                self._emit_capped()
            elif self._speech_samples >= self._max_segment_samples:
                self._emit_segment("上限")
        else:
            if self._in_speech:
                self._speech_buf.append(window)
                self._speech_probs.append(prob)
                self._silence_samples += len(window)
                trigger = self._current_silence_trigger()

                if self._verbose and self._silence_samples % (self._sample_rate // 4) < len(window):
                    speech_sec = self._speech_samples / self._sample_rate
                    silence_ms = self._silence_samples * 1000 // self._sample_rate
                    trigger_ms = trigger * 1000 // self._sample_rate
                    self._status_line(
                        f"[語音] {speech_sec:.1f}s | [靜音] {silence_ms}/{trigger_ms}ms"
                    )

                if self._silence_samples >= trigger and not self._hold_short_segment():
                    self._emit_segment("靜音")
                elif self._over_total():
                    self._emit_capped()
            else:
                self._pre_buf.append(window)
                self._pre_buf_samples += len(window)
                self._pre_probs.append(prob)
                while self._pre_buf_samples > self._speech_pad_samples and len(self._pre_buf) > 1:
                    removed = self._pre_buf.pop(0)
                    self._pre_buf_samples -= len(removed)
                    self._pre_probs.pop(0)

    def _over_total(self) -> bool:
        if not self._max_total_samples:
            return False
        return sum(len(w) for w in self._speech_buf) >= self._max_total_samples

    def _emit_capped(self) -> None:
        """D33 cut. With `cap_search_sec`, cut after the quietest window of the last few seconds
        (lowest 3-window mean VAD probability, then lowest RMS) and carry the rest over as the
        start of the next segment, so the forced cut lands in a pause rather than mid-word."""
        n = len(self._speech_buf)
        win = self._cap_search_windows
        if win <= 0 or n <= win:
            self._emit_segment("上限")
            return
        probs = self._speech_probs
        lo = n - win

        def key(i: int) -> tuple[float, float]:
            near = probs[max(lo, i - 1) : i + 2]
            w = self._speech_buf[i]
            return (sum(near) / len(near), float(np.sqrt(np.mean(w**2))) if len(w) else 0.0)

        cut = min(range(lo, n - 1), key=key) + 1
        tail_buf = self._speech_buf[cut:]
        tail_probs = self._speech_probs[cut:]
        del self._speech_buf[cut:]
        del self._speech_probs[cut:]
        hold_back = sum(len(w) for w in tail_buf)
        self._silence_samples = 0
        self._emit_segment("上限", hold_back=hold_back)
        if not tail_buf:
            return
        self._in_speech = True
        self._speech_buf.extend(tail_buf)
        self._speech_probs.extend(tail_probs)
        self._speech_samples = sum(
            len(w) for w, p in zip(tail_buf, tail_probs, strict=True) if p >= self._threshold
        )
        silence = 0
        for w, p in zip(reversed(tail_buf), reversed(tail_probs), strict=True):
            if p >= self._threshold:
                break
            silence += len(w)
        self._silence_samples = silence

    def _hold_short_segment(self) -> bool:
        """True while a would-be segment is too short to cut and the pause is
        still short enough to merge it with the next speech."""
        if self._silence_samples >= self._hold_max_gap_samples:
            return False
        kept = sum(len(w) for w in self._speech_buf) - max(
            0, self._silence_samples - self._speech_pad_samples
        )
        if kept >= self._min_segment_samples:
            return False
        # Only hold what would have been emitted; noise and clicks are still discarded.
        if kept < self._min_speech_samples:
            return False
        audio = np.concatenate(self._speech_buf)[:kept]
        if float(np.sqrt(np.mean(audio**2))) < self._min_energy:
            return False
        if not self._holding:
            self._holding = True
            end = self._total_fed_samples - len(self._pending)
            end -= max(0, self._silence_samples - self._speech_pad_samples)
            self._emit_decision_event("hold", max(0, end - kept), end, "short_segment", 0.0, [])
        return True

    def _emit_segment(self, reason: str = "", hold_back: int = 0) -> None:
        if not self._speech_buf:
            self._in_speech = False
            return

        audio = np.concatenate(self._speech_buf)
        probs = list(self._speech_probs)

        if self._silence_samples > self._speech_pad_samples:
            trim = self._silence_samples - self._speech_pad_samples
            audio = audio[: len(audio) - trim]
            trim_chunks = trim // self.SILERO_CHUNK_SAMPLES
            if trim_chunks > 0:
                probs = probs[: len(probs) - trim_chunks]

        processed_end = self._total_fed_samples - len(self._pending) - hold_back
        end_sample = processed_end - max(0, self._silence_samples - self._speech_pad_samples)
        start_sample = max(0, end_sample - len(audio))
        rms = float(np.sqrt(np.mean(audio**2))) if len(audio) else 0.0

        if len(audio) >= self._min_speech_samples:
            if rms >= self._min_energy:
                self._segment_count += 1
                if self._verbose:
                    seg_sec = len(audio) / self._sample_rate
                    self._clear_status()
                    print(
                        f"  [切句] #{self._segment_count} {seg_sec:.1f}s ({reason}) → 辨識中...",
                        flush=True,
                    )
                self._emit_decision_event("emit", start_sample, end_sample, reason, rms, probs)
                self._on_speech_segment(audio, probs)
            elif self._verbose:
                self._clear_status()
                print(
                    f"  [捨棄] 低能量 RMS={rms:.4f}",
                    flush=True,
                )
            else:
                self._emit_decision_event(
                    "discard", start_sample, end_sample, "low_energy", rms, probs
                )
        else:
            self._emit_decision_event("discard", start_sample, end_sample, "too_short", rms, probs)

        self._speech_buf.clear()
        self._speech_probs.clear()
        self._in_speech = False
        self._holding = False
        self._silence_samples = 0
        self._speech_samples = 0
        self._pre_buf.clear()
        self._pre_buf_samples = 0
        self._pre_probs.clear()

    def _emit_decision_event(
        self,
        kind: str,
        start_sample: int,
        end_sample: int,
        reason: str,
        rms: float,
        probabilities: list[float],
    ) -> None:
        if self._on_decision_event is None:
            return
        self._on_decision_event(
            VADDecisionEvent(
                kind=kind,
                start_sample=start_sample,
                end_sample=end_sample,
                reason=reason,
                rms=rms,
                probability_count=len(probabilities),
                probability_min=min(probabilities) if probabilities else None,
                probability_max=max(probabilities) if probabilities else None,
                probability_mean=(
                    sum(probabilities) / len(probabilities) if probabilities else None
                ),
            )
        )
