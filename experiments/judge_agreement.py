"""How stable the E2 writing-judge labels are: the same real pairs judged a second time (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 21. E2 (`normalize_eval.py judge-build`)
had each real pair judged once by a Sonnet subagent; the conclusion "of the 187 pairs judged only
writing, normalisation folds 150" uses those labels as they are. Here every real pair of
`data/logs/review/normalize/e2_answers.json` is judged again with the same prompt
(`scripts/prompts/normalize-judge.md`, main version), in new batches (other neighbours, new A/B
order, fixed seed 1) by other subagents, with fresh positive and negative controls from E1.

    uv run python experiments/judge_agreement.py build      # batches into .../normalize/rejudge/
    uv run python experiments/judge_agreement.py score

Printed output is counts only: agreement per first-round label, Cohen's kappa over the four
labels, and the 150 / 37 split of the first round's only-writing pairs under the second round.
Batches and answers contain transcripts and stay under `data/logs/review/normalize/rejudge/`.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter

import opencc

from asr_input.eval.normalize import normalize
from asr_input.paths import logs_dir

OUT = logs_dir() / "review" / "normalize"
DIR = OUT / "rejudge"
S2T = opencc.OpenCC("s2t").convert
SEED = 1
SIZE = 90
LABELS = ("等價", "同音異字", "聽法不同", "判斷不了")

# 2026-10-22: 「只差寫法」 renamed 「等價」; result files written before that keep the old label
OLD_LABELS = {"只差寫法": "等價"}


def build() -> None:
    real = json.loads((OUT / "e2_answers.json").read_text(encoding="utf-8"))
    e1 = [json.loads(x) for x in (OUT / "e1_synth.jsonl").read_text(encoding="utf-8").splitlines()]
    rng = random.Random(SEED)
    k = max(1, round(len(real) * 0.04))
    pos = [it for it in e1 if it["expect"] == "same" and it["kind"] != "punct_space"]
    neg = [it for it in e1 if it["kind"] in ("sub_random", "del_char", "ins_char", "swap")]
    items = [{"kind": "real", "first": i, "a": r["a"], "b": r["b"]} for i, r in enumerate(real)]
    items += [{"kind": "positive", "a": it["a"], "b": it["b"]} for it in rng.sample(pos, k)]
    items += [{"kind": "negative", "a": it["a"], "b": it["b"]} for it in rng.sample(neg, k)]
    rng.shuffle(items)
    DIR.mkdir(parents=True, exist_ok=True)
    for old in DIR.glob("batch_*.jsonl"):
        old.unlink()
    key = {}
    for i, it in enumerate(items):
        qid = f"r{i:04d}"
        a, b = (it["b"], it["a"]) if rng.random() < 0.5 else (it["a"], it["b"])
        key[qid] = {"kind": it["kind"], "first": it.get("first")}
        with (DIR / f"batch_{i // SIZE:02d}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"id": qid, "A": a, "B": b}, ensure_ascii=False) + "\n")
    (DIR / "key.json").write_text(json.dumps(key, indent=1), encoding="utf-8")
    c = Counter(v["kind"] for v in key.values())
    print(
        f"{len(key)} 題（實際 {c['real']}、陽性 {c['positive']}、陰性 {c['negative']}），{(len(key) - 1) // SIZE + 1} 批"
    )


def kappa(pairs: list[tuple[str, str]]) -> float:
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[x] * cb[x] for x in LABELS) / n / n
    return (po - pe) / (1 - pe)


def score() -> None:
    real = json.loads((OUT / "e2_answers.json").read_text(encoding="utf-8"))
    for r in real:
        r["label"] = OLD_LABELS.get(r["label"], r["label"])
    key = json.loads((DIR / "key.json").read_text(encoding="utf-8"))
    ans = {}
    for p in sorted(DIR.glob("answer_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                a = json.loads(line)
                a["label"] = OLD_LABELS.get(a.get("label"), a.get("label"))
                ans[a["id"]] = a
    print(f"{len(key)} 題，回答 {len(ans)}，缺 {len(set(key) - set(ans))}")
    for kind in ("positive", "negative"):
        c = Counter(ans[q]["label"] for q, v in key.items() if v["kind"] == kind and q in ans)
        print(f"  {kind}：" + "、".join(f"{k} {n}" for k, n in c.most_common()))
    pairs, folded = [], []
    for q, v in key.items():
        if v["kind"] != "real" or q not in ans or ans[q].get("label") not in LABELS:
            continue
        r = real[v["first"]]
        pairs.append((r["label"], ans[q]["label"]))
        folded.append(normalize(r["a"], S2T) == normalize(r["b"], S2T))
    print(
        f"\n實際 {len(pairs)} 對：兩次一致 {sum(a == b for a, b in pairs)}，kappa {kappa(pairs):.2f}"
    )
    print("第一次 → 第二次")
    for lab in LABELS:
        c = Counter(b for a, b in pairs if a == lab)
        if c:
            print(
                f"  {lab} {sum(c.values())}：" + "、".join(f"{k} {n}" for k, n in c.most_common())
            )
    for name, want in (("收回", True), ("沒收回", False)):
        c = Counter(b for (a, b), f in zip(pairs, folded) if a == "等價" and f == want)
        print(
            f"第一次等價、正規化{name} {sum(c.values())}："
            + "、".join(f"{k} {n}" for k, n in c.most_common())
        )
    both = [f for (a, b), f in zip(pairs, folded) if a == b == "等價"]
    print(f"兩次都判等價 {len(both)}，正規化收回 {sum(both)}")
    other = Counter(f for (a, b), f in zip(pairs, folded) if a != "等價" and b == "等價")
    print(f"只有第二次判等價 {sum(other.values())}，正規化收回 {other[True]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("build", "score"))
    args = ap.parse_args()
    build() if args.cmd == "build" else score()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
