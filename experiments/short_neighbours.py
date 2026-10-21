"""How far is a short segment from its neighbours, and how long are they? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, item A: decoding a segment under 1 s together
with its neighbour made the large hallucinations disappear and kept agreeing content, but the merge
went wrong where the neighbour was itself short. Before any VAD merge rule can be drawn (how long a
pause to bridge, what to do when both sides are short), this counts, over the recordings that keep
sample positions, the pause to each neighbour and the neighbour's length for every short segment,
and splits the item-A outcomes by the neighbour's length.

    uv run python experiments/short_neighbours.py

Counts only; reads history.sqlite3 read-only and `data/logs/review/short_merge/runs.jsonl`.
"""

from __future__ import annotations

import json
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from short_content import classify, f  # noqa: E402
from short_merge import extra_and_kept  # noqa: E402
from source_styles import load_sources  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
RUNS = ROOT / "data" / "logs" / "review" / "short_merge" / "runs.jsonl"
BANDS = ((1.0, "<1 秒"), (3.0, "1–3 秒"))
GAPS = (0.5, 1.0, 1.5, 2.0, 3.0, 5.0)
NB = ((1.0, "鄰段 <1 秒"), (3.0, "鄰段 1–3 秒"), (float("inf"), "鄰段 ≥3 秒"))


def nb_band(sec: float) -> str:
    return next(label for top, label in NB if sec < top)


def main() -> int:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    q = (
        "SELECT s.job_id, s.segment_index, s.start_sample, s.end_sample, j.sample_rate "
        "FROM segments s JOIN jobs j ON j.id = s.job_id WHERE s.start_sample IS NOT NULL"
    )
    jobs: dict[str, list[tuple]] = defaultdict(list)
    for job, idx, a, b, sr in con.execute(q):
        jobs[job].append((idx, a / sr, b / sr))
    for v in jobs.values():
        v.sort()
    print(f"有取樣位置的錄音 {len(jobs)}、段 {sum(len(v) for v in jobs.values())}")

    for top, label in BANDS:
        low = 0.0 if top == 1.0 else 1.0
        gaps, shorts, alone, n, target = [], Counter(), 0, 0, 0
        for segs in jobs.values():
            for i, (_, a, b) in enumerate(segs):
                if not low <= b - a < top:
                    continue
                n += 1
                near = []
                if i > 0:
                    near.append((a - segs[i - 1][2], segs[i - 1][2] - segs[i - 1][1]))
                if i + 1 < len(segs):
                    near.append((segs[i + 1][1] - b, segs[i + 1][2] - segs[i + 1][1]))
                if not near:
                    alone += 1
                    continue
                target += any(g <= 2.0 and s >= 3.0 for g, s in near)
                gap, sec = min(near)
                gaps.append(gap)
                shorts[nb_band(sec)] += 1
        print(f"\n{label}：{n} 段（整段錄音只有這一段 {alone}）")
        print(
            f"  到最近鄰段的停頓：中位 {statistics.median(gaps):.2f} 秒；"
            + "、".join(
                f"≤{g:g} 秒 {100 * sum(x <= g for x in gaps) / len(gaps):.0f}%" for g in GAPS
            )
        )
        print("  最近鄰段的長度：" + "、".join(f"{k} {shorts[k]}" for _, k in NB))
        print(
            f"  前後任一邊有「≥3 秒、停頓 ≤2 秒」的鄰段：{target}／{n}（{100 * target / n:.0f}%）"
        )

    if not RUNS.exists():
        return 0
    sources, meta = load_sources()
    rows = [json.loads(x) for x in RUNS.read_text(encoding="utf-8").splitlines() if x.strip()]
    for top, label in BANDS:
        low = 0.0 if top == 1.0 else 1.0
        by: dict[str, list[float]] = defaultdict(list)
        lost: Counter = Counter()
        for r in rows:
            if not low <= meta[r["key"]]["sec"] < top:
                continue
            job, idx = r["neighbour"].rsplit(":", 1)
            seg = next((s for s in jobs.get(job, []) if s[0] == int(idx)), None)
            if seg is None:
                continue
            cls, _ = classify(sources[r["key"]])
            _, kept = extra_and_kept(f(r["M"]), f(r["N"]), r["side"])
            b = nb_band(seg[2] - seg[1])
            by[b].append(kept)
            if kept < 0.8:
                lost[b] += 1
            if cls == "只有 FW 有":
                lost[f"{b} 只有 FW 有"] += 1
        if not by:
            continue
        print(f"\n第 A 項 {label}案例，依併進去的鄰段長度")
        for _, b in NB:
            ks = by.get(b, [])
            if ks:
                print(
                    f"  {b:10} {len(ks):3d} 例  N 保留平均 {statistics.mean(ks):.2f}、<80% {lost[b]} 例"
                    f"；這一組裡只有 FW 有的案例 {lost[f'{b} 只有 FW 有']}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
