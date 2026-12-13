"""Exercise the whole rotation through public game and behavior actions."""

from random import Random
import unittest
from unittest.mock import patch

from src.animations import (CLIP_MS, IDLE_POSES, LOSS_DRINKS, LOSSES, WIN_DRINKS,
                            Idle, Rotation, is_loop_pose)
from src.behavior import Behavior


class IdleTests(unittest.TestCase):
    def setUp(self):
        self.idle = Idle(Rotation(Random(14)), .27)

    def test_loop_catalog_keeps_both_hand_clips_exclusive_to_the_edge(self):
        loops = {name for name in CLIP_MS if name.startswith("Standby_")}
        loops.update(("Result_A2", "Result_B2", "Result_C"))
        self.assertEqual({clip for clip in CLIP_MS if is_loop_pose(clip)}, loops)
        self.assertEqual(set().union(*IDLE_POSES), loops - {"Standby_C05", "Standby_C06"})
        self.assertIn("Standby_C03", IDLE_POSES[2])
        for letter, group in zip("ABC", IDLE_POSES):
            self.assertGreaterEqual(len(group), 3)
            for clip in group:
                self.assertTrue(clip.startswith(("Standby_" + letter, "Result_" + letter)))
        for invalid in ("Standby_C05", "Standby_C06", "Result_A1", "Drink_C1"):
            with self.assertRaises(ValueError):
                self.idle.hold(invalid, 0)

    def test_initial_and_forced_poses_keep_exact_two_minute_windows(self):
        idle = self.idle
        idle.tick(120.2699, 2)
        self.assertEqual((idle.clip, idle.clip_started), ("Standby_A01", .27))
        idle.tick(120.27, 2)
        self.assertNotEqual(idle.clip, "Standby_A01")
        self.assertAlmostEqual(idle.clip_started, 120.27)
        for i, pose in enumerate(("Standby_A04", "Result_A2", "Result_B2", "Result_C")):
            start = 200.1 + 500 * i
            idle.hold(pose, start)
            idle.tick(start + 119.99, 0)
            self.assertEqual((idle.clip, idle.clip_started), (pose, start))
            idle.tick(start + 361.7, 1)
            self.assertNotEqual(idle.clip, pose)
            self.assertAlmostEqual(idle.clip_started, start + 360)

    def test_each_buzz_band_selects_families_by_weight_not_by_pool_size(self):
        idle = self.idle
        # Probe every percentile deterministically, keeping the real shuffle.
        for level, expected in enumerate(([70, 25, 5], [5, 70, 25], [5, 25, 70])):
            counts = [0, 0, 0]
            with patch.object(idle.rotation.rng, "random", side_effect=[(n+.5)/100 for n in range(100)]):
                for i in range(100):
                    last = idle.clip
                    idle.reset(1 + 100 * level + i, level)
                    self.assertNotEqual(last, idle.clip)
                    counts["ABC".index(idle.clip.split("_")[1][0])] += 1
            self.assertEqual(counts, expected)

    def test_family_rotation_and_manual_change_avoid_both_visible_poses(self):
        idle = self.idle
        with patch.object(idle.rotation.rng, "random", return_value=.5):
            for i in range(3):
                batch = []
                for j in range(3):
                    idle.reset(1 + i * 3 + j, 1)
                    batch.append(idle.clip)
                self.assertCountEqual(batch, IDLE_POSES[1])
            idle.hold("Standby_B02", 15)
            idle.reset(17, 1, avoid="Result_B2")
            self.assertEqual((idle.clip, idle.clip_started), ("Standby_B01", 17))
            idle.tick(136.999)
            self.assertEqual(idle.clip, "Standby_B01")


class AnimationTests(unittest.TestCase):
    def test_every_finish_is_reachable_and_stays_locked(self):
        b = Behavior(0, Random(16))
        drinks = {True: [], False: []}
        cheers, losses, shuffles = set(), [], set()
        for i in range(40):
            player_won = i % 2 == 0
            start = i * 20
            self.assertTrue(b.action("cup", start))
            game = b.game
            b.tick(start + 1.4)
            shuffles.add(b.clip)
            now = start + 2
            b.tick(now)
            # The smallest and largest picks force both outcomes regardless of opponent.
            pick = min if player_won else max
            slot = pick(game.cups(now), key=lambda cup: cup.value).slot
            self.assertTrue(b.action(f"pick{slot}", now))
            self.assertIs(game.won, player_won)
            show = game.performance
            self.assertTrue(show.cheers.startswith("Cheers_"))
            self.assertEqual(show.cheers[7], show.drink[6])
            cheers.add(show.cheers)
            drinks[player_won].append(show.drink)
            if player_won:
                losses.append(show.result)
            else:
                self.assertEqual(show.result, "Victory_B")
            offset = 0
            for phase, clip in (("cheers", show.cheers), ("drink", show.drink), ("result", show.result)):
                b.tick(now + offset / 1000)
                self.assertEqual(game.phase, phase)
                self.assertEqual(b.clip, clip)
                self.assertAlmostEqual(b.clip_started, now + offset / 1000)
                self.assertFalse(b.action("pick1", now + offset / 1000 + .01))
                self.assertIs(game.performance, show)
                self.assertEqual(b.loop, clip == "Victory_B")
                offset += CLIP_MS[clip] * (4 if clip == "Victory_B" else 1)
                b.tick(now + offset / 1000 - .001)
                self.assertEqual(b.clip, clip)
            b.tick(now + offset / 1000)
            self.assertEqual(b.mode, "idle")
            self.assertIsNone(b.game)
        self.assertEqual(shuffles, {"Shuffle_A", "Shuffle_B"})
        self.assertEqual(cheers, {"Cheers_A", "Cheers_B", "Cheers_C1", "Cheers_C2"})
        for history, group in ((losses, LOSSES), (drinks[True], LOSS_DRINKS), (drinks[False], WIN_DRINKS)):
            self.assertTrue(all(a != b for a, b in zip(history, history[1:])))
            for n in range(0, len(history) - len(group) + 1, len(group)):
                self.assertCountEqual(history[n:n+len(group)], group)

    def test_cosmetic_choices_never_change_the_deal(self):
        a, b = Behavior(0, Random(7)), Behavior(0, Random(7))
        for t in range(1, 100):
            a.tick(t * 120)
        for behavior in (a, b):
            behavior.action("cup", 12001)
            behavior.action("pick0", 12003)
        self.assertEqual(a.game.swaps, b.game.swaps)
        self.assertEqual(a.game.cups(12003), b.game.cups(12003))
        self.assertEqual(a.game.shuffle_clip, b.game.shuffle_clip)
        self.assertEqual(a.game.performance, b.game.performance)

    def test_order_and_accept_match_and_smiles_rotate(self):
        b = Behavior(0, Random(10))
        gestures, smiles = set(), set()
        for t in range(0, 18, 6):
            b.action("bell", t)
            letter = b.clip[-1]
            gestures.add(letter)
            b.action("soda", t + 1)
            self.assertEqual(b.clip, "ProposalAccepted_" + letter)
            b.action("end", t + 2)
            b.action("head", t + 3)
            smiles.add(b.clip)
        self.assertEqual(gestures, set("ABC"))
        self.assertEqual(smiles, {"Standby_A15", "Result_A2", "Result_B2"})
