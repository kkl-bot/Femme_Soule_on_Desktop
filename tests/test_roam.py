"""Deterministic edge tests. No focus changes or external window manipulation."""

from random import Random
import unittest
from unittest.mock import Mock, patch

from PySide6.QtCore import QPointF, QRectF

from src import windows
from src.roam import Path, RoamClock, Roamer, routes, safe_path
from src.windows import Window


class ClockTests(unittest.TestCase):
    def test_first_roll_and_no_catch_up(self):
        rng = Mock()
        rng.random.side_effect = [0.2, 0.19, 0.11, 0.09]
        clock = RoamClock(0, rng)
        self.assertFalse(clock.due(179.99))
        self.assertFalse(clock.due(180))
        self.assertFalse(clock.due(239.99))
        self.assertTrue(clock.due(240))
        self.assertFalse(clock.due(900, 0.1))
        self.assertFalse(clock.due(901, 0.1))
        self.assertTrue(clock.due(960, 0.1))
        self.assertFalse(clock.due(1020, 0))
        self.assertEqual(rng.random.call_count, 4)

    def test_cooldown_and_quiet_period_both_apply(self):
        clock = RoamClock(0)
        clock.returned(220)
        clock.reset(300)
        self.assertFalse(clock.due(819, 1))
        self.assertTrue(clock.due(820, 1))
        clock.returned(900)
        clock.reset(1450)
        self.assertFalse(clock.due(1500, 1))
        self.assertTrue(clock.due(1630, 1))


class GeometryTests(unittest.TestCase):
    work = QRectF(0, 0, 1200, 760)
    table = QRectF(800, 670, 352, 80)

    def test_all_scales_allow_smoke_without_contacting_table(self):
        for percent in range(75, 151, 5):
            s = percent / 100
            path = safe_path(self.work, self.table, s, [])
            self.assertEqual(path, Path(72 * s, 800 - 72 * s, 760, None))
            for x in (path.left, path.right):
                smoke = QRectF(x - 72 * s, path.y - 144 * s, 144 * s, 144 * s)
                self.assertTrue(self.work.contains(smoke))
                # Recombining fractional endpoints can yield 800.0000000000001.
                self.assertAlmostEqual(self.table.intersected(smoke).width(), 0)

    def test_host_needs_smoke_and_minimum_motion_space(self):
        enough = Window(1, QRectF(0, 216, 264, 60))
        self.assertEqual(safe_path(self.work, self.table, 1.5, [], enough),
                         Path(108, 156, 216, 1))
        for rect in (QRectF(0, 215, 264, 60), QRectF(0, 216, 263, 60),
                     QRectF(-40, 216, 300, 60), QRectF(60, 760, 600, 90)):
            self.assertIsNone(safe_path(self.work, self.table, 1.5, [], Window(1, rect)))

    def test_visible_intervals_and_z_order(self):
        little = Window(1, QRectF(30, 400, 300, 150), False)
        other = Window(2, QRectF(200, 420, 220, 180))
        hidden = Window(3, QRectF(70, 420, 270, 110))
        large = Window(4, QRectF(80, 445, 950, 315))
        behind = Window(5, QRectF(0, 0, 1200, 760))
        result = routes(self.work, self.table, 1, [little, other, hidden, large, behind])
        self.assertEqual(result, {
            4: Path(492, 958, 445, 4),
            None: Path(72, 728, 760, None),
        })
        self.assertNotIn(4, routes(self.work, self.table, 1, [behind, large]))
        # A higher frame with the same top row also occludes a host.
        self.assertNotIn(3, routes(self.work, self.table, 1, [other, hidden]))

    def test_topmost_blocker_can_remove_screen_route(self):
        blocker = Window(30, QRectF(0, 560, 755, 200), False, True)
        self.assertEqual(routes(self.work, self.table, 1, [blocker]), {})

    def test_negative_monitor_origin_and_mixed_dpi(self):
        display = windows._Display(1, QRectF(-2880, -480, 2880, 1800),
                                   QRectF(-2880, -480, 1920, 1200), 1.5)
        self.assertEqual(display.to_logical(QRectF(-2580, -30, 600, 450)),
                         QRectF(-2680, -180, 400, 300))

    def test_fullscreen_uses_monitor_not_work_area(self):
        physical = QRectF(0, 0, 2400, 1600)
        display = windows._Display(1, physical, QRectF(0, 0, 1200, 800), 2)
        with (patch.object(windows, "_display", return_value=display),
              patch.object(windows, "_foreground", return_value=2, create=True),
              patch.object(windows, "_bounds", return_value=None) as frame):
            self.assertFalse(windows.is_fullscreen(None))
            frame.return_value = QRectF(0, 0, 2400, 1520)
            self.assertFalse(windows.is_fullscreen(None))
            frame.return_value = physical
            self.assertTrue(windows.is_fullscreen(None))


class MotionTests(unittest.TestCase):
    def setUp(self):
        self.screen = Mock()
        self.screen.availableGeometry.return_value = QRectF(0, 0, 1200, 800)
        self.table = QRectF(850, 710, 352, 80)
        self.roamer = Roamer(Random(5))
        self.frames = self.enterContext(patch("src.roam.visible_windows"))
        self.frames.return_value = [Window(7, QRectF(100, 200, 384, 200))]

    def test_follow_translate_resize_close_and_no_safe_fallback(self):
        r = self.roamer
        self.assertTrue(r.start(self.screen, self.table, 1, "window"))
        self.assertEqual(r.host, 7)
        progress = (r.point.x() - 172) / 240
        self.frames.return_value = [Window(7, QRectF(200, 300, 264, 200))]
        self.assertTrue(r.refresh(self.screen, self.table, 1.5))
        self.assertAlmostEqual(r.point.x(), 308 + progress * 48)
        self.assertEqual(r.point.y(), 300)
        self.frames.return_value = []
        self.assertTrue(r.refresh(self.screen, self.table, 1.5))
        self.assertIsNone(r.host)
        self.assertEqual(r.point.y(), 800)
        self.screen.availableGeometry.return_value = QRectF(0, 0, 260, 235)
        self.assertFalse(r.refresh(self.screen, self.table, 1.5))

    def test_wait_near_cursor_then_reflect_at_endpoints(self):
        rng = Mock()
        rng.choice.side_effect = lambda paths: paths[0]
        rng.random.return_value = 0
        r = Roamer(rng)
        self.assertTrue(r.start(self.screen, self.table, 1, "window"))
        far = QPointF()
        self.assertEqual(r.step(1, far), QPointF(220, 200))
        self.assertTrue(r.pose(1).facing_right)
        self.assertAlmostEqual(r.pose(.57).dip, 2.8)
        self.assertEqual(r.step(1, QPointF(250, 115)), QPointF(220, 200))
        self.assertAlmostEqual(r.pose(.57).dip, .4)
        self.assertEqual(r.step(4, far), QPointF(412, 200))
        self.assertFalse(r.pose(6).facing_right)
        self.assertEqual(r.step(2.5, far), QPointF(292, 200))
        self.assertEqual(r.step(32.5, far), QPointF(172, 200))
        self.assertTrue(r.pose(41).facing_right)

    def test_every_stride_uses_all_three_drawings_with_no_repeated_entrance(self):
        r = self.roamer
        self.assertTrue(r.start(self.screen, self.table, 1, "window"))
        for age in (0, .08, .17, .249):
            self.assertEqual(r.pose(age).sample, age)
            self.assertEqual(r.pose(age).dip, 0)
        r.step(.24, QPointF())
        for cycle in range(47):
            start = .25 + .64 * cycle
            poses = [r.pose(start + .16 * i) for i in range(4)]
            self.assertEqual([p.sample for p in poses], [.08, 0, .08, .17])
            self.assertTrue(all(0 <= p.dip <= 2.8 for p in poses))

    def test_route_coin_flip_and_window_fallback(self):
        rng = Mock()
        rng.random.side_effect = [0.49, 0, 0.5, 0, 0]
        rng.choice.side_effect = lambda paths: paths[0]
        r = Roamer(rng)
        self.assertTrue(r.start(self.screen, self.table, 1))
        self.assertEqual(r.host, 7)
        self.assertTrue(r.start(self.screen, self.table, 1))
        self.assertIsNone(r.host)
        self.frames.return_value = []
        self.assertTrue(r.start(self.screen, self.table, 1, "window"))
        self.assertIsNone(r.host)
