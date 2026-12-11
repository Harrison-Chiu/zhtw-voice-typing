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
    clamp_subtitle_parts,
    format_subtitle_lines,
)
from asr_input.ui.win32_overlay import (
    clamp_to_work_area,
    compute_companion_position,
    is_pointer_in_rect,
    snap_horizontal_center,
)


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


def test_snap_horizontal_center_snaps_within_threshold():
    # Centered x for 280px bar on 1920px screen is 820
    assert snap_horizontal_center(832, 280, 1920, threshold=24) == (820, True)
    assert snap_horizontal_center(796, 280, 1920, threshold=24) == (820, True)
    assert snap_horizontal_center(780, 280, 1920, threshold=24) == (780, False)


def test_is_pointer_in_rect_and_clamp_subtitle_parts():
    assert is_pointer_in_rect(100, 100, (100, 100, 200, 40), margin=0) is True
    assert is_pointer_in_rect(90, 90, (100, 100, 200, 40), margin=14) is True
    assert is_pointer_in_rect(80, 100, (100, 100, 200, 40), margin=14) is False
    assert is_pointer_in_rect(100, 100, (100, 100, 0, 40), margin=14) is False

    earlier, latest = clamp_subtitle_parts(
        "A" * 80, "B" * 150, max_earlier_chars=20, max_latest_chars=30
    )
    assert earlier.startswith("…") and len(earlier) == 21
    assert latest.startswith("…") and len(latest) == 31

    copied_earlier, copied_latest, copied_status = format_subtitle_lines(
        [{"text": "前段，"}, {"text": "後段。"}],
        "前段，後段。",
        phase="copied",
    )
    assert (copied_earlier, copied_latest, copied_status) == ("", "前段，後段。", "")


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
    assert phases == [
        "loading",
        "recording",
        "pause_fade",
        "segment_1",
        "segment_2",
        "stopping",
        "copied",
    ]

    smoke_phases = run_demo(headless=True, speed=20.0, theme="smoke", style="pill")
    assert smoke_phases == phases


def test_overlay_drag_persists_position_and_subtitle_stays_hidden_without_text():
    saved_positions: list[tuple[int | None, int | None]] = []
    bus = UIEventBus()
    actions = UIActions(
        save_overlay_position=lambda x, y: saved_positions.append((x, y)) or {"ok": True}
    )
    overlay = FloatingOverlay(
        bus,
        actions=actions,
        config=OverlayConfig(enabled=True, theme="smoke", style="pill", headless=True),
    )
    overlay.start()
    try:
        # Model ready: with the model still loading the subtitle shows a status line instead.
        bus.update(model_state="ready")
        bus.begin_session()
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline and not overlay.is_shown:
            time.sleep(0.02)
        assert overlay.is_shown is True
        # Empty recording does not open subtitle window
        assert overlay.subtitle_shown is False

        # Simulate dragging to an off-center position (220, 550) on Tk thread
        done = threading.Event()
        drag_result: dict = {}

        def _simulate_drag():
            overlay._pos_x = 200
            overlay._pos_y = 800
            overlay._centered_x = False
            overlay._on_drag_start(SimpleNamespace(x_root=210, y_root=810))
            overlay._on_drag_motion(SimpleNamespace(x_root=230, y_root=560))
            overlay._on_drag_end(None)
            overlay._render_snapshot(overlay.last_snapshot)
            drag_result["pos"] = (overlay._pos_x, overlay._pos_y)
            drag_result["cfg_pos"] = (overlay._config.pos_x, overlay._config.pos_y)
            drag_result["centered_x"] = overlay._centered_x

            # Hovering must not change packed buttons or bar width
            before_children = tuple(overlay._action_frame.pack_slaves())
            before_w = overlay._last_bar_geom[2]
            overlay._set_hovering(True)
            overlay._render_snapshot(overlay.last_snapshot)
            drag_result["hover_children_same"] = (
                tuple(overlay._action_frame.pack_slaves()) == before_children
            )
            drag_result["hover_width_same"] = overlay._last_bar_geom[2] == before_w
            overlay._set_hovering(False)

            # Dragging near screen horizontal center snaps and sets _centered_x = True
            sw = overlay._root.winfo_screenwidth()
            bar_w = overlay._last_bar_geom[2]
            centered_x = (sw - bar_w) // 2
            overlay._pos_x = centered_x + 12
            overlay._pos_y = 550
            overlay._on_drag_start(SimpleNamespace(x_root=centered_x + 20, y_root=560))
            overlay._on_drag_motion(SimpleNamespace(x_root=centered_x + 18, y_root=560))
            overlay._on_drag_end(None)
            drag_result["snapped_centered"] = overlay._centered_x
            drag_result["snapped_cfg"] = (overlay._config.pos_x, overlay._config.pos_y)

            # Re-drag off-center then call center_horizontally() to verify vertical pos kept
            overlay._pos_x = 220
            overlay._pos_y = 540
            overlay._centered_x = False
            overlay.center_horizontally()
            drag_result["manual_center"] = (
                overlay._centered_x,
                overlay._pos_x,
                overlay._pos_y,
            )
            done.set()

        overlay._root.after(0, _simulate_drag)
        assert done.wait(timeout=2.0)
        assert drag_result["pos"] == (220, 550)
        assert drag_result["cfg_pos"] == (220, 550)
        assert drag_result["centered_x"] is False
        assert drag_result["hover_children_same"] is True
        assert drag_result["hover_width_same"] is True
        assert drag_result["snapped_centered"] is True
        assert drag_result["snapped_cfg"] == (None, 550)
        assert drag_result["manual_center"] == (True, None, 540)
        assert saved_positions == [(220, 550), (None, 550)]

        # Subtitle window appears once actual recognized text arrives and stays left-aligned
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
        assert overlay._sub_latest_lbl.cget("anchor") == "w"
        assert overlay._sub_latest_lbl.cget("justify") == "left"

        # Live config update preserves vertical pos and horizontal centering
        overlay.update_config(OverlayConfig(theme="glass", style="pill", headless=True))
        assert overlay._pos_y == 540
        assert overlay._centered_x is True

        overlay.reset_position()
        assert overlay._pos_x is None
        assert overlay._pos_y is None
    finally:
        overlay.stop()


def test_multiline_cjk_subtitle_hover_to_ghost_menu_and_top_dock():
    bus = UIEventBus()
    overlay = FloatingOverlay(
        bus,
        config=OverlayConfig(
            enabled=True,
            theme="smoke",
            style="pill",
            subtitle_opacity=0.92,
            subtitle_ghost_opacity=0.12,
            headless=True,
        ),
    )
    overlay.start()
    try:
        bus.begin_session()
        long_cjk = (
            "好的，所以我來確認一下它的顯示的效果好了，"
            "這是一段較長的繁體中文多行字幕測試，不能只顯示最後幾個字。"
        )
        bus.record_segment_event(
            {
                "kind": "segment",
                "index": 1,
                "text": "前面這句，",
                "accumulated": "前面這句，",
            }
        )
        bus.record_segment_event(
            {
                "kind": "segment",
                "index": 2,
                "text": long_cjk,
                "accumulated": "前面這句，" + long_cjk,
            }
        )
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline and not overlay.subtitle_shown:
            time.sleep(0.02)
        assert overlay.subtitle_shown is True

        done = threading.Event()
        res: dict = {}

        def _inspect() -> None:
            overlay._subtitle_win.update_idletasks()
            res["earlier_text"] = overlay._sub_earlier_lbl.cget("text")
            res["latest_text"] = overlay._sub_latest_lbl.cget("text")
            res["latest_h"] = overlay._sub_latest_lbl.winfo_reqheight()

            # Hover-to-Ghost drops target alpha to 0.12 and eases down, then restores
            overlay.set_subtitle_ghosting(True)
            res["ghost_target"] = overlay._compute_target_sub_alpha()
            for _ in range(16):
                overlay._update_window_alphas()
            res["ghost_eased"] = overlay._current_sub_alpha
            overlay.set_subtitle_ghosting(False)
            res["restore_target"] = overlay._compute_target_sub_alpha()
            for _ in range(20):
                overlay._update_window_alphas()
            res["restore_eased"] = overlay._current_sub_alpha

            # Copied phase merges full text uniformly into latest label
            snap_copied = bus.finish_result(
                {"job_id": "j1", "text": "前面這句，" + long_cjk}, phase="copied"
            )
            overlay._latest_snapshot = snap_copied
            overlay._render_snapshot(snap_copied)
            res["copied_earlier_packed"] = overlay._sub_earlier_lbl.winfo_manager()
            res["copied_latest"] = overlay._sub_latest_lbl.cget("text")

            # Custom popup menu creation and cleanup
            overlay._open_context_menu(200, 200)
            res["popup_created"] = overlay._context_popup is not None
            overlay._close_context_menu()
            res["popup_closed"] = overlay._context_popup is None

            # Dock top-center flips subtitle below bar
            overlay.dock_top_center()
            overlay._position_window()
            res["top_centered_x"] = overlay._centered_x
            res["top_pos_x"] = overlay._pos_x
            res["top_pos_y"] = overlay._pos_y
            res["bar_y"] = overlay._last_bar_geom[1]
            res["sub_y"] = overlay._last_sub_geom[1]

            # show_subtitle=False hides subtitle window immediately
            overlay.update_config(OverlayConfig(enabled=True, show_subtitle=False, headless=True))
            overlay._render_snapshot(overlay._latest_snapshot)
            res["hidden_sub"] = overlay.subtitle_shown
            done.set()

        overlay._root.after(0, _inspect)
        assert done.wait(timeout=2.5)
        assert res["earlier_text"] == "前面這句，"
        assert res["latest_text"] == long_cjk
        assert res["latest_h"] >= 34
        assert abs(res["ghost_target"] - 0.12) < 1e-6
        assert res["ghost_eased"] < 0.25
        assert abs(res["restore_target"] - 0.92) < 1e-6
        assert res["restore_eased"] > 0.80
        assert res["copied_earlier_packed"] == ""
        assert res["copied_latest"] == "前面這句，" + long_cjk
        assert res["popup_created"] is True
        assert res["popup_closed"] is True
        assert res["top_centered_x"] is True
        assert res["top_pos_x"] is None
        assert res["top_pos_y"] <= 20
        assert res["sub_y"] > res["bar_y"]
        assert res["hidden_sub"] is False
    finally:
        overlay.stop()


def test_bar_and_subtitle_widths_stay_fixed_across_states():
    """Status text, buttons and subtitle line lengths must not shift either window's width."""
    bus = UIEventBus()
    overlay = FloatingOverlay(bus, config=OverlayConfig(enabled=True, headless=True))
    overlay.start()
    try:
        widths: list[tuple[str, int, int]] = []

        def _record(label: str) -> None:
            done = threading.Event()

            def _inspect() -> None:
                overlay._render_snapshot(bus.snapshot)
                widths.append((label, overlay._last_bar_geom[2], overlay._last_sub_geom[2]))
                done.set()

            overlay._root.after(0, _inspect)
            assert done.wait(timeout=2.0)

        bus.begin_session()
        bus.update(vad_segment_count=1)
        bus.record_segment_event({"kind": "segment", "index": 1, "text": "短句，"})
        _record("short")
        long_text = "這是一段比較長的字幕，用來確認換行之後字幕框只會變高，不會左右改變寬度，"
        bus.update(transcribing=True, vad_segment_count=12, queued_jobs=1)
        bus.record_segment_event({"kind": "segment", "index": 2, "text": long_text})
        _record("long")
        bus.finish_result({"job_id": "j", "text": "短句，" + long_text})
        _record("copied")

        bar_widths = {w for _, w, _ in widths}
        sub_widths = {w for _, _, w in widths}
        assert len(bar_widths) == 1, widths
        assert len(sub_widths) == 1, widths
    finally:
        overlay.stop()


def test_saved_position_is_logical_pixels_under_dpi_scaling():
    overlay = FloatingOverlay(UIEventBus(), config=OverlayConfig(headless=True))
    overlay._scale = 1.25
    assert overlay._px(344) == 430
    assert overlay._from_logical(800) == 1000
    assert overlay._to_logical(1000) == 800
    overlay._centered_x = False
    overlay._pos_x, overlay._pos_y = 250, 1000
    assert overlay.logical_position() == (200, 800)
    overlay._centered_x = True
    assert overlay.logical_position() == (None, 800)


def test_show_and_hide_fade_with_eased_presence():
    overlay = FloatingOverlay(UIEventBus(), config=OverlayConfig(headless=True))
    overlay._animate = True
    overlay._start_fade("bar", 1.0)
    assert overlay._bar_fade is not None
    t0, start, end, duration = overlay._bar_fade
    assert (start, end) == (0.0, 1.0)
    assert abs(duration - 0.15) < 1e-6
    # Halfway through, ease-out has already covered most of the distance.
    overlay._bar_fade = (time.monotonic() - duration / 2, start, end, duration)
    assert overlay._step_fades() is True
    assert 0.8 < overlay._bar_presence < 0.95
    overlay._bar_fade = (time.monotonic() - duration * 1.01, start, end, duration)
    assert overlay._step_fades() is False
    assert overlay._bar_presence == 1.0

    # Fading out is shorter and eases in (slow start).
    overlay._start_fade("bar", 0.0)
    t0, start, end, duration = overlay._bar_fade
    assert abs(duration - 0.12) < 1e-6
    overlay._bar_fade = (time.monotonic() - duration / 2, start, end, duration)
    overlay._step_fades()
    assert 0.7 < overlay._bar_presence < 0.8
    overlay._bar_fade = (time.monotonic() - duration * 1.01, start, end, duration)
    overlay._step_fades()
    assert overlay._bar_presence == 0.0 and overlay._bar_fade is None

    # With animations off (Windows setting or headless) changes are immediate.
    overlay._animate = False
    overlay._start_fade("sub", 1.0)
    assert overlay._sub_presence == 1.0 and overlay._sub_fade is None


def test_wave_colour_fades_from_voice_to_quiet_over_a_pause():
    from asr_input.ui.overlay import mix_hex, resolve_theme, wave_color

    pal = resolve_theme("smoke")
    assert wave_color(pal, "recording", True, 0.0) == pal["wave_voice"].upper()
    assert wave_color(pal, "recording", True, 1.0) == pal["wave_quiet"].upper()
    assert wave_color(pal, "recording", False, 0.3) == pal["wave_quiet"]
    assert wave_color(pal, "transcribing", True, 0.0) == pal["wave_quiet"]
    assert mix_hex("#000000", "#FFFFFF", 0.5) == "#808080"


def test_push_level_clamps_pause_progress():
    from asr_input.ui.events import UIEventBus

    bus = UIEventBus()
    assert bus.push_level(0.01, pause_progress=1.7).pause_progress == 1.0
    assert bus.push_level(0.01, pause_progress=-0.2).pause_progress == 0.0
    assert bus.push_level(0.01).pause_progress == 0.0


def test_skipped_hint_names_reasons_without_the_dropped_text():
    from asr_input.ui.events import UIEventBus
    from asr_input.ui.overlay import skipped_hint

    assert skipped_hint(()) == ""
    assert skipped_hint(("hesitation_only",)) == "略過 1 段（只有「呃」）"
    assert (
        skipped_hint(("prompt_echo", "short_segment_hallucination", "prompt_echo"))
        == "略過 3 段（回吐提示詞、極短段疑似幻覺）"
    )
    bus = UIEventBus()
    bus.begin_session(phase="recording")
    bus.record_segment_event(
        {"kind": "rejected", "text": "", "rejected": True, "rejected_reason": "prompt_echo"}
    )
    assert bus.snapshot.rejected_reasons == ("prompt_echo",)
    bus.begin_session(phase="recording")
    assert bus.snapshot.rejected_reasons == ()


def test_candidate_hint_counts_spans_only_after_recording():
    from asr_input.ui.overlay import candidate_hint

    segs = [
        {"text": "a", "candidates": [{"start": 0, "end": 1, "text": "a", "options": ["b"]}] * 2},
        {"text": "c"},
        {"text": "d", "candidates": [{"start": 0, "end": 1, "text": "d", "options": [""]}]},
    ]
    assert candidate_hint(segs, recording=False) == "3 處可能聽錯，按「微調」可選"
    assert candidate_hint(segs, recording=True) == ""
    assert candidate_hint([{"text": "x"}], recording=False) == ""


def test_waiting_for_model_shows_grey_status_not_amber():
    """After a recording made during model load, the bar must not look like it is recognizing."""
    from asr_input.ui.overlay import (
        PHASE_COLORS,
        _status_only_subtitle,
        format_subtitle_lines,
    )
    from asr_input.ui.events import UIStateSnapshot

    assert PHASE_COLORS["waiting_model"] == PHASE_COLORS["loading"]
    assert PHASE_COLORS["waiting_model"] != PHASE_COLORS["stopping"]
    _, _, status = format_subtitle_lines((), "", phase="waiting_model")
    assert "模型載入完成後自動辨識" in status
    _, _, rec_status = format_subtitle_lines((), "", phase="recording", model_loading=True)
    assert "錄完會自動辨識" in rec_status

    waiting = UIStateSnapshot(phase="waiting_model", model_state="loading")
    assert _status_only_subtitle(waiting) is True
    rec_ready = UIStateSnapshot(phase="recording", recording=True, model_state="ready")
    assert _status_only_subtitle(rec_ready) is False
    rec_loading = UIStateSnapshot(phase="recording", recording=True, model_state="loading")
    assert _status_only_subtitle(rec_loading) is True


def test_persistent_bar_stays_faded_when_idle_and_counts_candidates():
    from asr_input.ui.events import UIStateSnapshot
    from asr_input.ui.overlay import OverlayVisibilityController, idle_button_badge

    ctl = OverlayVisibilityController()
    idle = UIStateSnapshot(phase="idle", overlay_visible=True)
    assert ctl.evaluate(idle, 0.0).visible is False
    kept = ctl.evaluate(idle, 0.0, persistent=True)
    assert kept.visible is True
    assert kept.expanded is False  # the subtitle stays closed while idle
    assert kept.reason == "persistent_idle"
    hidden = UIStateSnapshot(phase="idle", overlay_visible=False)
    assert ctl.evaluate(hidden, 0.0, persistent=True).visible is False

    segs = (
        {"text": "甲", "candidates": [{"start": 0, "end": 1, "text": "甲", "options": ["乙"]}]},
        {"text": "丙", "candidates": [{"start": 0, "end": 1, "text": "丙", "options": ["丁"]}] * 2},
    )
    done = UIStateSnapshot(phase="copied", accumulated_text="甲丙", live_segments=segs)
    assert idle_button_badge(done, None) == 3
    # Opened in 微調: the number goes away for that text.
    assert idle_button_badge(done, "甲丙") == 0
    recording = UIStateSnapshot(
        phase="recording", recording=True, accumulated_text="甲丙", live_segments=segs
    )
    assert idle_button_badge(recording, None) == 0


def test_mic_and_buttons_keep_their_place_across_states():
    """The mic jumped up to 107px between states before 2026-12-12; a misclick risk."""
    from asr_input.ui.overlay import FloatingOverlay, OverlayConfig

    bus = UIEventBus()
    overlay = FloatingOverlay(
        bus, actions=UIActions(), config=OverlayConfig(enabled=True, headless=True)
    )
    overlay.start()
    try:
        positions = []

        def grab():
            done = threading.Event()
            out = {}

            def _read():
                overlay._root.update_idletasks()
                out["mic"] = overlay._mic_canvas.winfo_x()
                out["slot"] = overlay._slot_frame.winfo_x()
                out["w"] = overlay._root.winfo_reqwidth()
                done.set()

            overlay._root.after(0, _read)
            done.wait(2.0)
            return out

        for update in (
            {"phase": "idle", "model_state": "ready"},
            {"phase": "recording", "recording": True},
            {"phase": "copied", "recording": False, "accumulated_text": "甲乙丙"},
        ):
            bus.update(**update)
            time.sleep(0.25)
            positions.append(grab())
        assert len({(p["mic"], p["slot"]) for p in positions}) == 1
    finally:
        overlay.stop()
