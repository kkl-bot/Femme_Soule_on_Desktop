"""Idle rolls, safe contact paths, and motion in global Qt logical pixels."""

from dataclasses import dataclass, replace
from math import cos, tau
from random import Random
from time import monotonic

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QScreen, QTransform

from .navigation import Body, Jump, Landing, Path, RouteMap, distance, intervals
from .windows import Window, visible_windows

PEEK_SECONDS = .25
SPEED = 48.


@dataclass(frozen=True)
class Pose:
    sample: float
    dip: float
    facing_right: bool
    angle: float = 0
    airborne: float = 0.


class RoamClock:
    """Use monotonic seconds. The caller resets on every ineligible activity."""

    def __init__(self, now: float | None = None, rng: Random | None = None):
        self._rng = rng or Random()
        self._cooldown = 0.0
        self.reset(monotonic() if now is None else now)

    def reset(self, now: float) -> None:
        self._next = max(now + 180.0, self._cooldown)

    def returned(self, now: float) -> None:
        self._cooldown = now + 600.0
        self.reset(now)

    def due(self, now: float, probability: float = 0.2) -> bool:
        if now < self._next:
            return False
        # Never replay a backlog of rolls after sleep or a blocked event loop.
        self._next = now + 60.0
        return probability > 0 and self._rng.random() < probability


def safe_path(
    work: QRectF, table: QRectF, scale: float, obstacles: list[QRectF],
    window: Window | None = None, side: str = "top",
) -> Path | None:
    """Longest usable stretch, for single-edge callers."""
    paths = intervals(work, table, scale, obstacles, window, side)
    return max(paths, key=lambda p: p.length, default=None)


def routes(work: QRectF, table: QRectF, scale: float,
           windows: list[Window]) -> tuple[list[Path], Path | None]:
    return RouteMap(work, table, scale, windows).entry()


class Roamer:
    """Walk ledges, follow moving frames and revalidate jumps on desktop changes."""

    def __init__(self, rng: Random | None = None):
        self._rng = rng or Random()
        self._map: RouteMap | None = None
        self._at: Landing | None = None
        self._jump: Jump | None = None
        self._follow_window = False
        self._recent: list[tuple[int, str]] = []
        self._stride = self._elapsed = self._walking = self._settle = 0.
        self._until_jump = 0.

    @property
    def host(self) -> int | None:
        return self._at.path.host if self._at else None

    @property
    def flying(self) -> bool:
        return self._jump is not None

    @property
    def body(self) -> Body:
        if self._jump:
            return self._jump.at(self._elapsed / self._jump.duration)
        return self._at.body(self._map.radius)

    @property
    def point(self) -> QPointF:
        if self._jump:
            return self.body.foot(self._map.radius)
        return self._at.point if self._at else QPointF()

    def pose(self, age: float) -> Pose:
        """Use the three C01 drawings for breathing, takeoff and landing."""
        if self._jump:
            t = self._elapsed / self._jump.duration
            lift = 4 * t * (1 - t)
            facing = self._at if t < .5 else self._jump.target
            right = facing.forward != facing.path.inside
            return Pose(.17 if lift > .65 else .08, 0, right, self.body.angle, lift)
        angle = self._at.path.angle if self._at else 0
        right = self._at.forward != self._at.path.inside if self._at else True
        if age < PEEK_SECONDS:
            return Pose(age, 0, right, angle)
        cycle = ((age - PEEK_SECONDS + 1e-9) / .64) % 1
        sample = (.08, 0, .08, .17)[int(cycle * 4)]
        dip = (.20 + 1.2 * self._stride) * (1 - cos(tau * cycle))
        if self._settle > 0:
            dip += 3.5 * (1 - cos(tau * self._settle / .20))
        return Pose(sample, dip, right, angle)

    def scan(self, screen: QScreen, table: QRectF, scale: float, *,
             all_windows=True, previous: RouteMap | None = None) -> RouteMap:
        """A stationary desktop needs no geometry work on subsequent polls."""
        windows = visible_windows(screen, include_background=all_windows)
        work = QRectF(screen.availableGeometry())
        old = previous or self._map
        if (old and old.windows == windows and old.work == work
                and old.table == table and old.scale == scale):
            return old
        return RouteMap(work, table, scale, windows)

    def start(self, screen: QScreen, table: QRectF, scale: float, route: str = "auto") -> bool:
        if route not in ("auto", "window", "screen"):
            raise ValueError(f"Unknown edge route: {route}")
        self._map = self.scan(screen, table, scale, all_windows=route != "screen")
        edges, bottom = self._map.entry()
        self._follow_window = route == "window" or (
            route == "auto" and (bottom is None or self._rng.random() < .5)
        )
        # A tiny dialog at the front must not hide a usable background host.
        edges = edges or self._map.edges
        path = self._rng.choice(edges) if self._follow_window and edges else bottom
        phase = self._rng.random() * 2
        self._at = Landing(path, 1 - abs(1 - phase), phase < 1) if path else None
        self._jump = None
        self._recent.clear()
        self._stride = self._elapsed = self._walking = self._settle = 0.
        self._until_jump = 4.5
        return self._at is not None

    def _land(self, target: Landing, *, bounce=True):
        if self.host is not None:
            self._recent.append((self.host, self._at.path.side))
            self._recent = self._recent[-4:]
        if self.host != target.path.host:
            self._until_jump = 7.
        self._at, self._jump = target, None
        self._walking = self._stride = self._elapsed = 0.
        self._settle = .20 if bounce else 0.

    def _retarget(self, new: RouteMap) -> bool:
        """Keep a valid flight, or bend the remaining arc to a moving landing."""
        jump = self._jump
        target = new.reattach(jump.target, self._map)
        if not target:
            return False
        if (target == jump.target and new.work == self._map.work and new.scale == self._map.scale
                and new.table == self._map.table
                and [w for w in new.windows if w.topmost] == [w for w in self._map.windows if w.topmost]):
            return True
        end = target.body(new.radius)
        if distance(self.body.center, end.center) < 2 and (self.body.angle - end.angle) % 360 == 0:
            self._land(target)
            return True
        adjusted = new.flight(self.body, target, self.host, drop=True)
        if not adjusted:
            return False
        self._jump = replace(adjusted, duration=jump.duration - self._elapsed)
        self._elapsed = 0.
        return True

    def refresh(self, screen: QScreen, table: QRectF, scale: float, *, all_windows=False) -> bool:
        if self._at is None:
            return False
        new = self.scan(screen, table, scale, all_windows=all_windows or self._follow_window)
        if new is self._map:
            return True
        if self._jump and self._retarget(new):
            self._map = new
            return True

        # Changing foreground applications still follows the newly active frame.
        # A deliberate landing on a background window survives ordinary polling.
        entry, _ = new.entry()
        if self._follow_window and new.edges:
            choices = [p for p in new.edges if p.host == self.host]
            if not choices or (new.front != self._map.front and entry):
                choices = entry or new.edges
        else:
            choices = new.floor
        same = new.reattach(self._at, self._map)
        point = self.point
        interrupted = self.body if self._jump else None
        self._map, self._jump = new, None
        if not choices:
            self._at = None
            return False
        if not same or same.path not in choices:
            preferred = [p for p in choices if p.side == self._at.path.side] or choices
            path = min(preferred, key=lambda p: distance(point, p.point(p.project(point))))
            same = Landing.near(path, point)
        if interrupted:
            self._jump = new.flight(interrupted, same, self.host, drop=True)
            self._elapsed = 0.
            if self._jump:
                return True
        if self.host != same.path.host or self._at.path.side != same.path.side:
            self._land(same, bounce=False)
        else:
            self._at = same
        return True

    def aim(self, scene: RouteMap, press: QPointF, cursor: QPointF) -> tuple[Body, Landing | None]:
        """Translate by the mouse delta, preserving the pixel under the pointer."""
        body = self.body
        held = Body(body.center + cursor - press, body.angle).clamped(scene.work, scene.radius)
        return held, scene.drop_target(cursor, held)

    def drop(self, scene: RouteMap, held: Body, target: Landing, *, animate=True):
        self._map = scene
        self._follow_window = target.path.host is not None
        self._jump = scene.flight(held, target, self.host, drop=True) if animate else None
        self._until_jump = 7.
        self._elapsed = 0.
        if not self._jump:
            self._land(target, bounce=animate)

    def jump(self, *, manual=True) -> bool:
        if not self._at or self._jump:
            return False
        jump = self._map.jump_to_window(self._at, self._recent, manual=manual)
        if not jump:
            return False
        self._follow_window = True
        self._jump, self._elapsed = jump, 0.
        return True

    def reverse(self):
        if self._at and not self._jump:
            self._at = replace(self._at, forward=not self._at.forward)
            self._walking = 0.
            self._until_jump = max(self._until_jump, 4.5)

    def _advance(self, dt: float):
        at = self._at
        # Give a long maximized edge a chance to reach a corner in this trip.
        speed = max(SPEED, min(100., at.path.length / 10)) if self.host is not None else SPEED
        delta = dt * speed / at.path.length
        t = at.fraction + (delta if at.forward else -delta)
        self._walking += dt
        self._until_jump -= dt
        # Never launch from stale geometry after a long blockage or sleep.
        if self.host is not None and dt <= .5:
            if self._until_jump <= 0:
                self._until_jump = 2.5
                if self.jump(manual=False):
                    return
            if not 0 < t < 1 and self._walking >= .5:
                self._at = Landing(at.path, 1. if at.forward else 0., at.forward)
                if self._until_jump <= 3 and self.jump(manual=False):
                    return
                self._jump = self._map.turn(self._at)
                if self._jump:
                    self._elapsed = 0.
                    return
        # Reflection also handles several traversals in a single long frame.
        phase = (t if at.forward else 2 - t) % 2
        self._at = Landing(at.path, 1 - abs(1 - phase), phase < 1)

    def step(self, dt: float, cursor: QPointF) -> QPointF:
        if not self._at or dt <= 0:
            return self.point
        if self._jump:
            self._elapsed += dt
            if self._elapsed >= self._jump.duration:
                self._land(self._jump.target)
            return self.point
        self._settle = max(0., self._settle - dt)
        # Hover pauses the walk but lets the peek keep breathing.
        local = QTransform().rotate(-self._at.path.angle).map((cursor - self.point) / self._map.scale)
        paused = abs(local.x()) <= 74 and -106 <= local.y() <= 12
        step = dt / .24
        self._stride = max(0, self._stride - step) if paused else min(1, self._stride + step)
        if not paused:
            self._advance(dt)
        return self.point
