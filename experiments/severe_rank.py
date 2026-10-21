"""Which single segments did faster-whisper get most badly wrong? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/plan.md, fill-time direction. Harrison's conclusion on
「最近準確率較低」 (TODO 階段 3 item 5) was that the impression came from single bad hallucinations,
not from a rate going up, so the next search for hallucinations starts from the worst single cases.
Rates hide those; this ranks segments by how many characters FW probably wrote that were not said.

Each piece of evidence is an estimate in characters, so they share a scale:

- 語速: FW characters as typed (punctuation and spaces dropped, no other normalisation) beyond what the fastest normal speech would fit in the segment
  (the 99th percentile of characters per second over segments of 3 s or more, plus 2)
- 重複: characters of a looping phrase or character beyond its first occurrence
  (`signals.detect_phrase_repeat`, and runs of one character four times or more)
- 聽者: characters only FW wrote, or that sound nothing like what Qwen wrote there
  (`experiments/sound_diff.py`: 只有 FW + 不同音; segments with a local Qwen text only)
- 音節: FW characters beyond twice the syllables estimated from the audio
  (2026-10-20 audio features; 754 segments)

A segment's score is the largest of them, and the report says which ones agree. Run
`sound_diff.py` first. The ranked keys (no text) go to `data/logs/review/severe/top.json` for
listening; printed output is counts, dates and durations only.

    uv run python experiments/severe_rank.py
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from long_segment_qwen import S2T  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402

from asr_input.eval.normalize import normalize  # noqa: E402
from asr_input.eval.signals import detect_phrase_repeat, scan_segment  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
DIFF = ROOT / "data" / "logs" / "review" / "sound_diff" / "segments.jsonl"
FEATURES = sorted((ROOT / "data" / "logs" / "features").glob("segment_features_*.jsonl"))
OUT = ROOT / "data" / "logs" / "review" / "severe" / "top.json"
TOP = 30
# 2026-10-22 nightly B1: picked by rule instead of a fixed top N. Checked against the audio judge
# (qwen-omni M1 or 主見) on the score >= 3 pool: 36 picked, 23 of the 24 severe, 2 judged fine.
# docs/nightly/2026-10-22_音訊裁判層級逗號/progress.md「B 真實段」
SPEED_CAP = 6.5


def picked(x: dict) -> bool:
    e = x["evidence"]
    return (
        x["chars"] - SPEED_CAP * x["sec"] - 2 >= 3
        or (e["重複"] or 0) >= 3
        or (e["音節"] or 0) >= 5
        or ((e["聽者"] or 0) >= 3 and e["聽者"] >= 0.5 * x["chars"])
    )
_RUN = re.compile(r"(.)\1{3,}")
_TIMES = re.compile(r"^'(.*)' ×(\d+)$", re.DOTALL)


def repeat_extra(text: str) -> int:
    n = sum(len(m.group()) - 1 for m in _RUN.finditer(text))
    for hit in detect_phrase_repeat(text):
        m = _TIMES.match(hit)
        if m:
            n += len(m.group(1)) * (int(m.group(2)) - 1)
    return n


def main() -> int:
    recs = [r for r in load_segments(DB) if r["processed_text"].strip()]
    diff = {}
    if DIFF.exists():
        for line in DIFF.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                diff[r["key"]] = r
    feats = {}
    for path in FEATURES:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                feats[r["key"]] = r

    texts = {
        f"{r['job_id']}:{r['segment_index']}": normalize(r["processed_text"], S2T, steps=())
        for r in recs
    }
    rates = [
        len(texts[f"{r['job_id']}:{r['segment_index']}"]) / r["audio_sec"]
        for r in recs
        if (r["audio_sec"] or 0) >= 3
    ]
    r99 = statistics.quantiles(rates, n=100)[98]
    print(f"FW 有文字的段 {len(recs)}；≥3 秒段每秒字數 p99 = {r99:.2f}（語速上限用它）")

    rows = []
    for r in recs:
        key = f"{r['job_id']}:{r['segment_index']}"
        n = len(texts[key])
        sec = r["audio_sec"] or 0.0
        ev = {
            "語速": max(0, round(n - r99 * sec - 2)),
            "重複": repeat_extra(r["processed_text"]),
            "聽者": (diff[key]["只有 FW"] + diff[key]["不同音"]) if key in diff else None,
            "音節": (
                max(0, n - 2 * feats[key]["syllables"])
                if key in feats and feats[key]["syllables"] is not None
                else None
            ),
        }
        score = max(v for v in ev.values() if v is not None)
        rows.append(
            {
                "key": key,
                "date": (r["created_at"] or "")[:10],
                "sec": round(sec, 2),
                "chars": n,
                "score": score,
                "evidence": ev,
                "agree": sum(1 for v in ev.values() if v is not None and v >= 3),
                "signals": [h.name for h in scan_segment(r["_segment"])],
            }
        )
    rows.sort(key=lambda x: (-x["score"], -x["agree"]))

    print("\n分數分布（估計多寫的字數）")
    for lo in (3, 10, 30, 100):
        hit = [x for x in rows if x["score"] >= lo]
        multi = sum(x["agree"] >= 2 for x in hit)
        flagged = sum(bool(x["signals"]) for x in hit)
        print(
            f"  ≥{lo:3d} 字  {len(hit):5d} 段（兩種以上證據同意 {multi}、現有訊號標到 {flagged}）"
        )

    print(f"\n前 {TOP} 段（key 不印，寫到檔案）")
    print("  名次  日期        秒數   FW 字數  分數  語速  重複  聽者  音節  訊號")
    for i, x in enumerate(rows[:TOP], 1):
        e = x["evidence"]
        cells = "  ".join(
            f"{'—' if e[k] is None else e[k]:>4}" for k in ("語速", "重複", "聽者", "音節")
        )
        sig = ",".join(x["signals"]) or "—"
        print(
            f"  {i:4d}  {x['date']}  {x['sec']:6.2f}  {x['chars']:6d}  {x['score']:4d}  {cells}  {sig}"
        )

    top = rows[:TOP]
    months = Counter(x["date"][:7] for x in rows if x["score"] >= 10)
    print("\n分數 ≥10 字的段，依月份：" + "、".join(f"{m} {n}" for m, n in sorted(months.items())))
    per_month = Counter(x["date"][:7] for x in rows)
    print(
        "（各月 FW 有文字的段數："
        + "、".join(f"{m} {n}" for m, n in sorted(per_month.items()))
        + "）"
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(top, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n前 {TOP} 段寫到 {OUT.relative_to(ROOT).as_posix()}")
    # 2026-10-22 nightly B1: every candidate with score >= 3, for the audio judge (no fixed top N)
    ge3 = [x for x in rows if x["score"] >= 3]
    (OUT.parent / "ge3.json").write_text(json.dumps(ge3, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"分數 ≥3 的 {len(ge3)} 段寫到 ge3.json")
    rule = [x for x in rows if picked(x)]
    (OUT.parent / "rule.json").write_text(json.dumps(rule, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"照規則挑的 {len(rule)} 段寫到 rule.json（語速上限 {SPEED_CAP} 字／秒、重複 ≥3、音節 ≥5、聽者 ≥3 且 ≥一半）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
