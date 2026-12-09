"""scripts/find_segments.py: filters and a manifest without text."""

from __future__ import annotations

import json
import runpy
import sqlite3
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "find_segments.py"


def test_find_segments_filters_and_writes_keys_only(tmp_path, monkeypatch):
    db = tmp_path / "h.sqlite3"
    with sqlite3.connect(db) as c:
        c.executescript(
            "CREATE TABLE jobs (id TEXT, created_at TEXT);"
            "CREATE TABLE segments (job_id TEXT, segment_index INT, audio_sec REAL, processed_text TEXT,"
            " fallback INT, metadata_json TEXT);"
            "CREATE TABLE asr_attempts (job_id TEXT, segment_index INT, adopted INT, metadata_json TEXT);"
        )
        c.execute("INSERT INTO jobs VALUES ('j', '2026-12-01T00:00:00')")
        rows = [
            (0, 5.0, "我們用 GitHub Actions 跑", 0, {}),
            (1, 28.0, "很長的一段話……", 0, {"candidates": [{"start": 0, "end": 1}]}),
            (2, 0.6, "", 0, {"rejected": True, "rejected_reason": "prompt_echo"}),
        ]
        for i, sec, text, fb, meta in rows:
            c.execute(
                "INSERT INTO segments VALUES ('j', ?, ?, ?, ?, ?)",
                (i, sec, text, fb, json.dumps(meta)),
            )
    out = tmp_path / "finds"

    def run(*args):
        monkeypatch.setattr(
            sys, "argv", ["find_segments.py", "--db", str(db), "--name", "t", *args]
        )
        mod = runpy.run_path(str(SCRIPT), run_name="not_main")
        monkeypatch.setattr(mod["main"].__globals__["sys"], "argv", sys.argv)
        mod["main"].__globals__["OUT"] = out
        mod["main"]()
        return json.loads((out / "t.json").read_text("utf-8"))

    assert [x["key"] for x in run("--english", "0.5")["items"]] == ["j:0"]
    got = run("--near-cap", "--tail-ellipsis", "--candidates")
    assert got["items"] == [{"key": "j:1", "audio_sec": 28.0, "candidate_spans": 1}]
    assert run("--rejected", "prompt_echo")["items"][0]["rejected_reason"] == "prompt_echo"
    assert run()["matched"] == 2  # rejected segments are left out unless asked for
    assert "GitHub" not in (out / "t.json").read_text("utf-8")
