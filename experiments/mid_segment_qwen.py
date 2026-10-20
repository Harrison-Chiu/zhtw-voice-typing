"""Which 3-10 s segments do FW and local Qwen disagree on, and do the signals catch them (2026-10-21).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 25. Segments under 3 s already have a
Qwen text for 742 of 747 (the diagnosis file of `source_styles.load_sources`), and items 23 and 24
sampled segments of 3 s or more by month. This fills in Qwen3-ASR 1.7B for every segment from 3
to 10 s, so the offline signals of `asr_input.eval.signals` (the ones `scripts/scan_error_candidates.py`
uses to pick review candidates) can be scored against the whole population instead of the
candidates they picked: for each signal, how many of the segments it flags have a large
FW-against-Qwen disagreement after the seven-step normalisation, and how many large disagreements
no signal flags. Neither listener is the truth; a large disagreement is a segment worth a look.

    uv run python experiments/mid_segment_qwen.py                                   # report
    CUDA_VISIBLE_DEVICES= uv run python experiments/mid_segment_qwen.py --run --device cpu

Segments are transcribed in a fixed random order (seed 0), so a partial run is a random sample and
the report is valid at any point. Qwen texts go to the jsonl of `long_segment_qwen.py` (gitignored).
Segments with an empty `processed_text` (fallback before 2026-09-01) are left out. The keys of the
large disagreements no signal flags go to `data/logs/review/mid_segment_unflagged_<min>-<max>.json`
(keys and rates only). Printed output is counts only.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from accuracy_trend import month  # noqa: E402
from long_segment_qwen import DB, REVIEW, S2T, baseline, load_new, transcribe  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402

from asr_input.eval.metrics import error_rate  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.eval.signals import scan_segment  # noqa: E402

BIG = 0.3
BINS = [(0.0, "0"), (0.1, "≤10%"), (0.3, "10–30%"), (0.6, "30–60%"), (float("inf"), "> 60%")]


def rate(ref: str, hyp: str) -> float:
    r = error_rate(normalize(ref, S2T), normalize(hyp, S2T))
    return (r.substitutions + r.deletions + r.insertions) / max(r.ref_length, 1)


def bin_of(x: float) -> str:
    if x == 0:
        return "0"
    return next(label for top, label in BINS[1:] if x <= top)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-sec", type=float, default=3.0)
    ap.add_argument("--max-sec", type=float, default=10.0)
    ap.add_argument("--run", action="store_true", help="transcribe segments without Qwen")
    ap.add_argument("--device", default="cuda", help="cuda, or cpu to leave the GPU alone")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many segments")
    args = ap.parse_args()

    recs = {
        f"{r['job_id']}:{r['segment_index']}": r
        for r in load_segments(DB)
        if args.min_sec <= (r["audio_sec"] or 0) < args.max_sec and r["processed_text"].strip()
    }
    qw = {**baseline(), **load_new()}
    order = sorted(recs)
    random.Random(0).shuffle(order)
    missing = [k for k in order if k not in qw]
    if args.limit:
        missing = missing[: args.limit]
    minutes = sum(recs[k]["audio_sec"] for k in missing) / 60
    print(
        f"{args.min_sec:g}–{args.max_sec:g} 秒、FW 有文字的段 {len(recs)}；有 Qwen {len(recs) - len(missing)}，"
        f"還沒跑 {len(missing)} 段（音訊 {minutes:.1f} 分）"
    )
    if args.run and missing:
        con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
        transcribe(con, missing, args.device)
        qw = {**baseline(), **load_new()}

    keys = [k for k in order if k in qw]
    if not keys:
        return 0
    cer = {k: rate(qw[k], recs[k]["processed_text"]) for k in keys}
    hits = {k: {h.name for h in scan_segment(recs[k]["_segment"])} for k in keys}
    big = {k for k in keys if cer[k] > BIG}

    print(f"\n逐字差異率分布（Qwen 當參考，七步正規化後；{len(keys)} 段）")
    dist = Counter(bin_of(cer[k]) for k in keys)
    for _, label in BINS:
        print(f"  {label:7} {dist[label]:5d}（{dist[label] / len(keys):.1%}）")

    print(
        f"\n各訊號：標到的段裡差異率 > {BIG:.0%} 的比例（全部 {len(big)}／{len(keys)} = {len(big) / len(keys):.1%}）"
    )
    print("訊號                 標到  其中差異大  比例     佔全部差異大")
    count = Counter(name for k in keys for name in hits[k])
    for name, n in count.most_common():
        b = sum(name in hits[k] for k in big)
        print(f"  {name:20} {n:4d}  {b:9d}  {b / n:6.1%}  {b / max(len(big), 1):10.1%}")
    flagged = [k for k in keys if hits[k]]
    fb = sum(k in big for k in flagged)
    print(
        f"  {'任一訊號':18} {len(flagged):4d}  {fb:9d}  {fb / max(len(flagged), 1):6.1%}"
        f"  {fb / max(len(big), 1):10.1%}"
    )
    print(f"  {'沒有訊號':18} {len(keys) - len(flagged):4d}  {len(big) - fb:9d}")

    print("\n月份        段數  差異率（合併）  差異大的段")
    by = defaultdict(list)
    for k in keys:
        by[month(recs[k]["created_at"])].append(k)
    for mo in sorted(by):
        ks = by[mo]
        rates = [
            error_rate(normalize(qw[k], S2T), normalize(recs[k]["processed_text"], S2T)) for k in ks
        ]
        errors = sum(r.substitutions + r.deletions + r.insertions for r in rates)
        pooled = errors / max(sum(r.ref_length for r in rates), 1)
        nb = sum(k in big for k in ks)
        print(f"{mo:10} {len(ks):5d}  {pooled:13.2%}  {nb:4d}（{nb / len(ks):.1%}）")

    unflagged = sorted((k for k in big if not hits[k]), key=lambda k: -cer[k])
    out = REVIEW / f"mid_segment_unflagged_{args.min_sec:g}-{args.max_sec:g}.json"
    out.write_text(
        json.dumps([{"key": k, "cer": round(cer[k], 3)} for k in unflagged], indent=1),
        encoding="utf-8",
    )
    print(f"\n沒有訊號的差異大段 {len(unflagged)} 個 key 寫到 {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
