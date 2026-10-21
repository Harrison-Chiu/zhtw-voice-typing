"""Is merging < 1 s segments needed at all? The simplest alternatives on the same cases (2026-10-21).

After 「短段併段與語助詞」 Harrison asked to recheck the merge from first principles: what is in a
< 1 s segment, whether the single decode already gets it right, and whether something simpler than
merging does the same. This reads the saved CPU runs of `short_merge.py` (S, M, N) and
`short_pad.py` (P) and, for the same < 1 s cases, scores what each strategy would output for the
short segment:

- S       the single decode (today)
- M       merged with the neighbour (the text M wrote on the short side)
- P       single decode with 0.5 s of pause on each side
- CAP     S, but nothing when S has more than CAP characters (a < 1 s segment holds at most about
          6: the speaking-rate p99 in this history is 5.56 characters per second)
- REPEAT  S, but nothing when its loop adds ≥ 10 characters (`severe_rank.repeat_extra`)
- DROP    nothing for every < 1 s segment

The listeners (Qwen, AssemblyAI, fish-audio) stand in for the truth. Leak = characters a strategy
wrote beyond the closest listener (after normalisation); it is the "single severe leak" Harrison
looks for. The thresholds were fixed before scoring.

    uv run python experiments/merge_first_principles.py

Writes `data/logs/review/audit/merge_fp.json` (gitignored; counts only, no text).
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from severe_rank import repeat_extra  # noqa: E402
from short_content import CLASSES, classify, f  # noqa: E402
from short_merge import cases, done_runs, extra_and_kept, segment_rows  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import distance  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
PAD = ROOT / "data" / "logs" / "review" / "short_merge" / "pad_runs.jsonl"
OUT = ROOT / "data" / "logs" / "review" / "audit" / "merge_fp.json"
LISTENERS = ("qw", "aa", "f3")
CAP = 6
STRATEGIES = ("S", "M", "P", "CAP", "REPEAT", "DROP")
_PUNCT = re.compile(r"[^\w]")


def main() -> int:
    sources, meta = load_sources()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    jobs = segment_rows(con)
    runs = done_runs()
    pad = {
        json.loads(x)["key"]: json.loads(x)
        for x in PAD.read_text(encoding="utf-8").splitlines()
        if x.strip()
    }
    keys = sorted(k for k in sources if meta[k]["sec"] < 1)
    cs, _ = cases(keys, jobs)
    last = {
        f"{job}:{segs[-1][0]}" for job, segs in jobs.items() if len(segs) > 1
    }

    # what is in a < 1 s segment: every one in the frozen set, not only those with a neighbour
    content = Counter()
    for k in keys:
        cls, _ = classify(sources[k])
        heard = [f(sources[k][x]) for x in LISTENERS if sources[k].get(x) is not None]
        n = max((len(h) for h in heard), default=0)
        content[(cls, "0" if n == 0 else "1" if n == 1 else "2" if n == 2 else "3+")] += 1
    print(f"<1 秒段（凍結集全部）{len(keys)} 段：分類 × 聽者寫的內容字數（正規化後，取最長的聽者）")
    for cls in CLASSES:
        row = [content.get((cls, b), 0) for b in ("0", "1", "2", "3+")]
        if sum(row):
            print(f"  {cls:8} 0 字 {row[0]:3d}  1 字 {row[1]:3d}  2 字 {row[2]:3d}  3+ 字 {row[3]:3d}")

    rows = []
    for c in cs:
        k = c["key"]
        if k not in runs or k not in pad:
            continue
        r = runs[k]
        src = sources[k]
        cls, _ = classify(src)
        heard = [src[x] for x in LISTENERS if src.get(x) is not None]
        s = r["S"]
        extra, kept = extra_and_kept(f(r["M"]), f(r["N"]), r["side"])
        out = {
            "S": s,
            "M": extra,
            "P": pad[k]["P"],
            "CAP": s if len(f(s)) <= CAP else "",
            "REPEAT": s if repeat_extra(_PUNCT.sub("", s)) < 10 else "",
            "DROP": "",
        }
        closest = min(heard, key=lambda h: distance(s, h, f))
        rows.append(
            {
                "cls": cls,
                "last": k in last,
                "kept": kept,
                "has": {n: bool(f(t)) for n, t in out.items()},
                "d": {n: distance(t, closest, f) for n, t in out.items()},
                "leak": {n: max(0, len(f(t)) - len(f(closest))) for n, t in out.items()},
            }
        )
    print(f"\n有 S／M／P 三種重跑的 <1 秒段 {len(rows)} 例")

    summary = {}
    print("\n策略    幻覺清掉（只有 FW 有）  內容還在（一致有內容）  都沒內容維持空白  不一致：比 S 近／遠  多吐字合計  單段最多多吐")
    for n in STRATEGIES:
        by = {cls: [r for r in rows if r["cls"] == cls] for cls in CLASSES}
        hall = by["只有 FW 有"]
        agree = by["一致有內容"]
        none = by["都沒內容"]
        dis = by["不一致"]
        res = {
            "hall_cleared": sum(not r["has"][n] for r in hall),
            "hall": len(hall),
            "content_kept": sum(r["has"][n] and r["d"][n] < 0.5 for r in agree),
            "agree": len(agree),
            "none_empty": sum(not r["has"][n] for r in none),
            "none": len(none),
            "dis_closer": sum(r["d"][n] < r["d"]["S"] for r in dis),
            "dis_farther": sum(r["d"][n] > r["d"]["S"] for r in dis),
            "dis": len(dis),
            "leak_total": sum(r["leak"][n] for r in rows),
            "leak_max": max(r["leak"][n] for r in rows),
        }
        summary[n] = res
        print(
            f"{n:7} {res['hall_cleared']:>8}／{res['hall']:<12} {res['content_kept']:>8}／{res['agree']:<12}"
            f" {res['none_empty']:>8}／{res['none']:<8} {res['dis_closer']:>8}／{res['dis_farther']:<8}"
            f" {res['leak_total']:>8} {res['leak_max']:>10}"
        )

    lasts = [r for r in rows if r["last"]]
    print(f"\n錄音最後一段是 <1 秒的 {len(lasts)} 例：分類 {dict(Counter(r['cls'] for r in lasts))}")
    for n in ("S", "M"):
        print(
            f"  {n}：多吐字合計 {sum(r['leak'][n] for r in lasts)}、"
            f"內容還在 {sum(r['has'][n] and r['d'][n] < 0.5 for r in lasts if r['cls'] == '一致有內容')}"
            f"／{sum(r['cls'] == '一致有內容' for r in lasts)}"
        )
    print(f"  併段後鄰段保留 <0.8：{sum(r['kept'] < 0.8 for r in lasts)}／{len(lasts)}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "content": {f"{a}|{b}": v for (a, b), v in content.items()},
                "summary": summary,
                "last": {
                    "n": len(lasts),
                    "cls": dict(Counter(r["cls"] for r in lasts)),
                    "leak": {n: sum(r["leak"][n] for r in lasts) for n in STRATEGIES},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"\n寫入 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
