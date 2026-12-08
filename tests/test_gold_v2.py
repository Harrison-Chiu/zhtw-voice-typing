"""gold v2 scoring (src/asr_input/eval/gold_v2.py)."""

import pytest

from asr_input.eval.gold_v2 import (
    Totals,
    paired_bootstrap,
    parse_marked,
    score_segment,
)


def test_parse_kinds():
    slots = parse_marked("(呃)你有(你有)寫{提案|題案}?(就是)看{要|}")
    kinds = [(s.kind, s.optional_kind) for s in slots]
    assert kinds[0] == ("optional", "filler")
    assert ("optional", "repeat") in kinds
    assert ("uncertain", "") in kinds
    assert ("optional", "discourse") in kinds
    assert slots[-1].options == ("要", "")


def test_parse_rejects_unbalanced():
    with pytest.raises(ValueError):
        parse_marked("我(呃")
    with pytest.raises(ValueError):
        parse_marked("我{只有一個}")


def test_exact_and_punctuation_ignored():
    sc = score_segment("你好，世界。", "你好 世界!")
    assert sc.error_count == 0
    assert sc.required_chars == 4


def test_optional_free_both_ways():
    kept = score_segment("(呃)我們(我們)去", "呃我們我們去")
    dropped = score_segment("(呃)我們(我們)去", "我們去")
    assert kept.error_count == dropped.error_count == 0
    assert kept.preferences["optional_kept:filler"] == 1
    assert dropped.preferences["optional_dropped:repeat"] == 1
    # verbatim wants the optional text, input_ready wants it gone
    assert kept.verbatim_edits == 0 and kept.input_ready_edits == 3
    assert dropped.verbatim_edits == 3 and dropped.input_ready_edits == 0


def test_alternatives_and_uncertain():
    sc = score_segment("{應該要|應該}去{或者說|或者是}?", "應該去或者是")
    assert sc.error_count == 0
    assert sc.preferences["alt_variant"] == 1
    assert sc.preferences["uncertain_matched"] == 1
    # spelling folds make these identical before alignment, so no variant is counted
    folded = score_segment("{台|臺}北{三|3}號", "臺北三號")
    assert folded.error_count == 0 and folded.preferences["alt_variant"] == 0


def test_homophone_is_error():
    sc = score_segment("寫提案的經驗", "寫題案的經驗")
    assert sc.errors["substitution"] == 1
    assert sc.error_count == 1


def test_inserted_filler_and_repeat_are_preferences():
    sc = score_segment("我應該去", "我呃我應該去吧")
    assert sc.error_count == 0
    assert sc.preferences["filler_inserted"] == 2  # 呃 and the particle 吧
    assert sc.preferences["repeat_inserted"] == 1


def test_real_insertion_and_deletion():
    sc = score_segment("主要是參數的工具", "主要是手動參數工具")
    assert sc.errors["insertion"] == 2
    assert sc.errors["deletion"] == 1


def test_simplified_hyp_folded_with_converter():
    to_trad = {"这": "這", "个": "個"}
    sc = score_segment("這個", "这个", lambda t: "".join(to_trad.get(c, c) for c in t))
    assert sc.error_count == 0


def test_totals_rates():
    t = Totals()
    t.add(score_segment("寫提案", "寫題案"))
    t.add(score_segment("好的", "好的"))
    assert t.errors == 1 and t.required == 5
    assert t.error_rate == pytest.approx(0.2)


def test_bootstrap_identical_systems_zero():
    a = [(1, 10), (0, 8), (2, 12)]
    r = paired_bootstrap(a, a, n=500, seed=1)
    assert r["diff"] == 0 and r["low"] == 0 and r["high"] == 0


def test_bootstrap_detects_clear_gap_and_blocks():
    a = [(0, 10)] * 20
    b = [(3, 10)] * 20
    r = paired_bootstrap(a, b, blocks=[str(i // 2) for i in range(20)], n=500, seed=2)
    assert r["low"] > 0 and r["p_b_worse"] == 1.0 and r["blocks"] == 10
    with pytest.raises(ValueError):
        paired_bootstrap(a, b[:3])
