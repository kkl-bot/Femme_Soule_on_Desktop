"""Idle rolls, safe contact paths, and motion in global Qt logical pixels."""

from dataclasses import dataclass
from math import cos, tau
from random import Random
from time import monotonic

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QScreen

from .layout import SMOKE
from .windows import Window, visible_windows

PEEK_SECONDS = .25


@dataclass(frozen=True)
class Pose:
    sample: float
    dip: float
    facing_right: bool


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


@dataclass(frozen=True)
class Path:
    left: float
    right: float
    y: float
    host: int | None


def safe_path(
    work: QRectF, table: QRectF, scale: float, obstacles: list[QRectF],
    window: Window | None = None,
) -> Path | None:
    """Longest connected interval fitting the entire 144 × 144 recall effect."""
    y = window.rect.top() if window else work.bottom()
    width, height = SMOKE.width() * scale, SMOKE.height() * scale
    if y - height < work.top() or y > work.bottom():
        return None
    if window and (window.rect.isEmpty() or y >= work.bottom()):
        return None
    span = work.intersected(window.rect) if window else work
    left, right = span.left(), span.right()

    # A host's very top row must also be visible, even if a higher window's
    # top edge coincides with it. A screen route has no such supporting row.
    bottom = y + 1 if window else y
    blocked = sorted(
        (rect.left(), rect.right()) for rect in [table, *obstacles]
        if rect.top() < bottom and rect.bottom() > y - height
        and rect.right() > left and rect.left() < right
    )
    best = None
    for start, end in [*blocked, (right, right)]:
        length = start - left - width
        if length >= 48 and (best is None or length > best.right - best.left):
            best = Path(left + width / 2, start - width / 2, y, window.hwnd if window else None)
        left = max(left, end)
    return best


def routes(work: QRectF, table: QRectF, scale: float, windows: list[Window]) -> dict[int | None, Path]:
    """One candidate per host, regardless of its width or number of clear spans."""
    result = {}
    above = []
    for w in windows:
        if w.candidate:
            path = safe_path(work, table, scale, above, w)
            if path:
                result[w.hwnd] = path
        above.append(w.rect)
    # Ordinary applications are below the pet. Other topmost windows may cover it.
    bottom = safe_path(work, table, scale, [w.rect for w in windows if w.topmost])
    if bottom:
        result[None] = bottom
    return result


class Roamer:
    """Rebuild paths on geometry changes while retaining direction and progress."""

    def __init__(self, rng: Random | None = None):
        self._rng = rng or Random()
        self._path: Path | None = None
        self._scale = 1.0
        self._phase = 0.0
        self._stride = 0.0

    @property
    def host(self) -> int | None:
        return self._path.host if self._path else None

    @property
    def point(self) -> QPointF:
        path = self._path
        if path is None:
            return QPointF()
        fraction = 1 - abs(1 - self._phase)
        return QPointF(path.left + fraction * (path.right - path.left), path.y)

    def pose(self, age: float) -> Pose:
        """Play the entrance once, then breathe using C01's three distinct drawings."""
        right = self._phase < 1  # The original faces left.
        if age < PEEK_SECONDS:
            return Pose(age, 0, right)
        # Adjacent pairs of native frames are identical. Walk back through
        # the middle drawing instead of snapping from the last to the first.
        cycle = ((age - PEEK_SECONDS + 1e-9) / .64) % 1
        sample = (.08, 0, .08, .17)[int(cycle * 4)]
        # Only dip behind the edge. Never raise the cut line into the air.
        dip = (.20 + 1.2 * self._stride) * (1 - cos(tau * cycle))
        return Pose(sample, dip, right)

    def start(self, screen: QScreen, table: QRectF, scale: float, route: str = "auto") -> bool:
        if route not in ("auto", "window", "screen"):
            raise ValueError(f"Unknown edge route: {route}")
        self._scale = scale
        options = routes(QRectF(screen.availableGeometry()), table, scale, visible_windows(screen))
        hosts = [p for p in options.values() if p.host is not None]
        want_window = route == "window" or (
            route == "auto" and (None not in options or self._rng.random() < 0.5)
        )
        self._path = self._rng.choice(hosts) if want_window and hosts else options.get(None)
        self._phase = self._rng.random() * 2
        self._stride = 0.0
        return self._path is not None

    def refresh(self, screen: QScreen, table: QRectF, scale: float) -> bool:
        if self._path is None:
            return False
        self._scale = scale
        options = routes(QRectF(screen.availableGeometry()), table, scale, visible_windows(screen))
        self._path = options.get(self.host) or options.get(None)
        return self._path is not None

    def step(self, dt: float, cursor: QPointF) -> QPointF:
        p = self.point
        # C01's visible 123.5 × 93.5 area plus a small hover margin.
        local = (cursor - p) / self._scale
        paused = abs(local.x()) <= 74 and -106 <= local.y() <= 12
        # Stop immediately for the pointer but ease down to a small idle breath.
        step = max(dt, 0) / .24
        self._stride = max(0, self._stride - step) if paused else min(1, self._stride + step)
        if self._path is None or paused:
            return p
        # A triangular wave reflects even a long frame across multiple endpoints.
        length = self._path.right - self._path.left
        self._phase = (self._phase + max(dt, 0) * 48 / length) % 2
        return self.point
