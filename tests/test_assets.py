"""The actual assets are intentional fixtures. No GUI or Qt event loop needed."""

import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from src.animations import CLIP_MS, gif_filename
from src.assets import Assets, DEFAULT_ROOT


@unittest.skipUnless(DEFAULT_ROOT.is_dir(), "Requires local artwork in assets/")
class AssetTests(unittest.TestCase):
    def setUp(self):
        self.assets = Assets()

    def test_table_and_cup_transparency(self):
        counter, cup = self.assets.counter, self.assets.cup
        self.assertEqual(counter.size(), QSize(352, 80))
        for x in (128, 176, 224):
            self.assertEqual(counter.pixelColor(x, 61).alpha(), 0)
            self.assertEqual(counter.pixelColor(x, 62).alpha(), 255)
        self.assertEqual(cup.size(), QSize(128, 160))
        self.assertEqual(cup.pixelColor(0, 0).alpha(), 0)
        self.assertEqual(cup.pixelColor(64, 80).alpha(), 255)
        solid = sum(cup.pixelColor(x, y).alpha() == 255
                    for x in range(4, 128, 8) for y in range(4, 160, 8))
        self.assertEqual(solid, 268)

    def test_bottles_prefer_individual_matches_then_fall_back(self):
        for number in (4, 15, 16, 17, 18, 19, 20, 21, 22, 23):
            self.assertFalse(self.assets.bottle(number).isNull())
        with self.assertRaises(FileNotFoundError):
            self.assets.bottle(99)
        # Simulate a partial replacement set without touching the user's assets.
        root = self.assets.root
        assets = Assets(root)
        preferred = root / "liquor/Achievement_21.png"
        with patch.object(Path, "is_file", lambda path: path == preferred), \
                patch("src.assets._png") as load:
            assets.bottle(21)
            load.assert_called_once_with(preferred)
            assets.bottle(17)
            load.assert_called_with(root / "cup&liquor/Achievement_17.png")

    def test_smoke_tiles_are_independent_with_a_clear_last_frame(self):
        transparent = QImage(96, 96, QImage.Format.Format_ARGB32_Premultiplied)
        transparent.fill(0)
        for index in range(11):
            tile = self.assets.smoke(index)
            self.assertEqual(tile.size(), QSize(96, 96))
            self.assertNotEqual(tile, transparent)
        self.assertEqual(self.assets.smoke(11), transparent)
        for index in (-1, 12):
            with self.assertRaises(IndexError):
                self.assets.smoke(index)

    def test_peek_original_delays_hold_and_loop(self):
        frame = self.assets.frame
        name = "Standby_C01"
        initial = frame(name, 0)
        self.assertEqual(initial.size(), QSize(640, 360))
        self.assertEqual(initial.pixelColor(327, 100).alpha(), 0)
        self.assertEqual(initial.pixelColor(327, 359).alpha(), 255)
        self.assertEqual(initial, frame(name, .0799))
        middle = frame(name, .08)
        self.assertNotEqual(initial, middle)
        self.assertEqual(middle, frame(name, .1699))
        final = frame(name, .17)
        self.assertNotEqual(final, middle)
        self.assertEqual(final, frame(name, 30))
        self.assertEqual(initial, frame(name, .25, loop=True))
        self.assertEqual(middle, frame(name, .58, loop=True))
        self.assertEqual(initial, frame(name, -1))

    def test_coin_and_reaction_catalog(self):
        coin = "Darling_Trick_CoinToss"
        self.assertEqual(gif_filename(coin), "Darling_Trick_CoinToss.gif")
        self.assertEqual(gif_filename("Result_C"), "FemmeSoule_Result_C.gif")
        self.assertEqual(len({gif_filename(name) for name in CLIP_MS}), len(CLIP_MS))
        self.assertTrue({coin, "Result_A1", "Result_B1", "Result_C", "Standby_C07",
                         "Standby_C06", "Standby_C02"}.issubset(CLIP_MS))
        first = self.assets.frame(coin, 0)
        tossed = self.assets.frame(coin, .33)
        covered = self.assets.frame(coin, 1.21)
        self.assertNotEqual(first, tossed)
        self.assertNotEqual(tossed, covered)
        self.assertEqual(covered, self.assets.frame(coin, 1.54))
        self.assertEqual(first, self.assets.frame(coin, 1.54, loop=True))

    def test_blink_reaches_end_and_all_runtime_clips_decode(self):
        for name, duration in CLIP_MS.items():
            with self.subTest(clip=name):
                self.assets.preload(name)
                last = self.assets.frame(name, duration / 1000)
                self.assertFalse(last.isNull())
                self.assertTrue(last.hasAlphaChannel())
                self.assertEqual(last.pixelColor(0, 0).alpha(), 0)
                self.assertEqual(self.assets._clips[name].ends_ms[-1], duration)
                self.assertLessEqual(len(self.assets._clips), 2)
                if name == "Standby_A_Blink":
                    self.assertNotEqual(last, self.assets.frame(name, 1.84))


if __name__ == "__main__":
    unittest.main()
