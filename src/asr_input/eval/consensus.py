"""Agreement between any number of transcripts of one audio (2026-10-20).

docs/nightly/2026-10-20_正規化/plan.md item 4. The input is always a dict source name → text
(None when that source has no result), so a new listener is one more key and no rule changes.
Every text goes through the same normalisation `f` (for example `normalize.normalize` with s2t);
nothing here depends on which model wrote a text.

- `distance`: character edits after `f`, over the longer text (0 when both are empty)
- `agreement`: distances of every pair, the listeners that agree with the reference
  (faster-whisper in practice), and the largest group of listeners that agree with one another
- `tier`: the tiers of docs/error-labels-plan.md 9.2 written for N listeners. With the two
  listeners of 9.2 (Qwen first, AssemblyAI second) and the 9.2 normalisations it gives the frozen
  tiers back (checked in `experiments/normalize_eval.py tiers`)
- `families`: which listeners count as one vote in `tier`, worked out from the transcripts
  themselves (fill-time item 14), so a new listener needs no hand-written family
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Mapping, Sequence

from asr_input.eval.metrics import error_rate

THRESHOLDS = (0.4, 0.5, 0.6)
Normalise = Callable[[str], str]


def distance(a: str | None, b: str | None, f: Normalise) -> float:
    a, b = f(a or ""), f(b or "")
    if not a and not b:
        return 0.0
    return error_rate(a, b).errors / max(len(a), len(b))


def _largest_group(names: list[str], d: dict[frozenset, float], threshold: float) -> list[str]:
    """Largest set of names whose every pair is below threshold (names are few, so brute force)."""
    for size in range(len(names), 1, -1):
        for group in itertools.combinations(names, size):
            if all(d[frozenset(p)] < threshold for p in itertools.combinations(group, 2)):
                return list(group)
    return names[:1]


def agreement(
    texts: Mapping[str, str | None], reference: str, f: Normalise, threshold: float = 0.5
) -> dict:
    """Pair distances and agreement counts at `threshold`.

    support: listeners within `threshold` of the reference. best_group: the largest group of
    listeners that agree with one another among those that disagree with the reference.
    """
    heard = {k: v for k, v in texts.items() if v is not None}
    d = {
        frozenset(p): distance(heard[p[0]], heard[p[1]], f)
        for p in itertools.combinations(heard, 2)
    }
    listeners = [k for k in heard if k != reference]
    if reference not in heard:
        return {"pairs": d, "support": [], "against": listeners, "best_group": []}
    support = [k for k in listeners if d[frozenset((reference, k))] < threshold]
    against = [k for k in listeners if k not in support]
    return {
        "pairs": d,
        "support": support,
        "against": against,
        "best_group": _largest_group(against, d, threshold) if against else [],
    }


def families(
    segments: Iterable[Mapping[str, str | None]],
    listeners: Sequence[str],
    baseline: tuple[str, str],
    ratio: float = 0.8,
) -> dict[str, str]:
    """Listener → family, for `tier(families=...)`.

    Over the segments where every listener and both baseline sources have a text, two listeners
    are one family when their raw texts (stripped) are identical at least `ratio` times as often
    as the two baseline sources' are; families are joined transitively. The baseline is a pair
    known to share a model (faster-whisper and its rerun in practice), so "as often as the same
    model run twice" is the yardstick, and it moves with the data instead of a fixed rate.
    docs/error-labels-plan.md 9.8: with Qwen, AssemblyAI and fish-audio at 0.8 this joins Qwen and
    fish-audio, which then count as one vote.
    """
    names = (*listeners, *baseline)
    rows = [s for s in segments if all(s.get(k) is not None for k in names)]

    def same(a: str, b: str) -> int:
        return sum(s[a].strip() == s[b].strip() for s in rows)

    base = same(*baseline)
    parent = {k: k for k in listeners}

    def find(k: str) -> str:
        while parent[k] != k:
            k = parent[k]
        return k

    for a, b in itertools.combinations(listeners, 2):
        if base and same(a, b) >= ratio * base:
            parent[find(b)] = find(a)
    return {k: find(k) for k in listeners}


def _label(distances: list[float], threshold: float) -> str:
    if all(x >= threshold for x in distances):
        return "error"
    if all(x < threshold for x in distances):
        return "clean"
    return "one"


def tier(
    reference: str | None,
    listeners: Mapping[str, str | None],
    f: Normalise,
    loose: Normalise | None = None,
    thresholds: tuple[float, ...] = THRESHOLDS,
    required: str | None = None,
    families: Mapping[str, str] | None = None,
    empty: str | None = None,
) -> str:
    """Tier of one segment (9.2): none, boundary_error, boundary_other, spelling, split, strong,
    clean or one.

    error at a threshold: every listener is at or over it; clean: every listener is under it.
    boundary: the label changes between the thresholds. spelling: error, but not with `loose`.
    split: an error where no two listeners agree with each other; strong: two or more do.
    required: a listener without whose text the tier is none (9.2 needs the first listener).
    families: listener → family; listeners of one family are one vote, so strong needs agreeing
    listeners from two families (a listener missing from the mapping is its own family).
    empty: tier for an error where every listener is empty after `f` (they heard only fillers),
    which otherwise counts as the listeners agreeing.
    Both are off by default and then the 9.2 tiers come back unchanged.
    """
    heard = {k: v for k, v in listeners.items() if v is not None}
    if not heard or (required is not None and required not in heard):
        return "none"
    mid = thresholds[len(thresholds) // 2]
    d = [distance(reference, v, f) for v in heard.values()]
    labels = {th: _label(d, th) for th in thresholds}
    base = labels[mid]
    if len(set(labels.values())) > 1:
        return "boundary_error" if base == "error" else "boundary_other"
    if base != "error":
        return base
    if (
        loose is not None
        and _label([distance(reference, v, loose) for v in heard.values()], mid) != "error"
    ):
        return "spelling"
    if empty is not None and not any(f(v) for v in heard.values()):
        return empty
    if len(heard) == 1:
        return "split"
    names = list(heard)
    pd = {
        frozenset(p): distance(heard[p[0]], heard[p[1]], f)
        for p in itertools.combinations(names, 2)
    }
    if families is not None:
        fam = {k: families.get(k, k) for k in names}
        # largest group that agrees, counted in families: drop same-family pairs from the search
        pd = {p: (x if len({fam[k] for k in p}) == 2 else float("inf")) for p, x in pd.items()}
    return "strong" if len(_largest_group(names, pd, mid)) >= 2 else "split"
