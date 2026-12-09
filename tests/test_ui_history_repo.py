"""Tests for pure-Python UIHistoryRepository (stats, pagination, edits, clips, rule preview)."""

from __future__ import annotations

import json
import sqlite3
import struct
import wave
from pathlib import Path

from asr_input.ui.history_repo import UIHistoryRepository


def _init_schema_v2(db_path: Path) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE schema_meta (version INTEGER NOT NULL);
            INSERT INTO schema_meta(version) VALUES (2);
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                completed_at TEXT,
                state TEXT NOT NULL,
                sample_rate INTEGER NOT NULL,
                received_frames INTEGER NOT NULL,
                audio_path TEXT,
                text TEXT,
                error TEXT,
                metadata_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE segments (
                job_id TEXT NOT NULL,
                segment_index INTEGER NOT NULL,
                start_sample INTEGER,
                end_sample INTEGER,
                audio_sec REAL,
                transcribe_sec REAL,
                raw_text TEXT,
                processed_text TEXT,
                fallback INTEGER NOT NULL DEFAULT 0,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY(job_id, segment_index)
            );
            CREATE TABLE corpus_labels (
                job_id TEXT NOT NULL,
                segment_index INTEGER NOT NULL DEFAULT -1,
                label TEXT NOT NULL,
                source TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                PRIMARY KEY(job_id, segment_index, label)
            );
            CREATE TABLE asr_attempts (
                job_id TEXT NOT NULL,
                segment_index INTEGER NOT NULL,
                attempt_index INTEGER NOT NULL,
                kind TEXT NOT NULL,
                audio_sec REAL,
                transcribe_sec REAL,
                raw_text TEXT,
                processed_text TEXT,
                adopted INTEGER NOT NULL DEFAULT 0,
                settings_json TEXT NOT NULL DEFAULT '{}',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY(job_id, segment_index, attempt_index)
            );
            CREATE TABLE corrections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT,
                original_text TEXT NOT NULL,
                replacement_text TEXT NOT NULL,
                context_text TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'candidate',
                source TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE app_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )


def _write_test_wav(path: Path, sample_rate: int = 16000, frames: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(struct.pack("<" + "h" * frames, *(i % 500 for i in range(frames))))


def test_history_repo_newest_first_search_detail_edit_and_rule_preview(tmp_path):
    db_path = tmp_path / "history.sqlite3"
    _init_schema_v2(db_path)
    wav_path = tmp_path / "audio" / "job2.wav"
    _write_test_wav(wav_path, frames=16000)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, 'completed', 16000, 16000, NULL, ?, NULL, '{}')",
            ("job1", "2026-10-01T10:00:00+00:00", "2026-10-01T10:00:05+00:00", "第一筆舊資料"),
        )
        conn.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, 'completed', 16000, 16000, ?, ?, NULL, '{}')",
            (
                "job2",
                "2026-12-04T10:00:00+00:00",
                "2026-12-04T10:00:05+00:00",
                str(wav_path),
                "今天有代辦事項要處理",
            ),
        )
        conn.execute(
            "INSERT INTO segments VALUES ('job2', 0, 0, 8000, 0.5, 0.2, ?, ?, 0, ?)",
            (
                "今天有代辦事項要處理",
                "今天有代辦事項要處理",
                json.dumps({"rejected": False}),
            ),
        )
        conn.execute(
            "INSERT INTO segments VALUES ('job2', 1, 8000, 16000, 0.5, 2.1, ?, '', 0, ?)",
            (
                "錯誤幻覺文字",
                json.dumps({"rejected": True, "rejected_reason": "short_segment_hallucination"}),
            ),
        )
        conn.execute(
            "INSERT INTO corpus_labels VALUES ('job2', 1, 'hallucination-rejected', "
            "'observed', 'short', '2026-12-04T10:00:05+00:00')"
        )

    repo = UIHistoryRepository(db_path)
    listing = repo.list_jobs(page=1, page_size=10)
    assert [j["id"] for j in listing["jobs"]] == ["job2", "job1"]

    filtered = repo.list_jobs(tag="rejected")
    assert [j["id"] for j in filtered["jobs"]] == ["job2"]

    detail = repo.get_job_detail("job2")
    assert detail is not None
    assert detail["segments"][1]["rejected"] is True
    assert detail["segments"][1]["processed_text"] == ""
    assert detail["segments"][1]["clip_url"] is not None

    # Audio slice returns valid WAV containing 8000 frames for segment 0
    clip_bytes = repo.slice_audio_wav_bytes("job2", segment_index=0)
    with wave.open(__import__("io").BytesIO(clip_bytes), "rb") as wf:
        assert wf.getnframes() == 8000

    # Edit saves final_text in metadata_json without overwriting original jobs.text
    edit_res = repo.save_job_edit("job2", "今天有待辦事項要處理")
    assert edit_res["spans_created"] == 1
    detail_after = repo.get_job_detail("job2")
    assert detail_after["text"] == "今天有代辦事項要處理"
    assert detail_after["final_text"] == "今天有待辦事項要處理"
    assert detail_after["edited"] is True

    agg = repo.aggregate_correction_candidates()
    assert len(agg) == 1
    assert (agg[0]["original_text"], agg[0]["replacement_text"]) == ("代", "待")

    preview = repo.preview_dict_rule_impact("待辦", "備忘")
    assert preview["match_count"] == 1
    assert "備忘事項" in preview["samples"][0]["after"]

    stats = repo.get_stats()
    assert stats["total_jobs"] == 2
    assert stats["edited_count"] == 1
    assert stats["candidate_corrections"] == 1


def test_history_repo_blocks_audio_path_traversal(tmp_path):
    db_path = tmp_path / "logs" / "history.sqlite3"
    db_path.parent.mkdir(parents=True)
    _init_schema_v2(db_path)
    secret_wav = tmp_path / "outside.wav"
    _write_test_wav(secret_wav, frames=100)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO jobs VALUES (?, ?, ?, 'completed', 16000, 100, ?, 'hi', NULL, '{}')",
            ("evil", "2026-12-04T10:00:00+00:00", "2026-12-04T10:00:01+00:00", str(secret_wav)),
        )

    repo = UIHistoryRepository(db_path)
    try:
        repo.slice_audio_wav_bytes("evil")
        raise AssertionError("Expected PermissionError")
    except PermissionError:
        pass


def test_job_detail_places_segment_candidates_in_final_text(tmp_path):
    db_path = tmp_path / "history.sqlite3"
    _init_schema_v2(db_path)
    cand = [{"start": 3, "end": 5, "text": "代辦", "options": ["待辦"]}]
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO jobs VALUES ('j', '2026-12-09T10:00:00+00:00', NULL, 'completed', "
            "16000, 16000, NULL, ?, NULL, '{}')",
            ("好的。今天有代辦事項",),
        )
        conn.execute(
            "INSERT INTO segments VALUES ('j', 0, 0, 8000, 0.5, 0.2, '好的。', '好的。', 0, '{}')"
        )
        conn.execute(
            "INSERT INTO segments VALUES ('j', 1, 8000, 16000, 0.5, 0.2, ?, ?, 0, ?)",
            ("今天有代辦事項", "今天有代辦事項", json.dumps({"candidates": cand})),
        )
    repo = UIHistoryRepository(db_path)
    detail = repo.get_job_detail("j")
    assert detail["segments"][1]["candidates"] == cand
    assert detail["final_candidates"] == [
        {"start": 6, "end": 8, "text": "代辦", "options": ["待辦"]}
    ]
    # after a hand edit that removes the span, the candidate is dropped instead of misplaced
    repo.save_job_edit("j", "好的。今天有事項")
    assert repo.get_job_detail("j")["final_candidates"] == []


def test_list_jobs_candidates_tag_and_count(tmp_path):
    db_path = tmp_path / "history.sqlite3"
    _init_schema_v2(db_path)
    cand = [{"start": 0, "end": 1, "text": "好", "options": ["號"]}]
    with sqlite3.connect(db_path) as conn:
        for jid, meta in (("with", {"candidates": cand}), ("without", {})):
            conn.execute(
                "INSERT INTO jobs VALUES (?, '2026-12-09T10:00:00+00:00', NULL, 'completed', "
                "16000, 16000, NULL, '好的', NULL, '{}')",
                (jid,),
            )
            conn.execute(
                "INSERT INTO segments VALUES (?, 0, 0, 8000, 0.5, 0.2, '好的', '好的', 0, ?)",
                (jid, json.dumps(meta)),
            )
    repo = UIHistoryRepository(db_path)
    listing = repo.list_jobs(tag="candidates")
    assert [j["id"] for j in listing["jobs"]] == ["with"]
    assert listing["jobs"][0]["candidate_segments"] == 1
    assert {j["id"]: j["candidate_segments"] for j in repo.list_jobs()["jobs"]}["without"] == 0
