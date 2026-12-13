"""Windows-only native host smoke test. Run with python tools/check_host.py.

Only the child process moves/minimizes its own non-activating test window.
The parent reads real Win32 frames, ignoring all unrelated desktop windows.
"""

import ctypes as ct
from ctypes import wintypes as wt
from multiprocessing import get_context
from pathlib import Path
import sys
from time import monotonic, sleep
from unittest.mock import patch

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QLabel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.roam import Roamer
from src.windows import visible_windows


def host(pipe):
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    area = app.primaryScreen().availableGeometry()
    label = QLabel("正在验证窗口跟随，测试完成后自动关闭。")
    label.setWindowTitle("留一杯 · 窗口测试")
    label.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.resize(320, 86)
    label.move(area.topLeft() + QPoint(48, 194))
    label.show()
    hwnd = int(label.winId())
    pipe.send(hwnd)
    show_window = ct.WinDLL("user32").ShowWindow
    show_window.argtypes = wt.HWND, ct.c_int
    show_window.restype = wt.BOOL

    def command():
        if not pipe.poll():
            return
        try:
            action = pipe.recv()
        except EOFError:
            action = "close"
        if action == "move":
            label.move(label.pos() + QPoint(64, 32))
        elif action == "minimize":
            show_window(hwnd, 7)  # SW_SHOWMINNOACTIVE
        elif action == "restore":
            show_window(hwnd, 4)  # SW_SHOWNOACTIVATE
        elif action == "close":
            label.close()
            app.quit()

    timer = QTimer()
    timer.timeout.connect(command)
    timer.start(20)
    QTimer.singleShot(18_000, app.quit)
    app.exec()


def wait_for(condition, message):
    deadline = monotonic() + 3
    while monotonic() < deadline:
        QGuiApplication.processEvents()
        if condition():
            return
        sleep(0.025)
    raise RuntimeError(message)


def check(screen, pipe, child):
    if not pipe.poll(6):
        raise RuntimeError("Test window failed to start")
    hwnd = pipe.recv()
    area = QRectF(screen.availableGeometry())
    table = QRectF(area.right() - 368, area.bottom() - 96, 352, 80)
    r = Roamer()

    def frames(s):
        return [w for w in visible_windows(s) if w.hwnd == hwnd]

    def attach():
        wait_for(lambda: any(w.candidate for w in frames(screen)), "No eligible native host")
        if not r.start(screen, table, 1.0, "window") or r.host != hwnd:
            raise RuntimeError("Host route was not selected")

    def check_fallback():
        wait_for(lambda: not frames(screen), "Host still visible")
        if not r.refresh(screen, table, 1.0) or r.host is not None or r.point.y() != area.bottom():
            raise RuntimeError("Screen fallback failed")

    # Filter the enumeration by HWND, without fabricating geometry or state.
    with patch("src.roam.visible_windows", frames):
        attach()
        start = r.point
        pipe.send("move")

        def followed():
            if not r.refresh(screen, table, 1.0) or r.host != hwnd:
                return False
            delta = r.point - start
            return abs(delta.x() - 64) <= 1 and abs(delta.y() - 32) <= 1

        wait_for(followed, "Native move did not propagate")
        pipe.send("minimize")
        check_fallback()
        pipe.send("restore")
        attach()
        pipe.send("close")
        child.join(3)
        if child.exitcode != 0:
            raise RuntimeError("Test host did not exit cleanly")
        check_fallback()


def main():
    if sys.platform != "win32":
        raise SystemExit("Native host test requires Windows")
    app = QGuiApplication([])
    if app.platformName() != "windows":
        raise SystemExit("Use the windows Qt platform for this test")
    context = get_context("spawn")
    parent, peer = context.Pipe()
    child = context.Process(target=host, args=(peer,))
    child.start()
    peer.close()
    try:
        check(app.primaryScreen(), parent, child)
        print("PASS: Win32 host detection, motion, minimize, restore, close and fallback")
    finally:
        parent.close()
        child.join(3)


if __name__ == "__main__":
    main()
