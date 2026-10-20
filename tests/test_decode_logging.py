"""解碼副產品（avg_logprob、temperature 等）跟著每次嘗試存進 log。

背景：`docs/error-labels-plan.md` 第 3、7 節，avg_logprob 與退回取樣能分開錯誤與正常短段；
faster-whisper 解碼時本來就算出這些值，存下來不增加推論。
"""

from types import SimpleNamespace

import numpy as np

from asr_input.asr.whisper_fw import WhisperFWEngine, decode_summary
from asr_input.streaming import StreamingSession


def fake_segment(text, start, end, avg_logprob, temperature):
    return SimpleNamespace(
        text=text,
        start=start,
        end=end,
        tokens=[1, 2, 3],
        avg_logprob=avg_logprob,
        compression_ratio=1.234567,
        no_speech_prob=0.0,
        temperature=temperature,
    )


class FakeWhisperModel:
    def __init__(self, segments):
        self._segments = segments

    def transcribe(self, audio, **kwargs):
        return iter(self._segments), None


def test_whisper_engine_keeps_decode_summary():
    engine = WhisperFWEngine()
    engine._model = FakeWhisperModel(
        [fake_segment("一", 0.0, 0.5, -0.3, 0.0), fake_segment("二", 0.5, 1.1, -1.2, 0.4)]
    )

    text = engine.transcribe(np.zeros(16000, dtype=np.float32))

    assert text == "一二"
    segs = engine.last_decode["segments"]
    assert [s["avg_logprob"] for s in segs] == [-0.3, -1.2]
    assert [s["temperature"] for s in segs] == [0.0, 0.4]
    assert segs[1]["end"] == 1.1
    assert segs[0]["tokens"] == 3


def test_decode_summary_of_empty_output():
    assert decode_summary([]) == {"segments": []}


class DecodingEngine:
    last_decode = {"segments": [{"avg_logprob": -0.5, "temperature": 0.0}]}

    def transcribe(self, audio, sample_rate=16000):
        return "你好"


class PassThroughPipeline:
    def run(self, text):
        return text


class FakeVADModel:
    def reset_states(self):
        pass


def test_streaming_attempt_records_decode():
    session = StreamingSession(
        engine=DecodingEngine(),
        pipeline=PassThroughPipeline(),
        vad_model=FakeVADModel(),
        sample_rate=16000,
    )
    audio = np.full(16000, 0.1, dtype=np.float32)
    session.start_from_segments([(audio, [0.9])])
    session.stop()

    attempt = session.segment_stats[0]["attempts"][0]
    assert attempt["decode"] == DecodingEngine.last_decode


def test_engine_without_decode_adds_nothing():
    class PlainEngine:
        def transcribe(self, audio, sample_rate=16000):
            return "你好"

    session = StreamingSession(
        engine=PlainEngine(),
        pipeline=PassThroughPipeline(),
        vad_model=FakeVADModel(),
        sample_rate=16000,
    )
    session.start_from_segments([(np.full(16000, 0.1, dtype=np.float32), [0.9])])
    session.stop()

    assert "decode" not in session.segment_stats[0]["attempts"][0]
