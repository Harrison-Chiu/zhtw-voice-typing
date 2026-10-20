"""Does FW mishear more lately? FW against local Qwen, character by character, by month (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 24. Item 23 showed FW writes as many
characters as Qwen3-ASR 1.7B in late October (ratio 0.997), so FW does not drop words; a
same-length mishearing does not show in a character count, though. This takes a fixed-seed
random sample of segments of 3 s or more per month (the item-19 baseline was review candidates,
which lean towards hard segments, so it cannot be compared across months) and reports the CER of
FW against Qwen after the seven-step normalisation of `asr_input.eval.normalize` (and after s2t
only, for comparison). Neither side is the truth: a higher CER means the two listeners disagree
more, which is what a drop in FW accuracy would look like.

    uv run python experiments/monthly_disagreement.py                       # report what exists
    CUDA_VISIBLE_DEVICES= uv run python experiments/monthly_disagreement.py --run --device cpu

Qwen texts are shared with `long_segment_qwen.py` (same jsonl, keyed by segment). Segments with
an empty `processed_text` (fallback before 2026-09-01) are left out. Counts only; no transcript
text is printed or written.
"""

from __future__ import annotations

import argparse
import random
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from accuracy_trend import month  # noqa: E402
from long_segment_qwen import DB, LONG, S2T, baseline, load_new, transcribe  # noqa: E402

from asr_input.eval.metrics import error_rate  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402


def pooled(rates: list) -> float:
    errors = sum(r.substitutions + r.deletions + r.insertions for r in rates)
    return errors / max(sum(r.ref_length for r in rates), 1)


def interval(rates: list, rng: random.Random, n: int = 1000) -> tuple[float, float]:
    """95% bootstrap interval of the pooled CER, resampling segments."""
    xs = sorted(pooled([rng.choice(rates) for _ in rates]) for _ in range(n))
    return xs[int(n * 0.025)], xs[int(n * 0.975) - 1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-month", type=int, default=50, help="segments sampled per month")
    ap.add_argument("--run", action="store_true", help="transcribe sampled segments without Qwen")
    ap.add_argument("--device", default="cuda", help="cuda, or cpu to leave the GPU alone")
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    created = dict(con.execute("select id, created_at from jobs"))
    fw: dict[str, str] = {}
    by_month: dict[str, list[str]] = defaultdict(list)
    for j, i, text in con.execute(
        "select job_id, segment_index, processed_text from segments"
        " where audio_sec >= ? order by job_id, segment_index",
        (LONG,),
    ):
        if (text or "").strip():
            key = f"{j}:{i}"
            fw[key] = text
            by_month[month(created[j])].append(key)
    rng = random.Random(0)
    sample = {
        mo: sorted(rng.sample(ks, min(args.per_month, len(ks)))) for mo, ks in by_month.items()
    }

    qw = {**baseline(), **load_new()}
    missing = [k for mo in sorted(sample) for k in sample[mo] if k not in qw]
    print(f"每月抽 {args.per_month} 段 ≥ {LONG:g} 秒，還沒有 Qwen 的 {len(missing)} 段")
    if args.run and missing:
        transcribe(con, missing, args.device)
        qw = {**baseline(), **load_new()}

    boot = random.Random(1)
    print("\n月份        段數  CER 七步（95% 區間）       CER 只 s2t  有差異的段  替換／刪除／插入")
    for mo in sorted(sample):
        keys = [k for k in sample[mo] if k in qw]
        if not keys:
            continue
        full = [error_rate(normalize(qw[k], S2T), normalize(fw[k], S2T)) for k in keys]
        base = [error_rate(normalize(qw[k], S2T, ()), normalize(fw[k], S2T, ())) for k in keys]
        lo, hi = interval(full, boot)
        diff = sum(r.substitutions + r.deletions + r.insertions > 0 for r in full)
        s, d, i = (
            sum(getattr(r, a) for r in full) for a in ("substitutions", "deletions", "insertions")
        )
        print(
            f"{mo:10} {len(keys):4d}  {pooled(full):6.2%}（{lo:.2%}–{hi:.2%}）  {pooled(base):9.2%}"
            f"  {diff:4d}／{len(keys)}  {s}／{d}／{i}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
