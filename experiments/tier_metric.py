"""Tier metric candidates against the audio judge (2026-10-22 nightly, C; TODO item 15).

The 9.2 tiers call faster-whisper wrong when every listener is at or over a distance of 0.5
(errors / longer text). The ratio ties the label to the segment length: one leaked word is
1/3 of a 3-character segment and 1/40 of a long one. This compares candidates against the
audio judge's M2 verdict on faster-whisper's text, on a sample:

- edge: the frozen error tiers (strong, split) whose closest listener is ≤2 characters
  away, and the frozen clean segments still ≥2 characters away (followup 2026-10-21 section 2)
- stratified: up to 30 random segments per frozen tier (seed 20261022)

    uv run python experiments/tier_metric.py sample            # tier_metric/sample.json
    uv run python experiments/tier_metric.py run --models ...  # M2 and M1 through audio_judge_run
    uv run python experiments/tier_metric.py score --models ...

Distances use the step-wise normalisation of `eval.normalize` and the closest listener among
Qwen, AssemblyAI and fish-audio. Outputs under data/logs/review/tier_metric/ (gitignored);
printout is counts.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import opencc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
import audio_judge_run as ajr  # noqa: E402
from audio_judge import DB, clip_for  # noqa: E402
from correlated_sources import LISTENERS  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.metrics import error_rate  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402

OUT = ROOT / "data" / "logs" / "review" / "tier_metric"
S2T = opencc.OpenCC("s2t").convert
ERR = {"strong", "split"}
SEED = 20261022


def n(t: str | None) -> str:
    return normalize(t or "", S2T)


def closest(s: dict) -> tuple[int, float, int, int] | None:
    """(errors, ratio, len fw, len listener) against the closest listener, or None."""
    fw = n(s.get("fw"))
    best = None
    for k in LISTENERS:
        if s.get(k) is None:
            continue
        b = n(s[k])
        if not fw and not b:
            cand = (0, 0.0, 0, 0)
        else:
            e = error_rate(fw, b).errors
            cand = (e, e / max(len(fw), len(b)), len(fw), len(b))
        if best is None or cand[0] < best[0]:
            best = cand
    return best


def sample() -> None:
    sources, meta = load_sources()
    rows = []
    for k, s in sources.items():
        c = closest(s)
        if c is None:
            continue
        rows.append({"key": k, "tier": meta[k]["tier"], "sec": meta[k]["sec"], "err": c[0],
                     "ratio": round(c[1], 4), "len_fw": c[2], "len_l": c[3]})
    edge_err = [r for r in rows if r["tier"] in ERR and r["err"] <= 2]
    edge_clean = [r for r in rows if r["tier"] == "clean" and r["err"] >= 2]
    rng = random.Random(SEED)
    by = defaultdict(list)
    for r in rows:
        by[r["tier"]].append(r)
    strat = []
    for t, rs in sorted(by.items()):
        rng.shuffle(rs)
        strat += rs[:30]
    picked = {}
    for group, rs in (("邊緣：判錯 ≤2 字", edge_err), ("邊緣：判乾淨 ≥2 字", edge_clean), ("分層", strat)):
        for r in rs:
            picked.setdefault(r["key"], dict(r, groups=[]))["groups"].append(group)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "sample.json").write_text(json.dumps(list(picked.values()), ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    print(f"有聽者的 {len(rows)} 段；判錯 ≤2 字 {len(edge_err)}、判乾淨 ≥2 字 {len(edge_clean)}、"
          f"分層 {len(strat)}；合計 {len(picked)} 段")
    print("分層：", dict(Counter(r["tier"] for r in strat)))


def jobs(models: list[str]) -> list:
    rows = json.loads((OUT / "sample.json").read_text(encoding="utf-8"))
    sources, _ = load_sources()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    out = []
    for r in rows:
        wav = clip_for(con, r["key"])[0]
        if wav is None:
            continue
        for m in models:
            out.append((m, "m2", r["key"], wav, sources[r["key"]].get("fw") or ""))
    return out


def judged(models: list[str]) -> dict[str, dict[str, dict]]:
    """key → model → parsed M2 answer on faster-whisper's text."""
    sources, _ = load_sources()
    out = defaultdict(dict)
    for r in ajr.load_runs().values():
        if r["model"] in models and r["mode"] == "m2" and r.get("parsed") and r["clip"] in sources                 and r["text"] == (sources[r["clip"]].get("fw") or ""):
            out[r["clip"]][r["model"]] = r["parsed"]
    return out


def score(models: list[str], both: bool = False) -> None:
    """Target: the first model's 主見 (the heard field of M2, the one model＋use that passed the
    A3 gates) differs from faster-whisper by >= 2 consecutive non-filler Han characters
    (`audio_judge_run.m1_flags`). The other models' verdicts are listed beside it.

    With `both`, the target is the rule adopted after B (`tier_validate.judge`, qwen-omni only):
    錯 when M1 and 主見 both differ, 乾淨 when neither does; 分歧 segments are left out."""
    rows = json.loads((OUT / "sample.json").read_text(encoding="utf-8"))
    sources, _ = load_sources()
    j = judged(models)
    main_m = models[0]
    if both:
        from tier_validate import judge

        cls = judge()
        print("兩種模式的類別：", dict(Counter(cls[r["key"]][0] for r in rows if r["key"] in cls)))
        rows = [r for r in rows if cls.get(r["key"], ("",))[0] in ("錯", "乾淨")]
        for r in rows:
            r["target"] = cls[r["key"]][0]
    else:
        rows = [r for r in rows if main_m in j.get(r["key"], {}) and j[r["key"]][main_m].get("heard") is not None]
        for r in rows:
            heard = j[r["key"]][main_m]["heard"]
            r["target"] = "錯" if ajr.m1_flags(heard, sources[r["key"]].get("fw") or "") else "乾淨"
    print(f"{main_m} {'M1 與主見一致' if both else '主見有結果'} {len(rows)} 段：", dict(Counter(r["target"] for r in rows)))
    for m in models[1:]:
        c = Counter((r["target"], (j[r["key"]].get(m) or {}).get("verdict", "沒有")) for r in rows)
        print(f"  {m} 判決 × 目標：", dict(c))
    print("目標 × 凍結層級：")
    for t in sorted({r["tier"] for r in rows}):
        print(f"  {t}：", dict(Counter(r["target"] for r in rows if r["tier"] == t)))

    def band(sec: float) -> str:
        return "<1" if sec < 1 else "1–3" if sec < 3 else "3–10" if sec < 10 else "≥10"

    candidates = {
        "比例 ≥0.5": lambda r: r["ratio"] >= 0.5,
        "比例 ≥0.3": lambda r: r["ratio"] >= 0.3,
        "絕對 ≥2 字": lambda r: r["err"] >= 2,
        "絕對 ≥3 字": lambda r: r["err"] >= 3,
        "絕對 ≥5 字": lambda r: r["err"] >= 5,
        "依段長：≥max(2, 0.2×長度)": lambda r: r["err"] >= max(2, 0.2 * max(r["len_fw"], r["len_l"])),
        "依段長：≥max(3, 0.3×長度)": lambda r: r["err"] >= max(3, 0.3 * max(r["len_fw"], r["len_l"])),
    }
    print(f"\n候選指標（目標 = {'M1 與' if both else ''}主見跟 FW 差 ≥2 個連續非語助詞的漢字）")
    print("指標 | 段長 | 抓到/目標錯 | 誤標/目標乾淨")
    for name, f in candidates.items():
        for b in ("全部", "<1", "1–3", "3–10", "≥10"):
            rs = [r for r in rows if b == "全部" or band(r["sec"]) == b]
            pos = [r for r in rs if r["target"] == "錯"]
            neg = [r for r in rs if r["target"] == "乾淨"]
            print(f"{name} | {b} | {sum(map(f, pos))}/{len(pos)} | {sum(map(f, neg))}/{len(neg)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sample")
    for c in ("run", "score"):
        p = sub.add_parser(c)
        p.add_argument("--models", nargs="+", required=True)
        if c == "score":
            p.add_argument("--both", action="store_true")
        if c == "run":
            p.add_argument("--workers", type=int, default=16)
            p.add_argument("--deadline", type=float, default=1500.0)
    a = ap.parse_args()
    if a.cmd == "sample":
        sample()
    elif a.cmd == "run":
        ajr.run(a.models, jobs(a.models), a.workers, a.deadline)
        sys.stdout.flush()
        os._exit(0)
    else:
        score(a.models, a.both)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
