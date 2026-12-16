"""Exercise the coin dialog through the painted desktop widget."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.assets import Assets, DEFAULT_ROOT
from src.cards import Cards
from src.session import Session
from src.settings import Settings


@unittest.skipUnless(DEFAULT_ROOT.is_dir(), "Requires local artwork in assets/")
class CoinDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("Requires an offscreen Qt desktop")
        cls.assets = Assets()

    def setUp(self):
        self.now = 0
        # Keep all desktop scales available even at 200% device pixel ratio.
        self.enterContext(patch.object(self.app.primaryScreen(), "availableGeometry",
                                       return_value=QRect(0, 0, 1280, 800)))
        with patch.object(Settings, "load", return_value=Settings()):
            self.session = Session(self.assets, None, clock=lambda: self.now,
                                   fullscreen=lambda _: False)
        self.addCleanup(self.session.stop)
        self.desk = self.session.desk
        self.b = self.session.behavior
        self.advance(0)

    def advance(self, seconds):
        self.now += seconds
        self.session.refresh()
        self.app.processEvents()

    def click(self, point):
        space = self.session.space
        pos = (space.anchor + point * space.scale).toPoint() - self.desk.pos()
        QTest.mouseClick(self.desk, Qt.LeftButton, pos=pos)
        self.app.processEvents()

    def button(self, key):
        rect = self.desk.buttons[key]
        self.assertTrue(self.desk.geometry().contains(self.session.space.global_rect(rect).toAlignedRect()))
        self.assertEqual(self.desk.hit(rect.center()), key)
        self.click(rect.center())

    def order_coin(self):
        self.click(QPointF(-103, -37))
        self.button("page:luck")
        self.button("coin")
        self.assertFalse(self.desk.buttons["heads"].intersects(self.desk.buttons["tails"]))
        self.assertNotIn("again", self.desk.buttons)

    def test_card_only_paints_the_outcome_after_the_coin_lands(self):
        def labels():
            # Observe the real card paint without depending on font rasterization.
            with patch.object(Cards, "text", autospec=True, side_effect=Cards.text) as text:
                self.desk.grab()
                return {call.args[2] for call in text.call_args_list}

        self.order_coin()
        self.assertTrue({"正面", "反面"} <= labels())
        self.button("tails")
        self.advance(1.5)
        tossing = labels()
        self.assertIn("你猜反面", tossing)
        self.assertFalse({"开出正面", "开出反面", "猜对了", "猜错了"} & tossing)
        self.advance(.1)
        result = labels()
        self.assertIn("你猜反面", result)
        expected = {"开出反面", "猜对了"} if self.b.drink.side == "tails" else {"开出正面", "猜错了"}
        self.assertEqual(result & {"开出正面", "开出反面", "猜对了", "猜错了"}, expected)

    def test_both_choices_lock_then_replay_in_a_fresh_dialog(self):
        for percent in (75, 100, 125, 150):
            with self.subTest(percent=percent):
                self.session.preference("percent", percent)
                self.app.processEvents()
                self.assertEqual(self.session.space.scale, percent / 100)
                self.order_coin()
                for choice, other in (("heads", "tails"), ("tails", "heads")):
                    drink = self.b.drink
                    self.assertIsNone(drink.guess)
                    other_point = self.desk.buttons[other].center()
                    self.button(choice)
                    self.assertEqual(self.b.clip, "Darling_Trick_CoinToss")
                    self.assertFalse({"heads", "tails", "again"}.intersection(self.desk.buttons))
                    # A second click where the other button used to be cannot change the guess.
                    self.advance(.1)
                    self.click(other_point)
                    self.assertIs(self.b.drink, drink)
                    self.assertEqual(drink.guess, choice)
                    self.advance(1.5)
                    self.assertNotIn("again", self.desk.buttons)
                    self.advance(1.6)
                    self.assertIn("again", self.desk.buttons)
                    self.button("again" if choice == "heads" else "cancel")
                self.assertIsNone(self.b.drink)

    def test_escape_and_timeout_remove_the_pick_targets(self):
        self.session.preference("reduced", True)
        for close in ("escape", "timeout"):
            with self.subTest(close=close):
                self.order_coin()
                self.advance(14.9)
                self.assertIn("heads", self.desk.buttons)
                if close == "escape":
                    QTest.keyClick(self.desk, Qt.Key_Escape)
                    self.app.processEvents()
                else:
                    self.advance(.2)
                self.assertFalse({"heads", "tails", "again"}.intersection(self.desk.buttons))
                self.assertEqual(self.b.mode, "idle")
