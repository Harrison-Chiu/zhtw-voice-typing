"""Audio judge on real segments: plan item B of the 2026-10-22 nightly.

B1: every severe-ranking candidate with score >= 3 (`severe/ge3.json`, written by severe_rank.py)
instead of a fixed top 30. B2: the items that were waiting for Harrison's ears: the review page's
cases (`build_audit_page.py`), the blind tier queue of 2026-10-20 (`blind_key_2026-10-20.json`) and
the segments Haiku judged FW worse on (`disagreement_judge/**/fw_bad.json`).

Each segment gets M1 (blind dictation) and M2 (judge the FW text) from the models chosen in A2.
Models without a zero-retention endpoint only get segments a PII subagent cleared
(`real/pii_ok.json`; prompt in scripts/prompts/pii-filter.md).

    uv run python experiments/audio_judge_real.py keys        # real/keys.json + real/pii_candidates.json
    uv run python experiments/audio_judge_real.py run --models ...
    uv run python experiments/audio_judge_real.py score --models ...

Outputs under data/logs/review/audio_judge/real/ (gitignored, has transcripts); printout is counts.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
import audio_judge_run as ajr  # noqa: E402
from audio_judge import DB, OUT, clip_for  # noqa: E402
from build_audit_page import seg_info  # noqa: E402

REAL = OUT / "real"
REVIEW = ROOT / "data" / "logs" / "review"
SEVERE = ("多處不符", "大部分沒說", "沒有說話")


def _con() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)


def keys() -> None:
    import build_audit_page as bap
    from source_styles import load_sources

    groups: dict[str, set[str]] = defaultdict(set)
    for x in json.loads((REVIEW / "severe" / "ge3.json").read_text(encoding="utf-8")):
        groups[x["key"]].add("B1 嚴重 ≥3")
    sources, meta = load_sources()
    con = _con()
    for c in bap.merge_cases(con, sources, meta) + bap.loop_cases(con, sources, meta):
        groups[c["key"]].add("B2 案例：" + c["group"])
    for k in json.loads((REVIEW / "severe" / "top.json").read_text(encoding="utf-8")):
        groups[k["key"]].add("B2 案例：嚴重排行前 30")
    for k in json.loads((REVIEW / "blind_key_2026-10-20.json").read_text(encoding="utf-8")):
        groups[k].add("B2 層級盲聽")
    for p in (REVIEW / "disagreement_judge").rglob("fw_bad.json"):
        for x in json.loads(p.read_text(encoding="utf-8")):
            groups[x["key"]].add("B2 Haiku 判 FW 讀錯")
    rows, cand = [], []
    for k in sorted(groups):
        info = seg_info(con, k)
        if info is None:
            continue
        rows.append({"key": k, "groups": sorted(groups[k]), "text": info["text"], "sec": info["sec"]})
        cand.append({"key": k, "text": info["text"]})
    REAL.mkdir(parents=True, exist_ok=True)
    (REAL / "keys.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    (REAL / "pii_candidates.json").write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"共 {len(rows)} 段：" + "、".join(f"{g} {n}" for g, n in
                                          sorted(Counter(g for r in rows for g in r["groups"]).items())))


def jobs(models: list[str]) -> list:
    rows = json.loads((REAL / "keys.json").read_text(encoding="utf-8"))
    con = _con()
    out = []
    for r in rows:
        wav = clip_for(con, r["key"])[0]
        if wav is None:
            continue
        for m in models:
            out.append((m, "m2", r["key"], wav, r["text"]))
            out.append((m, "m1", r["key"], wav, None))
    return out


def run(models: list[str], workers: int, deadline: float) -> None:
    # models without zero retention only get keys in real/pii_ok.json (audio_judge_run.cleared)
    ajr.run(models, jobs(models), workers, deadline)


def score(models: list[str]) -> None:
    rows = json.loads((REAL / "keys.json").read_text(encoding="utf-8"))
    runs = ajr.load_runs()
    by = {(r["model"], r["mode"], r["clip"]): r for r in runs.values()}
    for m in models:
        verdicts = Counter()
        per_group = defaultdict(Counter)
        for r in rows:
            p = (by.get((m, "m2", r["key"])) or {}).get("parsed") or {}
            v = p.get("verdict") or "沒有回答"
            verdicts[v] += 1
            for g in r["groups"]:
                per_group[g][v] += 1
        print(f"{m}：{dict(verdicts)}")
        for g, c in sorted(per_group.items()):
            print(f"  {g}：{dict(c)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keys")
    r = sub.add_parser("run")
    r.add_argument("--models", nargs="+", required=True)
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--deadline", type=float, default=1500.0)
    s = sub.add_parser("score")
    s.add_argument("--models", nargs="+", required=True)
    a = ap.parse_args()
    if a.cmd == "keys":
        keys()
    elif a.cmd == "run":
        run(a.models, a.workers, a.deadline)
        sys.stdout.flush()
        os._exit(0)
    else:
        score(a.models)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
