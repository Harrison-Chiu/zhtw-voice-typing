"""Rescore every saved model output on gold v2 and compare with v1 (2026-12-09).

Plan: docs/nightly/2026-12-09_gold改版與全log偵測/plan.md B1; spec: docs/asr-benchmark-proposal.md §3.4.

Inputs (all already on disk, nothing is transcribed again):
- marked answers: data/logs/benchmark/gold_v2/gold-v2-7.json (private: contains transcripts)
- model outputs: experiments/results/breeze_asr25/<engine>.jsonl (rows with "key" and "text")
- v1 answers: experiments/results/breeze_asr25/items.json group "gold" (`marks-gold-7`)

Outputs:
- data/logs/benchmark/gold_v2/report.md: per-engine table and per-segment differences (private)
- stdout: statistics only (rates, counts, intervals), safe to copy into progress/report

    uv run python experiments/gold_v2_score.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import opencc

from asr_input.eval.gold_v2 import Totals, paired_bootstrap, parse_marked, score_segment
from asr_input.eval.metrics import error_rate
from asr_input.eval.normalize import STEPS, normalize

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "experiments" / "results" / "breeze_asr25"
GOLD = ROOT / "data" / "logs" / "benchmark" / "gold_v2" / "gold-v2-7.json"
REPORT = GOLD.with_name("report.md")
S2T = opencc.OpenCC("s2t").convert
V1_STEPS = tuple(s for s in STEPS if s != "repeat")  # what breeze_asr25.py report used


def v1_cer(ref: str, hyp: str) -> tuple[int, int]:
    r = error_rate(normalize(ref, S2T, V1_STEPS), normalize(hyp, S2T, V1_STEPS))
    return r.substitutions + r.deletions + r.insertions, r.ref_length


def load_outputs() -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for p in sorted(OUT_DIR.glob("*.jsonl")):
        rows = {}
        for line in p.read_text("utf-8").splitlines():
            r = json.loads(line)
            if "text" in r and "key" in r:
                rows[r["key"]] = r["text"]
        out[p.stem] = rows
    return out


def main() -> int:
    gold = json.loads(GOLD.read_text("utf-8"))
    items = gold["items"]
    keys = [it["key"] for it in items]
    v1 = {
        it["key"]: it["ref"]
        for it in json.loads((OUT_DIR / "items.json").read_text("utf-8"))
        if it["group"] == "gold"
    }
    outputs = load_outputs()
    engines = [e for e, rows in outputs.items() if all(k in rows for k in keys)]
    skipped = sorted(set(outputs) - set(engines))
    slots = {it["key"]: parse_marked(it["marked"], S2T) for it in items}
    blocks = [k.split(":")[0] for k in keys]

    per: dict[str, dict] = {}
    for e in engines:
        tot = Totals()
        segs = []
        v1e = v1n = 0
        for k in keys:
            sc = score_segment(slots[k], outputs[e][k], S2T)
            tot.add(sc)
            segs.append(sc)
            a, b = v1_cer(v1[k], outputs[e][k])
            v1e, v1n = v1e + a, v1n + b
        per[e] = {"tot": tot, "segs": segs, "v1": v1e / v1n}

    def rank(metric) -> dict[str, int]:
        order = sorted(engines, key=metric)
        return {e: i + 1 for i, e in enumerate(order)}

    r1 = rank(lambda e: per[e]["v1"])
    r2 = rank(lambda e: per[e]["tot"].error_rate)

    uncertain = sum(s.kind == "uncertain" for k in keys for s in slots[k])
    required = per[engines[0]]["tot"].required
    print(f"gold-v2-7: {len(keys)} segments, {required} required chars, {uncertain} unheard spots")
    print(f"engines scored: {len(engines)}; skipped (missing segments): {skipped}")
    head = (
        f"{'engine':20s} {'v1':>6s} {'r1':>3s} {'v2err':>6s} {'r2':>3s} {'verb':>6s} "
        f"{'input':>6s}  sub/del/ins  fill+ fill- rep+ rep- alt"
    )
    print(head)
    lines = []
    for e in sorted(engines, key=lambda x: per[x]["tot"].error_rate):
        t = per[e]["tot"]
        p = t.preferences
        fill_k = p["optional_kept:filler"] + p["filler_inserted"]
        fill_d = p["optional_dropped:filler"]
        rep_k = p["optional_kept:repeat"] + p["repeat_inserted"]
        rep_d = p["optional_dropped:repeat"]
        row = (
            f"{e:20s} {per[e]['v1']:6.1%} {r1[e]:3d} {t.error_rate:6.1%} {r2[e]:3d} "
            f"{t.verbatim_rate:6.1%} {t.input_ready_rate:6.1%}  "
            f"{t.error_types['substitution']:3d}/{t.error_types['deletion']:3d}/"
            f"{t.error_types['insertion']:3d}  {fill_k:5d} {fill_d:5d} {rep_k:4d} {rep_d:4d} "
            f"{p['alt_variant']:3d}"
        )
        print(row)
        lines.append(row)

    print(
        "\npaired blockwise bootstrap vs fw (error rate diff = engine - fw, 95% CI, 10k resamples):"
    )
    boot_lines = []
    if "fw" in per:
        base = [(s.error_count, s.required_chars) for s in per["fw"]["segs"]]
        for e in sorted(engines, key=lambda x: per[x]["tot"].error_rate):
            if e == "fw":
                continue
            other = [(s.error_count, s.required_chars) for s in per[e]["segs"]]
            b = paired_bootstrap(base, other, blocks, n=10_000, seed=0)
            row = (
                f"{e:20s} diff={b['diff']:+6.1%} CI=[{b['low']:+6.1%}, {b['high']:+6.1%}] "
                f"P(engine worse)={b['p_b_worse']:.2f}"
            )
            print(row)
            boot_lines.append(row)

    # private report with per-segment differences
    md = [
        "# gold v2 重算（私密：含逐字稿）",
        "",
        "```",
        head,
        *lines,
        "```",
        "",
        "```",
        *boot_lines,
        "```",
    ]
    for it in items:
        k = it["key"]
        md += ["", f"## {k}", "", f"答案：`{it['marked']}`", ""]
        md += [f"- 判定：{d}" for d in it.get("decisions", [])]
        for e in engines:
            sc = per[e]["segs"][keys.index(k)]
            diffs = [f"{o.op}:{o.ref or '∅'}→{o.hyp or '∅'}" for o in sc.ops if o.op != "match"]
            md.append(f"- {e}: err={sc.error_count} {' '.join(diffs)}")
    REPORT.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nprivate report: {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
