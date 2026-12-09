"""Seam errors between consecutive segments (2026-12-09 nightly, task pool 9).

Question for lighthouse 2 (overlap / voting at seams): how often does a seam go wrong?
Per pair of consecutive kept segments in one job (since D31, 2026-10-26T09:41Z):
- tail ellipsis: the earlier segment ends with "…" (Whisper thinks the sentence goes on; D32)
- repeat: the later segment starts with the earlier one's last >= 2 word characters
- back-to-back: the next segment starts < 0.1 s after the previous ends (a forced cut,
  no pause), versus seams that fall in a pause
Statistics only.

    uv run python experiments/seam_stats.py
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
SINCE = "2026-10-26T09:41"
_WORDS = re.compile(r"[\w㐀-鿿]")


def words(s: str) -> str:
    return "".join(_WORDS.findall(s))


def repeat_len(a: str, b: str) -> int:
    a, b = words(a), words(b)
    for n in range(min(len(a), len(b), 12), 1, -1):
        if a[-n:] == b[:n]:
            return n
    return 0


def main() -> int:
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = con.execute(
        "SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, s.processed_text, s.metadata_json "
        "FROM segments s JOIN jobs j ON j.id = s.job_id WHERE j.created_at >= ? "
        "ORDER BY s.job_id, s.segment_index",
        (SINCE,),
    ).fetchall()
    jobs: dict[str, list] = {}
    for jid, _i, a, b, text, meta in rows:
        m = json.loads(meta or "{}")
        if m.get("rejected") or m.get("empty") or not (text or "").strip() or a is None:
            continue
        jobs.setdefault(jid, []).append((a, b, text.strip()))
    stats = {k: {"seams": 0, "ellipsis": 0, "repeat": 0} for k in ("back_to_back", "pause")}
    edges = [0, 0.4, 0.6, 0.8, 1.0, 1.5, 2, 3, 5, float("inf")]
    by_gap = [[0, 0, 0] for _ in edges[:-1]]  # seams, tail …, tail 。？！
    for segs in jobs.values():
        for (a1, b1, t1), (a2, _b2, t2) in zip(segs, segs[1:], strict=False):
            gap = (a2 - b1) / 16000
            for k in range(len(edges) - 1):
                if edges[k] <= gap < edges[k + 1]:
                    by_gap[k][0] += 1
                    by_gap[k][1] += t1.endswith("…")
                    by_gap[k][2] += t1[-1:] in "。？！?!"
                    break
            kind = "back_to_back" if a2 - b1 < 1600 else "pause"
            st = stats[kind]
            st["seams"] += 1
            st["ellipsis"] += t1.endswith("…")
            st["repeat"] += repeat_len(t1, t2) > 0
    print(f"jobs with >= 2 kept segments: {sum(len(s) > 1 for s in jobs.values())}")
    for kind, st in stats.items():
        n = st["seams"] or 1
        print(f"{kind:12s} seams {st['seams']:5d}  tail … {st['ellipsis']:4d} ({st['ellipsis'] / n:.1%})  "
              f"repeat {st['repeat']:3d} ({st['repeat'] / n:.1%})")
    print("tail punctuation by pause before the next segment (TODO 19: can a longer pause find sentence ends?)")
    for k, (n, ell, stop) in enumerate(by_gap):
        hi = "+" if edges[k + 1] == float("inf") else f"-{edges[k + 1]:g}"
        print(f"  gap {edges[k]:g}{hi}s  seams {n:4d}  … {ell / max(n, 1):.1%}  。？！ {stop / max(n, 1):.1%}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
