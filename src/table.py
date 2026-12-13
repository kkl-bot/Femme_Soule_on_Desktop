"""Counter props in the same logical coordinates as the glasses and the actor."""

from math import hypot

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient

from .cards import Cards, WINE
from .layout import TABLE, opaque

BOTTLE = QRectF(-82, -74, 56, 56)
COASTER = QPointF(85, -37)
CLOSE_SECONDS = 1.45  # Hold the dark wick for the last 300 ms.
FLAME = QRect(329, 30, 8, 12)

# Half-width of each row of glass in the original 352 x 80 sprite, from
# the rim to the neck. Transfer by area so the narrow rows drain faster.
CHAMBER = (6, 6, 6, 6, 6, 6, 5, 4, 3, 2, 1, 1)
CAPACITY = sum(CHAMBER) - CHAMBER[0]


def _hourglass(p, progress, grain):
    glass = QLinearGradient(67, 0, 79, 0)
    sand = QLinearGradient(67, 0, 79, 0)
    for i, (pane, grains) in enumerate((
            ("#452439", "#8d1836"), ("#936484", "#ec665a"), ("#674261", "#f04c5f"),
            ("#503047", "#b61b46"), ("#a8768d", "#ed8a79"))):
        glass.setColorAt(i/4, QColor(pane))
        sand.setColorAt(i/4, QColor(grains))
    for top, fraction in ((True, 1 - progress), (False, progress)):
        left = CAPACITY * fraction
        for row in range(len(CHAMBER)):
            width = CHAMBER[-1-row] if top else CHAMBER[row]
            y = (43 if top else 57) - row
            x = 73 - width
            p.fillRect(x, y, width * 2, 1, glass)
            # Blend the top row and its glint instead of jumping a whole pixel.
            if left > 0:
                coverage = min(1, left / width)
                p.setOpacity(coverage)
                p.fillRect(x, y, width * 2, 1, sand)
                p.setOpacity(1)
                shine = max(0, 1 - abs(left / width - 1))
                if shine:
                    p.fillRect(x, y, width * 2, 1, QColor(255, 208, 133, round(215 * shine)))
                left -= width
            if width >= 4:
                p.fillRect(x, y, 1, 1, QColor("#8b310b28"))
                p.fillRect(x+1, y, 1, 1, QColor("#aaffedef" if y in (34, 35, 52, 53) else "#42ffcfdb"))
                p.fillRect(72+width, y, 1, 1, QColor("#66ffe7ed"))
    p.fillRect(72, 44, 2, 2, glass)
    if grain is not None:
        p.fillRect(72, 43, 1, 8, QColor("#acff925f"))
        p.fillRect(72, 44 + grain, 1, 2, QColor("#fff5c8"))
        p.fillRect(73, 48 + grain, 1, 1, QColor("#ffc65f"))


def _snuff(p, counter, light):
    # Reuse the original flame, keeping its foot on the wick as it shrinks.
    p.setCompositionMode(QPainter.CompositionMode_Clear)
    p.fillRect(FLAME, Qt.transparent)
    p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
    p.fillRect(326, 42, 15, 18, QColor(38, 13, 37, round(136 * (1 - light))))
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.fillRect(332, 40, 2, 4, QColor("#331526"))
    if light > 0:
        width, height = 2 + 6 * light, 12 * light
        p.setOpacity(light ** .6)
        p.drawImage(QRectF(333 - width / 2, 42 - height, width, height), counter, QRectF(FLAME))
        p.setOpacity(1)


def _coaster(p, stamp):
    # Lean the seal against the rose case, clear of the rightmost shot.
    ink = {"搞定了": WINE, "撑过了": "#385173", "没理由": "#843c66"}[stamp]
    p.save()
    p.translate(COASTER)
    p.rotate(-8)
    p.setPen(QPen(QColor("#321322"), 1.5))
    p.setBrush(QColor("#914632"))
    p.drawEllipse(QRectF(-20, -18, 40, 40))
    p.setPen(QPen(QColor("#ad6837"), 1))
    p.setBrush(QColor("#ffdfad"))
    p.drawEllipse(QRectF(-20, -20, 40, 40))
    p.setPen(QPen(QColor(ink), 1))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QRectF(-17.5, -17.5, 35, 35))
    ui = Cards(p, "", {})
    ui.spark(0, -11.5, 3.5, ink)
    ui.spark(0, 11.5, 3, ink)
    ui.text(QRectF(-20, -9, 40, 18), stamp, 11, ink, True)
    p.restore()


class Tabletop:
    def __init__(self, assets):
        self.assets = assets
        self.counter = assets.counter
        self.bottle = self.stamp = None
        self._frame = None

    def update(self, behavior, now, reduced, closing_age=None):
        number = behavior.table_bottle
        self.bottle = self.assets.bottle(number) if number is not None else None
        self.stamp = behavior.table_stamp
        progress = behavior.sand_progress(now)
        sand = round(progress, 3) if progress is not None else None
        grain = int(now * 3) % 4 if behavior.timer == "running" and not reduced else None
        light = 1.0 if closing_age is None else max(0., 1 - closing_age / (CLOSE_SECONDS - .3))
        # Do not rebuild the counter on every GIF frame. Preserve the original
        # asset for every other desk and for an exact reset on reopening.
        key = sand, grain, light
        if key != self._frame:
            self._frame = key
            self.counter = self.assets.counter.copy()
            with QPainter(self.counter) as p:
                if sand is not None:
                    _hourglass(p, sand, grain)
                if light < 1:
                    _snuff(p, self.assets.counter, light)
                if light > 0:
                    # Warm the wax and the rose case without adding opaque
                    # pixels beside them to the window's input surface.
                    p.setCompositionMode(QPainter.CompositionMode_SourceAtop)
                    glow = QRadialGradient(QPointF(333.5, 38), 25)
                    glow.setColorAt(0, QColor(255, 195, 89, round(100 * light)))
                    glow.setColorAt(1, QColor(255, 131, 51, 0))
                    p.fillRect(QRectF(308, 13, 44, 50), glow)
        return number, self.stamp, key

    def hit(self, pt):
        return (opaque(self.counter, TABLE, pt)
                or (self.bottle is not None and opaque(self.bottle, BOTTLE, pt))
                or (self.stamp is not None and hypot(pt.x()-COASTER.x(), pt.y()-COASTER.y()) <= 20))

    def draw_props(self, p):
        if self.bottle is not None:
            p.drawImage(BOTTLE, self.bottle)
        if self.stamp:
            _coaster(p, self.stamp)
