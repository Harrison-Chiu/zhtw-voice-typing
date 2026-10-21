"""Frozen 9.2 tiers against the audio judge (2026-10-22 nightly, E7 and E3).

error-labels-plan 9.3 asks that strong errors sound wrong in >= 90% of cases and that clean
segments hold at most one whole-segment mishearing or hallucination; 9.4 lists suspect clean
segments (fell back to T > 0, low avg_logprob, differs from Qwen). Both were waiting for
Harrison's ears. This runs the judge (qwen-omni, M1 and M2) on all 747 tier segments instead.

The judge: 錯 when both M1 and M2's heard field differ from FW by >= 2 consecutive non-filler
Han characters (`audio_judge_run.m1_flags`), 乾淨 when neither does, 分歧 otherwise. Both modes are
needed: M2's heard field copies FW's text on short hallucinations (progress.md「B 真實段」).

    uv run python experiments/tier_validate.py pii        # tier_validate/pii_candidates.json
    uv run python experiments/tier_validate.py run        # after a subagent wrote pii_ok.json
    uv run python experiments/tier_validate.py score
    uv run python experiments/tier_validate.py signals    # E6, E12: other signals against the judge

Outputs under data/logs/review/tier_validate/ (gitignored); printout is counts.
"""

from __future__ import annotations

import argparse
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
from source_styles import load_sources  # noqa: E402

OUT = ROOT / "data" / "logs" / "review" / "tier_validate"
MODEL = "qwen/qwen3.8-omni-flash"
ERR = ("strong", "split", "boundary_error")


def pii() -> None:
    sources, _ = load_sources()
    ok = ajr.cleared()
    cand = [{"key": k, "text": s.get("fw") or ""} for k, s in sources.items() if k not in ok]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "pii_candidates.json").write_text(json.dumps(cand, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(sources)} 段，已放行 {len(sources) - len(cand)}，要過濾 {len(cand)}")


def run(workers: int, deadline: float) -> None:
    sources, _ = load_sources()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    jobs = []
    for k, s in sources.items():
        wav = clip_for(con, k)[0]
        if wav is None:
            continue
        jobs.append((MODEL, "m2", k, wav, s.get("fw") or ""))
        jobs.append((MODEL, "m1", k, wav, None))
    ajr.run([MODEL], jobs, workers, deadline)


def judge() -> dict[str, tuple[str, bool]]:
    """key → (錯 / 乾淨 / 分歧, severe: FW wrote >= 3 characters the judge did not hear, >= half)."""
    sources, _ = load_sources()
    heard: dict[str, dict] = {}
    for r in ajr.load_runs().values():
        k = r["clip"]
        if r["model"] != MODEL or k not in sources or r["mode"] not in ("m1", "m2"):
            continue
        if r["mode"] == "m2" and r["text"] != (sources[k].get("fw") or ""):
            continue
        h = (r.get("parsed") or {}).get("heard")
        if h is not None:
            heard.setdefault(k, {})[r["mode"]] = h
    out = {}
    for k, hs in heard.items():
        if len(hs) < 2:
            continue
        fw = sources[k].get("fw") or ""
        flags = [ajr.m1_flags(h, fw) for h in hs.values()]
        sev = any(e >= 3 and e >= 0.5 * n for e, n in (fw_extra(h, fw) for h in hs.values()))
        out[k] = ("錯" if all(flags) else "乾淨" if not any(flags) else "分歧", sev)
    return out


def suspect_clean(sources: dict, meta: dict) -> set[str]:
    """9.4: clean, the rerun fell back to T > 0, min avg_logprob < -1.13, differs from Qwen."""
    from blind_listen_queue import LOGPROB
    from segment_features import TABLE, load

    feats = load(TABLE)
    out = set()
    for k, m in meta.items():
        f = feats.get(k)
        if m["tier"] != "clean" or not f or not sources[k].get("qw"):
            continue
        if (f.get("max_temperature") or 0) > 0 and (f.get("min_avg_logprob") or 0) < LOGPROB \
                and ajr.light(sources[k].get("fw") or "") != ajr.light(sources[k]["qw"]):
            out.add(k)
    return out


def score() -> None:
    sources, meta = load_sources()
    j = judge()
    print(f"{len(sources)} 段，M1 與主見都有結果 {len(j)}")
    print("凍結層級 | 段數 | 錯 | 分歧 | 乾淨 | 嚴重（任一模式，可落在分歧）")
    for t, n in Counter(m["tier"] for m in meta.values()).most_common():
        ks = [k for k, m in meta.items() if m["tier"] == t and k in j]
        c = Counter(j[k][0] for k in ks)
        print(f"{t} | {len(ks)}/{n} | {c['錯']} | {c['分歧']} | {c['乾淨']} | {sum(j[k][1] for k in ks)}")
    sus = suspect_clean(sources, meta)
    ks = [k for k in sus if k in j]
    c = Counter(j[k][0] for k in ks)
    print(f"可疑乾淨（9.4） | {len(ks)}/{len(sus)} | {c['錯']} | {c['分歧']} | {c['乾淨']} | {sum(j[k][1] for k in ks)}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "judge.json").write_text(json.dumps({k: list(v) for k, v in j.items()}, ensure_ascii=False),
                                    encoding="utf-8")


def signals() -> None:
    """E6 and E12: offline signals and the listener-defined「FW 多吐字」target against the judge.

    Rows: the 747 tier segments with a judge class. Each signal prints flagged / judged 錯 /
    judged severe / 分歧 / judged 乾淨. Feature values come from the 2026-10-20 feature table
    (rerun of FW with the tray settings; segments without a row are left out of that signal)."""
    from repeat_check_independent import n as n_chars
    from segment_features import TABLE, load

    sources, meta = load_sources()
    j = judge()
    feats = load(TABLE)

    def f(k: str, name: str) -> float | None:
        v = (feats.get(k) or {}).get(name)
        return None if v in (None, "", "None") else float(v) if name != "rerun_same_as_tray" else v

    def excess(k: str) -> int | None:
        s = sources[k]
        others = [s[x] for x in ("qw", "aa", "f3") if s.get(x) is not None]
        return n_chars(s.get("fw") or "") - max(n_chars(o) for o in others) if others else None

    checks = {
        "FW 多吐字目標（比每家聽者多 ≥5 字）": lambda k: (excess(k) or 0) >= 5,
        "FW 比每家聽者多 ≥3 字": lambda k: (excess(k) or 0) >= 3,
        "退回取樣 T>0": lambda k: (f(k, "max_temperature") or 0) > 0,
        "avg_logprob < -1.13": lambda k: (f(k, "min_avg_logprob") or 0) < -1.13,
        "T>0 且 avg_logprob < -1.13": lambda k: (f(k, "max_temperature") or 0) > 0
        and (f(k, "min_avg_logprob") or 0) < -1.13,
        "重跑跟 tray 不同": lambda k: f(k, "rerun_same_as_tray") in ("False", False),
        "有聲秒字數 ≥10": lambda k: (f(k, "chars_per_voiced_sec") or 0) >= 10,
        "有聲秒字數 ≥15": lambda k: (f(k, "chars_per_voiced_sec") or 0) >= 15,
        "字數 > 2×音節": lambda k: (f(k, "chars") or 0) > 2 * (f(k, "syllables") or 1e9),
    }
    ks = [k for k in sources if k in j]
    c = Counter(j[k][0] for k in ks)
    print(f"有裁判結果 {len(ks)} 段：錯 {c['錯']}、分歧 {c['分歧']}、乾淨 {c['乾淨']}、嚴重 {sum(j[k][1] for k in ks)}")
    print("訊號 | 標到 | 錯 | 嚴重（任一模式，可落在分歧） | 分歧 | 乾淨")
    for name, fn in checks.items():
        hit = [k for k in ks if fn(k)]
        hc = Counter(j[k][0] for k in hit)
        print(f"{name} | {len(hit)} | {hc['錯']} | {sum(j[k][1] for k in hit)} | {hc['分歧']} | {hc['乾淨']}")
    print(f"基準（全部） | {len(ks)} | {c['錯']} | {sum(j[k][1] for k in ks)} | {c['分歧']} | {c['乾淨']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("pii")
    r = sub.add_parser("run")
    r.add_argument("--workers", type=int, default=16)
    r.add_argument("--deadline", type=float, default=1500.0)
    sub.add_parser("score")
    sub.add_parser("signals")
    a = ap.parse_args()
    if a.cmd == "pii":
        pii()
    elif a.cmd == "run":
        run(a.workers, a.deadline)
        sys.stdout.flush()
        os._exit(0)
    elif a.cmd == "signals":
        signals()
    else:
        score()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
