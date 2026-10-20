"""When FW and local Qwen disagree on a 3-10 s segment, which one reads wrong (2026-10-21).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 26, on top of item 25
(`mid_segment_qwen.py`). A large disagreement only says the two listeners differ; whether it is
worth a place in the review queue depends on whether the FW side is the broken one. Two Haiku
subagents judge each side blind, with the prompt of `scripts/prompts/ai-review-judge.md` cut to two
transcripts (A/B order and question order shuffled per judge; the judge does not know which is
production). Text only, so it catches errors visible in the text; a fluent wrong word reads fine.

Questions: every segment with a disagreement over 30%, a fixed-seed sample of the 10-30% bin,
negative controls (identical after normalisation, at least 8 characters) and positive controls
(a negative control whose FW text gets one phrase looped four times, the shape of a decoding loop).

    uv run python experiments/disagreement_judge.py build      # batches for two judges
    uv run python experiments/disagreement_judge.py score      # after the judges wrote answers
    uv run python experiments/disagreement_judge.py build --min-sec 10 --max-sec 10000  # item 28

The default range is 3-10 s (item 26, files directly in the output folder); another range writes to
a subfolder named after it. If a range has more than N_BIG large disagreements, N_BIG are sampled.

Batches, keys, answers and `fw_bad.json` (keys both judges say FW reads wrong, to listen to) stay
in `data/logs/review/disagreement_judge/` (gitignored, they hold transcripts). Printed output is
counts only.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from long_segment_qwen import DB, REVIEW, S2T, baseline, load_new  # noqa: E402
from mid_segment_qwen import BIG, rate  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402

from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.eval.signals import scan_segment  # noqa: E402

OUT = REVIEW / "disagreement_judge"
MID = 0.1
N_BIG, N_MID, N_NEG, N_POS = 40, 40, 15, 10
JUDGES = (1, 2)


def out_dir(lo: float, hi: float) -> Path:
    return OUT if (lo, hi) == (3.0, 10.0) else OUT / f"{lo:g}-{hi:g}"


def population(lo: float, hi: float) -> tuple[dict, dict, dict]:
    recs = {
        f"{r['job_id']}:{r['segment_index']}": r
        for r in load_segments(DB)
        if lo <= (r["audio_sec"] or 0) < hi and r["processed_text"].strip()
    }
    qw = {**baseline(), **load_new()}
    keys = [k for k in recs if k in qw]
    cer = {k: rate(qw[k], recs[k]["processed_text"]) for k in keys}
    return recs, qw, cer


def loop(text: str, rng: random.Random) -> str:
    n = 4 if len(text) >= 8 else 2
    i = rng.randrange(0, max(len(text) - n, 1))
    return text[: i + n] + text[i : i + n] * 3 + text[i + n :]


def build(lo: float, hi: float) -> None:
    recs, qw, cer = population(lo, hi)
    out = out_dir(lo, hi)
    rng = random.Random(0)
    big = sorted(k for k in cer if cer[k] > BIG)
    if len(big) > N_BIG:
        big = sorted(rng.sample(big, N_BIG))
    mid = sorted(k for k in cer if MID < cer[k] <= BIG)
    zero = sorted(
        k for k in cer if cer[k] == 0 and len(normalize(recs[k]["processed_text"], S2T)) >= 8
    )
    mid = rng.sample(mid, min(N_MID, len(mid)))
    controls = rng.sample(zero, min(N_NEG + N_POS, len(zero)))
    neg, pos = controls[:N_NEG], controls[N_NEG:]
    items = []
    for group, ks in (("big", big), ("mid", mid), ("neg", neg), ("pos", pos)):
        for k in ks:
            fw = recs[k]["processed_text"]
            items.append(
                {
                    "key": k,
                    "group": group,
                    "fw": loop(fw, rng) if group == "pos" else fw,
                    "qw": qw[k],
                    "sec": round(recs[k]["audio_sec"], 2),
                }
            )
    out.mkdir(parents=True, exist_ok=True)
    for j in JUDGES:
        r = random.Random(100 + j)
        order = items[:]
        r.shuffle(order)
        keyrows, rows = [], []
        for n, it in enumerate(order, 1):
            fw_is_a = r.random() < 0.5
            a, b = (it["fw"], it["qw"]) if fw_is_a else (it["qw"], it["fw"])
            rows.append({"id": f"q{n:03d}", "sec": it["sec"], "A": a, "B": b})
            keyrows.append(
                {
                    "id": f"q{n:03d}",
                    "key": it["key"],
                    "group": it["group"],
                    "fw": "A" if fw_is_a else "B",
                }
            )
        (out / f"batch_{j}.jsonl").write_text(
            "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8"
        )
        (out / f"key_{j}.json").write_text(json.dumps(keyrows, indent=1), encoding="utf-8")
    print(
        f"題目 {len(items)}：差異 > {BIG:.0%} {len(big)}、{MID:.0%}–{BIG:.0%} 抽 {len(mid)}、陰性 {len(neg)}、陽性 {len(pos)}"
    )
    print(f"有 Qwen 的段 {len(cer)}；批次寫到 {out}（batch_1／batch_2）")


def score(lo: float, hi: float) -> None:
    recs, _, cer = population(lo, hi)
    out = out_dir(lo, hi)
    judged: dict[str, list[tuple[str, str]]] = {}
    group: dict[str, str] = {}
    for j in JUDGES:
        keyrows = {
            r["id"]: r for r in json.loads((out / f"key_{j}.json").read_text(encoding="utf-8"))
        }
        for line in (out / f"answer_{j}.jsonl").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            a = json.loads(line)
            kr = keyrows[a["id"]]
            fw_side, qw_side = kr["fw"], "B" if kr["fw"] == "A" else "A"
            judged.setdefault(kr["key"], []).append((a[fw_side], a[qw_side]))
            group[kr["key"]] = kr["group"]
    both = {k: v for k, v in judged.items() if len(v) == len(JUDGES)}
    print(f"兩個裁判都答了 {len(both)}／{len(group)} 題")

    def verdict(v: list[tuple[str, str]], side: int) -> str:
        labels = {x[side] for x in v}
        return labels.pop() if len(labels) == 1 else "不一致"

    agree = sum(v[0] == v[1] for v in both.values())
    print(f"兩個裁判 FW／QW 兩邊都判一樣的題 {agree}／{len(both)}")
    print("\n組別        題數  FW 有錯  QW 有錯  兩邊可用  其他（無法判斷或裁判不一致）")
    for g in ("pos", "neg", "big", "mid"):
        ks = [k for k in both if group[k] == g]
        if not ks:
            continue
        v = {k: (verdict(both[k], 0), verdict(both[k], 1)) for k in ks}
        fw_bad = sum(f == "有錯" for f, _ in v.values())
        qw_bad = sum(q == "有錯" for _, q in v.values())
        ok = sum(x == ("可用", "可用") for x in v.values())
        other = sum("有錯" not in x and x != ("可用", "可用") for x in v.values())
        print(f"{g:10} {len(ks):5d}  {fw_bad:7d}  {qw_bad:7d}  {ok:8d}  {other}")
    ks = [k for k in both if group[k] in ("big", "mid") and verdict(both[k], 0) == "有錯"]
    flagged = sum(bool(scan_segment(recs[k]["_segment"])) for k in ks)
    print(f"\nFW 被判有錯的 {len(ks)} 段裡，現有訊號標到 {flagged} 段")
    rows = [{"key": k, "group": group[k], "cer": round(cer[k], 3)} for k in sorted(ks)]
    (out / "fw_bad.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    print(f"這 {len(ks)} 段的 key 寫到 {out / 'fw_bad.json'}（給人耳抽聽）")
    for g in ("big", "mid"):
        xs = sorted(cer[k] for k in both if group[k] == g)
        if xs:
            print(f"{g} 組差異率中位數 {xs[len(xs) // 2]:.0%}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("build", "score"))
    ap.add_argument("--min-sec", type=float, default=3.0)
    ap.add_argument("--max-sec", type=float, default=10.0)
    args = ap.parse_args()
    (build if args.cmd == "build" else score)(args.min_sec, args.max_sec)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
