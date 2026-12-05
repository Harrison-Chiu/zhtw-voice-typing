"""Tests for floating overlay pure logic, Win32 clamping, and headless Tk lifecycle."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from asr_input.ui.demo_overlay import run_demo
from asr_input.ui.events import UIActions, UIEventBus, UIStateSnapshot
from asr_input.ui.overlay import (
    FloatingOverlay,
    OverlayConfig,
    OverlayVisibilityController,
    WaveformSmoother,
    format_subtitle_lines,
)
from asr_input.ui.win32_overlay import clamp_to_work_area, compute_companion_position


def test_clamp_to_work_area_keeps_window_on_screen():
    assert clamp_to_work_area(-50, -20, 400, 120, 1920, 1080) == (12, 12)
    assert clamp_to_work_area(1800, 1050, 400, 120, 1920, 1080) == (1508, 948)


def test_compute_companion_position_places_above_or_flips_below():
    # Normal bottom bar: centered horizontally above bar
    assert compute_companion_position(700, 900, 300, 36, 400, 50, 1920, 1080) == (650, 844)
    # Near top of screen: flips below bar
    assert compute_companion_position(700, 20, 300, 36, 400, 50, 1920, 1080) == (650, 62)
    # Near left edge: clamped inside margin
    assert compute_companion_position(0, 900, 200, 36, 400, 50, 1920, 1080) == (12, 844)


def test_visibility_controller_handles_active_hold_hover_and_hide():
    ctrl = OverlayVisibilityController(result_hold_sec=3.0, show_when_loading=True)

    loading = UIStateSnapshot(seq=1, phase="loading")
    assert ctrl.evaluate(loading, 10.0).visible is True

    recording = UIStateSnapshot(seq=2, phase="recording", recording=True)
    assert ctrl.evaluate(recording, 11.0).visible is True

    copied = UIStateSnapshot(seq=3, phase="copied", accumulated_text="測試完成。")
    assert ctrl.evaluate(copied, 12.0).visible is True
    assert ctrl.evaluate(copied, 14.5).visible is True
    # Hovering extends hold even past initial 3.0s
    assert ctrl.evaluate(copied, 15.2, hovering=True).visible is True
    # After hold expires and not hovering, hides cleanly
    assert ctrl.evaluate(copied, 16.0, hovering=False).visible is False


def test_waveform_smoother_and_subtitle_formatting():
    wave = WaveformSmoother()
    rec_bars = wave.step(level=0.8, vad_speaking=True, phase="recording", tick=5)
    assert len(rec_bars) == 14
    assert all(0.06 <= b <= 1.0 for b in rec_bars)

    earlier, latest, status = format_subtitle_lines(
        [{"text": "第一句，"}, {"text": "第二句。"}],
        "第一句，第二句。",
        phase="recording",
        vad_speaking=True,
    )
    assert earlier == "第一句，"
    assert latest == "第二句。"
    assert status == "正在說話…"


def test_headless_floating_overlay_and_demo_run_cleanly():
    bus = UIEventBus()
    overlay = FloatingOverlay(bus, config=OverlayConfig(enabled=True, headless=True))
    overlay.start()
    try:
        bus.begin_session()
        bus.push_level(0.02, vad_speaking=True, capture_elapsed_sec=0.5)
        bus.record_segment_event(
            {
                "kind": "segment",
                "index": 1,
                "text": "測試離線浮動條。",
                "accumulated": "測試離線浮動條。",
            }
        )
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            if overlay.last_snapshot.accumulated_text == "測試離線浮動條。":
                break
            time.sleep(0.02)
        assert overlay.is_running
        assert overlay.last_snapshot.accumulated_text == "測試離線浮動條。"
    finally:
        overlay.stop()
    assert not overlay.is_running

    phases = run_demo(headless=True, speed=20.0)
    assert phases == ["loading", "recording", "segment_1", "segment_2", "stopping", "copied"]

    smoke_phases = run_demo(headless=True, speed=20.0, theme="smoke", style="pill")
    assert smoke_phases == phases


def test_overlay_drag_persists_position_and_subtitle_stays_hidden_without_text():
    saved_positions: list[tuple[int, int]] = []
    bus = UIEventBus()
    actions = UIActions(
        save_overlay_position=lambda x, y: saved_positions.append((x, y)) or {"ok": True}
    )
    overlay = FloatingOverlay(
        bus,
        actions=actions,
        config=OverlayConfig(enabled=True, theme="frost", style="bar", headless=True),
    )
    overlay.start()
    try:
        bus.begin_session()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and not overlay.is_shown:
            time.sleep(0.02)
        assert overlay.is_shown is True
        # Empty recording does not open subtitle window
        assert overlay.subtitle_shown is False

        # Simulate dragging from (400, 800) by (+120, -250) on Tk thread via direct helper
        done = threading.Event()
        drag_result: dict = {}

        def _simulate_drag():
            overlay._pos_x = 400
            overlay._pos_y = 800
            overlay._on_drag_start(SimpleNamespace(x_root=410, y_root=810))
            overlay._on_drag_motion(SimpleNamespace(x_root=530, y_root=560))
            overlay._on_drag_end(None)
            overlay._render_snapshot(overlay.last_snapshot)
            drag_result["pos"] = (overlay._pos_x, overlay._pos_y)
            drag_result["cfg_pos"] = (overlay._config.pos_x, overlay._config.pos_y)
            done.set()

        overlay._root.after(0, _simulate_drag)
        assert done.wait(timeout=2.0)
        assert drag_result["pos"] == (520, 550)
        assert drag_result["cfg_pos"] == (520, 550)
        assert saved_positions == [(520, 550)]

        # Subtitle window appears once actual recognized text arrives
        bus.record_segment_event(
            {
                "kind": "segment",
                "index": 1,
                "text": "字幕浮出來了。",
                "accumulated": "字幕浮出來了。",
            }
        )
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and not overlay.subtitle_shown:
            time.sleep(0.02)
        assert overlay.subtitle_shown is True

        # Live config update preserves dragged position when new config has pos_x=None
        overlay.update_config(OverlayConfig(theme="glass", style="pill", headless=True))
        assert overlay._pos_x == 520
        assert overlay._pos_y == 550

        overlay.reset_position()
        assert overlay._pos_x is None
        assert overlay._pos_y is None
    finally:
        overlay.stop()
