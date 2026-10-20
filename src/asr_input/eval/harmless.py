"""Classify each edit between two transcripts of the same audio (2026-10-20).

The rules of `experiments/label_robustness.py`, as a module so every new listener result is
measured the same way (`experiments/label_tiers.py`). That script keeps its own copy so its
2026-10-20 numbers stay reproducible; the copies differ only in the variant list (here
`metrics.LOOSE_FOLD`, which leaves out 份／分).

One character alignment (difflib), each non-equal piece put in one class:

- filler: inserted or dropped fillers (呃／嗯／啊／哦／欸…)
- variant: 他／她／它 and glyph variants (`metrics.LOOSE_FOLD`)
- numeral: Arabic digits against Chinese numerals
- repeat: an inserted or dropped piece that repeats the characters next to it (stutter)
- homophone: same character count, same toneless pinyin
- near-sound: same pinyin after merging zh/z ch/c sh/s n/l f/h and -ng/-n
- other-replace / other-insert / other-delete

The first four are harmless for a reader; homophone and near-sound are a wrong word but the
same hearing. Pinyin needs `pypinyin`, which is not a project dependency (only analysis uses
it); callers pass `pinyin=` and without it the two sound classes fall into other-replace.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Callable

from asr_input.eval.metrics import LOOSE_FILLERS, LOOSE_FOLD

HARMLESS = ("filler", "variant", "numeral", "repeat")
SOUND = ("homophone", "near-sound")
NEAR = [("zh", "z"), ("ch", "c"), ("sh", "s"), ("ng", "n"), ("l", "n"), ("h", "f")]
_DIGITS = str.maketrans("0123456789", "〇一二三四五六七八九")
_VARIANTS = {k: v for k, v in LOOSE_FOLD.items() if chr(k) not in "0123456789"}

Pinyin = Callable[[str], list[str]]


def is_filler(s: str) -> bool:
    return not LOOSE_FILLERS.sub("", s)


def near(p: str) -> str:
    for a, b in NEAR:
        p = p.replace(a, b)
    return p


def classify_op(
    tag: str, a: str, b: str, i1: int, i2: int, j1: int, j2: int, pinyin: Pinyin | None = None
) -> str:
    x, y = a[i1:i2], b[j1:j2]
    if tag == "replace":
        if x.translate(_VARIANTS) == y.translate(_VARIANTS):
            return "variant"
        if x.translate(_DIGITS) == y.translate(_DIGITS) or (
            re.search(r"\d", x + y) and len(x) != len(y)
        ):
            return "numeral"
        if is_filler(x) and is_filler(y):
            return "filler"
        if pinyin is not None and len(x) == len(y):
            px, py = pinyin(x), pinyin(y)
            if px and len(px) == len(py):
                if px == py:
                    return "homophone"
                if [near(p) for p in px] == [near(p) for p in py]:
                    return "near-sound"
        return "other-replace"
    piece, ctx, at = (x, b, j1) if tag == "delete" else (y, a, i1)
    if is_filler(piece):
        return "filler"
    n = len(piece)
    if ctx[max(0, at - n) : at] == piece or ctx[at : at + n] == piece:
        return "repeat"
    own = a if tag == "delete" else b
    start = i1 if tag == "delete" else j1
    if own[max(0, start - n) : start] == piece or own[start + n : start + 2 * n] == piece:
        return "repeat"
    return "other-" + tag


def edits(a: str, b: str, pinyin: Pinyin | None = None) -> list[tuple[str, str, str]]:
    """(class, piece of a, piece of b) per edit; a and b should already be normalised."""
    out = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag != "equal":
            out.append((classify_op(tag, a, b, i1, i2, j1, j2, pinyin), a[i1:i2], b[j1:j2]))
    return out


def harmful_dist(
    a: str, b: str, skip: tuple[str, ...] = HARMLESS, pinyin: Pinyin | None = None
) -> float:
    """Share of characters in edits outside `skip`, over the longer text."""
    if not a and not b:
        return 0.0
    bad = sum(max(len(x), len(y)) for c, x, y in edits(a, b, pinyin) if c not in skip)
    return bad / max(len(a), len(b))
