"""Production processing policy tests."""

from asr_input.main import build_pipeline


def make_config(*, localize: bool) -> dict:
    return {
        "processing": {
            "opencc_config": "s2t",
            "fix_misrecognitions": localize,
        },
        "output": {"method": "clipboard"},
    }


def test_default_policy_converts_script_without_rewriting_spoken_terms():
    pipeline = build_pipeline(make_config(localize=False), include_output=False)

    assert pipeline.run("设备接口支持串口") == "設備接口支持串口"


def test_misrecognition_fixes_apply_without_rewriting_synonyms():
    pipeline = build_pipeline(make_config(localize=True), include_output=False)

    # A known misrecognition is fixed; a regional synonym stays as spoken (D6).
    assert pipeline.run("算出來的外餐位置") == "算出來的外參位置"
    assert pipeline.run("默認插件") == "默認插件"


def test_old_switch_name_still_works_and_default_is_on():
    from asr_input.processing.pipeline import fix_misrecognitions_enabled

    assert fix_misrecognitions_enabled({}) is True
    assert fix_misrecognitions_enabled({"localize_tw_terms": False}) is False
    assert fix_misrecognitions_enabled({"fix_misrecognitions": False, "localize_tw_terms": True}) is False


def test_dictionary_never_breaks_common_words():
    """以有→已有 once turned 所以有 into 所已有 (2026-07-01 to 08-12, 23 segments)."""
    pipeline = build_pipeline(make_config(localize=True), include_output=False)
    for text in ("所以有可能", "可以有效", "轉入資料夾", "報表點選", "已有的資料"):
        assert pipeline.run(text) == text


def test_tw_dict_path_from_config_is_honoured(tmp_path, monkeypatch):
    """config 的 tw_dict_path 要真的被讀，否則它會退化成沒人用的死設定。"""
    import asr_input.config as config_mod

    custom = tmp_path / "custom_dict.yaml"
    custom.write_text("默認: 客製結果\n", encoding="utf-8")
    monkeypatch.setattr(config_mod, "PROJECT_ROOT", tmp_path)

    config = make_config(localize=True)
    config["processing"]["tw_dict_path"] = "custom_dict.yaml"
    pipeline = build_pipeline(config, include_output=False)

    assert pipeline.run("默認") == "客製結果"


def test_tw_dict_path_absent_falls_back_to_bundled_dict():
    config = make_config(localize=True)
    config["processing"].pop("tw_dict_path", None)
    pipeline = build_pipeline(config, include_output=False)

    assert pipeline.run("外餐") == "外參"


def test_s2t_glyphs_become_taiwan_standard_by_default():
    """s2t 寫成「剛纔」「因爲」「這裏」；預設改成教育部標準字，詞不變（D27）。"""
    pipeline = build_pipeline(make_config(localize=False), include_output=False)

    assert pipeline.run("刚才因为这里") == "剛才因為這裡"


def test_tw_glyphs_can_be_turned_off():
    config = make_config(localize=False)
    config["processing"]["tw_glyphs"] = False
    pipeline = build_pipeline(config, include_output=False)

    assert pipeline.run("因为") == "因爲"


def test_hesitations_kept_by_default():
    pipeline = build_pipeline(make_config(localize=False), include_output=False)

    assert pipeline.run("呃，我觉得嗯这个") == "呃，我覺得嗯這個"


def test_hesitations_dropped_when_enabled_and_punctuation_tidied():
    """只刪呃、嗯；留下的停頓標點不能變成「，好」「好，，那」。"""
    config = make_config(localize=False)
    config["processing"]["drop_hesitations"] = True
    pipeline = build_pipeline(config, include_output=False)

    assert pipeline.run("嗯，好。") == "好。"
    assert pipeline.run("好，嗯，那个") == "好，那個"
    assert pipeline.run("所以，呃。") == "所以。"
    assert pipeline.run("好。嗯，那个") == "好。那個"
    assert pipeline.run("对吗？嗯……然后") == "對嗎？然後"
    assert pipeline.run("我觉得呃这个") == "我覺得這個"
    assert pipeline.run("呃……我想") == "我想"
    assert pipeline.run("嗯嗯。") == ""
    assert pipeline.run("啊，对吧？") == "啊，對吧？"
