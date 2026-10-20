"""The step-wise normalisation on long segments: what each step folds, and what is left (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 20. The evaluation sets of the
normalisation (E1–E3) are all segments under 3 s; segments of 3 s or more are most of the audio.
`data/logs/review/preannotation_*.json` holds, for review candidates and controls of June to
2026-10-12, three texts per segment: tray production (FW), FW with temperature pinned to 0, and
local Qwen3-ASR 1.7B. Segments that went through fallback before 2026-09-01 are left out (their
production text in the history is empty; CLAUDE.md, history).

    uv run python experiments/long_segment_diffs.py                 # fold table
    uv run python experiments/long_segment_diffs.py build --n 160   # judge batches of spans
    uv run python experiments/long_segment_diffs.py score           # judge answers

The fold table, per length band (< 3 s, ≥ 3 s) and pair (FW against Qwen, FW against pinned FW):
CER (Levenshtein over characters, the other source as reference) and the share of identical
segments, for the stripped text, the base step only, and the steps of `eval.normalize.STEPS`
added one at a time in order. Spans are runs of adjacent non-equal alignment ops after all steps.

`build` samples spans of the long FW–Qwen pairs left after all steps, each shown with 6
normalised characters of context on both sides, in random A/B order, into batches for the
judge prompt `scripts/prompts/normalize-judge.md` (the same four labels as E2, asked of the span).
Batches, key and answers go to `data/logs/review/normalize/long_spans/` (gitignored, contains
transcripts). Printed output is counts only.
"""

from __future__ import annotations

import argparse
import glob
import json
import random
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

import opencc

from asr_input.eval.metrics import align
from asr_input.eval.normalize import STEPS, normalize
from asr_input.paths import logs_dir

DB = logs_dir() / "history.sqlite3"
REVIEW = logs_dir() / "review"
OUT = REVIEW / "normalize" / "long_spans"
S2T = opencc.OpenCC("s2t").convert
LONG = 3.0
CONTEXT = 6
BATCH = 40
PAIRS = {"FW／Qwen": ("production", "qwen"), "FW／FW 固定": ("production", "fw_pinned")}


def folds() -> dict:
    out = {"原文": lambda t: (t or "").strip(), "base": lambda t: normalize(t, S2T, ())}
    for i in range(len(STEPS)):
        out[f"+{STEPS[i]}"] = lambda t, s=STEPS[: i + 1]: normalize(t, S2T, s)
    return out


def load() -> dict[str, tuple[float, dict]]:
    """Segment key → (audio seconds, texts), non-fallback segments only (later files win)."""
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    seg = {
        f"{j}:{i}": (a, bool(fb))
        for j, i, a, fb in con.execute(
            "select job_id, segment_index, audio_sec, fallback from segments"
        )
    }
    out = {}
    for path in sorted(glob.glob(str(REVIEW / "preannotation_*.json"))):
        for r in json.loads(Path(path).read_text(encoding="utf-8"))["records"]:
            key = f"{r['job_id']}:{r['segment_index']}"
            if (
                key in seg
                and not seg[key][1]
                and all(r["texts"].get(s) is not None for s in ("production", "fw_pinned", "qwen"))
            ):
                out[key] = (seg[key][0], r["texts"])
    return out


def spans(a: str, b: str) -> list[tuple[int, int, int, int]]:
    """Runs of adjacent non-equal ops as (a_start, a_end, b_start, b_end), b as reference."""
    out, cur = [], None
    ia = ib = 0
    for op in align(b, a):
        if op.op == "equal":
            if cur:
                out.append(cur)
                cur = None
            ia, ib = ia + 1, ib + 1
            continue
        da, db = (op.op in ("sub", "ins")), (op.op in ("sub", "del"))
        if cur is None:
            cur = [ia, ia, ib, ib]
        ia, ib = ia + da, ib + db
        cur[1], cur[3] = ia, ib
    if cur:
        out.append(cur)
    return [tuple(s) for s in out]


def table(data: dict) -> None:
    fs = folds()
    for band, keep in (("< 3 秒", lambda s: s < LONG), ("≥ 3 秒", lambda s: s >= LONG)):
        items = [t for s, t in data.values() if keep(s)]
        print(f"\n{band} {len(items)} 段")
        for pair, (x, y) in PAIRS.items():
            print(f"  {pair}")
            for name, f in fs.items():
                errs = ref = same = 0
                for t in items:
                    a, b = f(t[x]), f(t[y])
                    e = sum(op.op != "equal" for op in align(b, a))
                    errs, ref, same = errs + e, ref + len(b), same + (a == b)
                print(
                    f"    {name:10} CER {100 * errs / max(ref, 1):5.2f}%  相同 {100 * same / len(items):5.1f}%"
                )
            full = fs[f"+{STEPS[-1]}"]
            n_spans = chars = 0
            for t in items:
                a, b = full(t[x]), full(t[y])
                n_spans += len(spans(a, b))
                chars += len(b)
            print(f"    全部步驟後差異處 {n_spans}，每百字 {100 * n_spans / max(chars, 1):.2f}")


def build(data: dict, n: int) -> None:
    full = folds()[f"+{STEPS[-1]}"]
    pool = []
    for key, (sec, t) in sorted(data.items()):
        if sec < LONG:
            continue
        a, b = full(t["production"]), full(t["qwen"])
        for k, (a0, a1, b0, b1) in enumerate(spans(a, b)):
            ctx = lambda s, i, j: (s[max(i - CONTEXT, 0) : i], s[i:j], s[j : j + CONTEXT])  # noqa: E731
            pool.append((f"{key}#{k}", ctx(a, a0, a1), ctx(b, b0, b1)))
    rng = random.Random(0)
    picked = rng.sample(pool, min(n, len(pool)))
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("batch_*.jsonl"):
        old.unlink()
    key = {}
    for i, (sid, fw, qw) in enumerate(picked):
        qid = f"l{i:04d}"
        flip = rng.random() < 0.5
        A, B = (qw, fw) if flip else (fw, qw)
        key[qid] = {"span": sid, "A": "qwen" if flip else "fw"}
        with (OUT / f"batch_{i // BATCH:02d}.jsonl").open("a", encoding="utf-8") as f:
            row = {"id": qid, "A": "".join(A), "B": "".join(B), "A差異": A[1], "B差異": B[1]}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    (OUT / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        f"長段 FW／Qwen 全部步驟後的差異處 {len(pool)}，抽 {len(picked)} 處，{(len(picked) - 1) // BATCH + 1} 批"
    )


def score() -> None:
    key = json.loads((OUT / "key.json").read_text(encoding="utf-8"))
    answers = {}
    for p in sorted(OUT.glob("answer_*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                answers[r["id"]] = r
    missing = sorted(set(key) - set(answers))
    labels = Counter(answers[q]["label"] for q in key if q in answers)
    kinds = Counter(k for q in key if q in answers for k in answers[q].get("kinds", []))
    print(f"答 {len(answers)}／{len(key)} 題，缺 {len(missing)}")
    print("標籤：" + "、".join(f"{k} {v}" for k, v in labels.most_common()))
    print("種類：" + "、".join(f"{k} {v}" for k, v in kinds.most_common()))
    by = defaultdict(Counter)
    for q in key:
        if q in answers:
            for k in answers[q].get("kinds", []):
                by[k][answers[q]["label"]] += 1
    for k, c in sorted(by.items(), key=lambda x: -sum(x[1].values())):
        print(f"  {k}：" + "、".join(f"{a} {v}" for a, v in c.most_common()))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", nargs="?", default="table", choices=("table", "build", "score"))
    ap.add_argument("--n", type=int, default=160)
    args = ap.parse_args()
    if args.cmd == "score":
        score()
        return 0
    data = load()
    if args.cmd == "build":
        build(data, args.n)
    else:
        table(data)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
