"""Floating subtitle overlay HUD (non-focus-stealing, threaded Tkinter)."""

from __future__ import annotations

import math
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any

from asr_input.ui.events import UIActions, UIEventBus, UIStateSnapshot
from asr_input.ui.win32_overlay import (
    apply_overlay_window_styles,
    clamp_to_work_area,
    get_root_hwnd,
    set_window_noactivate,
)

WAVEFORM_BAR_COUNT = 14

PHASE_COLORS: dict[str, str] = {
    "starting": "#607D8B",
    "loading": "#607D8B",
    "unloaded": "#455A64",
    "idle": "#43A047",
    "recording": "#E53935",
    "transcribing": "#FB8C00",
    "stopping": "#FB8C00",
    "copied": "#43A047",
    "preview": "#5C6BC0",
    "empty": "#607D8B",
    "error": "#C62828",
}

PHASE_TITLES: dict[str, str] = {
    "starting": "啟動中",
    "loading": "載入模型中",
    "unloaded": "錄音就緒",
    "idle": "待機中",
    "recording": "錄音中",
    "transcribing": "辨識中",
    "stopping": "尾段收斂中",
    "copied": "已複製",
    "preview": "送出前預覽",
    "empty": "未偵測到內容",
    "error": "異常狀態",
}


@dataclass(frozen=True)
class OverlayConfig:
    enabled: bool = True
    opacity: float = 0.94
    result_hold_sec: float = 3.5
    max_width: int = 560
    pos_x: int | None = None
    pos_y: int | None = None
    show_when_loading: bool = True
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
            elif phase in {"recording", "transcribing", "stopping", "preview", "error"}:
                self._hold_until = None
            self._last_phase = phase

        has_subtitle = bool(
            snapshot.accumulated_text.strip() or snapshot.live_segments or snapshot.pending_preview
        )

        if editing or snapshot.pending_preview is not None or phase == "preview":
            return OverlayDecision(True, True, "editing_or_preview")

        if snapshot.error or snapshot.warning:
            return OverlayDecision(True, has_subtitle, "alert")

        if snapshot.recording or snapshot.transcribing or phase == "stopping":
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
            elif phase in {"starting", "loading"}:
                breath = 0.5 + 0.5 * math.sin(tick * 0.18 + i * 0.35)
                target = 0.14 + 0.24 * breath
            else:
                target = 0.08
            alpha = 0.48 if target > self._bars[i] else 0.22
            self._bars[i] = max(0.06, min(1.0, self._bars[i] + (target - self._bars[i]) * alpha))
        return list(self._bars)


def format_subtitle_lines(
    live_segments: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    accumulated_text: str,
    *,
    phase: str,
    vad_speaking: bool = False,
    max_chars: int = 220,
) -> tuple[str, str, str]:
    """Return `(earlier_text, latest_text, status_suffix)` for subtitle rendering."""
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


def _format_elapsed(seconds: float) -> str:
    total = max(0, int(seconds))
    mins, secs = divmod(total, 60)
    return f"{mins}:{secs:02d}"


class FloatingOverlay:
    """Non-focus-stealing, always-on-top floating subtitle HUD on a dedicated Tk thread."""

    _BG = "#14171F"
    _SURFACE = "#1C212E"
    _BORDER = "#2A3244"
    _TEXT = "#F1F5F9"
    _DIM = "#94A3B8"
    _WARN_BG = "#3A280A"
    _WARN_FG = "#FCD34D"
    _ERR_BG = "#3D1218"
    _ERR_FG = "#FCA5A5"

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
        self._latest_snapshot = bus.snapshot
        self._hovering = False
        self._editing = False
        self._pinned = False
        self._tick = 0
        self._is_shown = False
        self._drag_origin: tuple[int, int, int, int] | None = None
        self._last_edit_job_id: str | None = None

        # Tk widget refs (populated inside Tk thread only)
        self._dot_canvas: Any = None
        self._dot_id: Any = None
        self._status_lbl: Any = None
        self._badge_lbl: Any = None
        self._wave_canvas: Any = None
        self._wave_bars: list[Any] = []
        self._alert_lbl: Any = None
        self._subtitle_frame: Any = None
        self._subtitle_box: Any = None
        self._action_frame: Any = None
        self._btn_cancel: Any = None
        self._btn_copy: Any = None
        self._btn_edit: Any = None
        self._btn_preview_toggle: Any = None
        self._btn_workbench: Any = None
        self._edit_frame: Any = None
        self._edit_text: Any = None
        self._edit_hint: Any = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def is_shown(self) -> bool:
        return self._is_shown

    @property
    def last_snapshot(self) -> UIStateSnapshot:
        return self._latest_snapshot

    def update_config(self, config: OverlayConfig) -> None:
        self._config = config
        self._visibility.result_hold_sec = max(0.5, float(config.result_hold_sec))
        self._visibility.show_when_loading = config.show_when_loading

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
            root.overrideredirect(True)
            root.configure(bg=self._BORDER)
            root.attributes("-topmost", True)
            try:
                root.attributes("-alpha", max(0.35, min(1.0, float(self._config.opacity))))
            except tk.TclError:
                pass

            self._build_widgets(root, tk)
            root.update_idletasks()
            self._hwnd = get_root_hwnd(root)
            if not self._config.headless:
                apply_overlay_window_styles(self._hwnd, focusable=False)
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

    def _clear_widget_refs(self) -> None:
        self._dot_canvas = None
        self._dot_id = None
        self._status_lbl = None
        self._badge_lbl = None
        self._wave_canvas = None
        self._wave_bars = []
        self._alert_lbl = None
        self._subtitle_frame = None
        self._subtitle_box = None
        self._action_frame = None
        self._btn_cancel = None
        self._btn_copy = None
        self._btn_edit = None
        self._btn_preview_toggle = None
        self._btn_workbench = None
        self._edit_frame = None
        self._edit_text = None
        self._edit_hint = None

    def _build_widgets(self, root, tk) -> None:
        container = tk.Frame(root, bg=self._BG, padx=12, pady=8)
        container.pack(fill="both", expand=True, padx=1, pady=1)

        container.bind("<Enter>", lambda _e: self._set_hovering(True))
        container.bind("<Leave>", lambda _e: self._set_hovering(False))

        # --- Header row ---
        header = tk.Frame(container, bg=self._BG)
        header.pack(fill="x")
        header.bind("<ButtonPress-1>", self._on_drag_start)
        header.bind("<B1-Motion>", self._on_drag_motion)
        header.bind("<ButtonRelease-1>", self._on_drag_end)

        self._dot_canvas = tk.Canvas(header, width=12, height=12, bg=self._BG, highlightthickness=0)
        self._dot_canvas.pack(side="left", padx=(0, 6))
        self._dot_id = self._dot_canvas.create_oval(2, 2, 10, 10, fill="#607D8B", outline="")

        self._status_lbl = tk.Label(
            header,
            text="ASR Input",
            bg=self._BG,
            fg=self._TEXT,
            font=("Microsoft JhengHei UI", 10, "bold"),
            cursor="fleur",
        )
        self._status_lbl.pack(side="left")
        self._status_lbl.bind("<ButtonPress-1>", self._on_drag_start)
        self._status_lbl.bind("<B1-Motion>", self._on_drag_motion)
        self._status_lbl.bind("<ButtonRelease-1>", self._on_drag_end)

        self._wave_canvas = tk.Canvas(
            header,
            width=WAVEFORM_BAR_COUNT * 5 + 4,
            height=18,
            bg=self._BG,
            highlightthickness=0,
        )
        self._wave_canvas.pack(side="left", padx=(10, 6))
        self._wave_bars = []
        for idx in range(WAVEFORM_BAR_COUNT):
            x0 = 2 + idx * 5
            bar = self._wave_canvas.create_rectangle(x0, 8, x0 + 3, 11, fill="#43A047", outline="")
            self._wave_bars.append(bar)

        self._badge_lbl = tk.Label(
            header,
            text="",
            bg=self._BG,
            fg=self._DIM,
            font=("Microsoft JhengHei UI", 8),
        )
        self._badge_lbl.pack(side="left", padx=(2, 6))

        self._action_frame = tk.Frame(header, bg=self._BG)
        self._action_frame.pack(side="right")

        btn_style = {
            "bg": self._SURFACE,
            "fg": self._TEXT,
            "activebackground": "#2A3347",
            "activeforeground": "#FFFFFF",
            "relief": "flat",
            "bd": 0,
            "padx": 7,
            "pady": 2,
            "font": ("Microsoft JhengHei UI", 8),
            "cursor": "hand2",
        }
        self._btn_cancel = tk.Button(
            self._action_frame,
            text="取消",
            command=self._on_click_cancel,
            **{**btn_style, "bg": "#4A1D24", "fg": "#FECACA"},
        )
        self._btn_copy = tk.Button(
            self._action_frame, text="複製", command=self._on_click_copy, **btn_style
        )
        self._btn_edit = tk.Button(
            self._action_frame, text="微調", command=self._on_click_edit, **btn_style
        )
        self._btn_preview_toggle = tk.Button(
            self._action_frame, text="預覽:關", command=self._on_click_preview_toggle, **btn_style
        )
        self._btn_workbench = tk.Button(
            self._action_frame, text="工作台", command=self._on_click_workbench, **btn_style
        )

        # --- Alert banner (hidden unless warning/error) ---
        self._alert_lbl = tk.Label(
            container,
            text="",
            bg=self._WARN_BG,
            fg=self._WARN_FG,
            font=("Microsoft JhengHei UI", 9),
            anchor="w",
            padx=8,
            pady=4,
            wraplength=max(280, self._config.max_width - 40),
            justify="left",
        )

        # --- Subtitle body (hidden when empty) ---
        self._subtitle_frame = tk.Frame(container, bg=self._SURFACE, padx=10, pady=7)
        self._subtitle_box = tk.Text(
            self._subtitle_frame,
            bg=self._SURFACE,
            fg=self._TEXT,
            font=("Microsoft JhengHei UI", 11),
            wrap="word",
            height=2,
            width=48,
            bd=0,
            highlightthickness=0,
            padx=0,
            pady=0,
            cursor="arrow",
        )
        self._subtitle_box.tag_configure("earlier", foreground="#94A3B8")
        self._subtitle_box.tag_configure("latest", foreground="#F8FAFC")
        self._subtitle_box.tag_configure("status", foreground="#64748B")
        self._subtitle_box.configure(state="disabled")
        self._subtitle_box.pack(fill="both", expand=True)

        # --- Inline quick-edit / preview box ---
        self._edit_frame = tk.Frame(container, bg=self._SURFACE, padx=10, pady=8)
        self._edit_hint = tk.Label(
            self._edit_frame,
            text="編輯後按 Ctrl+Enter 套用並複製，Esc 取消",
            bg=self._SURFACE,
            fg=self._DIM,
            font=("Microsoft JhengHei UI", 8),
            anchor="w",
        )
        self._edit_hint.pack(fill="x", pady=(0, 4))
        self._edit_text = tk.Text(
            self._edit_frame,
            bg="#0F131B",
            fg=self._TEXT,
            insertbackground=self._TEXT,
            font=("Microsoft JhengHei UI", 11),
            wrap="word",
            height=4,
            width=48,
            bd=1,
            relief="solid",
            highlightthickness=1,
            highlightbackground="#3B4660",
            highlightcolor="#5C6BC0",
            padx=6,
            pady=5,
        )
        self._edit_text.pack(fill="both", expand=True)
        self._edit_text.bind("<Control-Return>", lambda _e: self._commit_inline_edit())
        self._edit_text.bind("<Escape>", lambda _e: self._cancel_inline_edit())

        edit_btns = tk.Frame(self._edit_frame, bg=self._SURFACE)
        edit_btns.pack(fill="x", pady=(6, 0))
        tk.Button(
            edit_btns,
            text="套用並複製",
            command=self._commit_inline_edit,
            bg="#3B82F6",
            fg="#FFFFFF",
            activebackground="#2563EB",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=10,
            pady=3,
            font=("Microsoft JhengHei UI", 9, "bold"),
            cursor="hand2",
        ).pack(side="right", padx=(6, 0))
        tk.Button(
            edit_btns,
            text="關閉",
            command=self._cancel_inline_edit,
            bg="#262E40",
            fg=self._TEXT,
            activebackground="#334155",
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            padx=9,
            pady=3,
            font=("Microsoft JhengHei UI", 9),
            cursor="hand2",
        ).pack(side="right")

    def _position_window(self) -> None:
        if self._root is None:
            return
        self._root.update_idletasks()
        w = max(420, min(self._config.max_width, self._root.winfo_reqwidth()))
        h = max(44, self._root.winfo_reqheight())
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        if self._config.pos_x is not None and self._config.pos_y is not None:
            x, y = clamp_to_work_area(self._config.pos_x, self._config.pos_y, w, h, sw, sh)
        else:
            x = (sw - w) // 2
            y = sh - h - 76
            x, y = clamp_to_work_area(x, y, w, h, sw, sh)
        self._root.geometry(f"{w}x{h}+{x}+{y}")

    def _poll_tick(self) -> None:
        if self._stop_event.is_set() or self._root is None:
            if self._root is not None:
                self._root.quit()
                self._root.destroy()
            return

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

        self._animate_wave(snap)
        self._apply_visibility(snap)
        if self._root is not None:
            self._root.after(33, self._poll_tick)

    def _render_snapshot(self, snap: UIStateSnapshot) -> None:
        color = PHASE_COLORS.get(snap.phase, "#607D8B")
        if self._dot_canvas is not None and self._dot_id is not None:
            self._dot_canvas.itemconfigure(self._dot_id, fill=color)

        parts = [PHASE_TITLES.get(snap.phase, snap.phase)]
        if snap.recording:
            parts.append(_format_elapsed(snap.capture_elapsed_sec))
            if snap.vad_segment_count:
                parts.append(f"{snap.vad_segment_count} 段")
        elif snap.phase in {"loading", "starting"} and snap.model_load_elapsed_sec > 0:
            parts.append(f"{snap.model_load_elapsed_sec:.0f}s")
        elif snap.phase == "copied" and snap.accumulated_text.strip():
            parts.append(f"{len(snap.accumulated_text.strip())} 字")
        if snap.transcribing and snap.recording:
            parts.append("辨識中")
        self._status_lbl.configure(text=" · ".join(parts))

        badges: list[str] = []
        if snap.queued_jobs > 0:
            badges.append(f"佇列 +{snap.queued_jobs}")
        if snap.rejected_segment_count > 0:
            badges.append(f"已濾 {snap.rejected_segment_count} 段")
        if snap.failed_jobs > 0:
            badges.append(f"待重試 {snap.failed_jobs}")
        self._badge_lbl.configure(text="  ".join(badges))

        # Action buttons visibility
        for btn in (
            self._btn_cancel,
            self._btn_copy,
            self._btn_edit,
            self._btn_preview_toggle,
            self._btn_workbench,
        ):
            btn.pack_forget()

        self._btn_preview_toggle.configure(
            text="預覽:開" if snap.preview_before_copy else "預覽:關",
            bg="#312E81" if snap.preview_before_copy else self._SURFACE,
        )
        if snap.recording:
            self._btn_cancel.pack(side="left", padx=(0, 4))
        elif snap.accumulated_text.strip() and not self._editing:
            self._btn_copy.pack(side="left", padx=(0, 4))
            self._btn_edit.pack(side="left", padx=(0, 4))
        self._btn_preview_toggle.pack(side="left", padx=(0, 4))
        self._btn_workbench.pack(side="left")

        # Warning / error banner
        if snap.error:
            self._alert_lbl.configure(text=f"⚠ {snap.error}", bg=self._ERR_BG, fg=self._ERR_FG)
            self._alert_lbl.pack(fill="x", pady=(6, 0))
        elif snap.warning:
            self._alert_lbl.configure(text=f"⚠ {snap.warning}", bg=self._WARN_BG, fg=self._WARN_FG)
            self._alert_lbl.pack(fill="x", pady=(6, 0))
        else:
            self._alert_lbl.pack_forget()

        # Subtitle or inline editor
        if self._editing:
            self._subtitle_frame.pack_forget()
            self._edit_frame.pack(fill="both", expand=True, pady=(6, 0))
        else:
            self._edit_frame.pack_forget()
            earlier, latest, status = format_subtitle_lines(
                snap.live_segments,
                snap.accumulated_text,
                phase=snap.phase,
                vad_speaking=snap.vad_speaking,
            )
            if earlier or latest or status:
                self._subtitle_box.configure(state="normal")
                self._subtitle_box.delete("1.0", "end")
                if earlier:
                    self._subtitle_box.insert("end", earlier, ("earlier",))
                if latest:
                    self._subtitle_box.insert("end", latest, ("latest",))
                if status:
                    sep = "\n" if (earlier or latest) else ""
                    self._subtitle_box.insert("end", f"{sep}{status}", ("status",))
                total_chars = len(earlier) + len(latest)
                lines = max(2, min(6, (total_chars // 28) + (2 if status else 1)))
                self._subtitle_box.configure(height=lines, state="disabled")
                self._subtitle_box.see("end")
                self._subtitle_frame.pack(fill="both", expand=True, pady=(6, 0))
            else:
                self._subtitle_frame.pack_forget()

        self._position_window()

    def _animate_wave(self, snap: UIStateSnapshot) -> None:
        if self._wave_canvas is None:
            return
        bars = self._wave.step(
            level=snap.input_level,
            vad_speaking=snap.vad_speaking,
            phase=snap.phase,
            tick=self._tick,
        )
        color = PHASE_COLORS.get(snap.phase, "#607D8B")
        if snap.recording and snap.vad_speaking and not snap.transcribing:
            color = "#FF6B6B"
        for idx, value in enumerate(bars):
            bar_id = self._wave_bars[idx]
            h = max(3.0, value * 16.0)
            y0 = 9.0 - h / 2.0
            y1 = 9.0 + h / 2.0
            x0 = 2 + idx * 5
            self._wave_canvas.coords(bar_id, x0, y0, x0 + 3, y1)
            self._wave_canvas.itemconfigure(bar_id, fill=color)

    def _apply_visibility(self, snap: UIStateSnapshot) -> None:
        if self._root is None:
            return
        decision = self._visibility.evaluate(
            snap,
            time.monotonic(),
            hovering=self._hovering,
            editing=self._editing,
            pinned=self._pinned,
        )
        if decision.visible != self._is_shown:
            self._is_shown = decision.visible
            if not self._config.headless:
                if decision.visible:
                    self._root.deiconify()
                    apply_overlay_window_styles(self._hwnd, focusable=self._editing)
                else:
                    self._root.withdraw()

    def _set_hovering(self, value: bool) -> None:
        self._hovering = value

    def _on_drag_start(self, event) -> None:
        if self._root is None:
            return
        self._drag_origin = (
            event.x_root,
            event.y_root,
            self._root.winfo_x(),
            self._root.winfo_y(),
        )

    def _on_drag_motion(self, event) -> None:
        if self._root is None or self._drag_origin is None:
            return
        sx0, sy0, wx0, wy0 = self._drag_origin
        nx = wx0 + (event.x_root - sx0)
        ny = wy0 + (event.y_root - sy0)
        sw = self._root.winfo_screenwidth()
        sh = self._root.winfo_screenheight()
        cx, cy = clamp_to_work_area(
            nx, ny, self._root.winfo_width(), self._root.winfo_height(), sw, sh
        )
        self._root.geometry(f"+{cx}+{cy}")

    def _on_drag_end(self, _event) -> None:
        if self._root is None or self._drag_origin is None:
            return
        self._drag_origin = None
        x, y = self._root.winfo_x(), self._root.winfo_y()
        self._actions.dispatch("save_overlay_position", x, y)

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
        if self._edit_text is not None:
            self._edit_text.delete("1.0", "end")
            self._edit_text.insert("1.0", text)
            if not self._config.headless:
                set_window_noactivate(self._hwnd, False)
                self._edit_text.focus_force()

    def _commit_inline_edit(self) -> None:
        if self._edit_text is None:
            return
        new_text = self._edit_text.get("1.0", "end-1c").strip()
        snap = self._latest_snapshot
        self._editing = False
        if not self._config.headless:
            set_window_noactivate(self._hwnd, True)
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
        if not self._config.headless:
            set_window_noactivate(self._hwnd, True)
        if snap.pending_preview is not None:
            self._actions.dispatch("dismiss_preview", snap.pending_preview.get("job_id"))
        self._render_snapshot(self._latest_snapshot)
