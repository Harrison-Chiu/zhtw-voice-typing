"""每段的低成本音訊特徵（asr_input.audio.features）與它在串流 log 裡的位置。

背景：`docs/error-labels-plan.md` 7.2；成本見 `experiments/feature_cost.py`（2026-10-20，約轉錄時間的 4%）。
"""

import numpy as np

from asr_input.audio import features as af
from asr_input.streaming import StreamingSession

SR = 16000


def bursts(n: int, on_sec: float = 0.15, off_sec: float = 0.15, freq: float = 200.0):
    """n 個像音節的短音，中間隔靜音，底下墊一點雜訊。"""
    rng = np.random.default_rng(0)
    t = np.arange(int(on_sec * SR)) / SR
    tone = 0.3 * np.sin(2 * np.pi * freq * t) * np.hanning(len(t))
    gap = np.zeros(int(off_sec * SR))
    audio = np.concatenate([np.concatenate([gap, tone]) for _ in range(n)] + [gap])
    return (audio + 0.001 * rng.standard_normal(len(audio))).astype(np.float32)


def test_syllable_estimate_counts_bursts():
    assert af.basic_features(bursts(5))["syllables"] == 5


def test_silence_has_no_voiced_frames():
    noise = (0.001 * np.random.default_rng(1).standard_normal(SR)).astype(np.float32)
    basic = af.basic_features(noise)
    assert basic["syllables"] == 0
    assert basic["voiced_sec"] < 0.1


def test_clipping_and_pitch():
    audio = bursts(3)
    clipped = np.clip(audio * 10, -1, 1)
    assert af.basic_features(clipped)["clip_ratio"] > af.basic_features(audio)["clip_ratio"]
    assert af.pitch_features(audio)["pitched_ratio"] > 0.5
    noise = (0.3 * np.random.default_rng(2).standard_normal(SR)).astype(np.float32)
    assert af.pitch_features(noise)["pitched_ratio"] < 0.2
    assert af.spectral_features(noise)["flatness"] > af.spectral_features(audio)["flatness"]


def test_very_short_audio_does_not_fail():
    tiny = np.zeros(100, dtype=np.float32)
    assert af.basic_features(tiny)["syllables"] == 0
    assert af.pitch_features(tiny) == {"pitched_ratio": 0.0}
    af.spectral_features(tiny)


class Engine:
    def transcribe(self, audio, sample_rate=16000):
        return "你好"


class Pipeline:
    def run(self, text):
        return text


class VAD:
    def reset_states(self):
        pass


def run_session(**kwargs):
    session = StreamingSession(engine=Engine(), pipeline=Pipeline(), vad_model=VAD(), **kwargs)
    session.start_from_segments([(bursts(4), [0.9])])
    session.stop()
    return session.segment_stats[0]


def test_streaming_segment_records_features():
    stat = run_session()
    assert stat["audio_features"]["syllables"] == 4
    assert {"voiced_sec", "snr_db", "flatness", "pitched_ratio"} <= stat["audio_features"].keys()


def test_streaming_features_can_be_turned_off():
    assert "audio_features" not in run_session(audio_features=False)
