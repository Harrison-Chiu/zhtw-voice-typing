"""Text-only diagnostics for one segment heard by faster-whisper and several listeners (2026-10-20).

Reading the three listener texts side by side (docs/error-labels-plan.md 9.6) showed that many
"disagreements" are not two different hearings: a listener wrote the same sound in another
script (AssemblyAI "Okay" for 好, Qwen 喂 for "Why"), the segment holds nothing but
interjections, or the only difference is a glyph OpenCC writes differently (因爲／因為). This
module tags those cases so they can be counted and filtered; it decides nothing.

Everything is computed from text. Inputs are raw transcripts; `canon` normalises them (CER
normalisation, punctuation dropped, Taiwan glyph fold of `processing.tw_glyphs`, lower case).
Edit classes come from `eval.harmless`.

Per pair (faster-whisper against one listener), `pair_tags`:
- same: equal after `canon`
- glyph: equal after `canon` but not before the glyph fold
- harmless: every edit is filler／variant／numeral／repeat (`harmless.HARMLESS`) or one of the
  two classes added here, particle and de (`DIAG_HARMLESS`; pass `skip=HARMLESS` for the rules
  before them); a repeat longer than `MAX_REPEAT` characters is a loop and counts as harmful,
  and a numeral edit has to be equal without its numerals
  Two texts that are both interjections only (Uh against 呃) are harmless as well
- sound: every edit is harmless or homophone／near-sound (needs `pinyin=`)
- script: both have text and no script in common (han／kana／latin／hangul／other)
- empty: the listener wrote nothing
- position of the harmful edits: whole (nothing in common), head, tail, ends (head and tail
  only), middle (one piece), several

Per segment, `segment_tags`: short (< 1 s), kana, other_script (hangul or anything outside
han／kana／latin), all_interjection (every text that has words is interjections only),
listeners_interjection (faster-whisper wrote words, every listener only interjections or
nothing), and the agreement counts used by the caller.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Callable

from asr_input.eval.harmless import HARMLESS, SOUND, Pinyin, classify_op
from asr_input.eval.metrics import normalize_text, strip_punctuation
from asr_input.processing.tw_glyphs import TW_GLYPHS

_GLYPHS = str.maketrans(TW_GLYPHS)
# Interjections in the scripts the listeners answered in: Chinese ones (eval.metrics
# LOOSE_FILLERS plus 哼／嘿／喂／哈) and Latin ones. 喂／哈 are words in some sentences, so
# they count only when a whole text is made of interjections.
_INTERJ_HAN = "呃嗯啊哦喔哎欸誒诶唉呀耶哼嘿喂哈噢"
_INTERJ_LATIN = r"mm-?hmm|mhm|hmm+|hm|mm+|um+|uh+|ah+|oh+|eh+|er|huh"
_INTERJ = re.compile(rf"[{_INTERJ_HAN}]|\b(?:{_INTERJ_LATIN})\b", re.IGNORECASE)
SHORT_SEC = 1.0
# `harmless` calls any piece that repeats its neighbours a repeat, so a 40-time loop that a
# listener does not have counts as harmless there. Here a repeat is harmless only up to this
# many characters (a stutter of a word or two).
MAX_REPEAT = 4
# `harmless` also calls any replace with a digit in it and unequal lengths a numeral, which
# lets a 119-character garbage run with a "1" in it pass. Here a numeral edit must be equal
# once digits and Chinese numerals are removed from both sides.
_NUMERALS = re.compile(r"[0-9〇零一二三四五六七八九十百千萬万億亿兩两點点.]")
# Two more harmless classes here, from the 2026-10-20 count of the remaining edits (9.7):
# - particle: a piece made only of sentence particles (嗎 against 嘛, an added 啦), which
#   changes the tone, not what was said
# - de: 的／得／地 written for one another (same sound, the choice is a writing rule)
_PARTICLES = set("嗎嘛吧啦了呢喔哦耶呀啊囉咧唷吶") | set(_INTERJ_HAN)
_DE = set("的得地")
DIAG_HARMLESS = HARMLESS + ("particle", "de")


def canon(text: str | None, to_traditional: Callable[[str], str] | None = None) -> str:
    text = strip_punctuation(normalize_text(text or "", to_traditional))
    return text.translate(_GLYPHS).lower()


def scripts(text: str) -> set[str]:
    """Scripts of the letters in text: han, kana, latin, hangul, other."""
    out = set()
    for ch in text:
        if not unicodedata.category(ch).startswith("L"):
            continue
        o = ord(ch)
        if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF:
            out.add("han")
        elif 0x3040 <= o <= 0x30FF or 0x31F0 <= o <= 0x31FF:
            out.add("kana")
        elif ch.isascii() or 0x00C0 <= o <= 0x024F:
            out.add("latin")
        elif 0xAC00 <= o <= 0xD7AF or 0x1100 <= o <= 0x11FF:
            out.add("hangul")
        else:
            out.add("other")
    return out


def is_interjection(text: str) -> bool:
    """True for a text that has letters and nothing but interjections."""
    rest = _INTERJ.sub("", text)
    return bool(scripts(text)) and not scripts(rest)


def _extra_class(x: str, y: str) -> str | None:
    if set(x + y) <= _PARTICLES:
        return "particle"
    if x and len(x) == len(y) and all(p == q or {p, q} <= _DE for p, q in zip(x, y, strict=True)):
        return "de"
    return None


def _harmful_spans(a: str, b: str, skip: tuple[str, ...], pinyin: Pinyin | None):
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    bad = []
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            continue
        cls = classify_op(tag, a, b, i1, i2, j1, j2, pinyin)
        if cls == "repeat" and max(i2 - i1, j2 - j1) > MAX_REPEAT:
            cls = "loop"
        elif cls == "numeral" and _NUMERALS.sub("", a[i1:i2]) != _NUMERALS.sub("", b[j1:j2]):
            cls = "other-replace"
        elif cls.startswith("other") or cls in SOUND:
            cls = _extra_class(a[i1:i2], b[j1:j2]) or cls
        if cls not in skip:
            bad.append((i1, i2, j1, j2))
    return ops, bad


def harmful_share(a: str, b: str, skip=DIAG_HARMLESS, pinyin: Pinyin | None = None) -> float:
    """Characters in edits outside `skip` over the longer text (as `harmless.harmful_dist`)."""
    if not a and not b:
        return 0.0
    _ops, bad = _harmful_spans(a, b, skip, pinyin)
    return sum(max(i2 - i1, j2 - j1) for i1, i2, j1, j2 in bad) / max(len(a), len(b))


def position(
    a: str, b: str, pinyin: Pinyin | None = None, skip: tuple[str, ...] = DIAG_HARMLESS
) -> str | None:
    """Where the harmful edits sit; None when there are none."""
    ops, bad = _harmful_spans(a, b, skip, pinyin)
    if not bad:
        return None
    if not any(tag == "equal" for tag, *_ in ops):
        return "whole"
    head = [s for s in bad if s[0] == 0 and s[2] == 0]
    tail = [s for s in bad if s[1] == len(a) and s[3] == len(b)]
    mid = [s for s in bad if s not in head and s not in tail]
    if mid:
        return "middle" if len(mid) == 1 and not head and not tail else "several"
    if head and tail:
        return "ends"
    return "head" if head else "tail"


def pair_tags(
    fw: str | None,
    listener: str | None,
    to_traditional: Callable[[str], str] | None = None,
    pinyin: Pinyin | None = None,
    skip: tuple[str, ...] = DIAG_HARMLESS,
) -> dict:
    a, b = canon(fw, to_traditional), canon(listener, to_traditional)
    unfolded = strip_punctuation(normalize_text(fw or "", to_traditional)).lower()
    unfolded_b = strip_punctuation(normalize_text(listener or "", to_traditional)).lower()
    tags: dict = {
        "same": a == b,
        "glyph": a == b and unfolded != unfolded_b,
        "empty": not b,
        "script": bool(scripts(a)) and bool(scripts(b)) and not scripts(a) & scripts(b),
        "harmful": harmful_share(a, b, skip, pinyin),
    }
    # "Uh" against 呃: two interjections in different scripts are the same sound
    if is_interjection(a) and is_interjection(b):
        tags["harmful"] = 0.0
    tags["harmless"] = not tags["same"] and tags["harmful"] == 0
    tags["sound"] = (
        pinyin is not None
        and not tags["same"]
        and not tags["harmless"]
        and harmful_share(a, b, skip + SOUND, pinyin) == 0
    )
    tags["position"] = position(a, b, pinyin, skip)
    return tags


def segment_tags(
    fw: str | None,
    listeners: dict[str, str | None],
    audio_sec: float | None,
    to_traditional: Callable[[str], str] | None = None,
    threshold: float = 0.5,
    pinyin: Pinyin | None = None,
    skip: tuple[str, ...] = DIAG_HARMLESS,
) -> dict:
    """Segment tags plus `pairs` (per listener) and agreement counts at `threshold`.

    Agreement uses the harmful share, so fillers, glyphs and the other harmless classes do
    not split two texts. fw_support: listeners that agree with faster-whisper.
    best_answer: the most listeners that agree with one listener's text (itself included)
    among those that disagree with faster-whisper.
    """
    heard = {k: v for k, v in listeners.items() if v is not None}
    texts = [canon(fw, to_traditional)] + [canon(v, to_traditional) for v in heard.values()]
    letters = set().union(*(scripts(t) for t in texts))
    pairs = {k: pair_tags(fw, v, to_traditional, pinyin, skip) for k, v in heard.items()}
    worded = [t for t in texts if scripts(t)]
    against = [k for k, p in pairs.items() if p["harmful"] >= threshold]
    best = 0
    for k in against:
        ck = canon(heard[k], to_traditional)
        n = sum(
            harmful_share(ck, canon(heard[o], to_traditional), skip, pinyin) < threshold
            for o in against
        )
        best = max(best, n)
    fw_c = texts[0]
    return {
        "short": audio_sec is not None and audio_sec < SHORT_SEC,
        "kana": "kana" in letters,
        "other_script": bool(letters & {"hangul", "other"}),
        "all_interjection": bool(worded) and all(is_interjection(t) for t in worded),
        "listeners_interjection": bool(heard)
        and bool(scripts(fw_c))
        and not is_interjection(fw_c)
        and all(not scripts(t) or is_interjection(t) for t in texts[1:]),
        "listeners": len(heard),
        "fw_support": len(heard) - len(against),
        "best_answer": best,
        "pairs": pairs,
    }
