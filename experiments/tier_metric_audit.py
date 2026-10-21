"""How the 50 % ratio behind the tiers behaves on short segments (2026-10-21).

Harrison asked after 「短段併段與語助詞」 whether the tier metric (consensus.distance: edits ÷ the
longer text, error at ≥ 0.5) is robust. This takes the frozen < 3 s tiers
(`data/logs/review/diagnosis_*.json`, 747 segments) and, for each segment, the closest listener:
its edit count (absolute) and the ratio. It prints how the two disagree and writes the numbers the
review page charts. Synthetic examples at the top show the same function on made-up text.

    uv run python experiments/tier_metric_audit.py

Writes `data/logs/review/audit/tier_metric.json` (gitignored; counts and per-segment numbers, no text).
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from short_content import f  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import distance  # noqa: E402
from asr_input.eval.metrics import error_rate  # noqa: E402

OUT = ROOT / "data" / "logs" / "review" / "audit" / "tier_metric.json"
LISTENERS = ("qw", "aa", "f3")
EXAMPLES = [
    ("兩字錯一字（同音）", "可以", "可已"),
    ("一字錯一字", "好", "號"),
    ("十九字錯九字", "我們等一下先去吃飯然後再回來把報告寫完", "我門等一夏先去次飯然候在回萊吧包告些完"),
    ("三十三字後面多吐十四字", "今天的會議主要是討論下一季的預算分配以及人力安排的問題",
     "今天的會議主要是討論下一季的預算分配以及人力安排的問題字幕由志願者提供謝謝大家收看"),
    ("一字對上十字迴圈", "好", "好好好好好好好好好好"),
    ("一字對上空白", "好", ""),
]


def edits(a: str, b: str) -> int:
    a, b = f(a or ""), f(b or "")
    return error_rate(a, b).errors if (a or b) else 0


def main() -> int:
    print("合成例子（同一個 distance）：")
    for name, a, b in EXAMPLES:
        d = distance(a, b, f)
        print(f"  {name}：差 {edits(a, b)} 字、比例 {d:.2f} → {'錯' if d >= 0.5 else '乾淨'}")

    sources, meta = load_sources()
    rows = []
    for key, src in sources.items():
        heard = [src[k] for k in LISTENERS if src.get(k) is not None]
        if "fw" not in src or not heard:
            continue
        pairs = [(distance(src["fw"], h, f), edits(src["fw"], h)) for h in heard]
        rows.append(
            {
                "tier": meta[key]["tier"],
                "sec": meta[key]["sec"],
                "fw_len": len(f(src["fw"])),
                "min_ratio": round(min(p[0] for p in pairs), 3),
                "min_abs": min(p[1] for p in pairs),
            }
        )
    print(f"\n段數 {len(rows)}（凍結的 <3 秒層級，聽者 {'／'.join(LISTENERS)} 取最接近 FW 的那家）")

    def bucket(n: int) -> str:
        return "0" if n == 0 else "1–2" if n <= 2 else "3–5" if n <= 5 else "6–10" if n <= 10 else "11+"

    order = ["0", "1–2", "3–5", "6–10", "11+"]
    tiers = ["strong", "split", "boundary_error", "boundary_other", "one", "clean"]
    print("\nFW 字數 × 層級")
    print("字數    " + "  ".join(f"{t:>14}" for t in tiers))
    table = {}
    for b in order:
        c = Counter(r["tier"] for r in rows if bucket(r["fw_len"]) == b)
        table[b] = {t: c.get(t, 0) for t in tiers}
        print(f"{b:6}  " + "  ".join(f"{c.get(t, 0):14d}" for t in tiers))

    errorish = [r for r in rows if r["tier"] in ("strong", "split")]
    clean = [r for r in rows if r["tier"] == "clean"]
    print(f"\n錯（強錯＋答案未定）{len(errorish)} 段，最接近的聽者只差：")
    for k in (1, 2, 3):
        print(f"  ≤{k} 字 {sum(r['min_abs'] <= k for r in errorish)}")
    print(f"乾淨 {len(clean)} 段，最接近的聽者還差：")
    for k in (1, 2, 3, 5):
        print(f"  ≥{k} 字 {sum(r['min_abs'] >= k for r in clean)}")
    one_char = [r for r in errorish if r["min_abs"] == 1]
    print(f"錯但只差 1 字的 {len(one_char)} 段，FW 字數分布 {Counter(r['fw_len'] for r in one_char)}")
    big_clean = [r for r in clean if r["min_abs"] >= 3]
    print(f"乾淨但差 ≥3 字的 {len(big_clean)} 段，FW 字數中位 "
          f"{sorted(r['fw_len'] for r in big_clean)[len(big_clean) // 2] if big_clean else '—'}")

    cross = Counter(
        (r["tier"] in ("strong", "split"), r["min_abs"] >= 3) for r in rows
        if r["tier"] in ("strong", "split", "clean")
    )
    print("\n比例（現行）對照「差 ≥3 字」：")
    print(f"  兩者都說錯 {cross[(True, True)]}、只有比例說錯 {cross[(True, False)]}、"
          f"只有字數說錯 {cross[(False, True)]}、兩者都說沒錯 {cross[(False, False)]}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(
        json.dumps(
            {
                "examples": [
                    {"name": n, "edits": edits(a, b), "ratio": round(distance(a, b, f), 3)}
                    for n, a, b in EXAMPLES
                ],
                "by_len": table,
                "points": rows,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"\n寫入 {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
