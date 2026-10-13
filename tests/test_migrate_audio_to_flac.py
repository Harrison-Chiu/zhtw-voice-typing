import json
import sqlite3
import sys

import numpy as np
import soundfile as sf
from scripts import migrate_audio_to_flac
from scripts.import_legacy_logs import import_logs

from asr_input.output.history_store import HistoryStore


def _session(sessions, name, samples):
    session = sessions / name
    session.mkdir(parents=True)
    sf.write(session / "seg_000.wav", samples, 16000, subtype="PCM_16")
    entry = {
        "ts": "2026-01-01T00:00:00+00:00",
        "audio_file": "seg_000.wav",
        "audio_sec": len(samples) / 16000,
        "processed": name,
    }
    (session / "session.jsonl").write_text(json.dumps(entry) + "\n", encoding="utf-8")


def test_segments_mode_converts_legacy_wavs_and_keeps_same_named_backups_apart(
    tmp_path, monkeypatch
):
    rng = np.random.default_rng(0)
    sessions = tmp_path / "sessions"
    audio = {name: rng.integers(-3000, 3000, 8000, dtype=np.int16) for name in ("a", "b")}
    for name, samples in audio.items():
        _session(sessions, name, samples)
    db = tmp_path / "history.sqlite3"
    import_logs(HistoryStore(db), sessions, tmp_path / "transcripts.jsonl")
    backup = tmp_path / "wav_backup"

    argv = ["x", "--db", str(db), "--segments", "--apply", "--backup-dir", str(backup)]
    monkeypatch.setattr(sys, "argv", argv)
    assert migrate_audio_to_flac.main() == 0

    rows = sqlite3.connect(db).execute("SELECT metadata_json FROM segments").fetchall()
    for (meta,) in rows:
        metadata = json.loads(meta)
        flac = metadata["legacy_audio_path"]
        assert flac.endswith("seg_000.flac")
        assert metadata["legacy_entry"]["audio_file"] == "seg_000.wav"  # 原始 log 行不改
        data, _ = sf.read(flac, dtype="int16")
        assert np.array_equal(data, audio[metadata["legacy_entry"]["processed"]])
    assert not list(sessions.rglob("*.wav"))
    assert sorted(p.parent.name for p in backup.rglob("seg_000.wav")) == ["a", "b"]
