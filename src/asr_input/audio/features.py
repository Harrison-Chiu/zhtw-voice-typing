"""Cheap per-segment audio features, stored with each segment for later error analysis.

Numpy only: no librosa (its import pulls in numba) and no torch (D13), so this can run in the
transcription worker. Each feature targets a failure type in docs/error-labels-plan.md
section 7.2; whether any of them separates errors is measured by
`experiments/feature_cost.py` and the feature analysis, not assumed here.
"""

from __future__ import annotations

import numpy as np

FRAME_SEC = 0.025
HOP_SEC = 0.010
ABS_FLOOR_DB = -50.0  # frame energy of RMS ~0.003


def _frames(audio: np.ndarray, sr: int) -> np.ndarray:
    n = int(FRAME_SEC * sr)
    hop = int(HOP_SEC * sr)
    if len(audio) < n:
        audio = np.pad(audio, (0, n - len(audio)))
    count = 1 + (len(audio) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(count)[:, None]
    return audio[idx]


def _db(x: np.ndarray) -> np.ndarray:
    return 10 * np.log10(np.maximum(x, 1e-12))


def frame_energy_db(audio: np.ndarray, sr: int) -> np.ndarray:
    return _db(np.mean(_frames(audio, sr) ** 2, axis=1))


def basic_features(audio: np.ndarray, sr: int = 16000) -> dict:
    """Energy, level and clipping features; well under a millisecond per second of audio."""
    audio = np.asarray(audio, dtype=np.float32)
    energy = frame_energy_db(audio, sr)
    floor = float(np.percentile(energy, 10))
    top = float(np.percentile(energy, 90))
    # Thresholds are relative to the segment's own loud frames, so they do not depend on
    # microphone gain; a VAD-cut segment is mostly speech, so a noise-floor-relative
    # threshold counted almost nothing. ABS_FLOOR_DB keeps silence and faint noise at zero.
    # Picked on 87 labelled short segments by how well syllables track the character count
    # of non-hallucinated text (Spearman 0.79; 0.08 for the noise-floor version), not by
    # how well they separate errors (docs/nightly/2026-10-20_特徵蒐集/progress.md).
    loud = float(np.percentile(energy, 95))
    voiced = energy > max(loud - 20, ABS_FLOOR_DB)
    syllables = _count_peaks(energy, max(loud - 15, ABS_FLOOR_DB), prominence_db=3, min_gap=10)
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    rms = float(np.sqrt(np.mean(audio**2))) if len(audio) else 0.0
    return {
        "voiced_sec": round(float(voiced.sum()) * HOP_SEC, 3),
        "syllables": syllables,
        "snr_db": round(top - floor, 2),
        "clip_ratio": round(float(np.mean(np.abs(audio) >= 0.99)), 5) if len(audio) else 0.0,
        "crest": round(peak / rms, 2) if rms > 0 else 0.0,
    }


def spectral_features(audio: np.ndarray, sr: int = 16000) -> dict:
    """Spectral flatness and high-band share over voiced frames (noise vs speech)."""
    frames = _frames(np.asarray(audio, dtype=np.float32), sr)
    power = np.abs(np.fft.rfft(frames * np.hanning(frames.shape[1]), axis=1)) ** 2 + 1e-12
    energy = _db(power.mean(axis=1))
    loud = energy > np.percentile(energy, 50)
    p = power[loud] if loud.any() else power
    flatness = np.exp(np.mean(np.log(p), axis=1)) / np.mean(p, axis=1)
    freqs = np.fft.rfftfreq(frames.shape[1], 1 / sr)
    high = p[:, freqs >= 4000].sum(axis=1) / p.sum(axis=1)
    return {
        "flatness": round(float(np.median(flatness)), 4),
        "high_band": round(float(np.median(high)), 4),
    }


def pitch_features(audio: np.ndarray, sr: int = 16000) -> dict:
    """Share of loud frames with a clear 70–400 Hz periodicity (voiced speech vs breath/noise)."""
    audio = np.asarray(audio, dtype=np.float32)
    n = int(0.04 * sr)
    hop = int(HOP_SEC * sr)
    if len(audio) < n:
        return {"pitched_ratio": 0.0}
    count = 1 + (len(audio) - n) // hop
    frames = audio[np.arange(n)[None, :] + hop * np.arange(count)[:, None]]
    energy = _db(np.mean(frames**2, axis=1))
    frames = frames[energy > np.percentile(energy, 50)]
    if len(frames) == 0:  # constant level, e.g. digital silence
        return {"pitched_ratio": 0.0}
    frames = frames - frames.mean(axis=1, keepdims=True)
    spec = np.fft.rfft(frames, 2 * n, axis=1)
    ac = np.fft.irfft(np.abs(spec) ** 2, axis=1)[:, :n]
    lo, hi = sr // 400, sr // 70
    norm = ac[:, lo:hi].max(axis=1) / np.maximum(ac[:, 0], 1e-12)
    return {"pitched_ratio": round(float(np.mean(norm > 0.5)), 3)}


def _count_peaks(x: np.ndarray, threshold: float, prominence_db: float, min_gap: int) -> int:
    """Energy peaks above threshold (syllable nuclei).

    Two neighbouring peaks count separately only when they are at least min_gap frames apart
    and the energy dips by prominence_db below both between them; otherwise the higher one
    stands for the pair.
    """
    if len(x) < 3:
        return 0
    s = np.convolve(x, np.ones(5) / 5, mode="same")
    cand = np.where((s[1:-1] > s[:-2]) & (s[1:-1] >= s[2:]) & (s[1:-1] > threshold))[0] + 1
    kept: list[int] = []
    for i in cand:
        if not kept:
            kept.append(i)
            continue
        dip = s[kept[-1] : i].min()
        if i - kept[-1] >= min_gap and min(s[i], s[kept[-1]]) - dip >= prominence_db:
            kept.append(i)
        elif s[i] > s[kept[-1]]:
            kept[-1] = i
    return len(kept)
