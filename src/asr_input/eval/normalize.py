"""Step-wise normalisation for comparing transcripts of one audio across sources (2026-10-20).

docs/nightly/2026-10-20_正規化/plan.md. The aim is a character-by-character comparison that
keeps the order of the text, so two sources count as equal when they differ only in how the
same words were written, and a misheard word, a different word or a changed word order stays
a difference. Meaning is not judged here (that is `experiments/semantic_match.py`).

Each step can be switched on or off on its own (`steps=`), so a comparison can use all of them
while an output-side option (for example dropping fillers from what the tray types) can reuse
one step. A step is applied to every source the same way; nothing depends on which model
wrote the text, so a new source needs no new rule.

Steps, applied in this order:
- base (always): NFKC (full-width letters and digits), lower case, whitespace and punctuation
  removed, then `to_traditional` (OpenCC s2t in practice)
- filler: interjections removed (呃／嗯／啊… and uh／um／mm…); 喂 and 哈 only when the whole
  text is interjections, since they are words in some sentences
- glyph: Taiwan standard glyphs (`processing.tw_glyphs`) and the variants of
  `metrics.LOOSE_FOLD`, plus 着→著, 臺→台 and 餵→喂 (s2t turns the interjection 喂 into 餵)
- pronoun: 她／它／祂 → 他
- de: 得／地 → 的
- particle: sentence particles removed (嗎／嘛／吧／啦／了／呢…)
- numeral: Chinese numerals → Arabic digits by value (二十五 → 25, 二零二六 → 2026),
  百分之X → X
- repeat: a piece of 1–4 Han characters written twice or more in a row → once (stutter).
  Han only: on digits it would turn 2000 into 20, on Latin letters book into bok

Fillers go before repeat so 我呃我 becomes 我我 and then 我.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable

from asr_input.eval.metrics import LOOSE_FOLD
from asr_input.processing.tw_glyphs import TW_GLYPHS

STEPS = ("filler", "glyph", "pronoun", "de", "particle", "numeral", "repeat")

_HAN_FILLERS = "呃嗯啊哦喔哎欸誒诶唉呀耶哼嘿噢"
_WORD_FILLERS = "喂哈"
_LATIN_FILLERS = re.compile(
    r"\b(?:mm-?hmm|mhm|hmm+|hm|mm+|um+|uh+|ah+|oh+|eh+|er|huh)\b", re.IGNORECASE
)
_GLYPH = str.maketrans(
    TW_GLYPHS
    | {chr(k): v for k, v in LOOSE_FOLD.items() if chr(k) not in "0123456789她它祂"}
    | {"着": "著", "臺": "台", "餵": "喂"}
)
_PRONOUN = str.maketrans({"她": "他", "它": "他", "祂": "他"})
_DE = str.maketrans({"得": "的", "地": "的"})
_PARTICLES = re.compile("[嗎嘛吧啦了呢囉咧嘞唷吶]")
_DIGITS = dict(
    zip("〇零一二兩两三四五六七八九", (0, 0, 1, 2, 2, 2, 3, 4, 5, 6, 7, 8, 9), strict=True)
)
_SMALL = {"十": 10, "百": 100, "千": 1000}
_BIG = {"萬": 10_000, "万": 10_000, "億": 100_000_000, "亿": 100_000_000}
_NUM_RUN = re.compile("[〇零一二兩两三四五六七八九十百千萬万億亿]+")
_PERCENT = re.compile("百分之(?=[〇零一二兩两三四五六七八九十百千0-9])")
_REPEAT = re.compile(r"([㐀-鿿]{1,4}?)\1+")


def _strip(text: str) -> str:
    return "".join(
        ch
        for ch in text
        if not ch.isspace() and not unicodedata.category(ch).startswith(("P", "S"))
    )


def cn_number(run: str) -> str:
    """Arabic digits for a run of Chinese numerals."""
    if not any(ch in _SMALL or ch in _BIG for ch in run):
        return "".join(str(_DIGITS[ch]) for ch in run)
    total = section = num = 0
    for ch in run:
        if ch in _DIGITS:
            num = _DIGITS[ch]
        elif ch in _SMALL:
            section += (num or 1) * _SMALL[ch]
            num = 0
        else:
            total = (total + section + num) * _BIG[ch]
            section = num = 0
    return str(total + section + num)


def _is_interjections(text: str) -> bool:
    rest = _LATIN_FILLERS.sub("", text)
    rest = "".join(ch for ch in _strip(rest) if ch not in _HAN_FILLERS + _WORD_FILLERS)
    return bool(_strip(text)) and not rest


def normalize(
    text: str | None,
    to_traditional: Callable[[str], str] | None = None,
    steps: Iterable[str] = STEPS,
) -> str:
    steps = set(steps)
    unknown = steps - set(STEPS)
    if unknown:
        raise ValueError(f"unknown steps: {sorted(unknown)}")
    text = unicodedata.normalize("NFKC", text or "").lower()
    if "filler" in steps:
        if _is_interjections(text):
            return ""
        text = _LATIN_FILLERS.sub(" ", text)
    text = _strip(text)
    if to_traditional is not None:
        text = to_traditional(text)
    if "filler" in steps:
        text = "".join(ch for ch in text if ch not in _HAN_FILLERS)
    if "glyph" in steps:
        text = text.translate(_GLYPH)
    if "pronoun" in steps:
        text = text.translate(_PRONOUN)
    if "de" in steps:
        text = text.translate(_DE)
    if "particle" in steps:
        text = _PARTICLES.sub("", text)
    if "numeral" in steps:
        text = _NUM_RUN.sub(lambda m: cn_number(m.group()), _PERCENT.sub("", text))
    if "repeat" in steps:
        text = _REPEAT.sub(r"\1", text)
    return text
