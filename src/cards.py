"""Painter controls for the bar. All positions share the table's coordinate space."""

from functools import lru_cache
from math import ceil

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF

from .dialogue import STAMPS
from .drinks import COIN_SIDES, DRINKS, MENU, PAGES

INK = "#2b1c35"
PLUM = "#42293e"
CREAM = "#fff5e2"
PINK = "#ffaabb"
GOLD = "#efbc70"
MUTED = "#debccd"
WINE = "#8f3652"
CENTER = Qt.AlignmentFlag.AlignCenter
LEFT = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
RIGHT = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight


@lru_cache(maxsize=32)
def face(px, bold, mono=False):
    font = QFont("Consolas" if mono else "Microsoft YaHei UI")
    font.setPixelSize(px)
    font.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return font


class Cards:
    def __init__(self, painter: QPainter, hover: str, buttons: dict):
        self.p = painter
        self.hover = hover
        self.buttons = buttons
        self.p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)

    def box(self, rect, color=INK, border=None, radius=7):
        self.p.setPen(QPen(QColor(border), 1) if border else Qt.PenStyle.NoPen)
        self.p.setBrush(QColor(color))
        self.p.drawRoundedRect(rect, radius, radius)

    def text(self, rect, value, size=13, color=CREAM, bold=False, align=CENTER, mono=False):
        self.p.setPen(QColor(color))
        self.p.setFont(face(size, bold, mono))
        self.p.drawText(rect, align, value)

    def spark(self, x, y, r=6, color=GOLD):
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(QColor(color))
        self.p.drawPolygon(QPolygonF([
            QPointF(x + dx * r, y + dy * r)
            for dx, dy in ((0,-1),(.24,-.25),(.85,0),(.24,.25),
                           (0,1),(-.24,.25),(-.85,0),(-.24,-.25))
        ]))

    def panel(self, rect):
        self.box(rect.translated(0, 3), "#7624142c", None, 11)
        self.box(rect, INK, "#56354a", 11)
        self.box(rect.adjusted(3, 3, -3, -3), INK, "#bc875f", 8)
        self.buttons["_card"] = rect

    def button(self, rect, key, label, primary=False):
        over = key == self.hover
        bg = ("#ffced4" if over else PINK) if primary else ("#68405a" if over else PLUM)
        self.box(rect, bg, GOLD if over else None, 5)
        self.text(rect, label, 13, INK if primary else CREAM, True)
        self.buttons[key] = rect

    def menu(self, rect, assets, return_to_sit, page, buzz):
        self.panel(rect)
        x, y = rect.x(), rect.y()
        self.spark(x+19, y+20, 6)
        self.text(QRectF(x+30, y+6, 42, 28), "酒单", 15, CREAM, True, LEFT)
        accent = ("#93e2d0", GOLD, PINK)[buzz.level]
        meter = QRectF(x+74, y+9, 96, 22)
        self.box(meter, PLUM, radius=6)
        self.text(meter, f"微醺 {buzz.value}/{buzz.MAX} · {'低中高'[buzz.level]}", 12, accent, True)
        reset = QRectF(x+175, y+8, 43, 24)
        if buzz.value:
            self.button(reset, "reset_buzz", "重置")
        else:
            self.text(reset, "重置", 12, "#b693a5")
        cancel = QRectF(x+224, y+8, 28, 26)
        self.buttons["cancel"] = cancel
        self.text(cancel, "×", 19, GOLD if self.hover == "cancel" else MUTED)
        for i, (tag, label) in enumerate(PAGES.items()):
            tab = QRectF(x+11+i*82, y+35, 78, 25)
            key = "page:" + tag
            self.buttons[key] = tab
            if tag == page:
                self.box(tab, GOLD, radius=5)
            elif key == self.hover:
                self.box(tab, "#68405a", radius=5)
            self.text(tab, label, 13, INK if tag == page else CREAM, True)
        items = MENU[page]
        pitch = 168 / len(items)
        for i, item in enumerate(items):
            key, tint, detail = item.key, item.tint, item.detail
            row = QRectF(x+11, y+65+pitch*i, 242, pitch-3)
            self.buttons[key] = row
            over = key == self.hover
            self.box(row, "#62334c" if over else "#3c273f", tint if over else None, 5)
            self.p.drawImage(QRectF(x+15, row.center().y()-16, 32, 32), assets.bottle(item.bottle))
            if key == "soda" and return_to_sit:
                detail = "回到陪坐"
            cy = row.center().y()
            self.text(QRectF(x+52, cy-19, 129, 20), item.name, 14, tint, True, LEFT)
            self.text(QRectF(x+52, cy, 131, 18), detail, 12, CREAM, False, LEFT)
            strength = QRectF(x+190, cy-11, 36, 22)
            self.box(strength, "#301f35", radius=6)
            self.text(strength, item.strength, 14, tint, True)
            self.p.setPen(QPen(QColor(tint if over else "#ad8292"), 1.4))
            self.p.drawPolyline(QPolygonF([QPointF(x+239+dx, row.center().y()+dy)
                                          for dx, dy in ((0,-4), (4,0), (0,4))]))

    def die(self, x, y, points, tint):
        self.box(QRectF(x-15, y-15, 30, 30), CREAM, tint, 6)
        dots = []
        if points % 2:
            dots.append((0, 0))
        if points >= 2:
            dots.extend(((-1, 1), (1, -1)))
        if points >= 4:
            dots.extend(((-1, -1), (1, 1)))
        if points == 6:
            dots.extend(((-1, 0), (1, 0)))
        self.p.setPen(Qt.PenStyle.NoPen)
        self.p.setBrush(QColor(WINE))
        for dx, dy in dots:
            self.p.drawEllipse(QPointF(x+8*dx, y+8*dy), 2.5, 2.5)

    def serving_line(self, line):
        # Some Windows emoji fonts predate U+1FA77. Draw it in the bar's
        # palette at the same scale as the text, without depending on a font.
        rect = QRectF(-99, -236, 178, 29)
        before, heart, after = line.partition("🩷")
        if not heart and QFontMetricsF(face(13, False)).horizontalAdvance(line) > rect.width():
            # Break the waking reply between clauses, clear of the replay button.
            self.text(QRectF(-99, -238, 178, 36), line.replace("，", "，\n", 1),
                      13, CREAM, False, LEFT | Qt.TextWordWrap)
            return
        self.text(rect, before, 13, CREAM, False, LEFT)
        if not heart:
            return
        left = rect.left() + self.p.fontMetrics().horizontalAdvance(before)
        self.p.save()
        self.p.translate(left, rect.center().y() - 6)
        path = QPainterPath(QPointF(6.5, 12))
        path.cubicTo(-6, 4, 3, -4, 6.5, 2.5)
        path.cubicTo(10, -4, 19, 4, 6.5, 12)
        self.p.fillPath(path, QColor(PINK))
        self.p.restore()
        rect.setLeft(left + 13)
        self.text(rect, after, 13, CREAM, False, LEFT)

    def serving(self, drink, assets, indicator, buzz):
        if drink.key == "coin":
            self.coin_dialog(drink, indicator, buzz)
            return
        self.panel(QRectF(-158, -269, 316, 74))
        item = DRINKS[drink.key]
        step = drink.step
        self.text(QRectF(-99, -259, 106, 22), item.name, 14, item.tint, True, LEFT)
        self.text(QRectF(6, -259, 68, 22), f"微醺 {buzz.value}/{buzz.MAX}", 12, MUTED, False, RIGHT)
        line = step.text
        if step.cue in ("die", "roll") and indicator:
            self.die(-126, -232, indicator, item.tint)
        elif step.cue in ("inhale", "exhale"):
            seconds, radius = indicator
            self.spark(-126, -232, radius, item.tint)
            line = f"{line}   {seconds}"
        elif step.cue == "countdown" and indicator <= 3:
            self.box(QRectF(-144, -250, 36, 36), item.tint, radius=18)
            self.text(QRectF(-144, -250, 36, 36), str(indicator), 22, INK, True)
            line = "看这里，笑一个！"
        else:
            self.p.drawImage(QRectF(-146, -252, 40, 40), assets.bottle(item.bottle))
        self.serving_line(line)
        self.button(QRectF(84, -259, 61, 24), "cancel", "收杯")
        action = QRectF(84, -231, 61, 26)
        if step.cue in ("ready", "flying"):
            self.button(action, "grab", "接住", step.cue == "flying")
        elif step.cue == "asleep":
            self.button(action, "wake", "叫醒", True)
        elif drink.result:
            self.button(action, "again", "再来", True)
        if step.cue == "pose":
            for x in (-1, 1):
                for y in (-1, 1):
                    corner = QPointF(x*157, -104+y*80)
                    self.p.setPen(QPen(QColor(GOLD), 2.5))
                    self.p.drawPolyline(QPolygonF([corner-QPointF(x*16, 0), corner,
                                                  corner-QPointF(0, y*16)]))
            self.spark(108, -162, 10)
            self.spark(-116, -149, 7)

    def coin_face(self, x, y, side):
        """The star and rabbit are the same on the choice and the reveal."""
        self.p.save()
        self.p.translate(x, y)
        self.box(QRectF(-13, -11, 26, 26), "#a55337", radius=13)
        self.box(QRectF(-13, -13, 26, 26), "#ffdd90", radius=13)
        self.box(QRectF(-10, -10, 20, 20), GOLD, "#ca793f", 10)
        if side == "heads":
            self.spark(0, 0, 8, WINE)
        else:
            self.p.setPen(Qt.NoPen)
            self.p.setBrush(QColor(WINE))
            for sign in (-1, 1):
                self.p.drawEllipse(QRectF(sign*2.6-1.6, -7.5, 3.2, 8))
            self.p.drawEllipse(QRectF(-5.5, -2.5, 11, 9))
            self.p.setBrush(QColor(CREAM))
            for sign in (-1, 1):
                self.p.drawEllipse(QPointF(sign*2.3, 1.5), .9, .9)
        self.p.restore()

    def coin_dialog(self, drink, seconds, buzz):
        self.panel(QRectF(-158, -310, 316, 115))
        self.spark(-137, -287, 6)
        self.text(QRectF(-122, -299, 84, 24), DRINKS["coin"].name, 14, GOLD, True, LEFT)
        self.text(QRectF(-32, -299, 102, 24), f"微醺 {buzz.value}/{buzz.MAX}", 12, MUTED, False, RIGHT)
        self.button(QRectF(84, -299, 61, 24), "cancel", "收杯")
        step = drink.step
        if step.cue == "guess":
            self.text(QRectF(-144, -274, 210, 25), step.text, 15, CREAM, True, LEFT)
            self.text(QRectF(70, -274, 74, 25), f"{seconds} 秒", 12, MUTED, False, RIGHT)
            for x, (key, label) in zip((-144, 6), COIN_SIDES.items()):
                rect = QRectF(x, -245, 138, 37)
                over = self.hover == key
                self.box(rect, "#714254" if over else PLUM, GOLD if over else "#875568", 7)
                self.coin_face(x+41, rect.center().y()-1, key)
                self.text(rect.translated(18, 0), label, 15, CREAM, True)
                self.buttons[key] = rect
            return

        # While the hands cover the coin only the player's choice is visible.
        self.coin_face(-130, -254, drink.guess)
        self.text(QRectF(-109, -269, 72, 30), f"你猜{COIN_SIDES[drink.guess]}", 13, CREAM, True, LEFT)
        if step.cue == "toss":
            self.text(QRectF(-21, -269, 166, 30), "抛币中……", 13, MUTED, False, LEFT)
        else:
            self.coin_face(-14, -254, drink.side)
            self.text(QRectF(7, -269, 72, 30), f"开出{COIN_SIDES[drink.side]}", 13, GOLD, True, LEFT)
            badge = QRectF(84, -266, 61, 24)
            self.box(badge, "#93e2d0" if drink.won else GOLD, radius=6)
            self.text(badge, "猜对了" if drink.won else "猜错了", 13, INK, True)
        self.text(QRectF(-144, -234, 221, 28), step.text, 13, CREAM, False, LEFT)
        if drink.result:
            self.button(QRectF(84, -231, 61, 26), "again", "再来", True)

    def line(self, title, width=272, tint=CREAM, *, center=None):
        rect = QRectF(-width/2, -234, width, 39)
        if center is not None:
            rect.moveCenter(center)
        self.panel(rect)
        self.spark(rect.left()+17, rect.center().y(), 5)
        self.spark(rect.right()-17, rect.center().y(), 5)
        self.text(rect, title, 13, tint, True)

    def game(self, game, now, message):
        phase = game.phase
        if phase == "cheers" and game.show_glasses(now):
            self.line(message, 176, GOLD)
            return
        if phase in ("cheers", "drink", "result"):
            self.panel(QRectF(-150, -241, 300, 46))
            if phase == "result":
                self.spark(-128, -218)
                self.text(QRectF(-115, -237, 199, 38), message, 13, CREAM, True, LEFT)
            else:
                for cup in game.cups(now):
                    x = -138 + cup.slot * 48
                    rect = QRectF(x, -229, 44, 22)
                    self.box(rect, {"你": "#a7eee0", "她": PINK}.get(cup.owner, CREAM), radius=5)
                    self.text(rect, f"{cup.owner} {cup.value}".strip(), 13, INK, True)
                if phase == "drink":
                    self.text(QRectF(4, -237, 79, 19), "你赢了" if game.won else "她赢了", 13, GOLD, True)
                    self.text(QRectF(4, -218, 79, 17), f"她喝下 {game.pour.strength}", 11, MUTED)
                else:
                    self.text(QRectF(10, -237, 69, 38), "你赢了" if game.won else "她赢了", 14, GOLD, True)
            if phase == "cheers":
                self.spark(111, -218, 9)
            else:
                self.button(QRectF(86, -231, 52, 26), "collect", "收杯")
            return
        self.panel(QRectF(-134, -241, 268, 46))
        self.spark(-116, -218)
        title = {"show": "记住点数，小的赢", "shuffle": message,
                 "choose": f"选一杯   {ceil(game.remaining(now)):02d} 秒"}[phase]
        self.text(QRectF(-102, -237, 145, 38), title, 14, CREAM, True, LEFT)
        self.button(QRectF(42, -231, 81, 26), "cancel", "取消这局")

    def sitting(self, behavior, now):
        if behavior.timer == "done":
            rect = QRectF(78, -172, 40, 40)
            self.buttons["star"] = rect
            self.box(rect, PLUM if self.hover == "star" else INK, GOLD, 20)
            self.spark(98, -152, 14)
            self.spark(108, -162, 4, CREAM)
            return
        left = ceil(behavior.remaining(now))
        self.panel(QRectF(-129, -241, 258, 46))
        self.spark(-110, -218, 6, "#a6e5ff")
        paused = behavior.timer == "paused"
        self.text(QRectF(-100, -237, 48, 38), "已暂停" if paused else "陪坐", 12, MUTED)
        self.text(QRectF(-51, -237, 58, 38), f"{left//60:02d}:{left%60:02d}", 17, CREAM, True, mono=True)
        self.button(QRectF(16, -231, 48, 26), "resume" if paused else "pause", "继续" if paused else "暂停")
        self.button(QRectF(70, -231, 48, 26), "end", "结束")

    def question(self, title, positive, negative, key="confirm"):
        if key == "rose":
            self.panel(QRectF(-139, -302, 278, 107))
            self.text(QRectF(-125, -295, 250, 24), "陪坐结束 · 碰一杯？", 12, GOLD, True)
            self.text(QRectF(-125, -273, 250, 33), title, 15, CREAM, True)
        else:
            self.panel(QRectF(-119, -276, 238, 81))
            self.text(QRectF(-106, -270, 212, 33), title, 15, CREAM, True)
        self.button(QRectF(-105, -235, 101, 28), "cancel", negative)
        self.button(QRectF(4, -235, 101, 28), key, positive, True)

    def stamps(self):
        self.panel(QRectF(-128, -277, 256, 82))
        self.text(QRectF(-112, -272, 224, 33), "给今天盖个章吧", 15, CREAM, True)
        for i, stamp in enumerate(STAMPS):
            self.button(QRectF(-114 + i*78, -236, 72, 29), stamp, stamp)

    def seal(self, stamp, ink, *, small=False):
        # Split four characters into a square seal without changing the stamp key.
        if len(stamp) == 4:
            size, offset = (11, 6) if small else (15, 9)
            for y, pair in ((-offset, stamp[:2]), (offset, stamp[2:])):
                self.text(QRectF(-20, y-12, 40, 24), pair, size, ink, True)
        else:
            self.text(QRectF(-20, -9, 40, 18) if small else QRectF(-25, -15, 50, 30),
                      stamp, 11 if small else 14, ink, True)
            self.spark(0, -11.5 if small else -16, 3.5 if small else 4, ink)
            self.spark(0, 11.5 if small else 16, 3 if small else 4, ink)

    def closing(self, b, remember):
        self.panel(QRectF(-128, -322, 256, 127))
        self.p.save()
        self.p.translate(-80, -278)
        self.p.rotate(-9)
        self.box(QRectF(-31, -31, 62, 62), "#ffebcc", GOLD, 31)
        self.box(QRectF(-27, -27, 54, 54), "#ffebcc", WINE, 27)
        self.seal(b.stamp, WINE)
        self.p.restore()
        self.text(QRectF(-34, -304, 147, 26), b.message, 15, CREAM, True, LEFT)
        hint = b.closing_hint if remember else "这次不保存杯垫。"
        self.text(QRectF(-34, -275, 147, 22), hint, 13, MUTED, False, LEFT)
        self.button(QRectF(-113, -237, 109, 29), "cancel", "再坐会儿")
        self.button(QRectF(4, -237, 109, 29), "confirm", "确认打烊", True)

    def overlay(self, b, now, order_rect, assets, remember, hint, indicator=None):
        if b.mode == "order":
            self.menu(order_rect, assets, b.return_to_sit, b.page, b.buzz)
        elif b.mode == "drink":
            self.serving(b.drink, assets, indicator, b.buzz)
        elif b.mode == "game":
            self.game(b.game, now, b.message)
        elif b.mode == "sit":
            self.sitting(b, now)
        elif b.mode == "confirm_game":
            self.question("先结束陪坐？", "结束并开局", "继续陪坐")
        elif b.mode == "offer":
            self.question(b.message, "好呀", "再坐会儿", "rose")
        elif b.mode == "stamp":
            self.stamps()
        elif b.mode == "close":
            self.closing(b, remember)
        elif b.message:
            # Keep long replies between the two stars inside the 352 px desk.
            advance = QFontMetricsF(face(13, True)).horizontalAdvance(b.message)
            self.line(b.message, min(344, max(296, ceil(advance) + 52)))
        elif hint:
            self.line(hint, max(116, 56 + len(hint) * 13), GOLD)
