"""What the very short segments cost in transcription time, over all of the history (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 16. Item 5 found that only segments
of 0.32 s or less can be told apart as content-free from the audio alone, and that few segments
are that short. This counts, from `data/logs/history.sqlite3` (read-only), per duration band:
segments, audio seconds, transcription seconds (all attempts summed where attempts are stored,
the segment's own time otherwise) and how many took 1.5 s or more (the D14 threshold); and, for
the segments retried after a slow first attempt (asr_attempts, from 2026-08-12), whether a later
attempt was adopted, by duration. Since D15/D16 (2026-09-01) a segment under
`min_hallucination_audio_sec` that is still slow after the RMS retry is rejected, so for those an
adopted later attempt is a rescue.

    uv run python experiments/short_segment_cost.py
Counts only; no transcript text is printed or written.
"""

from __future__ import annotations

import sqlite3
import statistics
from collections import Counter, defaultdict

from asr_input.paths import logs_dir

DB = logs_dir() / "history.sqlite3"
BANDS = ((0.0, 0.33), (0.33, 0.5), (0.5, 1.0), (1.0, 3.0), (3.0, float("inf")))
SLOW = 1.5
D15_FROM = "2026-09-02"


def band(sec: float) -> str:
    for lo, hi in BANDS:
        if lo <= sec < hi:
            return f"{lo:g}–{hi:g}s" if hi != float("inf") else f"≥{lo:g}s"
    raise ValueError(sec)


def main() -> int:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    attempts = defaultdict(list)
    for job, idx, kind, sec, adopted in con.execute(
        "select job_id, segment_index, kind, transcribe_sec, adopted from asr_attempts"
        " order by job_id, segment_index, attempt_index"
    ):
        attempts[(job, idx)].append((kind, sec or 0.0, adopted))
    rows = con.execute(
        "select s.job_id, s.segment_index, s.audio_sec, s.transcribe_sec, s.processed_text,"
        " j.created_at, (select max(segment_index) from segments t where t.job_id = s.job_id)"
        " from segments s join jobs j on j.id = s.job_id"
    ).fetchall()

    by = defaultdict(list)
    for job, idx, audio, own, text, created, last in rows:
        tried = attempts.get((job, idx))
        spent = sum(x[1] for x in tried) if tried else (own or 0.0)
        by[band(audio or 0.0)].append((audio or 0.0, spent, bool((text or "").strip())))
    total = sum(x[1] for xs in by.values() for x in xs)
    print(f"{len(rows)} 段，轉錄共 {total:.0f} 秒")
    print("時長帶  段數  音訊秒  轉錄秒（佔全部）  轉錄中位數  ≥1.5 秒  輸出非空")
    for name in [band(lo) for lo, _ in BANDS]:
        xs = by[name]
        spent = sum(x[1] for x in xs)
        print(
            f"{name:8} {len(xs):5d} {sum(x[0] for x in xs):7.0f} {spent:8.1f}（{100 * spent / total:4.1f}%）"
            f" {statistics.median(x[1] for x in xs):6.2f} {sum(x[1] >= SLOW for x in xs):6d}"
            f" {sum(x[2] for x in xs):6d}"
        )

    print(f"\n{D15_FROM} 起不到 0.5 秒的段")
    out = Counter()
    for job, idx, audio, own, text, created, last in rows:
        if (audio or 0) < 0.5 and created >= D15_FROM:
            tried = attempts.get((job, idx), [])
            spent = sum(x[1] for x in tried) or (own or 0.0)
            kept = bool((text or "").strip())
            out["段數"] += 1
            out["輸出非空"] += kept
            if not kept:
                out["捨棄"] += 1
                out["捨棄的轉錄秒"] += spent
                out["捨棄且是最後一段"] += idx == last
                out["捨棄且 ≤0.32 秒"] += audio <= 0.32
    print(
        "  "
        + "、".join(f"{k} {v:.1f}" if isinstance(v, float) else f"{k} {v}" for k, v in out.items())
    )

    print("\n第一次偏慢、有重試的段（短於 3 秒）：後面的嘗試有沒有被採用")
    res = Counter()
    durations = {(j, i): a for j, i, a, *_ in rows}
    for key, xs in attempts.items():
        audio = durations.get(key)
        if len(xs) < 2 or audio is None or audio >= 3.0:
            continue
        res[(band(audio), any(x[2] for x in xs[1:]))] += 1
    for (name, rescued), n in sorted(res.items()):
        print(f"  {name} {'救回' if rescued else '沒救回'} {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
