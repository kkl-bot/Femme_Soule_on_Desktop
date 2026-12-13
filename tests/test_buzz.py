"""Drink strength, exact decay boundaries and offline time."""

import json
from pathlib import Path
import unittest
from uuid import uuid4

from src.buzz import Buzz
from src.settings import Settings


class BuzzTests(unittest.TestCase):
    def test_thresholds_and_signed_or_dynamic_strengths(self):
        b = Buzz(0)
        self.assertEqual((b.value, b.level, b.revision), (0, 0, 0))
        for i, (abv, score, level) in enumerate([
            (None, 0, 0), (-3, 0, 0), (5, 5, 1), (None, 10, 2),
            (-3, 7, 1), (-3, 4, 0), (5, 9, 1), (1, 10, 2),
            (9, 19, 2), (None, 20, 2), (9, 20, 2),
        ], start=1):
            b.add(abv, i)
            self.assertEqual((b.value, b.level, b.revision), (score, level, i))

    def test_delayed_frames_preserve_fractional_time_without_extra_saves(self):
        b = Buzz(10.01)
        b.add(12, 10.01)
        for now, expected in ((130.009, 12), (130.01, 11), (399, 9),
                              (490.01, 8), (490.01, 8), (3600, 0)):
            b.tick(now)
            self.assertEqual(b.value, expected)
            self.assertEqual(b.revision, 1)

    def test_dynamic_drink_uses_decayed_value_and_only_change_restarts_decay(self):
        b = Buzz(0)
        b.add(9, 0)
        b.add(None, 150)
        self.assertEqual(b.value, 16)
        b.tick(240)
        self.assertEqual(b.value, 16)
        b.add(5, 260)
        b.add(1, 370)
        b.tick(380)
        self.assertEqual(b.value, 19)
        b.reset(390)
        self.assertIsNone(b.snapshot(500, 8000))
        self.assertEqual((b.value, b.level, b.revision), (0, 0, 5))

    def test_persistence_and_offline_time_include_part_of_an_interval(self):
        b = Buzz(0)
        b.add(9, 0)
        state = b.snapshot(180, 1_700_000_180)
        self.assertEqual((b.value, b.revision), (8, 1))
        path = Path("tmp") / f"buzz-{uuid4().hex}.json"
        self.addCleanup(path.unlink, missing_ok=True)
        settings = Settings(remember=False, buzz=state)
        settings.save(path)
        loaded = Settings.load(path)
        self.assertEqual(loaded, settings)
        fresh = Buzz(17)
        fresh.restore(loaded.buzz, 17, 1_700_000_459)
        self.assertEqual(fresh.value, 6)
        fresh.tick(38)
        self.assertEqual((fresh.value, fresh.revision), (5, 0))
        fresh.restore(state, 38, 1_800_000_000)
        self.assertEqual(fresh.value, 0)

    def test_reversed_wall_clock_still_decays_normally(self):
        b = Buzz(0)
        b.add(9, 0)
        state = b.snapshot(0, 50_000)
        fresh = Buzz(15)
        fresh.restore(state, 15, 1000)
        fresh.tick(134.9)
        self.assertEqual(fresh.value, 9)
        fresh.tick(135)
        self.assertEqual(fresh.value, 8)

    def test_invalid_or_legacy_state_preserves_other_preferences(self):
        path = Path("tmp") / f"buzz-{uuid4().hex}.json"
        self.addCleanup(path.unlink, missing_ok=True)
        path.parent.mkdir(exist_ok=True)
        path.write_text('{"percent": 110}', encoding="utf-8")
        self.assertEqual(Settings.load(path), Settings(percent=110))
        invalid = [[], "4", {}, {"value": 1}, {"timestamp": 1}]
        invalid += [{"value": n, "timestamp": 123} for n in (-1, 0, 21, True, 4.5)]
        invalid += [{"value": 4, "timestamp": n}
                    for n in (-1, True, "4", None, float("nan"), float("inf"), 10**400)]
        for state in invalid:
            path.write_text(json.dumps({"percent": 110, "buzz": state}), encoding="utf-8")
            self.assertEqual(Settings.load(path), Settings(percent=110))
            b = Buzz(0)
            b.restore(state, 0, 700)
            self.assertEqual(b.value, 0)
