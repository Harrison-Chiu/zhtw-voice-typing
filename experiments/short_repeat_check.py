"""Would a text-repeat check on short segments in the tray drop real speech? (2026-10-21)

docs/nightly/2026-10-21_短段併段與語助詞/progress.md, 「單次嚴重排行」: every segment since
2026-09-01 where FW wrote 10 or more characters that were probably not said is a looping phrase on
a segment of 0.9–2.1 s that was not slow, so D15／D16 (which grade by transcription time) let it
through. Before proposing a check on the text itself, this counts how often the offline repeat
signals fire on short segments and, where Qwen heard the same audio, whether Qwen also wrote a
repeat (then the person probably said it, like 對對對對對) or not.

For each segment under MAX_SEC with FW text: does `char-repeat` or `phrase-repeat` fire, how many
characters the loop adds (`severe_rank.repeat_extra`), and the same on the Qwen text. Counts only.

    uv run python experiments/short_repeat_check.py
"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))
from long_segment_qwen import baseline, load_new  # noqa: E402
from scan_error_candidates import load_segments  # noqa: E402
from severe_rank import repeat_extra  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.signals import scan_segment  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
MAX_SEC = 3.0
REPEAT = {"char-repeat", "phrase-repeat"}
TIERS = ("strong", "boundary_error", "split", "boundary_other", "clean")


def main() -> int:
    diag, _ = load_sources()
    qw = {k: v["qw"] for k, v in diag.items() if "qw" in v}
    qw.update(baseline())
    qw.update(load_new())
    recs = [
        r
        for r in load_segments(DB)
        if r["processed_text"].strip() and (r["audio_sec"] or 0) < MAX_SEC
    ]
    hit = []
    for r in recs:
        names = {h.name for h in scan_segment(r["_segment"])}
        if names & REPEAT:
            hit.append((r, names))
    print(f"<{MAX_SEC:g} 秒、FW 有文字的段 {len(recs)}；重複訊號標到 {len(hit)}")

    rows = Counter()
    by_extra = Counter()
    for r, names in hit:
        key = f"{r['job_id']}:{r['segment_index']}"
        extra = repeat_extra(r["processed_text"])
        size = "迴圈多 ≥10 字" if extra >= 10 else "迴圈多 3–9 字" if extra >= 3 else "迴圈多 <3 字"
        if key not in qw:
            q = "沒有 Qwen"
        elif repeat_extra(qw[key]) >= max(3, extra // 2):
            q = "Qwen 也重複"
        elif not qw[key].strip():
            q = "Qwen 空白"
        else:
            q = "Qwen 沒重複"
        slow = "偏慢" if names & {"slow-transcription", "short-audio-slow"} else "不偏慢"
        after = "09-01 後" if (r["created_at"] or "") >= "2026-09-01" else "09-01 前"
        rows[(size, q)] += 1
        by_extra[(after, slow, size)] += 1

    print("\n迴圈大小 × Qwen 同一段音訊")
    qs = ("Qwen 也重複", "Qwen 沒重複", "Qwen 空白", "沒有 Qwen")
    print("  " + " " * 14 + "".join(f"{q:>12}" for q in qs))
    for size in ("迴圈多 ≥10 字", "迴圈多 3–9 字", "迴圈多 <3 字"):
        print(f"  {size:12}" + "".join(f"{rows[(size, q)]:>12d}" for q in qs))

    print("\n日期 × 轉錄是否偏慢 × 迴圈大小（偏慢的已由 D15／D16 處理）")
    for k in sorted(by_extra):
        print(f"  {' '.join(k):30} {by_extra[k]:4d}")

    # The candidate rule against the 2026-10-20 tiers of the <3 s segments (not formally frozen
    # yet, roadmap E): how many of each tier it would drop, at each loop threshold.
    _, meta = load_sources()
    tiers = Counter(meta[k]["tier"] for k in meta)
    print("\n候選規則「<3 秒、迴圈多 ≥門檻字就捨棄文字」對 2026-10-20 層級（<3 秒段）")
    print("  門檻  " + "".join(f"{t:>16}" for t in TIERS))
    for th in (3, 5, 10, 15):
        hits = Counter()
        for r, _ in hit:
            key = f"{r['job_id']}:{r['segment_index']}"
            if key in meta and repeat_extra(r["processed_text"]) >= th:
                hits[meta[key]["tier"]] += 1
        print(f"  ≥{th:<4d}" + "".join(f"{f'{hits[t]}／{tiers[t]}':>16}" for t in TIERS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
