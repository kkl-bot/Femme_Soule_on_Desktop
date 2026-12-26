"""Measure the actual labels and captions before QPainter clips them."""

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase, QImage, QPainter
from PySide6.QtWidgets import QApplication

from src.cards import Cards
from src.codex_card import CodexCard, MOODS
from src.codex_feed import Limit, Quota, Status
from src.dialogue import (CODEX_OPENING, CODEX_REPLIES, CODEX_TOASTS, OFFERS, REPLIES,
                          STAMPS, VISIT)
from src.drinks import DRINK_LINES
from src.layout import ORDER_ABOVE, ORDER_SIDE
from src.table import STAMP_INKS


class MeasuringPainter(QPainter):
    def drawText(self, rect, flags, text):
        self.labels.append((text, rect, self.boundingRect(rect, flags, text)))
        super().drawText(rect, flags, text)


class CopyLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        # Qt's offscreen platform otherwise uses a square fallback for Latin text.
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for filename in ("msyh.ttc", "msyhbd.ttc"):
            font = QFontDatabase.addApplicationFont(str(fonts / filename))
            if font < 0:
                raise unittest.SkipTest("Requires Microsoft YaHei UI")
            cls.addClassCleanup(QFontDatabase.removeApplicationFont, font)

    def setUp(self):
        self.image = QImage(352, 340, QImage.Format_ARGB32)
        self.p = MeasuringPainter(self.image)
        self.addCleanup(self.p.end)
        self.p.translate(176, 340)
        self.p.labels = []
        self.ui = Cards(self.p, "", {})

    def tearDown(self):
        for text, rect, bounds in self.p.labels:
            self.assertTrue(rect.contains(bounds), (text, rect, bounds))

    def test_stamps_fit_buttons_and_both_seals_without_changing_the_key(self):
        self.ui.stamps()
        for stamp in STAMPS:
            self.assertIn(stamp, self.ui.buttons)
            for small in (True, False):
                start = len(self.p.labels)
                self.ui.seal(stamp, STAMP_INKS[stamp], small=small)
                labels = self.p.labels[start:]
                self.assertEqual("".join(t for t, _, _ in labels), stamp)
                for _, _, bounds in labels:
                    self.assertLessEqual(bounds.width(), 35 if small else 54)

    def test_waking_reply_fits_between_bottle_and_replay(self):
        for line in DRINK_LINES["wake"]:
            self.ui.serving_line(line)
            text, _, bounds = self.p.labels[-1]
            self.assertEqual(text.replace("\n", ""), line)
            self.assertGreaterEqual(bounds.left(), -99)
            self.assertLess(bounds.right(), 84)

    def test_codex_badge_reactions_and_both_quota_rows_fit(self):
        wall = 1_790_000_000
        quota = Quota((Limit(300, 95.5, wall+600), Limit(10080, 100., wall+7000)), wall)
        for state in MOODS:
            card = CodexCard(connected_at=wall-9000)
            card.update(Status(state, "very-long-model-name-" * 4, "persistent",
                               wall-8300, wall, quota), "", 0, react=True)
            card.prepare(0, wall)
            card.draw(self.ui, ORDER_SIDE)
            card.opened = True
            card.draw(self.ui, ORDER_SIDE)
            card.react(1)
            card.draw(self.ui, ORDER_SIDE)

    def test_codex_replies_clear_the_sparks_and_each_alert_fits_both_panel_layouts(self):
        for line in (*CODEX_OPENING, *CODEX_TOASTS, *(entry[2] for entry in CODEX_REPLIES.values())):
            self.ui.line(line, 288)
            _, rect, bounds = self.p.labels[-1]
            self.assertTrue(rect.adjusted(22, 0, -22, 0).contains(bounds), line)
        for state, request in (("waiting", "question"), ("waiting", "approval"), ("failed", "")):
            card = CodexCard(connected_at=500)
            card.update(Status("working", started=501), "", 1, react=True)
            card.update(Status(state, started=501, request=request), "", 2, react=True)
            self.assertTrue(card.alert)
            card.prepare(2, 502)
            card.draw(self.ui, ORDER_SIDE)
            card.opened = True
            for area in (ORDER_ABOVE, ORDER_SIDE):
                card.draw(self.ui, area)

    def test_offers_and_replies_clear_the_card_edges_and_stars(self):
        for level in OFFERS:
            for line in level:
                self.ui.question(line, "好呀", "再坐会儿", "rose")
        for stamp in (*STAMPS, VISIT):
            for line in REPLIES[stamp]:
                state = SimpleNamespace(mode="reply", message=line)
                self.ui.overlay(state, 0, None, None, False, "")
                _, rect, bounds = self.p.labels[-1]
                self.assertLessEqual(rect.width(), 352)
                self.assertTrue(rect.adjusted(22, 0, -22, 0).contains(bounds), line)
