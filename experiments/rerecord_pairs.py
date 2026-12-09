"""Re-recordings in the log: Harrison says nearly the same thing twice in a row (2026-12-09 nightly, pool 3).

When a recording comes out wrong, the natural fix is to record it again. Two consecutive jobs a
short time apart whose texts are largely the same are likely such a pair; where they differ, the
first one is the likely error. That gives error locations without any judge. This only counts
how often it happens and how big the differences are (stats only on stdout); the pairs are
written to data/logs/review/rerecord/pairs.json (gitignored) for later use as labels.

    uv run python experiments/rerecord_pairs.py [--gap 120] [--sim 0.6]
"""

from __future__ import annotations

import argparse
import difflib
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "rerecord"


def ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gap", type=float, default=120.0, help="max seconds between the two jobs' starts")
    ap.add_argument("--sim", type=float, default=0.6)
    a = ap.parse_args()
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = [(j, ts(c), (t or "").strip()) for j, c, t in
            con.execute("SELECT id, created_at, text FROM jobs WHERE text IS NOT NULL ORDER BY created_at")]
    rows = [r for r in rows if len(r[2]) >= 4]
    pairs = []
    for (j1, t1, x1), (j2, t2, x2) in zip(rows, rows[1:], strict=False):
        if t2 - t1 > a.gap:
            continue
        sm = difflib.SequenceMatcher(None, x1, x2, autojunk=False)
        if sm.ratio() < a.sim:
            continue
        diffs = [(x1[i1:i2], x2[j1:j2]) for op, i1, i2, j1, j2 in sm.get_opcodes() if op != "equal"]
        pairs.append({"first": j1, "second": j2, "gap_sec": round(t2 - t1, 1), "ratio": round(sm.ratio(), 3),
                      "chars": len(x1), "diffs": diffs})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pairs.json").write_text(json.dumps(pairs, ensure_ascii=False, indent=1), encoding="utf-8")
    exact = sum(p["ratio"] == 1.0 for p in pairs)
    print(f"jobs {len(rows)}; candidate pairs {len(pairs)} (identical text {exact}); "
          f"gap <= {a.gap:.0f}s, similarity >= {a.sim}")
    diff_chars = [sum(max(len(x), len(y)) for x, y in p["diffs"]) for p in pairs if p["ratio"] < 1]
    if diff_chars:
        diff_chars.sort()
        print(f"differing pairs {len(diff_chars)}: differing chars median {diff_chars[len(diff_chars) // 2]}, "
              f"<=4 chars {sum(d <= 4 for d in diff_chars)}")
    by_month: dict[str, int] = {}
    for p in pairs:
        m = con.execute("SELECT substr(created_at,1,7) FROM jobs WHERE id=?", (p["first"],)).fetchone()[0]
        by_month[m] = by_month.get(m, 0) + 1
    print("by month:", dict(sorted(by_month.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
