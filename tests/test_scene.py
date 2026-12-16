"""Widget-level input, anchoring and rendering regressions."""

import os
from pathlib import Path
import unittest
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.animations import IDLE_POSES
from src.assets import Assets, DEFAULT_ROOT
from src.cards import Cards, PINK
from src.drinks import FORTUNES
from src.drinks import MENU
from src.layout import ACTOR, TABLE, Layout, glass, opaque
from src.session import Session
from src.settings import Settings
from src.table import BOTTLE, COASTER
from src.tray import Tray


class LayoutTests(unittest.TestCase):
    def test_full_order_panel_fits_on_small_work_areas_without_moving_the_table(self):
        for width, height in [(800, 600), (640, 480), (360, 600), (1280, 520)]:
            area = QRect(-200, 70, width, height)
            anchor = Layout.on_screen(area, 100).anchor
            last_scale = 0
            for percent in range(75, 151, 5):
                space = Layout.on_screen(area, percent)
                self.assertGreaterEqual(space.scale, last_scale)
                last_scale = space.scale
                self.assertEqual(space.anchor, anchor)
                self.assertTrue(area.contains(space.bounds(space.order.adjusted(-2, -2, 2, 5))))
                self.assertTrue(area.contains(space.bounds(TABLE)))

    def test_anchor_and_glass_alignment_at_all_scales(self):
        for area in [QRect(0, 0, 1920, 1040), QRect(-1280, 50, 1280, 720), QRect(80, -800, 700, 760)]:
            anchor = Layout.on_screen(area, 100).anchor
            for percent in range(75, 151, 5):
                s = Layout.on_screen(area, percent)
                self.assertEqual(s.anchor, anchor)
                table = s.global_rect(TABLE)
                self.assertAlmostEqual(table.width(), 352 * s.scale)
                self.assertAlmostEqual(table.height(), 80 * s.scale)
                self.assertAlmostEqual(s.global_rect(ACTOR).bottom(), table.top() + 68*s.scale)
                self.assertTrue(area.contains(s.bounds(s.order)))
                for x in (-48, 0, 48):
                    cup = s.global_rect(glass(x))
                    self.assertAlmostEqual(cup.width(), 32 * s.scale)
                    self.assertAlmostEqual(cup.height(), 40 * s.scale)
                    self.assertAlmostEqual(cup.bottom(), table.top() + 62*s.scale)
                    self.assertAlmostEqual(cup.center().x(), anchor.x()+x*s.scale)
                    self.assertAlmostEqual(s.inverse(cup.center()).x(), x)
                    self.assertAlmostEqual(s.inverse(cup.center()).y(), -38)

    def test_settings_reject_corrupt_data_and_keep_only_valid_fields(self):
        path = Path("tmp") / f"settings-{uuid4().hex}.json"
        self.addCleanup(path.unlink, missing_ok=True)
        path.parent.mkdir(exist_ok=True)
        for content in ("[1]", "{", "null", '{"percent": 155, "frequency": true, "remember": 0}'):
            path.write_text(content)
            self.assertEqual(Settings.load(path), Settings())
        s = Settings(85, 10, True)
        s.close_shop("吞下痛苦")
        s.save(path)
        loaded = Settings.load(path)
        self.assertEqual(loaded, s)
        self.assertEqual(loaded.take_coaster(), "吞下痛苦")
        self.assertIsNone(loaded.take_coaster())


@unittest.skipUnless(DEFAULT_ROOT.is_dir(), "Requires local artwork in assets/")
class InputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("Interactive widget tests only run on the offscreen platform")
        cls.assets = Assets()

    def setUp(self):
        self.t = 0
        self.path = Path("tmp") / f"ui-{uuid4().hex}.json"
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.s = Session(self.assets, self.path, clock=lambda: self.t, fullscreen=lambda _: False)
        self.addCleanup(self.s.stop)
        self.desk, self.b = self.s.desk, self.s.behavior
        self.advance(0)

    def advance(self, seconds):
        self.t += seconds
        self.s.refresh()
        self.app.processEvents()

    def pos(self, x, y):
        absolute = self.s.space.anchor + QPointF(x, y) * self.s.space.scale
        return absolute.toPoint() - self.desk.pos()

    def click(self, x, y):
        QTest.mouseClick(self.desk, Qt.LeftButton, pos=self.pos(x, y))
        self.app.processEvents()

    def button(self, name):
        p = self.desk.buttons[name].center()
        self.click(p.x(), p.y())

    def test_hourglass_and_double_poke_in_all_desk_poses(self):
        for pose in sum(IDLE_POSES, ()):
            with self.subTest(pose=pose):
                self.b._idle.hold(pose, self.t)
                self.advance(.05)
                self.assertEqual(self.desk.hit(QPointF(-103, -37)), "bell")
                point = {"Standby_C01": (46, -79), "Standby_C07": (-9, -95)}.get(pose, (0, -143))
                self.assertEqual(self.desk.hit(QPointF(*point)), "head")
                self.click(*point)
                self.assertEqual(self.b.mode, "pet")
                self.advance(.22)
                self.click(*point)
                self.assertEqual(self.b.mode, "idle")
                self.assertNotEqual(self.b.clip, pose)
                self.assertEqual(self.b.clip_started, self.t)
                self.assertTrue(self.b.loop)

    def test_pink_heart_renders_without_emoji_fonts(self):
        dream = next(line for line in FORTUNES if line.startswith("梦签"))
        for scale in (.75, 1, 1.5):
            image = QImage(300, 50, QImage.Format_ARGB32)
            image.fill(Qt.transparent)
            with QPainter(image) as painter:
                painter.scale(scale, scale)
                painter.translate(99, 236)
                Cards(painter, "", {}).serving_line(dream)
            pink = QColor(PINK).rgb()
            self.assertTrue(any(image.pixel(x, y) == pink for x in range(int(178*scale))
                                for y in range(int(29*scale))))

    def test_menu_and_hidden_tray_reset_only_the_buzz(self):
        tray = Tray(self.s)
        self.click(-103, -37)
        self.button("soda")
        self.advance(1)
        self.click(-103, -37)
        self.button("page:luck")
        self.button("dice")
        self.assertEqual(self.b.buzz.value, 10)
        self.assertIn("10/20", tray.reset_buzz.text())
        self.button("cancel")
        self.click(-103, -37)
        self.button("reset_buzz")
        self.assertEqual(self.b.buzz.value, 0)
        self.assertFalse(tray.reset_buzz.isEnabled())
        self.button("page:luck")
        self.button("coin")
        self.s.set_hidden(True)
        self.assertEqual(Settings.load(self.path).buzz["value"], 5)
        tray.reset_buzz.trigger()
        self.assertTrue(self.s.show_hand)
        self.assertEqual(self.b.buzz.value, 0)
        self.assertIsNone(Settings.load(self.path).buzz)
        self.assertEqual(self.b.remaining(self.t), 1499)

    def test_stamp_and_bottle_hit_areas_leave_the_three_glasses_clear(self):
        table = self.desk.tabletop
        for scale, stamp in zip((75, 100, 150), ("吞下痛苦", "畏惧痛苦", "没理由")):
            self.s.preference("percent", scale)
            self.click(-103, -37)
            self.button("rose")
            self.advance(2.1)
            self.button(stamp)
            self.assertIs(table.bottle, self.assets.bottle(17))
            self.assertEqual(table.stamp, stamp)
            self.assertEqual(self.desk.hit(COASTER), "table")
            self.assertTrue(table.hit(BOTTLE.center()))
            self.assertFalse(table.hit(BOTTLE.topLeft()))
            self.click(0, -38)
            self.assertIsNone(table.bottle)
            self.assertEqual(table.stamp, stamp)
            self.advance(2)
            for slot, x in enumerate((-48, 0, 48)):
                self.assertEqual(self.desk.hit(QPointF(x, -38)), f"pick{slot}")
            self.button("cancel")
            self.assertIs(table.bottle, self.assets.bottle(17))

    def test_sand_follows_elapsed_time_and_freezes_during_pause(self):
        table = self.desk.tabletop
        original = table.counter
        self.click(-103, -37)
        self.button("soda")
        self.advance(1)
        start = table.counter
        self.assertNotEqual(start, original)
        self.assertEqual(self.desk.hit(QPointF(-103, -37)), "bell")
        self.advance(749)
        self.button("pause")
        half = table.counter
        self.assertNotEqual(start, half)
        self.advance(21)
        self.assertIs(table.counter, half)
        self.s.set_hidden(True)
        self.advance(100)
        self.s.set_hidden(False)
        self.advance(.1)
        self.assertIs(table.counter, half)
        self.button("resume")
        self.advance(750)
        done = table.counter
        self.assertNotEqual(half, done)
        self.assertLess(start.pixelColor(73, 55).red(), done.pixelColor(73, 55).red())
        self.assertGreater(start.pixelColor(73, 36).red(), done.pixelColor(73, 36).red())
        self.button("star")
        self.assertEqual(table.counter, original)

    def test_drink_tabs_and_click_targets_at_all_sizes(self):
        for size in (75, 100, 150):
            self.s.preference("percent", size)
            for page in ("luck", "special"):
                for item in MENU[page]:
                    with self.subTest(size=size, drink=item.key):
                        self.advance(.05)
                        self.click(-103, -37)
                        self.assertIn("rose", self.desk.buttons)
                        self.button("page:" + page)
                        self.assertNotIn("rose", self.desk.buttons)
                        self.assertEqual(self.b.page, page)
                        self.button(item.key)
                        self.assertEqual(self.b.drink.key, item.key)
                        self.assertIs(self.desk.tabletop.bottle, self.assets.bottle(item.bottle))
                        self.assertNotIn("again", self.desk.buttons)
                        self.assertNotEqual(self.desk.hit(QPointF(0, -38)), "cup")
                        self.button("cancel")
                        self.assertEqual(self.b.mode, "idle")

    def test_wake_with_an_opaque_pixel_then_replay_and_escape(self):
        self.click(0, -93)
        self.button("page:special")
        self.button("nap")
        self.advance(4)
        self.assertEqual(self.b.clip, "Standby_C07")
        self.assertIn("wake", self.desk.buttons)
        self.assertEqual(self.desk.hit(QPointF(-9, -95)), "wake")
        self.assertEqual(self.desk.hit(QPointF(-140, -145)), "")
        self.click(-9, -95)
        self.assertEqual(self.b.clip, "Standby_B02")
        self.advance(1.2)
        self.button("again")
        self.assertEqual(self.b.clip, "Drink_C1")
        QTest.keyClick(self.desk, Qt.Key_Escape)
        self.advance(.05)
        self.assertEqual(self.b.mode, "idle")

    def test_holding_grab_before_toss_is_a_false_start(self):
        self.click(0, -93)
        self.button("page:special")
        self.button("catch")
        self.advance(self.b.drink.step.duration - .12)
        pos = self.desk.buttons["grab"].center()
        point = self.pos(pos.x(), pos.y())
        QTest.mousePress(self.desk, Qt.LeftButton, pos=point)
        self.advance(.25)
        self.assertEqual(self.b.drink.step.cue, "flying")
        self.assertEqual(self.b.clip, "Standby_A07")
        QTest.mouseRelease(self.desk, Qt.LeftButton, pos=point)
        self.assertIn("接早", self.b.message)
        self.assertEqual(self.b.clip, "Result_C")

    def test_reaction_time_excludes_hold_and_cancelled_drag(self):
        # A real monotonic clock can be weeks past its origin.
        self.s.settings.frequency = 0
        self.advance(2718231.054)
        self.click(-103, -37)
        self.button("page:special")
        self.button("catch")
        pos = self.desk.buttons["grab"].center()
        point = self.pos(pos.x(), pos.y())
        QTest.mousePress(self.desk, Qt.LeftButton, pos=point)
        QTest.mouseMove(self.desk, point + QPoint(9, 0))
        QTest.mouseRelease(self.desk, Qt.LeftButton, pos=point)
        self.assertEqual(self.b.drink.step.cue, "ready")
        self.advance(self.b.drink.step.duration + .211)
        QTest.mousePress(self.desk, Qt.LeftButton, pos=point)
        self.advance(.157)
        QTest.mouseRelease(self.desk, Qt.LeftButton, pos=point)
        self.assertIn("211 毫秒", self.b.message)

    def test_catch_button_survives_cue_and_reduced_motion_holds_photo(self):
        self.click(0, -93)
        self.button("page:special")
        self.button("catch")
        target = self.desk.buttons["grab"]
        self.advance(self.b.drink.step.duration+.3)
        self.assertEqual(self.b.drink.step.cue, "flying")
        self.assertEqual(self.b.clip, "Standby_A07")
        self.assertEqual(self.desk.buttons["grab"], target)
        self.button("grab")
        self.assertIn("300", self.b.message)
        self.assertEqual(self.b.clip, "Drink_B2")
        self.button("cancel")
        self.s.preference("reduced", True)
        self.advance(.05)
        self.click(-103, -37)
        self.button("page:special")
        self.button("photo")
        self.advance(1.5)
        pose = self.desk.actor
        self.assertEqual(self.desk.indicator, 3)
        self.advance(1)
        self.assertEqual(self.desk.indicator, 2)
        self.assertEqual(pose, self.desk.actor)
        self.advance(2)
        self.assertEqual(self.desk.actor, self.assets.frame("Drink_C2", 4.33))
        self.assertNotEqual(pose, self.desk.actor)
        self.button("cancel")
        self.assertEqual(self.b.mode, "idle")

    def test_cups_at_each_size_then_reveal(self):
        for i, size in enumerate((75, 100, 150)):
            self.s.preference("percent", size)
            self.advance(.1)
            self.click(0, -38)
            self.assertEqual(self.b.game.phase, "show")
            self.click(-48, -38)
            self.assertIsNone(self.b.game.player)
            self.advance(2.1)
            self.click((i-1)*48, -38)
            self.click(0, -38)
            self.assertEqual(self.b.game.player, i)
            self.assertNotEqual(self.b.game.partner, i)
            animation = self.b.game.performance
            self.assertEqual(self.b.clip, animation.cheers)
            self.advance(animation.phases[0][1] + .1)
            self.assertEqual(self.b.clip, animation.drink)
            self.assertFalse(self.desk.cups)
            self.advance(animation.phases[1][1] - animation.phases[0][1])
            self.assertEqual(self.b.clip, animation.result)
            self.advance(animation.phases[2][1] - animation.phases[1][1])
            self.assertEqual(self.b.mode, "idle")

    def test_transparency_press_release_and_drag(self):
        self.assertFalse(opaque(self.assets.cup, glass(), QPointF(-15, -57)))
        self.assertEqual(self.desk.hit(QPointF(-112, -170)), "")
        self.assertEqual(self.desk.hit(QPointF(0, -187)), "")
        initial = self.desk.pos()
        start = self.pos(0, -143)
        QTest.mousePress(self.desk, Qt.LeftButton, pos=start)
        QTest.mouseRelease(self.desk, Qt.LeftButton, pos=self.pos(0, -93))
        self.assertEqual(self.b.mode, "idle")
        QTest.mousePress(self.desk, Qt.LeftButton, pos=start)
        QTest.mouseMove(self.desk, start+QPoint(7, 0))
        QTest.mouseRelease(self.desk, Qt.LeftButton, pos=start)
        self.assertEqual(self.b.mode, "idle")
        self.assertEqual(initial, self.desk.pos())
        self.click(0, -143)
        self.assertEqual(self.b.mode, "pet")
        self.advance(1.5)
        self.click(0, -143)
        self.advance(.6)
        self.assertEqual(self.b.mode, "idle")

    def test_collect_after_reveal_preserves_outcome(self):
        self.click(0, -38)
        self.advance(2)
        self.click(-48, -38)
        game = self.b.game
        won = game.won
        self.assertEqual(len(self.desk.cups), 3)
        self.advance(1.04)
        self.assertFalse(self.desk.cups)
        self.assertNotIn("collect", self.desk.buttons)
        self.advance(game.remaining(self.t) + .05)
        self.button("collect")
        self.assertEqual(game.won, won)
        self.assertEqual(game.phase, "done")
        self.assertIsNone(self.b.game)
        self.assertEqual(self.desk.hit(QPointF(0, -38)), "cup")

    def test_reduced_motion_holds_the_same_pose_across_idle_transitions(self):
        self.s.preference("reduced", True)
        pose = self.desk.actor
        for _ in range(15):
            self.advance(1.05)
            self.assertEqual(self.desk.actor, pose)
        self.s.preference("reduced", False)
        active = set()
        for _ in range(6):
            self.advance(.4)
            active.add(self.desk.actor.cacheKey())
        self.assertGreater(len(active), 1)

    def test_return_to_sitting_does_not_start_a_new_timer_on_expiry(self):
        self.click(0, -93)
        self.button("soda")
        self.advance(1499.9)
        self.click(-103, -37)
        pos = self.desk.buttons["soda"].center()
        point = self.pos(pos.x(), pos.y())
        QTest.mousePress(self.desk, Qt.LeftButton, pos=point)
        self.advance(.2)
        QTest.mouseRelease(self.desk, Qt.LeftButton, pos=point)
        self.advance(.01)
        self.assertEqual((self.b.mode, self.b.timer), ("sit", "done"))
        self.assertIn("star", self.desk.buttons)
        self.click(-103, -37)
        self.button("soda")
        self.assertEqual(self.b.timer, "running")

    def test_order_timer_close_and_escape(self):
        self.click(0, -93)
        self.assertEqual(self.b.mode, "order")
        QTest.keyClick(self.desk, Qt.Key_Escape)
        self.advance(.1)
        self.assertEqual(self.b.mode, "idle")
        self.click(0, -93)
        self.button("soda")
        self.advance(1)
        self.button("pause")
        self.assertEqual(self.b.timer, "paused")
        self.button("resume")
        self.button("end")
        self.click(0, -93)
        self.button("tea")
        self.button("cancel")
        self.assertEqual(self.b.mode, "idle")
        self.click(0, -38)
        QTest.keyClick(self.desk, Qt.Key_Escape)
        self.assertIsNone(self.b.game)

    def test_tray_commands_and_persistence(self):
        tray = Tray(self.s)
        self.assertEqual(self.desk.windowTitle(), "万魔殿")
        self.assertEqual(tray.icon.toolTip(), "万魔殿 · 桌角小酒馆\n左键隐藏酒桌，右键设置")
        self.assertIn("离开万魔殿", [action.text() for action in tray.menu.actions()])
        tray.sizes.actions()[0].trigger()
        self.assertEqual(self.s.settings.percent, 75)
        tray.roam.actions()[1].trigger()
        self.assertEqual(self.s.settings.frequency, 10)
        tray.reduced.trigger()
        tray.memory.trigger()
        self.assertEqual(Settings.load(self.path), Settings(75, 10, True, False))
        tray.passing.trigger()
        self.assertTrue(self.s.passthrough)
        tray.passing.trigger()
        self.assertFalse(self.s.passthrough)
        tray.show_action.trigger()
        self.assertTrue(self.s.hidden)
        tray.show_action.trigger()
        self.assertFalse(self.s.hidden)
        tray.order.trigger()
        self.assertEqual(self.b.mode, "order")


if __name__ == "__main__":
    unittest.main()
