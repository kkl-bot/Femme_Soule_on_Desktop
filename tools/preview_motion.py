"""Render the drinks, idle, both endings, patrol and edge hiding without a desktop."""

import os
from pathlib import Path
from random import Random
import sys
from types import SimpleNamespace
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_SCALE_FACTOR"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PIL import Image
from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (QColor, QFontDatabase, QImage, QMouseEvent, QPainter, QPen,
                           QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QApplication

from src.assets import Assets
from src.animations import Idle
from src.behavior import Behavior
from src.cards import Cards, CREAM, GOLD, INK, LEFT, PINK, PLUM
from src.codex_card import CodexCard
from src.codex_feed import Limit, Quota, Status
from src.layout import Layout, ORDER_SIDE
from src.navigation import normal
from src.roam import PEEK_SECONDS, Roamer
from src.scene import Desk, Walker
from src.session import Session
from src.settings import Settings
from src.windows import Window


STEP_MS = 40
OUTPUT = ROOT / "output" / "preview"


def capture(width, height, *windows):
    canvas = QImage(width, height, QImage.Format_RGBX8888)
    canvas.fill(QColor("#f7efe4"))
    with QPainter(canvas) as painter:
        for window in windows:
            if window.isVisible():
                window.render(painter, window.pos())
    return canvas


def idle(assets):
    behavior = Behavior(0, Random(18))
    behavior.buzz.add(13, 0)
    desk = Desk(assets, behavior, Settings(percent=150))
    space = Layout(QPointF(300, 300), 1.5, QRectF())
    try:
        # Show the first 2.4 seconds of six two-minute windows, at original speed.
        for ms in range(0, 6 * 2400, STEP_MS):
            window, offset = divmod(ms, 2400)
            now = Idle.SECONDS * window + offset / 1000
            behavior.tick(now)
            desk.present(space, now)
            yield capture(600, 326, desk)
    finally:
        desk.hide()


def drinks(assets, *, coin_only=False):
    behavior = Behavior(0, Random(9))
    settings = Settings(percent=150 if coin_only else 120)
    desk = Desk(assets, behavior, settings)
    if coin_only:
        view = QRectF(-176, -312, 352, 312)
        # Use the real toss twice. With this seed both land heads, so changing
        # the guess demonstrates both reactions to the very same outcome.
        sequence = (
            ("bell", 0), ("page:luck", 0), ("coin", 1640), ("heads", 5160),
            ("again", 1440), ("tails", 5160), ("cancel", 480),
        )
    else:
        # The side menu and the result above the counter share a fixed camera.
        view = ORDER_SIDE.united(QRectF(-176, -330, 352, 330))
        sequence = (
            ("bell", 1680), ("page:luck", 1400), ("page:special", 1400),
            ("page:luck", 920), ("coin", 1440), ("heads", 4800), ("cancel", 480),
            ("bell", 1080), ("page:special", 1120), ("photo", 5760), ("cancel", 480),
            ("bell", 1480), ("reset_buzz", 1200), ("cancel", 480),
        )
    view = view.adjusted(-14, -14, 14, 14)
    scale = settings.percent / 100
    space = Layout(view.topLeft() * -scale, scale, ORDER_SIDE)
    size = (view.size() * space.scale).toSize()
    # Highlight the next control in the last 400 ms of each shot.
    start = 0
    try:
        for i, (action, duration) in enumerate(sequence):
            if action in ("heads", "tails", "again"):
                if action not in desk.buttons or desk.hit(desk.buttons[action].center()) != action:
                    raise RuntimeError(f"Missing coin control: {action}")
            if coin_only and action in ("again", "cancel"):
                if not behavior.drink.result or behavior.drink.won != (action == "again"):
                    raise RuntimeError("Expected a correct guess followed by a miss")
            if not behavior.action(action, start / 1000):
                raise RuntimeError(f"Rejected preview action {action} at {start} ms")
            next_action = sequence[i + 1][0] if i + 1 < len(sequence) else ""
            for offset in range(0, duration, STEP_MS):
                now = (start + offset) / 1000
                behavior.tick(now)
                desk.hover = next_action if duration - offset <= 400 else ""
                desk.present(space, now)
                yield capture(size.width(), size.height(), desk)
            start += duration
    finally:
        desk.hide()


def tabletop(assets):
    """One visit with a six-second sitting timer, only on this preview instance."""
    now = 0.0
    with (patch.object(Settings, "load", return_value=Settings(percent=150)),
          patch.object(Session, "_check_desktop")):
        session = Session(assets, None, clock=lambda: now, fullscreen=lambda _: False)
        session.space = Layout(QPointF(280, 500), 1.5, ORDER_SIDE)
        session.behavior.SIT_SECONDS = 6
        actions = {
            640: ("bell", "soda"),
            7120: ("star",),
            8360: ("rose",),
            10320: ("吞下痛苦",),
            11920: ("cup",),
            14560: ("cancel",),
            15520: ("bell", "tea"),
            16880: ("confirm",),
        }
        try:
            for ms in range(0, 18560, STEP_MS):
                now = ms / 1000
                session.refresh()
                for key in actions.get(ms, ()):
                    session.action(key)
                yield capture(560, 516, session.desk)
        finally:
            session.stop()


def edge_hide(assets):
    # Give each side one wave and two tosses at native speed. Skip only the
    # long wait between clips by advancing the age of this simulated hide.
    now = 0.0
    screen = QRect(0, 0, 492, 254)
    sides = ("bottom", "left", "top", "right")
    restore_at = 800 + len(sides) * 2600
    with (patch.object(Settings, "load", return_value=Settings(percent=120)),
          patch.object(Session, "_check_desktop")):
        session = Session(assets, None, clock=lambda: now, fullscreen=lambda _: False)
        session.screen = SimpleNamespace(availableGeometry=lambda: screen)
        session.space = Layout(QPointF(246, 236), 1.2, QRectF())
        try:
            for ms in range(0, restore_at + 800, STEP_MS):
                now = ms / 1000
                if ms == 800:
                    session.set_hidden(True)
                if 800 <= ms < restore_at:
                    side, offset = divmod(ms - 800, 2600)
                    session.settings.edge = sides[side]
                    if offset == 0:
                        session.hidden_since = now
                    elif offset == 1000:
                        session.hidden_since = now - 120
                if ms == restore_at:
                    session.action("restore")
                session.refresh()
                yield capture(screen.width(), screen.height(), *session.surfaces)
        finally:
            session.stop()


def play(assets, seed, player_wins):
    behavior = Behavior(0, Random(seed))
    desk = Desk(assets, behavior, Settings(percent=150))
    layout = Layout(QPointF(300, 396), 1.5, QRectF())
    behavior.action("cup", 0)
    seen = {}
    finished = None
    try:
        for ms in range(0, 30000, STEP_MS):
            now = ms / 1000
            behavior.tick(now)
            game = behavior.game
            if game and game.phase == "choose":
                select = min if player_wins else max
                chosen = select(game.cups(now), key=lambda cup: cup.value)
                if now - game.phase_started >= .20:
                    desk.hover = f"pick{chosen.slot}"
                if now - game.phase_started >= .68:
                    behavior.action(desk.hover, now)
                    desk.hover = ""
                    if game.won is not player_wins:
                        raise RuntimeError("Unexpected outcome")
            if game:
                seen[game.phase] = behavior.clip
            elif finished is None:
                finished = ms
            elif ms - finished >= 720:
                if list(seen) != ["show", "shuffle", "choose", "cheers", "drink", "result"]:
                    raise RuntimeError(seen)
                print(" -> ".join(seen.values()))
                return
            desk.present(layout, now)
            yield capture(600, 426, desk)
        raise RuntimeError("Round did not end")
    finally:
        desk.hide()


def trip(assets):
    # Simulate only the external inputs. Session still times the departure,
    # bounce, held pose, smoke and bow; its two real windows paint each frame.
    now = 0.0
    with (patch.object(Settings, "load", return_value=Settings(percent=150)),
          patch("src.roam.visible_windows", return_value=[]),
          patch("src.session.QCursor") as cursor):
        cursor.pos.return_value = QPointF(-500, -500)
        session = Session(assets, None, clock=lambda: now, fullscreen=lambda _: False)
        session.screen = SimpleNamespace(availableGeometry=lambda: QRect(20, 0, 920, 336))
        session.space = Layout(QPointF(666, 312), 1.5, QRectF())
        session.last_screen_check = float("inf")  # Keep the synthetic work area.
        session.roamer = Roamer(Random(1))
        first_direction = turn = None
        phases = []
        try:
            for ms in range(0, 15000, STEP_MS):
                now = ms / 1000
                if ms == 440 and not session.leave("screen"):
                    raise RuntimeError("No path")
                if turn is not None and session.phase == "away":
                    if ms - turn >= 1600:
                        cursor.pos.return_value = session.roamer.point
                    if ms - turn >= 1920:
                        session.recall()
                session.refresh()
                if not phases or phases[-1] != session.phase:
                    phases.append(session.phase)
                if session.phase == "away":
                    right = session.walker.pose.facing_right
                    if first_direction is None:
                        first_direction = right
                    elif right != first_direction and turn is None:
                        turn = ms
                if session.phase == "home" and turn is not None and now - session.since >= .64:
                    if phases != ["home", "leaving", "away", "puff", "bow", "home"]:
                        raise RuntimeError(phases)
                    print(" -> ".join(phases))
                    return
                yield capture(960, 336, session.walker, session.desk)
            raise RuntimeError("Trip did not end")
        finally:
            session.stop()


def window_trip(assets):
    """Show four separate trips, snapping the same host to its edge mid-walk."""
    area = QRect(0, 0, 600, 552)
    screen = SimpleNamespace(availableGeometry=lambda: area)
    frame = QRectF(area).adjusted(144, 144, -144, -144)
    back = Window(2, frame.translated(26, 26))
    walker = Walker(assets)
    try:
        with patch("src.roam.visible_windows") as windows:
            for i, (dx, dy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
                # Fix only the choice of edge and starting phase.
                rng = SimpleNamespace(choice=lambda paths, index=i: paths[index], random=lambda: .04)
                roamer = Roamer(rng)
                # Stop before the first corner. The separate multi-window
                # preview exercises automatic turns and cross-window jumps.
                for ms in range(0, 2440, STEP_MS):
                    snapped = ms >= 1440
                    rect = frame.translated(144 * dx, 144 * dy) if snapped else frame
                    windows.return_value = [Window(1, rect), back]
                    if ms == 0:
                        roamer.start(screen, QRectF(), 1, "window")
                    elif ms == 1440:
                        roamer.refresh(screen, QRectF(), 1)
                    age = ms / 1000
                    if age > PEEK_SECONDS:
                        roamer.step(min(age - PEEK_SECONDS, STEP_MS / 1000), QPointF(-500, -500))
                    pose = roamer.pose(age)
                    expected_angle = (i * 90 + (180 if snapped else 0)) % 360
                    if roamer.host != 1 or pose.angle != expected_angle:
                        raise RuntimeError("Unexpected window or edge orientation")
                    walker.present(roamer.point, 1, pose)
                    canvas = capture(area.width(), area.height())
                    with QPainter(canvas) as painter:
                        ui = Cards(painter, "", {})
                        ui.box(back.rect, "#e4cdcc", "#cbacb4", 10)
                        ui.box(rect, INK, radius=10)
                        ui.box(rect.adjusted(3, 28, -3, -3), PLUM, radius=8)
                        for j, color in enumerate((PINK, GOLD, "#93e2d0")):
                            ui.box(QRectF(rect.x() + 12 + j * 14, rect.y() + 10, 8, 8), color, radius=4)
                        label = "上右下左"[i] + "沿 · " + ("内侧" if snapped else "外侧")
                        ui.text(rect, label, 17, GOLD, True)
                        walker.render(painter, walker.pos())
                    yield canvas
    finally:
        walker.hide()


def roaming(assets):
    """Use real Qt drag events, guide and motion on two synthetic hosts."""
    area = QRect(0, 0, 900, 548)
    first = QRectF(74, 210, 302, 250)
    second = Window(2, QRectF(535, 205, 290, 255))
    now = 0.
    far = QPointF(-500, -500)
    with (patch.object(Settings, "load", return_value=Settings()),
          patch("src.roam.visible_windows") as windows,
          patch("src.session.QCursor") as cursor):
        cursor.pos.return_value = far
        session = Session(assets, None, clock=lambda: now, fullscreen=lambda _: False)
        session.screen = SimpleNamespace(availableGeometry=lambda: area)
        session.space = Layout(QPointF(1400, 520), 1., QRectF())
        session.last_screen_check = float("inf")
        session.roamer = Roamer(SimpleNamespace(choice=lambda paths: paths[0], random=lambda: .2))
        w = session.walker

        def mouse(kind, pos):
            held = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
            button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
            event = QMouseEvent(kind, pos - QPointF(w.pos()), pos, button, held, Qt.NoModifier)
            QApplication.sendEvent(w, event)

        try:
            session.refresh()
            for ms in range(0, 12200, STEP_MS):
                now = ms / 1000
                shift = max(0, min(1, (now - 9) / 1.2))
                a = Window(1, first.translated(64 * shift, -43 * shift))
                windows.return_value = [a, second]
                if ms == 0:
                    assert session.leave("window")
                session.refresh()
                if ms == 3600:
                    assert session.roamer.host == second.hwnd
                    start = w.space.anchor + normal(w.pose.angle) * 40
                    mouse(QEvent.MouseButtonPress, start)
                if 3600 <= ms <= 5560:
                    t = min(1., (ms - 3600) / 1520)
                    u = t * t * (3 - 2 * t)
                    pos = start * (1 - u) + QPointF(225, 158) * u - QPointF(0, 330 * t * (1 - t))
                    mouse(QEvent.MouseMove, pos)
                    if ms == 5560:
                        assert w.guide.isVisible()
                        mouse(QEvent.MouseButtonRelease, pos)
                if ms == 9000:
                    assert session.roamer.host == 1 and w.pose.angle == 90
                if ms == 10640:
                    session.action("jump")
                if ms == 12000:
                    assert session.roamer.host == 2
                caption = ("沿着窗框，跳到隔壁" if ms < 3600 else
                           "按住拖动，金线标出落点" if ms <= 5560 else
                           "松手贴窗，绕过拐角" if ms < 9000 else
                           "跟着窗框一起走" if ms < 10640 else "右键 · 跳到另一扇窗")
                canvas = capture(area.width(), area.height())
                with QPainter(canvas) as painter:
                    ui = Cards(painter, "", {})
                    ui.box(QRectF(320, 13, 260, 34), INK, radius=17)
                    ui.text(QRectF(320, 13, 260, 34), caption, 15, GOLD, True)
                    for host, name, color in [(second, "B", "#364158"), (a, "A", PLUM)]:
                        box = host.rect
                        ui.box(box.translated(0, 5), "#26a36477", radius=12)
                        ui.box(box, INK, radius=12)
                        ui.box(box.adjusted(3, 30, -3, -3), color, radius=9)
                        for j, accent in enumerate((PINK, GOLD, "#93e2d0")):
                            ui.box(QRectF(box.x()+13+j*15, box.y()+11, 8, 8), accent, radius=4)
                        ui.text(box.adjusted(0, 28, 0, 0), name, 45, "#57fff5e2", True)
                    for window in (w, w.guide):
                        if window.isVisible():
                            window.render(painter, window.pos())
                    if 3600 <= ms <= 5560:
                        painter.setPen(QPen(QColor(INK), 2))
                        painter.setBrush(QColor("#fff8e9"))
                        painter.drawPolygon(QPolygonF([pos+QPointF(x, y) for x, y in
                                            ((0, 0), (1, 22), (7, 17), (12, 27), (17, 25),
                                             (12, 15), (20, 14))]))
                yield canvas
        finally:
            session.stop()


def codex_trip(assets):
    """Drive the real desk, card, patrol and completion timeline with synthetic events."""
    from src.codex_link import CodexLink
    now, epoch = 0., 1798130400
    quota = Quota((Limit(300, 68, epoch + 4500), Limit(10080, 82, epoch + 320000)), epoch)
    # All times land on a 40 ms frame. The second question arrives mid-patrol.
    stages = {0: ("working", 0), 1200: ("thinking", 0), 3000: ("compacting", 0),
              8040: ("thinking", 1), 8880: ("thinking", 3), 9880: ("editing", 5),
              11400: ("checking", 3), 12400: ("waiting", 2), 15400: ("running", 0),
              17400: ("waiting", 0), 19000: ("reviewing", 0), 21320: ("replying", 0),
              24000: ("done", 0)}
    chapters = [(0, "她在陪你想", "Codex 思考时，她照常待机。"),
                (3000, "压缩上下文", "她把前面的故事，悄悄翻了一遍。"),
                (8040, "一人一杯", "每个工作中的子代理，都有自己的酒杯。"),
                (12400, "轮到你了", "回到 Codex 回答，桌宠只负责提醒。"),
                (15400, "离桌巡游", "她继续逛，桌上的信息牌照常更新。"),
                (21320, "Codex 状态牌", "模型、思考模式与额度"),
                (24000, "敬这一局", "举起杯，再一口喝完。")]
    with (patch.object(Settings, "load", return_value=Settings(percent=150)),
          patch.object(CodexLink, "start"), patch("src.roam.visible_windows", return_value=[]),
          patch("src.session.QCursor") as cursor):
        cursor.pos.return_value = QPointF(-500, -500)
        s = Session(assets, None, clock=lambda: now, wall_clock=lambda: epoch+now, fullscreen=lambda _: False)
        s.screen = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 960, 540))
        s.space = Layout(QPointF(650, 518), 1.5, ORDER_SIDE)
        s.last_screen_check = float("inf")
        s.roamer = Roamer(Random(1))
        s.set_codex(True, feed=SimpleNamespace())
        s.codex = CodexCard(epoch, rng=Random(4))
        s.refresh()
        s.link.changed.emit(Status(), "")
        backdrop = QImage(960, 540, QImage.Format_RGBX8888)
        with QPainter(backdrop) as p:
            glow = QRadialGradient(660, 370, 630)
            for at, color in ((0, "#714054"), (.48, "#472a48"), (1, "#23182f")):
                glow.setColorAt(at, QColor(color))
            p.fillRect(backdrop.rect(), glow)
            ui = Cards(p, "", {})
            for x, y, r in ((40, 50, 8), (426, 156, 5), (476, 208, 3),
                            (852, 275, 6), (892, 332, 3), (894, 82, 4)):
                ui.spark(x, y, r, GOLD)
        try:
            for ms in range(0, 29600, STEP_MS):
                now = ms / 1000
                if ms in stages:
                    state, count = stages[ms]
                    status = Status(state, "gpt-6.3-astra", "persistent", epoch, epoch+now, quota,
                                    tuple(map(str, range(count))), request="question" if state == "waiting" else "",
                                    turn_id="demo")
                    s.link.changed.emit(status, "")
                if ms == 15400 and not s.leave("auto"):
                    raise RuntimeError("No patrol route")
                if ms == 19320:
                    s.recall(manual=False)
                if ms in (4720, 21320):
                    s.action("codex:open")
                if ms == 5600:
                    s.action("codex:react")
                if ms in (6840, 24000):
                    s.action("codex:close")
                s.refresh()
                canvas = backdrop.copy()
                with QPainter(canvas) as p:
                    ui = Cards(p, "", {})
                    index = max(i for i, (start, _, _) in enumerate(chapters) if start <= ms)
                    _, title, subtitle = chapters[index]
                    if s.codex.opened:
                        caption = "夹朵玫瑰" if s.codex.prop == "book" else title
                        note = "给这页留个记号" if s.codex.prop == "book" else subtitle
                        ui.text(QRectF(548, 45, 370, 52), caption, 32, CREAM, True)
                        ui.text(QRectF(548, 97, 370, 30), note, 17, PINK, True)
                        ui.text(QRectF(548, 129, 370, 27), "模拟任务与额度", 14, "#cea9c1")
                    else:
                        ui.text(QRectF(61, 30, 330, 40), "万魔殿   /   Codex 联动", 20, GOLD, True, LEFT)
                        ui.text(QRectF(41, 145, 365, 70), title, 42, CREAM, True, LEFT)
                        ui.text(QRectF(43, 219, 385, 38), subtitle, 17, PINK, False, LEFT)
                        ui.text(QRectF(42, 309, 326, 27), "模拟任务与额度", 14, "#cea9c1", False, LEFT)
                        for j in range(len(chapters)):
                            ui.box(QRectF(44 + 44*j, 285, 35, 4), GOLD if j <= index else "#644059", radius=2)
                    for window in (s.desk, s.walker):
                        if window.isVisible():
                            window.render(p, window.pos())
                yield canvas
        finally:
            s.stop()


def encode(name, source):
    frames, delays = [], []
    for frame in source:
        if frames and frames[-1] == frame:
            delays[-1] += STEP_MS
        else:
            frames.append(frame)
            delays.append(STEP_MS)
    # Use one GIF palette for the entire scene to keep the stationary art
    # from shimmering. Collect a sparse sample of actual QPainter pixels.
    pixels = b"".join(f.constBits().cast("I")[::53].tobytes() for f in frames)
    palette = Image.frombytes("RGB", (len(pixels) // 4, 1), pixels, "raw", "RGBX").quantize()
    for index, frame in enumerate(frames):
        rgb = Image.frombytes("RGB", (frame.width(), frame.height()), frame.constBits(), "raw", "RGBX")
        frames[index] = rgb.quantize(palette=palette, dither=Image.Dither.NONE)
    output = OUTPUT / f"{name}.gif"
    frames[0].save(output, save_all=True, append_images=frames[1:], duration=delays,
                   loop=0, disposal=1, optimize=False)
    print(output, sum(delays), "ms")


def main():
    app = QApplication([])
    if app.platformName() != "offscreen":
        raise RuntimeError("Offscreen Qt platform required")
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    for font in ("msyh.ttc", "msyhbd.ttc", "consola.ttf", "consolab.ttf"):
        QFontDatabase.addApplicationFont(str(fonts / font))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    assets = Assets()
    if "--coin-only" in sys.argv:
        encode("玛门君度", drinks(assets, coin_only=True))
        return
    if "--window-only" in sys.argv:
        encode("贴边巡游", window_trip(assets))
        return
    if "--roam-only" in sys.argv:
        encode("离桌巡游", roaming(assets))
        return
    if "--codex-only" in sys.argv:
        encode("Codex联动", codex_trip(assets))
        return
    if "--table-only" in sys.argv:
        encode("动态酒桌", tabletop(assets))
        return
    if "--drinks-only" in sys.argv:
        encode("酒单", drinks(assets))
        return
    encode("边缘隐藏", edge_hide(assets))
    if "--edge-only" in sys.argv:
        return
    encode("酒单", drinks(assets))
    encode("玛门君度", drinks(assets, coin_only=True))
    encode("动态酒桌", tabletop(assets))
    encode("待机轮换", idle(assets))
    encode("她输了", play(assets, 118, True))
    encode("她赢了", play(assets, 23, False))
    encode("巡游", trip(assets))


if __name__ == "__main__":
    main()
