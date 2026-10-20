"""Tests for the harmless-difference classes of eval/harmless.py."""

from asr_input.eval.harmless import edits, harmful_dist


def classes(a: str, b: str, pinyin=None) -> list[str]:
    return [c for c, _x, _y in edits(a, b, pinyin)]


def test_harmless_classes():
    assert set(classes("他在這裏", "她在這裡")) == {"variant"}
    assert classes("等了3天", "等了三天") == ["numeral"]
    assert classes("嗯我覺得", "我覺得") == ["filler"]
    assert classes("我我覺得", "我覺得") == ["repeat"]


def test_other_edits_stay_harmful():
    assert classes("今天很好", "今天很壞") == ["other-replace"]
    assert harmful_dist("今天很好", "今天很壞") == 0.25
    assert harmful_dist("嗯我說她等了3天", "我說他等了三天") == 0.0


def test_sound_classes_need_a_pinyin_function():
    fake = {"事": ["shi"], "是": ["shi"], "四": ["si"]}

    def pinyin(s):
        return [p for ch in s for p in fake.get(ch, ["?"])]

    assert classes("這事", "這是") == ["other-replace"]
    assert classes("這事", "這是", pinyin) == ["homophone"]
    assert classes("這事", "這四", pinyin) == ["near-sound"]
