"""Tests for symmetric sequential diff and tiered difference classification."""

from __future__ import annotations

import pytest

from asr_input.eval.diff_compare import (
    ORTHOGRAPHY_TOLERATED,
    WITH_HOMOPHONE_TOLERATED,
    WITH_PARTICLE_TOLERATED,
    WITH_SOUND_TOLERATED,
    pair_diff_summary,
    sequential_diff,
    symmetric_compare,
)


def _fake_pinyin(text: str) -> list[str]:
    table = {
        "再": "zai",
        "在": "zai",
        "做": "zuo",
        "作": "zuo",
        "知": "zhi",
        "資": "zi",
        "道": "dao",
        "天": "tian",
        "氣": "qi",
        "今": "jin",
        "很": "hen",
        "好": "hao",
    }
    return [table.get(ch, ch) for ch in text]


def test_word_order_swap_is_not_tolerated() -> None:
    res = pair_diff_summary("今天天氣很好", "天氣今天很好", ignore=WITH_SOUND_TOLERATED)
    assert res.effective_chars > 0
    assert "order_or_content" in res.by_category
    assert res.by_category["order_or_content"] >= 2


def test_pair_diff_is_strictly_symmetric() -> None:
    pairs = [
        ("今天天氣很好", "天氣今天很好"),
        ("我們明天再出發", "我們明天在出發"),
        ("嗯對啊", "對嗎"),
        ("二十五個", "25個"),
        ("我我我想想", "我想想"),
    ]
    for a, b in pairs:
        ab = pair_diff_summary(a, b, pinyin=_fake_pinyin)
        ba = pair_diff_summary(b, a, pinyin=_fake_pinyin)
        assert ab.effective_chars == ba.effective_chars
        assert ab.ignored_chars == ba.ignored_chars
        assert ab.by_category == ba.by_category
        assert ab.effective_ratio == pytest.approx(ba.effective_ratio)


def test_orthography_and_filler_categories() -> None:
    assert pair_diff_summary("因為他在這裡", "因爲她在這裏").effective_chars == 0
    assert pair_diff_summary("跑得很快", "跑地很快").effective_chars == 0
    assert pair_diff_summary("二零二六年二十五個", "2026年25個").effective_chars == 0
    assert pair_diff_summary("呃，好，嗯", "好").effective_chars == 0
    assert pair_diff_summary("um好", "好").effective_chars == 0
    assert pair_diff_summary("我我想要", "我想要").effective_chars == 0


def test_particle_homophone_near_sound_toggles() -> None:
    # Particle: 嗎 vs 嘛
    assert pair_diff_summary("去嗎", "去嘛", ignore=ORTHOGRAPHY_TOLERATED).effective_chars == 1
    assert pair_diff_summary("去嗎", "去嘛", ignore=WITH_PARTICLE_TOLERATED).effective_chars == 0

    # Homophone: 再 vs 在
    d_no_homo = pair_diff_summary(
        "我們再見", "我們在見", ignore=WITH_PARTICLE_TOLERATED, pinyin=_fake_pinyin
    )
    d_with_homo = pair_diff_summary(
        "我們再見", "我們在見", ignore=WITH_HOMOPHONE_TOLERATED, pinyin=_fake_pinyin
    )
    assert d_no_homo.by_category == {"homophone": 1}
    assert d_no_homo.effective_chars == 1
    assert d_with_homo.effective_chars == 0

    # Near sound: 知 vs 資 (zh vs z)
    d_homo_only = pair_diff_summary(
        "知道", "資道", ignore=WITH_HOMOPHONE_TOLERATED, pinyin=_fake_pinyin
    )
    d_sound = pair_diff_summary("知道", "資道", ignore=WITH_SOUND_TOLERATED, pinyin=_fake_pinyin)
    assert d_homo_only.by_category == {"near_sound": 1}
    assert d_homo_only.effective_chars == 1
    assert d_sound.effective_chars == 0


def test_hallucination_loop_is_not_folded_into_stutter() -> None:
    loop_text = "這個" * 6
    spans = sequential_diff("這個", loop_text)
    assert any(sp.category == "loop_or_extra" for sp in spans)
    res = pair_diff_summary("這個", loop_text, ignore=WITH_SOUND_TOLERATED)
    assert res.effective_chars == 10
    assert "stutter_repeat" not in res.by_category


def test_numeral_does_not_misclassify_garbage_with_digits() -> None:
    garbage = "甲乙丙丁戊己庚辛1壬癸子丑寅卯"
    res = pair_diff_summary(garbage, "2", ignore=WITH_SOUND_TOLERATED)
    assert "numeral" not in res.by_category
    assert res.effective_chars == len(garbage)


def test_symmetric_compare_statuses() -> None:
    # Fewer than 2 active sources
    insuff = symmetric_compare({"fw": "測試", "qw": None})
    assert insuff.status == "insufficient_sources"

    # All agree within orthography tolerance
    agree = symmetric_compare({"fw": "因為他在這", "qw": "因爲她在這", "aa": "因為他在這"})
    assert agree.status == "all_agree"
    assert agree.max_effective_chars == 0

    # Single outlier can be any source, not just fw
    qw_out = symmetric_compare({"fw": "今天開會", "qw": "明天開會啊不對", "aa": "今天開會"})
    assert qw_out.status == "single_outlier"
    assert qw_out.outlier == "qw"
    assert qw_out.largest_group == ("aa", "fw")

    # Split groups (2 vs 2)
    split = symmetric_compare(
        {
            "fw": "我們明天去台北",
            "qw": "我們明天去台北",
            "aa": "我們後天去台中",
            "f3": "我們後天去台中",
        }
    )
    assert split.status == "split_groups"
    assert len(split.largest_group) == 2

    # All disagree
    disagree = symmetric_compare({"fw": "蘋果香蕉", "qw": "汽車飛機", "aa": "桌椅板凳"})
    assert disagree.status == "all_disagree"
    assert disagree.agreeing_families == 0


def test_symmetric_compare_tracks_family_diversity() -> None:
    fams = {"fw": "fw_fam", "qw": "qwen_fam", "f3": "qwen_fam"}
    res = symmetric_compare(
        {"fw": "今天吃飯", "qw": "明天睡覺", "f3": "明天睡覺"},
        families=fams,
    )
    assert res.status == "single_outlier"
    assert res.outlier == "fw"
    assert res.agreeing_families == 1


def test_unknown_category_raises() -> None:
    with pytest.raises(ValueError, match="unknown diff categories"):
        pair_diff_summary("a", "b", ignore={"not_a_category"})
