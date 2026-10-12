"""Non-destructively index legacy JSONL/WAV logs in the SQLite history store.

The two legacy logs describe the same recordings at different levels:
`transcripts.jsonl` has one line per recording (job), and each `sessions/<dir>/session.jsonl`
has one line per VAD segment of one recording. A session is matched to the transcript line
written right after its last segment (within `MATCH_WINDOW_SEC`), and becomes that job's
segments. Unmatched transcript lines become text-only jobs; unmatched sessions become jobs
of their own. Importing each line as its own job would count every recording twice.

Old files are never moved or modified; each segment keeps `legacy_audio_path` and
`legacy_source_key` (`<session.jsonl>:<line>`, the key `search_logs.py` deduplicates by).
"""

from __future__ import annotations

import argparse
import bisect
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from asr_input.output.history_store import DEFAULT_DB_PATH, HistoryStore

# 2026-10-13 實測：828 個 session 有 825 個在最後一段之後 10 秒內有對應的 transcripts 行
MATCH_WINDOW_SEC = 10.0


def _entries(path: Path):
    if not path.exists():
        return
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.strip():
                yield line_number, json.loads(line)


def _seconds(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _timestamp(text: str | None) -> float | None:
    try:
        return datetime.fromisoformat(text).timestamp() if text else None
    except ValueError:
        return None


def _segments(jsonl: Path) -> list[dict]:
    segments = []
    for line_number, entry in _entries(jsonl):
        segment = {
            "audio_sec": _seconds(entry.get("audio_sec")),
            "transcribe_sec": _seconds(entry.get("transcribe_sec")),
            "raw": entry.get("raw"),
            "processed": entry.get("processed"),
            "fallback": bool(entry.get("fallback")),
            "legacy_source_key": f"{jsonl.resolve()}:{line_number}",
            "legacy_entry": entry,
        }
        if entry.get("audio_file"):
            segment["legacy_audio_path"] = str(jsonl.parent / entry["audio_file"])
        segments.append(segment)
    return segments


def import_logs(store: HistoryStore, sessions: Path, transcripts: Path) -> tuple[int, int]:
    session_list = []
    for jsonl in sorted(sessions.glob("*/session.jsonl")) if sessions.exists() else []:
        segments = _segments(jsonl)
        if segments:
            last = _timestamp(segments[-1]["legacy_entry"].get("ts"))
            session_list.append((last, jsonl, segments))

    lines = list(_entries(transcripts))
    line_times = [(_timestamp(entry.get("ts")), i) for i, (_, entry) in enumerate(lines)]
    timed = sorted((t, i) for t, i in line_times if t is not None)
    keys = [t for t, _ in timed]
    matched: dict[int, tuple[Path, list[dict]]] = {}
    unmatched_sessions = []
    for last, jsonl, segments in session_list:
        pos = bisect.bisect_left(keys, last) if last is not None else len(keys)
        while pos < len(keys) and timed[pos][1] in matched:
            pos += 1
        if pos < len(keys) and keys[pos] - last <= MATCH_WINDOW_SEC:
            matched[timed[pos][1]] = (jsonl, segments)
        else:
            unmatched_sessions.append((jsonl, segments))

    imported = skipped = 0
    for i, (line_number, entry) in enumerate(lines):
        metadata = {"legacy_entry": entry}
        jsonl, segments = matched.get(i, (None, None))
        if jsonl is not None:
            metadata["legacy_session_dir"] = str(jsonl.parent)
        added = store.import_legacy_entry(
            f"{transcripts.resolve()}:{line_number}",
            created_at=entry.get("ts") or datetime.now(UTC).isoformat(),
            text=entry.get("processed") or entry.get("raw") or "",
            sample_rate=16000,
            received_frames=round((_seconds(entry.get("audio_sec")) or 0) * 16000),
            metadata=metadata,
            segments=segments,
        )
        imported += int(added)
        skipped += int(not added)

    for jsonl, segments in unmatched_sessions:
        first = segments[0]["legacy_entry"]
        added = store.import_legacy_entry(
            str(jsonl.resolve()),
            created_at=first.get("ts") or datetime.now(UTC).isoformat(),
            text="".join(s["processed"] or s["raw"] or "" for s in segments),
            sample_rate=16000,
            received_frames=round(sum(s["audio_sec"] or 0 for s in segments) * 16000),
            metadata={"legacy_session_dir": str(jsonl.parent)},
            segments=segments,
        )
        imported += int(added)
        skipped += int(not added)
    return imported, skipped


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--sessions", type=Path, default=Path("data/logs/sessions"))
    parser.add_argument("--transcripts", type=Path, default=Path("data/logs/transcripts.jsonl"))
    args = parser.parse_args()

    imported, skipped = import_logs(HistoryStore(args.db), args.sessions, args.transcripts)
    print(f"Imported {imported} legacy jobs; skipped {skipped} already indexed.")


if __name__ == "__main__":
    main()
