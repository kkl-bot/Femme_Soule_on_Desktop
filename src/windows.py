"""Read-only Win32 geometry for the desktop companion.

Only window state and bounds enter the path planner. The rest of the project
uses Qt global logical coordinates, even on monitors with different DPIs.
"""

import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
import os
import sys

from PySide6.QtCore import QRectF
from PySide6.QtGui import QScreen


@dataclass(frozen=True)
class Window:
    hwnd: int
    rect: QRectF
    candidate: bool = True
    topmost: bool = False


@dataclass(frozen=True)
class _Display:
    handle: int
    physical: QRectF
    logical: QRectF
    ratio: float

    def to_logical(self, rect: QRectF) -> QRectF:
        # Map offsets from this monitor, never divide the virtual desktop origin.
        return QRectF(
            self.logical.x() + (rect.x() - self.physical.x()) / self.ratio,
            self.logical.y() + (rect.y() - self.physical.y()) / self.ratio,
            rect.width() / self.ratio,
            rect.height() / self.ratio,
        )


_WIN32 = sys.platform == "win32"
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_DWMWA_CLOAKED = 14
_GWL_STYLE, _GWL_EXSTYLE = -16, -20
_WS_CAPTION, _WS_THICKFRAME, _WS_CHILD = 0x00C00000, 0x00040000, 0x40000000
_WS_EX_APPWINDOW, _WS_EX_TOOLWINDOW = 0x40000, 0x80
_WS_EX_NOACTIVATE, _WS_EX_TOPMOST, _WS_EX_TRANSPARENT = 0x08000000, 8, 0x20
_SHELL_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}


if _WIN32:
    class _MonitorInfo(ct.Structure):
        _fields_ = [
            ("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT),
            ("dwFlags", wt.DWORD), ("szDevice", wt.WCHAR * 32),
        ]

    _monitor_proc = ct.WINFUNCTYPE(wt.BOOL, wt.HMONITOR, wt.HDC, wt.LPRECT, wt.LPARAM)
    _window_proc = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    _user = ct.WinDLL("user32")
    _dwm = ct.WinDLL("dwmapi")

    # Explicit pointer-width signatures keep HWND and HMONITOR intact on x64.
    def _bind(name, result, *args):
        function = getattr(_user, name)
        function.restype, function.argtypes = result, args
        return function

    _monitors = _bind("EnumDisplayMonitors", wt.BOOL, wt.HDC, wt.LPRECT, _monitor_proc, wt.LPARAM)
    _monitor_info = _bind("GetMonitorInfoW", wt.BOOL, wt.HMONITOR, ct.POINTER(_MonitorInfo))
    _monitor_for = _bind("MonitorFromWindow", wt.HMONITOR, wt.HWND, wt.DWORD)
    _foreground = _bind("GetForegroundWindow", wt.HWND)
    _windows = _bind("EnumWindows", wt.BOOL, _window_proc, wt.LPARAM)
    _visible = _bind("IsWindowVisible", wt.BOOL, wt.HWND)
    _iconic = _bind("IsIconic", wt.BOOL, wt.HWND)
    _pid = _bind("GetWindowThreadProcessId", wt.DWORD, wt.HWND, ct.POINTER(wt.DWORD))
    _class = _bind("GetClassNameW", ct.c_int, wt.HWND, wt.LPWSTR, ct.c_int)
    _style = _bind("GetWindowLongW", wt.LONG, wt.HWND, ct.c_int)
    _outer = _bind("GetWindowRect", wt.BOOL, wt.HWND, wt.LPRECT)
    _attribute = _dwm.DwmGetWindowAttribute
    _attribute.argtypes = wt.HWND, wt.DWORD, ct.c_void_p, wt.DWORD
    _attribute.restype = wt.LONG


def _rect(r: wt.RECT) -> QRectF:
    return QRectF(r.left, r.top, r.right - r.left, r.bottom - r.top)


def _display(screen: QScreen) -> _Display | None:
    if not _WIN32:
        return None
    found = None
    name = screen.name().casefold()

    @_monitor_proc
    def visit(handle, _dc, _bounds, _data):
        nonlocal found
        info = _MonitorInfo()
        info.cbSize = ct.sizeof(info)
        if _monitor_info(handle, ct.byref(info)) and info.szDevice.casefold() == name:
            found = _Display(handle, _rect(info.rcMonitor), QRectF(screen.geometry()),
                             screen.devicePixelRatio())
            return False
        return True

    _monitors(None, None, visit, 0)
    return found


def _bounds(hwnd: int) -> QRectF | None:
    if not _visible(hwnd) or _iconic(hwnd):
        return None
    pid = wt.DWORD()
    if not _pid(hwnd, ct.byref(pid)) or pid.value == os.getpid():
        return None
    cloaked = wt.DWORD()
    _attribute(hwnd, _DWMWA_CLOAKED, ct.byref(cloaked), ct.sizeof(cloaked))
    if cloaked.value:
        return None
    # The shell's desktop can itself be a full-monitor foreground window.
    cls = ct.create_unicode_buffer(256)
    _class(hwnd, cls, len(cls))
    if cls.value in _SHELL_CLASSES:
        return None
    frame = wt.RECT()
    if _attribute(hwnd, _DWMWA_EXTENDED_FRAME_BOUNDS, ct.byref(frame), ct.sizeof(frame)):
        if not _outer(hwnd, ct.byref(frame)):
            return None
    return _rect(frame)


def is_fullscreen(screen: QScreen) -> bool:
    """Compare the foreground frame to the whole monitor, including the taskbar."""
    display = _display(screen)
    if not display:
        return False
    hwnd = _foreground()
    rect = _bounds(hwnd) if hwnd else None
    return rect is not None and rect.contains(display.physical)


def visible_windows(screen: QScreen, *, include_background=False) -> list[Window]:
    """Return visible frames in Z order, stopping once all route inputs are known."""
    display = _display(screen)
    if not display:
        return []
    result = []

    @_window_proc
    def visit(hwnd, _data):
        rect = _bounds(hwnd)
        if rect is None or not rect.intersects(display.physical):
            return True
        ex = _style(hwnd, _GWL_EXSTYLE)
        if ex & _WS_EX_TRANSPARENT:
            return True
        style = _style(hwnd, _GWL_STYLE)
        ordinary = (
            not (ex & (_WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE))
            and not (style & _WS_CHILD)
            and bool(style & (_WS_CAPTION | _WS_THICKFRAME) or ex & _WS_EX_APPWINDOW)
            and _monitor_for(hwnd, 0) == display.handle
        )
        topmost = bool(ex & _WS_EX_TOPMOST)
        result.append(Window(hwnd, display.to_logical(rect), ordinary, topmost))
        # Behind an ordinary non-topmost host, no other frame can affect
        # either the selected window or the screen route.
        return include_background or topmost or not ordinary

    _windows(visit, 0)
    return result
