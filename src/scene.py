"""Layered Qt windows. A single transform drives painting and hit tests."""

import ctypes
import sys
from math import ceil
from time import monotonic

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QTransform
from PySide6.QtWidgets import QApplication, QWidget

from .animations import CLIP_MS, EDGE_POSES, Idle, is_loop_pose
from .cards import Cards, CREAM, GOLD, INK, PINK
from .layout import ACTOR, PEEK, SMOKE, TABLE, Layout, glass, opaque, oriented_smoke
from .table import Tabletop

FLAGS = (Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
         | Qt.NoDropShadowWindowHint)
CLICK_DISTANCE_SQUARED = 6 ** 2
HINTS = {"head": "摸摸头 · 双戳换动作", "bell": "点单", "cup": "猜一杯 · 点数小的赢",
         "table": "右键打开设置", "recall": "叫她回来", "codex:open": "查看模型、思考模式和额度"}


class Floating(QWidget):
    clicked = Signal(str)
    context = Signal(object)
    hide_requested = Signal()

    def __init__(self, assets, clock=monotonic):
        super().__init__(None, FLAGS)
        self.clock = clock
        self.assets = assets
        self.setWindowTitle("万魔殿")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.space = Layout(QPointF(), 1, QRectF())
        self.hover = ""
        self.caption = ""
        self.hovered_at = 0.0
        self.pressed = None
        self.last_paint = None
        self.passthrough = False

    def set_passthrough(self, value):
        if self.passthrough == value:
            return
        self.passthrough = value
        self.setWindowFlag(Qt.WindowTransparentForInput, value)
        self._hover("")
        self.last_paint = None

    def nativeEvent(self, kind, msg):
        # WM_MOUSEACTIVATE -> MA_NOACTIVATE. A user-opened menu or game opts
        # into keyboard focus explicitly, so Esc needs no global key hook.
        if sys.platform == "win32" and kind == b"windows_generic_MSG":
            from ctypes.wintypes import MSG
            if MSG.from_address(int(msg)).message == 0x21:
                return True, 3
        return super().nativeEvent(kind, msg)

    def display(self, space, bounds, signature):
        geometry = space.bounds(bounds)
        if self.geometry() != geometry:
            self.setGeometry(geometry)
        changed = self.space != space or self.last_paint != signature
        self.space = space
        self.last_paint = signature
        if not self.isVisible():
            self.show()
            changed = True
        if changed:
            self.update()

    def hideEvent(self, event):
        self.pressed = None
        self._hover("")
        super().hideEvent(event)

    def closeEvent(self, event):
        # Alt+F4 should leave the tray available, just like manual hiding.
        self.hide_requested.emit()
        event.accept()

    def paintEvent(self, event):
        if self.last_paint is None:
            return
        with QPainter(self) as painter:
            painter.translate(self.space.anchor - QPointF(self.pos()))
            painter.scale(self.space.scale, self.space.scale)
            self.draw(painter)

    def _hover(self, target):
        if self.hover == target:
            return
        self.hover = target
        self.hovered_at = self.clock()
        self.setCursor(Qt.PointingHandCursor if target and target not in ("_card", "table")
                       else Qt.ArrowCursor)
        self.update()

    def leaveEvent(self, event):
        self._hover("")
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if self.passthrough:
            return
        p = event.globalPosition()
        target = self.hit(self.space.inverse(p))
        if event.button() == Qt.RightButton:
            self.pressed = None
            self.context.emit(p.toPoint())
        elif event.button() == Qt.LeftButton and target:
            self.pressed = (target, p, self.clock())

    def mouseMoveEvent(self, event):
        pos = event.globalPosition()
        if self.pressed and distance_squared(pos, self.pressed[1]) > CLICK_DISTANCE_SQUARED:
            self.pressed = None
        self._hover(self.hit(self.space.inverse(pos)))

    def mouseReleaseEvent(self, event):
        pressed, self.pressed = self.pressed, None
        if event.button() != Qt.LeftButton or self.passthrough or not pressed:
            return
        target, start, pressed_at = pressed
        pos = event.globalPosition()
        if (distance_squared(pos, start) <= CLICK_DISTANCE_SQUARED
                and target == self.hit(self.space.inverse(pos))):
            self.confirm_click(target, pressed_at)

    def confirm_click(self, target, pressed_at):
        self.clicked.emit(target)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and not event.isAutoRepeat():
            self.clicked.emit("cancel")
        else:
            super().keyPressEvent(event)


def distance_squared(a, b):
    return (a.x() - b.x()) ** 2 + (a.y() - b.y()) ** 2


class EdgeHand(Floating):
    """Alternate the wave and cup toss with the sleeve pinned to the chosen edge."""

    # At 60% actor scale the wave reaches 54 units sideways. The airborne
    # glass in C06 needs 99 units inward, well beyond the waving fingers.
    BOUNDS = {
        "Standby_C05": QRectF(-56, -68, 112, 68),
        "Standby_C06": QRectF(-17, -101, 34, 101),
    }
    ANGLES = {"bottom": 0, "top": 180, "left": 90, "right": -90}

    def __init__(self, assets):
        super().__init__(assets)
        self.actor = None
        self.side = None
        self.clip = None

    def present(self, work, side, scale, elapsed):
        if side != self.side:
            self.pressed = None
        segment, offset = divmod(max(0, elapsed) + 1e-9, Idle.SECONDS)
        # A press must be releasable even if a two-minute change is due.
        clip = self.clip if self.pressed else EDGE_POSES[int(segment) % len(EDGE_POSES)]
        if side != self.side or clip != self.clip:
            self.side = side
            self.clip = clip
            self.rotation = QTransform().rotate(self.ANGLES[side])
            self.unrotate = self.rotation.inverted()[0]
            self.bounds = self.rotation.mapRect(self.BOUNDS[clip])
        area = QRectF(work)
        anchor = area.center()
        if side in ("left", "right"):
            anchor.setX(area.left() if side == "left" else area.right())
        else:
            anchor.setY(area.top() if side == "top" else area.bottom())

        if not self.pressed or self.actor is None:
            frame = self.assets.frame(clip, offset, loop=True)
            if frame is not self.actor:
                self.actor = frame
                # The original GIF shifts the cut end of the sleeve between
                # poses. Pin the middle of the opaque bottom row, not the canvas.
                row = frame.height() - 1
                xs = [x for x in range(frame.width()) if frame.pixel(x, row) >> 24]
                center = (xs[0] + xs[-1] + 1) / 2 if xs else frame.width() / 2
                self.canvas = QRectF(-192 * center / frame.width(), -108, 192, 108)
        bounds = self.bounds
        if self.caption:
            # Move the caption inside the work area but keep the text upright.
            horizontal = side in ("left", "right")
            depth = (bounds.width() + 112) if horizontal else (bounds.height() + 28)
            self.caption_center = self.rotation.map(QPointF(0, -depth))
            label = QRectF(-106, -22, 212, 46).translated(self.caption_center)
            bounds = bounds.united(label)
        self.display(Layout(anchor, scale, QRectF()), bounds, (side, self.actor.cacheKey(), self.caption))

    def hit(self, pt):
        if self.actor is not None and opaque(self.actor, self.canvas, self.unrotate.map(pt)):
            return "restore"
        return ""

    def draw(self, p):
        if self.caption:
            Cards(p, "", {}).line(self.caption, 208, center=self.caption_center)
        p.setWorldTransform(self.rotation, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(self.canvas, self.actor)


class Desk(Floating):
    grab_clicked = Signal(float)

    def __init__(self, assets, behavior, settings, clock=monotonic):
        super().__init__(assets, clock)
        self.b = behavior
        self.settings = settings
        self.tabletop = Tabletop(assets)
        self.buttons = {}
        self.actor = None
        self.actor_rect = ACTOR
        self.cups = ()
        self.phase = "home"
        self.hint = ""
        self.codex = None

    def confirm_click(self, target, pressed_at):
        # Commit only a valid click, but score the reaction at button-down.
        if target == "grab":
            self.grab_clicked.emit(pressed_at)
        else:
            super().confirm_click(target, pressed_at)

    def changeEvent(self, event):
        if (event.type() == QEvent.ActivationChange and not self.isActiveWindow()
                and self.b.mode == "order" and not QApplication.activePopupWidget()):
            self.clicked.emit("cancel")
        super().changeEvent(event)

    def present(self, space, now, phase="home", elapsed=0.0, *, codex=None, wall=0):
        self.phase, self.now = phase, now
        b = self.b
        self.codex = codex
        card = codex.prepare(now, wall, perform=phase == "home" and not self.caption,
                             reduced=self.settings.reduced) if codex else None
        table_state = self.tabletop.update(b, now, self.settings.reduced, elapsed if phase == "closing" else None)
        self.indicator = b.drink.indicator(now, self.settings.reduced) if b.drink else None
        self.opacity = 1.0
        previous, previous_rect = self.actor, self.actor_rect
        self.actor = None
        self.actor_rect = ACTOR
        if phase == "bow":
            self.actor = self.assets.frame("Bow", elapsed)
        elif (phase == "home" and previous is not None and
              ((b.mode == "pet" and now - b.clip_started <= b.DOUBLE_TAP)
               or (self.pressed and self.pressed[0] == "head" and b.mode in ("idle", "sit")))):
            # Keep even the small C poses under the pointer for the second tap.
            self.actor = previous
            self.actor_rect = previous_rect
        elif phase in ("home", "leaving", "closing"):
            dt = now - b.clip_started
            clip = b.clip
            loop = b.loop
            if codex and codex.clip:
                clip, dt = codex.clip, now - codex.since
                loop = is_loop_pose(clip)
            if clip == "Standby_C01":
                # Peek beside the glass instead of hiding her eyes behind it.
                self.actor_rect = ACTOR.translated(43, 0)
            if b.game and b.game.phase == "shuffle":
                # Match both gestures to the same two 375 ms exchanges.
                dt *= CLIP_MS[clip] / (2000 * b.game.SWAP)
            if self.settings.reduced:
                # Some pratfalls end on a transparent frame.
                dt = 0 if loop else CLIP_MS[clip] * .0006
                if codex and codex.carrying_cup:
                    dt = 0.25 if clip.startswith("Drink_") else min(.9, CLIP_MS[clip] / 1000)
                elif b.drink and clip == "Drink_C2":
                    # Avoid the silhouette mid-sip and keep both hands in the final pose.
                    dt = CLIP_MS[clip] / 1000 if b.drink.step.cue == "pose" else .25
                elif clip == "Standby_C07":
                    dt = .05
            self.actor = self.assets.frame(clip, dt, loop)
            if phase == "leaving":
                self.opacity = max(0, 1 - elapsed / .2)
        # After the reveal, the scores move to the header. Keep the low poses
        # and the hands in the C takes visible above the tabletop.
        self.cups = ()
        if b.game and b.game.show_glasses(now):
            self.cups = b.game.cups(now)
        self.hint = ""
        if .45 <= now - self.hovered_at < 3 and b.mode in ("idle", "sit") and phase in ("home", "away"):
            self.hint = HINTS.get(self.hover, "")
        if self.passthrough:
            self.hint = ""
        bounds = QRectF(-176, -247, 352, 247)
        if codex and codex.alert:
            bounds.setTop(-287)
        if b.mode == "order" or (codex and codex.opened):
            bounds = bounds.united(space.order.adjusted(-2, -2, 2, 5))
        if b.drink:
            bounds = QRectF(-176, -273, 352, 273)
        if b.mode in ("close", "confirm_game", "offer", "stamp") or (b.drink and b.drink.key == "coin"):
            bounds = QRectF(-176, -326, 352, 326)
        signature = (b.mode, b.clip, self.actor.cacheKey() if self.actor else None, self.actor_rect, self.opacity,
                     phase, self.hint, self.caption, self.cups, b.message, b.timer, ceil(b.remaining(now)),
                     b.game.phase if b.game else None, ceil(b.game.remaining(now)) if b.game else None,
                     b.page, b.buzz.value, b.drink.step if b.drink else None,
                     self.indicator, self.settings.remember, table_state, card)
        self.display(space, bounds, signature)

    def hit(self, pt):
        if self.phase == "closing":
            return ""
        for name, rect in reversed(self.buttons.items()):
            if rect.contains(pt):
                return name
        if self.tabletop.hit(pt):
            # The hourglass stays reachable even when only a head peeks above the bar.
            if (self.phase == "home" and self.b.mode in ("idle", "sit", "reply")
                    and QRectF(-118, -62, 32, 44).contains(pt)):
                return "bell"
            return "cancel" if self.b.mode == "order" else "table"
        if self.phase == "away":
            return "recall" if opaque(self.assets.cup, glass(), pt) else ""
        if self.phase != "home":
            return ""
        if self.b.drink:
            if self.actor is not None and opaque(self.actor, self.actor_rect, pt):
                if self.b.drink.step.cue == "asleep":
                    return "wake"
                if self.b.drink.result and is_loop_pose(self.b.clip):
                    return "head"
            return ""
        if self.b.game:
            if self.b.game.phase == "choose":
                for cup in self.cups:
                    if opaque(self.assets.cup, glass(cup.x, cup.y), pt):
                        return f"pick{cup.slot}"
            return ""
        if self.b.mode == "order":
            return "cancel"
        if self.b.mode == "pet" and self.now - self.b.clip_started <= self.b.DOUBLE_TAP:
            return "head" if self.actor is not None and opaque(self.actor, self.actor_rect, pt) else ""
        if self.b.mode not in ("idle", "sit", "reply"):
            return ""
        if not (self.codex and self.codex.carrying_cup) and opaque(self.assets.cup, glass(), pt):
            return "cup"
        if self.actor is not None and opaque(self.actor, self.actor_rect, pt):
            clip = self.codex.clip if self.codex and self.codex.clip else self.b.clip
            head_only = clip in ("Standby_C01", "Standby_C07")
            return "head" if head_only or pt.y() < -105 else "bell"
        return ""

    def draw(self, p):
        if self.actor is not None:
            p.setOpacity(self.opacity)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(self.actor_rect, self.actor)
            p.setOpacity(1)
        self.buttons = {}
        ui = Cards(p, self.hover, self.buttons)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        self.tabletop.draw_props(p)
        if self.codex:
            self.codex.draw_props(ui, self.space.order)
        if self.cups:
            for cup in sorted(self.cups, key=lambda c: c.y):
                p.drawImage(glass(cup.x, cup.y), self.assets.cup)
                if self.b.game and self.b.game.phase == "shuffle":
                    # On a long swap three cups can line up vertically. Keep
                    # question marks inside the glass until the cups land.
                    badge = QRectF(cup.x - 9, cup.y - 30, 18, 18)
                    ui.box(badge, CREAM, INK, 9)
                    ui.text(badge, "?", 13, INK, True)
                    continue
                selected = self.hover == f"pick{cup.slot}" and self.b.game and self.b.game.phase == "choose"
                if selected:
                    ui.spark(cup.x+19, cup.y-36, 5)
                width = 43 if cup.owner else 28
                rect = QRectF(cup.x - width/2, cup.y-62, width, 20)
                color = {"你": "#a7eee0", "她": PINK}.get(cup.owner, GOLD if selected else CREAM)
                ui.box(rect, color, INK, 5)
                label = f"{cup.owner} {cup.label}" if cup.owner else cup.label
                ui.text(rect, label, 13, INK, True)
        elif self.b.drink and self.b.drink.step.cue == "flying":
            # Throw the real tabletop glass. The two sleeve GIFs belong to the screen edge.
            t = self.indicator
            x, y = -36 - 57*t, -128 + 110*t - 235*t*(1-t)
            p.save()
            p.translate(x, y-20)
            p.rotate(0 if self.settings.reduced else 360*t)
            p.drawImage(glass(0, 20), self.assets.cup)
            p.restore()
        elif not self.b.game and not self.b.drink and not (self.codex and self.codex.carrying_cup):
            p.drawImage(glass(), self.assets.cup)
            if self.hover in ("cup", "recall"):
                ui.spark(20, -54, 6)
        p.drawImage(TABLE, self.tabletop.counter)
        if self.hover == "bell" and self.b.mode in ("idle", "sit", "reply"):
            ui.spark(-89, -60, 5)
        if self.codex:
            self.codex.draw(ui, self.space.order)
            if self.caption and not self.codex.opened:
                ui.line(self.caption, 240)
            elif self.hint and not self.codex.opened and not (self.codex.line or self.codex.alert):
                ui.line(self.hint, 252, GOLD)
        elif self.caption:
            ui.line(self.caption, 240)
        elif self.phase in ("home", "away"):
            ui.overlay(self.b, self.now, self.space.order, self.assets, self.settings.remember,
                       self.hint, self.indicator)


class DropGuide(Floating):
    """A small, input-transparent marker on the actual destination ledge."""

    def __init__(self, assets):
        super().__init__(assets)
        self.setWindowFlag(Qt.WindowTransparentForInput)
        self.setWindowFlag(Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def hit(self, pt):
        return ""

    def present(self, point, angle, scale, *, home=False):
        self.angle, self.home = angle, home
        bounds = QTransform().rotate(angle).mapRect(QRectF(-68, -30, 136, 30))
        self.display(Layout(point, scale, QRectF()), bounds, (angle, home))

    def draw(self, p):
        p.rotate(self.angle)
        ui = Cards(p, "", {})
        if self.home:
            label = QRectF(-25, -26, 50, 22)
            ui.box(label, INK, GOLD, 8)
            ui.text(label, "回桌", 13, PINK, True)
            return
        ui.box(QRectF(-55, -6, 110, 6), INK, GOLD, 3)
        ui.box(QRectF(-43, -4, 86, 2), PINK, radius=1)
        for x in (-60, 60):
            ui.spark(x, -8, 8, INK)
            ui.spark(x, -8, 6, GOLD)
        ui.spark(0, -10, 6, PINK)


class Walker(Floating):
    dragged = Signal()
    dropped = Signal(QPointF, QPointF)

    def __init__(self, assets):
        super().__init__(assets)
        self.actor = self.puff = None
        self.pose = None
        self.guide = DropGuide(assets)
        self.drag_position = None

    @property
    def dragging(self):
        return self.drag_position is not None

    def cancel_press(self):
        self.pressed = self.drag_position = None
        self.guide.hide()
        self._hover("")

    def hideEvent(self, event):
        self.cancel_press()
        super().hideEvent(event)

    def event(self, event):
        if event.type() == QEvent.UngrabMouse and self.pressed:
            self.cancel_press()
        return super().event(event)

    def _hover(self, target):
        if not self.dragging:
            super()._hover(target)
            self.setCursor(Qt.OpenHandCursor if target else Qt.ArrowCursor)

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton and self.pressed:
            self.cancel_press()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not self.pressed:
            return super().mouseMoveEvent(event)
        if not event.buttons() & Qt.LeftButton:
            self.cancel_press()
            return
        pos = event.globalPosition()
        if self.dragging or distance_squared(pos, self.pressed[1]) > CLICK_DISTANCE_SQUARED:
            # Qt keeps delivering moves outside the original widget during a
            # button press. Local coordinates would drift as the window moves.
            self.drag_position = pos
            self.setCursor(Qt.ClosedHandCursor)
            self.dragged.emit()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        if self.pressed and not self.passthrough:
            start, pos = self.pressed[1], event.globalPosition()
            # A fast drag may arrive as just press and release. Conversely,
            # returning to the start during a drag must never trigger recall.
            if self.dragging or distance_squared(pos, start) > CLICK_DISTANCE_SQUARED:
                self.cancel_press()
                self.dropped.emit(start, pos)
                return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.pressed:
            self.cancel_press()
            return
        super().keyPressEvent(event)

    def present(self, point, scale, pose):
        self.puff = None
        if not self.pressed or self.actor is None:
            self.pose = pose
            self.actor = self.assets.frame("Standby_C01", pose.sample)
        self._display_pose(point, scale)

    def present_smoke(self, point, scale, elapsed):
        # Keep the exact visible pose, including direction and dip, until frame 3.
        frame = min(11, int((elapsed + 1e-9) / .04))
        if frame >= 3:
            self.actor = None
        self.puff = self.assets.smoke(frame)
        self._display_pose(point, scale)

    def _display_pose(self, point, scale):
        space = Layout(point, scale, QRectF())
        # The window may be stationary when the cursor is nearby. Include
        # subpixel animation and flips in the invalidation key as well.
        signature = (self.pose, self.dragging, self.actor.cacheKey() if self.actor else None,
                     self.puff.cacheKey() if self.puff else None)
        self.display(space, oriented_smoke(self.pose.angle), signature)

    def hit(self, pt):
        if self.puff is not None or self.actor is None:
            return ""
        pt = QTransform().rotate(-self.pose.angle).map(pt)
        if pt.y() >= 0:
            return ""
        x = -pt.x() if self.pose.facing_right else pt.x()
        local = QPointF(x, pt.y() - self.pose.dip)
        return "recall" if opaque(self.actor, PEEK, local) else ""

    def draw(self, p):
        # Rotate around the cut line so the dip, clip and puff share one edge.
        p.rotate(self.pose.angle)
        if self.actor is not None:
            p.save()
            p.setClipRect(SMOKE)
            p.translate(0, self.pose.dip)
            if self.pose.facing_right:
                p.scale(-1, 1)
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(PEEK, self.actor)
            p.restore()
            if self.puff is None and (self.dragging or self.pose.airborne):
                # The native peek ends on a straight cut. Give it a visible
                # support while the window frame is no longer underneath it.
                p.save()
                p.setOpacity(1. if self.dragging else min(1., self.pose.airborne * 3))
                ui = Cards(p, "", {})
                ui.box(QRectF(-62, -5, 124, 5), INK, GOLD, 2.5)
                ui.box(QRectF(-46, -3, 92, 2), PINK, radius=1)
                for sign in (-1, 1):
                    ui.spark(sign * 63, -8, 6)
                    ui.spark(sign * 68, -20, 3, PINK)
                p.restore()
        if self.puff is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform, False)
            p.drawImage(SMOKE, self.puff)
