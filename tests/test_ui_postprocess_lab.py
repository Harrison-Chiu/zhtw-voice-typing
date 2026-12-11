"""Tests for pure-Python Post-Processing Lab."""

from __future__ import annotations

from asr_input.ui.postprocess_lab import run_postprocess_trace


def test_postprocess_lab_traces_each_stage_and_segment_join(tmp_path):
    dict_path = tmp_path / "tw_dict.yaml"
    dict_path.write_text('"代碼": "程式碼"\n', encoding="utf-8")

    trace = run_postprocess_trace(
        "这个代码裏有很多問題……\n呃,這是第二段",
        options={
            "punct_norm": True,
            "opencc_config": "s2t",
            "tw_glyphs": True,
            "drop_hesitations": True,
            "fix_misrecognitions": True,
            "junction_ellipsis_to_comma": True,
        },
        tw_dict_path=dict_path,
    )

    assert trace["segment_count"] == 2
    step_map = {s["name"]: s for s in trace["steps"]}
    assert step_map["punct_norm"]["changed"] is True
    assert step_map["opencc"]["changed"] is True
    assert "裡" in step_map["tw_glyphs"]["after"]
    assert step_map["drop_hesitations"]["changed"] is True
    assert "程式碼" in step_map["fix_misrecognitions"]["after"]
    assert trace["final"] == "這個程式碼裡有很多問題，這是第二段"
