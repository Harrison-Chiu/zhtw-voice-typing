"""Tests for the text diagnostics of eval/diagnose.py."""

from asr_input.eval.diagnose import (
    canon,
    is_interjection,
    pair_tags,
    position,
    scripts,
    segment_tags,
)


def test_scripts():
    assert scripts("好 okay") == {"han", "latin"}
    assert scripts("サル") == {"kana"}
    assert scripts("เรียง") == {"other"}
    assert scripts("123，。") == set()


def test_canon_folds_taiwan_glyphs():
    assert canon("因爲，這裏") == canon("因為這裡")


def test_interjections_in_several_scripts():
    assert is_interjection("嗯嗯嗯")
    assert is_interjection("Mm-hmm")
    assert is_interjection("Um")
    assert is_interjection("喂喂")
    assert not is_interjection("答案")
    assert not is_interjection("Okay")
    assert not is_interjection("")


def test_pair_tags():
    p = pair_tags("因為他說", "因爲她說")
    assert p["same"] is False and p["harmless"] and p["harmful"] == 0
    g = pair_tags("因為", "因爲")
    assert g["same"] and g["glyph"]
    s = pair_tags("好", "Okay")
    assert s["script"] and s["position"] == "whole"
    assert pair_tags("好", None)["empty"]


def test_long_repeat_is_a_loop_not_a_stutter():
    assert pair_tags("謝謝", "謝")["harmless"]
    loop = pair_tags("嗯" + "nd" * 30, "嗯")
    assert not loop["harmless"] and loop["harmful"] > 0.9


def test_numeral_edit_must_differ_only_in_numerals():
    assert pair_tags("等了3天", "等了三天")["harmless"]
    assert not pair_tags("巴丹空1票簡", "嗯")["harmless"]


def test_position():
    assert position("然後我們走", "對啊然後我們走") == "head"
    assert position("我們走路", "我們走") == "tail"
    assert position("今天很好的天", "今天很壞的天") == "middle"
    assert position("一二三四五六七", "甲二三乙五六丙") == "several"
    assert position("我們", "我們") is None


def test_segment_tags_agreement():
    t = segment_tags("答案", {"q": "誒", "a": "Um", "f": "嗯"}, 0.6)
    assert t["short"] and t["listeners_interjection"] and not t["all_interjection"]
    assert t["fw_support"] == 0

    t = segment_tags("重振力", {"q": "仲整裂", "a": "總整理", "f": "仲整裂"}, 1.2)
    assert t["fw_support"] == 0 and t["best_answer"] == 2

    t = segment_tags("哼哼哼", {"q": "嗯嗯嗯", "a": "Mm-hmm", "f": None}, 0.8)
    assert t["all_interjection"] and t["listeners"] == 2

    t = segment_tags("答案", {"q": None}, 0.6)
    assert t["listeners"] == 0 and not t["listeners_interjection"]


def test_particles_and_de_are_writing_only():
    assert pair_tags("可以嗎", "可以嘛")["harmless"]
    assert pair_tags("好了啦", "好了")["harmless"]
    assert pair_tags("跑得快", "跑的快")["harmless"]
    assert not pair_tags("我們走", "他們走")["harmless"]
    from asr_input.eval.harmless import HARMLESS

    assert not pair_tags("可以嗎", "可以嘛", skip=HARMLESS)["harmless"]


def test_interjections_in_two_scripts_are_writing_only():
    assert pair_tags("Uh.", "呃……")["harmless"]
    assert not pair_tags("嗯", "解決")["harmless"]
