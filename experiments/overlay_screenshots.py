"""Screenshots of the floating overlay in fixed demo states (2026-12-09 nightly, B4 and B8).

Shows the real Tk windows on the desktop for a moment and grabs the screen area around the
bar and subtitle window. Demo text only, no microphone, GPU or sound. One PNG per
theme × style × state, then a contact sheet.

    uv run python experiments/overlay_screenshots.py                    # B4 states, smoke/pill
    uv run python experiments/overlay_screenshots.py --all-themes       # B8: 6 combinations

Output: experiments/results/overlay_screens/ (gitignored).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "experiments" / "results" / "overlay_screens"


def stage(bus, name: str) -> None:
    bus.begin_session(phase="recording", capture_elapsed_sec=0.0)
    bus.update(phase="recording", model_state="ready", recording=True, vad_segment_count=2)
    bus.record_segment_event(
        {"kind": "segment", "index": 1, "text": "這是浮動字幕條的示範文字，",
         "accumulated": "這是浮動字幕條的示範文字，"}
    )
    bus.record_segment_event(
        {"kind": "segment", "index": 2, "text": "第二段接在後面。",
         "accumulated": "這是浮動字幕條的示範文字，第二段接在後面。"}
    )
    if name in ("skipped", "pause_half"):
        bus.record_segment_event(
            {"kind": "rejected", "text": "", "rejected": True,
             "rejected_reason": "hesitation_only", "accumulated": "這是浮動字幕條的示範文字，第二段接在後面。"}
        )
    progress = {"speaking": 0.0, "pause_half": 0.5, "pause_full": 0.95, "skipped": 0.0}[name]
    for i in range(12):
        bus.push_level(0.02 if progress == 0 else 0.002, vad_speaking=True,
                       capture_elapsed_sec=3 + i * 0.1, pause_progress=progress)
        time.sleep(0.05)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all-themes", action="store_true")
    a = ap.parse_args()
    from PIL import Image, ImageGrab

    from asr_input.ui.events import UIEventBus
    from asr_input.ui.overlay import FloatingOverlay, OverlayConfig

    combos = [(t, s) for t in ("smoke", "frost", "glass") for s in ("pill", "bar")] if a.all_themes \
        else [("smoke", "pill")]
    states = ["speaking", "pause_half", "pause_full", "skipped"]
    OUT.mkdir(parents=True, exist_ok=True)
    shots = []
    for theme, style in combos:
        bus = UIEventBus()
        ov = FloatingOverlay(bus, config=OverlayConfig(enabled=True, theme=theme, style=style,
                                                       show_subtitle=True, headless=False))
        ov.start()
        try:
            for st in states:
                stage(bus, st)
                time.sleep(0.8)  # fades
                img = ImageGrab.grab(all_screens=False)
                w = img.width
                crop = img.crop((w // 2 - 420, 0, w // 2 + 420, 260))
                p = OUT / f"{theme}_{style}_{st}.png"
                crop.save(p)
                shots.append(p)
        finally:
            ov.stop()
        time.sleep(0.3)
    cols = len(states)
    tiles = [Image.open(p) for p in shots]
    tw, th = tiles[0].size
    sheet = Image.new("RGB", (tw * cols, th * (len(tiles) // cols)), "white")
    for i, t in enumerate(tiles):
        sheet.paste(t, ((i % cols) * tw, (i // cols) * th))
    sheet.save(OUT / ("sheet_all.png" if a.all_themes else "sheet_b4.png"))
    print(f"{len(shots)} shots → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
