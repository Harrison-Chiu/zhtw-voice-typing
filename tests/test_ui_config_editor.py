"""Tests for comment-preserving safe config.yaml editor."""

from __future__ import annotations

import yaml

from asr_input.ui.config_editor import read_settings_view, update_config_yaml


def test_config_editor_updates_existing_and_appends_ui_preserving_comments(tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "# 主設定註解\n"
        "processing:\n"
        "  opencc_config: s2t  # 字形轉換\n"
        "  drop_hesitations: false\n"
        "\n"
        "hotkey:\n"
        '  combination: "ctrl+shift+space"  # 熱鍵\n',
        encoding="utf-8",
    )

    res = update_config_yaml(
        cfg_path,
        {
            "processing.drop_hesitations": True,
            "hotkey.cancel_combination": "ctrl+shift+backspace",
            "ui.overlay.enabled": True,
            "ui.overlay.opacity": 0.9,
        },
    )

    assert set(res["updated_keys"]) == {
        "processing.drop_hesitations",
        "hotkey.cancel_combination",
        "ui.overlay.enabled",
        "ui.overlay.opacity",
    }
    text = cfg_path.read_text(encoding="utf-8")
    assert "# 主設定註解" in text
    assert "# 字形轉換" in text
    assert "# 熱鍵" in text
    assert (tmp_path / "config.yaml.bak").exists()

    parsed = yaml.safe_load(text)
    assert parsed["processing"]["drop_hesitations"] is True
    assert parsed["processing"]["opencc_config"] == "s2t"
    assert parsed["hotkey"]["cancel_combination"] == "ctrl+shift+backspace"
    assert parsed["ui"]["overlay"]["enabled"] is True
    assert parsed["ui"]["overlay"]["opacity"] == 0.9

    view = read_settings_view(cfg_path)
    items = {item["key"]: item for item in view["items"]}
    assert items["processing.drop_hesitations"]["value"] is True
    assert items["ui.overlay.opacity"]["value"] == 0.9


def test_config_editor_rejects_unknown_keys_and_out_of_range_values(tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("processing:\n  opencc_config: s2t\n", encoding="utf-8")

    try:
        update_config_yaml(cfg_path, {"asr.secret": "bad"})
        raise AssertionError("Expected KeyError")
    except KeyError:
        pass

    try:
        update_config_yaml(cfg_path, {"ui.overlay.opacity": 2.5})
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass

    try:
        update_config_yaml(cfg_path, {"ui.overlay.theme": "neon"})
        raise AssertionError("Expected ValueError")
    except ValueError:
        pass


def test_config_editor_updates_overlay_appearance_fields(tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text("ui:\n  overlay:\n    enabled: true\n", encoding="utf-8")

    default_items = {item["key"]: item for item in read_settings_view(cfg_path)["items"]}
    assert default_items["ui.overlay.theme"]["value"] == "smoke"
    assert default_items["ui.overlay.style"]["value"] == "pill"
    assert default_items["ui.overlay.show_subtitle"]["value"] is True
    assert default_items["ui.overlay.hover_ghost_subtitle"]["value"] is True

    res = update_config_yaml(
        cfg_path,
        {
            "ui.overlay.theme": "glass",
            "ui.overlay.style": "pill",
            "ui.overlay.subtitle_opacity": 0.55,
            "ui.overlay.show_subtitle": False,
            "ui.overlay.hover_ghost_subtitle": False,
            "ui.overlay.click_through_subtitle": False,
        },
    )
    assert set(res["updated_keys"]) == {
        "ui.overlay.theme",
        "ui.overlay.style",
        "ui.overlay.subtitle_opacity",
        "ui.overlay.show_subtitle",
        "ui.overlay.hover_ghost_subtitle",
        "ui.overlay.click_through_subtitle",
    }
    view = read_settings_view(cfg_path)
    items = {item["key"]: item for item in view["items"]}
    assert items["ui.overlay.theme"]["value"] == "glass"
    assert items["ui.overlay.style"]["value"] == "pill"
    assert items["ui.overlay.subtitle_opacity"]["value"] == 0.55
    assert items["ui.overlay.show_subtitle"]["value"] is False
    assert items["ui.overlay.hover_ghost_subtitle"]["value"] is False
    assert items["ui.overlay.click_through_subtitle"]["value"] is False
