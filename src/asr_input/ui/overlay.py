"""Floating subtitle overlay HUD (non-focus-stealing, click-through subtitle, threaded Tkinter)."""

from __future__ import annotations

import contextlib
import math
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from asr_input.ui.events import UIActions, UIEventBus, UIStateSnapshot
from asr_input.ui.win32_overlay import (
    animations_enabled,
    apply_overlay_window_styles,
    clamp_to_work_area,
    compute_companion_position,
    get_root_hwnd,
    get_work_area,
    is_pointer_in_rect,
    set_window_noactivate,
    snap_horizontal_center,
)

WAVEFORM_BAR_COUNT = 14

# Layout sizes below are logical pixels at 96 dpi; `FloatingOverlay._px` scales
# them to the display DPI once the process is DPI-aware (fonts are in points and
# Tk scales those itself). Saved positions are also stored in logical pixels.
#
# Both windows use a fixed width so the bar and subtitle box do not shift
# sideways when the status text, buttons or subtitle line lengths change.
BAR_WIDTH = 380  # fits the widest state (status + waveform + mic + 取消) so nothing shifts
SUBTITLE_WIDTH = 462
SUBTITLE_PADX = 12
STATUS_WIDTH_CHARS = 15
# Bar buttons (mic, 取消, 複製, 微調): one height and one gap for all, text one size.
BUTTON_HEIGHT = 22
BUTTON_GAP = 4
BUTTON_PADX = 10
BUTTON_FONT = ("Microsoft JhengHei UI", 9)
# Corner radii. The window corners come from Windows (DWM): 8px in pill style,
# 4px in bar style. Buttons follow Windows 11's own pairing, 8px for windows and
# 4px for controls inside them (learn.microsoft.com, "Geometry in Windows 11");
# Apple's rule for nested shapes (inner radius = outer radius - inset) points the
# same way: smaller than the window's. Harrison picked this over capsule buttons
# from side-by-side screenshots on 2026-12-12 (TODO.md item 27).
BUTTON_RADIUS = {"pill": 4, "bar": 2}
# Space between the bar edge and the buttons, the same on top, bottom and right.
BAR_INSET = {"pill": 6, "bar": 5}
GRIP_LEFT_PAD = 3
# Show/hide fades. Exit shorter than entry, eased in (accelerating) vs eased out
# (decelerating): the common UI motion convention; values tuned by feel, not measured.
FADE_IN_SEC = 0.15
FADE_OUT_SEC = 0.12
WAVE_LIVE_PHASES = frozenset(
    {"recording", "transcribing", "stopping", "starting", "loading", "waiting_model"}
)

OVERLAY_STYLES: tuple[str, ...] = ("bar", "pill")

OVERLAY_THEMES: dict[str, dict[str, Any]] = {
    "frost": {
        "bg": "#F1F5F9",
        "surface": "#E2E8F0",
        "border": "#CBD5E1",
        "text": "#0F172A",
        "dim": "#64748B",
        "wave_voice": "#0F172A",
        "wave_quiet": "#A3B0C2",
        "sub_bg": "#FFFFFF",
        "sub_border": "#CBD5E1",
        "earlier": "#64748B",
        "latest": "#0F172A",
        "status": "#64748B",
        "btn_bg": "#E2E8F0",
        "btn_hover": "#CBD5E1",
        "cancel_text": "#DC2626",
        "rec_bg": "#E5484D",
        "rec_hover": "#D93A40",
        "menu_hover": "#E2E8F0",
        "cancel_bg": "#FEE2E2",
        "cancel_fg": "#B91C1C",
        "cancel_hover": "#FECACA",
        "preview_on_bg": "#E0E7FF",
        "preview_on_fg": "#3730A3",
        "warn_bg": "#FEF3C7",
        "warn_fg": "#92400E",
        "err_bg": "#FEE2E2",
        "err_fg": "#991B1B",
        "edit_bg": "#FFFFFF",
        "edit_border": "#94A3B8",
        "dark_mode": False,
        "bar_alpha_scale": 1.0,
        "sub_alpha_scale": 1.0,
    },
    "smoke": {
        "bg": "#181D27",
        "surface": "#232B3A",
        "border": "#364154",
        "text": "#F8FAFC",
        "dim": "#94A3B8",
        "wave_voice": "#F1F5F9",
        "wave_quiet": "#4B5567",
        "sub_bg": "#151A23",
        "sub_border": "#2E3849",
        "earlier": "#94A3B8",
        "latest": "#F8FAFC",
        "status": "#94A3B8",
        "btn_bg": "#283143",
        "btn_hover": "#354157",
        "cancel_text": "#FCA5A5",
        "rec_bg": "#E5484D",
        "rec_hover": "#F05A5F",
        "menu_hover": "#2A3446",
        "cancel_bg": "#4A1D24",
        "cancel_fg": "#FECACA",
        "cancel_hover": "#7F1D1D",
        "preview_on_bg": "#312E81",
        "preview_on_fg": "#E0E7FF",
        "warn_bg": "#3A280A",
        "warn_fg": "#FCD34D",
        "err_bg": "#3D1218",
        "err_fg": "#FCA5A5",
        "edit_bg": "#0F131B",
        "edit_border": "#3B4660",
        "dark_mode": True,
        "bar_alpha_scale": 1.0,
        "sub_alpha_scale": 1.0,
    },
    "glass": {
        "bg": "#F8FAFC",
        "surface": "#E2E8F0",
        "border": "#E2E8F0",
        "text": "#0F172A",
        "dim": "#64748B",
        "wave_voice": "#0F172A",
        "wave_quiet": "#A3B0C2",
        "sub_bg": "#FFFFFF",
        "sub_border": "#CBD5E1",
        "earlier": "#64748B",
        "latest": "#0F172A",
        "status": "#64748B",
        "btn_bg": "#E8EDF3",
        "btn_hover": "#D5DDE7",
        "cancel_text": "#DC2626",
        "rec_bg": "#E5484D",
        "rec_hover": "#D93A40",
        "menu_hover": "#E2E8F0",
        "cancel_bg": "#FEE2E2",
        "cancel_fg": "#B91C1C",
        "cancel_hover": "#FECACA",
        "preview_on_bg": "#E0E7FF",
        "preview_on_fg": "#3730A3",
        "warn_bg": "#FEF3C7",
        "warn_fg": "#92400E",
        "err_bg": "#FEE2E2",
        "err_fg": "#991B1B",
        "edit_bg": "#FFFFFF",
        "edit_border": "#CBD5E1",
        "dark_mode": False,
        "bar_alpha_scale": 0.85,
        "sub_alpha_scale": 0.85,
    },
}

PHASE_COLORS: dict[str, str] = {
    "starting": "#607D8B",
    "loading": "#607D8B",
    "unloaded": "#455A64",
    "idle": "#43A047",
    "recording": "#E53935",
    "transcribing": "#FB8C00",
    "stopping": "#FB8C00",
    # Same grey as model loading, matching the tray icon: nothing is being
    # recognized yet, the saved recording waits for the model.
    "waiting_model": "#607D8B",
    "copied": "#43A047",
    "preview": "#5C6BC0",
    "empty": "#607D8B",
    "error": "#C62828",
}

PHASE_TITLES: dict[str, str] = {
    "starting": "啟動中",
    "loading": "載入模型",
    "unloaded": "錄音就緒",
    "idle": "待機中",
    "recording": "錄音中",
    "transcribing": "辨識中",
    "stopping": "收斂中",
    "waiting_model": "等模型載入",
    "copied": "已複製",
    "preview": "送出前預覽",
    "empty": "未偵測到內容",
    "error": "異常狀態",
}


def resolve_theme(name: str) -> dict[str, Any]:
    """Return theme palette dict, falling back to `smoke`."""
    return OVERLAY_THEMES.get(str(name).strip().lower(), OVERLAY_THEMES["smoke"])


def mix_hex(a: str, b: str, t: float) -> str:
    """Blend two #RRGGBB colours; t=0 gives a, t=1 gives b."""
    t = min(1.0, max(0.0, t))
    ca = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(ca, cb, strict=True))


def wave_color(palette: dict[str, Any], phase: str, speaking: bool, pause_progress: float) -> str:
    """Bright while a segment is open, fading toward dim as a pause nears the cut.

    VAD keeps a segment open through short pauses, so `speaking` alone stays bright until
    the cut and then drops at once; the fade shows how close the cut is (roadmap D 線).
    """
    if phase != "recording" or not speaking:
        return palette["wave_quiet"]
    return mix_hex(palette["wave_voice"], palette["wave_quiet"], pause_progress)


def resolve_style(name: str) -> str:
    """Return validated overlay style (`bar` or `pill`)."""
    cleaned = str(name).strip().lower()
    return cleaned if cleaned in OVERLAY_STYLES else "pill"


@dataclass(frozen=True)
class OverlayConfig:
    enabled: bool = True
    opacity: float = 0.90
    hover_opacity: float = 0.98
    subtitle_opacity: float = 0.92
    subtitle_ghost_opacity: float = 0.12
    result_hold_sec: float = 3.5
    max_width: int = 480
    pos_x: int | None = None
    pos_y: int | None = None
    show_when_loading: bool = True
    show_subtitle: bool = True
    hover_ghost_subtitle: bool = True
    theme: str = "smoke"
    style: str = "pill"
    click_through_subtitle: bool = True
    subtitle_position: str = "auto"
    # Keep the bar on screen when idle, faded, with a mic cell to record by mouse
    # like the system dictation buttons (Harrison 2026-12-09:「常駐是說淡色，然後懸停才恢復」;
    # 2026-12-12: the mic is「長條的其中一格」, not a separate window).
    persistent_bar: bool = True
    idle_opacity: float = 0.45
    headless: bool = False


@dataclass(frozen=True)
class OverlayDecision:
    visible: bool
    expanded: bool
    reason: str


class OverlayVisibilityController:
    """Pure visibility and auto-hide state machine for the floating HUD."""

    def __init__(self, *, result_hold_sec: float = 3.5, show_when_loading: bool = True) -> None:
        self.result_hold_sec = max(0.5, float(result_hold_sec))
        self.show_when_loading = show_when_loading
        self._hold_until: float | None = None
        self._last_seq: int = -1
        self._last_phase: str = "starting"

    def evaluate(
        self,
        snapshot: UIStateSnapshot,
        now: float,
        *,
        hovering: bool = False,
        editing: bool = False,
        pinned: bool = False,
        persistent: bool = False,
    ) -> OverlayDecision:
        if not snapshot.overlay_visible:
            self._hold_until = None
            return OverlayDecision(False, False, "disabled")

        phase = snapshot.phase
        if snapshot.seq != self._last_seq:
            self._last_seq = snapshot.seq
            if phase in {"copied", "empty"} and phase != self._last_phase:
                hold = self.result_hold_sec if phase == "copied" else min(2.5, self.result_hold_sec)
                self._hold_until = now + hold
            elif phase in {
                "recording",
                "transcribing",
                "stopping",
                "waiting_model",
                "preview",
                "error",
            }:
                self._hold_until = None
            self._last_phase = phase

        has_subtitle = bool(
            snapshot.accumulated_text.strip() or snapshot.live_segments or snapshot.pending_preview
        )

        if editing or snapshot.pending_preview is not None or phase == "preview":
            return OverlayDecision(True, True, "editing_or_preview")

        if snapshot.error or snapshot.warning:
            return OverlayDecision(True, has_subtitle, "alert")

        if snapshot.recording or snapshot.transcribing or phase in {"stopping", "waiting_model"}:
            return OverlayDecision(True, has_subtitle, "active_capture_or_asr")

        if snapshot.queued_jobs > 0:
            return OverlayDecision(True, has_subtitle, "queued_jobs")

        if self.show_when_loading and phase in {"starting", "loading"}:
            return OverlayDecision(True, has_subtitle, "model_loading")

        if phase in {"copied", "empty"}:
            if hovering and self._hold_until is not None:
                self._hold_until = max(self._hold_until, now + 0.5)
                return OverlayDecision(True, has_subtitle, "hover_pause")
            if self._hold_until is not None and now < self._hold_until:
                return OverlayDecision(True, has_subtitle, "result_hold")
            self._hold_until = None

        if pinned:
            return OverlayDecision(True, has_subtitle, "pinned")

        if persistent:
            # Stays on screen, faded, with the subtitle closed (it would otherwise
            # keep showing the last result forever).
            return OverlayDecision(True, False, "persistent_idle")

        return OverlayDecision(False, False, "idle_hidden")


class WaveformSmoother:
    """Smooth 14-bar animation generator driven by real RMS + VAD activity."""

    def __init__(self, bar_count: int = WAVEFORM_BAR_COUNT) -> None:
        self.bar_count = max(4, bar_count)
        self._bars = [0.08] * self.bar_count

    def step(
        self,
        *,
        level: float,
        vad_speaking: bool,
        phase: str,
        tick: int,
    ) -> list[float]:
        center = (self.bar_count - 1) / 2.0
        for i in range(self.bar_count):
            dist = abs(i - center) / max(1.0, center)
            envelope = 1.0 - 0.55 * dist
            if phase == "recording":
                ripple = 0.72 + 0.28 * math.sin(tick * 0.42 + i * 0.75)
                base = 0.18 if vad_speaking else 0.08
                target = min(1.0, max(base, level * 1.18 * envelope * ripple))
            elif phase in {"transcribing", "stopping"}:
                shimmer = 0.5 + 0.5 * math.sin(tick * 0.35 - i * 0.55)
                target = 0.22 + 0.46 * shimmer * envelope
            elif phase in {"starting", "loading", "waiting_model"}:
                breath = 0.5 + 0.5 * math.sin(tick * 0.18 + i * 0.35)
                target = 0.14 + 0.24 * breath
            else:
                target = 0.08
            alpha = 0.48 if target > self._bars[i] else 0.22
            self._bars[i] = max(0.06, min(1.0, self._bars[i] + (target - self._bars[i]) * alpha))
        return list(self._bars)


def clamp_subtitle_parts(
    earlier: str,
    latest: str,
    *,
    max_earlier_chars: int = 64,
    max_latest_chars: int = 120,
) -> tuple[str, str]:
    """Trim earlier/latest subtitle strings from the head so the window stays compact."""
    earlier_txt = earlier.strip()
    latest_txt = latest.strip()
    if max_earlier_chars > 0 and len(earlier_txt) > max_earlier_chars:
        earlier_txt = "…" + earlier_txt[-max_earlier_chars:]
    if max_latest_chars > 0 and len(latest_txt) > max_latest_chars:
        latest_txt = "…" + latest_txt[-max_latest_chars:]
    return earlier_txt, latest_txt


def _model_not_ready(snap: UIStateSnapshot) -> bool:
    return snap.model_state != "ready"


def _status_only_subtitle(snap: UIStateSnapshot) -> bool:
    """Phases whose subtitle shows a status line even before there is any text.

    While the model is not loaded nothing gets transcribed live, so without this
    the subtitle stays empty for the whole recording and the wait that follows,
    with no sign the audio will be processed later.
    """
    if snap.phase in {"empty", "waiting_model"}:
        return True
    return snap.phase == "recording" and snap.recording and _model_not_ready(snap)


def format_subtitle_lines(
    live_segments: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    accumulated_text: str,
    *,
    phase: str,
    vad_speaking: bool = False,
    max_chars: int = 220,
    model_loading: bool = False,
) -> tuple[str, str, str]:
    """Return `(earlier_text, latest_text, status_suffix)` for subtitle rendering."""
    if phase == "copied" and accumulated_text.strip():
        latest = accumulated_text.strip()
        if len(latest) > max_chars:
            latest = "…" + latest[-max_chars:]
        return "", latest, ""

    texts = [str(seg.get("text") or "") for seg in live_segments if str(seg.get("text") or "")]
    if texts:
        latest = texts[-1]
        earlier = "".join(texts[:-1])
        combined = earlier + latest
        if len(combined) > max_chars:
            overflow = len(combined) - max_chars
            if overflow < len(earlier):
                earlier = "…" + earlier[overflow:]
            else:
                earlier = ""
                if len(latest) > max_chars:
                    latest = "…" + latest[-max_chars:]
    else:
        earlier = ""
        latest = accumulated_text.strip()
        if len(latest) > max_chars:
            latest = "…" + latest[-max_chars:]

    if phase == "recording":
        status = "正在說話…" if vad_speaking else "聆聽中…"
        if model_loading:
            status += "（模型載入中，錄完會自動辨識）"
    elif phase == "waiting_model":
        status = "錄音已保存，模型載入完成後自動辨識"
    elif phase in {"transcribing", "stopping"}:
        status = "正在辨識片段…"
    elif phase == "preview":
        status = "請確認或微調後複製"
    elif phase == "copied":
        status = ""
    elif phase == "empty":
        status = "未偵測到可用內容，已保留原剪貼簿"
    else:
        status = ""
    return earlier, latest, status


SKIP_REASON_LABELS = {
    "short_segment_hallucination": "極短段疑似幻覺",
    "prompt_echo": "回吐提示詞",
    "hesitation_only": "只有「呃」",
}


def skipped_hint(reasons: tuple[str, ...] | list[str]) -> str:
    """One dim line saying segments were dropped this session, e.g. 「略過 1 段（只有「呃」）」.

    The dropped text itself is not shown: it is a hallucination or the prompt echoed back,
    and showing it would read as output (D16, D29, D30).
    """
    if not reasons:
        return ""
    labels = list(dict.fromkeys(SKIP_REASON_LABELS.get(r, "其他") for r in reasons))
    return f"略過 {len(reasons)} 段（{'、'.join(labels)}）"


def idle_button_badge(snap: UIStateSnapshot, handled_text: str | None) -> int:
    """Number of candidate spots in the last result, shown on the 微調 button.

    0 once that result was opened in 微調, or while a new recording runs, so
    the number always refers to text still on the clipboard.
    """
    if snap.recording or snap.transcribing:
        return 0
    text = snap.accumulated_text.strip()
    if not text or text == handled_text:
        return 0
    return sum(len(seg.get("candidates") or []) for seg in snap.live_segments)


def candidate_hint(live_segments: list[dict[str, Any]], *, recording: bool) -> str:
    """「N 處可能聽錯，按「微調」可選」 once recording has stopped and any segment has B9 candidates.

    Shown only when the 微調 button is (not while recording), since that is where they are picked.
    """
    if recording:
        return ""
    n = sum(len(seg.get("candidates") or []) for seg in live_segments)
    return f"{n} 處可能聽錯，按「微調」可選" if n else ""


def candidate_spans(text: str, live_segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Candidate spans of the session's segments, placed in the text being edited."""
    from asr_input.processing.candidates import locate

    return locate(
        text,
        [str(seg.get("text") or "") for seg in live_segments],
        [list(seg.get("candidates") or []) for seg in live_segments],
    )


def _format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    return f"{mins}:{secs:02d}"


class FloatingOverlay:
    """Dual-window non-focus-stealing HUD: slim draggable bar + click-through subtitle."""

    def __init__(
        self,
        bus: UIEventBus,
        actions: UIActions | None = None,
        config: OverlayConfig | None = None,
    ) -> None:
        self._bus = bus
        self._actions = actions or UIActions()
        self._config = config or OverlayConfig()
        self._visibility = OverlayVisibilityController(
            result_hold_sec=self._config.result_hold_sec,
            show_when_loading=self._config.show_when_loading,
        )
        self._wave = WaveformSmoother()

        self._queue: queue.Queue[UIStateSnapshot] = queue.Queue()
        self._unsub: Any = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop_event = threading.Event()
        self._start_error: BaseException | None = None

        self._root: Any = None
        self._hwnd: int | None = None
        self._subtitle_win: Any = None
        self._subtitle_hwnd: int | None = None
        self._latest_snapshot = bus.snapshot
        self._scale = 1.0
        self._hovering = False
        self._leave_after_id: str | None = None
        self._editing = False
        self._pinned = False
        self._mic_canvas: Any = None
        self._mic_handled_text: str | None = None
        self._persistent_idle = False
        self._tick = 0
        self._is_shown = False
        self._subtitle_shown = False
        self._pos_x: int | None = self._config.pos_x
        self._pos_y: int | None = self._config.pos_y
        self._centered_x: bool = self._config.pos_x is None
        self._last_bar_geom: tuple[int, int, int, int] = (0, 0, 272, 36)
        self._last_sub_geom: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._drag_origin: tuple[int, int, int, int] | None = None
        # Menu-driven moves slide instead of jumping, so the eye can follow the
        # bar to its new spot (Harrison 2026-12-12 asked for a small helpful animation).
        self._animate_next_move = False
        self._move_anim: dict[str, Any] | None = None
        self._last_edit_job_id: str | None = None
        self._config_dirty = False
        self._position_dirty = False
        self._subtitle_ghosting = False
        self._ghost_override: bool | None = None
        self._context_popup: Any = None
        self._current_bar_alpha: float = self._compute_target_bar_alpha()
        self._current_sub_alpha: float = self._compute_target_sub_alpha()
        self._last_sub_alpha: float = -1.0
        # Presence multiplies each window's alpha; fades animate it 0 <-> 1.
        # (start_time, from, to, duration) while a fade runs, else None.
        self._bar_presence = 0.0
        self._sub_presence = 0.0
        self._bar_fade: tuple[float, float, float, float] | None = None
        self._sub_fade: tuple[float, float, float, float] | None = None
        self._bar_mapped = False
        self._sub_mapped = False
        self._animate = True

        # Tk widget refs (populated and destroyed inside Tk thread only)
        self._container: Any = None
        self._header: Any = None
        self._grip_lbl: Any = None
        self._dot_canvas: Any = None
        self._dot_id: Any = None
        self._status_lbl: Any = None
        self._wave_canvas: Any = None
        self._wave_bars: list[Any] = []
        self._alert_lbl: Any = None
        self._action_frame: Any = None
        self._slot_frame: Any = None
        self._min_bar_w = 0
        self._btn_cancel: Any = None
        self._btn_copy: Any = None
        self._btn_edit: Any = None
        self._edit_frame: Any = None
        self._edit_text: Any = None
        self._edit_hint: Any = None
        self._edit_candidates: dict[str, list[str]] = {}
        self._edit_btns_frame: Any = None
        self._edit_apply_btn: Any = None
        self._edit_close_btn: Any = None
        self._sub_container: Any = None
        self._sub_earlier_lbl: Any = None
        self._sub_latest_lbl: Any = None
        self._sub_note_lbl: Any = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_shown(self) -> bool:
        return self._is_shown

    @property
    def subtitle_shown(self) -> bool:
        return self._subtitle_shown

    @property
    def last_snapshot(self) -> UIStateSnapshot:
        return self._latest_snapshot

    def _px(self, value: float) -> int:
        """Logical (96 dpi) pixels -> device pixels for the current display."""
        return int(round(value * self._scale))

    def _from_logical(self, value: int | None) -> int | None:
        return None if value is None else self._px(value)

    def _to_logical(self, value: int | None) -> int | None:
        return None if value is None else int(round(value / self._scale))

    def logical_position(self) -> tuple[int | None, int | None]:
        """Current saved-position pair in logical pixels (what callers persist)."""
        x = None if self._centered_x else self._to_logical(self._pos_x)
        return x, self._to_logical(self._pos_y)

    def update_config(self, config: OverlayConfig) -> None:
        self._config = config
        if config.pos_x is not None:
            self._pos_x = self._from_logical(config.pos_x)
            self._centered_x = False
        if config.pos_y is not None:
            self._pos_y = self._from_logical(config.pos_y)
            if config.pos_x is None:
                self._pos_x = None
                self._centered_x = True
        self._visibility.result_hold_sec = max(0.5, float(config.result_hold_sec))
        self._visibility.show_when_loading = config.show_when_loading
        self._config_dirty = True

    def center_horizontally(self) -> None:
        """Align floating bar horizontally to screen center, keeping current vertical pos."""
        self._centered_x = True
        self._pos_x = None
        self._config = replace(self._config, pos_x=None, pos_y=self._to_logical(self._pos_y))
        self._position_dirty = True

    def dock_top_center(self) -> None:
        """Dock floating bar at top-center of the work area (subtitle flips below)."""
        work_t = 0
        if self._root is not None and not self._config.headless:
            try:
                sw = self._root.winfo_screenwidth()
                sh = self._root.winfo_screenheight()
                _, work_t, _, _ = get_work_area(sw, sh)
            except Exception:
                work_t = 0
        y = work_t + self._px(12) if self._root is not None else self._px(16)
        self._centered_x = True
        self._pos_x = None
        self._pos_y = y
        self._config = replace(self._config, pos_x=None, pos_y=self._to_logical(y))
        self._position_dirty = True

    def dock_bottom_center(self) -> None:
        """Dock floating bar at bottom-center of the work area (subtitle flips above)."""
        h = max(self._px(34), self._last_bar_geom[3])
        y = self._px(800)
        if self._root is not None and not self._config.headless:
            try:
                sw = self._root.winfo_screenwidth()
                sh = self._root.winfo_screenheight()
                _, _, _, work_b = get_work_area(sw, sh)
                y = work_b - h - self._px(10)
            except Exception:
                pass
        self._centered_x = True
        self._pos_x = None
        self._pos_y = y
        self._config = replace(self._config, pos_x=None, pos_y=self._to_logical(y))
        self._position_dirty = True

    def reset_position(self) -> None:
        """Reset floating bar back to the default top-center position."""
        self._pos_x = None
        self._pos_y = None
        self._centered_x = True
        self._config = replace(self._config, pos_x=None, pos_y=None)
        self._position_dirty = True

    def set_subtitle_ghosting(self, value: bool | None) -> None:
        """Force Hover-to-Ghost subtitle fade (`True`/`False`) or return to pointer polling (`None`)."""
        self._ghost_override = value
        if value is not None:
            self._subtitle_ghosting = bool(value)
        self._update_window_alphas()

    def start(self, *, timeout: float = 5.0) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._ready.clear()
        self._start_error = None
        self._unsub = self._bus.subscribe(
            self._enqueue_snapshot,
            include_levels=True,
            emit_initial=True,
        )
        self._thread = threading.Thread(
            target=self._run_tk_loop,
            name="asr-floating-overlay",
            daemon=True,
        )
        self._thread.start()
        self._ready.wait(timeout=timeout)
        if self._start_error is not None:
            raise RuntimeError("FloatingOverlay failed to start") from self._start_error

    def stop(self, *, timeout: float = 3.0) -> None:
        self._stop_event.set()
        if self._unsub is not None:
            try:
                self._unsub()
            except Exception:
                pass
            self._unsub = None
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
        self._thread = None

    def _enqueue_snapshot(self, snapshot: UIStateSnapshot) -> None:
        self._queue.put(snapshot)

    def _run_tk_loop(self) -> None:
        import tkinter as tk

        try:
            root = tk.Tk()
            self._root = root
            root.withdraw()
            # 1.0 in a DPI-unaware process (Windows virtualizes to 96 dpi).
            self._scale = max(1.0, float(root.winfo_fpixels("1i")) / 96.0)
            self._animate = (not self._config.headless) and animations_enabled()
            self._pos_x = self._from_logical(self._config.pos_x)
            self._pos_y = self._from_logical(self._config.pos_y)
            root.overrideredirect(True)
            root.attributes("-topmost", True)

            subtitle_win = tk.Toplevel(root)
            self._subtitle_win = subtitle_win
            subtitle_win.withdraw()
            subtitle_win.overrideredirect(True)
            subtitle_win.attributes("-topmost", True)

            self._build_widgets(root, subtitle_win, tk)
            self._measure_min_bar_width()
            self._apply_theme_and_style(apply_win32=False)
            root.update_idletasks()
            subtitle_win.update_idletasks()
            self._hwnd = get_root_hwnd(root)
            self._subtitle_hwnd = get_root_hwnd(subtitle_win)
            if not self._config.headless:
                self._apply_win32_styles()
            self._position_window()
            self._ready.set()
            root.after(33, self._poll_tick)
            root.mainloop()
        except BaseException as exc:
            self._start_error = exc
            self._ready.set()
        finally:
            self._clear_widget_refs()
            self._root = None
            self._hwnd = None
            self._subtitle_win = None
            self._subtitle_hwnd = None
            self._mic_canvas = None

    # --- Mic cell in the bar --------------------------------------------

    def _button_colors(self, kind: str, palette: dict[str, Any]) -> dict[str, str]:
        """Colours of the bar's rounded buttons. 取消 is a plain button with red text
        that fills red only on hover; the mic fills red while recording, so the bar
        carries one red block at most (before 2026-12-12 the dot, the mic glyph and
        a maroon 取消 block were three reds side by side)."""
        base = {
            "outer": palette["bg"],
            "bg": palette["btn_bg"],
            "fg": palette["text"],
            "hover_bg": palette["btn_hover"],
            "hover_fg": palette["text"],
        }
        if kind == "cancel":
            base.update(
                fg=palette["cancel_text"],
                hover_bg=palette["cancel_bg"],
                hover_fg=palette["cancel_fg"],
            )
        elif kind == "mic_rec":
            base.update(
                bg=palette["rec_bg"],
                fg="#FFFFFF",
                hover_bg=palette["rec_hover"],
                hover_fg="#FFFFFF",
            )
        return base

    def _button_radius(self) -> float:
        return self._px(BUTTON_RADIUS[resolve_style(self._config.style)])

    def _size_action_slot(self) -> None:
        """Fix the slot to the widest button set it ever holds: 複製 + 「微調 99」."""
        gap = self._px(BUTTON_GAP)
        self._btn_edit.set_text("微調 99")
        widest = max(
            self._btn_cancel.winfo_reqwidth(),
            self._btn_copy.winfo_reqwidth() + gap + self._btn_edit.winfo_reqwidth(),
        )
        self._btn_edit.set_text("微調")
        self._slot_frame.configure(width=widest, height=self._px(BUTTON_HEIGHT))
        self._slot_frame.pack_propagate(False)

    def _measure_min_bar_width(self) -> None:
        """Width of the widest header (status + waveform + mic + slot), measured on
        this machine's fonts and DPI; the bar is never narrower, so states with the
        waveform do not push the right-side buttons (fonts differ by DPI, so a fixed
        BAR_WIDTH alone was 380 on one setup and needed 400 on another)."""
        self._header.update_idletasks()
        parts = [
            self._grip_lbl.winfo_reqwidth() + self._px(GRIP_LEFT_PAD + 4),
            self._dot_canvas.winfo_reqwidth() + self._px(5),
            self._status_lbl.winfo_reqwidth(),
            self._wave_canvas.winfo_reqwidth() + self._px(12),
            self._action_frame.winfo_reqwidth() + self._px(6),
        ]
        self._min_bar_w = sum(parts) + 2 * int(self._container.cget("padx")) + 2

    def _update_mic_cell(self, snap: UIStateSnapshot) -> None:
        if self._mic_canvas is None:
            return
        palette = resolve_theme(self._config.theme)
        # Filled red while recording: the same button stops it.
        self._mic_canvas.set_colors(
            **self._button_colors("mic_rec" if snap.recording else "plain", palette)
        )

    def _on_mic_click(self) -> None:
        # Opening or closing the microphone takes 0.2-0.5s; keep the Tk thread free.
        threading.Thread(
            target=lambda: self._actions.dispatch("toggle_recording"), daemon=True
        ).start()

    def _on_mic_badge_click(self) -> None:
        """Open 微調 on the last result (bar button or the right-click menu)."""
        self._mic_handled_text = self._latest_snapshot.accumulated_text.strip()
        self._on_click_edit()

    def _clear_widget_refs(self) -> None:
        self._container = None
        self._header = None
        self._grip_lbl = None
        self._dot_canvas = None
        self._dot_id = None
        self._status_lbl = None
        self._wave_canvas = None
        self._wave_bars = []
        self._alert_lbl = None
        self._action_frame = None
        self._slot_frame = None
        self._btn_cancel = None
        self._btn_copy = None
        self._btn_edit = None
        self._context_popup = None
        self._edit_frame = None
        self._edit_text = None
        self._edit_hint = None
        self._edit_btns_frame = None
        self._edit_apply_btn = None
        self._edit_close_btn = None
        self._sub_container = None
        self._sub_earlier_lbl = None
        self._sub_latest_lbl = None
        self._sub_note_lbl = None

    def _bind_drag(self, widget) -> None:
        widget.bind("<ButtonPress-1>", self._on_drag_start)
        widget.bind("<B1-Motion>", self._on_drag_motion)
        widget.bind("<ButtonRelease-1>", self._on_drag_end)
        widget.bind("<Button-3>", self._on_context_menu)

    def _build_widgets(self, root, subtitle_win, tk) -> None:
        palette = resolve_theme(self._config.theme)
        inset = self._px(BAR_INSET[resolve_style(self._config.style)])
        self._container = tk.Frame(root, bg=palette["bg"], padx=inset, pady=inset)
        self._container.pack(fill="both", expand=True, padx=1, pady=1)
        self._bind_drag(self._container)

        root.bind("<Enter>", self._on_bar_enter)
        root.bind("<Leave>", self._on_bar_leave)

        # --- Header row ---
        self._header = tk.Frame(self._container, bg=palette["bg"])
        self._header.pack(fill="x")
        self._bind_drag(self._header)

        self._grip_lbl = tk.Label(
            self._header,
            text="⋮⋮",
            bg=palette["bg"],
            fg=palette["dim"],
            font=("Microsoft JhengHei UI", 8),
            cursor="fleur",
        )
        self._grip_lbl.pack(side="left", padx=(self._px(GRIP_LEFT_PAD), self._px(4)))
        self._bind_drag(self._grip_lbl)
        self._grip_lbl.bind("<Double-Button-1>", lambda _e: self._on_menu_center_h())

        self._dot_canvas = tk.Canvas(
            self._header,
            width=self._px(10),
            height=self._px(10),
            bg=palette["bg"],
            highlightthickness=0,
            cursor="fleur",
        )
        self._dot_canvas.pack(side="left", padx=(0, self._px(5)))
        self._dot_id = self._dot_canvas.create_oval(
            self._px(1), self._px(1), self._px(9), self._px(9), fill="#607D8B", outline=""
        )
        self._bind_drag(self._dot_canvas)

        self._status_lbl = tk.Label(
            self._header,
            text="錄音就緒",
            bg=palette["bg"],
            fg=palette["text"],
            font=("Microsoft JhengHei UI", 9, "bold"),
            width=STATUS_WIDTH_CHARS,
            anchor="w",
            cursor="fleur",
        )
        self._status_lbl.pack(side="left")
        self._bind_drag(self._status_lbl)
        self._status_lbl.bind("<Double-Button-1>", lambda _e: self._on_menu_center_h())

        self._wave_canvas = tk.Canvas(
            self._header,
            width=self._px(WAVEFORM_BAR_COUNT * 4 + 4),
            height=self._px(16),
            bg=palette["bg"],
            highlightthickness=0,
            cursor="fleur",
        )
        self._wave_canvas.pack(side="left", padx=(self._px(8), self._px(4)))
        self._wave_bars = []
        for idx in range(WAVEFORM_BAR_COUNT):
            x0 = self._px(2 + idx * 4)
            bar = self._wave_canvas.create_rectangle(
                x0, self._px(7), x0 + self._px(2), self._px(10), fill="#43A047", outline=""
            )
            self._wave_bars.append(bar)
        self._bind_drag(self._wave_canvas)

        # Right side: [slot][mic]. The mic is always there, so it sits at the right
        # edge (Harrison 2026-12-12:「它是一個會持續存在的嘛，所以它應該要靠右邊嘛」);
        # the slot has a fixed size and its buttons hug the mic from the right, so
        # neither the mic nor the bar width moves between states (before 2026-12-12
        # the mic jumped by up to 107px; Harrison:「現在麥克風會動的話點錯的機率會有問題」).
        self._action_frame = tk.Frame(self._header, bg=palette["bg"])
        self._action_frame.pack(side="right", padx=(self._px(6), 0))
        self._slot_frame = tk.Frame(self._action_frame, bg=palette["bg"])

        from asr_input.ui.round_button import RoundButton

        btn_kw = {
            "height": self._px(BUTTON_HEIGHT),
            "scale": self._scale,
            "radius": self._button_radius(),
            "font": BUTTON_FONT,
            "padx": self._px(BUTTON_PADX),
        }
        self._btn_cancel = RoundButton(
            self._slot_frame,
            text="取消",
            command=self._on_click_cancel,
            colors=self._button_colors("cancel", palette),
            **btn_kw,
        )
        self._btn_copy = RoundButton(
            self._slot_frame,
            text="複製",
            command=self._on_click_copy,
            colors=self._button_colors("plain", palette),
            **btn_kw,
        )
        self._btn_edit = RoundButton(
            self._slot_frame,
            text="微調",
            command=self._on_mic_badge_click,
            colors=self._button_colors("plain", palette),
            **btn_kw,
        )
        for btn in (self._btn_cancel, self._btn_copy, self._btn_edit):
            btn.bind("<Button-3>", self._on_context_menu)
        # Mic button: same filled look as the others, square, so recording can be
        # started and stopped with the mouse.
        self._mic_canvas = RoundButton(
            self._action_frame,
            icon="mic",
            command=self._on_mic_click,
            colors=self._button_colors("plain", palette),
            width=self._px(BUTTON_HEIGHT),
            **btn_kw,
        )
        self._mic_canvas.bind("<Button-3>", self._on_context_menu)
        self._mic_canvas.pack(side="right")
        self._size_action_slot()
        self._slot_frame.pack(side="right", padx=(0, self._px(BUTTON_GAP)))

        # --- Alert banner (hidden unless warning/error) ---
        self._alert_lbl = tk.Label(
            self._container,
            text="",
            bg=palette["warn_bg"],
            fg=palette["warn_fg"],
            font=("Microsoft JhengHei UI", 8),
            anchor="w",
            padx=self._px(8),
            pady=self._px(3),
            wraplength=self._px(max(240, self._config.max_width - 36)),
            justify="left",
            cursor="fleur",
        )
        self._bind_drag(self._alert_lbl)

        # --- Inline quick-edit / preview box ---
        self._edit_frame = tk.Frame(
            self._container, bg=palette["surface"], padx=self._px(8), pady=self._px(7)
        )
        self._edit_hint = tk.Label(
            self._edit_frame,
            text=self.EDIT_HINT,
            bg=palette["surface"],
            fg=palette["dim"],
            font=("Microsoft JhengHei UI", 8),
            anchor="w",
        )
        self._edit_hint.pack(fill="x", pady=(0, self._px(4)))
        self._edit_text = tk.Text(
            self._edit_frame,
            bg=palette["edit_bg"],
            fg=palette["text"],
            insertbackground=palette["text"],
            font=("Microsoft JhengHei UI", 10),
            wrap="word",
            height=4,
            width=44,
            bd=1,
            relief="solid",
            highlightthickness=1,
            highlightbackground=palette["edit_border"],
            highlightcolor="#5C6BC0",
            padx=self._px(6),
            pady=self._px(5),
        )
        self._edit_text.pack(fill="both", expand=True)
        self._edit_text.bind("<Control-Return>", lambda _e: self._commit_inline_edit())
        self._edit_text.bind("<Escape>", lambda _e: self._cancel_inline_edit())

        self._edit_btns_frame = tk.Frame(self._edit_frame, bg=palette["surface"])
        self._edit_btns_frame.pack(fill="x", pady=(self._px(6), 0))
        self._edit_apply_btn = tk.Button(
            self._edit_btns_frame,
            text="套用並複製",
            command=self._commit_inline_edit,
            bg="#3B82F6",
            fg="#FFFFFF",
            activebackground="#2563EB",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=self._px(10),
            pady=self._px(3),
            font=("Microsoft JhengHei UI", 9, "bold"),
            cursor="hand2",
        )
        self._edit_apply_btn.pack(side="right", padx=(self._px(6), 0))
        self._edit_close_btn = tk.Button(
            self._edit_btns_frame,
            text="關閉",
            command=self._cancel_inline_edit,
            bg=palette["bg"],
            fg=palette["text"],
            activebackground=palette["btn_hover"],
            activeforeground=palette["text"],
            relief="flat",
            bd=0,
            padx=self._px(9),
            pady=self._px(3),
            font=("Microsoft JhengHei UI", 9),
            cursor="hand2",
        )
        self._edit_close_btn.pack(side="right")

        # --- Separate click-through subtitle window ---
        wrap_px = self._subtitle_wrap_px()
        self._sub_container = tk.Frame(
            subtitle_win, bg=palette["sub_bg"], padx=self._px(SUBTITLE_PADX), pady=self._px(8)
        )
        self._sub_container.pack(fill="both", expand=True, padx=1, pady=1)
        self._sub_earlier_lbl = tk.Label(
            self._sub_container,
            text="",
            bg=palette["sub_bg"],
            fg=palette["earlier"],
            font=("Microsoft JhengHei UI", 9),
            justify="left",
            anchor="w",
            wraplength=wrap_px,
        )
        self._sub_latest_lbl = tk.Label(
            self._sub_container,
            text="",
            bg=palette["sub_bg"],
            fg=palette["latest"],
            font=("Microsoft JhengHei UI", 10),
            justify="left",
            anchor="w",
            wraplength=wrap_px,
        )
        self._sub_latest_lbl.pack(fill="x", anchor="w")
        self._sub_note_lbl = tk.Label(
            self._sub_container,
            text="",
            bg=palette["sub_bg"],
            fg=palette["status"],
            font=("Microsoft JhengHei UI", 8),
            justify="left",
            anchor="w",
            wraplength=wrap_px,
        )

    def _subtitle_wrap_px(self) -> int:
        # Fixed text column: subtitle width minus horizontal padding and the 1px border.
        return self._px(SUBTITLE_WIDTH - 2 * SUBTITLE_PADX - 2)

    def _apply_win32_styles(self) -> None:
        if self._config.headless:
            return
        palette = resolve_theme(self._config.theme)
        style = resolve_style(self._config.style)
        dark_mode = bool(palette["dark_mode"])
        if self._hwnd:
            apply_overlay_window_styles(
                self._hwnd,
                focusable=self._editing,
                click_through=False,
                dark_mode=dark_mode,
                round_small=(style == "bar"),
            )
        if self._subtitle_hwnd:
            apply_overlay_window_styles(
                self._subtitle_hwnd,
                focusable=False,
                click_through=bool(self._config.click_through_subtitle),
                dark_mode=dark_mode,
                round_small=False,
            )

    def _compute_target_bar_alpha(self) -> float:
        palette = resolve_theme(self._config.theme)
        if self._hovering or self._editing or self._context_popup is not None:
            bar_alpha = float(self._config.hover_opacity)
        elif self._persistent_idle:
            bar_alpha = float(self._config.idle_opacity)
        else:
            bar_alpha = float(self._config.opacity) * float(palette["bar_alpha_scale"])
        return max(0.20, min(1.0, bar_alpha))

    def _compute_target_sub_alpha(self) -> float:
        if self._subtitle_ghosting and self._config.hover_ghost_subtitle:
            return max(0.06, min(0.35, float(self._config.subtitle_ghost_opacity)))
        palette = resolve_theme(self._config.theme)
        return max(
            0.25,
            min(1.0, float(self._config.subtitle_opacity) * float(palette["sub_alpha_scale"])),
        )

    def _start_fade(self, window: str, to: float) -> None:
        """Animate `bar`/`sub` presence toward `to` (1 shown, 0 hidden)."""
        current = self._bar_presence if window == "bar" else self._sub_presence
        if not self._animate or abs(to - current) < 1e-3:
            fade = None
            current = to
        else:
            base = FADE_IN_SEC if to > current else FADE_OUT_SEC
            fade = (time.monotonic(), current, to, base * abs(to - current))
        if window == "bar":
            self._bar_presence, self._bar_fade = current, fade
        else:
            self._sub_presence, self._sub_fade = current, fade
        if fade is None and to == 0.0:
            self._unmap(window)

    def _step_fades(self) -> bool:
        """Advance running fades; return True while any is still running."""
        now = time.monotonic()
        running = False
        for window in ("bar", "sub"):
            fade = self._bar_fade if window == "bar" else self._sub_fade
            if fade is None:
                continue
            t0, start, end, duration = fade
            t = 1.0 if duration <= 0 else min(1.0, (now - t0) / duration)
            # Entering decelerates (ease-out cubic); leaving accelerates (ease-in quad).
            eased = 1.0 - (1.0 - t) ** 3 if end > start else t * t
            value = start + (end - start) * eased
            if t >= 1.0:
                value, fade = end, None
            else:
                running = True
            if window == "bar":
                self._bar_presence, self._bar_fade = value, fade
            else:
                self._sub_presence, self._sub_fade = value, fade
            if fade is None and end == 0.0:
                self._unmap(window)
        return running

    def _unmap(self, window: str) -> None:
        if self._config.headless:
            return
        if window == "bar" and self._root is not None and self._bar_mapped:
            self._bar_mapped = False
            self._root.withdraw()
        elif window == "sub" and self._subtitle_win is not None and self._sub_mapped:
            self._sub_mapped = False
            self._subtitle_win.withdraw()

    def _update_window_alphas(self, *, immediate: bool = False) -> None:
        if self._root is None:
            return
        target_bar = self._compute_target_bar_alpha()
        if immediate:
            self._current_bar_alpha = target_bar
        else:
            diff = target_bar - self._current_bar_alpha
            if abs(diff) < 0.008:
                self._current_bar_alpha = target_bar
            else:
                self._current_bar_alpha += diff * 0.45
        try:
            self._root.attributes("-alpha", round(self._current_bar_alpha * self._bar_presence, 3))
        except Exception:
            pass

        target_sub = self._compute_target_sub_alpha()
        if immediate:
            self._current_sub_alpha = target_sub
        else:
            sub_diff = target_sub - self._current_sub_alpha
            if abs(sub_diff) < 0.008:
                self._current_sub_alpha = target_sub
            else:
                ease = 0.45 if sub_diff < 0 else 0.35
                self._current_sub_alpha += sub_diff * ease
        sub_alpha = self._current_sub_alpha * self._sub_presence
        if self._subtitle_win is not None and (
            immediate or abs(sub_alpha - self._last_sub_alpha) >= 0.004
        ):
            self._last_sub_alpha = sub_alpha
            try:
                self._subtitle_win.attributes("-alpha", round(sub_alpha, 3))
            except Exception:
                pass

    def _apply_theme_and_style(self, *, apply_win32: bool = True) -> None:
        if self._root is None or self._container is None:
            return
        palette = resolve_theme(self._config.theme)
        style = resolve_style(self._config.style)

        self._root.configure(bg=palette["border"])
        self._container.configure(
            bg=palette["bg"],
            # Same inset on the right as on top and bottom, so the mic sits evenly
            # in the bar's corner; the left side adds GRIP_LEFT_PAD before the grip.
            padx=self._px(BAR_INSET[style]),
            pady=self._px(BAR_INSET[style]),
        )
        # A Frame does not re-request its size when only its padding changes; re-pack
        # a child so the bar's requested width follows the new inset.
        self._header.pack_configure(fill="x")
        self._measure_min_bar_width()
        self._header.configure(bg=palette["bg"])
        self._grip_lbl.configure(bg=palette["bg"], fg=palette["dim"])
        self._dot_canvas.configure(bg=palette["bg"])
        self._status_lbl.configure(bg=palette["bg"], fg=palette["text"])
        self._wave_canvas.configure(bg=palette["bg"])
        self._action_frame.configure(bg=palette["bg"])
        self._slot_frame.configure(bg=palette["bg"])
        self._alert_lbl.configure(wraplength=self._px(max(220, self._config.max_width - 36)))

        radius = self._button_radius()
        for btn, kind in (
            (self._btn_cancel, "cancel"),
            (self._btn_copy, "plain"),
            (self._btn_edit, "plain"),
        ):
            btn.set_radius(radius)
            btn.set_colors(**self._button_colors(kind, palette))
        self._mic_canvas.set_radius(radius)
        self._update_mic_cell(self._latest_snapshot)

        self._edit_frame.configure(bg=palette["surface"])
        self._edit_hint.configure(bg=palette["surface"], fg=palette["dim"])
        self._edit_text.configure(
            bg=palette["edit_bg"],
            fg=palette["text"],
            insertbackground=palette["text"],
            highlightbackground=palette["edit_border"],
        )
        self._edit_btns_frame.configure(bg=palette["surface"])
        self._edit_close_btn.configure(
            bg=palette["bg"],
            fg=palette["text"],
            activebackground=palette["btn_hover"],
            activeforeground=palette["text"],
        )

        if self._subtitle_win is not None and self._sub_container is not None:
            wrap_px = self._subtitle_wrap_px()
            self._subtitle_win.configure(bg=palette["sub_border"])
            self._sub_container.configure(bg=palette["sub_bg"])
            if self._sub_earlier_lbl is not None:
                self._sub_earlier_lbl.configure(
                    bg=palette["sub_bg"], fg=palette["earlier"], wraplength=wrap_px
                )
            if self._sub_latest_lbl is not None:
                self._sub_latest_lbl.configure(
                    bg=palette["sub_bg"], fg=palette["latest"], wraplength=wrap_px
                )
            if self._sub_note_lbl is not None:
                self._sub_note_lbl.configure(
                    bg=palette["sub_bg"], fg=palette["status"], wraplength=wrap_px
                )

        self._update_window_alphas(immediate=True)
        if apply_win32 and not self._config.headless:
            self._apply_win32_styles()

    def _position_window(self) -> None:
        if self._root is None or self._drag_origin is not None:
            return
        self._root.update_idletasks()
        # Fixed width; grows only if the content truly cannot fit (e.g. a very long
        # warning banner), and never beyond `max_width`.
        fixed_w = max(self._px(BAR_WIDTH), self._min_bar_w)
        max_w = max(fixed_w, self._px(self._config.max_width))
        w = max(fixed_w, min(max_w, self._root.winfo_reqwidth()))
        h = max(self._px(34), self._root.winfo_reqheight())
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        work_l, work_t, work_r, work_b = (
            (0, 0, sw, sh) if self._config.headless else get_work_area(sw, sh)
        )
        area_w = max(1, work_r - work_l)
        area_h = max(1, work_b - work_t)

        old_x, old_y, old_w, old_h = self._last_bar_geom
        if self._pos_y is not None:
            anchor_y = self._pos_y
            if old_h > 0 and old_h != h and (old_y + old_h / 2.0) >= (work_t + area_h / 2.0):
                anchor_y = old_y + old_h - h
        else:
            # Default: top-center. At the bottom the bar covered the text boxes of
            # most apps (Harrison 2026-12-07 moved it to top-center and kept it there).
            anchor_y = work_t + self._px(12)

        if self._centered_x or self._pos_x is None:
            anchor_x = work_l + (area_w - w) // 2
        else:
            anchor_x = self._pos_x
            if old_w > 0 and old_w != w:
                anchor_x = old_x + (old_w - w) // 2

        rel_x, rel_y = clamp_to_work_area(
            anchor_x - work_l, anchor_y - work_t, w, h, area_w, area_h, margin=self._px(12)
        )
        x, y = work_l + rel_x, work_t + rel_y
        if self._centered_x:
            self._pos_x = None
        else:
            self._pos_x = x
        if self._pos_y is not None:
            self._pos_y = y

        if self._move_anim is not None:
            self._move_anim["to"] = (x, y)
            self._move_anim["size"] = (w, h)
            return
        animate = self._animate_next_move
        self._animate_next_move = False
        if (
            animate
            and not self._config.headless
            and self._is_shown
            and old_w > 0
            and max(abs(x - old_x), abs(y - old_y)) > self._px(4)
        ):
            self._move_anim = {
                "from": (old_x, old_y),
                "to": (x, y),
                "size": (w, h),
                "t0": time.monotonic(),
            }
            self._step_move_anim()
            return

        self._last_bar_geom = (x, y, w, h)
        self._root.geometry(f"{w}x{h}+{x}+{y}")
        self._position_subtitle_window()

    MOVE_ANIM_SEC = 0.22

    def _step_move_anim(self) -> None:
        anim = self._move_anim
        if anim is None or self._root is None:
            return
        t = min(1.0, (time.monotonic() - anim["t0"]) / self.MOVE_ANIM_SEC)
        ease = 1.0 - (1.0 - t) ** 3
        (fx, fy), (tx, ty), (w, h) = anim["from"], anim["to"], anim["size"]
        x = round(fx + (tx - fx) * ease)
        y = round(fy + (ty - fy) * ease)
        self._last_bar_geom = (x, y, w, h)
        self._root.geometry(f"{w}x{h}+{x}+{y}")
        self._position_subtitle_window()
        if t < 1.0:
            self._root.after(15, self._step_move_anim)
        else:
            self._move_anim = None

    def _position_subtitle_window(self) -> None:
        if self._root is None or self._subtitle_win is None or not self._subtitle_shown:
            return
        self._subtitle_win.update_idletasks()
        bar_x, bar_y, bar_w, bar_h = self._last_bar_geom
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        work_l, work_t, work_r, work_b = (
            (0, 0, sw, sh) if self._config.headless else get_work_area(sw, sh)
        )
        area_w = max(1, work_r - work_l)
        area_h = max(1, work_b - work_t)
        # Fixed width so switching segments only changes the height, never the width.
        comp_w = min(self._px(SUBTITLE_WIDTH), max(1, area_w - self._px(24)))
        comp_h = max(self._px(30), self._subtitle_win.winfo_reqheight())
        sx_rel, sy_rel = compute_companion_position(
            bar_x - work_l,
            bar_y - work_t,
            bar_w,
            bar_h,
            comp_w,
            comp_h,
            area_w,
            area_h,
            gap=self._px(6),
            margin=self._px(12),
            prefer=self._config.subtitle_position,
        )
        sx, sy = work_l + sx_rel, work_t + sy_rel
        self._last_sub_geom = (sx, sy, comp_w, comp_h)
        self._subtitle_win.geometry(f"{comp_w}x{comp_h}+{sx}+{sy}")

    def _poll_tick(self) -> None:
        if self._stop_event.is_set() or self._root is None:
            if self._root is not None:
                self._close_context_menu()
                self._root.quit()
                self._root.destroy()
            return

        if self._config_dirty:
            self._config_dirty = False
            self._apply_theme_and_style(apply_win32=True)
            self._render_snapshot(self._latest_snapshot)

        if self._position_dirty:
            self._position_dirty = False
            self._position_window()

        changed = False
        while True:
            try:
                snap = self._queue.get_nowait()
                self._latest_snapshot = snap
                changed = True
            except queue.Empty:
                break

        self._tick += 1
        snap = self._latest_snapshot
        if changed:
            if snap.phase == "preview" and snap.pending_preview is not None:
                preview_job = snap.pending_preview.get("job_id")
                if not self._editing or preview_job != self._last_edit_job_id:
                    self._enter_inline_edit(
                        str(snap.pending_preview.get("text") or snap.accumulated_text),
                        job_id=preview_job,
                    )
            self._render_snapshot(snap)

        if self._subtitle_shown and self._config.hover_ghost_subtitle and self._root is not None:
            if self._ghost_override is not None:
                self._subtitle_ghosting = bool(self._ghost_override)
            elif not self._config.headless:
                try:
                    px, py = self._root.winfo_pointerxy()
                    self._subtitle_ghosting = is_pointer_in_rect(
                        px, py, self._last_sub_geom, margin=self._px(14)
                    )
                except Exception:
                    pass
        else:
            self._subtitle_ghosting = False

        self._animate_wave(snap)
        self._apply_visibility(snap)
        fading = self._step_fades()
        self._update_mic_cell(snap)
        self._update_window_alphas()
        if self._root is not None:
            self._root.after(15 if fading else 33, self._poll_tick)

    def _render_snapshot(self, snap: UIStateSnapshot) -> None:
        if self._root is None or self._status_lbl is None:
            return
        palette = resolve_theme(self._config.theme)
        color = PHASE_COLORS.get(snap.phase, "#607D8B")
        if snap.recording and snap.transcribing:
            color = "#FB8C00"
        if self._dot_canvas is not None and self._dot_id is not None:
            self._dot_canvas.itemconfigure(self._dot_id, fill=color)

        if snap.recording and snap.phase not in {"copied", "empty", "preview"}:
            parts = ["錄音", _format_elapsed(snap.capture_elapsed_sec)]
            if snap.vad_segment_count:
                parts.append(f"{snap.vad_segment_count}段")
        else:
            parts = [PHASE_TITLES.get(snap.phase, snap.phase)]
            if (
                snap.phase in {"loading", "starting", "waiting_model"}
                and snap.model_load_elapsed_sec > 0
            ):
                parts.append(f"{snap.model_load_elapsed_sec:.0f}s")
            elif snap.phase == "copied" and snap.accumulated_text.strip():
                parts.append(f"{len(snap.accumulated_text.strip())}字")
        self._status_lbl.configure(text=" · ".join(parts))

        # The waveform only carries information while audio or ASR is live. After a
        # result it would be a row of static dots, and dropping it leaves room for
        # the copy/edit buttons so the fixed bar width still fits.
        wave_live = snap.phase in WAVE_LIVE_PHASES
        if wave_live and not self._wave_canvas.winfo_manager():
            self._wave_canvas.pack(
                side="left", padx=(self._px(8), self._px(4)), after=self._status_lbl
            )
        elif not wave_live and self._wave_canvas.winfo_manager():
            self._wave_canvas.pack_forget()

        # Action buttons stay constant across hover so bar width never jumps
        # The mic and the slot stay packed; only the slot's contents change.
        for btn in (self._btn_cancel, self._btn_copy, self._btn_edit):
            btn.pack_forget()

        # Packed from the right, next to the mic: [複製][微調][mic], [取消][mic].
        if snap.recording and snap.phase not in {"copied", "empty", "preview"}:
            self._btn_cancel.pack(side="right")
        elif snap.accumulated_text.strip() and not self._editing:
            n = idle_button_badge(snap, self._mic_handled_text)
            self._btn_edit.set_text(f"微調 {n}" if n else "微調")
            self._btn_edit.pack(side="right")
            self._btn_copy.pack(side="right", padx=(0, self._px(BUTTON_GAP)))

        # Warning / error banner
        if snap.error:
            self._alert_lbl.configure(
                text=f"⚠ {snap.error}", bg=palette["err_bg"], fg=palette["err_fg"]
            )
            self._alert_lbl.pack(fill="x", pady=(self._px(5), 0))
        elif snap.warning:
            self._alert_lbl.configure(
                text=f"⚠ {snap.warning}", bg=palette["warn_bg"], fg=palette["warn_fg"]
            )
            self._alert_lbl.pack(fill="x", pady=(self._px(5), 0))
        else:
            self._alert_lbl.pack_forget()

        # Inline editor vs click-through subtitle window
        want_subtitle = False
        if self._editing:
            self._edit_frame.pack(fill="both", expand=True, pady=(self._px(6), 0))
        else:
            self._edit_frame.pack_forget()
            if self._config.show_subtitle and self._sub_latest_lbl is not None:
                earlier, latest, status = format_subtitle_lines(
                    snap.live_segments,
                    snap.accumulated_text,
                    phase=snap.phase,
                    vad_speaking=snap.vad_speaking,
                    model_loading=_model_not_ready(snap),
                )
                has_text = bool(earlier or latest)
                if has_text or _status_only_subtitle(snap):
                    want_subtitle = True
                    if has_text:
                        earlier_disp, latest_disp = clamp_subtitle_parts(earlier, latest)
                        latest_fg = palette["latest"]
                    else:
                        earlier_disp, latest_disp = "", status
                        latest_fg = palette["status"]

                    if self._sub_earlier_lbl is not None:
                        self._sub_earlier_lbl.pack_forget()
                    self._sub_latest_lbl.pack_forget()

                    if earlier_disp and self._sub_earlier_lbl is not None:
                        self._sub_earlier_lbl.configure(text=earlier_disp, fg=palette["earlier"])
                        self._sub_earlier_lbl.pack(fill="x", anchor="w", pady=(0, self._px(2)))
                    elif self._sub_earlier_lbl is not None:
                        self._sub_earlier_lbl.configure(text="")

                    self._sub_latest_lbl.configure(text=latest_disp, fg=latest_fg)
                    self._sub_latest_lbl.pack(fill="x", anchor="w")

                    note = "；".join(
                        x
                        for x in (
                            skipped_hint(snap.rejected_reasons),
                            candidate_hint(
                                list(snap.live_segments),
                                recording=snap.recording
                                and snap.phase not in {"copied", "empty", "preview"},
                            ),
                        )
                        if x
                    )
                    if self._sub_note_lbl is not None:
                        self._sub_note_lbl.pack_forget()
                        if note:
                            self._sub_note_lbl.configure(text=note, fg=palette["status"])
                            self._sub_note_lbl.pack(fill="x", anchor="w", pady=(self._px(2), 0))

        self._sync_subtitle_visibility(want_subtitle=want_subtitle)
        self._position_window()

    def _sync_subtitle_visibility(self, *, want_subtitle: bool | None = None) -> None:
        if want_subtitle is None:
            earlier, latest, _ = format_subtitle_lines(
                self._latest_snapshot.live_segments,
                self._latest_snapshot.accumulated_text,
                phase=self._latest_snapshot.phase,
                vad_speaking=self._latest_snapshot.vad_speaking,
            )
            want_subtitle = (
                bool(self._config.show_subtitle)
                and not self._editing
                and (bool(earlier or latest) or _status_only_subtitle(self._latest_snapshot))
            )
        should_show = bool(
            self._is_shown
            and want_subtitle
            and self._config.show_subtitle
            and not self._persistent_idle
        )
        if should_show != self._subtitle_shown:
            self._subtitle_shown = should_show
            if self._subtitle_win is not None and not self._config.headless:
                if should_show:
                    self._current_sub_alpha = self._compute_target_sub_alpha()
                    if not self._sub_mapped:
                        self._sub_presence = 0.0
                        self._last_sub_alpha = 0.0
                        try:
                            self._subtitle_win.attributes("-alpha", 0.0)
                        except Exception:
                            pass
                        self._position_subtitle_window()
                        self._subtitle_win.deiconify()
                        self._sub_mapped = True
                        self._apply_win32_styles()
                    else:
                        self._position_subtitle_window()
                    self._start_fade("sub", 1.0)
                else:
                    self._start_fade("sub", 0.0)
                    self._subtitle_ghosting = False

    def _animate_wave(self, snap: UIStateSnapshot) -> None:
        if self._wave_canvas is None:
            return
        bars = self._wave.step(
            level=snap.input_level,
            vad_speaking=snap.vad_speaking,
            phase=snap.phase,
            tick=self._tick,
        )
        # Hue belongs to the status dot; the waveform only says whether the microphone
        # is hearing speech: bright while a segment is open, fading as a pause nears the cut.
        palette = resolve_theme(self._config.theme)
        color = wave_color(palette, snap.phase, snap.vad_speaking, snap.pause_progress)
        for idx, value in enumerate(bars):
            bar_id = self._wave_bars[idx]
            s = self._scale
            h = max(3.0, value * 14.0) * s
            y0 = 8.0 * s - h / 2.0
            y1 = 8.0 * s + h / 2.0
            x0 = (2 + idx * 4) * s
            self._wave_canvas.coords(bar_id, x0, y0, x0 + 2 * s, y1)
            self._wave_canvas.itemconfigure(bar_id, fill=color)

    def _apply_visibility(self, snap: UIStateSnapshot) -> None:
        if self._root is None:
            return
        decision = self._visibility.evaluate(
            snap,
            time.monotonic(),
            hovering=self._hovering or (self._context_popup is not None),
            editing=self._editing,
            pinned=self._pinned,
            persistent=self._config.persistent_bar,
        )
        persistent_idle = decision.reason == "persistent_idle"
        if persistent_idle != self._persistent_idle:
            self._persistent_idle = persistent_idle
            self._sync_subtitle_visibility()
        if decision.visible != self._is_shown:
            self._is_shown = decision.visible
            if not self._config.headless:
                if decision.visible:
                    if not self._bar_mapped:
                        self._bar_presence = 0.0
                        try:
                            self._root.attributes("-alpha", 0.0)
                        except Exception:
                            pass
                        self._position_window()
                        self._root.deiconify()
                        self._bar_mapped = True
                        self._apply_win32_styles()
                    self._start_fade("bar", 1.0)
                else:
                    self._close_context_menu()
                    self._start_fade("bar", 0.0)
            self._sync_subtitle_visibility()

    def _on_bar_enter(self, _event=None) -> None:
        if self._root is not None and self._leave_after_id is not None:
            try:
                self._root.after_cancel(self._leave_after_id)
            except Exception:
                pass
            self._leave_after_id = None
        if not self._hovering:
            self._set_hovering(True)

    def _on_bar_leave(self, _event=None) -> None:
        if self._root is None:
            return
        if self._leave_after_id is not None:
            try:
                self._root.after_cancel(self._leave_after_id)
            except Exception:
                pass
        self._leave_after_id = self._root.after(180, self._check_pointer_left)

    def _check_pointer_left(self) -> None:
        self._leave_after_id = None
        if self._root is None:
            return
        if self._drag_origin is not None or self._context_popup is not None:
            return
        try:
            px, py = self._root.winfo_pointerxy()
            rx, ry = self._root.winfo_rootx(), self._root.winfo_rooty()
            rw, rh = self._root.winfo_width(), self._root.winfo_height()
            if rx <= px <= rx + rw and ry <= py <= ry + rh:
                return
        except Exception:
            pass
        if self._hovering:
            self._set_hovering(False)

    def _set_hovering(self, value: bool) -> None:
        if self._hovering == value:
            return
        self._hovering = value
        self._update_window_alphas()

    def _on_drag_start(self, event) -> None:
        if self._root is None:
            return
        self._close_context_menu()
        if self._move_anim is not None:
            self._move_anim = None
            self._position_dirty = True
        wx = self._pos_x if self._pos_x is not None else self._last_bar_geom[0]
        if wx == 0 and self._root.winfo_x():
            wx = self._root.winfo_x()
        wy = self._pos_y if self._pos_y is not None else self._last_bar_geom[1]
        if wy == 0 and self._root.winfo_y():
            wy = self._root.winfo_y()
        self._drag_origin = (event.x_root, event.y_root, wx, wy)

    def _on_drag_motion(self, event) -> None:
        if self._root is None or self._drag_origin is None:
            return
        sx0, sy0, wx0, wy0 = self._drag_origin
        nx = wx0 + (event.x_root - sx0)
        ny = wy0 + (event.y_root - sy0)
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        work_l, work_t, work_r, work_b = (
            (0, 0, sw, sh) if self._config.headless else get_work_area(sw, sh)
        )
        area_w = max(1, work_r - work_l)
        area_h = max(1, work_b - work_t)
        bar_w = max(self._last_bar_geom[2], self._root.winfo_width())
        bar_h = max(self._last_bar_geom[3], self._root.winfo_height())
        cx_rel, cy_rel = clamp_to_work_area(
            nx - work_l, ny - work_t, bar_w, bar_h, area_w, area_h, margin=self._px(12)
        )
        cx, cy = work_l + cx_rel, work_t + cy_rel
        snapped_rel, snapped = snap_horizontal_center(
            cx - work_l, bar_w, area_w, threshold=self._px(24)
        )
        snapped_x = work_l + snapped_rel
        self._centered_x = snapped
        self._pos_x = snapped_x
        self._pos_y = cy
        self._last_bar_geom = (snapped_x, cy, bar_w, bar_h)
        self._root.geometry(f"+{snapped_x}+{cy}")
        self._position_subtitle_window()

    def _on_drag_end(self, _event) -> None:
        if self._root is None or self._drag_origin is None:
            return
        self._drag_origin = None
        if self._pos_x is not None and self._pos_y is not None:
            x, y = self._pos_x, self._pos_y
        else:
            x, y = self._root.winfo_x(), self._root.winfo_y()
            self._pos_x, self._pos_y = x, y
        log_x, log_y = self._to_logical(x), self._to_logical(y)
        if self._centered_x:
            self._pos_x = None
            self._config = replace(self._config, pos_x=None, pos_y=log_y)
            self._actions.dispatch("save_overlay_position", None, log_y)
        else:
            self._config = replace(self._config, pos_x=log_x, pos_y=log_y)
            self._actions.dispatch("save_overlay_position", log_x, log_y)

    def _close_context_menu(self) -> None:
        popup, self._context_popup = self._context_popup, None
        if popup is not None:
            try:
                popup.destroy()
            except Exception:
                pass
        self._update_window_alphas()

    def _open_themed_popup(
        self,
        x_root: int,
        y_root: int,
        build: Callable[[Any, Callable[[str, Callable[[], None]], None], Callable[[], None]], None],
        *,
        min_width: int = 188,
        keyboard_nav: bool = False,
        on_dismiss: Callable[[], None] | None = None,
    ) -> None:
        """Open a popup in the overlay's own theme (dark, rounded, Microsoft JhengHei UI).

        Both the right-click menu and the candidate list use this, so neither
        falls back to the stock Windows menu, which looks out of place next to
        the bar (Harrison 2026-12-12 on the candidate list: "很原始的設計").
        `build(outer, add_item, add_sep)` fills the body.  With `keyboard_nav`,
        Up/Down move the highlight and Enter picks, like the native menu did.
        """
        if self._root is None:
            return
        import tkinter as tk

        self._close_context_menu()
        palette = resolve_theme(self._config.theme)
        popup = tk.Toplevel(self._root)
        self._context_popup = popup
        popup.withdraw()
        popup.overrideredirect(True)
        popup.attributes("-topmost", True)
        popup.configure(bg=palette["border"])

        outer = tk.Frame(popup, bg=palette["bg"], padx=self._px(5), pady=self._px(5))
        outer.pack(fill="both", expand=True, padx=1, pady=1)
        items: list[tuple[Any, Callable[[], None]]] = []
        highlighted = [-1]

        def _highlight(index: int) -> None:
            for i, (lbl, _fn) in enumerate(items):
                lbl.configure(bg=palette["menu_hover"] if i == index else palette["bg"])
            highlighted[0] = index

        def _invoke(fn: Callable[[], None]) -> None:
            self._close_context_menu()
            fn()

        def _add_item(text: str, command: Callable[[], None]) -> None:
            lbl = tk.Label(
                outer,
                text=text,
                anchor="w",
                padx=self._px(10),
                pady=self._px(5),
                font=("Microsoft JhengHei UI", 9),
                bg=palette["bg"],
                fg=palette["text"],
                cursor="hand2",
            )
            lbl.pack(fill="x")
            index = len(items)
            items.append((lbl, command))
            lbl.bind("<Enter>", lambda _e, i=index: _highlight(i))
            lbl.bind("<Leave>", lambda _e: _highlight(-1))
            lbl.bind("<ButtonPress-1>", lambda _e, fn=command: _invoke(fn))

        def _add_sep() -> None:
            sep = tk.Frame(outer, height=1, bg=palette["border"])
            sep.pack(fill="x", padx=self._px(6), pady=self._px(4))

        build(outer, _add_item, _add_sep)

        def _dismiss(_e=None) -> str:
            self._close_context_menu()
            if on_dismiss is not None:
                on_dismiss()
            return "break"

        if keyboard_nav and items:

            def _move(step: int) -> str:
                _highlight((highlighted[0] + step) % len(items))
                return "break"

            def _pick(_e=None) -> str:
                if 0 <= highlighted[0] < len(items):
                    _invoke(items[highlighted[0]][1])
                return "break"

            popup.bind("<Down>", lambda _e: _move(1))
            popup.bind("<Up>", lambda _e: _move(-1))
            popup.bind("<Tab>", lambda _e: _move(1))
            popup.bind("<Return>", _pick)
            _highlight(0)

        popup.update_idletasks()
        pw = max(self._px(min_width), popup.winfo_reqwidth())
        ph = popup.winfo_reqheight()
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        work_l, work_t, work_r, work_b = (
            (0, 0, sw, sh) if self._config.headless else get_work_area(sw, sh)
        )
        area_w = max(1, work_r - work_l)
        area_h = max(1, work_b - work_t)
        off = self._px(4)
        py = (y_root - ph - off) if (y_root + ph + 2 * off > work_b) else (y_root + off)
        px_rel, py_rel = clamp_to_work_area(
            x_root - work_l, py - work_t, pw, ph, area_w, area_h, margin=self._px(8)
        )
        px, py = work_l + px_rel, work_t + py_rel
        popup.geometry(f"{pw}x{ph}+{px}+{py}")

        def _check_focus_out(_e=None) -> None:
            if self._context_popup is not popup:
                return
            try:
                focused = popup.focus_displayof()
            except Exception:
                focused = None
            if focused is None:
                _dismiss()
                return
            try:
                if focused.winfo_toplevel() is not popup:
                    _dismiss()
            except Exception:
                _dismiss()

        popup.bind("<Escape>", _dismiss)
        popup.bind("<FocusOut>", lambda _e: popup.after(40, _check_focus_out))

        if not self._config.headless:
            popup.deiconify()
            popup_hwnd = get_root_hwnd(popup)
            if popup_hwnd:
                apply_overlay_window_styles(
                    popup_hwnd,
                    focusable=True,
                    click_through=False,
                    dark_mode=bool(palette["dark_mode"]),
                    round_small=True,
                )
            try:
                popup.attributes("-alpha", 0.96)
            except Exception:
                pass
            popup.focus_force()

    def _open_context_menu(self, x_root: int, y_root: int) -> None:
        if self._root is None:
            return
        import tkinter as tk

        palette = resolve_theme(self._config.theme)

        def _pill_row(outer, title: str, options, current: str, on_select) -> None:
            row = tk.Frame(outer, bg=palette["bg"], padx=self._px(6), pady=self._px(3))
            row.pack(fill="x")
            if title:
                tk.Label(
                    row,
                    text=title,
                    padx=self._px(4),
                    font=("Microsoft JhengHei UI", 8),
                    bg=palette["bg"],
                    fg=palette["dim"],
                ).pack(side="left")
            for key, label in options:
                active = current == key
                pill = tk.Label(
                    row,
                    text=label,
                    padx=self._px(9),
                    pady=self._px(3),
                    font=("Microsoft JhengHei UI", 8, "bold")
                    if active
                    else ("Microsoft JhengHei UI", 8),
                    bg=palette["surface"] if active else palette["bg"],
                    fg=palette["text"] if active else palette["dim"],
                    cursor="hand2",
                )
                pill.pack(side="left", expand=True, fill="x", padx=self._px(2))
                if not active:
                    pill.bind("<Enter>", lambda _e, w=pill: w.configure(bg=palette["menu_hover"]))
                    pill.bind("<Leave>", lambda _e, w=pill: w.configure(bg=palette["bg"]))

                def _select(_e, k=key) -> None:
                    self._close_context_menu()
                    on_select(k)

                pill.bind("<ButtonPress-1>", _select)

        def _build(outer, _add_item, _add_sep) -> None:
            snap = self._latest_snapshot
            _add_item("   停止錄音" if snap.recording else "   開始錄音", self._on_mic_click)
            if snap.accumulated_text.strip() and not snap.recording and not self._editing:
                _add_item("   微調上一筆", self._on_mic_badge_click)
            _add_sep()
            sub_mark = "✓ " if self._config.show_subtitle else "   "
            prev_mark = "✓ " if self._latest_snapshot.preview_before_copy else "   "
            _add_item("   開啟操作工作台", self._on_click_workbench)
            _add_item(f"{sub_mark}顯示即時字幕", self._on_menu_toggle_subtitle)
            _add_item(f"{prev_mark}送出前預覽編輯", self._on_click_preview_toggle)
            _add_sep()
            # The default spot first: it is where Harrison goes back to
            # (2026-12-12:「理論上一個按鈕就可以移動到上面中央」).
            _add_item("   回到預設位置（上方中央）", self._on_menu_reset_pos)
            _add_item("   水平置中（維持高度）", self._on_menu_center_h)
            _add_item("   移至底部中央", self._on_menu_dock_bottom)
            _add_sep()
            _pill_row(
                outer,
                "字幕在",
                (("auto", "自動"), ("above", "上方"), ("below", "下方")),
                self._config.subtitle_position,
                self._on_menu_select_subtitle_position,
            )
            _pill_row(
                outer,
                "",
                (("smoke", "深霧"), ("frost", "淺霧"), ("glass", "極簡透")),
                self._config.theme,
                self._on_menu_select_theme,
            )
            _add_sep()
            _add_item("   隱藏浮動條", self._on_menu_hide)

        self._open_themed_popup(x_root, y_root, _build)

    def _on_context_menu(self, event) -> None:
        if self._root is None or self._config.headless:
            return
        self._open_context_menu(event.x_root, event.y_root)

    def _on_menu_toggle_subtitle(self) -> None:
        next_val = not self._config.show_subtitle
        self._config = replace(self._config, show_subtitle=next_val)
        self._actions.dispatch("set_overlay_show_subtitle", next_val)
        self._render_snapshot(self._latest_snapshot)

    def _on_menu_dock_bottom(self) -> None:
        self._animate_next_move = True
        self.dock_bottom_center()
        self._actions.dispatch("save_overlay_position", None, self._to_logical(self._pos_y))

    def _on_menu_select_subtitle_position(self, position: str) -> None:
        self._config = replace(self._config, subtitle_position=position)
        self._position_subtitle_window()
        self._actions.dispatch("set_overlay_subtitle_position", position)

    def _on_menu_select_theme(self, theme_key: str) -> None:
        self._config = replace(self._config, theme=theme_key)
        self._config_dirty = True
        self._actions.dispatch("set_overlay_theme", theme_key)

    def _on_menu_center_h(self) -> None:
        self._animate_next_move = True
        self.center_horizontally()
        self._actions.dispatch("save_overlay_position", None, self._to_logical(self._pos_y))

    def _on_menu_reset_pos(self) -> None:
        self._animate_next_move = True
        self.reset_position()
        self._actions.dispatch("save_overlay_position", None, None)

    def _on_menu_hide(self) -> None:
        self._actions.dispatch("toggle_overlay", False)

    def _on_click_cancel(self) -> None:
        self._actions.dispatch("cancel_recording")

    def _on_click_copy(self) -> None:
        text = self._latest_snapshot.accumulated_text
        if text.strip():
            self._actions.dispatch("copy_text", text)

    def _on_click_edit(self) -> None:
        snap = self._latest_snapshot
        text = (
            str(snap.pending_preview.get("text")) if snap.pending_preview else snap.accumulated_text
        )
        job_id = (
            snap.pending_preview.get("job_id")
            if snap.pending_preview
            else (snap.last_result or {}).get("job_id")
        )
        self._enter_inline_edit(text, job_id=job_id)
        self._render_snapshot(snap)

    def _on_click_preview_toggle(self) -> None:
        next_val = not self._latest_snapshot.preview_before_copy
        self._actions.dispatch("set_preview_mode", next_val)

    def _on_click_workbench(self) -> None:
        self._actions.dispatch("open_workbench", None)

    def _enter_inline_edit(self, text: str, *, job_id: str | None = None) -> None:
        self._editing = True
        self._last_edit_job_id = job_id
        self._update_window_alphas()
        if self._edit_text is not None:
            self._edit_text.delete("1.0", "end")
            self._edit_text.insert("1.0", text)
            self._mark_candidates(text)
            if not self._config.headless:
                palette = resolve_theme(self._config.theme)
                style = resolve_style(self._config.style)
                set_window_noactivate(
                    self._hwnd,
                    False,
                    dark_mode=bool(palette["dark_mode"]),
                    round_small=(style == "bar"),
                )
                self._edit_text.focus_force()

    EDIT_HINT = "編輯後按 Ctrl+Enter 套用並複製，Esc 取消"
    EDIT_HINT_CANDIDATES = "底線字可點選候選，Tab 跳下一個；Ctrl+Enter 套用並複製，Esc 取消"

    def _mark_candidates(self, text: str) -> None:
        """Underline spans the beam disagreed on; clicking one offers the alternatives (B9)."""
        widget = self._edit_text
        for tag in widget.tag_names():
            if tag.startswith("cand"):
                widget.tag_delete(tag)
        self._edit_candidates = {}
        segs = [seg for seg in self._latest_snapshot.live_segments if seg.get("text")]
        spans = candidate_spans(text, segs)
        palette = resolve_theme(self._config.theme)
        for i, span in enumerate(spans):
            tag = f"cand{i}"
            self._edit_candidates[tag] = span["options"]
            widget.tag_add(tag, f"1.0+{span['start']}c", f"1.0+{span['end']}c")
            widget.tag_configure(tag, underline=True, foreground=palette["warn_fg"])
            widget.tag_bind(tag, "<Button-1>", lambda e, t=tag: self._show_candidates(t, e))
        if self._edit_hint is not None:
            self._edit_hint.configure(text=self.EDIT_HINT_CANDIDATES if spans else self.EDIT_HINT)
        widget.bind("<Tab>", self._next_candidate)

    def _show_candidates(self, tag: str, event: Any = None) -> str:
        widget = self._edit_text
        rng = widget.tag_ranges(tag)
        if not rng:
            return "break"
        start, end = rng[0], rng[1]
        original = widget.get(start, end)
        options = list(self._edit_candidates.get(tag, []))
        if event is not None and getattr(event, "x_root", None) is not None:
            x, y = event.x_root, event.y_root
        else:
            bbox = widget.bbox(start) or (0, 0, 0, 0)
            x = widget.winfo_rootx() + bbox[0]
            y = widget.winfo_rooty() + bbox[1] + bbox[3]

        def _build(_outer, add_item, add_sep) -> None:
            for opt in options:
                add_item(opt if opt else "（刪除）", lambda o=opt: self._apply_candidate(tag, o))
            add_sep()
            add_item(f"保留「{original}」", lambda: self._drop_candidate(tag))

        self._open_themed_popup(
            x,
            y,
            _build,
            min_width=120,
            keyboard_nav=True,
            on_dismiss=self._refocus_edit_text,
        )
        return "break"

    def _refocus_edit_text(self) -> None:
        if self._edit_text is not None and self._editing:
            with contextlib.suppress(Exception):
                self._edit_text.focus_force()

    def _apply_candidate(self, tag: str, option: str) -> None:
        widget = self._edit_text
        rng = widget.tag_ranges(tag)
        if rng:
            widget.delete(rng[0], rng[1])
            widget.insert(rng[0], option)
        self._drop_candidate(tag)

    def _drop_candidate(self, tag: str) -> None:
        self._edit_text.tag_delete(tag)
        self._edit_candidates.pop(tag, None)
        self._edit_text.focus_force()

    def _next_candidate(self, _event: Any = None) -> str:
        widget = self._edit_text
        insert = widget.index("insert")
        ranges = sorted(
            (widget.index(widget.tag_ranges(t)[0]), t)
            for t in self._edit_candidates
            if widget.tag_ranges(t)
        )
        if not ranges:
            return "break"
        after = [r for r in ranges if widget.compare(r[0], ">", insert)]
        pos, tag = (after or ranges)[0]
        widget.mark_set("insert", pos)
        widget.see(pos)
        return self._show_candidates(tag)

    def _commit_inline_edit(self) -> None:
        if self._edit_text is None:
            return
        new_text = self._edit_text.get("1.0", "end-1c").strip()
        snap = self._latest_snapshot
        self._editing = False
        self._update_window_alphas()
        if not self._config.headless:
            palette = resolve_theme(self._config.theme)
            style = resolve_style(self._config.style)
            set_window_noactivate(
                self._hwnd,
                True,
                dark_mode=bool(palette["dark_mode"]),
                round_small=(style == "bar"),
            )
        if snap.pending_preview is not None:
            self._actions.dispatch("confirm_preview", new_text, snap.pending_preview.get("job_id"))
        elif self._last_edit_job_id:
            self._actions.dispatch("edit_job_text", self._last_edit_job_id, new_text, True)
        elif new_text:
            self._actions.dispatch("copy_text", new_text)
        self._render_snapshot(self._latest_snapshot)

    def _cancel_inline_edit(self) -> None:
        snap = self._latest_snapshot
        self._editing = False
        self._update_window_alphas()
        if not self._config.headless:
            palette = resolve_theme(self._config.theme)
            style = resolve_style(self._config.style)
            set_window_noactivate(
                self._hwnd,
                True,
                dark_mode=bool(palette["dark_mode"]),
                round_small=(style == "bar"),
            )
        if snap.pending_preview is not None:
            self._actions.dispatch("dismiss_preview", snap.pending_preview.get("job_id"))
        self._render_snapshot(self._latest_snapshot)
