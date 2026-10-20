"""Text-only meaning check of faster-whisper against each listener (2026-10-20).

docs/error-labels-plan.md 9.7. The rules of `eval.diagnose` only pair two texts that differ in
writing (fillers, glyphs, numerals, particles, 的得地). Harrison's aim is that two texts that
mean the same pair up even when the words differ, so every pair the rules leave with a
harmful edit goes to a text judge (Claude subagent, prompt in
`scripts/prompts/semantic-match-judge.md`). Only text is sent; no audio leaves the machine.

Per item the judge sees two texts (A／B, faster-whisper on a random side, sources hidden) and
the audio length, and answers `meaning`: 一樣／差一點／同音字／不同／判斷不了, plus `fluent`
(A／B／都通／都不通). Controls mixed in, the judge is not told which:
- positive: pairs the rules call writing-only (harmful 0, not equal) -> should be 一樣
- negative: faster-whisper against a listener text of another segment -> should be 不同

build: reads `data/logs/review/diagnosis_<date>.json` (`three_way_diagnosis.py`), writes
  batches `semantic/batch_NN.jsonl` and the answer key `semantic/key.json`. `--n` takes a
  prefix of the fixed-seed order, so judging grows 1 -> 10 -> all.
score: reads `semantic/answer_NN.jsonl`, prints control results and counts per tier, writes
  `semantic/meaning.json` ({segment key: {listener: answer}}) for `three_way_diagnosis.py`.

All files are under `data/logs/review/semantic/` (gitignored, contain transcripts).

Usage:
    python experiments/semantic_match.py build --size 110
    python experiments/semantic_match.py score
"""

from __future__ import annotations

import argparse
import datetime
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from second_listener import _s2t  # noqa: E402

from asr_input.eval.diagnose import canon  # noqa: E402

REVIEW = ROOT / "data" / "logs" / "review"
OUT = REVIEW / "semantic"
SEED = 20261021
LISTENERS = ("qw", "aa", "f3")
MEANINGS = ("一樣", "差一點", "同音字", "不同", "判斷不了")
CONTROL_SHARE = 0.06


def latest_diagnosis() -> Path:
    found = sorted(REVIEW.glob("diagnosis_*.json"))
    if not found:
        raise SystemExit("先跑 experiments/three_way_diagnosis.py")
    return found[-1]


def build(size: int, n: int | None) -> None:
    rows = json.loads(latest_diagnosis().read_text(encoding="utf-8"))
    rng = random.Random(SEED)
    real, positive = [], []
    for r in rows:
        for name, p in r["tags"]["pairs"].items():
            if r[name] is None:
                continue
            item = {"key": r["key"], "listener": name, "fw": r["fw"], "other": r[name]}
            if p["harmful"] > 0:
                real.append(item | {"kind": "real"})
            elif not p["same"] and len(canon(r["fw"], _s2t)) >= 4:
                positive.append(item | {"kind": "positive"})
    pool = [r for r in rows if len(canon(r["fw"], _s2t)) >= 4]
    k = max(1, round(len(real) * CONTROL_SHARE))
    rng.shuffle(positive)
    negative = []
    for r in rng.sample(pool, k):
        o = rng.choice([x for x in pool if x["key"] != r["key"] and x["qw"]])
        negative.append(
            {
                "key": r["key"],
                "listener": "neg",
                "fw": r["fw"],
                "other": o["qw"],
                "kind": "negative",
            }
        )
    sec = {r["key"]: r["sec"] for r in rows}
    items = real + positive[:k] + negative
    rng.shuffle(items)
    items = items[:n] if n else items
    OUT.mkdir(parents=True, exist_ok=True)
    key = {}
    batches = defaultdict(list)
    for i, it in enumerate(items):
        qid = f"q{i:04d}"
        fw_side = rng.choice("AB")
        a, b = (it["fw"], it["other"]) if fw_side == "A" else (it["other"], it["fw"])
        batches[i // size].append({"id": qid, "sec": sec[it["key"]], "A": a, "B": b})
        key[qid] = {k2: it[k2] for k2 in ("key", "listener", "kind")} | {"fw_side": fw_side}
    for b, qs in batches.items():
        with (OUT / f"batch_{b:02d}.jsonl").open("w", encoding="utf-8") as f:
            for q in qs:
                f.write(json.dumps(q, ensure_ascii=False) + "\n")
    (OUT / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    kinds = Counter(it["kind"] for it in items)
    print(
        f"{len(items)} 題（實際 {kinds['real']}、陽性對照 {kinds['positive']}、"
        f"陰性對照 {kinds['negative']}），{len(batches)} 批，寫到 {OUT.relative_to(ROOT)}"
    )


def score() -> None:
    key = json.loads((OUT / "key.json").read_text(encoding="utf-8"))
    ans = {}
    for path in sorted(OUT.glob("answer_*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                a = json.loads(line)
                ans[a["id"]] = a
    missing = [q for q in key if q not in ans]
    bad = [q for q, a in ans.items() if a.get("meaning") not in MEANINGS]
    print(f"{len(key)} 題，回答 {len(ans)}，缺 {len(missing)}，答案不在選項內 {len(bad)}")
    rows = {r["key"]: r for r in json.loads(latest_diagnosis().read_text(encoding="utf-8"))}
    for kind, want in (("positive", "一樣"), ("negative", "不同")):
        got = Counter(ans[q]["meaning"] for q, v in key.items() if v["kind"] == kind and q in ans)
        print(
            f"  {kind} 對照（應為{want}）：" + "、".join(f"{m} {c}" for m, c in got.most_common())
        )
    meaning: dict[str, dict] = defaultdict(dict)
    by_tier: dict[str, Counter] = defaultdict(Counter)
    fluent: dict[str, Counter] = defaultdict(Counter)
    for q, v in key.items():
        if v["kind"] != "real" or q not in ans:
            continue
        a = ans[q]
        fl = a.get("fluent")
        side = {"A": "FW", "B": "聽者"} if v["fw_side"] == "A" else {"A": "聽者", "B": "FW"}
        fl = side.get(fl, fl)
        meaning[v["key"]][v["listener"]] = {"meaning": a["meaning"], "fluent": fl}
        tier = rows[v["key"]]["tier"]
        by_tier[tier][a["meaning"]] += 1
        if a["meaning"] == "不同":
            fluent[tier][fl] += 1
    print("\n實際題，各層級的判斷（聽者對數）：")
    for tier, c in by_tier.items():
        print(f"  {tier:15}" + "、".join(f"{m} {c[m]}" for m in MEANINGS if c[m]))
    print("\n判「不同」的，哪一份讀起來通順：")
    for tier, c in fluent.items():
        print(f"  {tier:15}" + "、".join(f"{m} {n}" for m, n in c.most_common()))
    out = OUT / "meaning.json"
    out.write_text(
        json.dumps({"date": str(datetime.date.today()), "pairs": meaning}, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\n寫到 {out.relative_to(ROOT)}")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("step", choices=("build", "score"))
    ap.add_argument("--size", type=int, default=110, help="每批題數")
    ap.add_argument("--n", type=int, help="只出固定順序的前幾題")
    args = ap.parse_args()
    if args.step == "build":
        build(args.size, args.n)
    else:
        score()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
