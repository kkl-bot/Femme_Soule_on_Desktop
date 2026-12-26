"""Exercise the multi-window planner without touching any real windows."""

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PySide6.QtCore import QPointF, QRectF

from src.layout import Layout, oriented_smoke
from src.layout import TABLE as DESK
from src.navigation import Body, Landing, RouteMap, SIDES, distance
from src.roam import Roamer
from src.windows import Window


WORK = QRectF(0, 0, 1280, 800)
TABLE = QRectF(820, 704, 352, 80)
FIRST = Window(11, QRectF(110, 240, 400, 400))
SECOND = Window(22, QRectF(658, 250, 380, 360))
FAR = QPointF(-5000, -5000)


def edge(scene, host, side):
    return next(p for p in scene.edges if p.host == host and p.side == side)


class PlannerTests(unittest.TestCase):
    def assert_safe_flight(self, jump, scene):
        self.assertIsNotNone(jump)
        end = jump.at(1)
        self.assertLess(distance(end.foot(scene.radius), jump.target.point), 1e-6)
        for i in range(101):
            body = jump.at(i / 100)
            space = Layout(body.foot(scene.radius), scene.scale, QRectF())
            bounds = space.global_rect(oriented_smoke(body.angle))
            inner = bounds.adjusted(1e-6, 1e-6, -1e-6, -1e-6)
            self.assertTrue(scene.work.contains(inner), (i, inner))
            self.assertFalse(scene.table.intersects(inner), (i, inner))

    def test_both_halves_of_split_background_edge_are_usable(self):
        host = Window(1, QRectF(80, 260, 1100, 300))
        dialog = Window(2, QRectF(380, 170, 240, 180), False)
        covered = Window(3, QRectF(110, 280, 1000, 240))
        scene = RouteMap(WORK, TABLE, 1, [dialog, host, covered])
        self.assertEqual({p.host for p in scene.edges}, {1})
        top = [p for p in scene.edges if p.side == "top"]
        self.assertEqual([(p.left, p.right) for p in top], [(152, 308), (692, 1108)])
        self.assertIn(top[1], scene.entry()[0])
        old = RouteMap(WORK, TABLE, 1, [host])
        original = Landing.near(edge(old, 1, "top"), QPointF(210, 260))
        self.assertEqual(scene.reattach(original, old).point, original.point)
        for x, path in [(220, top[0]), (790, top[1])]:
            target = scene.drop_target(QPointF(x, 260), Body(QPointF(x, 188), 0))
            self.assertEqual(target.path, path)
            self.assertEqual(target.point, QPointF(x, 260))

    def test_overhang_forces_inside_but_a_hidden_rim_never_becomes_a_route(self):
        host = Window(7, QRectF(250, 300, 400, 310))
        for height, expected in [(70, True), (105, False)]:
            blocker = Window(3, QRectF(220, 200, 480, height), False, True)
            scene = RouteMap(WORK, TABLE, 1, [blocker, host])
            top = [p for p in scene.edges if p.side == "top"]
            self.assertEqual(bool(top), expected)
            if top:
                self.assertTrue(top[0].inside)
                self.assertEqual(top[0].angle, 180)

    def test_turn_both_ways_at_every_corner_inside_and_out(self):
        work = QRectF(-1900, -300, 1800, 1200)
        for rect in (work, work.adjusted(400, 340, -400, -340)):
            for scale in (.75, 1, 1.5):
                scene = RouteMap(work, QRectF(), scale, [Window(13, rect)])
                for i, side in enumerate(SIDES):
                    for forward in (False, True):
                        with self.subTest(rect=rect, scale=scale, side=side, forward=forward):
                            at = Landing(edge(scene, 13, side), float(forward), forward)
                            jump = scene.turn(at)
                            self.assert_safe_flight(jump, scene)
                            self.assertEqual(jump.target.path.side, SIDES[(i + (1 if forward else -1)) % 4])
                            self.assertEqual(jump.target.forward, forward)
                            self.assertEqual(jump.target.fraction, float(not forward))

    def test_maximized_corner_can_clear_the_desk_in_both_directions(self):
        for percent in (75, 100, 125, 150):
            layout = Layout.on_screen(WORK.toRect(), percent)
            scene = RouteMap(WORK, layout.global_rect(DESK), layout.scale, [Window(7, WORK)])
            for side, forward in (("right", True), ("bottom", False)):
                with self.subTest(percent=percent, side=side):
                    path = edge(scene, 7, side)
                    jump = scene.turn(Landing(path, float(forward), forward))
                    self.assert_safe_flight(jump, scene)
                    self.assertEqual(jump.target.path.side, "bottom" if forward else "right")

    def test_wall_blocks_even_a_manual_jump_and_a_table_blocks_the_middle(self):
        wall = Window(90, QRectF(570, 0, 40, 800), False, True)
        scene = RouteMap(WORK, TABLE, 1, [wall, FIRST, SECOND])
        at = Landing(edge(scene, 11, "top"), .5, True)
        self.assertIsNone(scene.jump_to_window(at, [], manual=True))
        scene = RouteMap(WORK, wall.rect, 1, [FIRST, SECOND])
        self.assertIsNone(scene.jump_to_window(at, [], manual=True))

    def test_magnetic_drop_falling_and_table_recall(self):
        scene = RouteMap(WORK, TABLE, 1, [FIRST, SECOND])
        for cursor, host, side in [
            (QPointF(245, 80), 11, "top"), (QPointF(660, 340), 22, "left"),
            (QPointF(870, 248), 22, "top"), (QPointF(245, 758), None, "top"),
        ]:
            target = scene.drop_target(cursor, Body(cursor - QPointF(0, 32), 0))
            self.assertEqual((target.path.host, target.path.side), (host, side))
        self.assertIsNone(scene.drop_target(TABLE.center(), Body(TABLE.center(), 0)))
        empty = RouteMap(WORK, TABLE, 1, [])
        self.assertEqual(empty.drop_target(QPointF(335, 100), Body(QPointF(335, 72), 0)).point,
                         QPointF(335, 800))

    def test_jump_prefers_an_unvisited_neighbour_and_checks_the_full_arc(self):
        third = Window(33, QRectF(615, 270, 274, 300))
        second = Window(22, QRectF(930, 255, 235, 310))
        scene = RouteMap(WORK, TABLE, 1, [FIRST, third, second])
        at = Landing(edge(scene, 11, "top"), 1., True)
        jump = scene.jump_to_window(at, [])
        self.assert_safe_flight(jump, scene)
        self.assertEqual(jump.target.path.host, 33)
        recent = [(33, side) for side in SIDES]
        jump = scene.jump_to_window(at, recent, manual=True)
        self.assert_safe_flight(jump, scene)
        self.assertEqual(jump.target.path.host, 22)
        chord = (jump.start.center + jump.end.center) / 2
        self.assertLess(jump.at(.5).center.y(), chord.y())


class TravelTests(unittest.TestCase):
    def setUp(self):
        self.screen = SimpleNamespace(availableGeometry=lambda: WORK)
        self.frames = self.enterContext(patch("src.roam.visible_windows", return_value=[FIRST, SECOND]))
        self.r = Roamer(SimpleNamespace(choice=lambda paths: paths[0], random=lambda: .1))
        self.args = (self.screen, TABLE, 1.)
        self.assertTrue(self.r.start(*self.args, "window"))

    def test_auto_jump_lands_on_background_and_follows_it_without_a_z_order_change(self):
        r = self.r
        self.frames.assert_called_with(self.screen, include_background=True)
        for _ in range(150):
            r.step(.04, FAR)
            if r.flying:
                break
        self.assertTrue(r.flying)
        start = r.point
        r.step(.2, FAR)
        mid = r.point
        self.assertNotEqual(start, mid)
        self.assertGreater(r.pose(5).airborne, 0)
        r.step(1., FAR)
        self.assertFalse(r.flying)
        self.assertEqual(r.host, 22)
        self.assertNotEqual(mid, r.point)
        landing = r.point
        self.frames.return_value = [FIRST, Window(22, SECOND.rect.translated(33, -27))]
        self.assertTrue(r.refresh(*self.args))
        self.assertEqual(r.host, 22)
        self.assertEqual(r.point, landing + QPointF(33, -27))

    def test_target_moves_then_closes_in_flight(self):
        r = self.r
        self.assertTrue(r.jump())
        r.step(.15, FAR)
        current = r.point
        self.frames.return_value = [FIRST, Window(22, SECOND.rect.translated(45, 0))]
        self.assertTrue(r.refresh(*self.args))
        self.assertLess(distance(r.point, current), 1e-5)
        r.step(.15, FAR)
        self.frames.return_value = [FIRST]
        self.assertTrue(r.refresh(*self.args))
        r.step(1., FAR)
        self.assertFalse(r.flying)
        self.assertEqual(r.host, 11)
        self.assertEqual(r.point.y(), FIRST.rect.top())
        self.frames.return_value = []
        self.assertTrue(r.refresh(*self.args))
        self.assertIsNone(r.host)
        self.assertEqual(r.point.y(), WORK.bottom())

    def test_screen_mode_stays_on_the_floor_and_drag_can_switch_modes(self):
        r = self.r
        self.assertTrue(r.start(*self.args, "screen"))
        for _ in range(300):
            r.step(.05, FAR)
            self.assertFalse(r.flying)
            self.assertIsNone(r.host)
        scene = r.scan(*self.args)
        offset = QPointF(10, -46)
        press, cursor = r.point + offset, QPointF(768, 207)
        held, target = r.aim(scene, press, cursor)
        self.assertEqual(held.foot(scene.radius) + offset, cursor)
        self.assertEqual(target.path.host, 22)
        r.drop(scene, held, target)
        r.step(1, FAR)
        self.assertEqual(r.host, 22)
        held, target = r.aim(scene, r.point + offset, QPointF(-500, 1050))
        self.assertEqual(held.center, QPointF(72, 728))
        self.assertIsNone(target.path.host)
        r.drop(scene, held, target, animate=False)
        self.assertFalse(r.flying)
        self.assertEqual(r.point, QPointF(72, 800))
        self.assertTrue(r.refresh(*self.args))
        self.assertIsNone(r.host)

    def test_single_window_walk_turns_and_hover_does_not_accumulate_motion(self):
        r = self.r
        self.frames.return_value = [FIRST]
        r.refresh(*self.args)
        start = r.point
        for _ in range(180):
            r.step(.04, start - QPointF(0, 55))
        self.assertEqual(r.point, start)
        for _ in range(130):
            r.step(.04, FAR)
        self.assertEqual(r.pose(7).angle, 90)
        self.assertEqual(r.point.x(), FIRST.rect.right())
        before = r.point
        r.reverse()
        self.assertLess(r.step(.04, FAR).y(), before.y())
