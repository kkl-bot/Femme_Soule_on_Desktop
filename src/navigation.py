"""Visible ledges and clearance for a walker in global Qt logical pixels."""

from dataclasses import dataclass
from math import ceil, cos, hypot, radians, sin, sqrt

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QTransform

from .layout import SMOKE
from .windows import Window


EDGE_ANGLES = {"top": 0, "right": 90, "bottom": 180, "left": 270}
SIDES = tuple(EDGE_ANGLES)


def distance(a: QPointF, b: QPointF) -> float:
    return hypot(a.x() - b.x(), a.y() - b.y())


def normal(angle: float) -> QPointF:
    """From the middle of the contact line towards the head."""
    return QTransform().rotate(angle).map(QPointF(0, -1))


def extent(angle: float, radius: float) -> float:
    """Half-width (also half-height) of the rotated recall square."""
    a = radians(angle % 90)
    return radius * (cos(a) + sin(a))


@dataclass(frozen=True)
class Body:
    center: QPointF
    angle: float

    def foot(self, radius: float) -> QPointF:
        return self.center - normal(self.angle) * radius

    def clamped(self, work: QRectF, radius: float) -> "Body":
        inset = extent(self.angle, radius)
        x = min(work.right() - inset, max(work.left() + inset, self.center.x()))
        y = min(work.bottom() - inset, max(work.top() + inset, self.center.y()))
        return Body(QPointF(x, y), self.angle)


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

    @property
    def length(self) -> float:
        return self.right - self.left

    def point(self, fraction: float) -> QPointF:
        contact = QPointF(self.left + fraction * self.length, self.y)
        return QTransform().rotate(EDGE_ANGLES[self.side]).map(contact)

    def project(self, point: QPointF) -> float:
        x = QTransform().rotate(-EDGE_ANGLES[self.side]).map(point).x()
        return max(0., min(1., (x - self.left) / self.length))


@dataclass(frozen=True)
class Landing:
    path: Path
    fraction: float
    forward: bool

    @property
    def point(self) -> QPointF:
        return self.path.point(self.fraction)

    def body(self, radius: float) -> Body:
        angle = self.path.angle
        return Body(self.point + normal(angle) * radius, angle)

    @classmethod
    def near(cls, path: Path, point: QPointF, margin=0.) -> "Landing":
        pad = min(.25, margin / path.length)
        t = max(pad, min(1 - pad, path.project(point)))
        return cls(path, t, t <= .5)


def intervals(
    work: QRectF, table: QRectF, scale: float, obstacles: list[QRectF],
    window: Window | None = None, side: str = "top",
) -> list[Path]:
    """Keep every connected span fitting the full smoke and 48 px of travel."""
    local = QTransform().rotate(-EDGE_ANGLES[side])
    work = local.mapRect(work)
    host = local.mapRect(window.rect) if window else work
    y = host.top() if window else work.bottom()
    span = work.intersected(host) if window else work
    if span.isEmpty() or y < work.top():
        return []  # Never invent an edge where the display clips a host.
    width, height = SMOKE.width() * scale, SMOKE.height() * scale
    left, right = span.left(), span.right()
    if right - left - width < 48:
        return []
    rects = [local.mapRect(r) for r in [table, *obstacles] if not r.isEmpty()]

    def free(inside):
        # Include the first row of the host even when standing outside it.
        top = y if inside else y - height
        bottom = y + height if inside else y + (1 if window else 0)
        blocked = sorted(
            (rect.left(), rect.right()) for rect in rects
            if rect.top() < bottom and rect.bottom() > top
            and rect.right() > left and rect.left() < right
        )
        paths, cursor = [], left
        for start, end in [*blocked, (right, right)]:
            if start - cursor - width >= 48:
                paths.append(Path(cursor + width / 2, start - width / 2, y,
                                  window.hwnd if window else None, side, inside))
            cursor = max(cursor, end)
        return paths

    outside = free(False) if y - height >= work.top() else []
    # A neighbouring window can fill the exterior just like the screen edge.
    # Never turn inwards if the actual contact line is hidden.
    if not outside and window and y + height <= span.bottom():
        return free(True)
    return outside


@dataclass(frozen=True)
class Jump:
    """Move the square's center, so rotating the feet never teleports the head."""
    start: Body
    end: Body
    target: Landing
    bend: QPointF
    duration: float

    def at(self, t: float) -> Body:
        center = self.start.center * (1 - t) + self.end.center * t + self.bend * (4 * t * (1 - t))
        # Leave a ledge before turning and finish the turn before touching down.
        turn = min(1., max(0., (t - .18) / .64))
        delta = (self.end.angle - self.start.angle + 180) % 360 - 180
        angle = self.start.angle + delta * turn ** 2 * (3 - 2 * turn)
        return Body(center, angle)

    def clear(self, work: QRectF, blockers: list[QRectF], radius: float) -> bool:
        """Bound the full swept volume, including between timer frames.

        Each quadratic sub-arc lies inside its three control points. Rotation
        is monotone, with maximum extent at either end or at 45 + 90k degrees.
        """
        previous = self.start
        steps = 16
        for i in range(1, steps + 1):
            current = self.at(i / steps)
            a, b = previous.center, current.center
            control = (a + b) / 2 + self.bend * (2 / steps ** 2)
            low, high = sorted((previous.angle, current.angle))
            size = (radius * sqrt(2) if 45 + 90 * ceil((low - 45) / 90) <= high
                    else max(extent(low, radius), extent(high, radius)))
            size -= 1e-6  # Exact contact is allowed.
            bounds = QRectF(a, b).normalized().adjusted(-size, -size, size, size)
            bounds = bounds.united(QRectF(control.x() - size, control.y() - size, 2 * size, 2 * size))
            if not work.contains(bounds) or any(r.intersects(bounds) for r in blockers):
                return False
            previous = current
        return True


class RouteMap:
    """A geometry snapshot, in Z order. Only higher frames can hide a ledge."""

    def __init__(self, work: QRectF, table: QRectF, scale: float, windows: list[Window]):
        self.work, self.table, self.scale = work, table, scale
        self.radius = SMOKE.width() * scale / 2
        self.windows = list(windows)
        self.front = next((w.hwnd for w in windows if w.candidate), None)
        self.edges: list[Path] = []
        above = []
        for window in windows:
            visible = window.rect.intersected(work)
            if visible.isEmpty() or any(rect.contains(visible) for rect in above):
                continue
            if window.candidate:
                for side in SIDES:
                    self.edges.extend(intervals(work, table, scale, above, window, side))
            above.append(window.rect)
            if window.rect.contains(work):
                break
        topmost = [w.rect for w in windows if w.topmost]
        self.floor = intervals(work, table, scale, topmost)

    def entry(self) -> tuple[list[Path], Path | None]:
        """Keep the original front-window, longest-per-side departure policy."""
        choices = {}
        for p in self.edges:
            if p.host == self.front and (p.side not in choices or choices[p.side].length < p.length):
                choices[p.side] = p
        return list(choices.values()), max(self.floor, key=lambda p: p.length, default=None)

    def reattach(self, at: Landing, old: "RouteMap") -> Landing | None:
        """Preserve progress on a moving frame, and position on a newly split edge."""
        path = at.path
        paths = self.edges if path.host is not None else self.floor
        matches = [p for p in paths if p.host == path.host and p.side == path.side]
        if not matches:
            return None
        if path in matches:
            return at
        before = next((w.rect for w in old.windows if w.hwnd == path.host), old.work)
        after = next((w.rect for w in self.windows if w.hwnd == path.host), self.work)
        point = at.point + after.topLeft() - before.topLeft()
        nearest = min(matches, key=lambda p: distance(p.point(p.project(point)), point))
        if before.size() != after.size() or old.scale != self.scale:
            fraction = at.fraction
        else:
            fraction = nearest.project(point)
        return Landing(nearest, fraction, at.forward)

    def drop_target(self, cursor: QPointF, body: Body) -> Landing | None:
        """Snap to a nearby rim, otherwise land on the first ledge below."""
        if self.table.contains(cursor):
            return None
        choices = [Landing.near(p, body.center) for p in [*self.edges, *self.floor]]
        if not choices:
            return None

        def gap(place):
            return min(distance(place.point, cursor),
                       distance(place.body(self.radius).center, body.center))

        closest = min(choices, key=gap)
        if gap(closest) <= self.radius:
            return closest
        under = next((w for w in self.windows if w.rect.contains(cursor)), None)
        if under and under.candidate:
            rims = [c for c in choices if c.path.host == under.hwnd]
            if rims:
                return min(rims, key=gap)
        below = [c for c in choices if c.path.angle == 0 and c.point.y() >= cursor.y()
                 and abs(c.point.x() - body.center.x()) <= self.radius]
        if below:
            return min(below, key=lambda c: c.point.y())
        return min((c for c in choices if c.path.host is None), key=gap, default=closest)

    def flight(self, body: Body, target: Landing, source: int | None, *,
               corner=False, drop=False) -> Jump | None:
        """Try a natural arc first, then shallower or inward arcs in tight spaces."""
        end = target.body(self.radius)
        length = distance(body.center, end.center)
        blockers = [self.table, *(w.rect for w in self.windows
                                 if w.topmost and w.hwnd not in (source, target.path.host))]
        duration = min(1.05, .34 + length / 900)
        rise = min(1.65 * self.radius, self.radius * .6 + .15 * length)
        bends = [QPointF(0, -rise), QPointF(0, -rise / 3)]
        if corner:
            inward = normal(body.angle) + normal(end.angle)
            bends.insert(0, inward * (.8 * self.radius))
            if length > 3 * self.radius:
                lift = max(1.8 * self.radius, .36 * length)
                bends.insert(1, inward * lift)
                # A narrow side lane may need a nearly vertical takeoff
                # or landing. Keep the control point inside that lane.
                bends.extend([(body.center - end.center) * .15 + normal(end.angle) * lift,
                              (end.center - body.center) * .15 + normal(body.angle) * lift])
        if drop:
            if length < 2 and body.angle == end.angle:
                return None
            duration = min(.65, .16 + length / 1200)
            bends.insert(0, (body.center - end.center) * .22)
        # With little headroom a side arc can still clear the rotation.
        bends.extend([QPointF(0, rise * .65), QPointF(-rise, 0), QPointF(rise, 0)])
        for bend in bends:
            jump = Jump(body, end, target, bend, duration)
            if jump.clear(self.work, blockers, self.radius):
                return jump
        return None

    def turn(self, at: Landing) -> Jump | None:
        """Bridge a short break in this rim or round the next corner."""
        p = at.path
        pieces = [other for other in self.edges if other.host == p.host and other.side == p.side]
        direction = 1 if at.forward else -1
        index = pieces.index(p) + direction
        if 0 <= index < len(pieces):
            beyond = Landing(pieces[index], 0. if at.forward else 1., at.forward)
            if distance(at.point, beyond.point) <= 5 * self.radius:
                jump = self.flight(at.body(self.radius), beyond, p.host)
                if jump:
                    return jump
        side = SIDES[(SIDES.index(p.side) + direction) % 4]
        adjacent = [other for other in self.edges if other.host == p.host and other.side == side]
        if not adjacent:
            return None
        other = adjacent[0 if at.forward else -1]
        target = Landing(other, 0. if at.forward else 1., at.forward)
        gap = distance(at.point, target.point)
        if gap > 9 * self.radius:
            return None
        if gap > 2.5 * self.radius:
            # A desk in the corner of a maximized window cuts both edges.
            # Give the arc room to descend beyond the obstruction.
            pad = min(.35, 2 * self.radius / other.length)
            target = Landing(other, pad if at.forward else 1 - pad, at.forward)
        return self.flight(at.body(self.radius), target, p.host, corner=True)

    def jump_to_window(self, at: Landing, recent: list[tuple[int, str]], *, manual=False) -> Jump | None:
        """Prefer a close, unvisited surface ahead with a similar orientation."""
        body = at.body(self.radius)
        direction = normal(EDGE_ANGLES[at.path.side] + 90) * (1 if at.forward else -1)
        options = []
        for p in self.edges:
            if p.host == at.path.host:
                continue
            repeated = (p.host, p.side) in recent
            visited = any(host == p.host for host, _ in recent)
            penalty = (p.angle != body.angle) + 3 * visited + 4 * repeated
            closest = Landing.near(p, body.center, self.radius * .35)
            # A blocked approach to the nearest point need not rule out the
            # entire ledge. Try the middle and the far half of longer spans.
            spots = [closest]
            if p.length > self.radius:
                spots.extend(Landing(p, f, f <= .5) for f in (.2, .5, .8)
                             if abs(f - closest.fraction) * p.length >= self.radius)
            for target in spots:
                center = target.body(self.radius).center
                length = distance(center, body.center)
                if length < self.radius * .65 or (not manual and length > max(520, 9 * self.radius)):
                    continue
                behind = QPointF.dotProduct(center - body.center, direction) < 0
                score = length + self.radius * (behind + penalty)
                options.append((score, target))
        for _, target in sorted(options, key=lambda item: item[0]):
            jump = self.flight(body, target, at.path.host)
            if jump:
                return jump
        return None
