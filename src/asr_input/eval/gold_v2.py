"""gold v2 scoring: marked answers, error vs preference, paired bootstrap (2026-12-09).

Spec: `docs/asr-benchmark-proposal.md` §3.4. One marked transcript per segment yields every
number, so `verbatim` and `input_ready` need no second transcript.

Marked answer syntax (punctuation and spaces in the answer are ignored like in the hypothesis):
- plain text: must be said/written
- `(x)`: optional. Writing it or leaving it out is not an error. The kind is detected from the
  content: `filler` (only interjections / sentence particles), `repeat` (the same text right
  before or after it, e.g. `你有(你有)`), otherwise `discourse` (e.g. `(就是)`, `(類似說)`)
- `{a|b}`: either form is right; the first is the canonical one used for lengths. An empty
  option (`{要|}`) means the text may be absent
- `{a|b}?`: the sources disagree and nobody has listened yet. Both count as right and the match
  is counted under `uncertain`, so a report can say how much of a score rests on unheard spots

Normalisation applied to both sides (`NORM_STEPS`): NFKC, lower case, punctuation and spaces
removed, s2t, Taiwan glyphs, 她/它→他, 得/地→的, Chinese numerals → digits. These are spelling
folds; fillers, particles and repeats are NOT folded away — they are scored as preferences below.

Every difference after alignment is one of:
- error: `substitution`, `deletion`, `insertion` (a char of required text wrong, missing, extra)
- preference (not in the error rate): `optional_kept` / `optional_dropped` (per optional kind),
  `filler_inserted` (an interjection or particle the answer does not have), `repeat_inserted`
  (extra copy of the 1–4 chars right before it), `alt_variant` (a non-canonical `{}` option),
  `uncertain_matched`

Scores per segment:
- error rate = errors / required chars (optional text excluded, `{}` counted by the canonical form)
- verbatim edits = errors + chars of dropped optional fillers/repeats
- input_ready edits = errors + chars of kept optional fillers/repeats + inserted fillers/repeats

Comparisons between two systems use a paired bootstrap over blocks (segments of one recording
are resampled together): Bisani & Ney 2004; blockwise resampling as in Liu et al. (Meta).
"""

from __future__ import annotations

import random
import re
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field

from asr_input.eval.normalize import normalize

NORM_STEPS = ("glyph", "pronoun", "de", "numeral")
FILLER_CHARS = set("呃嗯啊哦喔哎欸誒诶唉呀耶哼嘿噢")
PARTICLE_CHARS = set("嗎嘛吧啦了呢囉咧嘞唷吶")
_SOFT = FILLER_CHARS | PARTICLE_CHARS
_TOKEN = re.compile(r"\(([^()]*)\)|\{([^{}]*)\}(\?)?|([^(){}]+)")


@dataclass(frozen=True)
class Slot:
    options: tuple[str, ...]  # normalised; options[0] is canonical; "" allowed
    kind: str  # plain | optional | alt | uncertain
    optional_kind: str = ""  # filler | repeat | discourse (only for kind == optional)


@dataclass(frozen=True)
class Op:
    op: str  # match | sub | del | ins
    ref: str
    hyp: str
    slot: int  # -1 for insertions between slots
    option: int = 0


@dataclass
class SegmentScore:
    required_chars: int
    verbatim_chars: int
    errors: Counter = field(default_factory=Counter)  # substitution / deletion / insertion
    preferences: Counter = field(default_factory=Counter)  # counts of events
    preference_chars: Counter = field(default_factory=Counter)  # chars per event kind
    ops: list[Op] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return sum(self.errors.values())

    @property
    def verbatim_edits(self) -> int:
        return self.error_count + sum(
            self.preference_chars[k] for k in ("optional_dropped:filler", "optional_dropped:repeat")
        )

    @property
    def input_ready_edits(self) -> int:
        return self.error_count + sum(
            self.preference_chars[k]
            for k in (
                "optional_kept:filler",
                "optional_kept:repeat",
                "filler_inserted",
                "repeat_inserted",
            )
        )


def norm(text: str, to_traditional: Callable[[str], str] | None = None) -> str:
    return normalize(text, to_traditional, NORM_STEPS)


def parse_marked(marked: str, to_traditional: Callable[[str], str] | None = None) -> list[Slot]:
    """Marked answer → slots. Plain text becomes one slot per character."""
    raw: list[tuple[str, tuple[str, ...]]] = []
    pos = 0
    for m in _TOKEN.finditer(marked):
        if m.start() != pos:
            raise ValueError(f"unbalanced marks near {marked[pos : m.start() + 5]!r}")
        pos = m.end()
        opt, alt, unsure, plain = m.groups()
        if opt is not None:
            raw.append(("optional", (norm(opt, to_traditional),)))
        elif alt is not None:
            options = tuple(norm(o, to_traditional) for o in alt.split("|"))
            if len(options) < 2:
                raise ValueError(f"{{}} needs at least two options: {alt!r}")
            raw.append(("uncertain" if unsure else "alt", options))
        else:
            raw.extend(("plain", (ch,)) for ch in norm(plain, to_traditional))
    if pos != len(marked):
        raise ValueError(f"unbalanced marks near {marked[pos : pos + 5]!r}")

    slots: list[Slot] = []
    for i, (kind, options) in enumerate(raw):
        if kind != "optional":
            slots.append(Slot(options, kind))
            continue
        text = options[0]
        if not text:
            continue
        before = "".join(o[0] for _, o in raw[:i])[-len(text) :]
        after = "".join(o[0] for _, o in raw[i + 1 :])[: len(text)]
        if all(ch in _SOFT for ch in text):
            sub = "filler"
        elif text in (before, after):
            sub = "repeat"
        else:
            sub = "discourse"
        slots.append(Slot((text, ""), "optional", sub))
    return slots


def _build_dag(slots: Sequence[Slot]):
    """Nodes: (char or None for a junction, preds, slot, option)."""
    chars: list[str | None] = [None]
    preds: list[list[int]] = [[]]
    where: list[tuple[int, int]] = [(-1, 0)]
    prev = 0
    for s_i, slot in enumerate(slots):
        ends: list[int] = []
        for o_i, option in enumerate(slot.options):
            last = prev
            for ch in option:
                chars.append(ch)
                preds.append([last])
                where.append((s_i, o_i))
                last = len(chars) - 1
            ends.append(last)
        chars.append(None)
        preds.append(sorted(set(ends)))
        where.append((-1, 0))
        prev = len(chars) - 1
    return chars, preds, where


def align_marked(slots: Sequence[Slot], hyp: str) -> list[Op]:
    """Minimum edit-distance path of `hyp` through the answer lattice."""
    chars, preds, where = _build_dag(slots)
    n = len(hyp)
    inf = float("inf")
    cost = [[inf] * (n + 1) for _ in chars]
    back: list[list[tuple[str, int, int] | None]] = [[None] * (n + 1) for _ in chars]
    for j in range(n + 1):
        cost[0][j] = j
        back[0][j] = ("ins", 0, j - 1) if j else None
    for v in range(1, len(chars)):
        c = chars[v]
        for j in range(n + 1):
            best, how = inf, None
            if c is None:
                for p in preds[v]:
                    if cost[p][j] < best:
                        best, how = cost[p][j], ("eps", p, j)
            else:
                for p in preds[v]:
                    if j and cost[p][j - 1] + (c != hyp[j - 1]) < best:
                        best = cost[p][j - 1] + (c != hyp[j - 1])
                        how = ("match" if c == hyp[j - 1] else "sub", p, j - 1)
                for p in preds[v]:
                    if cost[p][j] + 1 < best:
                        best, how = cost[p][j] + 1, ("del", p, j)
            if j and cost[v][j - 1] + 1 < best:
                best, how = cost[v][j - 1] + 1, ("ins", v, j - 1)
            cost[v][j], back[v][j] = best, how

    ops: list[Op] = []
    v, j = len(chars) - 1, n
    while back[v][j] is not None:
        kind, p, pj = back[v][j]
        s_i, o_i = where[v]
        if kind == "ins":
            ops.append(Op("ins", "", hyp[pj], s_i if chars[v] is not None else -1, o_i))
        elif kind in ("match", "sub"):
            ops.append(Op(kind, chars[v], hyp[pj], s_i, o_i))
        elif kind == "del":
            ops.append(Op("del", chars[v], "", s_i, o_i))
        v, j = p, pj
    ops.reverse()
    return ops


def _path_options(slots: Sequence[Slot], ops: Sequence[Op]) -> dict[int, int]:
    """Option each slot went through (slots with no char op took an empty option)."""
    taken = {op.slot: op.option for op in ops if op.slot >= 0 and op.op != "ins"}
    for s_i, slot in enumerate(slots):
        if s_i not in taken:
            taken[s_i] = slot.options.index("") if "" in slot.options else 0
    return taken


def score_segment(
    marked: str | Sequence[Slot],
    hyp: str,
    to_traditional: Callable[[str], str] | None = None,
) -> SegmentScore:
    slots = parse_marked(marked, to_traditional) if isinstance(marked, str) else list(marked)
    h = norm(hyp, to_traditional)
    ops = align_marked(slots, h)
    required = sum(len(s.options[0]) for s in slots if s.kind != "optional")
    verbatim = sum(len(s.options[0]) for s in slots)
    sc = SegmentScore(required_chars=required, verbatim_chars=verbatim, ops=ops)

    taken = _path_options(slots, ops)
    for s_i, slot in enumerate(slots):
        o_i = taken[s_i]
        if slot.kind == "optional":
            tag = f"optional_{'kept' if o_i == 0 else 'dropped'}:{slot.optional_kind}"
            sc.preferences[tag] += 1
            sc.preference_chars[tag] += len(slot.options[0])
        elif slot.kind == "alt" and o_i != 0:
            sc.preferences["alt_variant"] += 1
        elif slot.kind == "uncertain":
            sc.preferences["uncertain_matched"] += 1

    hyp_pos = 0
    run: list[int] = []  # hyp positions of the current insertion run
    for op in ops + [Op("match", "", "", -1)]:  # sentinel flushes the last run
        if op.op == "ins":
            run.append(hyp_pos)
            hyp_pos += 1
            continue
        if run:
            _classify_insertions(sc, h, run)
            run = []
        slot = slots[op.slot] if op.slot >= 0 else None
        in_optional = slot is not None and slot.kind == "optional"
        if op.op == "sub":
            if in_optional and op.hyp in _SOFT and op.ref in _SOFT:
                sc.preferences["filler_variant"] += 1
            else:
                sc.errors["substitution"] += 1
        elif op.op == "del":
            if in_optional:
                sc.preferences["optional_partial"] += 1
            else:
                sc.errors["deletion"] += 1
        if op.op in ("match", "sub"):
            hyp_pos += 1
    return sc


def _classify_insertions(sc: SegmentScore, hyp: str, positions: list[int]) -> None:
    """Fillers/particles are preferences; the rest is a repeat if it copies adjacent text."""
    rest = []
    for p in positions:
        if hyp[p] in _SOFT:
            sc.preferences["filler_inserted"] += 1
            sc.preference_chars["filler_inserted"] += 1
        else:
            rest.append(p)
    if not rest:
        return
    text = "".join(hyp[p] for p in rest)
    k = len(text)
    # neighbours with fillers skipped, so 我呃我 still reads as a repeat of 我
    before = "".join(c for c in hyp[: rest[0]] if c not in _SOFT)[-k:]
    after = "".join(c for c in hyp[rest[-1] + 1 :] if c not in _SOFT)[:k]
    is_repeat = k <= 8 and text in (before, after)
    if is_repeat:
        sc.preferences["repeat_inserted"] += 1
        sc.preference_chars["repeat_inserted"] += k
    else:
        sc.errors["insertion"] += k


@dataclass
class Totals:
    errors: int = 0
    required: int = 0
    verbatim_edits: int = 0
    verbatim_chars: int = 0
    input_ready_edits: int = 0
    error_types: Counter = field(default_factory=Counter)
    preferences: Counter = field(default_factory=Counter)

    def add(self, s: SegmentScore) -> None:
        self.errors += s.error_count
        self.required += s.required_chars
        self.verbatim_edits += s.verbatim_edits
        self.verbatim_chars += s.verbatim_chars
        self.input_ready_edits += s.input_ready_edits
        self.error_types.update(s.errors)
        self.preferences.update(s.preferences)

    @property
    def error_rate(self) -> float:
        return self.errors / self.required if self.required else 0.0

    @property
    def verbatim_rate(self) -> float:
        return self.verbatim_edits / self.verbatim_chars if self.verbatim_chars else 0.0

    @property
    def input_ready_rate(self) -> float:
        return self.input_ready_edits / self.required if self.required else 0.0


def paired_bootstrap(
    a: Sequence[tuple[int, int]],
    b: Sequence[tuple[int, int]],
    blocks: Sequence[str] | None = None,
    n: int = 10_000,
    seed: int = 0,
    alpha: float = 0.05,
) -> dict:
    """CI of rate(b) − rate(a), rate = Σerrors / Σchars, resampling whole blocks.

    `a[i]`, `b[i]` are (errors, chars) of item i for the two systems; `blocks[i]` groups items
    that must be resampled together (e.g. the job id). Returns the observed difference, the
    percentile interval and the share of resamples where b is worse.
    """
    if len(a) != len(b):
        raise ValueError("a and b must score the same items")
    if not a:
        raise ValueError("no items")
    blocks = list(blocks) if blocks is not None else [str(i) for i in range(len(a))]
    groups: dict[str, list[int]] = {}
    for i, g in enumerate(blocks):
        groups.setdefault(g, []).append(i)
    keys = list(groups)

    def diff(idx: Iterable[int]) -> float:
        idx = list(idx)
        ca = sum(a[i][1] for i in idx)
        cb = sum(b[i][1] for i in idx)
        ra = sum(a[i][0] for i in idx) / ca if ca else 0.0
        rb = sum(b[i][0] for i in idx) / cb if cb else 0.0
        return rb - ra

    rng = random.Random(seed)
    samples = []
    for _ in range(n):
        pick = [rng.choice(keys) for _ in keys]
        samples.append(diff(i for g in pick for i in groups[g]))
    samples.sort()
    lo = samples[int(alpha / 2 * n)]
    hi = samples[min(n - 1, int((1 - alpha / 2) * n))]
    return {
        "diff": diff(range(len(a))),
        "low": lo,
        "high": hi,
        "p_b_worse": sum(s > 0 for s in samples) / n,
        "blocks": len(keys),
        "resamples": n,
    }
