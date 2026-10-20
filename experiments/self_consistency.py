"""faster-whisper against its own rerun, before and after normalisation (2026-10-20).

docs/nightly/2026-10-20_正規化/progress.md fill-time item 15. docs/error-labels-plan.md 7.4
measured on raw text that a segment whose rerun (same settings) gives other text is far more often
an error (34%) than clean (2.7%). Here the same comparison under three foldings of both texts:

- raw: stripped text
- light: `source_styles.light` (s2t, the comparison canon, punctuation dropped)
- M3: `eval.normalize.normalize` with s2t, all seven steps

for the frozen 9.2 tiers and the proposed tiers (`proposed_tiers.py`): the share of segments whose
two runs differ, per tier, and the AUC of the normalised distance between the runs
(`consensus.distance`) for strong errors against clean segments. Segments without a rerun are left
out.

    uv run python experiments/self_consistency.py
Counts only; nothing with transcript text is written.
"""

from __future__ import annotations

import sys
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proposed_tiers import auc, proposed_tiers  # noqa: E402
from source_styles import light, load_sources  # noqa: E402

from asr_input.eval.consensus import distance  # noqa: E402
from asr_input.eval.normalize import normalize  # noqa: E402

S2T = opencc.OpenCC("s2t").convert
FOLDS = {
    "原文": lambda t: (t or "").strip(),
    "輕度": light,
    "M3": lambda t: normalize(t, S2T),
}
SHOWN = ("strong", "split", "empty", "clean")


def main() -> int:
    sources, meta = load_sources()
    keys = [k for k, s in sources.items() if s.get("fw") is not None and s.get("fr") is not None]
    print(f"有重跑的 {len(keys)} 段")
    tiers = {"凍結": {k: meta[k]["tier"] for k in keys}}
    proposed = proposed_tiers()
    tiers["建議"] = {k: proposed[k] for k in keys}
    for name, tier_of in tiers.items():
        print(f"\n{name}層級")
        for fold, f in FOLDS.items():
            parts = []
            for t in SHOWN:
                ks = [k for k in keys if tier_of[k] == t]
                if not ks:
                    continue
                diff = sum(f(sources[k]["fw"]) != f(sources[k]["fr"]) for k in ks)
                parts.append(f"{t} {diff}／{len(ks)}（{100 * diff / len(ks):.1f}%）")
            pos = [
                distance(sources[k]["fw"], sources[k]["fr"], f)
                for k in keys
                if tier_of[k] == "strong"
            ]
            neg = [
                distance(sources[k]["fw"], sources[k]["fr"], f)
                for k in keys
                if tier_of[k] == "clean"
            ]
            print(
                f"  {fold:4}  兩次不同："
                + "、".join(parts)
                + f"；距離 AUC 強錯對乾淨 {auc(pos, neg):.3f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
