"""Probe our own real layered HWNDs. No screen capture or input injection."""

import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QEvent, QObject, QPointF, QRectF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from src.assets import Assets
from src.layout import Layout, TABLE
from src.session import Session
from src.tray import Tray
from src.windows import Window


class FrameProbe(QObject):
    """Observe native paint events without forcing repaints or grabbing pixels."""

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.frames = []

    def eventFilter(self, widget, event):
        s = self.session
        if (event.type() == QEvent.Paint and widget.actor is not None
                and (widget is s.edge or (s.phase == "away" and s.clock() - s.since > .4))):
            self.frames.append(widget.actor.cacheKey())
        return False


def check_motion(session):
    probe = FrameProbe(session)
    session.walker.installEventFilter(probe)
    session.start()
    assert session.leave("screen"), "no safe path for the native animation test"
    QTest.qWait(2050)
    assert len(set(probe.frames)) == 3, "C01 did not keep changing after the entrance"
    changes = sum(a != b for a, b in zip(probe.frames, probe.frames[1:]))
    assert changes >= 5, "C01 stopped after the first cycle"
    print(f"PASS: native patrol repainted {len(probe.frames)} times, {changes} GIF changes")
    session.recall()
    QTest.qWait(600)
    assert not session.walker.isVisible() and session.phase == "bow"


def check_drag(session, get_style):
    """Send local mouse events only to our real layered walker and inspect the guide HWND."""
    with patch("src.roam.visible_windows") as frames:
        area = QRectF(QApplication.primaryScreen().availableGeometry())
        origin = area.topLeft()
        first = Window(1, QRectF(30, 170, 290, 240).translated(origin))
        second = Window(2, QRectF(490, 210, 285, 235).translated(origin))
        frames.return_value = [first, second]
        session.start()
        assert session.leave("screen")
        QTest.qWait(560)
        w = session.walker
        press = w.space.anchor - QPointF(0, 40)
        dest = origin + QPointF(620, 148)
        for kind, pos, button, held in (
            (QEvent.MouseButtonPress, press, Qt.LeftButton, Qt.LeftButton),
            (QEvent.MouseMove, dest, Qt.NoButton, Qt.LeftButton),
            (QEvent.MouseButtonRelease, dest, Qt.LeftButton, Qt.NoButton),
        ):
            event = QMouseEvent(kind, pos - QPointF(w.pos()), pos, button, held, Qt.NoModifier)
            QApplication.sendEvent(w, event)
            QTest.qWait(90)
            if kind == QEvent.MouseMove:
                assert w.dragging and w.guide.isVisible()
                assert get_style(int(w.guide.winId()), -20) & 0x20, "guide is not input transparent"
                assert w.guide.space.anchor == origin + QPointF(620, 210)
        QTest.qWait(400)
        assert not w.guide.isVisible() and session.roamer.host == 2
        session.action("jump")
        QTest.qWait(120)
        assert session.roamer.flying
        QTest.qWait(1100)
        assert session.roamer.host == 1 and not session.roamer.flying
        print("PASS: native pickup, transparent drop guide, release, landing and jump")


def check_drinks(session):
    """Observe real timer-driven paints without taking focus or sending clicks."""
    b = session.behavior
    desk = session.desk
    painted = {}

    class DrinkProbe(QObject):
        def eventFilter(self, widget, event):
            if event.type() == QEvent.Paint and b.drink and widget.actor is not None:
                painted.setdefault(b.clip, set()).add((widget.actor.cacheKey(), widget.indicator))
            return False

    probe = DrinkProbe()
    desk.installEventFilter(probe)
    session.start()

    def action(key):
        assert b.action(key, session.clock()), (b.mode, key)
        session.refresh()
        QTest.qWait(90)

    for page, key in (("luck", "coin"), ("special", "catch")):
        action("bell")
        assert "soda" in desk.buttons
        action("page:" + page)
        target = desk.buttons[key].center()
        assert desk.hit(target) == key
        action(key)
        if key == "coin":
            for face in ("heads", "tails"):
                assert desk.hit(desk.buttons[face].center()) == face
            action("heads")
            clip = "Darling_Trick_CoinToss"
            assert b.clip == clip and b.drink.guess == "heads"
            assert not {"heads", "tails", "again"}.intersection(desk.buttons)
            QTest.qWait(3300)
            assert b.drink.result and "again" in desk.buttons
            assert b.drink.won == (b.drink.side == "heads")
        else:
            start = b.drink.started + b.drink.step.duration
            QTest.qWait(max(0, round((start - session.clock()) * 1000) + 430))
            clip = "Standby_A07"
            assert b.drink.step.cue == "flying"
            assert b.clip == clip and "grab" in desk.buttons
            action("grab")
            assert b.clip == "Drink_B2"
        assert len(painted.get(clip, ())) >= 3, painted
        print(f"PASS: {clip} painted {len(painted[clip])} distinct poses")
        action("cancel")
        assert b.mode == "idle"


def check_edge(session, window_at, to_screen):
    hand = session.edge
    probe = FrameProbe(session)
    hand.installEventFilter(probe)
    session.start()

    def hide_at(age):
        session.set_hidden(True)
        session.hidden_since = session.clock() - age
        session.refresh()

    for clip, age, poses in (("Standby_C05", 0, 8), ("Standby_C06", 120, 7)):
        hide_at(age)
        probe.frames.clear()
        QTest.qWait(2350)
        assert hand.clip == clip
        assert len(set(probe.frames)) == poses, f"{clip} missed poses"
        assert len(probe.frames) >= poses * 2, f"{clip} did not keep looping"
        print(f"PASS: {clip} painted {len(probe.frames)} frames, {poses} distinct poses")
        for side in ("bottom", "left", "top", "right"):
            session.settings.edge = side  # Keep this test out of the user's settings.
            hide_at(age)
            QTest.qWait(120)
            assert hand.clip == clip and hand.side == side
            assert hand.isVisible() and not session.desk.isVisible() and not session.walker.isVisible()
            pos = hand.space.anchor + hand.rotation.map(QPointF(0, -3)) * hand.space.scale
            local = pos - QPointF(hand.pos())
            pixel = (local * hand.devicePixelRatio()).toPoint()
            p = wt.POINT(pixel.x(), pixel.y())
            hwnd = int(hand.winId())
            assert to_screen(hwnd, ct.byref(p))
            direct = window_at(p) == hwnd
            # Deliver events only to this widget. Never move the desktop pointer.
            for kind, held in ((QEvent.MouseButtonPress, Qt.LeftButton),
                               (QEvent.MouseButtonRelease, Qt.NoButton)):
                event = QMouseEvent(kind, local, pos, Qt.LeftButton, held, Qt.NoModifier)
                QApplication.sendEvent(hand, event)
            assert not hand.isVisible() and session.desk.isVisible()
            print(f"PASS: {clip} {side} restored the desk. WindowFromPoint matched: {direct}")


def check_surfaces(session, get_style):
    """Check our own HWNDs and rendered pixels independently of OS pointer routing."""
    desk = session.desk
    tray = Tray(session)

    def styles(widget, transparent):
        style = get_style(int(widget.winId()), -20)
        assert style & 0x00000008, "missing WS_EX_TOPMOST"
        assert style & 0x00080000, "missing WS_EX_LAYERED"
        assert bool(style & 0x00000020) == transparent, ("WS_EX_TRANSPARENT", hex(style))

    for scale in (75, 100, 150):
        session.settings.percent = scale
        session.refresh(force=True)
        QTest.qWait(120)
        styles(desk, False)
        image = desk.grab().toImage()
        for x, y, key in ((0, -38, "cup"), (0, -139, "head"), (-130, -132, "")):
            point = QPointF(x, y)
            local = desk.space.anchor - QPointF(desk.pos()) + point * desk.space.scale
            pixel = (local * image.devicePixelRatio()).toPoint()
            assert bool(image.pixelColor(pixel).alpha()) == bool(key), (scale, point)
            assert desk.hit(point) == key
        print(f"PASS: {scale}% desk alpha and local targets")
    for hidden in (False, True):
        session.set_hidden(hidden)
        window = session.edge if hidden else desk
        for passing in (True, False):
            tray.passing.trigger()
            QTest.qWait(100)
            assert window.isVisible() and session.passthrough == passing
            styles(window, passing)
        print(f"PASS: {type(window).__name__} native style changes via tray")


def main():
    app = QApplication([])
    app.setQuitOnLastWindowClosed(False)
    if app.platformName() != "windows":
        raise SystemExit("Use the Windows Qt platform")
    user = ct.WinDLL("user32")
    window_at = user.WindowFromPoint
    window_at.argtypes = (wt.POINT,)
    window_at.restype = wt.HWND
    get_style = user.GetWindowLongW
    get_style.argtypes = wt.HWND, ct.c_int
    get_style.restype = wt.LONG
    to_screen = user.ClientToScreen
    to_screen.argtypes = wt.HWND, wt.LPPOINT
    to_screen.restype = wt.BOOL

    base = QWidget(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
    base.setAttribute(Qt.WA_ShowWithoutActivating)
    base.setWindowTitle("万魔殿 · 穿透检查")
    screen = app.primaryScreen()
    area = screen.availableGeometry()
    box = Layout.on_screen(area, 150).bounds(
        TABLE.adjusted(0, -114, 0, 0))
    base.setGeometry(box)
    base.setStyleSheet("background: #fff7e9")
    session = Session(Assets(), Path(__file__).parent / ".check-unused.json",
                      fullscreen=lambda _: False)
    session.path = None  # Never persist the test pours.
    if {"--edge-only", "--motion-only", "--roam-only", "--drinks-only", "--surfaces-only"}.intersection(sys.argv):
        try:
            if "--surfaces-only" in sys.argv:
                check_surfaces(session, get_style)
            elif "--drinks-only" in sys.argv:
                check_drinks(session)
            elif "--edge-only" in sys.argv:
                check_edge(session, window_at, to_screen)
            elif "--roam-only" in sys.argv:
                check_drag(session, get_style)
            else:
                check_motion(session)
        finally:
            session.stop()
        return
    base.show()
    tray = Tray(session)
    desk = session.desk

    def at(x, y):
        local = desk.space.anchor - QPointF(desk.pos()) + QPointF(x, y) * desk.space.scale
        p = wt.POINT(round(local.x() * desk.devicePixelRatio()),
                     round(local.y() * desk.devicePixelRatio()))
        assert to_screen(int(desk.winId()), ct.byref(p))
        return window_at(p)

    try:
        tray.icon.show()
        session.refresh()
        QTest.qWait(180)
        assert tray.icon.isVisible()
        for scale in (75, 100, 150):
            session.settings.percent = scale
            session.refresh(force=True)
            # Both test windows are topmost. Keep the test underlay directly
            # below its probe even during Windows' show/resize transition.
            base.raise_()
            desk.raise_()
            QTest.qWait(220)
            hwnd = int(desk.winId())
            style = get_style(hwnd, -20)
            assert style & 0x00000008, "missing WS_EX_TOPMOST"
            assert style & 0x00080000, "missing WS_EX_LAYERED"
            assert at(0, -38) == hwnd, ("cup did not receive the hit", scale,
                                        at(0, -38) == int(base.winId()), desk.geometry(), area)
            assert at(0, -139) == hwnd, "head did not receive the hit"
            over = at(-130, -132)
            assert over == int(base.winId()), ("clear pixel blocked the underlay", over == hwnd,
                                              base.geometry(), desk.geometry(), desk.devicePixelRatio())
            assert desk.hit(QPointF(0, -38)) == "cup"
            print(f"PASS: {scale}% scale, topmost, translucent and transparent hit tests")
        session.set_passthrough(True)
        QTest.qWait(100)
        assert at(0, -38) == int(base.winId()), "click-through failed"
        tray.passing.trigger()
        QTest.qWait(100)
        assert at(0, -38) == int(desk.winId()), "tray did not recover input"
        assert not session.passthrough
        print("PASS: entire window click-through and tray recovery")
        check_motion(session)
    finally:
        session.stop()
        tray.icon.hide()
        base.close()


if __name__ == "__main__":
    main()
