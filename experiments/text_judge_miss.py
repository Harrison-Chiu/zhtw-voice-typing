"""How much the text-only judges of 2026-10-13 missed, with the audio judge as the target (2026-10-22 nightly, E5).

The 2026-10-13 AI review (`experiments/ai_review.py`, 170 questions) had two Haiku judges read
three transcripts of each segment without audio; its report said the miss rate needed blind
listening. Here the audio judge (qwen-omni, M1 and M2 on the production text) stands in: 錯 when
both modes differ from the production text by >= 2 consecutive non-filler Han characters,
乾淨 when neither does, 分歧 otherwise (same rule as `tier_validate.py`).

    uv run python experiments/text_judge_miss.py pii      # text_judge_miss/pii_candidates.json
    uv run python experiments/text_judge_miss.py run      # after a subagent wrote pii_ok.json
    uv run python experiments/text_judge_miss.py score

Outputs under data/logs/review/text_judge_miss/ (gitignored); printout is counts.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
import audio_judge_run as ajr  # noqa: E402
from audio_judge import DB, clip_for  # noqa: E402
from audio_judge_real import fw_extra  # noqa: E402

REVIEW = ROOT / "data" / "logs" / "review"
WORK = REVIEW / "ai_review_2026-10-13"
OUT = REVIEW / "text_judge_miss"
MODEL = "qwen/qwen3.8-omni-flash"


def items() -> list[dict]:
    """{q, key, stratum, sec, text (production), verdict (text judges' final on production)}."""
    key = json.loads((WORK / "key.json").read_text(encoding="utf-8"))
    final = json.loads((WORK / "final.json").read_text(encoding="utf-8"))
    pre = json.loads((ROOT / key["pre"]).read_text(encoding="utf-8"))
    recs = {f"{r['job_id']}:{r['segment_index']}": r for r in pre["records"]}
    out = []
    for q, it in key["items"].items():
        r = recs.get(it["key"])
        if r is None or q not in final:
            continue
        texts = ast.literal_eval(r["texts"]) if isinstance(r["texts"], str) else r["texts"]
        out.append({"q": q, "key": it["key"], "stratum": it["stratum"], "sec": float(r["audio_sec"]),
                    "text": texts.get("production") or "", "verdict": final[q]["production"]})
    return out


def pii() -> None:
    ok = ajr.cleared()
    cand = [{"key": x["key"], "text": x["text"]} for x in items() if x["key"] not in ok]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pii_candidates.json").write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"要過濾 {len(cand)} 段")


def run(workers: int, deadline: float) -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    jobs = []
    for x in items():
        wav = clip_for(con, x["key"])[0]
        if wav is None:
            continue
        jobs.append((MODEL, "m2", x["key"], wav, x["text"]))
        jobs.append((MODEL, "m1", x["key"], wav, None))
    ajr.run([MODEL], jobs, workers, deadline)


def score() -> None:
    its = items()
    want = {x["key"]: x["text"] for x in its}
    heard: dict[str, dict] = {}
    for r in ajr.load_runs().values():
        k = r["clip"]
        if r["model"] != MODEL or k not in want or r["mode"] not in ("m1", "m2"):
            continue
        if r["mode"] == "m2" and r["text"] != want[k]:
            continue
        h = (r.get("parsed") or {}).get("heard")
        if h is not None:
            heard.setdefault(k, {})[r["mode"]] = h
    rows = []
    for x in its:
        hs = heard.get(x["key"], {})
        if len(hs) < 2:
            continue
        flags = [ajr.m1_flags(h, x["text"]) for h in hs.values()]
        sev = any(e >= 3 and e >= 0.5 * n for e, n in (fw_extra(h, x["text"]) for h in hs.values()))
        rows.append(dict(x, audio="錯" if all(flags) else "乾淨" if not any(flags) else "分歧", severe=sev))
    print(f"{len(its)} 題，音訊裁判兩種模式都有結果 {len(rows)}")
    print("文字裁判 × 音訊裁判：", dict(Counter((r["verdict"], r["audio"]) for r in rows)))
    for band, f in (("<1 秒", lambda s: s < 1), ("1–3 秒", lambda s: 1 <= s < 3), ("≥3 秒", lambda s: s >= 3)):
        rs = [r for r in rows if f(r["sec"])]
        print(f"  {band}：", dict(Counter((r["verdict"], r["audio"]) for r in rs)))
    print("文字裁判判可用、音訊裁判判錯且嚴重：", sum(r["verdict"] == "可用" and r["severe"] for r in rows))
    print("依抽樣層：", dict(Counter((r["stratum"], r["verdict"], r["audio"]) for r in rows)))


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pii")
    r = sub.add_parser("run")
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--deadline", type=float, default=1500.0)
    sub.add_parser("score")
    a = ap.parse_args()
    if a.cmd == "pii":
        pii()
    elif a.cmd == "run":
        run(a.workers, a.deadline)
        sys.stdout.flush()
        os._exit(0)
    else:
        score()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
