"""Error-correlation source clustering and family mapping (roadmap H line).

Replaces raw identical-text rate (`consensus.families()`) with error-only
correlation: segments where both sources match the reference are excluded so two
accurate but independent models are not merged just for both being right.

Primary similarity between sources A and B:
- `identical_error_jaccard`: among segments where A != R or B != R, the fraction
  where BOTH A != R and B != R AND A == B (they made the same mistake).
- `distance = 1.0 - identical_error_jaccard` (bounded in [0, 1]), with bootstrap
  95% confidence intervals, plus `co_error_jaccard` and `error_kappa` for
  diagnostic comparison.

Reference R for a pair (A, B) is either an explicit `external_ref` key in each
segment or a leave-one-out strict plurality consensus among the remaining
sources (excluding A, B, and any caller-specified `exclude_from_ref`).
"""

from __future__ import annotations

import itertools
import random
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

Normalizer = Callable[[str | None], str]


@dataclass(frozen=True)
class PairCorrelation:
    """Pairwise error-correlation statistics between two sources."""

    a: str
    b: str
    n_common: int
    n_active: int
    n_both_wrong: int
    n_same_error: int
    identical_error_jaccard: float
    co_error_jaccard: float
    error_kappa: float
    distance: float
    distance_ci_low: float
    distance_ci_high: float


@dataclass(frozen=True)
class ClusterMerge:
    """One UPGMA merge step."""

    left: tuple[str, ...]
    right: tuple[str, ...]
    height: float
    merged: tuple[str, ...]


def _leave_one_out_ref(
    seg: Mapping[str, str | None],
    candidates: Sequence[str],
    normalizer: Normalizer,
) -> str | None:
    texts = [normalizer(seg[k]) for k in candidates if seg.get(k) is not None]
    if not texts:
        return None
    if len(texts) == 1:
        return texts[0]
    counts = Counter(texts).most_common(2)
    if len(counts) >= 2 and counts[0][1] == counts[1][1]:
        return None
    return counts[0][0]


def _pair_metrics_from_flags(
    flags: list[tuple[bool, bool, bool]],
) -> tuple[int, int, int, float, float, float]:
    """Compute (n_active, n_both_wrong, n_same_error, id_jacc, co_jacc, kappa)."""
    n = len(flags)
    if n == 0:
        return 0, 0, 0, 0.0, 0.0, 0.0
    n11 = sum(1 for ea, eb, _ in flags if ea and eb)
    n10 = sum(1 for ea, eb, _ in flags if ea and not eb)
    n01 = sum(1 for ea, eb, _ in flags if not ea and eb)
    n00 = n - n11 - n10 - n01
    n_same = sum(1 for _, _, same in flags if same)
    n_active = n11 + n10 + n01
    id_jacc = n_same / n_active if n_active else 0.0
    co_jacc = n11 / n_active if n_active else 0.0

    pa = (n11 + n10) / n
    pb = (n11 + n01) / n
    p_obs = (n11 + n00) / n
    p_exp = pa * pb + (1.0 - pa) * (1.0 - pb)
    kappa = (p_obs - p_exp) / (1.0 - p_exp) if p_exp < 1.0 else 0.0
    return n_active, n11, n_same, id_jacc, co_jacc, kappa


def pairwise_error_correlation(
    segments: Iterable[Mapping[str, str | None]],
    sources: Sequence[str],
    *,
    normalizer: Normalizer,
    external_ref: str | None = None,
    ref_pool: Sequence[str] | None = None,
    n_bootstrap: int = 500,
    seed: int = 20261205,
) -> dict[tuple[str, str], PairCorrelation]:
    """Compute pairwise error correlation and bootstrap CIs for all source pairs."""
    seg_list = list(segments)
    pool = list(ref_pool) if ref_pool is not None else list(sources)
    rng = random.Random(seed)
    results: dict[tuple[str, str], PairCorrelation] = {}

    for a, b in itertools.combinations(sources, 2):
        flags: list[tuple[bool, bool, bool]] = []
        ref_candidates = [k for k in pool if k not in (a, b)]
        for seg in seg_list:
            va, vb = seg.get(a), seg.get(b)
            if va is None or vb is None:
                continue
            if external_ref is not None:
                raw_ref = seg.get(external_ref)
                if raw_ref is None:
                    continue
                nr = normalizer(raw_ref)
            else:
                nr = _leave_one_out_ref(seg, ref_candidates, normalizer)
                if nr is None:
                    continue
            na, nb = normalizer(va), normalizer(vb)
            ea = na != nr
            eb = nb != nr
            same_err = ea and eb and (na == nb)
            flags.append((ea, eb, same_err))

        n_common = len(flags)
        n_active, n11, n_same, id_jacc, co_jacc, kappa = _pair_metrics_from_flags(flags)
        dist = 1.0 - id_jacc

        if n_common > 0 and n_bootstrap > 0:
            boot_dists: list[float] = []
            for _ in range(n_bootstrap):
                sample = [flags[rng.randrange(n_common)] for _ in range(n_common)]
                _, _, _, b_id_jacc, _, _ = _pair_metrics_from_flags(sample)
                boot_dists.append(1.0 - b_id_jacc)
            boot_dists.sort()
            lo_idx = max(0, int(0.025 * len(boot_dists)))
            hi_idx = min(len(boot_dists) - 1, int(0.975 * len(boot_dists)))
            ci_lo, ci_hi = boot_dists[lo_idx], boot_dists[hi_idx]
        else:
            ci_lo, ci_hi = dist, dist

        key = (min(a, b), max(a, b))
        results[key] = PairCorrelation(
            a=key[0],
            b=key[1],
            n_common=n_common,
            n_active=n_active,
            n_both_wrong=n11,
            n_same_error=n_same,
            identical_error_jaccard=id_jacc,
            co_error_jaccard=co_jacc,
            error_kappa=kappa,
            distance=dist,
            distance_ci_low=ci_lo,
            distance_ci_high=ci_hi,
        )
    return results


def agglomerative_cluster(
    names: Sequence[str],
    correlations: Mapping[tuple[str, str], PairCorrelation] | Mapping[tuple[str, str], float],
) -> list[ClusterMerge]:
    """UPGMA (average-linkage) hierarchical clustering from pairwise distances."""
    if len(names) < 2:
        return []

    def pair_dist(u: str, v: str) -> float:
        key = (min(u, v), max(u, v))
        val = correlations.get(key)
        if val is None:
            return 1.0
        return val.distance if isinstance(val, PairCorrelation) else float(val)

    clusters: list[tuple[str, ...]] = [(name,) for name in names]
    merges: list[ClusterMerge] = []

    while len(clusters) > 1:
        best_pair: tuple[int, int] | None = None
        best_height = float("inf")
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                c1, c2 = clusters[i], clusters[j]
                avg = sum(pair_dist(u, v) for u in c1 for v in c2) / (len(c1) * len(c2))
                if avg < best_height:
                    best_height = avg
                    best_pair = (i, j)
        assert best_pair is not None
        i, j = best_pair
        left, right = clusters[i], clusters[j]
        merged = tuple(sorted(left + right))
        merges.append(ClusterMerge(left=left, right=right, height=best_height, merged=merged))
        clusters = [c for idx, c in enumerate(clusters) if idx not in (i, j)] + [merged]

    return merges


def cut_families(
    names: Sequence[str],
    merges: Sequence[ClusterMerge],
    threshold: float,
) -> dict[str, str]:
    """Assign family IDs by cutting the cluster tree at `threshold`."""
    parent = {name: name for name in names}

    def find(x: str) -> str:
        while parent[x] != x:
            x = parent[x]
        return x

    for step in merges:
        if step.height <= threshold:
            root = find(step.merged[0])
            for m in step.merged[1:]:
                parent[find(m)] = root
    return {name: find(name) for name in names}


def format_dendrogram(merges: Sequence[ClusterMerge]) -> str:
    """Format UPGMA merge steps as a readable text tree."""
    if not merges:
        return "(no merges)"
    lines = ["階層式分群樹（UPGMA，距離 = 1 - identical_error_jaccard）："]
    for idx, step in enumerate(merges, 1):
        lines.append(
            f"  step {idx}: [{' + '.join(step.left)}] ── [{' + '.join(step.right)}]  "
            f"(height={step.height:.3f})"
        )
    return "\n".join(lines)
