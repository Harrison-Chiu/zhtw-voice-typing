import pytest

from asr_input.streaming import join_segments


@pytest.mark.parametrize(
    ("segments", "expected"),
    [
        (["我想說……", "明天再去。"], "我想說，明天再去。"),
        (["我想說…", "明天再去"], "我想說，明天再去"),
        (["我想說...", "明天"], "我想說，明天"),
        (["然後……。", "好"], "然後，好"),
        (["先這樣。", "再說……"], "先這樣。再說……"),  # last segment keeps its ellipsis
        (["這個……那個", "好"], "這個……那個好"),  # only a trailing ellipsis changes
        (["好……", "", "走"], "好，走"),  # empty (dropped) segments do not count as a junction
        (["只有一段……"], "只有一段……"),
    ],
)
def test_trailing_ellipsis_becomes_comma_at_junctions(segments, expected):
    assert join_segments(segments) == expected
