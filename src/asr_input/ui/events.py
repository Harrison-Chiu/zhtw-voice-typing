"""Thread-safe runtime UI event bus, state snapshots, and action dispatchers."""

from __future__ import annotations

import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from typing import Any

LEVEL_BAR_COUNT = 16


class LevelMeter:
    """Map raw microphone RMS onto [0, 1] as decibels above a tracked noise floor.

    A fixed linear ceiling leaves no contrast between room noise and speech when the
    room is not quiet: on Harrison's recordings (40 recent jobs, 64 ms blocks,
    2026-12-07) the 10th percentile of all blocks was RMS 0.0074 and the speech median
    only 0.0165, so silence already filled about a third of the old 0.025 scale.
    Measuring relative to the floor works for any microphone and room.

    The floor drops at once to any quieter block and rises slowly, so it settles in
    the pauses between words and follows a room that gets louder.
    """

    def __init__(
        self,
        *,
        headroom_db: float = 1.5,
        span_db: float = 12.0,
        rise_db_per_update: float = 0.04,
        min_floor_db: float = -60.0,
    ) -> None:
        self.headroom_db = headroom_db
        self.span_db = span_db
        self.rise_db_per_update = rise_db_per_update
        self.min_floor_db = min_floor_db
        self._floor_db: float | None = None

    @property
    def floor_db(self) -> float | None:
        return self._floor_db

    def level(self, rms: float) -> float:
        if rms <= 0.0:
            # Digital silence (muted device) says nothing about the room's floor.
            return 0.0
        db = 20.0 * math.log10(float(rms))
        floor = self._floor_db
        if floor is None or db < floor:
            floor = db
        else:
            floor = min(db, floor + self.rise_db_per_update)
        floor = max(self.min_floor_db, floor)
        self._floor_db = floor
        return max(0.0, min(1.0, (db - floor - self.headroom_db) / self.span_db))


@dataclass(frozen=True)
class UIStateSnapshot:
    """Immutable snapshot of live application state shared by Tray, Overlay, and Workbench."""

    seq: int = 0
    phase: str = "starting"
    model_state: str = "unloaded"
    model_load_elapsed_sec: float = 0.0
    recording: bool = False
    transcribing: bool = False
    vad_speaking: bool = False
    pause_progress: float = 0.0
    capture_elapsed_sec: float = 0.0
    input_level: float = 0.0
    level_bars: tuple[float, ...] = (0.0,) * LEVEL_BAR_COUNT
    vad_segment_count: int = 0
    transcribed_segment_count: int = 0
    rejected_segment_count: int = 0
    rejected_reasons: tuple[str, ...] = ()
    live_segments: tuple[dict[str, Any], ...] = ()
    accumulated_text: str = ""
    queued_jobs: int = 0
    failed_jobs: int = 0
    warning: str | None = None
    error: str | None = None
    hotkey_label: str = "CTRL+SHIFT+SPACE"
    cancel_hotkey_label: str = "CTRL+SHIFT+BACKSPACE"
    preview_before_copy: bool = False
    pending_preview: dict[str, Any] | None = None
    last_result: dict[str, Any] | None = None
    overlay_visible: bool = True
    updated_at: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["level_bars"] = list(self.level_bars)
        data["live_segments"] = [dict(seg) for seg in self.live_segments]
        return data


@dataclass
class UIActions:
    """Action dispatcher connecting UI surfaces back to TrayApp or test doubles."""

    toggle_recording: Callable[[], dict[str, Any]] | None = None
    cancel_recording: Callable[[], dict[str, Any]] | None = None
    toggle_model: Callable[[], dict[str, Any]] | None = None
    set_idle_unload: Callable[[int], dict[str, Any]] | None = None
    copy_text: Callable[[str], dict[str, Any]] | None = None
    set_preview_mode: Callable[[bool], dict[str, Any]] | None = None
    confirm_preview: Callable[[str, str | None], dict[str, Any]] | None = None
    dismiss_preview: Callable[[str | None], dict[str, Any]] | None = None
    open_workbench: Callable[[str | None], dict[str, Any]] | None = None
    toggle_overlay: Callable[[bool | None], dict[str, Any]] | None = None
    save_overlay_position: Callable[[int | None, int | None], dict[str, Any]] | None = None
    set_overlay_show_subtitle: Callable[[bool], dict[str, Any]] | None = None
    set_overlay_theme: Callable[[str], dict[str, Any]] | None = None
    set_overlay_subtitle_position: Callable[[str], dict[str, Any]] | None = None
    edit_job_text: Callable[[str, str, bool], dict[str, Any]] | None = None
    reload_runtime_settings: Callable[[], dict[str, Any]] | None = None

    def dispatch(self, name: str, *args: Any, **kwargs: Any) -> dict[str, Any]:
        fn = getattr(self, name, None)
        if fn is None or not callable(fn):
            return {"ok": False, "reason": "unavailable", "action": name}
        result = fn(*args, **kwargs)
        if isinstance(result, dict):
            return result
        return {"ok": True, "action": name, "result": result}


class UIEventBus:
    """Thread-safe pub/sub store publishing immutable `UIStateSnapshot` updates."""

    def __init__(self, *, max_events: int = 120) -> None:
        self._lock = threading.RLock()
        self._snapshot = UIStateSnapshot(updated_at=time.time())
        self._bars: deque[float] = deque([0.0] * LEVEL_BAR_COUNT, maxlen=LEVEL_BAR_COUNT)
        # Kept across sessions: the floor learned last time is the best first guess.
        self._meter = LevelMeter()
        self._events: deque[dict[str, Any]] = deque(maxlen=max_events)
        self._subscribers: list[tuple[int, Callable[[UIStateSnapshot], None], bool]] = []
        self._next_sub_id = 1

    @property
    def snapshot(self) -> UIStateSnapshot:
        with self._lock:
            return self._snapshot

    def subscribe(
        self,
        callback: Callable[[UIStateSnapshot], None],
        *,
        include_levels: bool = True,
        emit_initial: bool = False,
    ) -> Callable[[], None]:
        with self._lock:
            sub_id = self._next_sub_id
            self._next_sub_id += 1
            self._subscribers.append((sub_id, callback, include_levels))
            initial = self._snapshot

        if emit_initial:
            self._safe_call(callback, initial)

        def unsubscribe() -> None:
            with self._lock:
                self._subscribers = [item for item in self._subscribers if item[0] != sub_id]

        return unsubscribe

    def recent_events(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._events)
        if limit <= 0:
            return []
        return items[-limit:]

    def update(self, *, event_type: str | None = "state", **changes: Any) -> UIStateSnapshot:
        with self._lock:
            snap = self._commit_locked(**changes)
            if event_type:
                self._record_event_locked(
                    event_type,
                    {
                        "phase": snap.phase,
                        "model_state": snap.model_state,
                        "recording": snap.recording,
                        "transcribing": snap.transcribing,
                    },
                )
            subscribers = list(self._subscribers)
        self._notify(subscribers, snap, is_level=False)
        return snap

    def push_level(
        self,
        rms: float,
        *,
        vad_speaking: bool | None = None,
        capture_elapsed_sec: float | None = None,
        pause_progress: float | None = None,
    ) -> UIStateSnapshot:
        with self._lock:
            norm = self._meter.level(rms)
            self._bars.append(norm)
            changes: dict[str, Any] = {
                "input_level": norm,
                "level_bars": tuple(self._bars),
            }
            if vad_speaking is not None:
                changes["vad_speaking"] = bool(vad_speaking)
            if capture_elapsed_sec is not None:
                changes["capture_elapsed_sec"] = max(0.0, float(capture_elapsed_sec))
            if pause_progress is not None:
                changes["pause_progress"] = min(1.0, max(0.0, float(pause_progress)))
            snap = self._commit_locked(**changes)
            subscribers = list(self._subscribers)
        self._notify(subscribers, snap, is_level=True)
        return snap

    def begin_session(
        self,
        *,
        phase: str = "recording",
        capture_elapsed_sec: float = 0.0,
    ) -> UIStateSnapshot:
        with self._lock:
            self._bars = deque([0.0] * LEVEL_BAR_COUNT, maxlen=LEVEL_BAR_COUNT)
            snap = self._commit_locked(
                phase=phase,
                recording=True,
                vad_speaking=False,
                capture_elapsed_sec=capture_elapsed_sec,
                input_level=0.0,
                level_bars=tuple(self._bars),
                vad_segment_count=0,
                transcribed_segment_count=0,
                rejected_segment_count=0,
                rejected_reasons=(),
                live_segments=(),
                accumulated_text="",
                warning=None,
            )
            self._record_event_locked("session_begin", {"phase": phase})
            subscribers = list(self._subscribers)
        self._notify(subscribers, snap, is_level=False)
        return snap

    def record_segment_event(self, event: dict[str, Any]) -> UIStateSnapshot:
        with self._lock:
            kind = str(event.get("kind") or "segment")
            rejected = bool(event.get("rejected"))
            text = str(event.get("text") or "")
            accumulated = str(event.get("accumulated") or self._snapshot.accumulated_text)
            live_segments = list(self._snapshot.live_segments)
            transcribed_count = self._snapshot.transcribed_segment_count
            rejected_count = self._snapshot.rejected_segment_count
            reasons = self._snapshot.rejected_reasons

            if rejected:
                rejected_count += 1
                reasons = (*reasons, str(event.get("rejected_reason") or ""))
            elif text.strip():
                transcribed_count += 1
                live_segments.append(
                    {
                        "index": int(event.get("index") or transcribed_count),
                        "text": text,
                        "audio_sec": event.get("audio_sec"),
                        "transcribe_sec": event.get("transcribe_sec"),
                        "fallback": bool(event.get("fallback")),
                        "rejected_sub_segments": int(event.get("rejected_sub_segments") or 0),
                        "candidates": list(event.get("candidates") or []),
                    }
                )
                # Keep the latest 40 segments so long sessions stay responsive.
                if len(live_segments) > 40:
                    live_segments = live_segments[-40:]

            snap = self._commit_locked(
                transcribed_segment_count=transcribed_count,
                rejected_segment_count=rejected_count,
                rejected_reasons=reasons,
                live_segments=tuple(live_segments),
                accumulated_text=accumulated,
            )
            self._record_event_locked(
                f"segment_{kind}",
                {
                    "index": event.get("index"),
                    "rejected": rejected,
                    "rejected_reason": event.get("rejected_reason"),
                    "fallback": bool(event.get("fallback")),
                    "chars": len(text),
                },
            )
            subscribers = list(self._subscribers)
        self._notify(subscribers, snap, is_level=False)
        return snap

    def set_pending_preview(
        self,
        preview: dict[str, Any] | None,
        *,
        phase: str | None = None,
    ) -> UIStateSnapshot:
        with self._lock:
            changes: dict[str, Any] = {"pending_preview": dict(preview) if preview else None}
            if phase is not None:
                changes["phase"] = phase
            elif preview is not None:
                changes["phase"] = "preview"
            if preview is not None and "text" in preview:
                changes["accumulated_text"] = str(preview["text"])
            snap = self._commit_locked(**changes)
            self._record_event_locked(
                "pending_preview",
                {"active": preview is not None, "job_id": (preview or {}).get("job_id")},
            )
            subscribers = list(self._subscribers)
        self._notify(subscribers, snap, is_level=False)
        return snap

    def finish_result(
        self,
        result: dict[str, Any] | None,
        *,
        phase: str = "copied",
    ) -> UIStateSnapshot:
        with self._lock:
            payload = dict(result) if result else None
            changes: dict[str, Any] = {
                "phase": phase,
                "transcribing": False,
                "last_result": payload,
                "pending_preview": None,
            }
            if payload is not None and "text" in payload:
                changes["accumulated_text"] = str(payload["text"])
            snap = self._commit_locked(**changes)
            self._record_event_locked(
                "finish_result",
                {
                    "phase": phase,
                    "job_id": (payload or {}).get("job_id"),
                    "chars": len((payload or {}).get("text") or ""),
                },
            )
            subscribers = list(self._subscribers)
        self._notify(subscribers, snap, is_level=False)
        return snap

    def _commit_locked(self, **changes: Any) -> UIStateSnapshot:
        changes.setdefault("updated_at", time.time())
        changes["seq"] = self._snapshot.seq + 1
        self._snapshot = replace(self._snapshot, **changes)
        return self._snapshot

    def _record_event_locked(self, kind: str, detail: dict[str, Any]) -> None:
        self._events.append(
            {
                "seq": self._snapshot.seq,
                "ts": self._snapshot.updated_at,
                "kind": kind,
                **detail,
            }
        )

    @staticmethod
    def _safe_call(callback: Callable[[UIStateSnapshot], None], snap: UIStateSnapshot) -> None:
        try:
            callback(snap)
        except Exception as exc:
            print(f"UIEventBus subscriber failed: {type(exc).__name__}: {exc}", flush=True)

    def _notify(
        self,
        subscribers: list[tuple[int, Callable[[UIStateSnapshot], None], bool]],
        snap: UIStateSnapshot,
        *,
        is_level: bool,
    ) -> None:
        for _sub_id, callback, include_levels in subscribers:
            if is_level and not include_levels:
                continue
            self._safe_call(callback, snap)
