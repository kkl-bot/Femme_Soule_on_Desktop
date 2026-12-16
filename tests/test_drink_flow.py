"""The bar's public actions, independent of Qt and individual drink mechanics."""

from random import Random
import unittest

from src.animations import CLIP_MS
from src.behavior import Behavior


PAGES = {
    "regular": ("soda", "rose", "tea"),
    "luck": ("coin", "dice", "fortune"),
    "special": ("mint", "catch", "nap", "photo"),
}
EXTRAS = [(page, key) for page in ("luck", "special") for key in PAGES[page]]


class DrinkFlowTests(unittest.TestCase):
    def menu(self, b, now):
        self.assertTrue(b.action("bell", now))
        self.assertEqual((b.mode, b.page), ("order", "regular"))

    def order_extra(self, b, page, key, now):
        self.menu(b, now)
        self.assertTrue(b.action("page:" + page, now))
        self.assertTrue(b.action(key, now))
        self.assertEqual(b.mode, "drink")
        self.assertEqual(b.drink.key, key)
        self.assertIn(b.clip, CLIP_MS)

    def test_switching_pages_renews_the_eight_second_deadline(self):
        b = Behavior(0)
        self.menu(b, 0)
        for now, page in ((7, "luck"), (14, "special"), (21, "regular")):
            self.assertTrue(b.action("page:" + page, now))
            self.assertEqual((b.mode, b.page), ("order", page))
            self.assertFalse(b.can_roam)
        b.tick(28.999)
        self.assertEqual(b.mode, "order")
        self.assertFalse(b.action("soda", 29))
        self.assertEqual((b.mode, b.timer), ("idle", "off"))
        self.assertTrue(b.can_roam)

    def test_only_the_visible_page_accepts_orders(self):
        b = Behavior(0)
        self.menu(b, 0)
        for page in PAGES:
            if page != "regular":
                self.assertTrue(b.action("page:" + page, 0))
            for other, keys in PAGES.items():
                if page == other:
                    continue
                for key in keys:
                    with self.subTest(page=page, rejected=key):
                        self.assertFalse(b.action(key, 0))
                        self.assertEqual((b.mode, b.page), ("order", page))
                        self.assertIsNone(b.drink)
        self.assertTrue(b.action("cancel", 1))
        self.menu(b, 2)

    def test_regular_drinks_still_work_after_switching_back(self):
        for key, expected in (("soda", "accept"), ("rose", "cheers"), ("tea", "close")):
            with self.subTest(key=key):
                b = Behavior(0)
                self.menu(b, 0)
                self.assertTrue(b.action("page:special", 1))
                self.assertTrue(b.action("page:regular", 2))
                self.assertTrue(b.action(key, 3))
                self.assertEqual(b.mode, expected)
                self.assertIsNone(b.drink)

    def test_drinks_exclude_new_orders_and_games_until_cancelled(self):
        for page, key in EXTRAS:
            with self.subTest(key=key):
                b = Behavior(0, Random(42))
                self.assertFalse(b.action(key, 0))
                self.order_extra(b, page, key, 0)
                for blocked in ("bell", "cup", "page:regular", "tea"):
                    self.assertFalse(b.action(blocked, 0))
                self.assertFalse(b.can_roam)
                self.assertIsNone(b.game)
                self.assertEqual(b.drink.key, key)
                self.assertTrue(b.action("cancel", 0))
                self.assertIsNone(b.drink)
                self.assertTrue(b.can_roam)
                self.assertTrue(b.action("cup", 1))
                self.assertFalse(b.action("page:" + page, 1))
                self.assertFalse(b.action(key, 1))
                self.assertEqual(b.mode, "game")

    def test_all_seven_drinks_use_registered_clips_and_end_without_input(self):
        for page, key in EXTRAS:
            with self.subTest(key=key):
                b = Behavior(0, Random(7))
                self.order_extra(b, page, key, 0)
                for step in range(1, 301):
                    b.tick(step / 10)
                    self.assertIn(b.clip, CLIP_MS)
                    if b.mode == "drink":
                        self.assertFalse(b.can_roam)
                self.assertIsNone(b.drink)
                self.assertEqual(b.mode, "idle")
                self.menu(b, 31)

    def test_drink_cleanup_preserves_sitting_time_and_latest_stamp(self):
        for page, key in EXTRAS:
            for exit_action in ("interrupt", "cancel", "timeout"):
                with self.subTest(key=key, exit=exit_action):
                    b = Behavior(0, Random(9))
                    self.menu(b, 0)
                    self.assertTrue(b.action("rose", 0))
                    self.assertTrue(b.action("畏惧痛苦", 2))
                    self.menu(b, 3)
                    self.assertTrue(b.action("soda", 3))
                    self.order_extra(b, page, key, 10)
                    if exit_action == "interrupt":
                        b.interrupt(10.1)
                    elif exit_action == "cancel":
                        self.assertTrue(b.action("cancel", 10.1))
                    else:
                        b.tick(40)
                    self.assertIsNone(b.drink)
                    self.assertEqual((b.mode, b.timer), ("sit", "running"))
                    b.tick(41)
                    self.assertEqual(b.remaining(41), 1500 - (41 - 3))
                    self.assertFalse(b.can_roam)
                    self.menu(b, 41)
                    self.assertTrue(b.action("tea", 41))
                    self.assertEqual(b.stamp, "畏惧痛苦")

    def test_paused_and_expired_sitting_survive_drink_orders(self):
        b = Behavior(0)
        self.menu(b, 0)
        self.assertTrue(b.action("soda", 0))
        self.assertTrue(b.action("pause", 10))
        self.order_extra(b, "special", "nap", 12)
        b.tick(42)
        self.assertEqual((b.mode, b.timer), ("sit", "paused"))
        self.assertEqual(b.remaining(42), 1490)
        self.assertTrue(b.action("resume", 42))
        self.order_extra(b, "luck", "coin", 1531.9)
        b.tick(1532)
        self.assertEqual(b.timer, "done")
        b.tick(1562)
        self.assertIsNone(b.drink)
        self.assertEqual(b.mode, "sit")
        self.assertTrue(b.action("star", 1562))
        self.assertEqual(b.mode, "offer")
