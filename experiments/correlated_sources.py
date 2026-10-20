"""Which listeners are too alike to be separate votes, and what that does to the tiers (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 3. Reading the 35 segments whose tier
moves when fish-audio (f3) joins, Qwen (qw) and f3 wrote the very same raw text (punctuation
included) about as often as faster-whisper does against its own rerun (fw–fr). The N-source rule
counts every listener as one vote, so two listeners of one family make a strong error out of one
opinion.

1. Raw-identical rate of every source pair on the segments every source has (all of them are
   segments with a disagreement, so the rates are low for everyone; what matters is the ratio to
   fw–fr, which is one model against itself).
2. Families from data: listener pairs whose rate is at least RATIO × the fw–fr rate are merged
   (transitively). Printed for several ratios to show how stable the grouping is.
3. Tiers with the step-wise normalisation (s2t) for QW＋AA, QW＋AA＋F3, and QW＋AA＋F3 with
   `families` and/or `empty` (`asr_input.eval.consensus.tier`), each against the frozen 9.2 tier
   and against QW＋AA.

    uv run python experiments/correlated_sources.py
Counts only; nothing with transcript text is written.
"""

from __future__ import annotations

import itertools
import sys
from collections import Counter
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_styles import SOURCES, light, load_sources  # noqa: E402

from asr_input.eval.consensus import tier  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402

S2T = opencc.OpenCC("s2t").convert
LISTENERS = ("qw", "aa", "f3")
BASELINE = ("fw", "fr")
RATIO = 0.8
EMPTY = "empty"


def identical_rates(sources: dict, keys: list[str]) -> dict[tuple[str, str], tuple[int, int]]:
    """(raw identical, identical after the light fold) per source pair over `keys`."""
    out = {}
    for a, b in itertools.combinations(SOURCES, 2):
        raw = sum(sources[k][a].strip() == sources[k][b].strip() for k in keys)
        lt = sum(light(sources[k][a]) == light(sources[k][b]) for k in keys)
        out[(a, b)] = (raw, lt)
    return out


def families_at(rates: dict, n: int, ratio: float) -> dict[str, str]:
    base = rates[BASELINE][0] / n
    parent = {k: k for k in LISTENERS}

    def find(k: str) -> str:
        while parent[k] != k:
            k = parent[k]
        return k

    for a, b in itertools.combinations(LISTENERS, 2):
        pair = (a, b) if (a, b) in rates else (b, a)
        if rates[pair][0] / n >= ratio * base:
            parent[find(b)] = find(a)
    return {k: find(k) for k in LISTENERS}


def main() -> int:
    sources, meta = load_sources()
    common = [k for k, s in sources.items() if all(s.get(x) is not None for x in SOURCES)]
    n = len(common)
    rates = identical_rates(sources, common)
    print(f"五家都有的 {n} 段，兩兩原文完全相同（括號內：輕度正規化後相同）")
    for (a, b), (raw, lt) in sorted(rates.items(), key=lambda x: -x[1][0]):
        print(
            f"  {a}–{b}  {raw:3d}（{lt:3d}）  {raw / n:.0%}  ＝fw–fr 的 {raw / rates[BASELINE][0]:.2f} 倍"
        )

    print(f"\n併族（聽者兩家原文相同率 ≥ 比例 × fw–fr 的 {rates[BASELINE][0] / n:.0%}）")
    for ratio in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        fam = families_at(rates, n, ratio)
        groups = Counter(fam.values())
        text = "、".join(
            "＋".join(k for k in LISTENERS if fam[k] == g) for g in dict.fromkeys(fam.values())
        )
        print(f"  {ratio:.1f}：{text}（{len(groups)} 族）")
    fam = families_at(rates, n, RATIO)

    m3 = lambda t: normalize(t, S2T)  # noqa: E731
    variants = {
        "QW＋AA": (("qw", "aa"), None, None),
        "QW＋AA＋F3": (LISTENERS, None, None),
        "QW＋AA＋F3，同族一票": (LISTENERS, fam, None),
        "QW＋AA＋F3，聽者全空另標": (LISTENERS, None, EMPTY),
        "QW＋AA＋F3，同族一票＋聽者全空另標": (LISTENERS, fam, EMPTY),
        "QW＋AA，聽者全空另標": (("qw", "aa"), None, EMPTY),
    }
    results = {}
    for name, (names, families, empty) in variants.items():
        results[name] = {
            key: tier(
                s.get("fw"),
                {k: s.get(k) for k in names},
                m3,
                required="qw",
                families=families,
                empty=empty,
            )
            for key, s in sources.items()
        }
    print(f"\n層級（步驟式正規化 s2t，{len(sources)} 段；併族比例 {RATIO}）")
    for name, got in results.items():
        vs_frozen = Counter(
            f"{meta[k]['tier']}→{t}" for k, t in got.items() if t != meta[k]["tier"]
        )
        vs_two = Counter(
            f"{results['QW＋AA'][k]}→{t}" for k, t in got.items() if t != results["QW＋AA"][k]
        )
        print(f"  {name}")
        print(
            f"    對凍結 {sum(vs_frozen.values())} 段換："
            + "、".join(f"{k} {v}" for k, v in vs_frozen.most_common())
        )
        if name != "QW＋AA":
            print(
                f"    對 QW＋AA {sum(vs_two.values())} 段換："
                + "、".join(f"{k} {v}" for k, v in vs_two.most_common())
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
