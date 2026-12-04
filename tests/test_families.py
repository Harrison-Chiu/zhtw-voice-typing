"""Tests for error-correlation source clustering (roadmap H line)."""

from __future__ import annotations

from asr_input.eval.consensus import families as legacy_families
from asr_input.eval.families import (
    agglomerative_cluster,
    cut_families,
    format_dendrogram,
    pairwise_error_correlation,
)


def _norm(text: str | None) -> str:
    return (text or "").strip()


def test_accurate_independent_models_are_not_merged() -> None:
    """Two accurate models making rare, independent errors stay far apart,
    whereas raw identical rate (`consensus.families`) merges them because both are right."""
    segs = []
    for i in range(40):
        # Twin pair (fw, fr) share occasional identical errors; q1, q2, aa are mostly right
        # and err independently on different segments.
        fw_txt = "錯字甲" if i in (0, 1, 2, 3) else f"句子{i}"
        fr_txt = "錯字甲" if i in (0, 1, 2, 3) else f"句子{i}"
        q1_txt = "錯字乙" if i in (4, 5) else f"句子{i}"
        q2_txt = "錯字丙" if i in (6, 7) else f"句子{i}"
        aa_txt = "錯字丁" if i in (8, 9) else f"句子{i}"
        segs.append({"fw": fw_txt, "fr": fr_txt, "q1": q1_txt, "q2": q2_txt, "aa": aa_txt})

    # Legacy raw-identical rate merges q1 and q2 because both match 36/40 times (>= 0.8 * 40/40)
    old_fams = legacy_families(segs, ("q1", "q2"), ("fw", "fr"))
    assert old_fams["q1"] == old_fams["q2"]

    # New error-only correlation excludes the segments where both are right, and using
    # ref_pool without duplicate rerun `fr` avoids twin-vote hijack on leave-one-out ref.
    corr = pairwise_error_correlation(
        segs,
        ("fw", "fr", "q1", "q2", "aa"),
        normalizer=_norm,
        ref_pool=("fw", "q1", "q2", "aa"),
        n_bootstrap=100,
    )
    assert corr[("q1", "q2")].identical_error_jaccard == 0.0
    assert corr[("q1", "q2")].distance == 1.0
    assert corr[("fr", "fw")].identical_error_jaccard == 1.0
    assert corr[("fr", "fw")].distance == 0.0


def test_same_family_shared_errors_cluster_together() -> None:
    segs = []
    for i in range(30):
        ref = f"原文{i}"
        # s1 and s2 share mistakes on i=0..5; s3 errs independently on i=6..10
        s1 = f"同錯{i}" if i < 6 else ref
        s2 = f"同錯{i}" if i < 6 else ref
        s3 = f"別錯{i}" if 6 <= i < 11 else ref
        segs.append({"ref": ref, "s1": s1, "s2": s2, "s3": s3})

    corr = pairwise_error_correlation(
        segs,
        ("s1", "s2", "s3"),
        normalizer=_norm,
        external_ref="ref",
        n_bootstrap=200,
        seed=42,
    )
    pair12 = corr[("s1", "s2")]
    pair13 = corr[("s1", "s3")]
    assert pair12.n_active == 6
    assert pair12.n_same_error == 6
    assert pair12.distance == 0.0
    assert pair13.distance == 1.0
    assert pair12.distance_ci_low <= pair12.distance <= pair12.distance_ci_high

    merges = agglomerative_cluster(("s1", "s2", "s3"), corr)
    assert len(merges) == 2
    assert merges[0].merged == ("s1", "s2")
    assert merges[0].height == 0.0
    assert merges[1].height == 1.0

    fams = cut_families(("s1", "s2", "s3"), merges, threshold=0.5)
    assert fams["s1"] == fams["s2"]
    assert fams["s3"] != fams["s1"]

    tree_txt = format_dendrogram(merges)
    assert "s1" in tree_txt and "s2" in tree_txt and "height=0.000" in tree_txt


def test_bootstrap_is_reproducible_with_seed() -> None:
    segs = [
        {"r": "A", "a": "B", "b": "B"},
        {"r": "A", "a": "C", "b": "A"},
        {"r": "A", "a": "A", "b": "D"},
        {"r": "A", "a": "B", "b": "B"},
    ]
    c1 = pairwise_error_correlation(
        segs, ("a", "b"), normalizer=_norm, external_ref="r", n_bootstrap=100, seed=7
    )
    c2 = pairwise_error_correlation(
        segs, ("a", "b"), normalizer=_norm, external_ref="r", n_bootstrap=100, seed=7
    )
    assert c1[("a", "b")] == c2[("a", "b")]
