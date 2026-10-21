"""How much of the short-segment errors do the current offline signals miss? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, add-on 「現行離線訊號對 <3 秒強錯的覆蓋」.
`voiced_cps.py` found that characters per second separates hallucinations on segments under 2 s,
where `cps-high` does not run (`CPS_MIN_AUDIO_SEC = 2.0`). This runs `scan_segment` on every
segment of the 2026-10-20 <3 s tiers (not formally frozen yet, roadmap E) and counts, per tier,
how many no signal flags, with and without the formatting signals, and with `cps-high` lifted to
all lengths (characters per segment second > CPS_HIGH). No model runs; history is read-only.

    uv run python experiments/short_signal_coverage.py

Prints counts only (no text).
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from particle_agreement import clauses  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.signals import CPS_HIGH, scan_segment  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
FORMAT = {"simplified-residual", "halfwidth-punct", "cjk-spacing", "no-comma-long"}
GROUPS = ("strong 多寫", "strong 其他", "boundary_error", "split", "boundary_other", "clean")


def main() -> int:
    diag, meta = load_sources()
    recs = {f"{r['job_id']}:{r['segment_index']}": r for r in load_segments(DB)}
    rows = []
    for key in sorted(meta):
        rec = recs.get(key)
        if rec is None or not rec["audio_sec"]:
            continue
        n = len(clauses(rec["processed_text"] or "")[0])
        if n == 0:  # as in voiced_cps.py
            continue
        others = [len(clauses(v)[0]) for k, v in diag[key].items() if k in ("qw", "aa", "f3")]
        tier = meta[key]["tier"]
        if tier == "strong":
            tier = "strong 多寫" if others and n > max(others) else "strong 其他"
        if tier not in GROUPS:
            continue
        names = {h.name for h in scan_segment(rec["_segment"])}
        lifted = n / rec["audio_sec"] > CPS_HIGH
        rows.append((tier, names, lifted))

    print("<3 秒層級：各層級沒有任何訊號的段數（括號是被標到的比例）")
    print("  層級              段數   任一訊號沒中   排除格式類沒中   ＋不限段長 cps-high 後沒中")
    for g in GROUPS:
        v = [r for r in rows if r[0] == g]
        if not v:
            continue
        a = sum(not r[1] for r in v)
        b = sum(not (r[1] - FORMAT) for r in v)
        c = sum(not (r[1] - FORMAT) and not r[2] for r in v)
        print(
            f"  {g:16} {len(v):5d}   {a:5d}（{1 - a / len(v):4.0%}）   {b:5d}（{1 - b / len(v):4.0%}）"
            f"   {c:5d}（{1 - c / len(v):4.0%}）"
        )

    print("\n各訊號在各層級標到的段數（不限段長 cps-high 另列）")
    count = {g: Counter() for g in GROUPS}
    for g, names, lifted in rows:
        count[g].update(names)
        if lifted:
            count[g]["(不限段長 cps-high)"] += 1
    sigs = sorted({s for c in count.values() for s in c})
    print("  訊號                 " + "".join(f"{g:>16}" for g in GROUPS))
    for s in sigs:
        print(f"  {s:20} " + "".join(f"{count[g][s]:>16d}" for g in GROUPS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
