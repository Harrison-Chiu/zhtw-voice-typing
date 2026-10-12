"""CLI recordings go into the same history database the tray writes."""

import json
import sqlite3

import numpy as np
import pytest

from asr_input.main import build_pipeline, capture_and_transcribe
from asr_input.output.history_store import HistoryStore


class FakeSource:
    def __init__(self, audio):
        self.audio = audio

    def start(self):
        pass

    def stop(self):
        return self.audio


class FakeEngine:
    def __init__(self, text="", error=None):
        self.text = text
        self.error = error

    def transcribe(self, audio, sample_rate):
        if self.error:
            raise self.error
        return self.text


def make_pipeline():
    config = {"processing": {"opencc_config": "s2t"}, "output": {"method": "none"}}
    return build_pipeline(config, include_output=False)


def rows(store, sql):
    with sqlite3.connect(store.path) as connection:
        return connection.execute(sql).fetchall()


def test_cli_job_is_completed_with_one_segment_and_audio(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")
    audio = np.zeros(8000, dtype=np.float32)

    result = capture_and_transcribe(
        FakeSource(audio),
        FakeEngine("设备"),
        make_pipeline(),
        16000,
        history=store,
        job_metadata={"asr_config": {"engine": "fake"}},
    )

    assert result == ("设备", "設備")
    [(state, text, audio_path, metadata)] = rows(
        store, "SELECT state, text, audio_path, metadata_json FROM jobs"
    )
    assert (state, text) == ("completed", "設備")
    assert audio_path is not None and audio_path.endswith(".flac")
    assert json.loads(metadata) == {"entry_point": "cli", "asr_config": {"engine": "fake"}}
    [(start, end, audio_sec, raw, processed)] = rows(
        store,
        "SELECT start_sample, end_sample, audio_sec, raw_text, processed_text FROM segments",
    )
    assert (start, end, audio_sec, raw, processed) == (0, 8000, 0.5, "设备", "設備")


def test_empty_transcript_is_still_recorded(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")

    result = capture_and_transcribe(
        FakeSource(np.zeros(1600, dtype=np.float32)),
        FakeEngine("  "),
        make_pipeline(),
        16000,
        history=store,
    )

    assert result is None
    assert rows(store, "SELECT state, text FROM jobs") == [("completed", "")]


def test_engine_error_marks_job_failed_and_keeps_audio(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")

    with pytest.raises(RuntimeError):
        capture_and_transcribe(
            FakeSource(np.zeros(1600, dtype=np.float32)),
            FakeEngine(error=RuntimeError("boom")),
            make_pipeline(),
            16000,
            history=store,
            logging_mode="errors",
        )

    [(state, error, audio_path)] = rows(store, "SELECT state, error, audio_path FROM jobs")
    assert state == "failed"
    assert error == "RuntimeError: boom"
    assert audio_path is not None


def test_errors_mode_drops_audio_of_successful_job(tmp_path):
    store = HistoryStore(tmp_path / "history.sqlite3")

    capture_and_transcribe(
        FakeSource(np.zeros(1600, dtype=np.float32)),
        FakeEngine("好"),
        make_pipeline(),
        16000,
        history=store,
        logging_mode="errors",
    )

    assert rows(store, "SELECT audio_path FROM jobs") == [(None,)]
    assert list(store.audio_dir.iterdir()) == []


def test_without_history_nothing_is_written(tmp_path):
    result = capture_and_transcribe(
        FakeSource(np.zeros(1600, dtype=np.float32)),
        FakeEngine("好"),
        make_pipeline(),
        16000,
    )

    assert result == ("好", "好")
    assert list(tmp_path.iterdir()) == []
