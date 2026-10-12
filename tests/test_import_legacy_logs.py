import json

from scripts.import_legacy_logs import import_logs

from asr_input.output.history_store import HistoryStore


def test_importer_indexes_session_and_transcript_logs_without_modifying_them(tmp_path):
    sessions = tmp_path / "sessions"
    session = sessions / "old"
    session.mkdir(parents=True)
    session_jsonl = session / "session.jsonl"
    session_jsonl.write_text(
        json.dumps(
            {
                "ts": "2026-01-01T00:00:00+00:00",
                "audio_file": "seg_000.wav",
                "audio_sec": 1.25,
                "raw": "测试",
                "processed": "測試",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    transcripts = tmp_path / "transcripts.jsonl"
    transcripts.write_text(
        json.dumps({"processed": "只有文字"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    before = session_jsonl.read_bytes(), transcripts.read_bytes()
    store = HistoryStore(tmp_path / "history.sqlite3")

    assert import_logs(store, sessions, transcripts) == (2, 0)
    assert import_logs(store, sessions, transcripts) == (0, 2)
    assert before == (session_jsonl.read_bytes(), transcripts.read_bytes())
    assert {job.text for job in store.recent()} == {"測試", "只有文字"}


def test_session_becomes_segments_of_the_matching_transcript_job(tmp_path):
    session = tmp_path / "sessions" / "20260701_120000"
    session.mkdir(parents=True)
    lines = [
        {
            "ts": "2026-07-01T04:00:05+00:00",
            "seg": "seg_000",
            "audio_file": "seg_000.wav",
            "audio_sec": "2.50",
            "transcribe_sec": "0.30",
            "raw": "第一段",
            "processed": "第一段，",
        },
        {
            "ts": "2026-07-01T04:00:09+00:00",
            "seg": "seg_001",
            "audio_file": "seg_001.wav",
            "audio_sec": "3.00",
            "transcribe_sec": "0.40",
            "raw": "第二段",
            "processed": "第二段。",
        },
    ]
    (session / "session.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in lines), encoding="utf-8"
    )
    transcripts = tmp_path / "transcripts.jsonl"
    transcripts.write_text(
        json.dumps(
            {"ts": "2026-06-30T01:00:00+00:00", "processed": "更早，沒有 session"},
            ensure_ascii=False,
        )
        + "\n"
        + json.dumps(
            {
                "ts": "2026-07-01T04:00:10+00:00",
                "processed": "第一段，第二段。",
                "audio_sec": "5.5",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    store = HistoryStore(tmp_path / "history.sqlite3")

    assert import_logs(store, tmp_path / "sessions", transcripts) == (2, 0)

    entries = [e for e in store.analysis_entries() if e["processed"] in ("第一段，", "第二段。")]
    assert [e["transcribe_sec"] for e in entries] == [0.3, 0.4]
    assert {e["_job_id"] for e in entries} == {
        job.id for job in store.recent() if job.text == "第一段，第二段。"
    }
    assert entries[1]["audio_file"] == "seg_001.wav"
    assert entries[1]["_legacy_source_key"].endswith("session.jsonl:2")
