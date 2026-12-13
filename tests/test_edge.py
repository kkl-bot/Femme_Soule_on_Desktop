"""Manual hiding keeps a clickable, animated sleeve on the chosen work-area edge."""

import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from src.assets import Assets, DEFAULT_ROOT
from src.session import Session
from src.settings import EDGES, Settings
from src.tray import Tray


@unittest.skipUnless(DEFAULT_ROOT.is_dir(), "Requires local artwork in assets/")
class EdgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("These tests require an offscreen Qt desktop")
        cls.assets = Assets()

    def setUp(self):
        self.t = 0
        self.full = False
        self.path = Path(__file__).resolve().parents[1] / "tmp" / f"edge-{uuid4().hex}.json"
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.s = Session(self.assets, self.path, clock=lambda: self.t,
                         fullscreen=lambda _: self.full)
        self.addCleanup(self.s.stop)
        self.hand = self.s.edge
        self.advance(0)

    def advance(self, seconds):
        self.t += seconds
        self.s.refresh(force=True)
        self.app.processEvents()

    def visible(self):
        return [window for window in self.s.surfaces if window.isVisible()]

    def test_wave_and_toss_each_loop_for_two_minutes_then_restart(self):
        self.s.set_hidden(True)
        w = self.hand
        for elapsed, clip, sample in (
                (119.99, "Standby_C05", .99), (120, "Standby_C06", 0),
                (120.21, "Standby_C06", .21), (120.79, "Standby_C06", 0),
                (121, "Standby_C06", .21), (239.99, "Standby_C06", 119.99),
                (240, "Standby_C05", 0), (840.12, "Standby_C06", .12)):
            self.advance(elapsed - self.t)
            self.assertEqual(w.clip, clip)
            self.assertIs(w.actor, self.assets.frame(clip, sample, loop=True))
        self.s.preference("reduced", True)
        still = w.actor
        self.advance(120.2)
        self.assertIs(w.actor, still)
        self.s.preference("reduced", False)
        self.s.set_hidden(False)
        self.s.set_hidden(True)
        self.assertEqual(w.clip, "Standby_C05")
        self.assertIs(w.actor, self.assets.frame("Standby_C05", 0))

    def test_airborne_glass_fits_and_restores_by_click_on_all_four_edges(self):
        w = self.hand
        for side in EDGES:
            self.s.preference("edge", side)
            self.s.set_hidden(True)
            self.advance(120.24)
            # At the peak the real cup sits 94 units inward, separated from
            # the fingertips by an empty gap. Check both pixels and input.
            img = w.grab().toImage()
            for depth, target in ((94, "restore"), (75, "")):
                point = w.rotation.map(QPointF(-3, -depth))
                self.assertEqual(w.hit(point), target)
                local = w.space.anchor - QPointF(w.pos()) + point * w.space.scale
                pixel = (local * img.devicePixelRatio()).toPoint()
                self.assertTrue(img.rect().contains(pixel))
                self.assertEqual(img.pixelColor(pixel).alpha() > 0, bool(target))
                if target:
                    cup = local.toPoint()
            QTest.mouseClick(w, Qt.LeftButton, pos=cup)
            self.assertEqual(self.visible(), [self.s.desk])

    def test_press_across_clip_change_freezes_window_and_restores(self):
        self.s.set_hidden(True)
        self.advance(119.9)
        w = self.hand
        pos = (w.space.anchor - QPointF(w.pos()) + QPointF(0, -3) * w.space.scale).toPoint()
        frame, geometry = w.actor, w.geometry()
        QTest.mousePress(w, Qt.LeftButton, pos=pos)
        self.advance(.3)
        self.assertIs(w.actor, frame)
        self.assertEqual(w.geometry(), geometry)
        QTest.mouseRelease(w, Qt.LeftButton, pos=pos)
        self.assertEqual(self.visible(), [self.s.desk])

    def test_manual_hide_loops_while_clock_runs_and_fullscreen_takes_priority(self):
        self.s.action("bell")
        self.s.action("soda")
        self.advance(1)
        self.s.set_hidden(True)
        self.assertEqual(self.visible(), [self.hand])
        self.assertFalse(self.s.can_leave)
        self.assertLessEqual(self.s.interval(), 40)
        frames = []
        for _ in range(2):
            cycle = []
            for i in range(20):
                cycle.append(self.hand.actor.cacheKey())
                self.advance(.05)
            self.assertEqual(len(set(cycle)), 8)
            frames.append(cycle)
        self.assertEqual(frames[0], frames[1])
        self.full = True
        self.advance(600)
        self.assertEqual(self.visible(), [])
        self.full = False
        self.advance(920)
        self.assertEqual(self.visible(), [self.hand])
        self.assertEqual(self.s.behavior.timer, "done")
        self.s.action("restore")
        self.advance(.1)
        self.assertEqual(self.visible(), [self.s.desk])
        self.assertIn("star", self.s.desk.buttons)
        self.s.action("bell")
        self.s.action("tea")
        self.s.action("confirm")
        self.assertEqual(self.visible(), [self.s.desk])
        self.assertEqual(self.s.desk.phase, "closing")
        self.assertFalse(self.s.show_hand)
        self.advance(1.5)
        self.assertEqual(self.visible(), [])
        self.assertFalse(self.s.show_hand)

    def test_all_frames_face_inward_and_touch_work_area_at_every_scale(self):
        self.s.set_hidden(True)
        area = QRect(-1280, 36, 1240, 700)
        # Test the contact point independently of the rendering transform.
        sides = {"bottom": ((-660, 736), (0, -1)), "top": ((-660, 36), (0, 1)),
                 "left": ((-1280, 386), (1, 0)), "right": ((-40, 386), (-1, 0))}
        for side, (anchor, normal) in sides.items():
            for scale in (.75, 1, 1.5):
                for time in (0, .14, .26, .39, .51, .64, .76, .89,
                             120, 120.09, 120.22, 120.34, 120.47, 120.59, 120.72):
                    with self.subTest(side=side, scale=scale, time=time):
                        self.hand.present(area, side, scale, time)
                        origin = QPointF(*anchor)
                        inward = QPointF(*normal)
                        self.assertEqual(self.hand.space.anchor, origin)
                        self.assertEqual(self.hand.hit(3 * inward), "restore")
                        self.assertEqual(self.hand.hit(-2 * inward), "")
                        limit = 80 if time < 120 else 105
                        self.assertEqual(self.hand.hit(limit * inward), "")
                        img = self.hand.grab().toImage()
                        center = origin - QPointF(self.hand.pos())
                        for depth, solid in ((.5, True), (-.5, False)):
                            pos = (center + depth * inward) * img.devicePixelRatio()
                            pixel = img.pixelColor(int(pos.x()), int(pos.y()))
                            self.assertEqual(pixel.alpha() > 0, solid)

    def test_press_freezes_swing_and_click_restores_the_original_table(self):
        anchor = self.s.space.anchor
        self.s.set_hidden(True)
        for side in EDGES:
            self.s.preference("edge", side)
            self.advance(.02)
            w = self.hand
            pos = (w.space.anchor - QPointF(w.pos()) +
                   w.rotation.map(QPointF(0, -3)) * w.space.scale).toPoint()
            frame = w.actor.cacheKey()
            QTest.mousePress(w, Qt.LeftButton, pos=pos)
            self.advance(.57)
            self.assertEqual(w.actor.cacheKey(), frame)
            QTest.mouseRelease(w, Qt.LeftButton, pos=pos)
            self.assertEqual(self.visible(), [self.s.desk])
            self.assertEqual(self.s.space.anchor, anchor)
            self.s.set_hidden(True)
        QTest.mouseClick(self.hand, Qt.LeftButton, pos=QPoint(2, 2))
        self.assertTrue(self.s.show_hand)

    def test_tray_changes_side_in_place_and_click_through_keeps_recovery(self):
        t = Tray(self.s)
        t.show_action.trigger()
        self.assertEqual(self.hand.side, "bottom")
        for action in t.edges.actions():
            action.trigger()
            self.assertEqual(self.hand.side, action.data())
            self.assertEqual(self.visible(), [self.hand])
            self.assertEqual(Settings.load(self.path).edge, action.data())
        t.reduced.trigger()
        key = self.hand.actor.cacheKey()
        self.advance(.55)
        self.assertEqual(self.hand.actor.cacheKey(), key)
        t.passing.trigger()
        self.assertTrue(self.hand.windowFlags() & Qt.WindowTransparentForInput)
        self.s.action("restore")
        self.assertTrue(self.s.show_hand)
        t.activate(QSystemTrayIcon.Trigger)
        self.assertEqual(self.visible(), [self.s.desk])
        self.assertFalse(self.s.passthrough)

    def test_entering_fullscreen_dismisses_existing_menu_but_tray_stays_usable(self):
        tray = Tray(self.s)
        self.addCleanup(tray.menu.close)
        self.s.set_hidden(True)
        tray.menu.popup(QPoint(10, 10))
        self.advance(.1)
        self.assertTrue(self.s.menu_open)
        self.full = True
        self.advance(.4)
        self.assertFalse(tray.menu.isVisible())
        self.assertFalse(self.s.menu_open)
        self.assertEqual(self.visible(), [])
        # The user can still deliberately open Settings during fullscreen.
        tray.menu.popup(QPoint(10, 10))
        self.advance(.4)
        self.assertTrue(tray.menu.isVisible())
        tray.menu.close()
        self.full = False
        self.advance(.4)
        self.assertEqual(self.visible(), [self.hand])

    def test_manual_reduced_motion_route_survives_other_tray_changes(self):
        tray = Tray(self.s)
        desktop = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1280, 720))
        path = (desktop, QRectF(820, 620, 352, 80), 1.0)
        with (patch("src.roam.visible_windows", return_value=[]),
              patch.object(self.s, "_path_args", return_value=path),
              patch("src.session.QCursor") as cursor):
            cursor.pos.return_value = QPoint()
            tray.reduced.trigger()
            tray.bottom.trigger()
            self.advance(.3)
            self.assertEqual(self.s.phase, "away")
            next(a for a in tray.sizes.actions() if a.data() == 115).trigger()
            self.assertEqual(self.s.phase, "away")
            self.assertEqual(self.visible(), [self.s.desk, self.s.walker])
            self.assertEqual(self.s.walker.space.scale, self.s.space.scale)
            self.s.preference("percent", 85)
            self.s.preference("frequency", 10)
            for menu, expected in ((tray.sizes, 85), (tray.roam, 10)):
                self.assertEqual([a.data() for a in menu.actions() if a.isChecked()], [expected])
            self.assertTrue(tray.recall.isEnabled())
            tray.recall.trigger()
            self.advance(.03)
            self.assertEqual(self.s.phase, "home")
            self.assertEqual(self.visible(), [self.s.desk])

    def test_hide_during_patrol_or_a_round_leaves_no_other_sprite(self):
        # The offscreen plugin only provides 400 logical pixels at 200% DPI.
        # Supply enough runway for an actual patrol alongside the table.
        desktop = SimpleNamespace(availableGeometry=lambda: QRect(0, 0, 1280, 720))
        path = (desktop, QRectF(820, 620, 352, 80), 1.0)
        with (patch("src.roam.visible_windows", return_value=[]),
              patch.object(self.s, "_path_args", return_value=path)):
            self.assertTrue(self.s.leave("screen"))
            self.advance(.3)
            self.assertTrue(self.s.walker.isVisible())
            self.s.set_hidden(True)
            self.assertEqual(self.visible(), [self.hand])
            self.advance(1000)
            self.assertEqual(self.visible(), [self.hand])
        self.s.action("restore")
        self.s.action("cup")
        self.assertIsNotNone(self.s.behavior.game)
        self.s.set_hidden(True)
        self.assertIsNone(self.s.behavior.game)
        self.s.set_hidden(False)
        self.assertEqual(self.visible(), [self.s.desk])
        self.assertEqual(self.s.phase, "home")

    def test_old_and_invalid_settings_use_bottom(self):
        self.path.parent.mkdir(exist_ok=True)
        for data in ('{"percent": 85}', '{"edge":"elsewhere"}', '{"edge": []}'):
            self.path.write_text(data, encoding="utf-8")
            self.assertEqual(Settings.load(self.path).edge, "bottom")
