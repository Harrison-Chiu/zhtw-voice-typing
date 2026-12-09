"""Where does the D33 forced cut land: mid-speech or in a pause? (2026-12-09 nightly, task pool 21)

Replays jobs since D31 that had a segment >= 27 s (same set as total_cap_replay.py) with the
29.5 s cap, cutting at the cap (old) or after the quietest window of the last N seconds
(`cap_search_sec`). A cut is "in speech" when the VAD probability of the segment's last window
is >= 0.5. Statistics only.

    uv run python experiments/cap_cut_replay.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vad_replay as vr  # noqa: E402
from total_cap_replay import DB, ROOT, SINCE  # noqa: E402


def cuts(segs: list[dict]) -> list[dict]:
    """Segments that ended by the cap: the next one starts within 0.1 s (no pause between)."""
    return [a for a, b in zip(segs, segs[1:], strict=False) if b["start"] - a["end"] < 1600]


def main() -> int:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT DISTINCT j.id, j.audio_path, j.metadata_json FROM jobs j JOIN segments s ON s.job_id = j.id "
        "WHERE j.created_at >= ? AND s.audio_sec >= 27 AND j.audio_path IS NOT NULL",
        (SINCE,),
    ).fetchall()
    res = {}
    for search in (0.0, 3.0, 5.0):
        n_cut = in_speech = n_seg = 0
        lens = []
        for _jid, path, meta in rows:
            meta = json.loads(meta or "{}")
            p = ROOT / path if not Path(path).is_absolute() else Path(path)
            if not p.exists():
                continue
            audio, _ = sf.read(str(p), dtype="float32")
            if audio.ndim > 1:
                audio = audio.mean(axis=1)
            params = vr.params_from(meta)
            s = meta.get("streaming_config", {})
            params.update(min_segment_sec=s.get("min_segment_sec", 0.0),
                          hold_max_gap_ms=s.get("hold_max_gap_ms", 3000),
                          max_total_sec=29.5, cap_search_sec=search)
            segs = vr.replay(audio, params)
            n_seg += len(segs)
            lens += [x["audio_sec"] for x in segs]
            for c in cuts(segs):
                n_cut += 1
                in_speech += bool(c["probs"]) and c["probs"][-1] >= 0.5
        res[search] = (n_seg, n_cut, in_speech, max(lens))
        print(f"search {search:.0f}s: segments {n_seg}, back-to-back cuts {n_cut}, "
              f"last window in speech {in_speech}, longest {max(lens):.2f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
