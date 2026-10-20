"""Label tiers and harmless differences from the listener results, rerunnable (2026-10-20).

The monitor of docs/nightly/2026-10-20_特徵蒐集/plan.md item 5: give it the listener result
files of `scan_short_segments.py` and it prints
1. the tiers of docs/error-labels-plan.md 9.2 (same order of checks as written there)
2. the tiers again with the loose distance (`asr_input.eval.metrics.loose_text`), and how
   many segments change tier: the "loose normalisation recount" of 9.3
3. edit classes of `asr_input.eval.harmless` per tier (faster-whisper against the first listener)
4. homophone and near-sound pairs (faster-whisper word -> listener word), conversion c of the
   plan: statistics only, nothing is switched on. Pairs go to
   `data/logs/features/homophone_candidates_<date>.json` (gitignored, they are transcript
   pieces); the terminal gets counts, how many pairs both listeners agree on, and how many
   touch the config hotwords.

Pinyin needs `pypinyin`, which is not a project dependency:
    uv run --with pypinyin python experiments/label_tiers.py --limit 747
"""

from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

from disagreement_patterns import dist, loose  # noqa: E402
from label_robustness import label  # noqa: E402
from outlier_vs_listener import FIRST, SECOND  # noqa: E402
from scan_short_segments import OUT_DIR, has_text, load_results, population  # noqa: E402
from second_listener import DB, _s2t, norm  # noqa: E402

from asr_input.config import load_config  # noqa: E402
from asr_input.eval.harmless import HARMLESS, SOUND, edits  # noqa: E402
from asr_input.eval.metrics import loose_text  # noqa: E402

try:
    from pypinyin import Style, lazy_pinyin

    def pinyin(s: str) -> list[str]:
        return lazy_pinyin(s, style=Style.NORMAL, errors="ignore")
except ImportError:  # optional, see module docstring
    pinyin = None

TIER_ORDER = [
    "strong",
    "split",
    "boundary_error",
    "spelling",
    "clean",
    "boundary_other",
    "one",
    "none",
]


def tiers(items: list[dict], first: dict, second: dict, f=norm) -> dict[str, str]:
    """Tier per key; f is the normalisation the distance uses (norm = the 2026-10-20 labels)."""
    out: dict[str, str] = {}
    for it in items:
        k = it["key"]
        if not has_text(first, k):
            out[k] = "none"
            continue
        q = first[k]["text"]
        a = second[k]["text"] if has_text(second, k) else None
        d1 = dist(it["local"], q, f)
        d2 = dist(it["local"], a, f) if a is not None else None
        labs = {th: label(d1, d2, th) for th in (0.4, 0.5, 0.6)}
        base = labs[0.5]
        if len(set(labs.values())) > 1:
            out[k] = "boundary_error" if base == "error" else "boundary_other"
        elif base == "error":
            if (
                f is norm
                and label(dist(it["local"], q, loose), dist(it["local"], a, loose), 0.5) != "error"
            ):
                out[k] = "spelling"
            elif dist(q, a, f) >= 0.5:
                out[k] = "split"
            else:
                out[k] = "strong"
        else:
            out[k] = base  # clean or one
    return out


def counts(t: dict[str, str]) -> str:
    c = Counter(t.values())
    return "、".join(f"{k} {c[k]}" for k in TIER_ORDER if c[k])


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--limit", type=int, required=True)
    ap.add_argument("--first", default=FIRST)
    ap.add_argument("--second", default=SECOND)
    args = ap.parse_args()
    if pinyin is None:
        print("沒有 pypinyin：homophone／near-sound 會算進 other-replace\n")

    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    items = population(conn)[: args.limit]
    conn.close()
    first = load_results(OUT_DIR / args.first)
    second = load_results(OUT_DIR / args.second)
    local = {it["key"]: it["local"] for it in items}

    base = tiers(items, first, second)
    print("1. 層級（9.2）：" + counts(base))

    loose_t = tiers(items, first, second, f=lambda s: loose_text(s or "", _s2t))
    moved = Counter(f"{base[k]}→{loose_t[k]}" for k in base if base[k] != loose_t[k])
    print("2. 寬鬆正規化（metrics.loose_text）重算：" + counts(loose_t))
    print("   層級改變：" + ("、".join(f"{k} {v}" for k, v in moved.most_common()) or "無"))

    print("3. 各層級的編輯類別（FW 對第一個聽者，次數）")
    pairs: dict[tuple[str, str], dict] = {}
    for tier in TIER_ORDER:
        keys = [k for k, t in base.items() if t == tier and has_text(first, k)]
        if not keys:
            continue
        c = Counter()
        only_harmless = 0
        for k in keys:
            e = edits(norm(local[k]), norm(first[k]["text"]), pinyin)
            c.update(cls for cls, _x, _y in e)
            only_harmless += bool(e) and all(cls in HARMLESS for cls, _x, _y in e)
        print(
            f"   {tier} {len(keys)} 段（只差無害類 {only_harmless}）："
            + "、".join(f"{k} {v}" for k, v in c.most_common())
        )

    for name, res in (("first", first), ("second", second)):
        for k, fw in local.items():
            if not has_text(res, k):
                continue
            for cls, x, y in edits(norm(fw), norm(res[k]["text"]), pinyin):
                if cls in SOUND:
                    p = pairs.setdefault((x, y), {"class": cls, "first": set(), "second": set()})
                    p[name].add(k)
    both = {p: v for p, v in pairs.items() if v["first"] & v["second"]}
    hot = set(load_config()["asr"].get("hotwords", "").split())
    touches = [p for p in pairs if any(w in h or h in w for w in p for h in hot)]
    times = Counter(len(v["first"] | v["second"]) for v in pairs.values())
    print(
        f"4. 同音／近音替換：{len(pairs)} 對（同音 {sum(v['class'] == 'homophone' for v in pairs.values())}、"
        f"近音 {sum(v['class'] == 'near-sound' for v in pairs.values())}）；兩個聽者在同一段都給出的 {len(both)} 對；"
        f"碰到現有 hotwords 的 {len(touches)} 對"
    )
    print("   每對出現的段數分布：" + "、".join(f"{n} 段 {c} 對" for n, c in sorted(times.items())))
    out = ROOT / "data" / "logs" / "features" / f"homophone_candidates_{datetime.date.today()}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {
            "fw": x,
            "listener": y,
            "class": v["class"],
            "segments_first": len(v["first"]),
            "segments_second": len(v["second"]),
            "segments_both": len(v["first"] & v["second"]),
        }
        for (x, y), v in sorted(
            pairs.items(), key=lambda kv: -len(kv[1]["first"] | kv[1]["second"])
        )
    ]
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"   詞對寫到 {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
