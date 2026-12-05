"""Tests for correction extraction, risk assessment, and tw_dict.yaml editing."""

from __future__ import annotations

from asr_input.ui.corrections import (
    add_tw_dict_rule,
    assess_term_risk,
    extract_correction_spans,
    load_tw_dict,
    remove_tw_dict_rule,
)


def test_extract_correction_spans_distinguishes_term_and_punctuation():
    spans = extract_correction_spans(
        "今天要檢查代辦事項,還有音訊",
        "今天要檢查待辦事項，還有音訊",
    )
    assert [(s.original_text, s.replacement_text, s.kind) for s in spans] == [
        ("代", "待", "term"),
        (",", "，", "punctuation"),
    ]
    assert "待辦事項" in spans[0].context_text


def test_assess_term_risk_flags_short_cjk_terms():
    assert assess_term_risk("代", "待")["level"] == "high"
    assert assess_term_risk("代辦", "待辦")["level"] == "medium"
    assert assess_term_risk("手動的表點", "手動的標點")["level"] == "low"


def test_tw_dict_round_trip_preserves_comments(tmp_path):
    dict_path = tmp_path / "tw_dict.yaml"
    dict_path.write_text(
        '# 台灣用語替換詞表\n"平臺": "平台"\n',
        encoding="utf-8",
    )

    assert add_tw_dict_rule(dict_path, "手動的表點", "手動的標點") is True
    assert add_tw_dict_rule(dict_path, "手動的表點", "手動的標點") is False

    rules = load_tw_dict(dict_path)
    assert [r["source"] for r in rules] == ["平臺", "手動的表點"]
    assert "# 台灣用語替換詞表" in dict_path.read_text(encoding="utf-8")

    assert remove_tw_dict_rule(dict_path, "手動的表點") is True
    assert [r["source"] for r in load_tw_dict(dict_path)] == ["平臺"]
