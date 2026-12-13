"""Idle rolls, safe contact paths, and motion in global Qt logical pixels."""

from dataclasses import dataclass
from math import cos, tau
from random import Random
from time import monotonic

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QScreen, QTransform

from .layout import SMOKE
from .windows import Window, visible_windows

PEEK_SECONDS = .25
EDGE_ANGLES = {"top": 0, "right": 90, "bottom": 180, "left": 270}


@dataclass(frozen=True)
class Pose:
    sample: float
    dip: float
    facing_right: bool
    angle: int = 0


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
    """Contact interval in coordinates rotated so the selected edge is on top."""
    left: float
    right: float
    y: float
    host: int | None
    side: str = "top"
    inside: bool = False

    @property
    def angle(self) -> int:
        return (EDGE_ANGLES[self.side] + (180 if self.inside else 0)) % 360

    def point(self, fraction: float) -> QPointF:
        contact = QPointF(self.left + fraction * (self.right - self.left), self.y)
        return QTransform().rotate(EDGE_ANGLES[self.side]).map(contact)


def safe_path(
    work: QRectF, table: QRectF, scale: float, obstacles: list[QRectF],
    window: Window | None = None, side: str = "top",
) -> Path | None:
    """Longest connected interval fitting the entire 144 × 144 recall effect."""
    # Rotate the desktop, never the contact line within the host. In this
    # frame every outside route extends up, every inside route extends down.
    local = QTransform().rotate(-EDGE_ANGLES[side])
    work = local.mapRect(work)
    host = local.mapRect(window.rect) if window else work
    y = host.top() if window else work.bottom()
    span = work.intersected(host) if window else work
    if span.isEmpty() or y < work.top():
        return None  # A clipped host must not acquire a fictitious screen edge.
    width, height = SMOKE.width() * scale, SMOKE.height() * scale
    inside = y - height < work.top()
    if inside and (not window or y + height > span.bottom()):
        return None
    left, right = span.left(), span.right()

    # Include the first row of the host even when standing outside it.
    top = y if inside else y - height
    bottom = y + height if inside else y + (1 if window else 0)
    blocked = sorted(
        (rect.left(), rect.right()) for rect in map(local.mapRect, [table, *obstacles])
        if not rect.isEmpty() and rect.top() < bottom and rect.bottom() > top
        and rect.right() > left and rect.left() < right
    )
    best = None
    for start, end in [*blocked, (right, right)]:
        length = start - left - width
        if length >= 48 and (best is None or length > best.right - best.left):
            best = Path(left + width / 2, start - width / 2, y,
                        window.hwnd if window else None, side, inside)
        left = max(left, end)
    return best


def routes(work: QRectF, table: QRectF, scale: float,
           windows: list[Window]) -> tuple[list[Path], Path | None]:
    """Choose the frontmost ordinary window before testing any of its edges."""
    edges = []
    for i, window in enumerate(windows):
        if window.candidate:
            above = [w.rect for w in windows[:i]]
            for side in EDGE_ANGLES:
                path = safe_path(work, table, scale, above, window, side)
                if path:
                    edges.append(path)
            break
    # Ordinary applications are below the pet. Other topmost windows may cover it.
    bottom = safe_path(work, table, scale, [w.rect for w in windows if w.topmost])
    return edges, bottom


class Roamer:
    """Rebuild paths on geometry changes while retaining direction and progress."""

    def __init__(self, rng: Random | None = None):
        self._rng = rng or Random()
        self._path: Path | None = None
        self._follow_window = False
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
        return path.point(fraction)

    def pose(self, age: float) -> Pose:
        """Play the entrance once, then breathe using C01's three distinct drawings."""
        angle = self._path.angle if self._path else 0
        # Turning inward reverses the drawing's local x axis, not the walk.
        right = self._phase < 1
        if self._path and self._path.inside:
            right = not right
        if age < PEEK_SECONDS:
            return Pose(age, 0, right, angle)
        # Adjacent pairs of native frames are identical. Walk back through
        # the middle drawing instead of snapping from the last to the first.
        cycle = ((age - PEEK_SECONDS + 1e-9) / .64) % 1
        sample = (.08, 0, .08, .17)[int(cycle * 4)]
        # Only dip behind the edge. Never raise the cut line into the air.
        dip = (.20 + 1.2 * self._stride) * (1 - cos(tau * cycle))
        return Pose(sample, dip, right, angle)

    def start(self, screen: QScreen, table: QRectF, scale: float, route: str = "auto") -> bool:
        if route not in ("auto", "window", "screen"):
            raise ValueError(f"Unknown edge route: {route}")
        self._scale = scale
        edges, bottom = routes(QRectF(screen.availableGeometry()), table, scale, visible_windows(screen))
        self._follow_window = route == "window" or (
            route == "auto" and (bottom is None or self._rng.random() < 0.5)
        )
        self._path = self._rng.choice(edges) if self._follow_window and edges else bottom
        self._phase = self._rng.random() * 2
        self._stride = 0.0
        return self._path is not None

    def refresh(self, screen: QScreen, table: QRectF, scale: float) -> bool:
        if self._path is None:
            return False
        self._scale = scale
        edges, bottom = routes(QRectF(screen.availableGeometry()), table, scale, visible_windows(screen))
        if self._follow_window and edges:
            side = self._path.side if self.host is not None else None
            same = next((p for p in edges if p.side == side), None)
            self._path = same or self._rng.choice(edges)
        else:
            self._path = bottom
        return self._path is not None

    def step(self, dt: float, cursor: QPointF) -> QPointF:
        p = self.point
        if self._path is None:
            return p
        # C01's visible 123.5 × 93.5 area plus a small hover margin.
        local = QTransform().rotate(-self._path.angle).map((cursor - p) / self._scale)
        paused = abs(local.x()) <= 74 and -106 <= local.y() <= 12
        # Stop immediately for the pointer but ease down to a small idle breath.
        step = max(dt, 0) / .24
        self._stride = max(0, self._stride - step) if paused else min(1, self._stride + step)
        if paused:
            return p
        # A triangular wave reflects even a long frame across multiple endpoints.
        length = self._path.right - self._path.left
        self._phase = (self._phase + max(dt, 0) * 48 / length) % 2
        return self.point
