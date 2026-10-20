"""Step-wise normalisation and N-source agreement (docs/nightly/2026-10-20_正規化/plan.md item 4).

The cases follow the synthetic pairs of `experiments/normalize_eval.py` (E1): writing changes must
come out equal, content changes must not.
"""

import opencc
import pytest

from asr_input.eval.consensus import agreement, distance, families, tier
from asr_input.eval.normalize import STEPS, cn_number, normalize

_s2t = opencc.OpenCC("s2t").convert


def n(text, **kw):
    return normalize(text, _s2t, **kw)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("我們先看這個", "呃我們先看這個"),  # filler
        ("然後 mm hmm 我們看", "然後我們看"),  # Latin filler
        ("我我我們先看", "我們先看"),  # stutter
        ("我呃我們先看", "我們先看"),  # filler inside a stutter
        ("我们先看这个", "我們先看這個"),  # simplified
        ("裏面", "裡面"),  # Taiwan glyph
        ("她說", "他說"),  # pronoun
        ("跑得很快", "跑的很快"),  # de
        ("可以嗎", "可以"),  # sentence particle
        ("有二十五個", "有25個"),  # numeral
        ("百分之三十", "30"),  # percent
        ("ＡＢＣ，ok！", "abc ok"),  # width, case, punctuation
    ],
)
def test_writing_differences_are_equal(a, b):
    assert n(a) == n(b)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("程式寫好了", "城市寫好了"),  # homophone stays a difference
        ("我們先看", "我們後看"),
        ("我們先看這個", "我們先看"),  # missing word
        ("先看我們", "我們先看"),  # word order
        ("有二十五個", "有26個"),  # different number
    ],
)
def test_content_differences_stay(a, b):
    assert n(a) != n(b)


def test_interjection_words_only_dropped_when_alone():
    assert n("喂") == ""
    assert n("哈哈") == ""
    assert n("喂你好") != n("你好")


def test_repeat_leaves_digits_and_latin():
    assert n("2000") == "2000"
    assert n("book") == "book"


@pytest.mark.parametrize(
    ("run", "value"),
    [
        ("二十五", "25"),
        ("十", "10"),
        ("一百零五", "105"),
        ("兩萬三千", "23000"),
        ("二零二六", "2026"),
    ],
)
def test_cn_number(run, value):
    assert cn_number(run) == value


def test_steps_switch_independently():
    assert normalize("可以嗎", steps=()) == "可以嗎"
    assert normalize("可以嗎", steps=("particle",)) == "可以"
    assert normalize("呃可以嗎", steps=("particle",)) == "呃可以"
    assert set(STEPS) >= {"filler", "particle"}


def test_unknown_step_raises():
    with pytest.raises(ValueError):
        normalize("x", steps=("nope",))


def test_distance_after_normalisation():
    assert distance("我们先看", "我們先看。", n) == 0.0
    assert distance("", None, n) == 0.0
    assert distance("我們", "", n) == 1.0


def test_agreement_takes_any_number_of_sources():
    texts = {
        "fw": "我們先看這個",
        "qw": "我们先看这个",
        "aa": "完全不一樣的話",
        "x4": "完全不一樣的話",
        "x5": None,
    }
    r = agreement(texts, "fw", n)
    assert r["support"] == ["qw"]
    assert sorted(r["against"]) == ["aa", "x4"]
    assert sorted(r["best_group"]) == ["aa", "x4"]


def test_tier_two_listeners_frozen_rule():
    ref = "今天天氣很好"
    assert tier(ref, {"qw": "今天天氣很好", "aa": "今天天氣很好"}, n) == "clean"
    assert tier(ref, {"qw": "今天天氣很好", "aa": "完全不同內容"}, n) == "one"
    assert tier(ref, {"qw": "明日下雨好冷", "aa": "明日下雨好冷"}, n) == "strong"
    assert tier(ref, {"qw": "明日下雨好冷", "aa": "我們去吃飯吧"}, n) == "split"
    assert tier(ref, {"qw": None, "aa": "今天天氣很好"}, n, required="qw") == "none"
    assert tier(ref, {"qw": None}, n) == "none"


def test_tier_fourth_source_needs_no_rule_change():
    ref = "今天天氣很好"
    listeners = {"qw": "明日下雨好冷", "aa": "我們去吃飯吧", "f3": "大家早安你好"}
    assert tier(ref, listeners, n) == "split"
    assert tier(ref, listeners | {"x4": "明日下雨好冷"}, n) == "strong"


def test_tier_same_family_is_one_vote():
    ref = "今天天氣很好"
    listeners = {"qw": "明日下雨好冷", "aa": "我們去吃飯吧", "f3": "明日下雨好冷"}
    assert tier(ref, listeners, n) == "strong"
    assert tier(ref, listeners, n, families={"qw": "q", "f3": "q"}) == "split"
    assert tier(ref, listeners | {"aa": "明日下雨好冷"}, n, families={"qw": "q", "f3": "q"}) == (
        "strong"
    )


def test_families_join_listeners_as_alike_as_one_model_run_twice():
    # fw and fr (the same model) agree on 3 of 4 segments; qw and f3 also on 3, aa with nobody
    segs = [
        {"fw": "甲", "fr": "甲", "qw": "甲", "f3": "甲", "aa": "乙"},
        {"fw": "丙", "fr": "丙", "qw": "丁", "f3": "丁", "aa": "戊"},
        {"fw": "己", "fr": "己", "qw": "庚", "f3": "庚 ", "aa": "辛"},
        {"fw": "壬", "fr": "癸", "qw": "子", "f3": "丑", "aa": "寅"},
        {"fw": "卯", "fr": "卯", "qw": None, "f3": "辰", "aa": "辰"},  # missing qw: not counted
    ]
    fam = families(segs, ("qw", "aa", "f3"), ("fw", "fr"))
    assert fam["qw"] == fam["f3"] != fam["aa"]
    assert len(set(families(segs, ("qw", "aa", "f3"), ("fw", "fr"), ratio=0.0).values())) == 1
    # a fourth listener is one more key, joined only if it is as alike
    segs4 = [s | {"x4": s["aa"]} for s in segs]
    fam4 = families(segs4, ("qw", "aa", "f3", "x4"), ("fw", "fr"))
    assert fam4["x4"] == fam4["aa"] != fam4["qw"]


def test_tier_empty_listeners_get_own_tier():
    listeners = {"qw": "嗯。", "aa": "呃，"}
    assert tier("答案", listeners, n) == "strong"
    assert tier("答案", listeners, n, empty="empty") == "empty"
    assert tier("答案", {"qw": "嗯。", "aa": "答案"}, n, empty="empty") != "empty"
