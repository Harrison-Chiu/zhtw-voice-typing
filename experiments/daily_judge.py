"""Audio-judge labels for segments recorded after 2026-10-21 (2026-12-09 nightly, B3 gap).

The judge labels in tier_validate/ all predate the tray's decode records, so the recorded
signals (avg_logprob, temperature, ...) have no labels (error-labels-plan 7.7). This labels a
growing sample of later segments with the same judge and rule as experiments/tier_validate.py
(qwen-omni M1 and M2; 錯 when both hear >= 2 consecutive different Han chars), so recorded
signals can be scored as they were at the time. Per CLAUDE.md: start small, look, then grow.

    uv run python experiments/daily_judge.py pick --n 20      # daily_judge/pii_candidates.json
    (PII subagent, scripts/prompts/pii-filter.md → daily_judge/pii_ok.json)
    uv run python experiments/daily_judge.py run
    uv run python experiments/daily_judge.py score

Sample: original attempts with decode values whose segment was adopted and not rejected,
half from the lowest min avg_logprob (the signal under test), half at random. Outputs under
data/logs/review/daily_judge/ (gitignored). Stdout: counts.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
import audio_judge_run as ajr  # noqa: E402
from audio_judge import DB, clip_for  # noqa: E402
from audio_judge_real import fw_extra  # noqa: E402

OUT = ROOT / "data" / "logs" / "review" / "daily_judge"
MODEL = "qwen/qwen3.8-omni-flash"


def segments(con) -> dict[str, dict]:
    out = {}
    q = (
        "SELECT s.job_id, s.segment_index, s.processed_text, s.audio_sec, a.metadata_json "
        "FROM segments s JOIN asr_attempts a ON a.job_id = s.job_id AND a.segment_index = s.segment_index "
        "WHERE a.kind = 'original' AND a.adopted = 1 AND a.metadata_json LIKE '%\"decode\"%' "
        "AND s.processed_text IS NOT NULL AND s.processed_text != ''"
    )
    for job, idx, text, sec, am in con.execute(q):
        d = (json.loads(am).get("decode") or {}).get("segments") or []
        if not d:
            continue
        out[f"{job}:{idx}"] = {
            "text": text,
            "sec": sec,
            "min_logprob": min(s["avg_logprob"] for s in d),
            "max_temp": max(s["temperature"] for s in d),
        }
    return out


def pick(n: int) -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    segs = segments(con)
    path = OUT / "picked.json"
    old = json.loads(path.read_text("utf-8")) if path.exists() else []
    pool = [k for k in segs if k not in set(old)]
    low = sorted(pool, key=lambda k: segs[k]["min_logprob"])[: n // 2]
    rest = [k for k in pool if k not in set(low)]
    rnd = random.Random(len(old) + 1209).sample(rest, n - len(low))
    new = low + rnd
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(old + new), encoding="utf-8")
    cand = [{"key": k, "text": segs[k]["text"]} for k in new]
    (OUT / "pii_candidates.json").write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"pool {len(segs)}; picked {len(new)} (lowest logprob {len(low)}, random {len(rnd)}); total {len(old) + len(new)}")


def run() -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    ok = set(json.loads((OUT / "pii_ok.json").read_text("utf-8")))
    picked = json.loads((OUT / "picked.json").read_text("utf-8"))
    jobs = []
    for k in picked:
        if k not in ok:
            continue
        wav, text = clip_for(con, k)
        if wav is None:
            continue
        jobs.append((MODEL, "m2", k, wav, text))
        jobs.append((MODEL, "m1", k, wav, None))
    print(f"{len(jobs) // 2} segments cleared and cut", flush=True)
    ajr.run([MODEL], jobs, 4, 900)  # deadline is a duration in seconds


def labels(con) -> dict[str, tuple[str, bool]]:
    segs = {}
    for k in json.loads((OUT / "picked.json").read_text("utf-8")):
        wav, text = clip_for(con, k)
        segs[k] = text
    heard: dict[str, dict] = {}
    for r in ajr.load_runs().values():
        k = r["clip"]
        if r["model"] != MODEL or k not in segs or r["mode"] not in ("m1", "m2"):
            continue
        if r["mode"] == "m2" and r["text"] != segs[k]:
            continue
        h = (r.get("parsed") or {}).get("heard")
        if h is not None:
            heard.setdefault(k, {})[r["mode"]] = h
    out = {}
    for k, hs in heard.items():
        if len(hs) < 2:
            continue
        flags = [ajr.m1_flags(h, segs[k]) for h in hs.values()]
        sev = any(e >= 3 and e >= 0.5 * n for e, n in (fw_extra(h, segs[k]) for h in hs.values()))
        out[k] = ("錯" if all(flags) else "乾淨" if not any(flags) else "分歧", sev)
    return out


def score() -> None:
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    segs = segments(con)
    lab = labels(con)
    low = set(sorted(segs, key=lambda k: segs[k]["min_logprob"])[: max(1, len(segs) // 10)])
    print(f"labelled {len(lab)}")
    for name, keys in (("lowest-logprob half", [k for k in lab if k in low]),
                       ("random half", [k for k in lab if k not in low])):
        c = {x: sum(lab[k][0] == x for k in keys) for x in ("錯", "分歧", "乾淨")}
        print(f"{name}: {len(keys)} → 錯 {c['錯']}, 分歧 {c['分歧']}, 乾淨 {c['乾淨']}")
    (OUT / "judge.json").write_text(json.dumps({k: list(v) for k, v in lab.items()}, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pick").add_argument("--n", type=int, default=20)
    sub.add_parser("run")
    sub.add_parser("score")
    a = ap.parse_args()
    {"pick": lambda: pick(a.n), "run": run, "score": score}[a.cmd]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
