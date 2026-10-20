"""How each source writes: what every normalisation step touches, per source (2026-10-20).

docs/nightly/2026-10-20_正規化/plan.md goal 4: a table for choosing models and reading
disagreements, not a rule (the normalisation treats every source the same way). For each source
and each step of `asr_input.eval.normalize`, the characters that step alone changes (character
edits between the base normalisation and base plus that step) per 100 base characters. Also the
share of characters OpenCC s2t changes (simplified script), Arabic digits and Latin letters.

AssemblyAI and fish-audio were only sent the segments where the first listeners disagreed, so the
table is printed twice: all segments a source has, and the segments every source has.

    uv run python experiments/source_habits.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import opencc

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source_styles import load_sources  # noqa: E402

from asr_input.eval.metrics import error_rate  # noqa: E402
from asr_input.eval.normalize import STEPS, normalize  # noqa: E402

ORDER = ["fw", "fr", "qw", "aa", "f3"]
_s2t = opencc.OpenCC("s2t").convert


def habits(texts: list[str]) -> dict[str, float]:
    base_chars = s2t_changed = digits = latin = 0
    touched = dict.fromkeys(STEPS, 0)
    for t in texts:
        raw = normalize(t, None, steps=())
        base = normalize(t, _s2t, steps=())
        base_chars += len(base)
        s2t_changed += sum(a != b for a, b in zip(raw, base, strict=False))
        digits += sum(ch.isdigit() for ch in base)
        latin += sum("a" <= ch <= "z" for ch in base)
        for step in STEPS:
            touched[step] += error_rate(base, normalize(t, _s2t, steps=(step,))).errors
    per = 100 / max(base_chars, 1)
    return {"segs": len(texts), "chars": base_chars, "s2t": s2t_changed * per,
            "digits": digits * per, "latin": latin * per, **{s: v * per for s, v in touched.items()}}  # fmt: skip


def table(title: str, sources: dict[str, dict[str, str]], keys: list[str]) -> None:
    cols = ["segs", "chars", "s2t", "digits", "latin", *STEPS]
    print(f"\n== {title} ==（每 100 字；segs、chars 是段數與字數）")
    print(f"  {'':4}" + "".join(f"{c:>9}" for c in cols))
    for name in ORDER:
        texts = [sources[k][name] for k in keys if name in sources[k]]
        if not texts:
            continue
        h = habits(texts)
        print(
            f"  {name:4}"
            + "".join(f"{h[c]:>9}" if c in ("segs", "chars") else f"{h[c]:>9.2f}" for c in cols)
        )


def main() -> int:
    sources, _ = load_sources()
    keys = list(sources)
    table("各來源有的全部段", sources, keys)
    common = [k for k in keys if all(n in sources[k] for n in ORDER)]
    table(f"五個來源都有的 {len(common)} 段", sources, common)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
