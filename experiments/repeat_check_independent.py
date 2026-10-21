"""Do the short-segment repeat checks hold up against a target they did not define? (2026-10-22)

docs/nightly/2026-10-21_短段併段與語助詞/followup.md section 5 scored the compression ratio and the
speaking-rate cap against "loops" found by `severe_rank.repeat_extra`, which also reads repetition off
the same FW text, so 9/9 there is close to circular. Here the target is independent of repetition:
FW wrote at least EXCESS more characters (punctuation removed) than every other listener of the same
audio (Qwen, aa, f3 from the latest diagnosis file). Listeners can be wrong too, so this is a second
opinion, not ground truth; human listening is still missing.

For each check (compression ratio over several thresholds, speaking-rate cap) it prints how many
target segments it catches (recall), how many non-target segments it flags, and the same split at
2026-09-01 (D15/D16). Counts only, no transcripts.

    uv run python experiments/repeat_check_independent.py
"""

from __future__ import annotations

import math
import re
import sqlite3
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from severe_rank import repeat_extra  # noqa: E402
from source_styles import load_sources  # noqa: E402

DB = ROOT / "data" / "logs" / "history.sqlite3"
EXCESS = 5
RATE = 6.0  # chars per second, followup section 5
SLACK = 2
_PUNCT = re.compile(r"[\s\W_]+", re.UNICODE)


def ratio(text: str) -> float:
    b = text.encode("utf-8")
    return len(b) / len(zlib.compress(b)) if b else 0.0


def n(text: str) -> int:
    return len(_PUNCT.sub("", text or ""))


def main() -> int:
    src, meta = load_sources()
    con = sqlite3.connect(f"file:{DB.as_posix()}?mode=ro", uri=True)
    created = {}
    for key in src:
        job = key.rsplit(":", 1)[0]
        row = con.execute("SELECT created_at FROM jobs WHERE id = ?", (job,)).fetchone()
        created[key] = row[0] if row else ""
    rows = []
    for key, s in src.items():
        fw = s.get("fw") or ""
        others = [s[k] for k in ("qw", "aa", "f3") if s.get(k) is not None]
        if not fw.strip() or not others:
            continue
        excess = n(fw) - max(n(o) for o in others)
        rows.append({
            "late": created[key] >= "2026-09-01", "sec": meta[key]["sec"],
            "target": excess >= EXCESS, "loop": repeat_extra(fw) >= 10,
            "cr": ratio(fw), "rate": n(fw) > RATE * meta[key]["sec"] + SLACK,
        })
    checks = {f"壓縮比 >{t}": (lambda r, t=t: r["cr"] > t) for t in (1.2, 1.3, 1.5, 2.0, 2.4)}
    checks["語速上限"] = lambda r: r["rate"]
    checks["壓縮比 >1.5 或語速上限"] = lambda r: r["cr"] > 1.5 or r["rate"]
    print(f"目標：FW 比每一家聽者都多寫 ≥{EXCESS} 字（去標點）。段數 {len(rows)}，"
          f"段長 {min(r['sec'] for r in rows):.2f}–{max(r['sec'] for r in rows):.2f} 秒")
    for label, sub in (("全部", rows), ("09-01 前", [r for r in rows if not r["late"]]),
                       ("09-01 後", [r for r in rows if r["late"]])):
        tgt = [r for r in sub if r["target"]]
        rest = [r for r in sub if not r["target"]]
        print(f"\n[{label}] 目標 {len(tgt)} 段（其中迴圈 {sum(r['loop'] for r in tgt)}）、其他 {len(rest)} 段")
        for name, f in checks.items():
            hit = sum(f(r) for r in tgt)
            fa = sum(f(r) for r in rest)
            print(f"  {name:<16} 抓到 {hit}/{len(tgt)}   誤標 {fa}/{len(rest)}")
        miss = [r for r in tgt if not (r["cr"] > 1.5 or r["rate"])]
        print(f"  兩個都沒抓到的目標 {len(miss)} 段：迴圈 {sum(r['loop'] for r in miss)}，"
              f"段長中位 {sorted(r['sec'] for r in miss)[len(miss) // 2] if miss else math.nan:.2f} 秒")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
