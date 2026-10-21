"""Precision of the 2026-10-13 scan signals against the audio judge (2026-10-22 nightly, E4).

The plan was to run the judge (qwen-omni, M1 and M2) on every segment of
`data/logs/review/scan_2026-10-13.json` (270 flagged, 67 controls). The OpenRouter key's weekly
limit stopped audio calls first (402: audio needs at least US$0.50 left), so this only reuses
the judge answers already in `audio_judge/runs.jsonl` for those segments. Those segments came
from other pools (tiers, severe ranking, text-judge items), so they are not a random draw from
the scan; read the counts as a first look, not as the signals' precision.

Judge class as in `tier_validate.py`: 錯 when M1 and 主見 both differ from the production text by
>= 2 consecutive non-filler Han characters, 乾淨 when neither does, 分歧 otherwise. The M2 answer
may have been asked with another version of FW's text (a rerun); its heard field is used as is.

    uv run python experiments/signal_precision.py

Printout is counts only.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "src"))
import audio_judge_run as ajr  # noqa: E402

SCAN = ROOT / "data" / "logs" / "review" / "scan_2026-10-13.json"
MODEL = "qwen/qwen3.8-omni-flash"


def main() -> int:
    d = json.loads(SCAN.read_text(encoding="utf-8"))
    entries = {f"{e['job_id']}:{e['segment_index']}": e for e in d["entries"]}
    heard: dict[str, dict] = {}
    for r in ajr.load_runs().values():
        k = r["clip"]
        if r["model"] != MODEL or k not in entries or r["mode"] not in ("m1", "m2") or "error" in r:
            continue
        h = (r.get("parsed") or {}).get("heard")
        if h is not None:
            heard.setdefault(k, {})[r["mode"]] = h
    cls = {}
    for k, hs in heard.items():
        if len(hs) < 2:
            continue
        text = entries[k].get("processed_text") or ""
        flags = [ajr.m1_flags(h, text) for h in hs.values()]
        cls[k] = "錯" if all(flags) else "乾淨" if not any(flags) else "分歧"
    print(f"掃描 {len(entries)} 段，有 M1 與主見 {len(cls)} 段")
    print("訊號 | 有結果／標到 | 錯 | 分歧 | 乾淨")
    by: dict[str, list[str]] = {}
    for k, e in entries.items():
        for s in e.get("signals") or []:
            by.setdefault(s["name"], []).append(k)
        if e["group"] != "candidate":
            by.setdefault("（對照組）", []).append(k)
    for name, ks in sorted(by.items(), key=lambda x: -len(x[1])):
        c = Counter(cls[k] for k in ks if k in cls)
        print(f"{name} | {sum(c.values())}/{len(ks)} | {c['錯']} | {c['分歧']} | {c['乾淨']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
