"""Machine checks of the listener labels: repeatability and a third listener (2026-10-20).

docs/error-labels-plan.md 9.3, rows 1 and 2; plan: docs/nightly/2026-10-20_特徵蒐集/plan.md
items 6 and 7. Pass marks were written before sending (in the plan) and are printed here.

repeat: 10 error + 10 clean segments (base labels of `outlier_vs_listener.labels`), sent again
  to the same model as the first time. Only segments whose earlier text came from the cloud for
  both listeners are drawn, so a difference is the listener itself, not a different pipeline
  (230 of the Qwen texts came from a local preannotation run). Pass: per listener >= 18/20 equal
  after `second_listener.norm`.
third: all `split` segments + 20 `strong` + 20 `clean` (tiers of 9.2) sent to
  `fish-audio/transcribe-1`. Pass: >= 18/20 strong also >= 0.5 from faster-whisper by the third
  listener; <= 1/20 clean >= 0.5. Split segments: which listener's answer the third one agrees with.
fill: the third listener for every segment of the given tiers it has not heard yet (2026-10-20,
  for `three_way_diagnosis.py`, so every tier but clean has three listeners). Counts only.

`--n` takes a prefix of the fixed-seed selection so sending grows 1 -> 10 -> all and reuses what
earlier steps sent. Results (contain transcripts) go to `experiments/results/listener_checks/`;
the terminal gets counts only.

Usage:
    python experiments/listener_checks.py repeat --n 1
    python experiments/listener_checks.py third --n 10
    python experiments/listener_checks.py fill --n 10 --tiers strong boundary_error boundary_other one
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from label_tiers import tiers  # noqa: E402
from outlier_vs_listener import FIRST, SECOND, labels  # noqa: E402
from scan_short_segments import OUT_DIR, has_text, load_results, population  # noqa: E402
from second_listener import DB, OpenRouterASREngine, audio_spec, disagreement, norm, read_audio  # noqa: E402

RESULTS = ROOT / "experiments" / "results" / "listener_checks"
MODELS = {FIRST: "qwen/qwen3-asr-1.7b", SECOND: "assemblyai/universal-3-6-pro"}
THIRD = "fish-audio/transcribe-1"
SPEAKER = re.compile(r"<\|[^|>]*\|>")
LIMIT = 747
SEED = 20261020


def send(
    model: str, keys: list[str], out: Path, conn, max_cost: float, timeout: float = 45.0
) -> dict[str, dict]:
    done = load_results(out)
    spent = sum((r.get("usage") or {}).get("cost_usd") or 0 for r in done.values())
    engine = None
    for k in keys:
        if has_text(done, k):
            continue
        if spent >= max_cost:
            print(f"到達費用上限 US${max_cost}，停止")
            break
        spec = audio_spec(conn, k)
        if spec is None:
            continue
        if engine is None:
            engine = OpenRouterASREngine(model, timeout_sec=timeout)
            engine.load()
        audio, sr = read_audio(spec[0])
        rec = {"key": k, "audio_sec": spec[1], "model": model}
        t0 = time.monotonic()
        try:
            rec["raw"] = engine.transcribe(audio, sr)
            rec["text"] = SPEAKER.sub("", rec["raw"]).strip()
            u = engine.last_usage
            rec["usage"] = u.__dict__ if u else None
            spent += (u.cost_usd if u and u.cost_usd else 0) or 0
        except RuntimeError as exc:
            rec["error"] = str(exc)[:300]
            print(f"  失敗：{rec['error'][:120]}")
            if any(code in rec["error"] for code in ("(401)", "(402)", "(403)")):
                break
        rec["elapsed_sec"] = round(time.monotonic() - t0, 2)
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        done[k] = rec
    print(f"  {model}：本檔累計 US${spent:.5f}")
    return done


def repeat(conn, n: int, max_cost: float, timeout: float) -> None:
    base = labels(conn, LIMIT)
    first, second = load_results(OUT_DIR / FIRST), load_results(OUT_DIR / SECOND)
    ok = [
        k
        for k in sorted(base)
        if has_text(first, k)
        and first[k].get("origin") == "cloud"
        and has_text(second, k)
        and second[k].get("origin") == "cloud"
    ]
    rng = random.Random(SEED)
    err = [k for k in ok if base[k] == 1]
    clean = [k for k in ok if base[k] == 0]
    rng.shuffle(err)
    rng.shuffle(clean)
    print(f"可抽：錯 {len(err)}、乾淨 {len(clean)}（兩個聽者當時都是雲端）")
    picked = [k for pair in zip(err[:10], clean[:10]) for k in pair][:n]
    for name, old in ((FIRST, first), (SECOND, second)):
        out = RESULTS / f"repeat__{name}"
        done = send(MODELS[name], picked, out, conn, max_cost, timeout)
        got = [k for k in picked if has_text(done, k)]
        same = sum(norm(done[k]["text"]) == norm(old[k]["text"]) for k in got)
        moved = sum(
            (disagreement(local_text(conn, k), done[k]["text"]) >= 0.5)
            != (disagreement(local_text(conn, k), old[k]["text"]) >= 0.5)
            for k in got
        )
        print(
            f"  {MODELS[name]}：{len(got)} 段，正規化後相同 {same}；"
            f"跨 0.5 門檻改變 {moved}（通過標準：20 段裡相同 ≥ 18）"
        )


def local_text(conn, key: str) -> str:
    job_id, seg = key.rsplit(":", 1)
    row = conn.execute(
        "SELECT raw_text, processed_text FROM segments WHERE job_id=? AND segment_index=?",
        (job_id, int(seg)),
    ).fetchone()
    return row[0] or row[1]


def third(conn, n: int, max_cost: float, timeout: float) -> None:
    items = population(conn)[:LIMIT]
    local = {it["key"]: it["local"] for it in items}
    first, second = load_results(OUT_DIR / FIRST), load_results(OUT_DIR / SECOND)
    t = tiers(items, first, second)
    rng = random.Random(SEED)
    split = sorted(k for k, v in t.items() if v == "split")
    strong = sorted(k for k, v in t.items() if v == "strong")
    clean = sorted(k for k, v in t.items() if v == "clean")
    rng.shuffle(split)
    rng.shuffle(strong)
    rng.shuffle(clean)
    strong, clean = strong[:20], clean[:20]
    # interleave so a small --n already covers every group
    order = []
    for i in range(max(len(split), 20)):
        for group in (strong, clean, split):
            if i < len(group):
                order.append(group[i])
    picked = order[:n]
    done = send(
        THIRD, picked, RESULTS / f"third__{THIRD.replace('/', '__')}.jsonl", conn, max_cost, timeout
    )
    tags = sum(has_text(done, k) and done[k]["raw"] != done[k]["text"] for k in picked)
    print(f"  說話者標記：{tags} 段有，已去掉")

    def flag(k: str) -> bool:
        return disagreement(local[k], done[k]["text"]) >= 0.5

    for name, group, mark in (
        ("強錯", strong, "≥ 18／20 也 ≥ 0.5"),
        ("乾淨", clean, "≤ 1／20 ≥ 0.5"),
    ):
        got = [k for k in group if k in picked and has_text(done, k)]
        print(
            f"  {name} {len(got)} 段：第三聽者 ≥ 0.5 的 {sum(flag(k) for k in got)}（通過標準 {mark}）"
        )
    # Split segments: both listeners already say faster-whisper is wrong (>= 0.5) but give
    # different answers, so a vote on "wrong or not" is decided before the third one speaks.
    # What the third listener adds is which answer: the one it agrees with (< 0.5) gets two
    # of three and the segment can move to strong; agreeing with neither leaves it split.
    got = [k for k in split if k in picked and has_text(done, k)]
    out = {"FW 對（第三聽者 < 0.5）": 0, "同 Qwen": 0, "同 AssemblyAI": 0, "都不同": 0}
    for k in got:
        t = done[k]["text"]
        dq, da = disagreement(t, first[k]["text"]), disagreement(t, second[k]["text"])
        if not flag(k):
            out["FW 對（第三聽者 < 0.5）"] += 1
        elif dq < 0.5 and dq <= da:
            out["同 Qwen"] += 1
        elif da < 0.5:
            out["同 AssemblyAI"] += 1
        else:
            out["都不同"] += 1
    print(f"  答案未定 {len(got)} 段：" + "、".join(f"{k} {v}" for k, v in out.items()))


def fill(conn, n: int, max_cost: float, timeout: float, names: list[str]) -> None:
    items = population(conn)[:LIMIT]
    t = tiers(items, load_results(OUT_DIR / FIRST), load_results(OUT_DIR / SECOND))
    out = RESULTS / f"third__{THIRD.replace('/', '__')}.jsonl"
    before = load_results(out)
    todo = sorted(k for k, v in t.items() if v in names and not has_text(before, k))
    rng = random.Random(SEED)
    rng.shuffle(todo)
    print(f"還沒聽過的 {len(todo)} 段（{'、'.join(names)}），這次送前 {min(n, len(todo))} 段")
    done = send(THIRD, todo[:n], out, conn, max_cost, timeout)
    print(f"  有文字的 {sum(has_text(done, k) for k in todo[:n])} 段")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("check", choices=("repeat", "third", "fill"))
    ap.add_argument("--n", type=int, required=True, help="取固定順序的前幾段")
    ap.add_argument("--max-cost", type=float, default=0.05, help="每個結果檔的累計費用上限（美元）")
    ap.add_argument("--timeout", type=float, default=45.0, help="每段請求逾時秒數")
    ap.add_argument("--tiers", nargs="+", default=["strong"], help="fill 用：要補的層級")
    args = ap.parse_args()
    RESULTS.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    if args.check == "fill":
        fill(conn, args.n, args.max_cost, args.timeout, args.tiers)
    else:
        (repeat if args.check == "repeat" else third)(conn, args.n, args.max_cost, args.timeout)
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
