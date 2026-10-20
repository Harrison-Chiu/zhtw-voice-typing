"""What the filler and particle steps would remove from faster-whisper's output (2026-10-20).

docs/nightly/2026-10-20_正規化/plan.md item 6. When two sources are compared both lose the same
interjections, so a wrong removal mostly cancels out; on the output side only faster-whisper's text
loses them, and a wrong removal is what Harrison would read (喂 as a greeting, 嗎 that makes a
question). This counts every character the two steps of `asr_input.eval.normalize` remove from
the tray text of every history segment, and samples them in context for a Sonnet judge
(scripts/prompts/filler-risk-judge.md).

    uv run python experiments/filler_risk.py build     # counts, sample batches
    uv run python experiments/filler_risk.py score     # after the judge wrote its answers
Contexts are transcripts, so batches and answers stay in data/logs/review/normalize/ (gitignored).
"""

from __future__ import annotations

import json
import random
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

from asr_input.eval import normalize as nz

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "data" / "logs" / "history.sqlite3"
OUT = ROOT / "data" / "logs" / "review" / "normalize" / "filler_risk"
SEED = 20261021
PER_CHAR = 12
WINDOW = 10
LATIN = nz._LATIN_FILLERS
HAN_FILLERS = nz._HAN_FILLERS
PARTICLES = re.compile(nz._PARTICLES.pattern)


def texts() -> list[tuple[str, str]]:
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = conn.execute(
        "SELECT job_id || ':' || segment_index, processed_text FROM segments "
        "WHERE coalesce(processed_text, '') <> ''"
    ).fetchall()
    conn.close()
    return rows


def removals(text: str) -> list[tuple[str, str, int, int]]:
    """(step, piece, start, end) of what filler and particle would remove, positions in `text`."""
    low = text.lower()
    if nz._is_interjections(low):
        return [("filler_whole", low.strip(), 0, len(text))]
    out = [("filler", m.group().lower(), m.start(), m.end()) for m in LATIN.finditer(low)]
    out += [("filler", ch, i, i + 1) for i, ch in enumerate(text) if ch in HAN_FILLERS]
    out += [("particle", m.group(), m.start(), m.end()) for m in PARTICLES.finditer(text)]
    return out


def context(text: str, start: int, end: int) -> str:
    return (
        text[max(0, start - WINDOW) : start]
        + "【"
        + text[start:end]
        + "】"
        + text[end : end + WINDOW]
    )


def build() -> int:
    rows = texts()
    count: Counter = Counter()
    segs: dict[str, set] = defaultdict(set)
    chars = 0
    pool: dict[tuple[str, str], list] = defaultdict(list)
    for key, text in rows:
        chars += len(text)
        for step, piece, s, e in removals(text):
            count[(step, piece)] += 1
            segs[step].add(key)
            if step != "filler_whole":
                pool[(step, piece)].append((key, context(text, s, e)))
    print(f"轉錄紀錄 {len(rows)} 段、{chars} 字")
    for step in ("filler_whole", "filler", "particle"):
        n = sum(v for (s, _), v in count.items() if s == step)
        top = [(p, v) for (s, p), v in count.most_common() if s == step]
        shown = "、".join(f"{p} {v}" for p, v in top[:20]) if step != "filler_whole" else ""
        print(f"  {step}：{n} 處、{len(segs[step])} 段  {shown}")
    rng = random.Random(SEED)
    items = []
    for (step, piece), occ in sorted(pool.items()):
        for key, ctx in rng.sample(occ, min(PER_CHAR, len(occ))):
            items.append({"step": step, "piece": piece, "key": key, "context": ctx})
    rng.shuffle(items)
    OUT.mkdir(parents=True, exist_ok=True)
    key = {}
    size = (len(items) + 1) // 2
    for b in range(2):
        lines = []
        for i, it in enumerate(items[b * size : (b + 1) * size]):
            qid = f"r{b}_{i:03d}"
            key[qid] = it
            lines.append(json.dumps({"id": qid, "context": it["context"]}, ensure_ascii=False))
        (OUT / f"batch_{b}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUT / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "counts.json").write_text(
        json.dumps({f"{s}\t{p}": v for (s, p), v in count.items()}, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    print(
        f"抽樣 {len(items)} 處（每個字最多 {PER_CHAR}）→ {OUT.relative_to(ROOT)}/batch_0..1.jsonl"
    )
    return 0


def score() -> int:
    key = json.loads((OUT / "key.json").read_text(encoding="utf-8"))
    count = {
        tuple(k.split("\t")): v
        for k, v in json.loads((OUT / "counts.json").read_text(encoding="utf-8")).items()
    }
    ans = {}
    for path in sorted(OUT.glob("answer_*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                ans[r["id"]] = r["label"]
    missing = [q for q in key if q not in ans]
    print(f"答案 {len(ans)}／{len(key)}" + (f"，缺 {len(missing)}" if missing else ""))
    by: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for q, it in key.items():
        if q in ans:
            by[(it["step"], it["piece"])][ans[q]] += 1
    labels = ["語助詞", "有作用", "詞的一部分", "判斷不了"]
    for step in ("filler", "particle"):
        print(f"\n== {step} ==（抽樣判定；估計＝該字總數 × 抽樣中不該刪的比例）")
        print(
            f"  {'字':10}{'總數':>6}" + "".join(f"{x:>8}" for x in labels) + f"{'估計不該刪':>10}"
        )
        est_total = n_total = 0
        for (s, p), c in sorted(by.items(), key=lambda kv: -count[kv[0]]):
            if s != step:
                continue
            total, judged = count[(s, p)], sum(c.values())
            bad = c["有作用"] + c["詞的一部分"]
            est = total * bad / judged
            est_total += est
            n_total += total
            print(f"  {p:10}{total:>6}" + "".join(f"{c[x]:>8}" for x in labels) + f"{est:>10.0f}")
        print(f"  合計 {n_total} 處，估計不該刪約 {est_total:.0f} 處（{est_total / n_total:.0%}）")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    raise SystemExit({"build": build, "score": score}.get(cmd, lambda: print(__doc__) or 2)())
