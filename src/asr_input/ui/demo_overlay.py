"""Scripted offline demo for the Floating Subtitle Overlay HUD.

Zero GPU, zero microphone, zero alert sound, and zero real user transcripts.
Run with `--headless` in automated verification environments.
"""

from __future__ import annotations

import argparse
import math
import time

from asr_input.ui.events import UIActions, UIEventBus
from asr_input.ui.overlay import FloatingOverlay, OverlayConfig


def run_demo(
    *,
    headless: bool = False,
    speed: float = 1.0,
    theme: str = "smoke",
    style: str = "pill",
    show_subtitle: bool = True,
    opacity: float | None = None,
    subtitle_opacity: float | None = None,
) -> list[str]:
    """Play a multi-stage scripted demonstration and return visited phases."""
    bus = UIEventBus()
    visited: list[str] = []

    def _sleep(sec: float) -> None:
        time.sleep(max(0.01, sec / max(0.1, speed)))

    def on_copy(text: str) -> dict:
        bus.finish_result({"job_id": "demo-job", "text": text}, phase="copied")
        return {"ok": True}

    def on_cancel() -> dict:
        bus.update(phase="idle", recording=False, transcribing=False, warning="已取消本次示範錄音")
        return {"ok": True}

    actions = UIActions(copy_text=on_copy, cancel_recording=on_cancel)
    cfg_kwargs: dict = {
        "enabled": True,
        "result_hold_sec": 2.0,
        "theme": theme,
        "style": style,
        "show_subtitle": show_subtitle,
        "headless": headless,
    }
    if opacity is not None:
        cfg_kwargs["opacity"] = float(opacity)
    if subtitle_opacity is not None:
        cfg_kwargs["subtitle_opacity"] = float(subtitle_opacity)

    overlay = FloatingOverlay(
        bus,
        actions=actions,
        config=OverlayConfig(**cfg_kwargs),
    )
    overlay.start()
    try:
        # 1. Model loading
        bus.update(phase="loading", model_state="loading", model_load_elapsed_sec=1.2)
        visited.append("loading")
        _sleep(0.6)

        # 2. Recording + synthetic waveform + VAD speaking
        bus.update(phase="recording", model_state="ready", recording=True)
        bus.begin_session(phase="recording", capture_elapsed_sec=0.0)
        visited.append("recording")
        for i in range(18):
            rms = 0.004 + 0.018 * abs(math.sin(i * 0.45))
            bus.push_level(rms, vad_speaking=i >= 3, capture_elapsed_sec=i * 0.12)
            _sleep(0.06)
        # Pause after speech: the segment stays open and the waveform fades toward the cut.
        for i in range(12):
            bus.push_level(
                0.002,
                vad_speaking=True,
                capture_elapsed_sec=2.2 + i * 0.1,
                pause_progress=(i + 1) / 12,
            )
            _sleep(0.08)
        visited.append("pause_fade")

        # 3. First live segment emitted and transcribed
        bus.update(transcribing=True, vad_segment_count=1)
        _sleep(0.25)
        bus.record_segment_event(
            {
                "kind": "segment",
                "index": 1,
                "text": "這是浮動字幕條的即時顯示示範，",
                "accumulated": "這是浮動字幕條的即時顯示示範，",
                "audio_sec": 2.4,
                "transcribe_sec": 0.32,
            }
        )
        bus.update(transcribing=False)
        visited.append("segment_1")
        _sleep(0.5)

        # 4. Second segment + filtered short hallucination badge
        bus.update(transcribing=True, vad_segment_count=2)
        for i in range(10):
            rms = 0.006 + 0.015 * abs(math.cos(i * 0.5))
            bus.push_level(rms, vad_speaking=True, capture_elapsed_sec=2.4 + i * 0.1)
            _sleep(0.05)
        bus.record_segment_event(
            {
                "kind": "rejected",
                "index": 1,
                "text": "",
                "accumulated": "這是浮動字幕條的即時顯示示範，",
                "audio_sec": 0.5,
                "transcribe_sec": 1.9,
                "rejected": True,
                "rejected_reason": "short_segment_hallucination",
            }
        )
        bus.record_segment_event(
            {
                "kind": "segment",
                "index": 2,
                "text": "講完一句就會直接浮出來，而且不搶編輯器焦點。",
                "accumulated": "這是浮動字幕條的即時顯示示範，講完一句就會直接浮出來，而且不搶編輯器焦點。",
                "audio_sec": 2.9,
                "transcribe_sec": 0.41,
                # B9: one beam alternative differs here, so the bar offers it after recording
                "candidates": [{"start": 19, "end": 21, "text": "焦點", "options": ["交點"]}],
            }
        )
        bus.update(transcribing=False)
        visited.append("segment_2")
        _sleep(0.5)

        # 5. Stopping convergence -> copied
        bus.update(phase="stopping", recording=False, transcribing=True)
        visited.append("stopping")
        _sleep(0.45)

        final_text = "這是浮動字幕條的即時顯示示範，講完一句就會直接浮出來，而且不搶編輯器焦點。"
        bus.finish_result({"job_id": "demo-job", "text": final_text, "chars": len(final_text)})
        visited.append("copied")
        _sleep(0.9)
    finally:
        overlay.stop()
    return visited


def main() -> None:
    parser = argparse.ArgumentParser(description="ASR Input 浮動字幕條離線互動示範")
    parser.add_argument("--headless", action="store_true", help="以隱藏視窗模式驗證（不顯示視窗）")
    parser.add_argument("--speed", type=float, default=1.0, help="播放倍速（預設 1.0）")
    parser.add_argument(
        "--theme",
        choices=("frost", "smoke", "glass"),
        default="smoke",
        help="外觀主題（預設 smoke）",
    )
    parser.add_argument(
        "--style",
        choices=("bar", "pill"),
        default="pill",
        help="視窗造型（預設 pill）",
    )
    parser.add_argument("--opacity", type=float, default=None, help="控制條平常不透明度")
    parser.add_argument("--subtitle-opacity", type=float, default=None, help="字幕窗不透明度")
    parser.add_argument(
        "--no-subtitle", action="store_true", help="關閉獨立浮動字幕窗（僅顯示極簡膠囊）"
    )
    args = parser.parse_args()
    if not args.headless:
        from asr_input.ui.win32_overlay import enable_dpi_awareness

        enable_dpi_awareness()
    visited = run_demo(
        headless=args.headless,
        speed=args.speed,
        theme=args.theme,
        style=args.style,
        show_subtitle=not args.no_subtitle,
        opacity=args.opacity,
        subtitle_opacity=args.subtitle_opacity,
    )
    print(f"Overlay demo completed phases: {' -> '.join(visited)}", flush=True)


if __name__ == "__main__":
    main()
