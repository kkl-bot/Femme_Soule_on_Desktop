"""Small animated props drawn in the counter's logical coordinates."""

from math import ceil, cos, pi, sin, sqrt

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainterPath, QPen, QPolygonF

from .cards import CREAM, GOLD, INK, PINK


GLASSES = ("wine", "martini", "beer", "blue", "flute", "rocks")
PAPER = "#fff1c9"
BRASS = "#ffcd73"
SHINE = "#fffbe6"
EDGE = "#321d38"


def _wash(top, bottom, y1, y2):
    gradient = QLinearGradient(0, y1, 0, y2)
    gradient.setColorAt(0, QColor(top))
    gradient.setColorAt(1, QColor(bottom))
    return gradient


def _ink(p, fill, edge=EDGE, width=1.6):
    p.setBrush(QColor(fill) if isinstance(fill, str) else fill)
    p.setPen(QPen(QColor(edge), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
             if edge else Qt.NoPen)


def _poly(p, points, fill, edge=EDGE, width=1.6):
    _ink(p, fill, edge, width)
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in points]))


def _line(p, points, color, width=1.5):
    _ink(p, Qt.NoBrush, color, width)
    p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))


def _dot(p, x, y, radius, fill, edge=None, width=1.5):
    _ink(p, fill, edge, width)
    p.drawEllipse(QPointF(x, y), radius, radius)


def _heart(p, x, y, scale, color):
    p.save()
    p.translate(x, y)
    p.scale(scale, scale)
    path = QPainterPath(QPointF(0, -3))
    path.cubicTo(-7, -12, -15, -2, 0, 9)
    path.cubicTo(15, -2, 7, -12, 0, -3)
    _ink(p, color, None)
    p.drawPath(path)
    p.restore()


def _stack(p):
    """A ribbon, page edges and staggered spines readable at 75% scale."""
    p.save()
    p.translate(54, -17)
    _ink(p, "#6431172b", None)
    p.drawEllipse(QRectF(-29, -5, 58, 6))
    for i, (dx, w, top, base) in enumerate((
            (0, 24, "#5ccef2", "#3654a6"), (-4, 22, "#5bddac", "#12776e"),
            (2, 20, "#ff8294", "#a62d58"))):
        p.save()
        p.translate(dx, -i * 10)
        _poly(p, [(-w, -9), (-w+6, -14), (w+3, -14), (w, -9)], top)
        _ink(p, _wash(top, base, -10, 0))
        p.drawRoundedRect(QRectF(-w, -10, w*2, 10), 3, 3)
        _ink(p, PAPER, "#773845", .8)
        p.drawRoundedRect(QRectF(-w+7, -8, w*2-8, 6), 1, 1)
        _line(p, [(-w+9, -5), (w-3, -5)], "#dbad7a", .9)
        _line(p, [(-w+3, -7), (-w+3, -4)], BRASS, 1.4)
        if i == 2:
            _poly(p, [(5, -6), (11, -6), (11, 4), (8, 1), (5, 4)], "#f24265", "#762041", .8)
        p.restore()
    p.restore()


def _book(ui, t, bookmark):
    p = ui.p
    _stack(p)
    p.save()
    p.translate(0, -74 + 1.15*sin(2.8*t))
    p.rotate(1.7*sin(2.2*t))
    # She sees the pages. The viewer sees the outside of both boards, the
    # rounded binding and just the edge of the leaf curling up behind them.
    for side in (-1, 1):
        p.save()
        p.scale(side, 1)
        _poly(p, [(0, -17), (9, -26), (40, -30), (45, -21), (39, 10), (0, 17)],
              _wash(SHINE, "#e2a368", -32, -16), EDGE, 1.8)
        _line(p, [(3, -17), (12, -23), (40, -27)], "#d99962", 1)
        p.restore()
    # Lead with the outer corner. The rest of the sheet flexes and follows,
    # always clear of A14's mouth even when the corner crosses the binding.
    progress = min(1., (t % 1.48) / 1.12)
    theta = pi * (.5 - .5*cos(progress*pi))
    bend = sin(theta)
    corner, height = -40*cos(theta), -28-9*bend
    left, right = min(0, corner)-12*bend, max(0, corner)+6*bend
    leaf = QPainterPath(QPointF(left, -16))
    leaf.quadTo(left-3*bend, height+7, corner, height)
    leaf.quadTo(right+5*bend, height+4, right, -16)
    leaf.closeSubpath()
    _ink(p, _wash(SHINE, "#eab274", -36, -16), "#743d50", 1.1)
    p.drawPath(leaf)
    if bend > .18:
        curl = QPainterPath(QPointF(corner, height))
        curl.quadTo(right+5*bend, height+4, right, -16)
        curl.lineTo(right-7*bend, -16)
        curl.quadTo(right+2*bend, height+6, corner, height)
        _ink(p, "#fff6da", None)
        p.drawPath(curl)
    for side in (-1, 1):
        p.save()
        p.scale(side, 1)
        _poly(p, [(0, -17), (45, -26), (47, 16), (4, 26), (0, 24)],
              _wash("#ce4467" if side < 0 else "#ab3359", "#5c2047", -25, 23), EDGE, 2.2)
        _poly(p, [(6, -15), (42, -22), (43, 13), (6, 22)], Qt.NoBrush, BRASS, 1.3)
        _line(p, [(8, -12), (39, -18), (40, 10), (8, 17)], "#df8764", .7)
        for y, sy in ((-22, 1), (13, -1)):
            _poly(p, [(42, y), (42, y+sy*8), (34, y+1)], BRASS, None)
        if side < 0:
            for sign in (-1, 1):
                _poly(p, [(24+sign*4, -5), (24+sign*12, -10), (24+sign*10, -2),
                          (24+sign*5, 1)], BRASS, None)
            _heart(p, 24, -1, 1.05, PAPER)
            _heart(p, 24, -1, .65, "#d93260")
        else:
            ui.spark(24, -1, 9, BRASS)
            _dot(p, 24, -1, 2.2, SHINE)
        p.restore()
    _ink(p, _wash("#b13053", "#611b46", -18, 27), EDGE, 1.5)
    p.drawRoundedRect(QRectF(-4.5, -18, 9, 45), 3, 3)
    for y in (-13, -9, 17, 21):
        _line(p, [(-3, y), (3, y)], BRASS, 1.6)
    _poly(p, [(-2, 26), (4, 26), (8, 36), (4, 34), (1, 37)], "#ff6379", EDGE, 1)
    if bookmark:
        _line(p, [(24, -18), (31, -32)], EDGE, 3)
        _line(p, [(24, -18), (31, -32)], "#56af86", 1.5)
        _poly(p, [(29, -26), (35, -29), (41, -26), (36, -23)], "#69c89d", EDGE, 1)
        _poly(p, [(28, -25), (20, -26), (17, -32), (25, -31)], "#75d7a8", EDGE, 1)
        for x, y in ((28, -36), (35, -36), (30, -32)):
            _dot(p, x, y, 5.6, "#ea3561", "#681539", 1.3)
        _dot(p, 31, -35, 4.3, "#a81d4b", "#ff9aa6", 1.8)
        ui.spark(42, -40, 4.5, SHINE)
    ui.spark(-54, -14 + 2*cos(t*3), 3.8+sin(t*4), SHINE)
    ui.spark(49, -31, 3.5+cos(t*4), BRASS)
    p.restore()


def _glass(p, style):
    """Use silhouettes, not only the liquid color, to distinguish the helpers."""
    if style in ("wine", "martini", "flute"):
        for color, w in ((EDGE, 5), (SHINE, 2)):
            _line(p, [(0, 0), (0, 13)], color, w)
            _line(p, [(-6, 14), (6, 14)], color, w)
    if style == "wine":
        bowl = QPainterPath(QPointF(-8, -12))
        bowl.cubicTo(-17, 10, 17, 10, 8, -12)
        bowl.closeSubpath()
        _ink(p, _wash("#ffccd7", "#a71656", -12, 3), EDGE, 2)
        p.drawPath(bowl)
        _ink(p, "#ff5378", "#8a1f4c", 1)
        p.drawEllipse(QRectF(-9, -9, 18, 4))
        _line(p, [(-7, -5), (-6, -1), (-4, 0)], SHINE, 2)
        _line(p, [(-8, -11), (8, -11)], SHINE, 1.6)
    elif style == "martini":
        _poly(p, [(-14, -10), (14, -10), (0, 5)], "#caeff5", EDGE, 2)
        _poly(p, [(-9, -7), (9, -7), (0, 2)], "#1cbf9f", None)
        _line(p, [(1, -5), (11, -16)], EDGE, 1.6)
        _dot(p, 7, -12, 4, "#b7db43", EDGE)
        _dot(p, 7, -12, 1.5, "#d64d48")
        _line(p, [(-7, -7), (-4, -4)], SHINE, 1.5)
    elif style == "flute":
        _poly(p, [(-6, -15), (6, -15), (5, 0), (0, 5), (-5, 0)], "#fff3c4", EDGE, 2)
        _poly(p, [(-4, -10), (4, -10), (3, 0), (0, 3), (-3, 0)], "#ff9516", None)
        for x, y in ((1, -8), (-1, -4), (-2, -11), (2, -18)):
            _dot(p, x, y, 1.3, SHINE)
    elif style == "beer":
        _ink(p, Qt.NoBrush, EDGE, 5)
        p.drawRoundedRect(QRectF(5, -6, 9, 15), 4, 4)
        _ink(p, Qt.NoBrush, "#ffe0ac", 2)
        p.drawRoundedRect(QRectF(5, -6, 9, 15), 4, 4)
        _ink(p, _wash("#ffdc4e", "#e4741c", -7, 13), EDGE, 2)
        p.drawRoundedRect(QRectF(-12, -10, 20, 24), 3, 3)
        for x in (-8, -3, 2):
            _line(p, [(x, -3), (x, 9)], "#fff1a8", 1.8)
        for edge in (EDGE, None):
            for x, y, r in ((-9, -9, 4.5), (-3, -12, 5.5), (4, -10, 4.7), (1, -7, 4)):
                _dot(p, x, y, r, SHINE, edge, 2)
    elif style == "blue":
        _line(p, [(-2, 0), (7, -16), (13, -16)], EDGE, 4)
        _line(p, [(-2, 0), (7, -16), (13, -16)], PINK, 1.8)
        _poly(p, [(-10, -9), (10, -9), (7, 14), (-7, 14)], "#dcfaff", EDGE, 2)
        _poly(p, [(-8, -5), (8, -5), (5, 11), (-5, 11)],
              _wash("#6de9fb", "#4750c9", -5, 11), None)
        _dot(p, -8, -10, 5.5, "#ffb327", EDGE)
        _dot(p, -8, -10, 3.4, "#ffdf67", CREAM, 1)
        _line(p, [(-5, -1), (-4, 7)], SHINE, 1.8)
    else:
        _poly(p, [(-12, -8), (12, -8), (10, 12), (-10, 12)], "#ffddb2", EDGE, 2)
        _poly(p, [(-10, -3), (10, -3), (8, 9), (-8, 9)], "#db6428", None)
        _poly(p, [(-8, -4), (-2, -6), (0, 0), (-6, 2)], PAPER, "#ffa751", 1)
        _poly(p, [(6, -5), (8, 1), (2, 3), (0, -3)], SHINE, "#ffa751", 1)
        _line(p, [(-8, 10), (8, 10)], SHINE, 1.4)


def glass_positions(count, side_panel=False):
    """Keep clear of the face, sign, badge, gramophone and open panel."""
    right = ((105, -126), (149, -157), (83, -165), (148, -104))
    left = ((-109, -157), (-64, -162), (-152, -165))
    slots = ((right[0], left[0], right[1], left[1], right[2], right[3], left[2])
             if not side_panel else (right[0], left[1], right[1], right[2], right[3]))
    if count <= len(slots):
        return [(x, y, 1.) for x, y in slots[:count]]
    # Pack unusually large teams around the face, never over the open card.
    def grid(n, x, width, height):
        columns = ceil(sqrt(n * 1.2 * width / height))
        rows = ceil(n / columns)
        dx, dy = width / columns, height / rows
        size = min(1., dx / 40, dy / 48)
        return [(x + (i % columns + .5)*dx, -187 + (i // columns + .5)*dy, size)
                for i in range(n)]

    left_n = 0 if side_panel else count // 3
    points = grid(count - left_n, 75, 96, 101)
    if left_n:
        points.extend(grid(left_n, -173, 117, 58))
    return points


def draw_flight(ui, styles, t, side_panel):
    p = ui.p
    for i, (style, (x, y, size)) in enumerate(zip(styles, glass_positions(len(styles), side_panel))):
        if not style:
            continue
        phase = 2.3*t + i*2.4
        p.save()
        p.translate(x + 3*size*cos(phase*.65), y + 4*size*sin(phase))
        p.scale(size, size)
        p.rotate(7*sin(phase+.8))
        ui.spark(-14, -12, 3+1.2*sin(phase*1.45), BRASS)
        _glass(p, style)
        p.restore()


def _gear(p, x, y, radius, angle, color):
    p.save()
    p.translate(x, y)
    p.rotate(angle)
    points = []
    for i in range(8):
        for j, r in ((-.48, .76), (-.22, .76), (-.18, 1), (.18, 1), (.22, .76)):
            a = (i+j)*pi/4
            points.append((radius*r*cos(a), radius*r*sin(a)))
    _poly(p, points, color)
    _dot(p, 0, 0, radius*.44, EDGE, SHINE, .9)
    _dot(p, 0, 0, radius*.2, color)
    p.restore()


def draw_prop(ui, prop, t, *, bookmark=False):
    """Hand-sized tools sit below her eyes so the idle acting is still visible."""
    p = ui.p
    if prop == "book":
        _book(ui, t, bookmark)
        return
    p.save()
    p.translate(60, -81+1.3*sin(3*t))
    if prop == "running":
        _gear(p, -4, 3, 14, 55*t, BRASS)
        _gear(p, 12, -10, 9, 22-55*t, PINK)
        ui.spark(-15, -12, 3.5+sin(t*5), SHINE)
    elif prop == "replying":
        p.rotate(-10+4*cos(t*3))
        for side in (-1, 1):
            p.save()
            p.scale(side, 1)
            p.translate(16, -2)
            p.rotate(-14+16*sin(t*6))
            _poly(p, [(0, 10), (10, 4), (6, 3), (13, -4), (8, -4), (15, -12), (0, -7)], SHINE)
            p.restore()
        _ink(p, _wash(PAPER, "#ffa7a5", -11, 10))
        p.drawRoundedRect(QRectF(-17, -11, 34, 23), 2, 2)
        _poly(p, [(-16, -10), (16, -10), (0, 3)], SHINE, "#9c5a60", 1.2)
        _heart(p, 0, 2, .8, "#cc2459")
    elif prop == "sleeping":
        for i in range(3):
            y, x, w = -i*11 + 1.7*sin(2*t+i), 6*i-6, 10-i*2
            points = [(x, y), (x+w, y), (x, y+w), (x+w, y+w)]
            _line(p, points, INK, 4.8)
            _line(p, points, SHINE, 2.1)
    else:
        p.rotate(-7)
        if prop in ("editing", "reviewing", "planning"):
            _ink(p, _wash(SHINE, "#ffc582", -17, 17))
            p.drawRoundedRect(QRectF(-15, -17, 27, 35), 3, 3)
            for i in range(3):
                y = i*8-8
                _line(p, [(-2, y), (7, y)], "#af6750", 1.7)
                if prop == "planning" and i < 1+int(t*1.5)%3:
                    _line(p, [(-11, y), (-9, y+2), (-6, y-2)], "#408578", 2.2)
                else:
                    _dot(p, -9, y, 1.5, "#d54960")
            if prop == "planning":
                _ink(p, "#da4268", EDGE, 1.4)
                p.drawRoundedRect(QRectF(-9, -20, 15, 7), 2, 2)
        if prop == "editing":
            p.translate(4+sin(t*5)*5, 5+cos(t*10)*2)
            _poly(p, [(0, 0), (3, -17), (14, -29), (21, -30), (18, -18),
                      (12, -14), (15, -14), (10, -8)], _wash("#ffced7", "#ef4179", -27, -5))
            _line(p, [(14, -22), (1, -3), (-2, 4)], "#873555", 1.4)
        if prop in ("checking", "reviewing"):
            p.translate(sin(t*2.6)*5, -4+cos(t*2)*3)
            for w, c in ((8, EDGE), (4, "#ba6849")):
                _line(p, [(8, 8), (18, 19)], c, w)
            _dot(p, 0, 0, 13, BRASS, EDGE, 2)
            _dot(p, 0, 0, 10, _wash("#c9ffff", "#487bae", -9, 10), EDGE, 1.2)
            _line(p, [(-7, 0), (-6, -4), (-3, -6)], SHINE, 2)
            if prop == "reviewing":
                _line(p, [(-4, 1), (-1, 4), (5, -3)], SHINE, 2.3)
            else:
                ui.spark(3, 1, 4.2, SHINE)
    p.restore()


def draw_alert(ui, kind, line, t, side_panel):
    """A non-activating placard. Clicking it only dismisses this reminder."""
    p = ui.p
    rect = QRectF(-88, -273, 247, 78) if side_panel else QRectF(-145, -273, 290, 78)
    ui.buttons["codex:ack"] = rect
    x, y = rect.x(), rect.y()
    w = rect.width()
    title = {"question": "Codex 等你回答", "approval": "Codex 等你审批", "failed": "Codex 任务出错"}[kind]
    panel = "#832747" if kind == "failed" else "#62304f"
    ui.box(rect.translated(0, 4), "#61241328", radius=14)
    ui.box(rect, INK, BRASS if ui.hover == "codex:ack" else "#ef829c", 14)
    _ink(p, _wash(panel, "#372039", y, y+78), "#d89067", 1.3)
    p.drawRoundedRect(rect.adjusted(4, 4, -4, -4), 10, 10)
    p.save()
    p.translate(x+35, y+38)
    p.rotate(5*sin(t*3.8))
    _poly(p, [(-13, 5), (-11, 28), (0, 22), (11, 28), (13, 5)], "#cb3c67", BRASS, 1.2)
    _dot(p, 0, 0, 20, _wash("#ffe6a6", "#fa9a69", -18, 20), EDGE, 2)
    _dot(p, 0, 0, 16, "#a22e55", SHINE, 1.2)
    ui.text(QRectF(-15, -17, 30, 33), "?" if kind == "question" else "!", 24, SHINE, True)
    p.restore()
    ui.text(QRectF(x+53, y+9, w-82, 33), title, 19, SHINE, True)
    ui.text(QRectF(x+45, y+41, w-62, 25), line, 12, "#ffdae3", True)
    ui.text(QRectF(x+w-31, y+6, 24, 24), "×", 16, BRASS)
    ui.spark(x+w-23, y+55, 4+sin(t*4), BRASS)
