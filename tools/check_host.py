"""Windows-only native host smoke test. Run with python tools/check_host.py.

Only the child process changes its own two non-activating test windows.
The parent reads real Win32 frames, ignoring all unrelated desktop windows.
"""

import ctypes as ct
from ctypes import wintypes as wt
from multiprocessing import get_context
from pathlib import Path
import sys
from time import monotonic, sleep
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer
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
    label.setWindowTitle("万魔殿 · 窗口测试")
    label.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.resize(320, 86)
    label.move(area.topLeft() + QPoint(48, 194))
    label.show()
    hwnd = int(label.winId())
    second = QLabel("贴边与窗口层级测试")
    second.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    second.setAlignment(Qt.AlignmentFlag.AlignCenter)
    second.resize(330, 220)
    second.move(area.topLeft() + QPoint(96, 0))
    other = int(second.winId())
    pipe.send((hwnd, other))
    user = ct.WinDLL("user32")
    show_window = user.ShowWindow
    show_window.argtypes = wt.HWND, ct.c_int
    show_window.restype = wt.BOOL
    place = user.SetWindowPos
    place.argtypes = wt.HWND, wt.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.UINT
    place.restype = wt.BOOL

    def command():
        if not pipe.poll():
            return
        try:
            action = pipe.recv()
        except EOFError:
            action = "close"
        if action == "move":
            label.move(label.pos() + QPoint(64, 32))
        elif action in ("front", "back", "beside"):
            if action == "beside":
                second.move(area.topLeft() + QPoint(458, 194))
            second.show()
            # Reorder only these two handles. Keep position, size and focus.
            above, below = (other, hwnd) if action == "front" else (hwnd, other)
            place(below, above, 0, 0, 0, 0, 0x13)  # NOSIZE | NOMOVE | NOACTIVATE
        elif action == "minimize":
            second.hide()
            show_window(hwnd, 7)  # SW_SHOWMINNOACTIVE
        elif action == "restore":
            show_window(hwnd, 4)  # SW_SHOWNOACTIVATE
        elif action == "close":
            second.close()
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
    hwnd, other = pipe.recv()
    area = QRectF(screen.availableGeometry())
    table = QRectF(area.right() - 368, area.bottom() - 96, 352, 80)
    rng = Mock()
    rng.choice.side_effect = lambda paths: next(p for p in paths if p.side == "top")
    rng.random.return_value = .25
    r = Roamer(rng)

    def frames(s, *, include_background=True):
        return [w for w in visible_windows(s, include_background=True) if w.hwnd in (hwnd, other)]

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

        def on_top(expected, angle):
            visible = frames(screen)
            return (len(visible) == 2 and visible[0].hwnd == expected
                    and r.refresh(screen, table, 1.0) and r.host == expected
                    and r.point.y() == visible[0].rect.top() and r.pose(1).angle == angle)

        pipe.send("front")
        wait_for(lambda: on_top(other, 180), "Did not attach inside the top-aligned front window")
        pipe.send("back")
        wait_for(lambda: on_top(hwnd, 0), "Did not return outside the other front window")
        pipe.send("minimize")
        check_fallback()
        pipe.send("restore")
        attach()
        if area.width() >= 830 and area.height() >= 520:
            pipe.send("beside")
            wait_for(lambda: any(w.hwnd == other and w.rect.left() > area.left() + 410
                                 for w in frames(screen)), "Second host did not move")
            assert r.refresh(screen, table, 1.) and r.host == hwnd
            assert r.jump(), "No native cross-window flight"
            r.step(.12, QPointF(-1, -1))
            assert r.flying and r.pose(1).airborne > 0
            r.step(1.2, QPointF(-1, -1))
            assert r.host == other and r.refresh(screen, table, 1.) and r.host == other
            print("PASS: jumped to the visible background window and remained attached")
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
        print("PASS: Win32 Z-order, inside/outside contact, motion, minimize, restore, close and fallback")
    finally:
        parent.close()
        child.join(3)


if __name__ == "__main__":
    main()
