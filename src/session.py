"""Orchestrate the desk, patrol and edge hand on one monotonic timeline."""

from time import monotonic, time

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from .behavior import Behavior
from .layout import Layout, SMOKE, TABLE
from .roam import PEEK_SECONDS, Roamer, RoamClock
from .scene import Desk, EdgeHand, Walker
from .settings import Settings
from .windows import is_fullscreen


class Session(QObject):
    changed = Signal()
    error = Signal(str)

    def __init__(self, assets, path, *, clock=monotonic, wall_clock=time, fullscreen=is_fullscreen):
        super().__init__()
        self.clock = clock
        self.wall_clock = wall_clock
        self.fullscreen = fullscreen
        self.path = path
        self.settings = Settings.load(path)
        self.assets = assets
        now = clock()
        self.behavior = Behavior(now)
        buzz = self.behavior.buzz
        buzz.restore(self.settings.buzz, now, wall_clock())
        self._saved_revision = buzz.revision
        self._last_buzz = buzz.value
        self.idle = RoamClock(now)
        self.roamer = Roamer()
        self.phase = "home"
        self.since = self.last = now
        self.last_host_check = self.last_screen_check = float("-inf")
        self.screen = None
        self.space = None
        self.manual_hide = self.full = self.passthrough = self.menu_open = False
        self.hidden_since = now
        self.opening = True
        self.desk = Desk(assets, self.behavior, self.settings, clock=clock)
        self.desk.grab_clicked.connect(lambda pressed_at: self.action("grab", pressed_at))
        self.walker = Walker(assets)
        self.edge = EdgeHand(assets)
        self.surfaces = (self.desk, self.walker, self.edge)
        for window in self.surfaces:
            window.clicked.connect(self.action)
            window.hide_requested.connect(lambda: self.set_hidden(True))
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.refresh)

    def start(self):
        self.refresh()
        self.timer.start(self.interval())

    def stop(self):
        self.timer.stop()
        for window in self.surfaces:
            window.hide()

    @property
    def hidden(self):
        return self.manual_hide or self.full or self.behavior.mode == "closed"

    @property
    def show_hand(self):
        return self.manual_hide and not self.full and self.behavior.mode != "closed"

    @property
    def can_leave(self):
        return (self.phase == "home" and self.behavior.can_roam
                and not self.hidden and not self.passthrough)

    def interval(self):
        if self.hidden:
            return 32 if self.show_hand and not self.settings.reduced else 300
        if (self.phase in ("leaving", "away", "puff") or self.behavior.game
                or (self.behavior.drink and self.behavior.drink.key == "catch")):
            return 16
        return 32

    def save(self):
        buzz = self.behavior.buzz
        self.settings.buzz = buzz.snapshot(self.clock(), self.wall_clock())
        self._saved_revision = buzz.revision
        if self.path is None:
            return
        try:
            self.settings.save(self.path)
        except OSError as exc:
            self.error.emit(f"无法保存本地设置。{exc}")

    def _phase(self, phase, now):
        self.phase, self.since = phase, now
        if phase == "home":
            self.walker.hide()
            self.idle.returned(now)
            self.behavior.interrupt(now)
        self.changed.emit()

    def _clear(self, now):
        if self.phase != "home":
            self._phase("home", now)
        else:
            self.behavior.interrupt(now)
        self.idle.reset(now)
        for window in self.surfaces:
            window.pressed = None

    def set_hidden(self, hide):
        if hide and not self.manual_hide:
            self.hidden_since = self.clock()
            self._clear(self.hidden_since)
        elif not hide:
            # The event loop may have slept through the entire hidden period.
            now = self.clock()
            self.idle.reset(now)
            if self.behavior.mode == "closed":
                self.opening = True
                self.behavior.open(None, now)
        self.manual_hide = hide
        self.refresh(force=True)
        self.changed.emit()

    def set_passthrough(self, enabled):
        if enabled:
            if self.phase in ("away", "leaving"):
                self.recall()
            self.behavior.interrupt(self.clock())
        elif self.passthrough:
            self.idle.reset(self.clock())
        self.passthrough = enabled
        for window in self.surfaces:
            window.set_passthrough(enabled)
        self.refresh()
        self.changed.emit()

    def preference(self, key, value):
        if key == "remember":
            self.settings.set_memory(value)
        else:
            setattr(self.settings, key, value)
        self.idle.reset(self.clock())
        if key == "reduced" and value and self.phase != "home":
            self._phase("home", self.clock())
        self.save()
        self.refresh(force=True)
        self.changed.emit()

    def action(self, key, pressed_at=None):
        if key == "reset_buzz":
            now = self.clock()
            if self.behavior.mode == "order":
                self.behavior.action(key, now)
            else:
                self.behavior.tick(now)
                self.behavior.reset_buzz(now)
            self.idle.reset(now)
            self.refresh()
            return
        if self.passthrough:
            return
        if key == "restore" and self.show_hand:
            self.set_hidden(False)
            return
        if self.hidden:
            return
        now = self.clock()
        if key == "recall":
            self.recall()
        elif self.phase == "home" and self.behavior.action(key, now, pressed_at=pressed_at):
            self.idle.reset(now)
            self.desk._hover("")
            if self.behavior.mode == "closed":
                self.settings.close_shop(self.behavior.stamp)
                self.save()
            elif self.behavior.mode in ("order", "confirm_game", "close", "game", "offer", "drink"):
                # Only a deliberate click on an interactive surface may take focus.
                self.desk.activateWindow()
                self.desk.setFocus(Qt.MouseFocusReason)
            self.changed.emit()
        self.refresh()

    def _path_args(self):
        return self.screen, self.space.global_rect(TABLE), self.space.scale

    def leave(self, route="auto"):
        if not self.can_leave or self.opening:
            return False
        now = self.clock()
        if not self.roamer.start(*self._path_args(), route):
            return False
        self.last_host_check = now
        self._phase("leaving", now)
        self.assets.preload("Standby_C01")
        return True

    def recall(self):
        now = self.clock()
        if self.phase == "leaving" or (self.phase == "away" and self.settings.reduced):
            self._phase("home", now)
        elif self.phase == "away":
            self.contact = self.roamer.point
            self._phase("puff", now)
            self.assets.preload("Bow")

    def _check_desktop(self, now):
        screen = QApplication.primaryScreen()
        space = Layout.on_screen(screen.availableGeometry(), self.settings.percent)
        changed = self.screen != screen or self.space != space
        self.last_screen_check = now
        self.screen, self.space = screen, space
        full = self.fullscreen(screen)
        if full != self.full:
            self.full = full
            if full:
                self._clear(now)
            else:
                self.idle.reset(now)
            self.changed.emit()
        if changed:
            for surface in self.surfaces:
                if surface.screen() != screen:
                    surface.setScreen(screen)
            self.last_host_check = float("-inf")

    def _smoke_fits(self):
        # A change at the top or left of the desktop can invalidate the frozen
        # contact without affecting the table's layout. Allow numeric roundoff
        # when the effect touches the table or screen edge exactly.
        effect = Layout(self.contact, self.space.scale, QRectF()).global_rect(SMOKE)
        effect = effect.adjusted(1e-6, 1e-6, -1e-6, -1e-6)
        return (QRectF(self.screen.availableGeometry()).contains(effect)
                and not effect.intersects(self.space.global_rect(TABLE)))

    def _travel(self, now, dt):
        # Freeze the last visible point before a disappearing host can cause
        # a route change on the very frame of the automatic recall.
        if self.phase == "away" and now - self.since >= 30:
            self.recall()
        if self.phase in ("leaving", "away") and now - self.last_host_check >= .15:
            self.last_host_check = now
            if not self.roamer.refresh(*self._path_args()):
                self._phase("home", now)
                return
        if self.phase == "leaving" and now - self.since >= .2:
            self._phase("away", now)
        if self.phase == "away":
            age = now - self.since
            if age >= PEEK_SECONDS and not self.walker.pressed:
                self.roamer.step(min(dt, age - PEEK_SECONDS), QPointF(QCursor.pos()))
            self.walker.present(self.roamer.point, self.space.scale, self.roamer.pose(age))
        if self.phase == "puff":
            age = now - self.since
            if age >= .48:
                self.walker.hide()
                self._phase("bow", self.since + .48)
            elif not self._smoke_fits():
                self._phase("home", now)
            else:
                self.walker.present_smoke(self.contact, self.space.scale, age)
        if self.phase == "bow" and now - self.since >= 1.43:
            self._phase("home", now)

    def refresh(self, force=False):
        now = self.clock()
        dt, self.last = now - self.last, now
        if force or now - self.last_screen_check >= .30:
            self._check_desktop(now)
        if self.opening and not self.hidden:
            self.opening = False
            stamp = self.settings.take_coaster()
            self.behavior.open(stamp, now)
            if stamp:
                self.save()
        before = self.behavior.mode
        self.behavior.tick(now)
        buzz = self.behavior.buzz
        if self._saved_revision != buzz.revision:
            self.save()
        if before != self.behavior.mode or self._last_buzz != buzz.value:
            self._last_buzz = buzz.value
            self.changed.emit()
        if self.timer.isActive() and self.timer.interval() != self.interval():
            self.timer.setInterval(self.interval())
        if self.hidden:
            self.idle.reset(now)
            self.walker.hide()
            self.desk.hide()
            if self.show_hand:
                age = 0 if self.settings.reduced else now - self.hidden_since
                self.edge.present(self.screen.availableGeometry(), self.settings.edge,
                                  self.space.scale, age)
            else:
                self.edge.hide()
            return
        self.edge.hide()
        if not self.can_leave or self.menu_open or self.settings.reduced or self.desk.pressed:
            self.idle.reset(now)
        elif self.idle.due(now, self.settings.frequency / 100):
            self.leave()
        if self.phase != "home":
            self._travel(now, dt)
        self.desk.present(self.space, now, self.phase, now - self.since)
