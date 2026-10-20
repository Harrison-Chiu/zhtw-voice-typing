"""The tiers the fill-time items of 2026-10-20 propose, and what they change downstream (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 5. Proposed tier of a segment:
step-wise normalisation (s2t), listeners Qwen＋AssemblyAI＋fish-audio, fish-audio and Qwen one
vote (`correlated_sources.families_at`), listeners that are all empty after normalisation get
their own tier, except when faster-whisper wrote 10 or more normalised characters per second of
audio (clean segments top out at 7.8; item 4), which stays a strong error.

Prints the moves against the frozen 9.2 tiers and, for the frozen and the proposed tiers, the
AUC of faster-whisper's own confidence fields (rerun of `fw_confidence.py`) for strong errors
against clean segments, and for strong＋split against clean. Fill-time item 11: the segments
that move, against the text-only meaning verdict of docs/error-labels-plan.md 9.7 (field
`meaning` of `data/logs/review/diagnosis_2026-10-20.json`, `experiments/three_way_diagnosis.py`),
as an independent check of the moves.

    uv run python experiments/proposed_tiers.py
Counts only; nothing with transcript text is written.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from correlated_sources import EMPTY, LISTENERS, RATIO, families_at, identical_rates  # noqa: E402
from source_styles import RERUN, SOURCES, load_sources  # noqa: E402
from three_way_diagnosis import REVIEW  # noqa: E402

from asr_input.eval.consensus import tier  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402

S2T = opencc.OpenCC("s2t").convert
CPS = 10.0
FIELDS = {"min_avg_logprob": -1, "max_temperature": 1, "max_compression_ratio": 1}


def auc(pos: list[float], neg: list[float]) -> float:
    """Probability that a positive scores higher than a negative (ties count half)."""
    wins = sum((p > q) + 0.5 * (p == q) for p in pos for q in neg)
    return wins / (len(pos) * len(neg))


def proposed_tiers() -> dict[str, str]:
    sources, meta = load_sources()
    common = [k for k, s in sources.items() if all(s.get(x) is not None for x in SOURCES)]
    fam = families_at(identical_rates(sources, common), len(common), RATIO)
    m3 = lambda t: normalize(t, S2T)  # noqa: E731
    proposed = {}
    for key, s in sources.items():
        t = tier(
            s.get("fw"),
            {k: s.get(k) for k in LISTENERS},
            m3,
            required="qw",
            families=fam,
            empty=EMPTY,
        )
        sec = meta[key]["sec"]
        if t == EMPTY and sec > 0 and len(m3(s.get("fw") or "")) / sec >= CPS:
            t = "strong"
        proposed[key] = t
    return proposed


def main() -> int:
    _, meta = load_sources()
    proposed = proposed_tiers()
    frozen = {k: m["tier"] for k, m in meta.items()}
    print("建議層級：", dict(Counter(proposed.values()).most_common()))
    moves = Counter(f"{frozen[k]}→{t}" for k, t in proposed.items() if t != frozen[k])
    print(
        f"對凍結 {sum(moves.values())} 段換："
        + "、".join(f"{k} {v}" for k, v in moves.most_common())
    )

    conf = {}
    for line in RERUN.read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        conf[r["key"]] = r  # the last run of a key wins
    print("\nFW 信心值 AUC（重跑結果；分數越高越像錯）")
    for name, tiers in (("凍結", frozen), ("建議", proposed)):
        for label, err in (("強錯", {"strong"}), ("強錯＋答案未定", {"strong", "split"})):
            keys = [k for k in tiers if k in conf]
            pos = [k for k in keys if tiers[k] in err]
            neg = [k for k in keys if tiers[k] == "clean"]
            parts = []
            for field, sign in FIELDS.items():
                vals = {k: conf[k].get(field) for k in pos + neg}
                p = [sign * vals[k] for k in pos if vals[k] is not None]
                q = [sign * vals[k] for k in neg if vals[k] is not None]
                parts.append(f"{field} {auc(p, q):.3f}")
            print(f"  {name}，{label} {len(pos)} 對乾淨 {len(neg)}：" + "、".join(parts))

    path = REVIEW / "diagnosis_2026-10-20.json"
    if path.exists():
        meaning = {r["key"]: r["meaning"] for r in json.loads(path.read_text(encoding="utf-8"))}
        print("\n換層級的段 × 9.7 語意判斷")
        by = {}
        for k, t in proposed.items():
            if t != frozen[k]:
                by.setdefault(f"{frozen[k]}→{t}", Counter())[meaning.get(k, "沒判過")] += 1
        for move, c in sorted(by.items(), key=lambda x: -sum(x[1].values())):
            print(
                f"  {move} {sum(c.values())}：" + "、".join(f"{a} {v}" for a, v in c.most_common())
            )
        for t in ("strong", "clean"):
            c = Counter(meaning.get(k, "沒判過") for k, v in proposed.items() if v == t)
            print(
                f"  建議層級 {t} 全部 {sum(c.values())}："
                + "、".join(f"{a} {v}" for a, v in c.most_common())
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
