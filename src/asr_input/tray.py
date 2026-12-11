"""System tray app with global hotkey for ASR input."""

from __future__ import annotations

import argparse
import contextlib
import enum
import signal
import sys
import threading
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pystray
from PIL import Image, ImageDraw, ImageFont
from pynput import keyboard

from asr_input.lifecycle import (
    AudioQueueBudget,
    CaptureState,
    Effect,
    EffectKind,
    HotkeyLatch,
    LifecycleMachine,
    ModelState,
)
from asr_input.platform import select_alert_sound
from asr_input.single_instance import SingleInstance, notify_already_running
from asr_input.ui.events import UIActions, UIEventBus


class State(enum.Enum):
    STARTING = "starting"
    LOADING = "loading"
    IDLE = "idle"
    STREAMING = "streaming"
    TRANSCRIBING = "transcribing"
    UNLOADED = "unloaded"
    ERROR = "error"


# 配色刻意拉開色相對比，讓 16-32px 的系統匣圖示一眼可辨：
# 灰(待命載入) / 綠(就緒) / 紅(錄音中) / 琥珀(辨識運算中)。
COLORS = {
    State.STARTING: "#607D8B",
    State.LOADING: "#607D8B",
    State.IDLE: "#43A047",
    State.STREAMING: "#E53935",
    State.TRANSCRIBING: "#FB8C00",
    State.UNLOADED: "#455A64",
    State.ERROR: "#C62828",
}

# Microphone activity uses a lighter tint of the current red/amber state.
# It must not shrink the main disc or compete with the central counter.
AUDIO_ACTIVITY_COLORS = {
    State.STREAMING: "#FF8A80",
    State.TRANSCRIBING: "#FFD180",
}

LABELS = {
    State.STARTING: "啟動中...",
    State.LOADING: "載入模型中...",
    State.IDLE: "待機（按快捷鍵錄音）",
    State.STREAMING: "串流辨識中...",
    State.TRANSCRIBING: "辨識中...",
    State.UNLOADED: "錄音就緒（模型將按需載入）",
    State.ERROR: "啟動失敗（請查看通知）",
}

DEFAULT_HOTKEY = "ctrl+shift+space"
DEFAULT_CANCEL_HOTKEY = "ctrl+shift+backspace"

_KEY_MAP = {
    "ctrl": keyboard.Key.ctrl_l,
    "alt": keyboard.Key.alt_l,
    "shift": keyboard.Key.shift_l,
    "win": keyboard.Key.cmd,
    "space": keyboard.Key.space,
    "esc": keyboard.Key.esc,
    "tab": keyboard.Key.tab,
    "backspace": keyboard.Key.backspace,
    **{f"f{i}": getattr(keyboard.Key, f"f{i}") for i in range(1, 13)},
}


def _parse_hotkey(combo: str) -> set:
    keys: set = set()
    for part in combo.lower().split("+"):
        part = part.strip()
        if part in _KEY_MAP:
            keys.add(_KEY_MAP[part])
        elif len(part) == 1:
            keys.add(keyboard.KeyCode.from_vk(ord(part.upper())))
        else:
            raise ValueError(f"Unknown key in hotkey: {part!r}")
    return keys


def _make_icon(
    color: str,
    count: int | None = None,
    recording_ended: bool = False,
    *,
    ring_color: str | None = None,
    warning: bool = False,
    hard_error: bool = False,
    level: float = 0.0,
    symbol: str | None = None,
    queued: bool = False,
) -> Image.Image:
    img = Image.new("RGBA", (64, 64))
    draw = ImageDraw.Draw(img)
    # Keep a nearly full-size 15 px disc. Microphone activity grows only in the
    # three source pixels outside it, so feedback never steals counter space.
    if recording_ended:
        draw.ellipse((0, 0, 63, 63), fill="white")
    elif ring_color and level > 0:
        activity_edge = max(0, 3 - round(level * 3))
        draw.ellipse(
            (activity_edge, activity_edge, 63 - activity_edge, 63 - activity_edge),
            fill=ring_color,
        )
    draw.ellipse((3, 3, 60, 60), fill=color)
    text = None
    if hard_error:
        draw.line((21, 21, 42, 42), fill="white", width=6)
        draw.line((42, 21, 21, 42), fill="white", width=6)
    elif warning:
        text = "!"
    elif count is not None:
        text = "9+" if count > 9 else str(count)
    elif symbol == "loading":
        for center_x in (24, 32, 40):
            draw.ellipse((center_x - 2, 29, center_x + 2, 33), fill="white")
    elif symbol == "unloaded":
        draw.line((24, 32, 40, 32), fill="white", width=4)
    elif symbol:
        text = symbol
    if text is not None:
        try:
            # This is a Windows-only tray app.  Use the system's screen font
            # instead of Pillow's thin default bitmap face: after 64 -> 16 px
            # reduction, Segoe UI Bold keeps digit counters and stems distinct.
            font = ImageFont.truetype("segoeuib.ttf", 44 if len(text) == 1 else 28)
        except OSError:
            try:
                font = ImageFont.load_default(size=44 if len(text) == 1 else 28)
            except TypeError:  # 舊版 Pillow 的 load_default 不吃 size 參數
                font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(
            (31.5 - tw / 2 - bbox[0], 31.0 - th / 2 - bbox[1]),
            text,
            fill="white",
            font=font,
        )
    if queued:
        # Keep exact queue size in the tooltip/menu: a second numeric counter
        # is illegible at 16 px, while this badge remains independently visible.
        draw.ellipse((48, 48, 62, 62), fill="white")
        draw.ellipse((51, 51, 59, 59), fill="#7E57C2")
    return img


def _rms_to_icon_level(rms: float, *, ceiling: float = 0.02) -> float:
    """Map the observed microphone range onto the full visible ring range."""
    if rms <= 0:
        return 0.0
    return min(1.0, rms / ceiling)


NIIF_NOSOUND = 0x10

# How often the capture watchdog polls. The user-visible delays are the
# `no_data_*_sec` thresholds; this only bounds their resolution.
CAPTURE_POLL_SEC = 0.5


def _silent_notify(icon: pystray.Icon | None, message: str, title: str = "") -> None:
    """Windows notification without the default chime."""
    if icon is None:
        return
    from pystray._util import win32

    icon._message(
        win32.NIM_MODIFY,
        win32.NIF_INFO,
        szInfo=message,
        szInfoTitle=title or icon.title or "",
        dwInfoFlags=NIIF_NOSOUND,
    )


class _StallProbe:
    """Measure how long other Python threads cannot run while the model loads.

    The hotkey hook callback needs the GIL.  If loading holds it for long
    stretches (suspected only right after a reboot, when imports read cold
    files), presses during loading may be missed.  Warm load measured
    2026-12-12: longest stall 0.10s.  This records the real value per launch.
    """

    def __init__(self, interval: float = 0.02) -> None:
        self._interval = interval
        self._stop = threading.Event()
        self._max_stall = 0.0
        self._long_stalls = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        last = time.perf_counter()
        while not self._stop.wait(self._interval):
            now = time.perf_counter()
            stall = now - last - self._interval
            if stall > self._max_stall:
                self._max_stall = stall
            if stall > 0.3:
                self._long_stalls += 1
            last = now

    def stop(self) -> tuple[float, int]:
        self._stop.set()
        self._thread.join(timeout=1.0)
        return max(0.0, self._max_stall), self._long_stalls


class TrayApp:
    def __init__(self, startup_mode: str = "manual") -> None:
        if startup_mode not in {"manual", "autostart"}:
            raise ValueError(f"unknown startup mode: {startup_mode!r}")
        # Keep construction deliberately lightweight.  The tray must become
        # visible before importing torch, OpenCC, or ASR backends.
        self._state = State.STARTING
        self._lock = threading.Lock()
        self._tray_ui_lock = threading.Lock()
        self._pressed_keys: set = set()
        self._hotkey_latch = HotkeyLatch()
        self._lifecycle = LifecycleMachine()
        self._startup_mode = startup_mode

        self._config: dict[str, Any] = {}
        self._device = "cuda"
        self._sample_rate = 16000
        self._hotkey = _parse_hotkey(DEFAULT_HOTKEY)
        self._hotkey_label = DEFAULT_HOTKEY.upper()
        self._cancel_hotkey = _parse_hotkey(DEFAULT_CANCEL_HOTKEY)
        self._cancel_hotkey_label = DEFAULT_CANCEL_HOTKEY.upper()
        self._cancel_latch = HotkeyLatch()
        self._silence_trigger_ms = 1000
        self._verbose = False
        self._idle_unload_sec = 30 * 60
        # Capacity policy is deferred until codec/retention measurements.
        self._queue_budget = AudioQueueBudget(float("inf"))
        self._logging_mode = "full"
        self._audio_budget_bytes = 2 * 1024**3
        self._recovery_enabled = True
        self._recovery_max_age_hours: float | None = None
        self._recent_results_enabled = True
        self._recent_results_limit = 20
        self._recent_menu_limit = 5

        self._engine: Any = None
        self._pipeline: Any = None
        self._clipboard: Any = None
        self._history_store: Any = None
        self._vad_model: Any = None
        self._vad_backend = "onnx"
        self._recording: Any = None
        self._transcriber: Any = None
        self._live_transcriber: Any = None
        self._live_segment_cursor = 0
        self._live_lock = threading.Lock()
        self._segment_transcribing = False
        self._capture_generation = 0
        self._stop_feedback_generation: int | None = None
        self._stop_feedback_segment_count = 0
        self._asr_thread: threading.Thread | None = None
        self._keyboard_listener: Any = None
        self._shutdown_thread: threading.Thread | None = None
        self._closing = False
        self._captured_jobs: deque[Any] = deque()
        self._finalizer_running = False
        self._finalizer_thread: threading.Thread | None = None
        self._pending_jobs: deque[tuple[Any, Any, str | None, int | None]] = deque()
        self._failed_jobs: deque[tuple[Any, str | None]] = deque()
        self._idle_timer: threading.Timer | None = None
        self._capture_watchdog: threading.Timer | None = None
        self._model_status_timer: threading.Timer | None = None
        self._model_load_started_at: float | None = None
        self._last_callback_count = 0
        self._last_callback_at: float | None = None
        self._no_data_warned = False
        self._input_level = 0.0
        self._input_warning: str | None = None
        self._near_zero_threshold = 0.0001
        self._near_zero_warning_sec = 5.0
        self._near_zero_since: float | None = None
        self._no_data_warning_sec = 1.0
        self._no_data_error_sec = 3.0
        self._alert_sound = select_alert_sound()
        self._alert_sound_enabled = True
        self._alert_on_no_speech = True
        self._heard_any_audio = False
        self._no_speech_alerted = False
        self._tray: pystray.Icon | None = None
        self._stop_feedback = False
        self._setup_error: str | None = None
        # The hotkey listener starts before the capture path exists, so presses
        # during startup must be answered instead of raising or being ignored.
        self._capture_ready = False
        self._startup_started_at: float | None = None
        self._startup_notice_at = 0.0
        self._capture_started_at: float | None = None
        self._vad_speaking = False
        self._pause_progress = 0.0
        self._last_icon_level_update_at = 0.0
        self._last_bus_level_push_at = 0.0
        self._preview_before_copy = False
        self._overlay_enabled = True
        self._overlay_theme = "smoke"
        self._overlay_style = "pill"
        self._overlay_show_subtitle = True
        self._menu_update_pending = False
        self._overlay: Any = None
        self._workbench_server: Any = None
        self._bus = UIEventBus()
        self._ui_actions = UIActions(
            toggle_recording=self._action_toggle_recording,
            cancel_recording=self._action_cancel_recording,
            toggle_model=self._action_toggle_model,
            set_idle_unload=self._action_set_idle_unload,
            copy_text=self._action_copy_text,
            set_preview_mode=self._action_set_preview_mode,
            confirm_preview=self._action_confirm_preview,
            dismiss_preview=self._action_dismiss_preview,
            open_workbench=self._action_open_workbench,
            toggle_overlay=self._action_toggle_overlay,
            save_overlay_position=self._action_save_overlay_position,
            set_overlay_show_subtitle=self._action_set_overlay_show_subtitle,
            set_overlay_theme=self._action_set_overlay_theme,
            set_overlay_subtitle_position=self._action_set_overlay_subtitle_position,
            edit_job_text=self._action_edit_job_text,
            reload_runtime_settings=self._action_reload_runtime_settings,
        )

    def _status_menu_label(self) -> str:
        base = LABELS[self._state]
        if self._state is State.ERROR:
            detail = self._setup_error or self._lifecycle.snapshot.error
            if detail:
                short = detail[:48] + ("…" if len(detail) > 48 else "")
                return f"異常：{short}"
        return f"{base} ({self._hotkey_label})"

    def run(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem(lambda item: self._status_menu_label(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("開啟操作工作台", self._on_open_workbench),
            pystray.MenuItem(
                lambda item: f"取消目前錄音 ({self._cancel_hotkey_label})",
                self._on_cancel_capture,
                visible=lambda item: self._lifecycle.snapshot.capture is CaptureState.RECORDING,
            ),
            pystray.MenuItem(
                lambda item: (
                    "重試初始化"
                    if self._setup_error
                    else "載入／重試模型"
                    if self._lifecycle.snapshot.model in (ModelState.UNLOADED, ModelState.ERROR)
                    else "載入完成後立即卸載"
                    if self._state is State.LOADING
                    else "卸載模型（釋放顯卡）"
                ),
                self._on_toggle_model,
                enabled=lambda item: (
                    self._state in (State.IDLE, State.LOADING, State.UNLOADED, State.ERROR)
                ),
            ),
            pystray.MenuItem(
                "近期結果",
                pystray.Menu(self._recent_menu_items),
                visible=lambda item: self._recent_results_enabled,
            ),
            pystray.MenuItem(
                lambda item: f"重試失敗工作（{len(self._failed_jobs)}）",
                self._on_retry_failed,
                visible=lambda item: bool(self._failed_jobs),
            ),
            pystray.MenuItem("自動卸載", pystray.Menu(self._idle_menu_items)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "浮動字幕條",
                self._on_toggle_overlay,
                checked=lambda item: self._overlay_enabled,
            ),
            pystray.MenuItem("浮動條外觀", pystray.Menu(self._overlay_appearance_menu_items)),
            pystray.MenuItem(
                "送出前預覽編輯",
                self._on_toggle_preview_mode,
                checked=lambda item: self._preview_before_copy,
            ),
            pystray.MenuItem("開啟設定檔 (config.yaml)", self._on_open_config),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("結束", self._on_quit),
        )
        self._tray = pystray.Icon(
            "asr-input",
            icon=_make_icon(COLORS[State.STARTING]),
            title=f"ASR Input — {LABELS[State.STARTING]}",
            menu=menu,
        )

        def _handle_sigint(sig, frame):
            print("\nCtrl+C — 安全退出中...", flush=True)
            self._on_quit(self._tray, None)

        signal.signal(signal.SIGINT, _handle_sigint)

        self._tray.run(setup=self._on_tray_ready)

    def _on_tray_ready(self, icon: pystray.Icon) -> None:
        """Reveal the icon before importing or initializing heavy components."""
        icon.visible = True
        self._setup()

    def _setup(self) -> None:
        try:
            self._initialize()
        except Exception as exc:
            self._setup_error = f"{type(exc).__name__}: {exc}"
            print(f"啟動失敗：{self._setup_error}", flush=True)
            self._set_state(State.ERROR)
            _silent_notify(self._tray, self._setup_error, "ASR Input 啟動失敗")

    def _initialize(self) -> None:
        self._startup_started_at = time.perf_counter()
        print(
            f"=== 啟動 {datetime.now():%Y-%m-%d %H:%M:%S} — 模式 {self._startup_mode} ===",
            flush=True,
        )

        # Config parsing is pure YAML.  Reading it before any heavy import lets
        # the hotkey listener start while PyTorch and the VAD model still load,
        # so a press during startup gets an explicit answer instead of silence.
        from asr_input.audio.vad_backend import build_vad_model
        from asr_input.config import load_config

        self._config = load_config()
        asr_cfg = self._config["asr"]
        self._device = asr_cfg.get("device", "cuda")
        self._sample_rate = self._config["audio"]["sample_rate"]
        hotkey_cfg = self._config.get("hotkey", {})
        hotkey_str = hotkey_cfg.get("combination", DEFAULT_HOTKEY)
        self._hotkey = _parse_hotkey(hotkey_str)
        self._hotkey_label = hotkey_str.upper()
        cancel_str = hotkey_cfg.get("cancel_combination", DEFAULT_CANCEL_HOTKEY)
        self._cancel_hotkey = _parse_hotkey(cancel_str)
        self._cancel_hotkey_label = cancel_str.upper()

        streaming_cfg = self._config.get("streaming", {})
        self._silence_trigger_ms = streaming_cfg.get("silence_trigger_ms", 1000)
        self._verbose = streaming_cfg.get("verbose", False)
        self._idle_unload_sec = (
            self._config.get("lifecycle", {}).get("idle_unload_minutes", 30) * 60
        )
        self._queue_budget = AudioQueueBudget(float("inf"))
        logging_cfg = self._config.get("logging", {})
        self._logging_mode = logging_cfg.get(
            "mode", "full" if logging_cfg.get("save_audio", True) else "off"
        )
        if self._logging_mode not in {"off", "errors", "full"}:
            raise ValueError(
                f"logging.mode must be off, errors, or full; got {self._logging_mode!r}"
            )
        self._audio_budget_bytes = int(logging_cfg.get("max_audio_gib", 2) * 1024**3)
        self._recovery_enabled = self._config.get("recovery", {}).get("enabled", True)
        self._recovery_max_age_hours = self._config.get("recovery", {}).get("max_age_hours")
        microphone_cfg = self._config.get("microphone", {})
        self._near_zero_threshold = microphone_cfg.get("near_zero_rms", 0.0001)
        self._near_zero_warning_sec = microphone_cfg.get("near_zero_warning_sec", 5.0)
        self._no_data_warning_sec = float(microphone_cfg.get("no_data_warning_sec", 1.0))
        self._no_data_error_sec = float(microphone_cfg.get("no_data_error_sec", 3.0))
        self._alert_sound_enabled = bool(microphone_cfg.get("alert_sound", True))
        self._alert_on_no_speech = bool(microphone_cfg.get("alert_on_no_speech", True))
        history_cfg = self._config.get("history", {})
        self._recent_results_enabled = history_cfg.get("recent_results_enabled", True)
        self._recent_results_limit = history_cfg.get("recent_results_limit", 20)
        self._recent_menu_limit = history_cfg.get("tray_recent_limit", 5)

        self._listen_hotkey()
        print(
            f"快捷鍵已註冊: {self._hotkey_label}；錄音就緒前按下會回報啟動進度",
            flush=True,
        )

        # Heavy imports belong here: the tray icon is visible and the hotkey now
        # answers.  With the torch VAD backend `import torch` dominates a cold
        # start and is highly cache-dependent -- measured on the dev machine
        # 2026-09-01: 18.1s for the first import after a long idle, 1.7s once
        # the OS file cache was warm.  The ONNX backend skips it entirely, so
        # the cost is timed here to record which case each launch actually hit.
        vad_cfg = self._config.get("vad", {})
        self._vad_backend = vad_cfg.get("backend", "onnx")
        torch_sec = 0.0
        if self._vad_backend == "torch":
            torch_t0 = time.perf_counter()
            import torch  # noqa: F401

            torch_sec = time.perf_counter() - torch_t0
            print(f"[計時] import torch: {torch_sec:.1f}s", flush=True)

        from asr_input.asr import build_engine
        from asr_input.main import build_pipeline
        from asr_input.output.clipboard import ClipboardOutput

        self._engine = build_engine(asr_cfg, vad_cfg=None)
        self._pipeline = build_pipeline(self._config, include_output=False)
        self._clipboard = ClipboardOutput()
        from asr_input.output.history_store import HistoryStore

        self._history_store = HistoryStore()
        if self._recovery_max_age_hours is not None:
            self._history_store.expire_recovery(self._recovery_max_age_hours)
        saved_idle_minutes = self._history_store.get_setting("idle_unload_minutes")
        if saved_idle_minutes is not None:
            self._idle_unload_sec = int(saved_idle_minutes) * 60
        self._init_ui_from_config()

        print(f"載入 VAD 模型（{self._vad_backend}）...", flush=True)
        t0 = time.perf_counter()
        self._vad_model = build_vad_model(vad_cfg)
        vad_sec = time.perf_counter() - t0
        print("VAD 模型載入完成!", flush=True)

        audio_sec = self._prewarm_audio_backend()
        self._recording = self._build_recording_session()
        self._capture_ready = True
        recovery_effects = self._restore_pending_jobs()
        ready_sec = time.perf_counter() - self._startup_started_at
        torch_note = (
            f"import torch: {torch_sec:.1f}s"
            if self._vad_backend == "torch"
            else "import torch: 略過"
        )
        print(
            f"[計時] {torch_note} / 載 CPU VAD（{self._vad_backend}）: {vad_sec:.1f}s / "
            f"音訊驅動初始化: {audio_sec:.1f}s / "
            f"可錄音就緒: {ready_sec:.1f}s / Whisper: 尚未載入",
            flush=True,
        )

        self._refresh_state()
        model_message = (
            "Whisper 正在背景預載"
            if self._startup_mode == "manual"
            else "Whisper 將在首次使用時載入"
        )
        _silent_notify(
            self._tray,
            f"錄音已就緒 — {self._hotkey_label}；{model_message}",
            "ASR Input",
        )
        self._execute_effects(self._startup_effects(recovery_effects))
        self._listen_hotkey()

    @staticmethod
    def _prewarm_audio_backend() -> float:
        """Initialize PortAudio before announcing that recording is ready.

        `import sounddevice` runs `Pa_Initialize`, which enumerates every audio
        device.  Done lazily on the first hotkey press, that cost lands between
        the press and the first captured frame, and speech in that gap is lost.
        Right after a reboot it is suspected to take several seconds (the first
        recordings of 2026-10-14, 12-10 and 12-12 began mid-speech; the warm
        cost measured 2026-12-12 is 0.3s).  A failure here is not fatal: the
        first recording reports the real microphone error.
        """
        t0 = time.perf_counter()
        try:
            import sounddevice as sd

            sd.query_devices()
        except Exception as exc:
            print(f"音訊驅動預先初始化失敗（第一次錄音時再試）：{exc}", flush=True)
        return time.perf_counter() - t0

    def _startup_effects(self, recovery_effects: tuple[Effect, ...]) -> tuple[Effect, ...]:
        effects = list(recovery_effects)
        if self._startup_mode == "manual":
            effects.extend(self._lifecycle.request_model_load())
        return tuple(effects)

    def _build_recording_session(self):
        from asr_input.audio.streaming_vad import StreamingVAD
        from asr_input.recording import RecordingSession

        vad_cfg = self._config.get("vad", {})
        streaming_cfg = self._config.get("streaming", {})

        def make_segmenter(callback, event_callback):
            vad = StreamingVAD(
                on_speech_segment=callback,
                on_decision_event=event_callback,
                sample_rate=self._sample_rate,
                threshold=vad_cfg.get("threshold", 0.5),
                min_speech_ms=vad_cfg.get("min_speech_duration_ms", 250),
                silence_trigger_ms=self._silence_trigger_ms,
                silence_min_ms=streaming_cfg.get("silence_min_ms", 300),
                ramp_start_sec=streaming_cfg.get("ramp_start_sec", 10.0),
                ramp_end_sec=streaming_cfg.get("ramp_end_sec", 25.0),
                speech_pad_ms=vad_cfg.get("speech_pad_ms", 100),
                max_segment_sec=streaming_cfg.get("max_segment_sec", 30.0),
                min_energy=streaming_cfg.get("min_energy", 0.005),
                min_segment_sec=streaming_cfg.get("min_segment_sec", 0.0),
                hold_max_gap_ms=streaming_cfg.get("hold_max_gap_ms", 3000),
                max_total_sec=streaming_cfg.get("max_total_sec", 29.5),
                cap_search_sec=streaming_cfg.get("cap_search_sec", 3.0),
                verbose=self._verbose,
            )
            vad.load(self._vad_model)
            return vad

        return RecordingSession(
            make_segmenter,
            sample_rate=self._sample_rate,
            level_updates_hz=12.0,
            on_level=self._on_input_level,
            on_vad_state=self._on_vad_state,
            on_status=self._on_capture_status,
            on_segment=self._on_captured_segment,
        )

    def _listen_hotkey(self) -> None:
        if self._keyboard_listener is not None:
            return
        listener = keyboard.Listener(
            on_press=self._on_key_press,
            on_release=self._on_key_release,
        )
        listener.start()
        self._keyboard_listener = listener

    def _on_key_press(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        try:
            self._pressed_keys.add(self._normalize_key(key))
            if self._hotkey_latch.update(self._hotkey.issubset(self._pressed_keys)):
                self._toggle()
            if self._cancel_latch.update(self._cancel_hotkey.issubset(self._pressed_keys)):
                if self._lifecycle.snapshot.capture is CaptureState.RECORDING:
                    self._on_cancel_capture(self._tray, None)
        except Exception as exc:
            # pynput terminates its listener when a callback lets an exception
            # escape.  A presentation-only failure (for example, printing an
            # emoji to a CP950 redirected stream) must never disable the only
            # way the user has to stop an active recording.
            with contextlib.suppress(OSError, UnicodeError):
                print(
                    f"Hotkey callback failed: {type(exc).__name__}: {exc!r}",
                    flush=True,
                )

    def _on_key_release(self, key: keyboard.Key | keyboard.KeyCode | None) -> None:
        self._pressed_keys.discard(self._normalize_key(key))
        self._hotkey_latch.update(self._hotkey.issubset(self._pressed_keys))
        self._cancel_latch.update(self._cancel_hotkey.issubset(self._pressed_keys))

    @staticmethod
    def _normalize_key(key: keyboard.Key | keyboard.KeyCode | None):
        if isinstance(key, keyboard.KeyCode):
            if key.vk is not None:
                return keyboard.KeyCode.from_vk(key.vk)
            if key.char is not None:
                return keyboard.KeyCode.from_vk(ord(key.char.upper()))
        return key

    def _toggle(self) -> None:
        if self._closing:
            return
        if not self._capture_ready:
            self._notify_startup_pending()
            return
        with self._lock:
            if self._lifecycle.snapshot.capture is CaptureState.RECORDING:
                effects = self._lifecycle.end_capture()
            else:
                if self._lifecycle.snapshot.capture is CaptureState.ERROR:
                    self._lifecycle.clear_capture_error()
                effects = self._lifecycle.begin_capture()
        self._refresh_state()
        self._execute_effects(effects)

    def _notify_startup_pending(self) -> None:
        """Answer a hotkey press that arrives before the capture path exists.

        The listener is deliberately live during startup so the user learns why
        nothing is recording; without this the press is silently dropped and the
        app looks broken.  Repeated presses are throttled so a held or retried
        chord does not queue a burst of notifications.
        """
        now = time.monotonic()
        if now - self._startup_notice_at < 3.0:
            return
        self._startup_notice_at = now
        if self._setup_error:
            message = f"啟動失敗，尚無法錄音：{self._setup_error}"
        else:
            elapsed = (
                time.perf_counter() - self._startup_started_at
                if self._startup_started_at is not None
                else 0.0
            )
            message = f"啟動中（已 {elapsed:.0f} 秒），錄音尚未就緒；就緒時會另行通知。"
        print(message, flush=True)
        _silent_notify(self._tray, message, "ASR Input")

    def _on_toggle_model(self, icon, item) -> None:
        if self._setup_error:
            self._setup_error = None
            self._set_state(State.STARTING)
            threading.Thread(target=self._setup, daemon=True).start()
            return
        with self._lock:
            if self._lifecycle.snapshot.model in (ModelState.UNLOADED, ModelState.ERROR):
                effects = self._lifecycle.request_model_load()
            else:
                effects = self._lifecycle.request_unload()
        self._refresh_state()
        self._execute_effects(effects)

    def _execute_effects(self, effects: tuple[Effect, ...]) -> None:
        for effect in effects:
            if effect.kind is EffectKind.CANCEL_IDLE_UNLOAD:
                self._cancel_idle_timer()
            elif effect.kind is EffectKind.START_CAPTURE:
                self._start_capture()
            elif effect.kind is EffectKind.STOP_CAPTURE:
                # This only closes the microphone and freezes the captured job;
                # ASR runs elsewhere.  Keeping it synchronous prevents a fast
                # next press from overlapping the previous stream teardown.
                self._stop_capture()
            elif effect.kind is EffectKind.CANCEL_CAPTURE:
                self._cancel_capture()
            elif effect.kind is EffectKind.LOAD_MODEL:
                threading.Thread(
                    target=self._load_model,
                    args=(effect.generation,),
                    daemon=True,
                ).start()
            elif effect.kind is EffectKind.UNLOAD_MODEL:
                threading.Thread(
                    target=self._unload_model,
                    args=(effect.generation,),
                    daemon=True,
                ).start()
            elif effect.kind is EffectKind.TRANSCRIBE_NEXT:
                self._asr_thread = threading.Thread(target=self._transcribe_next, daemon=True)
                self._asr_thread.start()
            elif effect.kind is EffectKind.SCHEDULE_IDLE_UNLOAD:
                self._schedule_idle_timer(effect.generation)

    def _start_capture(self) -> None:
        self._input_warning = None
        self._near_zero_since = None
        self._heard_any_audio = False
        self._no_speech_alerted = False
        self._vad_speaking = False
        self._pause_progress = 0.0
        self._capture_started_at = time.monotonic()
        with self._live_lock:
            self._capture_generation += 1
            self._stop_feedback = False
            self._stop_feedback_generation = None
            self._stop_feedback_segment_count = 0
            self._live_transcriber = None
            self._live_segment_cursor = 0
            self._segment_transcribing = False
        try:
            self._recording.start()
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            with self._lock:
                self._lifecycle.capture_failed(message)
            self._refresh_state()
            _silent_notify(self._tray, message, "ASR Input 麥克風啟動失敗")
            return
        self._bus.begin_session(phase="recording", capture_elapsed_sec=0.0)
        self._refresh_state()
        self._maybe_start_live_transcription()
        self._start_capture_watchdog()
        open_sec = time.monotonic() - self._capture_started_at
        print(
            f"錄音中（{datetime.now():%H:%M:%S}，開麥克風 {open_sec:.2f}s）；再按一次快捷鍵結束",
            flush=True,
        )

    def _on_cancel_capture(self, icon, item) -> None:
        if self._closing:
            return
        with self._lock:
            effects = self._lifecycle.cancel_capture()
        if not effects:
            return
        self._refresh_state()
        self._execute_effects(effects)

    def _cancel_capture(self) -> None:
        self._stop_capture_watchdog()
        self._input_warning = None
        self._near_zero_since = None
        self._vad_speaking = False
        self._pause_progress = 0.0
        self._capture_started_at = None
        with self._live_lock:
            self._capture_generation += 1
            self._stop_feedback = False
            self._stop_feedback_generation = None
            self._stop_feedback_segment_count = 0
            live_transcriber, self._live_transcriber = self._live_transcriber, None
            self._live_segment_cursor = 0
            self._segment_transcribing = False
        if self._recording is not None and self._recording.recording:
            self._recording.abort()
        if live_transcriber is not None:
            with contextlib.suppress(Exception):
                live_transcriber.finish_segment_stream()
        self._bus.update(
            event_type="capture_cancelled",
            phase="idle" if self._lifecycle.snapshot.model is ModelState.READY else "unloaded",
            recording=False,
            transcribing=False,
            vad_speaking=False,
            capture_elapsed_sec=0.0,
            vad_segment_count=0,
            live_segments=(),
            accumulated_text="",
            warning=None,
        )
        self._refresh_state()
        print("已取消本次錄音。", flush=True)
        _silent_notify(self._tray, "已取消本次錄音，未覆寫剪貼簿", "ASR Input")

    def _stop_capture(self) -> None:
        with self._live_lock:
            generation = self._capture_generation
            self._stop_feedback = True
            self._stop_feedback_generation = generation
            self._stop_feedback_segment_count = len(self._recording.segments)
        self._update_runtime_icon()
        try:
            self._stop_capture_watchdog()
            result = self._recording.stop()
            self._stop_feedback_segment_count = len(result.segments)
            with self._live_lock:
                live_transcriber = self._live_transcriber
                self._live_transcriber = None
                if live_transcriber is not None:
                    for segment in result.segments[self._live_segment_cursor :]:
                        live_transcriber.feed_segment(segment.audio, list(segment.probabilities))
                    self._live_segment_cursor = len(result.segments)
                    live_transcriber.finish_segment_stream()
            with self._lock:
                self._captured_jobs.append((result, live_transcriber, generation))
                start_finalizer = not self._finalizer_running
                self._finalizer_running = True
            first_frame_delay = getattr(result, "first_frame_delay_sec", None)
            first_frame = (
                f"，按下到第一筆音訊 {first_frame_delay:.2f}s"
                if first_frame_delay is not None
                else ""
            )
            print(
                f"錄音完成（{datetime.now():%H:%M:%S}）：{result.duration_sec:.1f}s，正在保存並排隊 "
                f"({len(result.segments)} 個語音片段{first_frame})",
                flush=True,
            )
            if not result.segments:
                # Nothing was captured, so there will be no result notification
                # later to tell the user the recording was wasted.
                message = f"這次錄音 {result.duration_sec:.1f} 秒沒有偵測到語音"
                _silent_notify(self._tray, message, "ASR Input 沒有錄到聲音")
                self._alert_no_speech()
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            with self._lock:
                self._lifecycle.capture_failed(message)
            self._clear_stop_feedback(generation)
            self._refresh_state()
            _silent_notify(self._tray, message, "ASR Input 錄音收尾失敗")
            return
        self._refresh_state()
        if start_finalizer:
            self._finalizer_thread = threading.Thread(
                target=self._finalize_captured_jobs, daemon=True
            )
            self._finalizer_thread.start()

    def _clear_stop_feedback(self, generation: int) -> None:
        with self._live_lock:
            if self._stop_feedback_generation != generation:
                return
            self._stop_feedback = False
            self._stop_feedback_generation = None
            self._stop_feedback_segment_count = 0

    def _finalize_captured_jobs(self) -> None:
        while True:
            with self._lock:
                if not self._captured_jobs:
                    self._finalizer_running = False
                    return
                result, transcriber, generation = self._captured_jobs.popleft()
            try:
                job_id = self._persist_pending(result)
            except Exception as exc:
                message = f"{type(exc).__name__}: {exc}"
                with self._lock:
                    self._failed_jobs.append((result, None))
                    self._lifecycle.capture_failed(message)
                self._clear_stop_feedback(generation)
                self._refresh_state()
                _silent_notify(self._tray, message, "ASR Input 錄音保存失敗")
                continue
            with self._lock:
                accepted, warning = self._queue_budget.try_add(result.duration_sec)
                if accepted:
                    self._pending_jobs.append((result, transcriber, job_id, generation))
                    effects = self._lifecycle.queue_job()
            if not accepted:
                message = "待辨識音訊已達安全上限；本段已保存在復原資料庫，未被刪除。"
                if job_id is not None:
                    self._history_store.fail(job_id, message)
                _silent_notify(self._tray, message, "ASR Input 佇列已滿")
                self._clear_stop_feedback(generation)
                self._refresh_state()
                continue
            if warning:
                _silent_notify(
                    self._tray,
                    "待辨識音訊已接近安全上限，請讓佇列完成或檢查模型錯誤。",
                    "ASR Input 佇列提醒",
                )
            self._refresh_state()
            self._execute_effects(effects)

    def _recent_menu_items(self):
        if self._history_store is None:
            return (pystray.MenuItem("尚未完成初始化", None, enabled=False),)
        recent = self._history_store.recent(
            limit=min(self._recent_menu_limit, self._recent_results_limit)
        )
        if not recent:
            return (pystray.MenuItem("尚無辨識結果", None, enabled=False),)

        def copy_result(text: str):
            def action(icon, item):
                self._clipboard.process(text)
                _silent_notify(self._tray, f"已複製（{len(text)} 字）", "ASR Input")

            return action

        prefixes = ("① 最新", "②", "③", "④", "⑤")

        def prefix(index: int) -> str:
            return prefixes[index] if index < len(prefixes) else f"{index + 1}."

        def format_label(index: int, job) -> str:
            text = job.text or ""
            hhmm = ""
            if getattr(job, "created_at", None):
                try:
                    dt = datetime.fromisoformat(job.created_at)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=UTC)
                    hhmm = " " + dt.astimezone().strftime("%H:%M")
                except ValueError:
                    hhmm = ""
            snippet = text[:24] + ("…" if len(text) > 24 else "")
            return f"{prefix(index)}{hhmm} ({len(text)}字)｜{snippet}"

        return tuple(
            pystray.MenuItem(
                format_label(index, job),
                copy_result(job.text or ""),
            )
            for index, job in enumerate(recent)
        )

    def _idle_menu_items(self):
        choices = (("永不", 0), ("15 分鐘", 15), ("30 分鐘", 30), ("60 分鐘", 60))

        def select(minutes: int):
            def action(icon, item):
                self._idle_unload_sec = minutes * 60
                self._history_store.set_setting("idle_unload_minutes", str(minutes))
                with self._lock:
                    effects = self._lifecycle.reschedule_idle_unload()
                self._execute_effects(effects)

            return action

        return tuple(
            pystray.MenuItem(
                label,
                select(minutes),
                checked=lambda item, minutes=minutes: self._idle_unload_sec == minutes * 60,
                radio=True,
            )
            for label, minutes in choices
        )

    def _on_retry_failed(self, icon, item) -> None:
        effects: list[Effect] = []
        while True:
            with self._lock:
                if not self._failed_jobs:
                    break
                captured_or_stored, job_id = self._failed_jobs[0]
                duration_sec = (
                    captured_or_stored.duration_sec
                    if hasattr(captured_or_stored, "duration_sec")
                    else captured_or_stored.received_frames / captured_or_stored.sample_rate
                )
                accepted, _warning = self._queue_budget.try_add(duration_sec)
                if not accepted:
                    break
                self._failed_jobs.popleft()
            try:
                result = (
                    self._decode_stored_capture(captured_or_stored)
                    if hasattr(captured_or_stored, "audio_path")
                    else captured_or_stored
                )
            except Exception as exc:
                self._queue_budget.remove(duration_sec)
                message = f"recovery decode failed: {type(exc).__name__}: {exc}"
                if job_id is not None:
                    self._history_store.fail(job_id, message)
                _silent_notify(self._tray, message, "ASR Input 復原失敗")
                continue
            with self._lock:
                self._pending_jobs.append((result, None, job_id, None))
                if job_id is not None:
                    self._history_store.mark_pending(job_id)
                effects.extend(self._lifecycle.queue_job())
        self._refresh_state()
        self._execute_effects(tuple(effects))

    def _persist_pending(self, result) -> str | None:
        try:
            return self._history_store.create_pending(
                result.audio,
                sample_rate=result.sample_rate,
                received_frames=result.received_frames,
                persist_audio=self._recovery_enabled or self._logging_mode != "off",
                metadata={
                    "callback_count": result.callback_count,
                    "stream_open_sec": getattr(result, "stream_open_sec", None),
                    "first_frame_delay_sec": getattr(result, "first_frame_delay_sec", None),
                    "asr_config": self._config.get("asr", {}),
                    "vad_config": self._config.get("vad", {}),
                    "streaming_config": self._config.get("streaming", {}),
                    "status_events": [
                        {
                            "sample_offset": event.sample_offset,
                            "message": event.message,
                        }
                        for event in result.status_events
                    ],
                    "gap_events": [
                        {
                            "sample_offset": event.sample_offset,
                            "expected_adc_time": event.expected_adc_time,
                            "actual_adc_time": event.actual_adc_time,
                            "gap_sec": event.gap_sec,
                        }
                        for event in result.gap_events
                    ],
                    "vad_events": [
                        {
                            "kind": event.kind,
                            "start_sample": event.start_sample,
                            "end_sample": event.end_sample,
                            "reason": event.reason,
                            "rms": event.rms,
                            "probability_count": event.probability_count,
                            "probability_min": event.probability_min,
                            "probability_max": event.probability_max,
                            "probability_mean": event.probability_mean,
                        }
                        for event in result.vad_events
                    ],
                },
            )
        except Exception as exc:
            message = f"無法建立復原快取：{type(exc).__name__}: {exc}"
            print(message, flush=True)
            _silent_notify(self._tray, message, "ASR Input 記錄警告")
            return None

    def _restore_pending_jobs(self) -> tuple[Effect, ...]:
        if not self._recovery_enabled:
            return ()
        effects: list[Effect] = []
        restored = 0
        deferred = 0
        for stored in self._history_store.recoverable():
            if stored.audio_path is None or not stored.audio_path.exists():
                continue
            duration_sec = stored.received_frames / stored.sample_rate
            accepted, _warning = self._queue_budget.try_add(duration_sec)
            if not accepted:
                deferred += 1
                continue
            try:
                result = self._decode_stored_capture(stored)
            except Exception as exc:
                self._queue_budget.remove(duration_sec)
                self._history_store.fail(
                    stored.id, f"recovery decode failed: {type(exc).__name__}: {exc}"
                )
                continue
            self._pending_jobs.append((result, None, stored.id, None))
            if stored.state == "failed":
                self._history_store.mark_pending(stored.id)
            effects.extend(self._lifecycle.queue_job())
            restored += 1
        if deferred:
            _silent_notify(
                self._tray,
                f"另有 {deferred} 筆復原工作超過記憶體安全上限，仍保留在資料庫。",
                "ASR Input 復原佇列",
            )
        if restored:
            effects.extend(self._lifecycle.request_model_load())
            print(f"復原 {restored} 筆未完成錄音，將依序辨識。", flush=True)
        return tuple(effects)

    def _decode_stored_capture(self, stored):
        import soundfile as sf

        audio, sample_rate = sf.read(stored.audio_path, dtype="float32")
        if sample_rate != self._sample_rate:
            raise ValueError(f"sample rate {sample_rate} does not match {self._sample_rate}")
        self._recording.begin()
        for start in range(0, len(audio), 1024):
            self._recording.feed(audio[start : start + 1024])
        return self._recording.stop()

    def _load_model(self, generation: int) -> None:
        self._model_load_started_at = time.monotonic()
        self._start_model_status_timer()
        stall_probe = _StallProbe()
        try:
            print("背景載入 Whisper 模型中...", flush=True)
            self._engine.load()
        except Exception as exc:
            stall_probe.stop()
            message = f"{type(exc).__name__}: {exc}"
            with self._lock:
                self._lifecycle.model_failed(generation, message)
            print(f"[計時] Whisper 載入失敗於 {self._model_load_elapsed():.1f}s", flush=True)
            self._stop_model_status_timer()
            self._refresh_state()
            _silent_notify(self._tray, message, "ASR Input 模型載入失敗；可重試")
            return
        with self._lock:
            effects = self._lifecycle.model_ready(generation)
        load_sec = self._model_load_elapsed()
        self._stop_model_status_timer()
        max_stall, long_stalls = stall_probe.stop()
        print(
            f"Whisper 模型載入完成 [計時] {load_sec:.1f}s"
            f"（載入期間 Python 執行緒最長停頓 {max_stall:.2f}s，超過 0.3s 共 {long_stalls} 次）",
            flush=True,
        )
        self._refresh_state()
        self._execute_effects(effects)

        self._maybe_start_live_transcription()

    def _model_load_elapsed(self) -> float:
        started = self._model_load_started_at
        return 0.0 if started is None else time.monotonic() - started

    def _unload_model(self, generation: int) -> None:
        try:
            self._engine.unload()
            # `empty_cache()` only releases PyTorch's caching allocator.  With
            # the ONNX VAD backend nothing in this process ever allocates
            # through torch, so importing it here would pay the full cold-start
            # import cost to free nothing.  faster-whisper frees its own
            # CTranslate2 memory in `engine.unload()` either way.
            if self._device != "cpu" and "torch" in sys.modules:
                import torch

                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            with self._lock:
                self._lifecycle.model_unload_failed(generation, message)
            self._refresh_state()
            _silent_notify(self._tray, message, "ASR Input 模型卸載失敗；可重試")
            return
        with self._lock:
            effects = self._lifecycle.model_unloaded(generation)
        self._refresh_state()
        print("模型已卸載，顯卡記憶體已釋放。", flush=True)
        self._execute_effects(effects)

    def _new_transcriber(self, logger=None):
        from asr_input.streaming import StreamingSession

        vad_cfg = self._config.get("vad", {})
        streaming_cfg = self._config.get("streaming", {})
        return StreamingSession(
            engine=self._engine,
            pipeline=self._pipeline,
            vad_model=self._vad_model,
            sample_rate=self._sample_rate,
            silence_trigger_ms=self._silence_trigger_ms,
            silence_min_ms=streaming_cfg.get("silence_min_ms", 300),
            ramp_start_sec=streaming_cfg.get("ramp_start_sec", 10.0),
            ramp_end_sec=streaming_cfg.get("ramp_end_sec", 25.0),
            vad_threshold=vad_cfg.get("threshold", 0.5),
            min_speech_ms=vad_cfg.get("min_speech_duration_ms", 250),
            speech_pad_ms=vad_cfg.get("speech_pad_ms", 100),
            max_segment_sec=streaming_cfg.get("max_segment_sec", 30.0),
            min_energy=streaming_cfg.get("min_energy", 0.005),
            min_segment_sec=streaming_cfg.get("min_segment_sec", 0.0),
            hold_max_gap_ms=streaming_cfg.get("hold_max_gap_ms", 3000),
            max_total_sec=streaming_cfg.get("max_total_sec", 29.5),
            cap_search_sec=streaming_cfg.get("cap_search_sec", 3.0),
            junction_ellipsis_to_comma=streaming_cfg.get("junction_ellipsis_to_comma", False),
            hallucination_threshold_sec=streaming_cfg.get("hallucination_threshold_sec", 1.5),
            min_hallucination_audio_sec=streaming_cfg.get("min_hallucination_audio_sec", 3.0),
            fallback_silence_ms=streaming_cfg.get("fallback_silence_ms", [500, 300]),
            fallback_rms_target=streaming_cfg.get("fallback_rms_target", 0.05),
            audio_features=self._config.get("logging", {}).get("audio_features", True),
            on_partial=self._on_partial_result,
            on_transcribing=self._on_transcribing,
            on_segment_done=self._on_segment_done,
            on_segment_event=self._on_segment_event,
            verbose=self._verbose,
            session_logger=logger,
        )

    def _maybe_start_live_transcription(self) -> None:
        """Attach ASR to the active capture as soon as the engine is available."""
        if not self._recording or not self._recording.recording:
            return
        snapshot = self._lifecycle.snapshot
        if snapshot.model is not ModelState.READY or snapshot.transcribing:
            return
        with self._lock:
            if self._pending_jobs or self._captured_jobs or self._finalizer_running:
                return
        with self._live_lock:
            if self._live_transcriber is not None or not self._recording.recording:
                return
            transcriber = self._new_transcriber()
            transcriber.start_segment_stream()
            segments = self._recording.segments
            for segment in segments:
                transcriber.feed_segment(segment.audio, list(segment.probabilities))
            self._live_segment_cursor = len(segments)
            self._live_transcriber = transcriber
        self._update_runtime_icon()

    def _on_captured_segment(self, segment, index: int) -> None:
        """Feed each primary VAD segment live, skipping catch-up duplicates."""
        self._bus.update(event_type=None, vad_segment_count=index + 1)
        with self._live_lock:
            if self._live_transcriber is None or index < self._live_segment_cursor:
                return
            self._live_transcriber.feed_segment(segment.audio, list(segment.probabilities))
            self._live_segment_cursor = index + 1
        self._update_runtime_icon()

    def _transcribe_next(self) -> None:
        with self._lock:
            result, existing_transcriber, job_id, generation = self._pending_jobs.popleft()
            self._queue_budget.remove(result.duration_sec)
        self._transcriber = existing_transcriber or self._new_transcriber()
        try:
            if existing_transcriber is None:
                segments = [
                    (segment.audio, list(segment.probabilities)) for segment in result.segments
                ]
                self._transcriber.start_from_segments(segments)
            full_text = self._transcriber.stop()
            segment_count = self._transcriber.segment_count
            segment_stats = self._transcriber.segment_stats
            for stat, captured in zip(segment_stats, result.segments, strict=False):
                stat["start_sample"] = captured.start_sample
                stat["end_sample"] = captured.end_sample
            if job_id is not None:
                self._history_store.record_segments(job_id, segment_stats)
                self._label_diagnostic_candidates(job_id, segment_stats, result)
                self._history_store.complete(
                    job_id,
                    full_text,
                    retain_audio=self._logging_mode == "full",
                )
                self._history_store.enforce_audio_budget(self._audio_budget_bytes)
            if full_text.strip():
                if self._preview_before_copy:
                    print(f"待確認: {segment_count} 段, 結果: {full_text}", flush=True)
                    self._bus.set_pending_preview(
                        {"job_id": job_id, "text": full_text, "chars": len(full_text)}
                    )
                    _silent_notify(
                        self._tray,
                        f"辨識完成（{len(full_text)} 字），請於浮動條確認後複製",
                        "ASR Input 待確認",
                    )
                else:
                    self._clipboard.process(full_text)
                    print(f"完成: {segment_count} 段, 結果: {full_text}", flush=True)
                    self._bus.finish_result(
                        {"job_id": job_id, "text": full_text, "chars": len(full_text)},
                        phase="copied",
                    )
                    notify_text = full_text[:250] + "…" if len(full_text) > 250 else full_text
                    _silent_notify(self._tray, notify_text, "ASR Input")
            else:
                print("（沒有辨識到文字）", flush=True)
                self._bus.finish_result(None, phase="empty")
                if getattr(result, "segments", ()):
                    _silent_notify(
                        self._tray,
                        "未偵測到可用內容，已保留原剪貼簿",
                        "ASR Input",
                    )
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            if job_id is not None:
                self._history_store.fail(job_id, message)
            with self._lock:
                self._failed_jobs.append((result, job_id))
                effects = self._lifecycle.job_failed(message)
            _silent_notify(self._tray, message, "ASR Input 辨識失敗")
        else:
            with self._lock:
                effects = self._lifecycle.job_completed()
        finally:
            self._transcriber = None
            self._segment_transcribing = False
            if generation is not None:
                self._clear_stop_feedback(generation)
        self._refresh_state()
        self._execute_effects(effects)
        self._maybe_start_live_transcription()

    def _label_diagnostic_candidates(self, job_id: str, stats: list[dict], result) -> None:
        threshold = self._config.get("streaming", {}).get("hallucination_threshold_sec", 1.5)
        for index, stat in enumerate(stats):
            if stat.get("transcribe_sec", 0) > threshold:
                self._history_store.add_corpus_label(
                    job_id,
                    "slow-transcription",
                    segment_index=index,
                    source="derived",
                    reason=f"absolute transcription time exceeded {threshold}s",
                )
            if stat.get("fallback"):
                self._history_store.add_corpus_label(
                    job_id,
                    "fallback",
                    segment_index=index,
                    source="observed",
                    reason="runtime fallback path executed",
                )
            if stat.get("fallback_exhausted"):
                self._history_store.add_corpus_label(
                    job_id,
                    "fallback-exhausted",
                    segment_index=index,
                    source="observed",
                    reason="all configured resegmentation thresholds remained slow",
                )
            if stat.get("rejected") or stat.get("rejected_sub_segments"):
                self._history_store.add_corpus_label(
                    job_id,
                    "hallucination-rejected",
                    segment_index=index,
                    source="observed",
                    reason=stat.get(
                        "rejected_reason",
                        f"dropped {stat.get('rejected_sub_segments', 0)} still-slow sub-segments",
                    ),
                )
        if result.status_events or result.gap_events:
            self._history_store.add_corpus_label(
                job_id,
                "capture-warning",
                source="observed",
                reason="; ".join(
                    [event.message for event in result.status_events]
                    + [f"callback gap {event.gap_sec:.3f}s" for event in result.gap_events]
                ),
            )

    def _on_transcribing(self, audio_sec: float) -> None:
        self._segment_transcribing = True
        """Called when a segment starts being transcribed — flash amber."""
        self._bus.update(event_type=None, transcribing=True)
        self._update_runtime_icon()
        if self._tray and self._lifecycle.snapshot.capture is not CaptureState.RECORDING:
            self._set_tray_visual(title=f"ASR Input — 辨識 {audio_sec:.0f}s 音訊中")

    def _on_partial_result(self, latest_segment: str, accumulated: str) -> None:
        """Called from worker thread when a segment is transcribed."""
        self._update_runtime_icon()
        if self._tray and self._lifecycle.snapshot.capture is not CaptureState.RECORDING:
            seg_count = self._transcriber.segment_count if self._transcriber else 0
            char_count = len(accumulated)
            self._set_tray_visual(
                title=f"ASR Input — {seg_count}段 {char_count}字 | {latest_segment[:50]}"
            )

    def _on_segment_event(self, event: dict[str, Any]) -> None:
        self._bus.record_segment_event(event)

    def _on_segment_done(self) -> None:
        self._segment_transcribing = False
        self._bus.update(event_type=None, transcribing=self._lifecycle.snapshot.transcribing)
        self._update_runtime_icon()

    def _on_vad_state(self, speaking: bool, _speech_sec: float) -> None:
        self._vad_speaking = bool(speaking)
        self._pause_progress = float(getattr(self._transcriber, "pause_progress", 0.0) or 0.0)

    def _on_input_level(self, rms: float) -> None:
        """Expose live input without treating ordinary silence as a hard error."""
        self._input_level = rms
        near_zero_message = "未偵測到聲音／可能靜音"
        now = time.monotonic()
        if rms <= self._near_zero_threshold:
            if self._near_zero_since is None:
                self._near_zero_since = now
            elif (
                now - self._near_zero_since >= self._near_zero_warning_sec
                and self._input_warning is None
            ):
                self._input_warning = near_zero_message
                _silent_notify(self._tray, near_zero_message, "ASR Input 麥克風提醒")
                # Only when this capture has never carried audio at all. Pausing
                # mid-sentence is ordinary and must stay silent; a mic that was
                # muted or turned off produces a capture that is silent from the
                # first sample, and that one is worth interrupting the user for.
                if not self._heard_any_audio:
                    self._alert_no_speech()
        else:
            self._heard_any_audio = True
            self._near_zero_since = None
            if self._input_warning == near_zero_message:
                self._input_warning = None
        if now - self._last_bus_level_push_at >= 0.08:
            self._last_bus_level_push_at = now
            elapsed = (
                max(0.0, now - self._capture_started_at)
                if self._capture_started_at is not None
                else 0.0
            )
            self._bus.push_level(
                rms,
                vad_speaking=self._vad_speaking,
                capture_elapsed_sec=elapsed,
                pause_progress=self._pause_progress if self._vad_speaking else 0.0,
            )
        if now - self._last_icon_level_update_at >= 0.25:
            self._last_icon_level_update_at = now
            self._update_runtime_icon()

    def _on_capture_status(self, event) -> None:
        message = event.message
        if "input overflow" in message.lower():
            message = "麥克風資料一度來不及接收，該瞬間可能有少量音訊遺失"
        self._input_warning = message
        print(f"麥克風 callback 警告：{event.message}", flush=True)
        self._refresh_state()
        _silent_notify(self._tray, message, "ASR Input 麥克風警告")

    def _start_capture_watchdog(self) -> None:
        self._stop_capture_watchdog()
        self._last_callback_count = self._recording.callback_count
        self._last_callback_at = time.monotonic()
        self._no_data_warned = False
        self._schedule_capture_watchdog()

    def _schedule_capture_watchdog(self) -> None:
        self._capture_watchdog = threading.Timer(CAPTURE_POLL_SEC, self._check_capture_health)
        self._capture_watchdog.daemon = True
        self._capture_watchdog.start()

    def _alert(self) -> None:
        """Sound the capture-fault alert, if enabled.

        Kept separate from `_silent_notify` on purpose: notifications stay quiet
        because most of them are progress, while "the microphone is delivering
        nothing" is the one case the user must notice while still speaking.
        A failed beep must never take the watchdog thread down with it.
        """
        if not self._alert_sound_enabled:
            return
        try:
            self._alert_sound.play()
        except Exception as exc:  # pragma: no cover - backends already swallow
            print(f"麥克風警示音效失敗：{exc}", flush=True)

    def _alert_no_speech(self) -> None:
        """Sound the "this recording captured nothing" alert, at most once.

        Distinct from the capture-fault alert: the device is healthy and frames
        keep arriving, so nothing here is broken — the recording is simply being
        wasted, which the user can only fix while it is still running.
        """
        if not self._alert_on_no_speech or self._no_speech_alerted:
            return
        self._no_speech_alerted = True
        self._alert()

    def _check_capture_health(self) -> None:
        """Escalate on elapsed silence of the *data stream*, not of the audio.

        The only signal used here is whether callbacks keep delivering frames.
        A quiet room still produces callbacks, so it is handled by the near-zero
        RMS path instead and never reaches this method. Thresholds are in
        seconds rather than a count of polls, so the poll rate can change
        without silently changing how long the user waits to be told.
        """
        if not self._recording or not self._recording.recording:
            return

        callback_count = self._recording.callback_count
        now = time.monotonic()
        if callback_count != self._last_callback_count:
            self._last_callback_count = callback_count
            self._last_callback_at = now
            if self._no_data_warned:
                self._no_data_warned = False
                self._input_warning = None
                self._refresh_state()
            self._schedule_capture_watchdog()
            return

        if self._last_callback_at is None:
            self._last_callback_at = now
            self._schedule_capture_watchdog()
            return

        stalled_sec = now - self._last_callback_at
        # A capture that never produced a single frame is reported differently
        # from one that stopped midway: the first means nothing was recorded at
        # all, the second means the earlier audio is still worth keeping.
        never_started = callback_count == 0

        if stalled_sec >= self._no_data_error_sec:
            if never_started:
                message = f"麥克風自始未送出任何資料（已 {stalled_sec:.1f} 秒）；錄音已停止"
            else:
                message = f"麥克風資料已中斷 {stalled_sec:.1f} 秒；錄音已停止並保留"
            with self._lock:
                self._lifecycle.capture_failed(message)
            self._stop_capture()
            self._refresh_state()
            _silent_notify(self._tray, message, "ASR Input 麥克風錯誤")
            self._alert()
            return

        if stalled_sec >= self._no_data_warning_sec and not self._no_data_warned:
            self._no_data_warned = True
            if never_started:
                self._input_warning = "尚未收到麥克風資料；現在可能錄不到聲音"
            else:
                self._input_warning = "麥克風資料中斷；現在可能錄不到聲音"
            self._refresh_state()
            _silent_notify(self._tray, self._input_warning, "ASR Input 麥克風警告")
            self._alert()

        self._schedule_capture_watchdog()

    def _stop_capture_watchdog(self) -> None:
        timer, self._capture_watchdog = self._capture_watchdog, None
        if timer is not None:
            timer.cancel()

    def _refresh_state(self) -> None:
        snapshot = self._lifecycle.snapshot
        if (
            snapshot.capture is CaptureState.ERROR
            or snapshot.model is ModelState.ERROR
            or snapshot.error is not None
        ):
            state = State.ERROR
        elif snapshot.capture is CaptureState.RECORDING:
            state = State.STREAMING
        elif snapshot.transcribing:
            state = State.TRANSCRIBING
        elif snapshot.model is ModelState.LOADING:
            state = State.LOADING
        elif snapshot.model is ModelState.READY:
            state = State.IDLE
        else:
            state = State.UNLOADED
        self._state = state
        self._menu_update_pending = True
        self._sync_bus_state(state)
        self._update_runtime_icon()

    def _sync_bus_state(self, state: State | None = None) -> None:
        snapshot = self._lifecycle.snapshot
        if state is None:
            state = self._state
        recording = snapshot.capture is CaptureState.RECORDING
        active_asr = self._segment_transcribing or snapshot.transcribing
        if self._setup_error or state is State.ERROR:
            phase = "error"
        elif recording:
            phase = "recording"
        elif active_asr:
            phase = "transcribing"
        elif self._stop_feedback and snapshot.model is not ModelState.READY:
            # The recording is saved and queued, but nothing runs until Whisper is
            # loaded (about 25s after a cold start).  Showing this as amber
            # "stopping" for that long read as "stuck recognizing"; the tray icon
            # already shows grey loading here (Harrison 2026-12-12).
            phase = "waiting_model"
        elif self._stop_feedback:
            phase = "stopping"
        elif snapshot.model is ModelState.LOADING:
            phase = "loading"
        elif snapshot.model is ModelState.READY:
            cur_phase = self._bus.snapshot.phase
            if cur_phase in {"copied", "preview", "empty"}:
                phase = cur_phase
            else:
                phase = "idle"
        else:
            phase = "unloaded"

        self._bus.update(
            event_type=None,
            phase=phase,
            model_state=snapshot.model.value,
            model_load_elapsed_sec=self._model_load_elapsed(),
            recording=recording,
            transcribing=active_asr,
            queued_jobs=snapshot.queued_jobs,
            failed_jobs=len(self._failed_jobs),
            warning=self._input_warning,
            error=self._setup_error or snapshot.error,
            hotkey_label=self._hotkey_label,
            cancel_hotkey_label=self._cancel_hotkey_label,
            preview_before_copy=self._preview_before_copy,
            overlay_visible=self._overlay_enabled,
        )

    def _update_runtime_icon(self) -> None:
        if not self._tray:
            return
        update_menu = self._menu_update_pending
        self._menu_update_pending = False
        snapshot = self._lifecycle.snapshot
        center_state = {
            ModelState.UNLOADED: State.UNLOADED,
            ModelState.LOADING: State.LOADING,
            ModelState.READY: State.IDLE,
            ModelState.UNLOADING: State.LOADING,
            ModelState.ERROR: State.ERROR,
        }[snapshot.model]
        recording = snapshot.capture is CaptureState.RECORDING
        active_asr = self._segment_transcribing or snapshot.transcribing
        if recording:
            center_state = State.TRANSCRIBING if active_asr else State.STREAMING
        elif active_asr:
            center_state = State.TRANSCRIBING
        ring_color = AUDIO_ACTIVITY_COLORS[center_state] if recording else None
        queued = snapshot.queued_jobs
        if recording:
            count = len(self._recording.segments)
        elif self._stop_feedback:
            count = self._stop_feedback_segment_count
        else:
            count = None
        symbol = None
        if count is None:
            if snapshot.model in (ModelState.LOADING, ModelState.UNLOADING):
                symbol = "loading"
            elif snapshot.model is ModelState.UNLOADED:
                symbol = "unloaded"
        icon = _make_icon(
            COLORS[center_state],
            count=count,
            recording_ended=self._stop_feedback and not recording,
            ring_color=ring_color,
            warning=self._input_warning is not None,
            hard_error=(
                snapshot.capture is CaptureState.ERROR
                or snapshot.model is ModelState.ERROR
                or snapshot.error is not None
            ),
            level=_rms_to_icon_level(self._input_level) if recording else 0.0,
            symbol=symbol,
            queued=queued > 0,
        )
        statuses = []
        if recording:
            statuses.append("錄音中")
            if active_asr:
                statuses.append("辨識中")
        if snapshot.model is ModelState.LOADING and self._model_load_started_at is not None:
            elapsed = int(time.monotonic() - self._model_load_started_at)
            statuses.append(f"模型載入中 {elapsed}s")
        elif not recording:
            statuses.append(LABELS[center_state])
        if queued:
            statuses.append(f"工作 {queued}")
        if self._input_warning:
            statuses.append(f"麥克風警告：{self._input_warning}")
        err_detail = self._setup_error or snapshot.error
        if err_detail and not recording:
            statuses.append(err_detail[:48])
        self._set_tray_visual(
            icon=icon,
            title="ASR Input — " + "｜".join(statuses),
            update_menu=update_menu,
        )

    def _set_tray_visual(
        self,
        *,
        icon: Image.Image | None = None,
        title: str | None = None,
        update_menu: bool = False,
    ) -> None:
        """Serialize Win32 icon handle replacement and never leak into audio callbacks."""
        if not self._tray or self._closing:
            return
        try:
            with self._tray_ui_lock:
                if self._closing:
                    return
                if icon is not None:
                    self._tray.icon = icon
                if title is not None:
                    self._tray.title = title
                if update_menu:
                    self._tray.update_menu()
        except OSError as exc:
            # pystray may race Windows Explorer while a notification icon is
            # being recreated.  This must never escape a PortAudio C callback.
            print(f"Tray icon update failed: {type(exc).__name__}: {exc}", flush=True)

    def _start_model_status_timer(self) -> None:
        self._stop_model_status_timer(clear_started=False)
        self._model_status_timer = threading.Timer(1.0, self._tick_model_status)
        self._model_status_timer.daemon = True
        self._model_status_timer.start()

    def _tick_model_status(self) -> None:
        if self._closing or self._lifecycle.snapshot.model is not ModelState.LOADING:
            self._stop_model_status_timer()
            return
        self._update_runtime_icon()
        self._start_model_status_timer()

    def _stop_model_status_timer(self, *, clear_started: bool = True) -> None:
        timer, self._model_status_timer = self._model_status_timer, None
        if timer is not None:
            timer.cancel()
        if clear_started:
            self._model_load_started_at = None

    def _cancel_idle_timer(self) -> None:
        timer, self._idle_timer = self._idle_timer, None
        if timer is not None:
            timer.cancel()

    def _schedule_idle_timer(self, generation: int) -> None:
        self._cancel_idle_timer()
        if self._idle_unload_sec <= 0:
            return
        self._stop_capture_watchdog()
        self._idle_timer = threading.Timer(
            self._idle_unload_sec,
            self._on_idle_expired,
            args=(generation,),
        )
        self._idle_timer.daemon = True
        self._idle_timer.start()

    def _on_idle_expired(self, generation: int) -> None:
        with self._lock:
            effects = self._lifecycle.idle_expired(generation)
        self._refresh_state()
        self._execute_effects(effects)

    def _set_state(self, state: State) -> None:
        self._state = state
        if self._tray:
            self._set_tray_visual(
                icon=_make_icon(COLORS[state], hard_error=state is State.ERROR),
                title=f"ASR Input — {LABELS[state]}",
                update_menu=True,
            )

    def _on_quit(self, icon, item) -> None:
        with self._lock:
            if self._closing:
                return
            self._closing = True
        print("安全結束中。", flush=True)
        self._cancel_idle_timer()
        self._stop_model_status_timer()
        self._stop_capture_watchdog()
        listener, self._keyboard_listener = self._keyboard_listener, None
        if listener is not None:
            listener.stop()
        self._shutdown_thread = threading.Thread(
            target=self._finish_shutdown,
            args=(icon,),
            daemon=True,
        )
        self._shutdown_thread.start()

    def _build_overlay_config(
        self,
        ov_cfg: dict[str, Any] | None = None,
        *,
        enabled: bool | None = None,
    ):
        from asr_input.ui.overlay import OverlayConfig

        cfg = ov_cfg if ov_cfg is not None else self._config.get("ui", {}).get("overlay", {})
        pos_x = None
        pos_y = None
        if self._history_store is not None:
            saved_x = self._history_store.get_setting("overlay_pos_x")
            saved_y = self._history_store.get_setting("overlay_pos_y")
            if saved_x:
                with contextlib.suppress(ValueError):
                    pos_x = int(saved_x)
            if saved_y:
                with contextlib.suppress(ValueError):
                    pos_y = int(saved_y)

        self._overlay_theme = str(cfg.get("theme", self._overlay_theme))
        self._overlay_style = str(cfg.get("style", self._overlay_style))
        self._overlay_show_subtitle = bool(cfg.get("show_subtitle", self._overlay_show_subtitle))
        return OverlayConfig(
            enabled=self._overlay_enabled if enabled is None else bool(enabled),
            opacity=float(cfg.get("opacity", 0.90)),
            hover_opacity=float(cfg.get("hover_opacity", 0.98)),
            subtitle_opacity=float(cfg.get("subtitle_opacity", 0.92)),
            subtitle_ghost_opacity=float(cfg.get("subtitle_ghost_opacity", 0.12)),
            result_hold_sec=float(cfg.get("result_hold_sec", 3.5)),
            max_width=int(cfg.get("max_width", 480)),
            pos_x=pos_x,
            pos_y=pos_y,
            show_when_loading=bool(cfg.get("show_when_loading", True)),
            show_subtitle=self._overlay_show_subtitle,
            hover_ghost_subtitle=bool(cfg.get("hover_ghost_subtitle", True)),
            theme=self._overlay_theme,
            style=self._overlay_style,
            click_through_subtitle=bool(cfg.get("click_through_subtitle", True)),
            subtitle_position=str(cfg.get("subtitle_position", "auto")),
            persistent_bar=bool(cfg.get("persistent_bar", True)),
            idle_opacity=float(cfg.get("idle_opacity", 0.45)),
        )

    def _overlay_appearance_menu_items(self) -> tuple[pystray.MenuItem, ...]:
        themes = (
            ("smoke", "主題：深霧 (smoke)"),
            ("frost", "主題：淺霧 (frost)"),
            ("glass", "主題：極簡透 (glass)"),
        )
        styles = (
            ("pill", "造型：極簡膠囊 (pill)"),
            ("bar", "造型：細長條 (bar)"),
        )

        def make_theme_action(value: str):
            return lambda _icon, _item: self._set_overlay_appearance(theme=value)

        def make_style_action(value: str):
            return lambda _icon, _item: self._set_overlay_appearance(style=value)

        items: list[pystray.MenuItem] = [
            pystray.MenuItem(
                label,
                make_theme_action(key),
                checked=lambda _item, k=key: self._overlay_theme == k,
            )
            for key, label in themes
        ]
        items.append(pystray.Menu.SEPARATOR)
        items.extend(
            pystray.MenuItem(
                label,
                make_style_action(key),
                checked=lambda _item, k=key: self._overlay_style == k,
            )
            for key, label in styles
        )
        items.append(pystray.Menu.SEPARATOR)
        items.append(
            pystray.MenuItem(
                "顯示即時字幕",
                self._on_toggle_overlay_subtitle,
                checked=lambda _item: self._overlay_show_subtitle,
            )
        )
        items.append(pystray.Menu.SEPARATOR)
        items.append(pystray.MenuItem("移至底部中央", self._on_dock_overlay_bottom_center))
        items.append(
            pystray.MenuItem("水平置中（維持目前高度）", self._on_center_overlay_horizontally)
        )
        items.append(pystray.MenuItem("重設位置（回上方中央）", self._on_reset_overlay_position))
        return tuple(items)

    def _set_overlay_appearance(
        self,
        *,
        theme: str | None = None,
        style: str | None = None,
        show_subtitle: bool | None = None,
        subtitle_position: str | None = None,
        config_path: Path | None = None,
    ) -> dict[str, Any]:
        from asr_input.config import DEFAULT_CONFIG_PATH
        from asr_input.ui.config_editor import update_config_yaml

        updates: dict[str, Any] = {}
        if theme is not None:
            updates["ui.overlay.theme"] = theme
        if style is not None:
            updates["ui.overlay.style"] = style
        if show_subtitle is not None:
            updates["ui.overlay.show_subtitle"] = bool(show_subtitle)
        if subtitle_position is not None:
            updates["ui.overlay.subtitle_position"] = subtitle_position
        target_path = config_path or DEFAULT_CONFIG_PATH
        if updates:
            update_config_yaml(target_path, updates)
            self.reload_runtime_settings(target_path)
            if self._tray is not None:
                self._set_tray_visual(update_menu=True)
        res: dict[str, Any] = {
            "ok": True,
            "theme": self._overlay_theme,
            "style": self._overlay_style,
        }
        if show_subtitle is not None:
            res["show_subtitle"] = self._overlay_show_subtitle
        return res

    def _on_toggle_overlay_subtitle(self, icon, item) -> None:
        self._set_overlay_appearance(show_subtitle=not self._overlay_show_subtitle)

    def _on_dock_overlay_bottom_center(self, icon, item) -> None:
        self._dock_overlay_bottom_center()

    def _dock_overlay_bottom_center(self) -> dict[str, Any]:
        pos_y = None
        if self._overlay is not None:
            self._overlay.dock_bottom_center()
            pos_y = self._overlay.logical_position()[1]
        if self._history_store is not None and pos_y is not None:
            self._history_store.set_setting("overlay_pos_x", "")
            self._history_store.set_setting("overlay_pos_y", str(int(pos_y)))
        return {"ok": True, "pos_y": pos_y}

    def _dock_overlay_top_center(self) -> dict[str, Any]:
        pos_y = 12
        if self._overlay is not None:
            self._overlay.dock_top_center()
            logical_y = self._overlay.logical_position()[1]
            if logical_y is not None:
                pos_y = int(logical_y)
        if self._history_store is not None:
            self._history_store.set_setting("overlay_pos_x", "")
            self._history_store.set_setting("overlay_pos_y", str(pos_y))
        return {"ok": True, "pos_y": pos_y}

    def _action_set_overlay_show_subtitle(self, enabled: bool) -> dict[str, Any]:
        return self._set_overlay_appearance(show_subtitle=bool(enabled))

    def _action_set_overlay_theme(self, theme: str) -> dict[str, Any]:
        return self._set_overlay_appearance(theme=str(theme))

    def _action_set_overlay_subtitle_position(self, position: str) -> dict[str, Any]:
        return self._set_overlay_appearance(subtitle_position=str(position))

    def _on_center_overlay_horizontally(self, icon, item) -> None:
        self._center_overlay_horizontally()

    def _center_overlay_horizontally(self) -> dict[str, Any]:
        if self._history_store is not None:
            self._history_store.set_setting("overlay_pos_x", "")
        if self._overlay is not None:
            self._overlay.center_horizontally()
        return {"ok": True}

    def _on_reset_overlay_position(self, icon, item) -> None:
        self._reset_overlay_position()

    def _reset_overlay_position(self) -> dict[str, Any]:
        if self._history_store is not None:
            self._history_store.set_setting("overlay_pos_x", "")
            self._history_store.set_setting("overlay_pos_y", "")
        if self._overlay is not None:
            self._overlay.reset_position()
        return {"ok": True}

    def _init_ui_from_config(self) -> None:
        from asr_input.ui.overlay import FloatingOverlay

        ui_cfg = self._config.get("ui", {})
        ov_cfg = ui_cfg.get("overlay", {})
        self._overlay_enabled = bool(ov_cfg.get("enabled", True))
        self._preview_before_copy = bool(ov_cfg.get("preview_before_copy", False))
        if self._history_store is not None:
            saved_preview = self._history_store.get_setting("preview_before_copy")
            if saved_preview is not None:
                self._preview_before_copy = saved_preview == "1"

        overlay_config = self._build_overlay_config(ov_cfg, enabled=self._overlay_enabled)
        self._sync_bus_state()
        if self._overlay_enabled and self._overlay is None and self._tray is not None:
            self._overlay = FloatingOverlay(
                self._bus, actions=self._ui_actions, config=overlay_config
            )
            self._overlay.start()

    def _on_open_workbench(self, icon, item) -> None:
        self._action_open_workbench(None)

    def _on_toggle_overlay(self, icon, item) -> None:
        self._action_toggle_overlay(not self._overlay_enabled)

    def _on_toggle_preview_mode(self, icon, item) -> None:
        self._action_set_preview_mode(not self._preview_before_copy)

    def _on_open_config(self, icon, item) -> None:
        from asr_input.config import DEFAULT_CONFIG_PATH

        if sys.platform == "win32":
            import os

            with contextlib.suppress(OSError):
                os.startfile(str(DEFAULT_CONFIG_PATH))  # type: ignore[attr-defined]

    def _action_toggle_recording(self) -> dict[str, Any]:
        self._toggle()
        return {"ok": True}

    def _action_cancel_recording(self) -> dict[str, Any]:
        self._on_cancel_capture(self._tray, None)
        return {"ok": True}

    def _action_toggle_model(self) -> dict[str, Any]:
        self._on_toggle_model(self._tray, None)
        return {"ok": True}

    def _action_set_idle_unload(self, minutes: int) -> dict[str, Any]:
        self._idle_unload_sec = max(0, int(minutes)) * 60
        if self._history_store is not None:
            self._history_store.set_setting("idle_unload_minutes", str(int(minutes)))
        with self._lock:
            effects = self._lifecycle.reschedule_idle_unload()
        self._execute_effects(effects)
        return {"ok": True, "minutes": int(minutes)}

    def _action_copy_text(self, text: str) -> dict[str, Any]:
        if self._clipboard is not None and text:
            self._clipboard.process(text)
            _silent_notify(self._tray, f"已複製（{len(text)} 字）", "ASR Input")
        return {"ok": True, "chars": len(text)}

    def _action_set_preview_mode(self, enabled: bool) -> dict[str, Any]:
        self._preview_before_copy = bool(enabled)
        if self._history_store is not None:
            self._history_store.set_setting("preview_before_copy", "1" if enabled else "0")
        self._sync_bus_state()
        if self._tray is not None:
            self._set_tray_visual(update_menu=True)
        return {"ok": True, "preview_before_copy": self._preview_before_copy}

    def _action_confirm_preview(self, text: str, job_id: str | None = None) -> dict[str, Any]:
        final_text = text.strip()
        if job_id and self._history_store is not None:
            from asr_input.ui.history_repo import UIHistoryRepository

            repo = UIHistoryRepository(self._history_store.path)
            repo.save_job_edit(job_id, final_text)
        if final_text and self._clipboard is not None:
            self._clipboard.process(final_text)
        self._bus.finish_result(
            {"job_id": job_id, "text": final_text, "chars": len(final_text)},
            phase="copied",
        )
        if final_text:
            _silent_notify(self._tray, f"已確認並複製（{len(final_text)} 字）", "ASR Input")
        return {"ok": True, "job_id": job_id, "chars": len(final_text)}

    def _action_dismiss_preview(self, job_id: str | None = None) -> dict[str, Any]:
        self._bus.set_pending_preview(None, phase="idle")
        self._sync_bus_state()
        return {"ok": True, "job_id": job_id}

    def _action_edit_job_text(
        self, job_id: str, new_text: str, copy_after: bool = True
    ) -> dict[str, Any]:
        if self._history_store is not None:
            from asr_input.ui.history_repo import UIHistoryRepository

            repo = UIHistoryRepository(self._history_store.path)
            repo.save_job_edit(job_id, new_text)
        if copy_after and new_text and self._clipboard is not None:
            self._clipboard.process(new_text)
            self._bus.finish_result(
                {"job_id": job_id, "text": new_text, "chars": len(new_text)},
                phase="copied",
            )
            _silent_notify(self._tray, f"已微調並複製（{len(new_text)} 字）", "ASR Input")
        return {"ok": True, "job_id": job_id}

    def _action_toggle_overlay(self, enabled: bool | None = None) -> dict[str, Any]:
        target = (not self._overlay_enabled) if enabled is None else bool(enabled)
        self._overlay_enabled = target
        if target and self._overlay is None and self._tray is not None:
            from asr_input.ui.overlay import FloatingOverlay

            self._overlay = FloatingOverlay(
                self._bus,
                actions=self._ui_actions,
                config=self._build_overlay_config(enabled=True),
            )
            self._overlay.start()
        elif not target and self._overlay is not None:
            self._overlay.stop()
            self._overlay = None
        self._sync_bus_state()
        if self._tray is not None:
            self._set_tray_visual(update_menu=True)
        return {"ok": True, "overlay_visible": self._overlay_enabled}

    def _action_save_overlay_position(self, x: int | None, y: int | None) -> dict[str, Any]:
        if self._history_store is not None:
            self._history_store.set_setting("overlay_pos_x", "" if x is None else str(int(x)))
            self._history_store.set_setting("overlay_pos_y", "" if y is None else str(int(y)))
        return {"ok": True, "x": x, "y": y}

    def _action_open_workbench(self, _tab: str | None = None) -> dict[str, Any]:
        from asr_input.config import DEFAULT_CONFIG_PATH, PROJECT_ROOT
        from asr_input.paths import logs_dir
        from asr_input.ui.history_repo import UIHistoryRepository
        from asr_input.ui.workbench import open_workbench_window
        from asr_input.ui.workbench_server import WorkbenchServer

        if self._workbench_server is None or not self._workbench_server.is_running:
            db_path = (
                self._history_store.path
                if self._history_store is not None
                else (logs_dir() / "history.sqlite3")
            )
            wb_cfg = self._config.get("ui", {}).get("workbench", {})
            port = int(wb_cfg.get("port", 0))
            self._workbench_server = WorkbenchServer(
                bus=self._bus,
                actions=self._ui_actions,
                repo=UIHistoryRepository(db_path),
                config_path=DEFAULT_CONFIG_PATH,
                tw_dict_path=PROJECT_ROOT / "data" / "tw_dict.yaml",
                port=port,
            )
            url = self._workbench_server.start()
        else:
            url = self._workbench_server.auth_url

        prefer_app = bool(
            self._config.get("ui", {}).get("workbench", {}).get("launch_app_window", True)
        )
        launch_mode = open_workbench_window(url, prefer_app_window=prefer_app)
        return {"ok": True, "url": url, "mode": launch_mode}

    def _action_reload_runtime_settings(self) -> dict[str, Any]:
        self.reload_runtime_settings()
        return {"ok": True}

    def reload_runtime_settings(self, config_path: Path | None = None) -> None:
        """Reload lightweight runtime settings (pipeline, alerts, UI, hotkeys) without restart."""
        from asr_input.config import DEFAULT_CONFIG_PATH, load_config
        from asr_input.processing.pipeline import build_text_pipeline

        cfg = load_config(config_path or DEFAULT_CONFIG_PATH)
        self._config = cfg
        self._pipeline = build_text_pipeline(cfg)

        hotkey_cfg = cfg.get("hotkey", {})
        hotkey_str = hotkey_cfg.get("combination", DEFAULT_HOTKEY)
        self._hotkey = _parse_hotkey(hotkey_str)
        self._hotkey_label = hotkey_str.upper()
        cancel_str = hotkey_cfg.get("cancel_combination", DEFAULT_CANCEL_HOTKEY)
        self._cancel_hotkey = _parse_hotkey(cancel_str)
        self._cancel_hotkey_label = cancel_str.upper()

        mic_cfg = cfg.get("microphone", {})
        self._alert_sound_enabled = bool(mic_cfg.get("alert_sound", True))
        self._alert_on_no_speech = bool(mic_cfg.get("alert_on_no_speech", True))
        self._logging_mode = cfg.get("logging", {}).get("mode", self._logging_mode)
        self._idle_unload_sec = cfg.get("lifecycle", {}).get("idle_unload_minutes", 30) * 60

        ov_cfg = cfg.get("ui", {}).get("overlay", {})
        self._preview_before_copy = bool(
            ov_cfg.get("preview_before_copy", self._preview_before_copy)
        )
        new_ov_config = self._build_overlay_config(
            ov_cfg, enabled=bool(ov_cfg.get("enabled", True))
        )
        if self._overlay is not None:
            self._overlay.update_config(new_ov_config)
        self._sync_bus_state()

    def _finish_shutdown(self, icon) -> None:
        if self._overlay is not None:
            with contextlib.suppress(Exception):
                self._overlay.stop()
            self._overlay = None
        if self._workbench_server is not None:
            with contextlib.suppress(Exception):
                self._workbench_server.stop()
            self._workbench_server = None
        if self._recording and self._recording.recording:
            self._stop_capture()
        finalizer = self._finalizer_thread
        if finalizer and finalizer.is_alive():
            finalizer.join(timeout=5)
            if finalizer.is_alive():
                _silent_notify(
                    self._tray,
                    "錄音仍在寫入復原快取；完成後將自動結束。",
                    "ASR Input 保存中",
                )
                finalizer.join()
        # A transcription job is already durable before its worker starts.  Do
        # not hold shutdown hostage to CUDA/ASR; an interrupted pending job is
        # recovered on the next launch.
        asr_thread = self._asr_thread
        if (
            self._engine is not None
            and self._lifecycle.snapshot.model is not ModelState.LOADING
            and not (asr_thread and asr_thread.is_alive())
        ):
            self._engine.unload()
        with self._tray_ui_lock:
            icon.stop()


def _optout_ecoqos() -> None:
    """退出 Win11 EcoQoS（效率模式），避免背景行程被節流。

    從 start_tray.vbs 以隱藏視窗（WindowStyle 0、無前景視窗）啟動時，Win11 會把
    本行程判為背景並套 EcoQoS，把驅動 CUDA 的 CPU 執行緒趕到 E-core / 降頻。
    實測 faster-whisper 解碼中位數從 ~0.46s 惡化到 ~1.1s 且抖動大；opt-out 後恢復
    全速且變異幾乎消失。前景（終端）啟動時本呼叫無害。僅 Windows 有效。
    """
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes as wt

    class _PowerThrottlingState(ctypes.Structure):
        _fields_ = [
            ("Version", wt.DWORD),
            ("ControlMask", wt.DWORD),
            ("StateMask", wt.DWORD),
        ]

    PROCESS_POWER_THROTTLING_EXECUTION_SPEED = 0x1
    ProcessPowerThrottling = 4  # PROCESS_INFORMATION_CLASS
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.SetProcessInformation.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
        # ControlMask 選 EXECUTION_SPEED、StateMask=0 → 明確關閉該項節流
        state = _PowerThrottlingState(1, PROCESS_POWER_THROTTLING_EXECUTION_SPEED, 0)
        k32.SetProcessInformation(
            k32.GetCurrentProcess(),
            ProcessPowerThrottling,
            ctypes.byref(state),
            ctypes.sizeof(state),
        )
    except OSError:
        pass  # 舊版 Windows 無此 API，忽略


def main() -> None:
    # Preserve the launcher's native encoding, but make every diagnostic write
    # non-fatal when a message contains a character outside that code page.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            with contextlib.suppress(OSError, ValueError):
                reconfigure(errors="backslashreplace")
    parser = argparse.ArgumentParser(description="ASR Input tray application")
    parser.add_argument(
        "--startup-mode",
        choices=("manual", "autostart"),
        default="manual",
        help="manual preloads Whisper; autostart stays lazy until first capture",
    )
    args = parser.parse_args()
    # Before any window exists (tray icon, overlay Tk root, "already running" box).
    from asr_input.ui.win32_overlay import enable_dpi_awareness

    enable_dpi_awareness()
    _optout_ecoqos()
    with SingleInstance("Local\\ASRInput.Tray.v1") as instance:
        if not instance.acquired:
            notify_already_running()
            return
        app = TrayApp(startup_mode=args.startup_mode)
        app.run()


if __name__ == "__main__":
    main()
