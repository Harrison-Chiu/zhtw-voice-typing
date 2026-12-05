"""Win32 window style helpers for a non-focus-stealing floating overlay."""

from __future__ import annotations

import ctypes
import sys

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOPMOST = -1

GA_ROOT = 2

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWCP_ROUND = 2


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


def apply_overlay_window_styles(hwnd: int | None, *, focusable: bool = False) -> bool:
    """Apply topmost, toolwindow, optional WS_EX_NOACTIVATE, and Win11 rounded corners."""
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
        _apply_dwm_attributes(hwnd)
        return True
    except Exception:
        return False


def set_window_noactivate(hwnd: int | None, noactivate: bool) -> bool:
    """Toggle WS_EX_NOACTIVATE when switching between passive HUD and inline editing."""
    return apply_overlay_window_styles(hwnd, focusable=not noactivate)


def _apply_dwm_attributes(hwnd: int) -> None:
    try:
        dwmapi = ctypes.windll.dwmapi
    except Exception:
        return
    dark = ctypes.c_int(1)
    rounded = ctypes.c_int(DWMWCP_ROUND)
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
