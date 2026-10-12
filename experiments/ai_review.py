"""AI 主裁審核：出題、計分、產生人耳盲聽包（2026-10-13 夜間任務 B7）。

輸入是 `preannotate_review_queue.py` 的輸出（三來源：production、fw_pinned、qwen）。
裁判提示與設計在 `scripts/prompts/ai-review-judge.md`。所有輸出含逐字稿，寫到
`data/logs/review/ai_review_2026-10-13/`（gitignore）。

    python experiments/ai_review.py build --pre data/logs/review/preannotation_XXXX.json
    （主代理派兩個裁判跑各批次，答案寫成 judge{j}_out{k}.jsonl）
    python experiments/ai_review.py score
    python experiments/ai_review.py listen --pool data/logs/review/candidates_pool_2026-10-13.json
"""

from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data/logs/review/ai_review_2026-10-13"
SOURCES = ["production", "fw_pinned", "qwen"]
LETTERS = "ABC"
VERDICTS = ["可用", "有錯", "無法判斷"]
SAMPLE = {"candidate": 60, "outlier": 40, "control": 40}
POS_SIGNALS = {"rejected-segment", "prompt-echo"}
N_NEG = 15
BATCH = 35


def key_of(r: dict) -> str:
    return f"{r['job_id']}:{r['segment_index']}"


def build(args) -> None:
    pre = json.loads(Path(args.pre).read_text(encoding="utf-8"))
    recs = {key_of(r): r for r in pre["records"]}
    rng = random.Random(args.seed)

    pos = sorted(k for k, r in recs.items() if POS_SIGNALS & set(r["signals"]))
    neg_pool = sorted(
        k
        for k, r in recs.items()
        if k not in pos
        and not r["empty_sources"]
        and all(v == 0 for v in r["pairwise_normalized_cer"].values())
        and len(r["texts"]["production"].strip()) >= 5
    )
    neg = rng.sample(neg_pool, min(N_NEG, len(neg_pool)))
    used = set(pos) | set(neg)
    items: list[tuple[str, str]] = [(k, "pos_control") for k in pos] + [(k, "neg_control") for k in neg]
    for stratum, n in SAMPLE.items():
        pool = sorted(k for k, r in recs.items() if r["group"] == stratum and k not in used)
        pick = rng.sample(pool, min(n, len(pool)))
        used |= set(pick)
        items += [(k, stratum) for k in pick]

    ids = rng.sample(range(100, 1000), len(items))
    key = {"pre": args.pre, "seed": args.seed, "items": {}, "judges": {}}
    for (k, stratum), i in zip(items, ids, strict=True):
        key["items"][f"q{i}"] = {"key": k, "stratum": stratum, "signals": recs[k]["signals"]}

    WORK.mkdir(parents=True, exist_ok=True)
    for j in (1, 2):
        jr = random.Random(args.seed * 10 + j)
        order = list(key["items"])
        jr.shuffle(order)
        perm = {}
        lines = []
        for qid in order:
            r = recs[key["items"][qid]["key"]]
            srcs = SOURCES[:]
            jr.shuffle(srcs)
            perm[qid] = dict(zip(LETTERS, srcs, strict=True))
            q = {"id": qid, "audio_sec": r["audio_sec"]}
            for letter, s in perm[qid].items():
                q[letter] = r["texts"][s].strip() or "（空白）"
            lines.append(json.dumps(q, ensure_ascii=False))
        key["judges"][str(j)] = perm
        for b in range(0, len(lines), BATCH):
            p = WORK / f"judge{j}_batch{b // BATCH + 1}.jsonl"
            p.write_text("\n".join(lines[b : b + BATCH]) + "\n", encoding="utf-8")
    (WORK / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print("題數", len(items), collections.Counter(s for _, s in items))
    print("陰性對照母體", len(neg_pool), "批次大小", BATCH)


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = collections.Counter(a), collections.Counter(b)
    pe = sum(ca[v] * cb[v] for v in VERDICTS) / (n * n)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def load_answers(j: int) -> dict[str, dict]:
    out = {}
    for p in sorted(WORK.glob(f"judge{j}_out*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                a = json.loads(line)
                out[a["id"]] = a
    return out


def score(args) -> None:
    key = json.loads((WORK / "key.json").read_text(encoding="utf-8"))
    ans = {j: load_answers(j) for j in (1, 2)}
    verdict: dict[int, dict[str, dict[str, str]]] = {1: {}, 2: {}}
    missing = collections.Counter()
    for j in (1, 2):
        for qid, perm in key["judges"][str(j)].items():
            a = ans[j].get(qid)
            if a is None or any(a.get(L) not in VERDICTS for L in LETTERS):
                missing[j] += 1
                verdict[j][qid] = {s: "無法判斷" for s in SOURCES}
                continue
            verdict[j][qid] = {perm[L]: a[L] for L in LETTERS}

    qids = sorted(key["items"])
    final = {}
    for q in qids:
        final[q] = {
            s: verdict[1][q][s] if verdict[1][q][s] == verdict[2][q][s] else "無法判斷" for s in SOURCES
        }
    summary = {
        "items": len(qids),
        "missing_answers": dict(missing),
        "kappa_production": kappa(
            [verdict[1][q]["production"] for q in qids], [verdict[2][q]["production"] for q in qids]
        ),
        "kappa_all_sources": kappa(
            [verdict[1][q][s] for q in qids for s in SOURCES],
            [verdict[2][q][s] for q in qids for s in SOURCES],
        ),
        "by_stratum": {},
        "by_signal": {},
        "source_error_rate": {},
    }
    strata = collections.defaultdict(list)
    for q in qids:
        strata[key["items"][q]["stratum"]].append(q)
    for st, qs in strata.items():
        summary["by_stratum"][st] = dict(collections.Counter(final[q]["production"] for q in qs)) | {
            "n": len(qs)
        }
    for q in strata.get("candidate", []):
        for s in key["items"][q]["signals"]:
            d = summary["by_signal"].setdefault(s, {"n": 0, "有錯": 0})
            d["n"] += 1
            d["有錯"] += final[q]["production"] == "有錯"
    for s in SOURCES:
        summary["source_error_rate"][s] = sum(final[q][s] == "有錯" for q in qids) / len(qids)
    (WORK / "final.json").write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")
    (WORK / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def listen(args) -> None:
    key = json.loads((WORK / "key.json").read_text(encoding="utf-8"))
    final = json.loads((WORK / "final.json").read_text(encoding="utf-8"))
    pool = json.loads(Path(args.pool).read_text(encoding="utf-8"))
    by_key = {f"{e['job_id']}:{e['segment_index']}": e for e in pool["entries"]}
    rng = random.Random(args.seed + 1)
    picks = []
    for v in VERDICTS:
        qs = sorted(
            q
            for q, f in final.items()
            if f["production"] == v and not key["items"][q]["stratum"].endswith("_control")
        )
        picks += [(q, v) for q in rng.sample(qs, min(args.per, len(qs)))]
    rng.shuffle(picks)
    entries = []
    for q, _ in picks:
        e = dict(by_key[key["items"][q]["key"]])
        # 盲聽：檢視器照原樣顯示 production 文字，但不帶裁判結論與分組
        e["group"] = "candidate"
        e["signals"] = []
        e["listen_id"] = q
        entries.append(e)
    out = {k: v for k, v in pool.items() if k != "entries"} | {"entries": entries}
    p = ROOT / "data/logs/review/candidates_listen_2026-10-13.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    (WORK / "listen_key.json").write_text(
        json.dumps(dict(picks), ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print("盲聽包", len(entries), collections.Counter(v for _, v in picks), "->", p)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--pre", required=True)
    b.add_argument("--seed", type=int, default=20261013)
    sub.add_parser("score")
    li = sub.add_parser("listen")
    li.add_argument("--pool", required=True)
    li.add_argument("--per", type=int, default=8)
    li.add_argument("--seed", type=int, default=20261013)
    args = ap.parse_args()
    {"build": build, "score": score, "listen": listen}[args.cmd](args)


if __name__ == "__main__":
    main()
