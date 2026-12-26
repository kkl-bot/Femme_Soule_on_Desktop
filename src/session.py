"""Orchestrate the desk, patrol and edge hand on one monotonic timeline."""

from time import monotonic, time

from PySide6.QtCore import QObject, QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication

from .behavior import Behavior
from .dialogue import TRAVEL_LINES
from .layout import Layout, TABLE, oriented_smoke
from .roam import PEEK_SECONDS, Roamer, RoamClock
from .scene import Desk, EdgeHand, Walker
from .settings import Settings
from .table import CLOSE_SECONDS
from .windows import is_fullscreen


CAPTION_SECONDS = 3
TRIP_SECONDS = 30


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
        self.return_at = now
        self.last_host_check = self.last_screen_check = float("-inf")
        self._drag_scene = None
        self._last_aim = float("-inf")
        self.screen = None
        self.space = None
        self.manual_hide = self.full = self.passthrough = self.menu_open = False
        self.hidden_since = now
        self._caption_kind = ""
        self._caption_until = now
        self.opening = True
        self.codex = self.link = None
        self.desk = Desk(assets, self.behavior, self.settings, clock=clock)
        self.desk.grab_clicked.connect(lambda pressed_at: self.action("grab", pressed_at))
        self.walker = Walker(assets)
        self.walker.dragged.connect(self._drag)
        self.walker.dropped.connect(self._drop)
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
        self.set_codex(False)
        for window in self.surfaces:
            window.hide()

    @property
    def can_show_codex(self):
        return (self.codex is not None and not self.hidden and not self.passthrough and not self.opening
                and self.behavior.can_roam and not self.behavior.message)

    @property
    def can_perform_codex(self):
        return self.can_show_codex and self.phase == "home" and not self.desk.caption

    def set_codex(self, enabled, *, feed=None):
        """Opt in for this run only. The ordinary edition starts without a feed."""
        if enabled == (self.codex is not None):
            return
        if enabled:
            self._start_codex(feed)
        else:
            self._stop_codex()
        self.changed.emit()

    def _start_codex(self, feed=None, *, opened=False):
        from .codex_card import CodexCard
        from .codex_feed import CodexFeed
        from .codex_link import CodexLink
        if feed is None:
            feed = CodexFeed.from_location(self.settings.codex_location)
        self.codex = CodexCard(self.wall_clock())
        self.codex.opened = opened
        self.link = CodexLink(self, feed=feed)
        self.link.changed.connect(self._codex_update)
        self.link.start()

    def _stop_codex(self):
        self.link.changed.disconnect(self._codex_update)
        self.link.stop()
        self.link.deleteLater()
        self.link = self.codex = None

    def set_codex_location(self, location):
        """Apply a validated local source, keeping the per-run opt-in unchanged."""
        previous = self.settings.codex_location
        if location == previous:
            return
        self.settings.codex_location = location
        try:
            if self.path is not None:
                self.settings.save(self.path)
        except OSError:
            self.settings.codex_location = previous
            raise
        if self.codex:
            opened = self.codex.opened
            self._stop_codex()
            self._start_codex(opened=opened)
        self.changed.emit()

    def _codex_update(self, status, notice):
        if self.codex:
            self.codex.update(status, notice, self.clock(),
                              react=self.can_perform_codex and not self.desk.pressed)
            self.changed.emit()

    def _codex_action(self, key, now):
        if not self.codex:
            return
        if key == "codex:refresh":
            self.link.refresh_quota()
        elif self.can_show_codex:
            if key == "codex:react" and self.can_perform_codex:
                self.codex.react(now)
            elif key == "codex:ack":
                self.codex.acknowledge()
            elif key == "codex:open":
                self.codex.opened = True
            elif key in ("codex:close", "cancel"):
                self.codex.opened = False
        self.idle.reset(now)
        self.desk._hover("")
        self.changed.emit()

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
            if self.behavior.mode == "closed" and self.desk.isVisible():
                return 32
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
        if phase != "home" and self.codex:
            self.codex.silence()
        if phase == "away":
            self.return_at = now + TRIP_SECONDS
        else:
            self.walker.cancel_press()
            self._drag_scene = None
        if phase == "home":
            self.walker.hide()
            self.idle.returned(now)
            self.behavior.interrupt(now)
        self.changed.emit()

    @property
    def _can_caption(self):
        return self.behavior.can_roam and not (self.full or self.passthrough or self.opening)

    def _caption(self, kind, now):
        # Leaving and hiding never take over the foreground interaction.
        if not self._can_caption:
            kind = ""
        self._caption_kind = kind
        self._caption_until = now + CAPTION_SECONDS
        line = self.behavior.say(TRAVEL_LINES[kind]) if kind else ""
        self.edge.caption = line if kind == "hide" else ""
        self.desk.caption = line if kind != "hide" else ""

    def _tick_caption(self, now):
        kind = self._caption_kind
        if not kind:
            return
        if (not self._can_caption
                or (kind in ("leave", "walk", "blocked") and self.phase not in ("leaving", "away"))
                or (kind == "walk" and self.roamer.host is None)):
            self._caption("", now)
        elif now >= self._caption_until:
            # Skip a missed follow-up after sleep or a fallback to the screen edge.
            follow = (kind == "leave" and self.phase == "away" and self.roamer.host is not None
                      and now < self._caption_until + CAPTION_SECONDS)
            self._caption("walk" if follow else "", self._caption_until)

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
            self._caption("hide", self.hidden_since)
        elif not hide:
            # The event loop may have slept through the entire hidden period.
            now = self.clock()
            self.idle.reset(now)
            if self.behavior.mode == "closed":
                self.opening = True
                self.behavior.open(None, now)
            elif self.show_hand:
                self._caption("restore", now)
        self.manual_hide = hide
        self.refresh(force=True)
        self.changed.emit()

    def set_passthrough(self, enabled):
        if enabled:
            if self.phase in ("away", "leaving"):
                self.recall(manual=False)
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
        if key.startswith("codex:") or (key == "cancel" and self.codex and self.codex.opened):
            self._codex_action(key, now)
        elif key == "recall":
            self.recall()
        elif key in ("jump", "reverse") and self.can_steer:
            if not self.roamer.refresh(*self._path_args(), all_windows=True):
                self._phase("home", now)
            elif key == "jump" and not self.roamer.jump():
                self._caption("blocked", now)
            else:
                if key == "reverse":
                    self.roamer.reverse()
                if self._caption_kind == "blocked":
                    self._caption("", now)
                self.return_at = now + TRIP_SECONDS
                self.last = self.last_host_check = now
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

    @property
    def can_steer(self):
        return (self.phase == "away" and not self.roamer.flying and not self.walker.pressed
                and not self.hidden and not self.passthrough and not self.settings.reduced)

    def _drag(self):
        w = self.walker
        if self.phase != "away" or not w.dragging:
            return
        now = self.clock()
        if (self._drag_scene is None or now - self._last_aim >= .06
                or self._drag_scene.scale != self.space.scale):
            self._drag_scene = self.roamer.scan(*self._path_args(), previous=self._drag_scene)
            self._last_aim = now
        scene = self._drag_scene
        held, target = self.roamer.aim(scene, w.pressed[1], w.drag_position)
        w.present(held.foot(scene.radius), scene.scale, w.pose)
        if target:
            w.guide.present(target.point, target.path.angle, scene.scale)
        elif scene.table.contains(w.drag_position):
            w.guide.present(scene.table.center(), 0, scene.scale, home=True)
        else:
            w.guide.hide()

    def _drop(self, press, cursor):
        if self.phase != "away" or self.hidden or self.passthrough:
            return
        # A window might have moved or closed since the last guide update.
        scene = self.roamer.scan(*self._path_args(), previous=self._drag_scene)
        self._drag_scene = None
        held, target = self.roamer.aim(scene, press, cursor)
        now = self.clock()
        if scene.table.contains(cursor):
            self._caption("recall", now)
            self._phase("home" if self.settings.reduced else "bow", now)
        elif not target:
            self._phase("home", now)
        else:
            self.roamer.drop(scene, held, target, animate=not self.settings.reduced)
            self.return_at = now + TRIP_SECONDS
            self.last = self.last_host_check = now
        self.refresh()

    def leave(self, route="auto"):
        if not self.can_leave or self.opening:
            return False
        now = self.clock()
        if not self.roamer.start(*self._path_args(), route):
            return False
        self.last_host_check = now
        self._phase("leaving", now)
        if route != "auto":
            self._caption("leave", now)
        self.assets.preload("Standby_C01")
        return True

    def recall(self, *, manual=True):
        now = self.clock()
        if manual and self.phase in ("leaving", "away"):
            self._caption("recall", now)
        if self.phase == "leaving" or (self.phase == "away" and self.settings.reduced):
            self._phase("home", now)
        elif self.phase == "away":
            self.contact = self.walker.space.anchor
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
        bounds = oriented_smoke(self.walker.pose.angle)
        effect = Layout(self.contact, self.space.scale, QRectF()).global_rect(bounds)
        effect = effect.adjusted(1e-6, 1e-6, -1e-6, -1e-6)
        return (QRectF(self.screen.availableGeometry()).contains(effect)
                and not effect.intersects(self.space.global_rect(TABLE)))

    def _travel(self, now, dt):
        if self.phase == "away" and self.walker.dragging:
            self._drag()
            return
        self._drag_scene = None
        # Freeze the last visible point before a disappearing host can cause
        # a route change on the very frame of the automatic recall.
        if (self.phase == "away" and now >= self.return_at
                and not self.walker.pressed and not self.menu_open):
            self.recall(manual=False)
        # Poll moving window edges at about 30 Hz. Keep a clicked pose still
        # until release, even when another application comes to the front.
        interval = .03 if self.roamer.host is not None or self.roamer.flying else .15
        if (self.phase in ("leaving", "away") and not self.walker.pressed
                and now - self.last_host_check >= interval):
            self.last_host_check = now
            if not self.roamer.refresh(*self._path_args()):
                self._phase("home", now)
                return
        if self.phase == "leaving" and now - self.since >= .2:
            self._phase("away", now)
        if self.phase == "away":
            age = now - self.since
            if self.settings.reduced:
                age = .08
            elif age >= PEEK_SECONDS and not self.walker.pressed and not self.menu_open:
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
        if self.codex and not self.can_show_codex:
            self.codex.dismiss()
        buzz = self.behavior.buzz
        if self._saved_revision != buzz.revision:
            self.save()
        if before != self.behavior.mode or self._last_buzz != buzz.value:
            self._last_buzz = buzz.value
            self.changed.emit()
        if self.timer.isActive() and self.timer.interval() != self.interval():
            self.timer.setInterval(self.interval())
        if self.hidden:
            self._tick_caption(now)
            self.idle.reset(now)
            self.walker.hide()
            # Closing commits immediately. Only the already visible desk can
            # finish the last flame, and a tray reopen may interrupt it.
            if (self.behavior.mode == "closed" and self.desk.isVisible()
                    and not (self.full or self.manual_hide or self.settings.reduced)):
                age = now - self.behavior.clip_started
                if age < CLOSE_SECONDS:
                    self.desk.present(self.space, now, "closing", age)
                    return
            self.desk.hide()
            if self.show_hand:
                age = 0 if self.settings.reduced else now - self.hidden_since
                self.edge.present(self.screen.availableGeometry(), self.settings.edge,
                                  self.space.scale, age)
            else:
                self.edge.hide()
            return
        self.edge.hide()
        # A background task, its card and all cosmetic reactions leave the
        # patrol clock untouched. Only direct interaction resets idle time.
        if not self.can_leave or self.menu_open or self.settings.reduced or self.desk.pressed:
            self.idle.reset(now)
        elif self.idle.due(now, self.settings.frequency / 100):
            self.leave()
        if self.phase != "home":
            self._travel(now, dt)
        self._tick_caption(now)
        card = self.codex if self.can_show_codex else None
        self.desk.present(self.space, now, self.phase, now - self.since,
                          codex=card, wall=self.wall_clock() if card else 0)
