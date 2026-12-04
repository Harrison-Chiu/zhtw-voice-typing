"""Symmetric sequential diff and tiered difference classification (TODO item 15).

Replaces the asymmetric "faster-whisper vs listeners, char-distance / max_len >= 0.5"
comparison with:
1. Character-level sequential alignment (`difflib.SequenceMatcher`) with NO reordering
   tolerance — swapped word order stays an `order_or_content` difference.
2. Explicit span classification where each difference category can be toggled on or off
   (orthography variants, particles, fillers, homophones, near-sound errors, etc.).
3. Absolute difference character count (`effective_chars`) rather than a length-coupled
   ratio, while not folding multi-copy hallucination loops into harmless stutters.
4. Fully symmetric N-source comparison (`all_agree`, `single_outlier`, `split_groups`,
   `all_disagree`) with no privileged reference model.
"""

from __future__ import annotations

import difflib
import itertools
import re
import statistics
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from asr_input.eval.harmless import NEAR
from asr_input.eval.metrics import LOOSE_FOLD
from asr_input.eval.normalize import cn_number
from asr_input.processing.tw_glyphs import TW_GLYPHS

ALL_CATEGORIES: tuple[str, ...] = (
    "glyph_variant",
    "pronoun",
    "de",
    "numeral",
    "filler",
    "particle",
    "stutter_repeat",
    "homophone",
    "near_sound",
    "loop_or_extra",
    "order_or_content",
)

# Preset tolerance sets (callers may pass any custom subset of ALL_CATEGORIES).
ORTHOGRAPHY_TOLERATED: frozenset[str] = frozenset(
    {"glyph_variant", "pronoun", "de", "numeral", "filler", "stutter_repeat"}
)
WITH_PARTICLE_TOLERATED: frozenset[str] = ORTHOGRAPHY_TOLERATED | {"particle"}
WITH_HOMOPHONE_TOLERATED: frozenset[str] = WITH_PARTICLE_TOLERATED | {"homophone"}
WITH_SOUND_TOLERATED: frozenset[str] = WITH_HOMOPHONE_TOLERATED | {"near_sound"}
DEFAULT_TOLERATED: frozenset[str] = ORTHOGRAPHY_TOLERATED

_HAN_FILLERS = frozenset("呃嗯啊哦喔哎欸誒诶唉呀耶哼嘿噢")
_WORD_FILLERS = frozenset("喂哈")
_PARTICLES = frozenset("嗎嘛吧啦了呢囉咧嘞唷吶")
_LATIN_FILLER_RE = re.compile(
    r"^(?:mm-?hmm|mhm|hmm+|hm|mm+|um+|uh+|ah+|oh+|eh+|er|huh)+$",
    re.IGNORECASE,
)

_GLYPH_TRANS = str.maketrans(
    TW_GLYPHS
    | {chr(k): v for k, v in LOOSE_FOLD.items() if chr(k) not in "0123456789她它祂"}
    | {"着": "著", "臺": "台", "餵": "喂"}
)
_PRONOUN_TRANS = str.maketrans({"她": "他", "它": "他", "祂": "他"})
_DE_TRANS = str.maketrans({"得": "的", "地": "的"})

_NUM_RUN_RE = re.compile("[〇零一二兩两三四五六七八九十百千萬万億亿]+")
_PERCENT_RE = re.compile("百分之(?=[〇零一二兩两三四五六七八九十百千0-9])")
_LOOP_RE = re.compile(r"(.{1,6}?)\1{2,}")

PinyinFn = Callable[[str], list[str]]
ToTraditionalFn = Callable[[str], str]


@dataclass(frozen=True)
class DiffSpan:
    """One non-equal aligned span between two prepared transcripts."""

    category: str
    a_text: str
    b_text: str

    @property
    def char_count(self) -> int:
        return max(len(self.a_text), len(self.b_text))


@dataclass(frozen=True)
class PairDiff:
    """Summary of differences between two transcripts after category filtering."""

    a_len: int
    b_len: int
    spans: tuple[DiffSpan, ...]
    by_category: dict[str, int]
    effective_chars: int
    ignored_chars: int

    @property
    def effective_ratio(self) -> float:
        denom = max(self.a_len, self.b_len)
        return self.effective_chars / denom if denom else 0.0


@dataclass(frozen=True)
class SymmetricResult:
    """Symmetric N-source comparison result (no privileged reference model)."""

    status: str  # insufficient_sources | all_agree | single_outlier | split_groups | all_disagree
    sources: tuple[str, ...]
    max_diff_chars: int
    outlier: str | None
    largest_group: tuple[str, ...]
    largest_group_families: int
    agreeing_families: int
    pairs: dict[tuple[str, str], PairDiff]
    max_effective_chars: int
    median_effective_chars: float


def _strip_punct_and_space(text: str) -> str:
    return "".join(
        ch
        for ch in text
        if not ch.isspace() and not unicodedata.category(ch).startswith(("P", "S"))
    )


def prepare_text(text: str | None, to_traditional: ToTraditionalFn | None = None) -> str:
    """Light preparation that preserves character order and repetitions."""
    prepared = unicodedata.normalize("NFKC", text or "").lower()
    prepared = _strip_punct_and_space(prepared)
    if to_traditional is not None:
        prepared = to_traditional(prepared)
    return prepared


def _is_han_char(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf"


def _is_pure_han(s: str) -> bool:
    return bool(s) and all(_is_han_char(ch) for ch in s)


def _is_filler_piece(s: str, whole_other_empty: bool = False) -> bool:
    if not s:
        return False
    if all(ch in _HAN_FILLERS for ch in s):
        return True
    if whole_other_empty and all(ch in _HAN_FILLERS or ch in _WORD_FILLERS for ch in s):
        return True
    return bool(_LATIN_FILLER_RE.fullmatch(s))


def _is_particle_piece(s: str) -> bool:
    return bool(s) and all(ch in _PARTICLES for ch in s)


def _norm_numerals(s: str) -> str:
    return _NUM_RUN_RE.sub(lambda m: cn_number(m.group()), _PERCENT_RE.sub("", s))


def _has_loop(s: str) -> bool:
    return bool(_LOOP_RE.search(s))


def _near_pinyin(p: str) -> str:
    for a, b in NEAR:
        p = p.replace(a, b)
    return p


def _consecutive_copies(full: str, start: int, piece: str) -> int:
    """Count consecutive adjacent copies of `piece` containing [start, start+len(piece))."""
    n = len(piece)
    count = 1
    pos = start - n
    while pos >= 0 and full[pos : pos + n] == piece:
        count += 1
        pos -= n
    pos = start + n
    while pos + n <= len(full) and full[pos : pos + n] == piece:
        count += 1
        pos += n
    return count


def _classify_span(
    tag: str,
    a_full: str,
    b_full: str,
    i1: int,
    i2: int,
    j1: int,
    j2: int,
    pinyin: PinyinFn | None,
) -> str:
    x, y = a_full[i1:i2], b_full[j1:j2]
    if tag == "replace":
        if x.translate(_GLYPH_TRANS) == y.translate(_GLYPH_TRANS):
            return "glyph_variant"
        if x.translate(_PRONOUN_TRANS) == y.translate(_PRONOUN_TRANS):
            return "pronoun"
        if x.translate(_DE_TRANS) == y.translate(_DE_TRANS):
            return "de"
        if _norm_numerals(x) == _norm_numerals(y):
            return "numeral"
        if _is_filler_piece(x) and _is_filler_piece(y):
            return "filler"
        if _is_particle_piece(x) and _is_particle_piece(y):
            return "particle"
        if _has_loop(x) or _has_loop(y):
            return "loop_or_extra"
        if pinyin is not None and len(x) == len(y) and _is_pure_han(x) and _is_pure_han(y):
            px, py = pinyin(x), pinyin(y)
            if px and len(px) == len(py):
                if px == py:
                    return "homophone"
                if [_near_pinyin(p) for p in px] == [_near_pinyin(p) for p in py]:
                    return "near_sound"
        return "order_or_content"

    # insert or delete
    piece = x if tag == "delete" else y
    own = a_full if tag == "delete" else b_full
    start = i1 if tag == "delete" else j1
    whole_other_empty = not (b_full if tag == "delete" else a_full)
    if _is_filler_piece(piece, whole_other_empty=whole_other_empty):
        return "filler"
    if _is_particle_piece(piece):
        return "particle"
    if _has_loop(piece):
        return "loop_or_extra"
    if 1 <= len(piece) <= 4:
        copies = _consecutive_copies(own, start, piece)
        if copies == 2:
            return "stutter_repeat"
        if copies >= 3:
            return "loop_or_extra"
    return "order_or_content"


def sequential_diff(
    a: str | None,
    b: str | None,
    *,
    to_traditional: ToTraditionalFn | None = None,
    pinyin: PinyinFn | None = None,
) -> list[DiffSpan]:
    """Align `a` and `b` sequentially and classify every non-equal span.

    Canonicalizes alignment direction internally so span categories and lengths
    stay strictly symmetric when `a` and `b` are swapped.
    """
    na = prepare_text(a, to_traditional=to_traditional)
    nb = prepare_text(b, to_traditional=to_traditional)
    if na == nb:
        return []

    swapped = na > nb
    left, right = (nb, na) if swapped else (na, nb)
    spans: list[DiffSpan] = []
    matcher = difflib.SequenceMatcher(None, left, right, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        cat = _classify_span(tag, left, right, i1, i2, j1, j2, pinyin)
        lt, rt = left[i1:i2], right[j1:j2]
        if tag == "replace" and cat == "order_or_content" and len(lt) == len(rt) > 1:
            for offset in range(len(lt)):
                sub_cat = _classify_span(
                    "replace",
                    left,
                    right,
                    i1 + offset,
                    i1 + offset + 1,
                    j1 + offset,
                    j1 + offset + 1,
                    pinyin,
                )
                lch, rch = lt[offset], rt[offset]
                spans.append(
                    DiffSpan(sub_cat, rch, lch) if swapped else DiffSpan(sub_cat, lch, rch)
                )
        else:
            spans.append(DiffSpan(cat, rt, lt) if swapped else DiffSpan(cat, lt, rt))
    return spans


def pair_diff_summary(
    a: str | None,
    b: str | None,
    *,
    ignore: Iterable[str] = DEFAULT_TOLERATED,
    to_traditional: ToTraditionalFn | None = None,
    pinyin: PinyinFn | None = None,
) -> PairDiff:
    """Compute symmetric difference counts between two transcripts."""
    ignore_set = set(ignore)
    unknown = ignore_set - set(ALL_CATEGORIES)
    if unknown:
        raise ValueError(f"unknown diff categories: {sorted(unknown)}")

    na = prepare_text(a, to_traditional=to_traditional)
    nb = prepare_text(b, to_traditional=to_traditional)
    spans = tuple(sequential_diff(a, b, to_traditional=to_traditional, pinyin=pinyin))

    by_cat: dict[str, int] = {}
    effective = 0
    ignored = 0
    for sp in spans:
        n = sp.char_count
        by_cat[sp.category] = by_cat.get(sp.category, 0) + n
        if sp.category in ignore_set:
            ignored += n
        else:
            effective += n

    return PairDiff(
        a_len=len(na),
        b_len=len(nb),
        spans=spans,
        by_category=by_cat,
        effective_chars=effective,
        ignored_chars=ignored,
    )


def _largest_agreeing_clique(
    names: list[str],
    agrees: dict[tuple[str, str], bool],
    families: Mapping[str, str] | None,
) -> tuple[tuple[str, ...], int]:
    """Return the largest clique of mutually agreeing sources and its family count."""
    best: tuple[str, ...] = (names[0],) if names else ()
    best_fams = 1 if names else 0
    for size in range(len(names), 1, -1):
        for group in itertools.combinations(names, size):
            if all(agrees[(min(u, v), max(u, v))] for u, v in itertools.combinations(group, 2)):
                fam_count = (
                    len({families.get(k, k) for k in group}) if families is not None else len(group)
                )
                if size > len(best) or (size == len(best) and fam_count > best_fams):
                    best = group
                    best_fams = fam_count
        if len(best) == size:
            return best, best_fams
    return best, best_fams


def symmetric_compare(
    sources: Mapping[str, str | None],
    *,
    max_diff_chars: int = 1,
    ignore: Iterable[str] = DEFAULT_TOLERATED,
    families: Mapping[str, str] | None = None,
    to_traditional: ToTraditionalFn | None = None,
    pinyin: PinyinFn | None = None,
) -> SymmetricResult:
    """Compare all available sources symmetrically without privileging any one source."""
    active_names = sorted(k for k, v in sources.items() if v is not None)
    pairs: dict[tuple[str, str], PairDiff] = {}
    agrees: dict[tuple[str, str], bool] = {}

    for u, v in itertools.combinations(active_names, 2):
        pd = pair_diff_summary(
            sources[u],
            sources[v],
            ignore=ignore,
            to_traditional=to_traditional,
            pinyin=pinyin,
        )
        pairs[(u, v)] = pd
        agrees[(u, v)] = pd.effective_chars <= max_diff_chars

    if len(active_names) < 2:
        return SymmetricResult(
            status="insufficient_sources",
            sources=tuple(active_names),
            max_diff_chars=max_diff_chars,
            outlier=None,
            largest_group=tuple(active_names),
            largest_group_families=len(active_names),
            agreeing_families=len(active_names),
            pairs=pairs,
            max_effective_chars=0,
            median_effective_chars=0.0,
        )

    eff_values = [p.effective_chars for p in pairs.values()]
    max_eff = max(eff_values)
    med_eff = float(statistics.median(eff_values))

    def _fam_count(group: Iterable[str]) -> int:
        if families is None:
            return len(list(group))
        return len({families.get(k, k) for k in group})

    if all(agrees.values()):
        return SymmetricResult(
            status="all_agree",
            sources=tuple(active_names),
            max_diff_chars=max_diff_chars,
            outlier=None,
            largest_group=tuple(active_names),
            largest_group_families=_fam_count(active_names),
            agreeing_families=_fam_count(active_names),
            pairs=pairs,
            max_effective_chars=max_eff,
            median_effective_chars=med_eff,
        )

    if len(active_names) >= 3:
        outlier_candidates = []
        for candidate in active_names:
            rest = [k for k in active_names if k != candidate]
            if all(agrees[(u, v)] for u, v in itertools.combinations(rest, 2)):
                outlier_candidates.append(candidate)
        if len(outlier_candidates) == 1:
            outlier = outlier_candidates[0]
            rest = tuple(k for k in active_names if k != outlier)
            rest_fams = _fam_count(rest)
            return SymmetricResult(
                status="single_outlier",
                sources=tuple(active_names),
                max_diff_chars=max_diff_chars,
                outlier=outlier,
                largest_group=rest,
                largest_group_families=rest_fams,
                agreeing_families=rest_fams,
                pairs=pairs,
                max_effective_chars=max_eff,
                median_effective_chars=med_eff,
            )

    best_group, best_fams = _largest_agreeing_clique(active_names, agrees, families)
    status = "split_groups" if len(best_group) >= 2 else "all_disagree"
    return SymmetricResult(
        status=status,
        sources=tuple(active_names),
        max_diff_chars=max_diff_chars,
        outlier=None,
        largest_group=best_group,
        largest_group_families=best_fams,
        agreeing_families=best_fams if len(best_group) >= 2 else 0,
        pairs=pairs,
        max_effective_chars=max_eff,
        median_effective_chars=med_eff,
    )
