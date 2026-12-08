"""Replay real jobs with and without the whole-segment cap (`streaming.max_total_sec`, D33; 2026-12-09).

Question: with the cap at 29.5 s, do segments of >= 30 s disappear, and how many other segments
change? Uses experiments/vad_replay.py (same StreamingVAD, ONNX Silero, CPU) on jobs since D31
(2026-10-26T09:41Z) that have at least one segment >= 27 s; shorter jobs cannot reach the cap.
Prints statistics only.

    uv run python experiments/total_cap_replay.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vad_replay as vr  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
SINCE = "2026-10-26T09:41"


def main() -> int:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT DISTINCT j.id, j.audio_path, j.metadata_json FROM jobs j JOIN segments s ON s.job_id = j.id "
        "WHERE j.created_at >= ? AND s.audio_sec >= 27 AND j.audio_path IS NOT NULL",
        (SINCE,),
    ).fetchall()
    stats = {
        "jobs": 0,
        "segs_old": 0,
        "segs_new": 0,
        "long_old": 0,
        "long_new": 0,
        "changed_jobs": 0,
    }
    max_new = 0.0
    for jid, path, meta in rows:
        meta = json.loads(meta or "{}")
        audio_path = ROOT / path if not Path(path).is_absolute() else Path(path)
        if not audio_path.exists():
            continue
        audio, sr = sf.read(str(audio_path), dtype="float32")
        if audio.ndim > 1:
            audio = audio.mean(axis=1)
        params = vr.params_from(meta)
        s = meta.get("streaming_config", {})
        params["min_segment_sec"] = s.get("min_segment_sec", 0.0)
        params["hold_max_gap_ms"] = s.get("hold_max_gap_ms", 3000)
        old = vr.replay(audio, dict(params, max_total_sec=0.0))
        new = vr.replay(audio, dict(params, max_total_sec=29.5))
        stats["jobs"] += 1
        stats["segs_old"] += len(old)
        stats["segs_new"] += len(new)
        stats["long_old"] += sum(x["audio_sec"] >= 29.99 for x in old)
        stats["long_new"] += sum(x["audio_sec"] >= 29.99 for x in new)
        stats["changed_jobs"] += [(x["start"], x["end"]) for x in old] != [
            (x["start"], x["end"]) for x in new
        ]
        max_new = max([max_new] + [x["audio_sec"] for x in new])
    print(json.dumps(stats), f"max segment with cap: {max_new:.2f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
