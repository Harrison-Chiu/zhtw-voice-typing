"""Do hotwords get written when they were not said? (2026-12-09 nightly, pool 15 reframed)

For every audio-judged clip (tier_validate and daily_judge), count each hotword in the ASR
output and in what the judge heard (M1, qwen-omni). An occurrence in the output with none in
the judge's text is a possible insertion; the reverse is a miss. Light normalisation
(OpenCC s2t on the judge text). Counts only.

    uv run python experiments/hotword_insertion.py
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nbest_candidates import HOTWORDS, heard_texts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"


def main() -> int:
    heard = heard_texts()
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    s2t = opencc.OpenCC("s2t")
    words = HOTWORDS.split()
    ins, miss, both = Counter(), Counter(), Counter()
    n = 0
    for key, h in heard.items():
        job, idx = key.split(":")
        row = con.execute(
            "SELECT processed_text FROM segments WHERE job_id=? AND segment_index=?", (job, int(idx))
        ).fetchone()
        if not row or not row[0]:
            continue
        n += 1
        out, h = row[0], s2t.convert(h)
        for w in words:
            a, b = out.count(w), h.count(w)
            both[w] += min(a, b)
            if a > b:
                ins[w] += a - b
            elif b > a:
                miss[w] += b - a
    print(f"judged clips with text: {n}")
    for w in words:
        print(f"{w}: agree {both[w]:3d}  output-only {ins[w]:3d}  heard-only {miss[w]:3d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
