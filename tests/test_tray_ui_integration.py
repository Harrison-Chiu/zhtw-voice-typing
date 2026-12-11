"""Pure-Python integration tests for TrayApp UIEventBus, cancel, preview, and reload."""

from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace


def _ensure_stub_modules():
    """Allow importing `asr_input.tray` inside pure-Python sandbox without PIL/pystray/pynput."""
    try:
        from PIL import Image, ImageDraw, ImageFont  # noqa: F401
    except ImportError:
        pil_mod = ModuleType("PIL")
        for sub in ("Image", "ImageDraw", "ImageFont"):
            sub_mod = ModuleType(f"PIL.{sub}")
            setattr(pil_mod, sub, sub_mod)
            sys.modules[f"PIL.{sub}"] = sub_mod
        pil_mod.Image.new = lambda *a, **k: SimpleNamespace(size=(64, 64))  # type: ignore[attr-defined]
        pil_mod.ImageDraw.Draw = lambda img: SimpleNamespace(  # type: ignore[attr-defined]
            ellipse=lambda *a, **k: None,
            line=lambda *a, **k: None,
            text=lambda *a, **k: None,
            textbbox=lambda *a, **k: (0, 0, 10, 10),
        )
        sys.modules["PIL"] = pil_mod

    try:
        import pystray  # noqa: F401
    except ImportError:
        pystray_mod = ModuleType("pystray")

        class _FakeMenu:
            SEPARATOR = object()

            def __init__(self, *items):
                self.items = items

        class _FakeMenuItem:
            def __init__(self, text, action=None, **kwargs):
                self.text = text
                self.action = action
                self.kwargs = kwargs

        pystray_mod.Menu = _FakeMenu
        pystray_mod.MenuItem = _FakeMenuItem
        pystray_mod.Icon = object
        sys.modules["pystray"] = pystray_mod

    try:
        from pynput import keyboard  # noqa: F401
    except ImportError:
        pynput_mod = ModuleType("pynput")
        kb_mod = ModuleType("pynput.keyboard")

        class _FakeKey:
            ctrl_l = "ctrl_l"
            alt_l = "alt_l"
            shift_l = "shift_l"
            cmd = "cmd"
            space = "space"
            esc = "esc"
            tab = "tab"
            backspace = "backspace"

        for i in range(1, 13):
            setattr(_FakeKey, f"f{i}", f"f{i}")

        class _FakeKeyCode:
            def __init__(self, vk=None, char=None):
                self.vk = vk
                self.char = char

            @classmethod
            def from_vk(cls, vk):
                return cls(vk=vk)

            def __hash__(self):
                return hash(("vk", self.vk))

            def __eq__(self, other):
                return isinstance(other, _FakeKeyCode) and self.vk == other.vk

        kb_mod.Key = _FakeKey
        kb_mod.KeyCode = _FakeKeyCode
        kb_mod.Listener = object
        pynput_mod.keyboard = kb_mod
        sys.modules["pynput"] = pynput_mod
        sys.modules["pynput.keyboard"] = kb_mod


_ensure_stub_modules()

from asr_input import tray  # noqa: E402
from asr_input.lifecycle import CaptureState, ModelState  # noqa: E402
from asr_input.tray import TrayApp  # noqa: E402


def test_tray_refresh_state_performs_single_visual_update(monkeypatch):
    app = TrayApp()
    app._tray = SimpleNamespace(icon=None, title="", update_menu=lambda: None)
    app._recording = SimpleNamespace(segments=())
    calls = []
    monkeypatch.setattr(
        app,
        "_set_tray_visual",
        lambda **kwargs: calls.append(kwargs),
    )

    app._refresh_state()

    assert len(calls) == 1
    assert calls[0]["update_menu"] is True


def test_tray_cancel_capture_aborts_recording_without_touching_clipboard(monkeypatch):
    app = TrayApp()
    app._tray = SimpleNamespace(icon=None, title="", update_menu=lambda: None)
    aborted = []
    notices = []
    app._recording = SimpleNamespace(
        recording=True, segments=(), abort=lambda: aborted.append(True)
    )
    app._lifecycle._snapshot = app._lifecycle.snapshot.__class__(
        model=ModelState.READY,
        capture=CaptureState.RECORDING,
    )
    monkeypatch.setattr(
        tray, "_silent_notify", lambda icon, msg, title="": notices.append((msg, title))
    )
    monkeypatch.setattr(app, "_refresh_state", lambda: None)

    app._on_cancel_capture(app._tray, None)

    assert aborted == [True]
    assert app._lifecycle.snapshot.capture is CaptureState.IDLE
    assert app._bus.snapshot.accumulated_text == ""
    assert any("取消" in msg for msg, _ in notices)


def test_tray_preview_before_copy_holds_clipboard_until_confirmed(monkeypatch):
    app = TrayApp()
    app._tray = SimpleNamespace(icon=None, title="", update_menu=lambda: None)
    copied = []
    notices = []
    app._clipboard = SimpleNamespace(process=lambda text: copied.append(text))
    app._preview_before_copy = True

    class FakeTranscriber:
        segment_count = 1
        segment_stats = [
            {"audio_sec": 1.0, "transcribe_sec": 0.2, "raw": "測試", "processed": "測試"}
        ]

        def stop(self):
            return "這是預覽測試。"

    result = SimpleNamespace(
        duration_sec=1.0,
        segments=(SimpleNamespace(start_sample=0, end_sample=16000),),
        status_events=(),
        gap_events=(),
    )
    app._lifecycle._snapshot = app._lifecycle.snapshot.__class__(
        model=ModelState.READY,
        transcribing=True,
    )
    app._pending_jobs.append((result, FakeTranscriber(), None, None))
    monkeypatch.setattr(
        tray, "_silent_notify", lambda icon, msg, title="": notices.append((msg, title))
    )
    monkeypatch.setattr(app, "_refresh_state", lambda: None)

    app._transcribe_next()

    assert copied == []
    assert app._bus.snapshot.phase == "preview"
    assert app._bus.snapshot.pending_preview["text"] == "這是預覽測試。"

    app._action_confirm_preview("這是微調後確認。", None)
    assert copied == ["這是微調後確認。"]
    assert app._bus.snapshot.phase == "copied"


def test_tray_empty_after_segments_notifies_silently_and_preserves_clipboard(monkeypatch):
    app = TrayApp()
    app._tray = SimpleNamespace(icon=None, title="", update_menu=lambda: None)
    copied = []
    notices = []
    app._clipboard = SimpleNamespace(process=lambda text: copied.append(text))

    class EmptyTranscriber:
        segment_count = 0
        segment_stats = []

        def stop(self):
            return ""

    result = SimpleNamespace(
        duration_sec=0.8,
        segments=(SimpleNamespace(start_sample=0, end_sample=12800),),
        status_events=(),
        gap_events=(),
    )
    app._lifecycle._snapshot = app._lifecycle.snapshot.__class__(
        model=ModelState.READY,
        transcribing=True,
    )
    app._pending_jobs.append((result, EmptyTranscriber(), None, None))
    monkeypatch.setattr(
        tray, "_silent_notify", lambda icon, msg, title="": notices.append((msg, title))
    )
    monkeypatch.setattr(app, "_refresh_state", lambda: None)

    app._transcribe_next()

    assert copied == []
    assert app._bus.snapshot.phase == "empty"
    assert any("保留原剪貼簿" in msg for msg, _ in notices)


def test_tray_reload_runtime_settings_updates_pipeline_and_hotkeys(tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "processing:\n"
        "  opencc_config: s2t\n"
        "  tw_glyphs: true\n"
        "  drop_hesitations: true\n"
        "  fix_misrecognitions: false\n"
        "output:\n"
        "  method: clipboard\n"
        "hotkey:\n"
        '  combination: "ctrl+alt+space"\n'
        '  cancel_combination: "ctrl+alt+backspace"\n'
        "microphone:\n"
        "  alert_sound: false\n"
        "  alert_on_no_speech: false\n"
        "lifecycle:\n"
        "  idle_unload_minutes: 15\n"
        "ui:\n"
        "  overlay:\n"
        "    enabled: true\n"
        "    preview_before_copy: true\n",
        encoding="utf-8",
    )
    app = TrayApp()
    app.reload_runtime_settings(cfg_path)

    assert app._hotkey_label == "CTRL+ALT+SPACE"
    assert app._cancel_hotkey_label == "CTRL+ALT+BACKSPACE"
    assert app._alert_sound_enabled is False
    assert app._idle_unload_sec == 15 * 60
    assert app._preview_before_copy is True
    assert app._pipeline.run("呃，測試") == "測試"


def test_tray_overlay_appearance_and_position_persistence(tmp_path):
    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        "processing:\n"
        "  opencc_config: s2t\n"
        "ui:\n"
        "  overlay:\n"
        "    enabled: true\n"
        '    theme: "frost"\n'
        '    style: "bar"\n',
        encoding="utf-8",
    )

    class FakeStore:
        def __init__(self):
            self.data: dict[str, str] = {"overlay_pos_x": "320", "overlay_pos_y": "640"}

        def get_setting(self, key: str):
            return self.data.get(key)

        def set_setting(self, key: str, value: str):
            self.data[key] = value

    app = TrayApp()
    app._history_store = FakeStore()
    ov_cfg = app._build_overlay_config()
    assert (ov_cfg.pos_x, ov_cfg.pos_y) == (320, 640)

    res = app._set_overlay_appearance(theme="smoke", style="pill", config_path=cfg_path)
    assert res == {"ok": True, "theme": "smoke", "style": "pill"}
    assert app._overlay_theme == "smoke"
    assert app._overlay_style == "pill"
    assert app._build_overlay_config().theme == "smoke"

    res2 = app._set_overlay_appearance(show_subtitle=False, config_path=cfg_path)
    assert res2 == {"ok": True, "theme": "smoke", "style": "pill", "show_subtitle": False}
    assert app._overlay_show_subtitle is False
    assert app._build_overlay_config().show_subtitle is False

    app._dock_overlay_top_center()
    top_cfg = app._build_overlay_config()
    assert (top_cfg.pos_x, top_cfg.pos_y) == (None, 12)

    app._center_overlay_horizontally()
    centered_cfg = app._build_overlay_config()
    assert (centered_cfg.pos_x, centered_cfg.pos_y) == (None, 12)

    app._reset_overlay_position()
    reset_cfg = app._build_overlay_config()
    assert (reset_cfg.pos_x, reset_cfg.pos_y) == (None, None)
