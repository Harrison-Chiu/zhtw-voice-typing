"""Data-quality checks on data/logs/history.sqlite3 (2026-12-09 nightly, task pool 13). Read-only, counts only.

- jobs whose audio_path is set but the file is missing; completed jobs with no audio_path
- segments whose sample range is missing, reversed, or runs past the job's received frames
- segments whose audio_sec disagrees with (end - start) / sample_rate by > 0.05 s
- jobs whose text differs from the joined kept segments (ignoring punctuation and spaces)
- jobs in a non-final state (not completed / failed / cancelled)
Since 2026-08-12 (history store), split at D31 (2026-10-26) to see whether issues are current.

    uv run python experiments/log_quality.py
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
_W = re.compile(r"[\w㐀-鿿]")


def core(s: str) -> str:
    return "".join(_W.findall(s or ""))


def main() -> int:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    jobs = con.execute(
        "SELECT id, created_at, state, sample_rate, received_frames, audio_path, text, metadata_json "
        "FROM jobs WHERE created_at >= '2026-08-12' ORDER BY created_at").fetchall()
    c: dict[str, Counter] = {"before D31": Counter(), "since D31": Counter()}
    for jid, created, state, sr, frames, apath, text, meta in jobs:
        k = "since D31" if created >= "2026-10-26T09:41" else "before D31"
        cc = c[k]
        cc["jobs"] += 1
        m = json.loads(meta or "{}")
        if state not in ("completed", "failed", "cancelled"):
            cc[f"state={state}"] += 1
        if apath:
            p = Path(apath) if Path(apath).is_absolute() else ROOT / apath
            if not p.exists():
                cc["audio_path missing file"] += 1
        elif state == "completed" and not m.get("legacy_audio_path"):
            cc["completed without audio_path"] += 1
        sr = sr or 16000
        kept = []
        for a, b, asec, proc, smeta in con.execute(
            "SELECT start_sample, end_sample, audio_sec, processed_text, metadata_json FROM segments "
            "WHERE job_id = ? ORDER BY segment_index", (jid,)):
            cc["segments"] += 1
            sm = json.loads(smeta or "{}")
            if a is None or b is None:
                cc["segment without sample range"] += 1
            else:
                if b <= a:
                    cc["segment end <= start"] += 1
                if frames and b > frames + sr * 0.05:
                    cc["segment past received frames"] += 1
                if asec is not None and abs((b - a) / sr - asec) > 0.05:
                    cc["audio_sec != range"] += 1
            if not (sm.get("rejected") or sm.get("empty")):
                kept.append(proc or "")
        if state == "completed" and kept and core("".join(kept)) != core(text):
            cc["text != joined segments"] += 1
    for k, cc in c.items():
        print(f"== {k}: " + ", ".join(f"{n} {v}" for n, v in sorted(cc.items(), key=lambda x: -x[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
