from random import Random
import unittest
from unittest.mock import Mock

from src.animations import Performance
from src.round import Round


class RoundTests(unittest.TestCase):
    def test_storyboard_and_exact_phase_boundaries(self):
        rng = Mock()
        rng.sample.side_effect = [[(0, 1), (1, 2)], [10, 60, 30]]
        rng.choice.return_value = 1
        rotation = Mock()
        rotation.finish.return_value = Performance("Cheers_A", "Drink_A_Base", "Puke_02")
        game = Round(0, rng, rotation)
        self.assertEqual([c.label for c in game.cups(0)], ["10", "60", "30"])
        for t, phase in ((1.199, "show"), (1.20, "shuffle"), (1.949, "shuffle")):
            self.assertFalse(game.pick(2, t))
            self.assertEqual(game.phase, phase)
        game.tick(1.95)
        self.assertEqual(game.phase, "choose")
        self.assertAlmostEqual(game.remaining(1.95), 15)
        self.assertEqual([c.label for c in game.cups(1.95)], ["?"] * 3)
        self.assertTrue(game.pick(2, 1.95))
        self.assertTrue(game.won)
        self.assertEqual([c.owner + c.label for c in game.cups(2)], ["60", "她30", "你10"])
        self.assertFalse(game.pick(1, 2))
        self.assertFalse(game.cancel(2))
        rng.choice.assert_called_once_with([0, 1])
        rotation.finish.assert_called_once_with(True)
        for t, phase in ((3.319, "cheers"), (3.32, "drink"), (4.569, "drink"),
                         (4.57, "result"), (6.109, "result"), (6.11, "done")):
            game.tick(t)
            self.assertEqual(game.phase, phase)
        self.assertEqual(game.cups(7), ())
        self.assertFalse(game.pick(0, 7))
        self.assertTrue(game.won)

    def test_all_slots_all_swaps_and_both_outcomes(self):
        results = set()
        permutations = set()
        for seed in range(60):
            for slot in range(3):
                game = Round(10, Random(seed))
                self.assertEqual(len(set(game.swaps)), 2)
                permutations.add(tuple(game.swaps))
                values = [cup.value for cup in game.cups(10)]
                self.assertCountEqual(values, [10, 30, 60])
                for i, j in game.swaps:
                    values[i], values[j] = values[j], values[i]
                # Even without any intervening ticks, neither swap is skipped.
                self.assertTrue(game.pick(slot, 12))
                cups = game.cups(12)
                self.assertEqual([c.value for c in cups], values)
                self.assertEqual([c.x for c in cups], [-48, 0, 48])
                self.assertTrue(all(c.y == -18 for c in cups))
                self.assertCountEqual([c.owner for c in cups], ["你", "她", ""])
                self.assertEqual(cups[slot].owner, "你")
                self.assertNotEqual(game.partner, slot)
                self.assertEqual(game.won, values[slot] < values[game.partner])
                results.add((slot, game.won))
        self.assertEqual(len(results), 6)
        self.assertEqual(len(permutations), 6)

    def test_fractional_start_does_not_add_a_countdown_second_or_extend_glasses(self):
        # A clock running for weeks can differ by almost a nanosecond.
        late = Round(4825212.298)
        late.tick(4825214.248)
        self.assertEqual(late.remaining(4825214.248), 15)
        game = Round(1.08)
        game.tick(3.03)
        self.assertEqual(game.phase, "choose")
        self.assertEqual(game.remaining(3.03), 15)
        self.assertTrue(game.pick(1, 3.06))
        self.assertTrue(game.show_glasses(4.059))
        self.assertFalse(game.show_glasses(4.06))

    def test_cups_travel_with_their_values_and_land_without_a_jump(self):
        for seed in range(12):
            game = Round(0, Random(seed))
            for step, (i, j) in enumerate(game.swaps):
                t = 1.20 + 0.375 * step
                game.tick(t)
                before = game.cups(t)
                half = game.cups(t + 0.1875)
                self.assertTrue(all(c.label == "?" and not c.owner for c in half))
                self.assertAlmostEqual(half[i].x, half[j].x)
                self.assertLess(half[i].y, half[j].y)
                self.assertEqual([c.value for c in before], [c.value for c in half])
                last = game.cups(t + 0.375 - 1e-8)
                game.tick(t + 0.375)
                after = game.cups(t + 0.375)
                for c in last:
                    dest = next(d for d in after if d.value == c.value)
                    self.assertAlmostEqual(c.x, dest.x, places=4)
                    self.assertAlmostEqual(c.y, dest.y, places=4)

    def test_cancel_timeout_and_invalid_slots_never_award_a_win(self):
        for t in (0, 1.5, 3):
            game = Round(0)
            self.assertTrue(game.cancel(t))
            self.assertFalse(game.pick(0, 4))
            self.assertFalse(game.cancel(4))
            self.assertIsNone(game.won)
        game = Round(0)
        for slot in (-1, 3):
            self.assertFalse(game.pick(slot, 3))
        self.assertFalse(game.pick(0, 16.95))
        self.assertEqual(game.phase, "done")
        self.assertIsNone(game.won)
        self.assertTrue(Round(0).pick(0, 16.949))
