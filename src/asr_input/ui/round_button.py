"""Rounded, anti-aliased buttons for the floating bar.

Tk's own Button has square corners and Tk's canvas draws without anti-aliasing,
so square buttons sat inside a window whose corners Windows rounds (DWM). The
background shape and the mic glyph are drawn with Pillow at 4x and scaled down;
the label stays a Tk text item so it gets the system's ClearType rendering.

Imported lazily from the Tk thread (Pillow is already loaded by the tray).
"""

from __future__ import annotations

import base64
import io
import tkinter as tk
import tkinter.font as tkfont
from collections.abc import Callable
from typing import Any

SUPERSAMPLE = 4


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def render_button_image(
    width: int,
    height: int,
    *,
    fill: str,
    outer: str,
    radius: float,
    icon: str | None = None,
    icon_color: str = "#FFFFFF",
    scale: float = 1.0,
) -> bytes:
    """PNG bytes of a rounded rectangle on the parent colour, optional glyph centered."""
    from PIL import Image, ImageDraw

    ss = SUPERSAMPLE
    w, h = width * ss, height * ss
    img = Image.new("RGB", (w, h), _hex_rgb(outer))
    draw = ImageDraw.Draw(img)
    r = min(radius * ss, h / 2, w / 2)
    draw.rounded_rectangle((0, 0, w - 1, h - 1), radius=r, fill=_hex_rgb(fill))
    if icon == "mic":
        _draw_mic(draw, w / 2, h / 2, scale * ss, _hex_rgb(icon_color))
    img = img.resize((width, height), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _draw_mic(draw: Any, cx: float, cy: float, s: float, color: tuple[int, int, int]) -> None:
    """Microphone glyph, 14 logical px tall: capsule, U-shaped holder, stem, base."""
    top = cy - 7 * s
    stroke = max(1, round(1.5 * s))
    # capsule
    draw.rounded_rectangle(
        (cx - 2.6 * s, top, cx + 2.6 * s, top + 8.2 * s), radius=2.6 * s, fill=color
    )
    # holder
    draw.arc(
        (cx - 4.8 * s, top + 1.8 * s, cx + 4.8 * s, top + 10.6 * s),
        start=0,
        end=180,
        fill=color,
        width=stroke,
    )
    # stem and base
    draw.line((cx, top + 10.6 * s, cx, top + 13.2 * s), fill=color, width=stroke)
    draw.line((cx - 3 * s, top + 13.6 * s, cx + 3 * s, top + 13.6 * s), fill=color, width=stroke)


class RoundButton(tk.Canvas):
    """A canvas that draws itself as a rounded button with a text label or an icon.

    Colours: ``outer`` (what is behind the button), ``bg``/``fg`` and the hover pair.
    ``text`` keeps the button as wide as the label plus ``padx`` on each side;
    an icon button is ``width`` wide (square when not given).
    """

    def __init__(
        self,
        parent: Any,
        *,
        command: Callable[[], None],
        height: int,
        scale: float,
        radius: float,
        font: Any,
        text: str = "",
        icon: str | None = None,
        padx: int = 0,
        width: int | None = None,
        colors: dict[str, str],
    ) -> None:
        super().__init__(
            parent,
            height=height,
            width=width or height,
            highlightthickness=0,
            bd=0,
            bg=colors["outer"],
            cursor="hand2",
        )
        self._command = command
        self._h = height
        self._scale = scale
        self._radius = radius
        self._font = tkfont.Font(font=font)
        self._text = text
        self._icon = icon
        self._padx = padx
        self._fixed_w = width
        self._colors = dict(colors)
        self._hover = False
        self._pressed = False
        self._photo: tk.PhotoImage | None = None
        self._img_id = self.create_image(0, 0, anchor="nw")
        self._text_id = self.create_text(0, 0, text="", font=self._font)
        self._drawn_key: tuple | None = None
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self._redraw()

    # --- public -----------------------------------------------------------

    def set_text(self, text: str) -> None:
        if text != self._text:
            self._text = text
            self._redraw()

    def set_colors(self, **colors: str) -> None:
        self._colors.update(colors)
        self.configure(bg=self._colors["outer"])
        self._redraw()

    def set_radius(self, radius: float) -> None:
        if radius != self._radius:
            self._radius = radius
            self._redraw()

    # --- internals --------------------------------------------------------

    def _width(self) -> int:
        if self._fixed_w:
            return self._fixed_w
        return self._font.measure(self._text) + 2 * self._padx

    def _set_hover(self, value: bool) -> None:
        self._hover = value
        if not value:
            self._pressed = False
        self._redraw()

    def _on_press(self, _event: Any) -> None:
        self._pressed = True

    def _on_release(self, event: Any) -> None:
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        fire = self._pressed and inside
        self._pressed = False
        if fire:
            self._command()

    def _redraw(self) -> None:
        c = self._colors
        fill = c["hover_bg"] if self._hover else c["bg"]
        fg = c["hover_fg"] if self._hover else c["fg"]
        w = self._width()
        key = (w, self._h, fill, fg, c["outer"], self._radius, self._text, self._icon)
        if key == self._drawn_key:
            return
        self._drawn_key = key
        self.configure(width=w, height=self._h)
        data = render_button_image(
            w,
            self._h,
            fill=fill,
            outer=c["outer"],
            radius=self._radius,
            icon=self._icon,
            icon_color=fg,
            scale=self._scale,
        )
        self._photo = tk.PhotoImage(data=base64.b64encode(data))
        self.itemconfigure(self._img_id, image=self._photo)
        self.coords(self._text_id, w / 2, self._h / 2)
        self.itemconfigure(self._text_id, text="" if self._icon else self._text, fill=fg)
