"""Tier rule variants left open by TODO items 11 and 12 (2026-10-22 nightly, E13).

Counts only, the frozen 9.2 tiers are not changed. Variants against the frozen tiers:

- new normalisation, listeners Qwen＋AssemblyAI (TODO 11, first half)
- the same plus fish-audio as a third listener (TODO 11, second half)
- the same with fish-audio and Qwen as one vote (`eval.consensus.families`)
- the full proposal of `proposed_tiers.py` (one vote, all-empty listeners tier, ≥10 chars/s)
- each of those with 「嗎」 kept by the particle step (TODO 12: 嗎 carries the yes/no question,
  嗎→嘛 differences mostly come with the two models disagreeing on the question mark)

Plus a question column: segments where FW and Qwen disagree on whether the text ends a sentence
with a question mark, by frozen tier.

    uv run python experiments/tier_variants.py
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from correlated_sources import BASELINE, EMPTY, LISTENERS, RATIO  # noqa: E402
from source_styles import load_sources  # noqa: E402

from asr_input.eval.consensus import families, tier  # noqa: E402
from asr_input.eval.normalize import STEPS, normalize  # noqa: E402

S2T = opencc.OpenCC("s2t").convert
CPS = 10.0
NO_MA = re.compile("[嘛吧啦了呢囉咧嘞唷吶]")  # normalize._PARTICLES without 嗎
QUESTION = re.compile(r"[?？]")


def norm(keep_ma: bool):
    if not keep_ma:
        return lambda t: normalize(t, S2T)
    steps = [s for s in STEPS if s != "particle"]
    return lambda t: normalize(NO_MA.sub("", S2T(t or "")), S2T, steps=steps)


def variant(sources, meta, fam, listeners, use_fam, empty, keep_ma) -> dict[str, str]:
    f = norm(keep_ma)
    out = {}
    for key, s in sources.items():
        t = tier(s.get("fw"), {k: s.get(k) for k in listeners}, f, required="qw",
                 families=fam if use_fam else None, empty=EMPTY if empty else None)
        if empty and t == EMPTY:
            sec = meta[key]["sec"]
            if sec > 0 and len(f(s.get("fw") or "")) / sec >= CPS:
                t = "strong"
        out[key] = t
    return out


def main() -> int:
    sources, meta = load_sources()
    fam = families(sources.values(), LISTENERS, BASELINE, RATIO)
    frozen = {k: m["tier"] for k, m in meta.items()}
    print("凍結層級：", dict(Counter(frozen.values()).most_common()))
    variants = {
        "新正規化 QW＋AA": (("qw", "aa"), False, False),
        "＋F3": (LISTENERS, False, False),
        "＋F3 同族一票": (LISTENERS, True, False),
        "完整建議（proposed_tiers）": (LISTENERS, True, True),
    }
    for name, (ls, use_fam, empty) in variants.items():
        for keep_ma in (False, True):
            t = variant(sources, meta, fam, ls, use_fam, empty, keep_ma)
            moves = Counter(f"{frozen[k]}→{v}" for k, v in t.items() if v != frozen[k])
            label = name + ("，保留嗎" if keep_ma else "")
            print(f"\n{label}：換 {sum(moves.values())} 段")
            print("  層級：", dict(Counter(t.values()).most_common()))
            print("  換法：" + "、".join(f"{k} {v}" for k, v in moves.most_common(12)))
            if keep_ma:
                base = variant(sources, meta, fam, ls, use_fam, empty, False)
                d = Counter(f"{base[k]}→{t[k]}" for k in t if t[k] != base[k])
                print(f"  跟不保留嗎比：換 {sum(d.values())} 段：" + "、".join(f"{k} {v}" for k, v in d.most_common()))

    print("\n問句一致欄：FW 與 Qwen 都有文字時，有沒有問號一致嗎（依凍結層級）")
    by = {}
    for k, s in sources.items():
        fw, qw = s.get("fw"), s.get("qw")
        if not fw or not qw:
            continue
        same = bool(QUESTION.search(fw)) == bool(QUESTION.search(qw))
        by.setdefault(frozen[k], Counter())["一致" if same else "不一致"] += 1
    for t, c in sorted(by.items(), key=lambda x: -sum(x[1].values())):
        print(f"  {t} {sum(c.values())}：不一致 {c['不一致']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
