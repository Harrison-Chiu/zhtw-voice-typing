"""Leftover simplified characters and inconsistent English casing in the log (2026-12-09 nightly, pool 8).

- simplified residue: characters in the final job text that OpenCC s2t would still change
  (the pipeline already ran s2t, so any hit is a phrase-level conversion choice or a miss)
- casing: the same English word written with different capitalisation across jobs
Since 2026-09-01 (D15/D16). Prints counts and the characters/words only (no sentences).

    uv run python experiments/residue_scan.py
"""

from __future__ import annotations

import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
SINCE = "2026-09-01"


def main() -> int:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    texts = [t for (t,) in con.execute(
        "SELECT text FROM jobs WHERE created_at >= ? AND text IS NOT NULL AND text != ''", (SINCE,))]
    s2t = opencc.OpenCC("s2t")
    changed = Counter()
    jobs_hit = 0
    for t in texts:
        conv = s2t.convert(t)
        if conv == t:
            continue
        hit = False
        for a, b in zip(t, conv, strict=False):
            if a != b:
                changed[f"{a}→{b}"] += 1
                hit = True
        jobs_hit += hit
    print(f"jobs {len(texts)}; jobs where s2t still changes something: {jobs_hit}")
    print("top changes:", changed.most_common(15))
    forms: dict[str, Counter] = defaultdict(Counter)
    for t in texts:
        for w in re.findall(r"[A-Za-z][A-Za-z0-9+#.\-]*[A-Za-z0-9+#]|[A-Za-z]", t):
            forms[w.lower()][w] += 1
    mixed = {k: v for k, v in forms.items() if len(v) > 1 and sum(v.values()) >= 3}
    print(f"English words: {len(forms)}; with >1 casing (>=3 uses): {len(mixed)}")
    for k, v in sorted(mixed.items(), key=lambda kv: -sum(kv[1].values()))[:20]:
        print(" ", dict(v.most_common()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
