"""How the B9 candidate words get used (reads data/logs/history.sqlite3, read-only).

For each job whose segments carry `candidates` (beam alternatives, `asr.candidates`), place
the spans in the transcribed text and compare with the saved text (`final_text` from the
floating-bar edit box or the workbench). Prints counts only:
- jobs with candidates, spans shown per job, how many of those jobs were edited at all
- per span: kept / picked an option / edited some other way
- edits elsewhere: fixes that no candidate pointed at (what the candidates miss)

    uv run python scripts/candidate_usage.py [--since 2026-12-09]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from asr_input.processing.candidates import classify_picks, locate  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-12-09")
    ap.add_argument("--db", type=Path, default=ROOT / "data" / "logs" / "history.sqlite3")
    a = ap.parse_args()
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    jobs = con.execute(
        "SELECT id, text, metadata_json FROM jobs WHERE created_at >= ? AND text IS NOT NULL",
        (a.since,),
    ).fetchall()
    n_jobs = n_with = n_edited = n_spans = 0
    total = {"kept": 0, "picked": 0, "other": 0, "edits_elsewhere": 0}
    elsewhere_without_candidates = 0
    for jid, text, meta in jobs:
        n_jobs += 1
        final = json.loads(meta or "{}").get("final_text")
        segs = []
        for proc, smeta in con.execute(
            "SELECT processed_text, metadata_json FROM segments WHERE job_id = ? ORDER BY segment_index",
            (jid,),
        ):
            m = json.loads(smeta or "{}")
            if m.get("rejected") or m.get("empty"):
                continue
            segs.append((proc or "", list(m.get("candidates") or [])))
        spans = locate(text, [s for s, _ in segs], [c for _, c in segs])
        edited = final is not None and final != text
        if not spans:
            if edited:
                elsewhere_without_candidates += classify_picks(text, final, [])["edits_elsewhere"]
            continue
        n_with += 1
        n_spans += len(spans)
        if not edited:
            total["kept"] += len(spans)
            continue
        n_edited += 1
        for k, v in classify_picks(text, final, spans).items():
            total[k] += v
    print(
        f"jobs since {a.since}: {n_jobs}; with candidates {n_with} ({n_spans} spans), edited {n_edited}"
    )
    print("spans: " + ", ".join(f"{k} {v}" for k, v in total.items() if k != "edits_elsewhere"))
    print(
        f"edits no candidate pointed at: {total['edits_elsewhere']} in jobs with candidates, "
        f"{elsewhere_without_candidates} in jobs without"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
