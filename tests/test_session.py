"""Exercise both Qt surfaces on a private display with a deterministic clock."""

from math import ceil
import os
from pathlib import Path
from random import Random
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import QMouseEvent, QTransform
from PySide6.QtWidgets import QApplication

from src.assets import Assets, DEFAULT_ROOT
from src.behavior import GREETINGS
from src.roam import Pose, RoamClock, Roamer
from src.session import Session
from src.settings import Settings
from src.table import CLOSE_SECONDS, FLAME
from src.tray import Tray
from src.windows import Window


@unittest.skipUnless(DEFAULT_ROOT.is_dir(), "Requires local artwork in assets/")
class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("Session tests require QT_QPA_PLATFORM=offscreen")
        cls.assets = Assets()

    def setUp(self):
        self.now = 0
        self.full = False
        # The offscreen plugin otherwise shrinks its work area to 400 logical
        # pixels at 200% DPI. Use a consistent patrol runway across DPRs.
        self.area = self.enterContext(patch.object(self.app.primaryScreen(), "availableGeometry",
                                                   return_value=QRect(0, 0, 1280, 800)))
        self.windows = self.enterContext(patch("src.roam.visible_windows", return_value=[]))
        self.cursor = self.enterContext(patch("src.session.QCursor"))
        self.cursor.pos.return_value = QPoint(0, 0)
        self.path = Path(__file__).resolve().parents[1] / "tmp" / f"session-{uuid4().hex}.json"
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.s = Session(self.assets, self.path, clock=lambda: self.now,
                         fullscreen=lambda screen: self.full)
        self.addCleanup(self.s.stop)
        self.errors = []
        self.s.error.connect(self.errors.append)
        self.rng = Mock()
        self.rng.random.return_value = 0
        self.s.idle = RoamClock(0, self.rng)
        self.s.roamer = Roamer(Random(1))
        self.s.refresh()
        self.b = self.s.behavior

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def at(self, timestamp):
        self.assertGreaterEqual(timestamp, self.now)
        self.now = timestamp
        self.s.refresh(force=True)

    def click(self, *keys):
        # Emit local widget signals. No desktop mouse or keyboard events.
        for key in keys:
            self.s.desk.clicked.emit(key)

    def test_offline_decay_and_reopen_keep_remaining_fraction(self):
        self.s.wall_clock = lambda: 1_700_000_000 + self.now
        self.click("bell", "page:luck", "dice")
        self.s.set_hidden(True)
        self.at(170)
        self.assertEqual(self.b.buzz.value, 8)
        self.s.preference("edge", "left")
        self.s.stop()
        s = Session(self.assets, self.path, clock=lambda: self.now, fullscreen=lambda _: False,
                    wall_clock=lambda: 1_700_000_000 + self.now)
        self.addCleanup(s.stop)
        self.now = 240
        s.refresh()
        self.assertEqual(s.behavior.buzz.value, 7)
        s.stop()
        self.now = 365
        reopened = Session(self.assets, self.path, clock=lambda: self.now, fullscreen=lambda _: False,
                           wall_clock=lambda: 1_700_000_000 + self.now)
        self.addCleanup(reopened.stop)
        self.assertEqual(reopened.behavior.buzz.value, 6)


    def test_pause_hide_fullscreen_and_quiet_completion(self):
        self.click("bell", "soda")
        self.at(60)
        self.click("pause")
        self.s.set_hidden(True)
        self.assertEqual(self.s.edge.caption, "")
        self.full = True
        self.at(600)
        self.full = False
        self.at(1200)
        self.assertTrue(self.s.hidden)
        self.assertFalse(self.s.desk.isVisible())
        self.assertEqual(self.b.remaining(self.now), 1440)
        self.s.set_hidden(False)
        self.assertEqual(self.s.desk.caption, "")
        self.click("resume")
        self.full = True
        self.at(1201)
        self.assertFalse(self.s.desk.isVisible())
        self.at(2640)
        self.assertEqual(self.b.timer, "done")
        self.assertFalse(self.s.desk.isVisible())
        self.full = False
        self.at(2650)
        self.assertTrue(self.s.desk.isVisible())
        self.s.desk.grab()  # Force paint of our offscreen widget and its hit areas.
        self.assertEqual(set(self.s.desk.buttons), {"star"})
        self.assertEqual(self.b.message, "")
        self.assertFalse(self.s.leave())
        self.rng.random.assert_not_called()
        self.click("star")
        self.assertEqual(self.b.mode, "offer")

    def test_edge_caption_rotates_and_yields_to_fullscreen_and_orders(self):
        self.assertEqual(self.s.desk.caption, "")
        self.s.set_hidden(True)
        first = self.s.edge.caption
        self.assertEqual(first, "看不见我啦。……真的？")
        self.at(2.99)
        self.assertEqual(self.s.edge.caption, first)
        self.at(3)
        self.assertEqual(self.s.edge.caption, "")
        self.click("restore")
        self.assertEqual(self.s.desk.caption, "嘻嘻，还是找到我了。")
        self.click("bell")
        self.assertEqual(self.s.desk.caption, "")
        self.s.set_hidden(True)
        self.assertTrue(self.s.edge.caption)
        self.assertNotEqual(self.s.edge.caption, first)
        self.full = True
        self.at(3.1)
        self.full = False
        self.at(3.2)
        self.assertEqual(self.s.edge.caption, "")

    def test_manual_window_walk_and_recall_have_short_captions(self):
        self.windows.return_value = [Window(1, QRectF(30, 150, 300, 400))]
        self.assertTrue(self.s.leave("window"))
        self.at(.25)
        self.assertEqual(self.s.desk.caption, "我要去视察人间啦！")
        self.at(3)
        self.assertEqual(self.s.desk.caption, "你看！我走得可直了！")
        self.click("recall")
        self.assertEqual(self.s.desk.caption, "来啦来啦！想我了吧？")
        self.at(5)
        self.assertEqual(self.s.phase, "home")
        self.assertTrue(self.s.desk.caption)
        self.at(6)
        self.assertEqual(self.s.desk.caption, "")

    def test_screen_fallback_skips_window_line_and_timeout_is_quiet(self):
        self.assertTrue(self.s.leave("window"))
        self.at(.25)
        self.assertTrue(self.s.desk.caption)
        self.at(3)
        self.assertEqual(self.s.desk.caption, "")
        self.at(30.26)
        self.assertEqual(self.s.phase, "puff")
        self.assertEqual(self.s.desk.caption, "")

    def test_only_confirmed_closing_saves_and_only_visible_opening_consumes(self):
        self.click("bell", "rose")
        self.at(2)
        self.click("畏惧痛苦", "bell", "tea", "cancel")
        self.assertIsNone(Settings.load(self.path).coaster)
        self.assertEqual(Settings.load(self.path).buzz["value"], 1)
        self.s.set_hidden(True)
        self.s.set_hidden(False)
        self.assertEqual(self.b.stamp, "畏惧痛苦")
        self.click("bell", "tea", "confirm")
        self.assertTrue(self.s.hidden)
        self.assertEqual(Settings.load(self.path).coaster["stamp"], "畏惧痛苦")
        self.full = True
        self.at(5)
        self.s.set_hidden(False)
        self.assertTrue(self.s.hidden)
        self.assertEqual(Settings.load(self.path).coaster["stamp"], "畏惧痛苦")
        self.full = False
        self.at(10)
        self.assertEqual(self.b.message, GREETINGS["畏惧痛苦"])
        self.assertIsNone(Settings.load(self.path).coaster)
        self.s.set_hidden(True)
        self.s.set_hidden(False)
        self.assertEqual(self.b.message, "")
        self.click("bell", "tea", "confirm")
        self.assertEqual(Settings.load(self.path).coaster["stamp"], "来坐过")
        self.s.preference("remember", False)
        self.assertIsNone(Settings.load(self.path).coaster)
        self.s.set_hidden(False)
        self.assertEqual(self.b.message, "")

    def test_closing_commits_once_before_flame_dies_and_restores_on_reopen(self):
        desk = self.s.desk
        table = desk.tabletop
        original = self.assets.counter.copy()
        self.click("bell", "rose")
        self.at(2)
        self.click("没理由", "bell", "tea")
        lit = table.counter
        self.click("confirm")
        self.assertEqual(Settings.load(self.path).coaster["stamp"], "没理由")
        self.assertEqual(desk.phase, "closing")
        self.assertEqual(desk.hit(QPointF(0, -38)), "")
        self.assertEqual(table.stamp, "没理由")
        self.assertTrue(desk.isVisible())
        self.assertLessEqual(self.s.interval(), 40)
        def brightness():
            pixels = table.counter.copy(FLAME)
            return sum(pixels.pixel(x, y) >> 8 & 255
                       for x in range(pixels.width()) for y in range(pixels.height()))
        start = brightness()
        self.at(2.6)
        middle = brightness()
        self.at(3.25)
        self.assertGreater(start, middle)
        self.assertGreater(middle, brightness())
        self.assertTrue(desk.isVisible())
        self.assertEqual(table.counter.pixelColor(333, 37).alpha(), 0)
        self.assertEqual(self.assets.counter, original)
        self.at(2 + CLOSE_SECONDS + .01)
        self.assertFalse(desk.isVisible())
        self.s.set_hidden(False)
        self.assertTrue(desk.isVisible())
        self.assertEqual(table.counter, lit)
        self.assertIsNone(table.bottle)
        self.assertIsNone(table.stamp)
        self.assertEqual(self.b.message, GREETINGS["没理由"])
        self.assertIsNone(Settings.load(self.path).coaster)

    def test_reopen_fullscreen_and_reduced_motion_interrupt_closing(self):
        self.click("bell", "tea", "confirm")
        self.at(.4)
        self.s.set_hidden(False)
        self.assertEqual(self.s.desk.phase, "home")
        self.assertIsNone(Settings.load(self.path).coaster)
        self.at(2)
        self.assertTrue(self.s.desk.isVisible())
        self.click("bell", "tea", "confirm")
        self.full = True
        self.at(2.1)
        self.assertFalse(self.s.desk.isVisible())
        self.full = False
        self.at(2.3)
        self.assertFalse(self.s.desk.isVisible())
        self.s.set_hidden(False)
        self.s.preference("reduced", True)
        self.click("bell", "tea", "confirm")
        self.assertFalse(self.s.desk.isVisible())
        self.assertFalse(self.s.show_hand)

    def test_fullscreen_cancels_before_choice_and_preserves_a_locked_result(self):
        self.click("cup")
        first = self.b.game
        self.full = True
        self.at(1.5)
        self.assertIsNone(self.b.game)
        self.assertIsNone(first.won)
        self.full = False
        self.at(2)
        self.click("cup")
        self.at(3.5)
        game, cups = self.b.game, self.s.desk.cups
        self.s.preference("percent", 75)
        self.assertEqual(self.s.desk.cups, cups)
        self.at(4)
        self.click("pick2", "pick1")
        self.s.preference("percent", 150)
        self.assertIs(self.b.game, game)
        self.assertEqual(game.player, 2)
        outcome = game.won
        self.assertIsNotNone(outcome)
        self.full = True
        self.at(5)
        self.full = False
        self.at(6)
        self.assertIsNone(self.b.game)
        self.assertFalse(self.s.desk.cups)
        self.assertEqual(game.won, outcome)
        self.assertEqual(self.b.mode, "idle")

    def test_real_gif_keeps_changing_and_repainting_while_hover_stops_travel(self):
        class PaintCounter(QObject):
            count = 0

            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.Paint:
                    self.count += 1
                return False

        self.assertTrue(self.s.leave("screen"))
        self.at(.2)
        w = self.s.walker
        self.at(.77)
        contact = w.space.anchor
        self.assertAlmostEqual(w.pose.dip, 2.8)
        self.cursor.pos.return_value = contact.toPoint() - QPoint(0, 36)
        counter = PaintCounter()
        w.installEventFilter(counter)
        frames = set()
        for i in range(32):
            self.at(1.1 + i * .04)
            self.app.processEvents()  # Do not force an artificial paint with grab().
            frames.add(w.actor.cacheKey())
            self.assertEqual(w.space.anchor, contact)
            self.assertLessEqual(w.pose.dip, .4)
        self.assertEqual(len(frames), 3)
        self.assertGreater(counter.count, 20)
        self.cursor.pos.return_value = QPoint(0, 0)
        self.at(2.7)
        self.assertNotEqual(w.space.anchor, contact)
        pose = w.pose
        self.s.preference("percent", 125)
        self.assertEqual(w.space.scale, 1.25)
        self.assertEqual(w.pose, pose)

    def test_mirrored_alpha_hit_and_bottom_clip_at_all_sizes(self):
        w = self.s.walker
        for scale in (.75, 1, 1.5):
            for right in (True, False):
                w.present(QPointF(400, 500), scale, Pose(.08, 2.8, right))
                img = w.grab().toImage()
                for x, hit in ((38, right), (-38, not right)):
                    # A horn is visible on just one side at this height.
                    local = QPointF(x, -76 + w.pose.dip)
                    self.assertEqual(w.hit(local), "recall" if hit else "")
                    pixel = w.space.anchor + local * scale - QPointF(w.pos())
                    self.assertEqual(img.pixelColor((pixel * img.devicePixelRatio()).toPoint()).alpha() > 0,
                                     hit)
                self.assertEqual(w.hit(QPointF(0, .5)), "")
                edge = (w.space.anchor - QPointF(w.pos())) * img.devicePixelRatio()
                # Exclude the row that straddles a fractional device-pixel edge.
                self.assertGreater(img.pixelColor(int(edge.x()), int(edge.y()) - 1).alpha(), 0)
                self.assertEqual(img.pixelColor(int(edge.x()), ceil(edge.y())).alpha(), 0)

    def test_press_and_recall_freeze_the_exact_current_pose(self):
        self.assertTrue(self.s.leave("screen"))
        self.at(.2)
        self.at(.76)
        w = self.s.walker
        pose, point, key = w.pose, w.space.anchor, w.actor.cacheKey()
        w.pressed = ("recall", point - QPointF(0, 40), self.now)
        self.at(1.23)
        self.assertEqual((w.pose, w.space.anchor, w.actor.cacheKey()), (pose, point, key))
        w.pressed = None
        w.clicked.emit("recall")
        self.at(1.349)
        self.assertEqual((w.pose, w.space.anchor, w.actor.cacheKey()), (pose, point, key))
        self.assertEqual(w.hit(QPointF(0, -40)), "")
        self.at(1.35)
        self.assertIsNone(w.actor)
        self.assertEqual(w.puff, self.assets.smoke(3))

    def test_recall_freezes_contact_and_plays_smoke_and_bow_once(self):
        anchor = self.s.space.anchor
        self.assertTrue(self.s.leave("screen"))
        self.at(.199)
        self.assertFalse(self.s.walker.isVisible())
        self.at(.2)
        self.assertIsNone(self.s.desk.actor)
        self.assertTrue(self.s.walker.isVisible())
        self.at(1)
        contact = self.s.roamer.point
        key = self.s.desk.hit(QPointF(0, -38))
        self.assertEqual(key, "recall")
        self.click(key)
        for i in range(3):
            self.at(1 + i * .04)
            self.assertEqual(self.s.walker.puff, self.assets.smoke(i))
            self.assertIsNotNone(self.s.walker.actor)
            self.assertIsNone(self.s.desk.actor)
        self.at(1.119)
        self.assertIsNotNone(self.s.walker.actor)
        self.s.walker.clicked.emit("recall")
        self.s.recall()
        self.click("cup")
        self.at(1.120)
        self.assertIsNone(self.s.walker.actor)
        for i in range(3, 12):
            self.at(1.001 + i * .04)
            self.assertEqual(self.s.phase, "puff")
            self.assertEqual(self.s.walker.space.anchor, contact)
            self.assertEqual(self.s.walker.puff, self.assets.smoke(i))
            self.assertIsNone(self.s.desk.actor)
        self.at(1.48)
        self.assertEqual(self.s.phase, "bow")
        self.assertFalse(self.s.walker.isVisible())
        self.assertEqual(self.s.desk.actor, self.assets.frame("Bow", 0))
        self.at(2.909)
        self.assertEqual(self.s.phase, "bow")
        self.at(2.91)
        self.assertEqual(self.s.phase, "home")
        self.assertEqual(self.s.space.anchor, anchor)
        self.assertIsNone(self.b.game)
        self.click("cup")
        self.assertEqual(self.b.game.phase, "show")

    def test_scaling_down_during_smoke_preserves_screen_edge_contact(self):
        self.assertTrue(self.s.leave("screen"))
        self.at(.2)
        self.at(1)
        contact = self.s.roamer.point
        work = self.s.screen.availableGeometry()
        self.assertEqual(contact.y(), work.y() + work.height())
        self.click("recall")
        self.at(1.2)
        self.s.preference("percent", 75)
        self.assertEqual(self.s.phase, "puff")
        self.assertEqual(self.s.walker.space.scale, .75)
        self.assertEqual(self.s.walker.space.anchor, contact)
        self.assertEqual(self.s.walker.puff, self.assets.smoke(5))
        self.at(1.4)
        self.assertEqual(self.s.walker.space.anchor, contact)
        self.assertEqual(self.s.walker.puff, self.assets.smoke(10))
        self.at(1.48)
        self.assertEqual(self.s.phase, "bow")

    def choose_edge(self, side):
        rng = Mock()
        rng.choice.side_effect = lambda paths: next(p for p in paths if p.side == side)
        rng.random.return_value = .25
        self.s.roamer = Roamer(rng)

    def mouse(self, kind, pos):
        """Only dispatch to our widget, including moves outside its old bounds."""
        w = self.s.walker
        button = Qt.NoButton if kind == QEvent.MouseMove else Qt.LeftButton
        held = Qt.NoButton if kind == QEvent.MouseButtonRelease else Qt.LeftButton
        event = QMouseEvent(kind, pos - QPointF(w.pos()), pos, button, held, Qt.NoModifier)
        self.app.sendEvent(w, event)

    def grab_walker(self):
        w = self.s.walker
        normal = QTransform().rotate(w.pose.angle).map(QPointF(0, -40))
        press = w.space.anchor + normal * w.space.scale
        self.mouse(QEvent.MouseButtonPress, press)
        self.assertTrue(w.pressed)
        return press

    def test_drag_over_timeout_to_background_rim_then_recall_by_light_click(self):
        self.windows.return_value = [Window(1, QRectF(90, 230, 400, 280)),
                                     Window(2, QRectF(650, 250, 420, 300))]
        self.assertTrue(self.s.leave("screen"))
        self.at(.25)
        w = self.s.walker
        press = self.grab_walker()
        self.mouse(QEvent.MouseMove, press + QPointF(6, 0))
        self.assertFalse(w.dragging)
        dest = QPointF(787, 180)
        self.mouse(QEvent.MouseMove, dest)
        self.assertEqual(w.space.anchor, dest + QPointF(0, 40))
        self.assertEqual(w.cursor().shape(), Qt.ClosedHandCursor)
        self.assertTrue(w.guide.isVisible())
        self.assertTrue(w.guide.windowFlags() & Qt.WindowTransparentForInput)
        self.assertEqual(w.guide.space.anchor, QPointF(787, 250))
        self.at(31)
        self.assertEqual(self.s.phase, "away")
        self.mouse(QEvent.MouseButtonRelease, dest)
        self.assertFalse(w.guide.isVisible())
        self.assertFalse(w.dragging)
        self.assertIsNone(w.pressed)
        self.at(31.8)
        self.assertEqual(self.s.roamer.host, 2)
        self.assertEqual(w.space.anchor, QPointF(787, 250))
        self.assertEqual(self.s.phase, "away")
        press = self.grab_walker()
        self.mouse(QEvent.MouseButtonRelease, press + QPointF(2, 0))
        self.assertEqual(self.s.phase, "puff")

    def test_release_rescans_after_window_closes_and_fast_drag_needs_no_move(self):
        self.choose_edge("right")
        self.windows.return_value = [Window(3, QRectF(250, 260, 340, 330))]
        self.s.preference("percent", 125)
        self.assertTrue(self.s.leave("window"))
        self.at(.25)
        w = self.s.walker
        self.grab_walker()
        self.mouse(QEvent.MouseMove, QPointF(300, 200))
        self.assertTrue(w.guide.isVisible())
        self.assertEqual(w.guide.space.anchor.y(), 260)
        self.windows.return_value = []
        self.mouse(QEvent.MouseButtonRelease, QPointF(300, 200))
        self.at(1.2)
        self.assertIsNone(self.s.roamer.host)
        self.assertEqual(w.pose.angle, 0)
        self.assertEqual(w.space.anchor.y(), 800)
        self.grab_walker()
        self.mouse(QEvent.MouseButtonRelease, QPointF(173, 750))
        self.assertEqual(w.space.anchor, QPointF(173, 800))
        self.assertEqual(self.s.phase, "away")

    def test_drag_back_to_origin_lost_capture_and_fullscreen(self):
        self.assertTrue(self.s.leave("screen"))
        self.at(.25)
        w = self.s.walker
        start = self.grab_walker()
        self.mouse(QEvent.MouseMove, QPointF(365, 130))
        self.mouse(QEvent.MouseButtonRelease, start)
        self.assertEqual(self.s.phase, "away")
        self.at(1.)
        original = w.space.anchor
        self.grab_walker()
        self.mouse(QEvent.MouseMove, QPointF(550, 380))
        self.app.sendEvent(w, QEvent(QEvent.UngrabMouse))
        self.assertFalse(w.guide.isVisible())
        self.assertIsNone(w.pressed)
        self.at(1.)
        self.assertEqual(w.space.anchor, original)
        self.grab_walker()
        self.mouse(QEvent.MouseMove, QPointF(200, 300))
        self.full = True
        self.at(1.1)
        self.assertFalse(w.dragging)
        self.assertFalse(w.guide.isVisible())
        self.assertFalse(w.isVisible())
        self.mouse(QEvent.MouseButtonRelease, QPointF(200, 300))
        self.assertEqual(self.s.phase, "home")

    def test_drag_to_counter_and_reduced_motion_placements(self):
        self.assertTrue(self.s.leave("screen"))
        self.at(.25)
        w = self.s.walker
        self.grab_walker()
        counter = self.s.space.anchor - QPointF(0, 40)
        self.mouse(QEvent.MouseMove, counter)
        self.assertTrue(w.guide.home)
        self.mouse(QEvent.MouseButtonRelease, counter)
        self.assertFalse(w.guide.isVisible())
        self.assertEqual(self.s.phase, "bow")
        self.at(2)
        self.s.preference("reduced", True)
        self.assertTrue(self.s.leave("screen"))
        self.at(2.3)
        self.grab_walker()
        self.mouse(QEvent.MouseButtonRelease, QPointF(440, 315))
        self.assertFalse(self.s.roamer.flying)
        self.assertEqual(w.space.anchor, QPointF(440, 800))
        self.at(15)
        self.assertEqual(w.space.anchor, QPointF(440, 800))
        self.assertFalse(self.s.can_steer)

    def test_tray_steers_and_an_airborne_click_recalls_at_the_visible_pose(self):
        tray = Tray(self.s)
        self.assertFalse(tray.jump.isVisible())
        self.choose_edge("top")
        self.windows.return_value = [Window(1, QRectF(90, 230, 400, 280))]
        tray.window.trigger()
        self.at(.25)
        w = self.s.walker
        self.assertTrue(tray.jump.isVisible())
        before = w.pose.facing_right
        tray.reverse.trigger()
        self.assertNotEqual(w.pose.facing_right, before)
        tray.jump.trigger()
        self.assertEqual(self.s.desk.caption, "没有能落脚的窗啦。")
        self.windows.return_value.append(Window(2, QRectF(650, 250, 420, 300)))
        tray.jump.trigger()
        self.at(.54)
        self.assertEqual(self.s.desk.caption, "")
        self.assertTrue(self.s.roamer.flying)
        self.assertGreater(w.pose.airborne, 0)
        point, pose = w.space.anchor, w.pose
        start = self.grab_walker()
        self.at(.85)
        self.assertEqual((w.space.anchor, w.pose), (point, pose))
        self.mouse(QEvent.MouseButtonRelease, start)
        self.assertEqual(self.s.phase, "puff")
        self.assertEqual((w.space.anchor, w.pose), (point, pose))

    def test_hold_then_recall_on_inside_left_edge_during_window_switch(self):
        self.choose_edge("left")
        self.windows.return_value = [Window(8, QRectF(0, 110, 500, 440))]
        self.assertTrue(self.s.leave("window"))
        self.at(.25)
        w = self.s.walker
        point, pose = w.space.anchor, w.pose
        self.assertEqual((point, pose.angle), (QPointF(0, 330), 90))
        w.pressed = ("recall", point + QPointF(40, 0), self.now)
        self.windows.return_value = [Window(9, QRectF(350, 180, 440, 380))]
        self.at(.75)
        self.assertEqual((w.space.anchor, w.pose), (point, pose))
        w.pressed = None
        w.clicked.emit("recall")
        self.at(.91)
        self.assertEqual(self.s.phase, "puff")
        self.assertEqual((w.space.anchor, w.pose), (point, pose))
        self.assertEqual(w.puff, self.assets.smoke(4))
        self.at(1.24)
        self.assertEqual(self.s.phase, "bow")

    def test_timeout_does_not_teleport_smoke_when_the_host_disappears(self):
        self.choose_edge("top")
        self.windows.return_value = [Window(1, QRectF(30, 150, 300, 400))]
        self.assertTrue(self.s.leave("window"))
        self.at(.25)
        self.at(30.10)
        seen = self.s.walker.space.anchor
        self.assertEqual(seen.y(), 150)
        self.windows.return_value = []
        self.at(30.26)
        self.assertEqual(self.s.phase, "puff")
        self.assertEqual(self.s.walker.space.anchor, seen)

    def test_top_work_area_change_invalidates_smoke_even_if_table_does_not_move(self):
        self.choose_edge("top")
        self.windows.return_value = [Window(1, QRectF(30, 150, 300, 400))]
        table = self.s.space
        self.assertTrue(self.s.leave("window"))
        self.at(.25)
        self.click("recall")
        self.assertEqual(self.s.phase, "puff")
        self.area.return_value = QRect(0, 40, 1280, 760)
        self.at(.5)
        self.assertEqual(self.s.space, table)
        self.assertEqual(self.s.phase, "home")
        self.assertFalse(self.s.walker.isVisible())
        self.assertIsNotNone(self.s.desk.actor)

    def test_losing_the_last_safe_path_returns_to_table(self):
        self.assertTrue(self.s.leave("screen"))
        self.at(.25)
        self.assertTrue(self.s.walker.isVisible())
        self.area.return_value = QRect(0, 0, 400, 400)
        self.at(.45)
        self.assertEqual(self.s.phase, "home")
        self.assertFalse(self.s.walker.isVisible())
        self.assertIsNotNone(self.s.desk.actor)
        self.assertFalse(self.s.leave("screen"))

    def test_automatic_departure_thirty_second_return_and_ten_minute_cooldown(self):
        self.at(179.999)
        self.rng.random.assert_not_called()
        self.at(180)
        self.assertEqual(self.s.phase, "leaving")
        self.at(180.21)
        self.assertEqual(self.s.phase, "away")
        self.assertEqual(self.s.desk.caption, "")
        self.at(210.20)
        self.assertEqual(self.s.phase, "away")
        self.at(210.22)
        self.assertEqual(self.s.phase, "puff")
        self.assertEqual(self.s.desk.caption, "")
        self.at(212.14)
        self.assertEqual(self.s.phase, "home")
        self.at(812.13)
        self.rng.random.assert_called_once()
        self.at(812.15)
        self.assertEqual(self.s.phase, "leaving")
        self.assertEqual(self.rng.random.call_count, 2)
        self.at(813)
        self.full = True
        self.at(814)
        self.assertFalse(self.s.walker.isVisible())
        self.full = False
        self.at(815)
        self.assertEqual(self.s.phase, "home")
        self.assertTrue(self.s.desk.isVisible())

    def test_passthrough_closes_menus_cancels_round_and_recalls_her(self):
        for key in ("bell", "cup"):
            self.click(key)
            self.s.set_passthrough(True)
            self.assertEqual(self.b.mode, "idle")
            self.assertFalse(self.s.leave())
            self.click("cup")
            self.assertIsNone(self.b.game)
            self.s.set_passthrough(False)
        self.assertTrue(self.s.leave("screen"))
        self.at(1)
        self.s.set_passthrough(True)
        self.assertEqual(self.s.phase, "puff")
        self.assertEqual(self.s.desk.caption, "")
        for widget in (self.s.desk, self.s.walker):
            self.assertTrue(widget.windowFlags() & Qt.WindowTransparentForInput)
        self.at(3)
        self.assertEqual(self.s.phase, "home")
        self.assertFalse(self.s.walker.isVisible())
        self.at(900)
        self.rng.random.assert_not_called()
        self.s.set_passthrough(False)
        self.click("bell")
        self.assertEqual(self.b.mode, "order")

    def test_menu_and_reduced_motion_suppress_idle_rolls(self):
        self.s.menu_open = True
        self.at(200)
        self.s.menu_open = False
        self.at(379)
        self.s.preference("reduced", True)
        self.at(1000)
        self.rng.random.assert_not_called()
        self.s.preference("reduced", False)
        self.at(1180)
        self.assertEqual(self.s.phase, "leaving")
        self.at(1181)
        self.s.preference("reduced", True)
        self.assertEqual(self.s.phase, "home")
        self.assertFalse(self.s.walker.isVisible())

    def test_resume_after_sleep_requires_a_fresh_three_minutes_of_quiet(self):
        # When the process is suspended no timer events refresh the idle deadline.
        self.s.set_hidden(True)
        self.now += 300
        self.s.set_hidden(False)
        self.rng.random.assert_not_called()
        self.s.set_passthrough(True)
        self.now += 300
        self.s.set_passthrough(False)
        self.rng.random.assert_not_called()
        self.full = True
        self.at(self.now + 1)
        self.full = False
        self.at(self.now + 300)
        self.assertEqual(self.s.phase, "home")
        self.at(self.now + 179.99)
        self.rng.random.assert_not_called()
        self.at(self.now + .01)
        self.rng.random.assert_called_once()
