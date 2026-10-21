"""What would the short-segment merge rule cost in GPU time and end-of-recording latency? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, item A ended with the 〔建議〕 "merge a < 3 s
segment only into a neighbour that is ≥ 3 s long and ≤ 2 s away". Before that goes to the tray,
this estimates offline, from the production timings in history.sqlite3, what it costs:

- GPU time: the merged pairs now take (short + neighbour, every attempt summed); merged they would
  take one decode of the combined length, predicted by a straight line fitted to single-attempt
  segments ≥ 1 s (a decode is mostly a fixed cost, so one call instead of two should save time).
- End latency: the last segment is always decoded after the person stops. When it is short and
  merges into the one before, the wait becomes a decode of both instead of the short one alone.

    uv run python experiments/merge_cost.py

Counts only; reads history.sqlite3 read-only. Timings are production (CUDA float16) across every
config the recordings were made with; no model is loaded.
"""

from __future__ import annotations

import sqlite3
import statistics
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
SHORT = 3.0
MAX_GAP = 2.0


def main() -> int:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    attempts = {
        (j, i): (t, n)
        for j, i, t, n in con.execute(
            "SELECT job_id, segment_index, SUM(transcribe_sec), COUNT(*) "
            "FROM asr_attempts GROUP BY job_id, segment_index"
        )
    }
    jobs: dict[str, list[tuple]] = defaultdict(list)
    q = (
        "SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, j.sample_rate, "
        "s.transcribe_sec FROM segments s JOIN jobs j ON j.id = s.job_id "
        "WHERE s.start_sample IS NOT NULL"
    )
    for j, i, a, b, sr, ts in con.execute(q):
        t, n = attempts.get((j, i), (ts, 1))
        jobs[j].append((i, a / sr, b / sr, t or 0.0, n))
    for v in jobs.values():
        v.sort()

    xs = [b - a for v in jobs.values() for _, a, b, _, n in v if n == 1 and b - a >= 1]
    ys = [t for v in jobs.values() for _, a, b, t, n in v if n == 1 and b - a >= 1]
    k, c0 = np.polyfit(xs, ys, 1)
    res = np.array(ys) - (c0 + k * np.array(xs))
    print(f"單次辨識的段（≥1 秒）{len(xs)} 段：轉錄秒數 ≈ {c0:.3f} + {k:.4f} × 段長")
    print(
        "  殘差 p10／p50／p90：" + "／".join(f"{x:+.2f}" for x in np.percentile(res, [10, 50, 90]))
    )

    now = new = 0.0
    merges = into_prev = retries = 0
    end = []
    for v in jobs.values():
        used: set[int] = set()
        for idx, (_, a, b, t, n) in enumerate(v):
            if b - a >= SHORT or idx in used:
                continue
            cand = []
            if idx > 0 and idx - 1 not in used:
                p = v[idx - 1]
                if a - p[2] <= MAX_GAP and p[2] - p[1] >= SHORT:
                    cand.append((a - p[2], idx - 1))
            if idx + 1 < len(v):
                q2 = v[idx + 1]
                if q2[1] - b <= MAX_GAP and q2[2] - q2[1] >= SHORT:
                    cand.append((q2[1] - b, idx + 1))
            if not cand:
                continue
            gap, o = min(cand)
            used |= {idx, o}
            merges += 1
            into_prev += o < idx
            other = v[o]
            merged = c0 + k * ((other[2] - other[1]) + (b - a) + gap)
            now += t + other[3]
            new += merged
            retries += n - 1
            if idx == len(v) - 1 and o == idx - 1:
                end.append((t, merged))

    print(f"\n有取樣位置的錄音 {len(jobs)}；照規則可併 {merges} 對（併前一段 {into_prev}）")
    print(
        f"  這些段現在的轉錄秒數合計 {now:.0f} 秒 → 併段（預測）{new:.0f} 秒；短段的重試少掉 {retries} 次"
    )
    last_short = sum(v[-1][2] - v[-1][1] < SHORT for v in jobs.values())
    print(f"\n最後一段 <3 秒的錄音 {last_short}；其中併進前一段的 {len(end)}")
    if end:
        d = [b - a for a, b in end]
        print(
            f"  按停止後等的轉錄秒數：現在中位 {statistics.median(a for a, _ in end):.2f} → "
            f"併段 {statistics.median(b for _, b in end):.2f}；增加中位 {statistics.median(d):+.2f}、"
            f"p10 {np.percentile(d, 10):+.2f}、p90 {np.percentile(d, 90):+.2f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
