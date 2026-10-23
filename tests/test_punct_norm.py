"""Tests for context-aware punctuation normalization."""

import pytest

from asr_input.processing.punct_norm import PunctuationNormalizer


@pytest.fixture
def normalizer() -> PunctuationNormalizer:
    return PunctuationNormalizer()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # CJK on the left → full-width
        ("你好,世界", "你好，世界"),
        ("結束了!", "結束了！"),
        ("真的嗎?", "真的嗎？"),
        ("重點:這個", "重點：這個"),
        ("第一;第二", "第一；第二"),
        # CJK only on the right (punctuation at start of CJK run) → full-width
        (",你好", "，你好"),
        # multiple punctuation marks in one CJK sentence
        ("他說,你好,再見!", "他說，你好，再見！"),
    ],
)
def test_cjk_adjacent_becomes_fullwidth(normalizer, text, expected):
    assert normalizer.process(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        # pure ASCII context → untouched
        "hello, world",
        "a:b;c",
        "Really?",
        "Stop!",
        "key: value, next",
        # numbers around punctuation are not CJK
        "1,000",
        "12:30",
    ],
)
def test_ascii_context_untouched(normalizer, text):
    assert normalizer.process(text) == text


def test_period_and_other_chars_not_in_map_pass_through(normalizer):
    # full-stop "." is intentionally NOT in the conversion map
    assert normalizer.process("好.的") == "好.的"


def test_mixed_cjk_and_ascii_boundary(normalizer):
    # comma sits between English and CJK — CJK on one side is enough
    assert normalizer.process("OK好,的") == "OK好，的"
    # comma between two ASCII tokens even if CJK elsewhere stays half-width
    assert normalizer.process("中文 a,b 結尾") == "中文 a,b 結尾"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # CJK adjacent → full-width ellipsis
        ("好...", "好…"),
        ("...世界", "…世界"),
        ("我想想...再說", "我想想…再說"),
        # 6 dots collapse to a single … (per spec)
        ("好......的", "好…的"),
        # ASCII context → untouched
        ("wait...", "wait..."),
        ("Hmm...", "Hmm..."),
        # only 2 dots: regex doesn't match, dots pass through unchanged
        ("好..的", "好..的"),
    ],
)
def test_ellipsis_conversion(normalizer, text, expected):
    assert normalizer.process(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("呃 我講一下", "呃，我講一下"),
        ("好 那就開始", "好，那就開始"),
        ("對 然後現在有", "對，然後現在有"),
        ("我覺得 這個方法還不錯 只是比較慢", "我覺得，這個方法還不錯，只是比較慢"),
        # 多個空格不轉（不是逗號替代）
        ("呃  我講一下", "呃  我講一下"),
        # ASCII 間空格不轉
        ("hello world", "hello world"),
        # CJK-ASCII 邊界不轉
        ("你好 world", "你好 world"),
        ("hello 世界", "hello 世界"),
    ],
)
def test_cjk_space_to_comma(normalizer, text, expected):
    assert normalizer.process(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # 密集段（平均每 <= 3 字一個空格）：其他空格刪掉
        ("將 重點 整理出來", "將重點整理出來"),
        ("你 目前 是 不 需要 去", "你目前是不需要去"),
        # 語助詞、句尾助詞之後留逗號
        ("嗯 沒關係 不用 你先", "嗯，沒關係不用你先"),
        ("要去睡了 對 差不多", "要去睡了，對，差不多"),
        # 連接詞前面、這一句已有 >= 3 字才留
        ("讓他 統一 並且 按照", "讓他統一，並且按照"),
        ("然後 如果 其他", "然後如果其他"),
    ],
)
def test_dense_cjk_spaces(normalizer, text, expected):
    assert normalizer.process(text) == expected


@pytest.mark.parametrize("text", ["", "你好", "hello", ","])
def test_edge_cases_no_crash(normalizer, text):
    # lone punctuation with no neighbours stays half-width; empty/plain text unchanged
    result = normalizer.process(text)
    if text == ",":
        assert result == ","
    else:
        assert result == text
