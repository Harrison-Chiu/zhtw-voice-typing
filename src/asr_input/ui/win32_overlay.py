"""Win32 window style helpers for a non-focus-stealing floating overlay."""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOPMOST = -1

GA_ROOT = 2
SPI_GETWORKAREA = 0x0030

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2
DWMWCP_ROUNDSMALL = 3


PROCESS_SYSTEM_DPI_AWARE = 1


def enable_dpi_awareness() -> bool:
    """Declare the process system-DPI-aware so Windows stops bitmap-stretching its windows.

    Without this, a DPI-unaware python.exe on a 125% display has every Tk window
    rendered at 96 dpi and enlarged as a bitmap, which blurs all overlay text.
    Must run before the process creates any window (tray icon, Tk root).
    System-aware rather than per-monitor: Tk has a single global scaling factor
    and does not handle WM_DPICHANGED, so per-monitor awareness would leave the
    overlay mis-sized on a second monitor with a different scale.
    """
    if sys.platform != "win32":
        return False
    try:
        # S_OK = 0; E_ACCESSDENIED means awareness was already set (also fine).
        result = ctypes.windll.shcore.SetProcessDpiAwareness(PROCESS_SYSTEM_DPI_AWARE)
        return result in (0, -2147024891)
    except Exception:
        pass
    try:
        return bool(ctypes.windll.user32.SetProcessDPIAware())
    except Exception:
        return False


SPI_GETCLIENTAREAANIMATION = 0x1042


def animations_enabled() -> bool:
    """Honour Windows Settings > Accessibility > Visual effects > Animation effects."""
    if sys.platform != "win32":
        return True
    try:
        value = wt.BOOL()
        ok = ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(value), 0
        )
        return bool(value.value) if ok else True
    except Exception:
        return True


def get_work_area(screen_w: int, screen_h: int) -> tuple[int, int, int, int]:
    """Return `(left, top, right, bottom)` of the primary monitor work area."""
    if sys.platform == "win32":
        try:
            rect = wt.RECT()
            ok = ctypes.windll.user32.SystemParametersInfoW(
                SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
            )
            if ok and rect.right > rect.left and rect.bottom > rect.top:
                return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        except Exception:
            pass
    return 0, 0, int(screen_w), int(screen_h)


def is_pointer_in_rect(
    px: int,
    py: int,
    rect: tuple[int, int, int, int],
    *,
    margin: int = 14,
) -> bool:
    """Return True if pointer `(px, py)` falls within `(x, y, w, h)` expanded by `margin`."""
    rx, ry, rw, rh = rect
    if rw <= 0 or rh <= 0:
        return False
    m = max(0, int(margin))
    return (rx - m) <= int(px) <= (rx + rw + m) and (ry - m) <= int(py) <= (ry + rh + m)


def clamp_to_work_area(
    x: int,
    y: int,
    width: int,
    height: int,
    screen_w: int,
    screen_h: int,
    margin: int = 12,
) -> tuple[int, int]:
    """Clamp an overlay window position inside visible screen bounds."""
    min_x = margin
    min_y = margin
    max_x = max(min_x, screen_w - max(1, width) - margin)
    max_y = max(min_y, screen_h - max(1, height) - margin)
    return max(min_x, min(int(x), max_x)), max(min_y, min(int(y), max_y))


def snap_horizontal_center(
    x: int,
    width: int,
    screen_w: int,
    *,
    threshold: int = 24,
) -> tuple[int, bool]:
    """Snap `x` to horizontal center when within `threshold` pixels."""
    centered_x = (int(screen_w) - max(1, int(width))) // 2
    if abs(int(x) - centered_x) <= max(0, int(threshold)):
        return centered_x, True
    return int(x), False


def compute_companion_position(
    bar_x: int,
    bar_y: int,
    bar_w: int,
    bar_h: int,
    comp_w: int,
    comp_h: int,
    screen_w: int,
    screen_h: int,
    *,
    gap: int = 6,
    margin: int = 12,
    prefer: str = "auto",
) -> tuple[int, int]:
    """Place a companion window centered above the bar, flipping below if near screen top.

    `prefer` "above"/"below" pins the side; the result is still clamped on screen.
    """
    x = int(bar_x) + (max(1, int(bar_w)) - max(1, int(comp_w))) // 2
    y_above = int(bar_y) - max(1, int(comp_h)) - gap
    y_below = int(bar_y) + max(1, int(bar_h)) + gap
    if prefer == "above":
        y = y_above
    elif prefer == "below":
        y = y_below
    elif y_above >= margin:
        y = y_above
    else:
        y = y_below
    return clamp_to_work_area(x, y, comp_w, comp_h, screen_w, screen_h, margin=margin)


def get_root_hwnd(widget) -> int | None:
    """Resolve the top-level Win32 HWND for a Tk widget."""
    if sys.platform != "win32" or widget is None:
        return None
    try:
        raw_id = int(widget.winfo_id())
        root_hwnd = ctypes.windll.user32.GetAncestor(raw_id, GA_ROOT)
        return int(root_hwnd) if root_hwnd else raw_id
    except Exception:
        return None


def apply_overlay_window_styles(
    hwnd: int | None,
    *,
    focusable: bool = False,
    click_through: bool = False,
    dark_mode: bool = False,
    round_small: bool = False,
) -> bool:
    """Apply topmost, toolwindow, optional click-through/noactivate, and Win11 DWM styles."""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        ex_style |= WS_EX_TOPMOST | WS_EX_TOOLWINDOW
        if focusable:
            ex_style &= ~WS_EX_NOACTIVATE
        else:
            ex_style |= WS_EX_NOACTIVATE
        if click_through:
            ex_style |= WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            ex_style &= ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, ex_style)
        user32.SetWindowPos(
            hwnd,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
        _apply_dwm_attributes(hwnd, dark_mode=dark_mode, round_small=round_small)
        return True
    except Exception:
        return False


def set_window_noactivate(
    hwnd: int | None,
    noactivate: bool,
    *,
    dark_mode: bool = False,
    round_small: bool = False,
) -> bool:
    """Toggle WS_EX_NOACTIVATE when switching between passive HUD and inline editing."""
    return apply_overlay_window_styles(
        hwnd,
        focusable=not noactivate,
        dark_mode=dark_mode,
        round_small=round_small,
    )


def _apply_dwm_attributes(hwnd: int, *, dark_mode: bool = False, round_small: bool = False) -> None:
    try:
        dwmapi = ctypes.windll.dwmapi
    except Exception:
        return
    dark = ctypes.c_int(1 if dark_mode else 0)
    rounded = ctypes.c_int(DWMWCP_ROUNDSMALL if round_small else DWMWCP_ROUND)
    dwmapi.DwmSetWindowAttribute(
        hwnd,
        DWMWA_USE_IMMERSIVE_DARK_MODE,
        ctypes.byref(dark),
        ctypes.sizeof(dark),
    )
    dwmapi.DwmSetWindowAttribute(
        hwnd,
        DWMWA_WINDOW_CORNER_PREFERENCE,
        ctypes.byref(rounded),
        ctypes.sizeof(rounded),
    )
