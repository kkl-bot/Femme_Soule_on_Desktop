"""One logical coordinate system, relative to the table's bottom center."""

from dataclasses import dataclass
from math import ceil, floor

from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QImage, QTransform

TABLE = QRectF(-176, -80, 352, 80)
ACTOR = QRectF(-160, -192, 320, 180)
PEEK = QRectF(-163.5, -180, 320, 180)
SMOKE = QRectF(-72, -144, 144, 144)
ORDER_SIDE = QRectF(-360, -328, 264, 244)
ORDER_ABOVE = QRectF(-132, -439, 264, 244)


def oriented_smoke(angle: float) -> QRectF:
    """Walker bounds relative to the midpoint of its contact with the edge."""
    return QTransform().rotate(angle).mapRect(SMOKE)


def glass(x=0, y=-18):
    return QRectF(x - 16, y - 40, 32, 40)


def opaque(img: QImage, rect: QRectF, pt: QPointF) -> bool:
    """Inverse sample in the same source rectangle as drawImage (half-open)."""
    if not rect.contains(pt) or img.isNull():
        return False
    x = int((pt.x() - rect.x()) * img.width() / rect.width())
    y = int((pt.y() - rect.y()) * img.height() / rect.height())
    return x < img.width() and y < img.height() and (img.pixel(x, y) >> 24) > 0


@dataclass(frozen=True)
class Layout:
    anchor: QPointF
    scale: float
    order: QRectF

    @classmethod
    def on_screen(cls, area: QRect, percent: int) -> "Layout":
        # Reserve the full half-width at 150% so changing size never moves O.
        right = area.x() + area.width()
        margin = min(20, max(4, (area.width() - 528) // 2))
        x = right - margin - 264 if area.width() >= 528 + 2 * margin else area.center().x()
        # Fit the same three tabs at every size. Reserve the bottom margin
        # independently of the chosen page or whether the menu sits above her.
        y = area.y() + area.height() - 16
        height = area.height() - 21
        side_limit = min((x - area.x() - 5) / -ORDER_SIDE.left(), height / -ORDER_SIDE.top())
        above_limit = height / -ORDER_ABOVE.top()
        scale = min(percent / 100, (area.width() - 8) / 352, max(side_limit, above_limit))
        card = ORDER_SIDE if scale <= side_limit else ORDER_ABOVE
        return cls(QPointF(x, y), scale, card)

    def global_rect(self, rect: QRectF) -> QRectF:
        return QRectF(self.anchor + rect.topLeft() * self.scale, rect.size() * self.scale)

    def inverse(self, global_pt: QPointF) -> QPointF:
        return (global_pt - self.anchor) / self.scale

    def bounds(self, rect: QRectF) -> QRect:
        r = self.global_rect(rect)
        x, y = floor(r.x()) - 1, floor(r.y()) - 1
        return QRect(x, y, ceil(r.right()) - x + 1, ceil(r.bottom()) - y + 1)
