from random import Random
import unittest
from unittest.mock import patch

from src.animations import IDLE_POSES, LOSSES
from src.behavior import Behavior, GREETINGS, RESPONSES, STAMPS, VISIT
from src.dialogue import CONFIDENCES, DOUBLE_PAT, FEMME_WINS, OFFERS, PATS, PLAYER_WINS, REPLIES, RETURNS
from src.drinks import MENU


class BehaviorTests(unittest.TestCase):
    def setUp(self):
        self.b = Behavior(0, Random(26))

    def order(self, key, now=0):
        self.assertTrue(self.b.action("bell", now))
        self.assertTrue(self.b.action(key, now))

    def sit(self):
        self.order("soda")
        self.b.tick(0.829)
        self.assertIn(self.b.clip, {"ProposalAccepted_" + s for s in "ABC"})
        self.assertFalse(self.b.loop)
        self.b.tick(0.83)
        self.assertEqual(self.b.clip, "Standby_A04")
        self.assertTrue(self.b.loop)
        self.assertFalse(self.b.can_roam)

    def test_table_keeps_each_special_order_until_a_new_pour(self):
        self.assertIsNone(self.b.table_bottle)
        now = 0
        for page in ("luck", "special"):
            for item in MENU[page]:
                with self.subTest(drink=item.key):
                    self.order("page:" + page, now)
                    self.assertTrue(self.b.action(item.key, now))
                    self.assertEqual(self.b.table_bottle, item.bottle)
                    if item.key == "coin":
                        self.assertTrue(self.b.action("heads", now + .5))
                        self.assertTrue(self.b.action("again", now + 4))
                        self.assertEqual(self.b.table_bottle, item.bottle)
                    now += 30
                    self.b.tick(now)
                    self.assertEqual(self.b.mode, "idle")
                    self.assertEqual(self.b.table_bottle, item.bottle)
                    self.b.interrupt(now)
                    self.assertEqual(self.b.table_bottle, item.bottle)

    def test_close_previews_bourbon_without_losing_the_bottle_or_stamp(self):
        self.assertIsNone(self.b.table_stamp)
        self.order("rose")
        self.assertEqual(self.b.table_bottle, 17)
        self.assertIsNone(self.b.table_stamp)
        self.assertTrue(self.b.action("吞下痛苦", 2))
        self.order("tea", 3)
        self.assertEqual(self.b.table_bottle, 19)
        self.assertTrue(self.b.action("cancel", 4))
        self.assertEqual(self.b.table_bottle, 17)
        self.order("tea", 5)
        self.b.interrupt(6)
        self.assertEqual(self.b.table_bottle, 17)
        self.assertEqual(self.b.table_stamp, "吞下痛苦")
        self.order("tea", 7)
        self.assertTrue(self.b.action("confirm", 8))
        self.assertEqual(self.b.table_bottle, 19)
        self.assertEqual(self.b.table_stamp, "吞下痛苦")
        self.b.open(self.b.stamp, 9)
        self.assertEqual(self.b.message, GREETINGS["吞下痛苦"])
        self.assertIsNone(self.b.table_bottle)
        self.assertIsNone(self.b.table_stamp)

    def test_game_only_borrows_the_bottles_space(self):
        self.order("rose")
        self.b.action("畏惧痛苦", 2)
        for t, finish in ((3, "cancel"), (30, "timeout"), (60, "interrupt"), (90, "finish")):
            with self.subTest(finish=finish):
                self.assertTrue(self.b.action("cup", t))
                self.assertIsNone(self.b.table_bottle)
                self.assertEqual(self.b.table_stamp, "畏惧痛苦")
                if finish == "cancel":
                    self.assertTrue(self.b.action("cancel", t + 1))
                else:
                    if finish != "timeout":
                        self.assertTrue(self.b.action("pick0", t + 2))
                        self.b.tick(t + 2 + self.b.game.performance.phases[0][1])
                        self.assertIsNone(self.b.table_bottle)
                    if finish == "interrupt":
                        self.b.interrupt(t + 8)
                    else:
                        self.b.tick(t + 20)
                self.assertEqual(self.b.table_bottle, 17)
                self.assertEqual(self.b.table_stamp, "畏惧痛苦")

    def test_sand_uses_the_live_timer_during_drinks_and_pauses(self):
        self.assertIsNone(self.b.sand_progress(0))
        self.order("soda", 10)
        self.assertEqual(self.b.sand_progress(10), 0.0)
        self.assertEqual(self.b.table_bottle, 21)
        self.order("page:luck", 380)
        self.assertTrue(self.b.action("dice", 380))
        self.assertEqual(self.b.sand_progress(385), .25)
        self.b.tick(760)
        self.assertTrue(self.b.action("pause", 760))
        self.b.interrupt(1000)
        self.order("soda", 1100)
        self.assertEqual(self.b.table_bottle, 22)
        self.assertEqual(self.b.sand_progress(1100), .5)
        self.assertTrue(self.b.action("resume", 1150))
        self.assertEqual(self.b.sand_progress(1525), .75)
        self.b.tick(1900)
        self.assertEqual(self.b.sand_progress(1900), 1.0)
        self.assertTrue(self.b.action("star", 1920))
        self.assertIsNone(self.b.sand_progress(1920))
        self.assertTrue(self.b.action("rose", 1920))
        self.assertEqual(self.b.table_bottle, 17)

    def test_two_minute_idle_single_pat_and_double_pat(self):
        self.b.tick(119.999)
        self.assertEqual(self.b.clip, "Standby_A01")
        self.assertTrue(self.b.loop)
        self.b.tick(120)
        previous = self.b.clip
        self.assertNotEqual(previous, "Standby_A01")
        self.assertIn(previous, sum(IDLE_POSES, ()))
        self.assertTrue(self.b.action("head", 160))
        for key in ("head", "cup", "bell"):
            self.assertFalse(self.b.action(key, 161.9))
        self.assertIn(self.b.clip, ("Standby_A15", "Result_A2", "Result_B2"))
        self.assertFalse(self.b.can_roam)
        self.b.tick(162)
        self.assertTrue(self.b.can_roam)
        self.assertEqual(self.b.clip, previous)
        self.assertEqual(self.b.clip_started, 120)
        self.assertTrue(self.b.action("head", 163))
        self.assertTrue(self.b.action("head", 163.2))
        self.assertNotEqual(self.b.clip, previous)
        self.assertEqual(self.b.clip_started, 163.2)
        self.assertTrue(self.b.can_roam)

    def test_order_timeout_and_cancellation(self):
        self.b.action("bell", 0)
        self.assertFalse(self.b.can_roam)
        self.b.tick(7.99)
        self.assertIn(self.b.clip, {"Proposal_" + s for s in "ABC"})
        self.assertFalse(self.b.loop)
        self.assertFalse(self.b.action("soda", 8))
        self.assertTrue(self.b.can_roam)

    def test_pat_waits_for_double_tap_then_expires_without_blocking_input(self):
        self.b.action("head", 0)
        self.b.tick(.5)
        self.assertEqual(self.b.message, "")
        self.assertTrue(self.b.action("head", .5))
        self.assertEqual(self.b.message, DOUBLE_PAT[0])
        self.assertTrue(self.b.can_roam)
        self.b.tick(2.5)
        self.assertEqual(self.b.message, "")
        self.b.action("head", 3)
        self.b.tick(3.51)
        self.assertEqual(self.b.message, "呐，Darling。喜欢摸这里呀？")
        self.b.tick(5)
        self.assertEqual(self.b.message, PATS[0][0])
        self.assertTrue(self.b.action("bell", 5))
        self.assertEqual(self.b.message, "")

    def test_voice_follows_buzz_and_toast_is_fixed_for_both_entry_points(self):
        for value, level in [(0, 0), (4, 0), (5, 1), (9, 1), (10, 2), (20, 2)]:
            with self.subTest(value=value):
                self.b = Behavior(0)
                self.b.buzz.add(value, 0)
                self.b.action("head", 0)
                self.b.tick(.6)
                self.assertEqual(self.b.message, PATS[level][0])
                self.order("rose", 2)
                self.assertEqual(self.b.message, "敬爱情与命运！")
                self.order("soda", 20)
                self.b.tick(1520)
                self.assertEqual(self.b.message, "")
                self.b.reset_buzz(1520)
                self.b.buzz.add(value, 1520)
                self.b.action("star", 1520)
                self.assertEqual(self.b.message, OFFERS[level][0])
                self.b.tick(1641)
                self.assertEqual(self.b.message, OFFERS[level][0])
                self.b.action("rose", 1641)
                self.assertEqual(self.b.message, "敬爱情与命运！")

    def test_confidences_require_deliberate_pat_and_respect_cooldown_and_focus(self):
        with patch.object(self.b._voice.rng, "randrange", return_value=0) as chance:
            self.b.tick(310)
            self.assertEqual(self.b.message, "")
            self.b.action("head", 310)
            self.b.tick(311)
            line = self.b.message
            self.assertIn(line, CONFIDENCES)
            self.b.tick(313)
            self.assertEqual(self.b.message, line)
            self.b.tick(314)
            self.assertEqual(self.b.message, "")
            self.b.action("head", 320)
            self.b.tick(321)
            self.assertIn(self.b.message, PATS[0])
            self.order("soda", 325)
            self.b.action("head", 620)
            self.b.tick(621)
            self.assertEqual(self.b.message, "")
            self.b.action("head", 625)
            self.b.action("head", 625.1)
            self.assertEqual((self.b.mode, self.b.message), ("sit", ""))
            chance.assert_called_once_with(20)

    def test_voice_rotation_is_independent_of_drinks_and_cups(self):
        other = Behavior(0, Random(26))
        for pool in (*REPLIES.values(), *RETURNS.values(), DOUBLE_PAT):
            drawn = [self.b.say(pool) for _ in range(2 * len(pool))]
            self.assertEqual(drawn[0], pool[0])
            self.assertEqual(set(drawn[:len(pool)]), set(pool))
            self.assertEqual(set(drawn[len(pool):]), set(pool))
            self.assertTrue(all(a != b for a, b in zip(drawn, drawn[1:])))
        for b in (self.b, other):
            for key in ("bell", "page:luck", "fortune"):
                b.action(key, 0)
            b.tick(5)
        self.assertEqual(self.b.message, other.message)
        for b in (self.b, other):
            b.action("cancel", 6)
            b.action("cup", 7)
            b.action("pick2", 9)
        self.assertEqual(self.b.game.cups(9), other.game.cups(9))
        self.assertEqual(self.b.game.performance, other.game.performance)

    def test_game_line_and_reaction_stay_paired_across_repaint_and_skipped_frames(self):
        outcomes = set()
        for t in range(0, 160, 10):
            self.b.action("cup", t)
            self.b.tick(t + 1.25)
            self.assertTrue(self.b.message)
            self.b.action("pick0", t + 2)
            game = self.b.game
            pair = PLAYER_WINS if game.won else FEMME_WINS
            lead = self.b.message
            self.assertIn(lead, pair)
            if game.won not in outcomes:
                self.assertEqual(lead, next(iter(pair)))
            outcomes.add(game.won)
            self.b.tick(t + 2.5)
            self.assertEqual(self.b.message, lead)
            result_at = t + 2 + game.performance.phases[1][1]
            self.b.tick(result_at + .05)
            self.assertEqual(self.b.message, pair[lead])
            self.assertTrue(self.b.action("collect", result_at + .1))
            self.assertEqual(self.b.message, "")
        self.assertEqual(outcomes, {True, False})
        self.order("cancel", 10)
        self.assertTrue(self.b.can_roam)

    def test_sitting_is_independent_of_foreground_and_visibility(self):
        self.sit()
        self.assertEqual(self.b.remaining(1), 1499)
        self.b.action("pause", 10)
        self.assertFalse(self.b.can_roam)
        self.b.interrupt(200)
        self.order("soda", 300)
        self.assertEqual(self.b.timer, "paused")
        self.assertEqual(self.b.remaining(301), 1490)
        self.order("tea", 310)
        self.assertTrue(self.b.action("cancel", 313))
        self.assertTrue(self.b.action("resume", 320))
        self.b.action("bell", 325)
        self.b.interrupt(330)
        self.assertEqual(self.b.remaining(340), 1470)
        self.assertFalse(self.b.action("star", 1809.99))
        self.b.tick(1810)
        self.assertEqual(self.b.timer, "done")
        self.assertEqual(self.b.mode, "sit")
        self.assertEqual(self.b.message, "")
        self.order("cancel", 1811)
        self.assertTrue(self.b.action("star", 1812))
        self.assertEqual(self.b.mode, "offer")
        self.assertTrue(self.b.action("rose", 1812))
        self.assertEqual(self.b.mode, "cheers")
        self.assertEqual(self.b.timer, "off")

    def test_confirm_game_preserves_until_explicit_consent(self):
        self.sit()
        self.b.action("cup", 15)
        self.assertEqual(self.b.mode, "confirm_game")
        self.assertIsNone(self.b.game)
        self.assertTrue(self.b.action("cancel", 35))
        self.assertEqual(self.b.remaining(35), 1465)
        self.b.action("pause", 40)
        self.b.action("cup", 55)
        self.assertEqual(self.b.timer, "paused")
        self.assertTrue(self.b.action("confirm", 105))
        self.assertEqual(self.b.timer, "off")
        self.assertEqual(self.b.game.phase, "show")

    def test_sitting_completion_retires_the_pending_game_question(self):
        self.sit()
        self.assertTrue(self.b.action("cup", 1499))
        self.assertEqual(self.b.mode, "confirm_game")
        self.b.tick(1500)
        self.assertEqual((self.b.mode, self.b.timer), ("sit", "done"))
        self.assertFalse(self.b.action("confirm", 1500.01))
        self.assertIsNone(self.b.game)
        self.assertTrue(self.b.action("star", 1501))

    def test_end_released_at_expiry_does_not_consume_the_star(self):
        self.sit()
        self.b.tick(1499.99)
        self.assertFalse(self.b.action("end", 1500))
        self.assertTrue(self.b.action("star", 1500.1))

    def test_sitting_remaining_does_not_round_up_to_an_extra_second(self):
        self.order("soda", 548.01)
        self.b.tick(549.01)
        self.assertEqual(self.b.remaining(549.01), 1499)

    def test_pause_at_resumed_deadline_cannot_freeze_the_last_second(self):
        self.sit()
        self.assertTrue(self.b.action("pause", 100.05))
        self.assertTrue(self.b.action("resume", 110.17))
        self.assertFalse(self.b.action("pause", 1510.12))
        self.assertEqual(self.b.timer, "done")

    def test_fractional_clock_respects_order_and_stamp_boundaries(self):
        self.order("rose", 1.95)
        self.assertTrue(self.b.action("畏惧痛苦", 3.32))
        self.assertEqual(self.b.stamp, "畏惧痛苦")
        self.assertTrue(self.b.action("bell", 3.37))
        self.assertFalse(self.b.action("tea", 11.37))
        self.assertEqual(self.b.mode, "idle")

    def test_end_early_and_cancel_offer(self):
        self.sit()
        self.assertTrue(self.b.action("end", 10))
        self.assertTrue(self.b.can_roam)
        self.order("soda", 11)
        self.b.tick(1511)
        self.b.action("star", 1511)
        self.assertTrue(self.b.action("cancel", 1511))
        self.assertTrue(self.b.can_roam)

    def test_every_stamp_and_the_next_opening(self):
        for stamp in (*STAMPS, VISIT):
            with self.subTest(stamp):
                self.b = Behavior(0)
                if stamp != VISIT:
                    self.order("rose")
                    self.assertFalse(self.b.action(stamp, 1.369))
                    self.b.tick(1.37)
                    self.assertEqual(self.b.mode, "stamp")
                    self.assertEqual(self.b.clip, "Cheers_A")
                    self.assertAlmostEqual(self.b.clip_started, 0)
                    self.assertTrue(self.b.action(stamp, 2))
                    self.assertEqual(self.b.message, RESPONSES[stamp])
                self.order("tea", 3)
                self.assertEqual(self.b.mode, "close")
                self.assertEqual(self.b.stamp, stamp)
                self.assertTrue(self.b.action("confirm", 4))
                self.assertEqual(self.b.mode, "closed")
                self.b.interrupt(5)
                self.assertFalse(self.b.action("bell", 5))
                self.b.open(self.b.stamp, 6)
                self.assertEqual(self.b.message, GREETINGS[stamp])
                self.assertEqual(self.b.stamp, VISIT)
                self.b.tick(10)
                self.b.interrupt(12)
                self.assertEqual(self.b.message, "")
                self.b.open(None, 20)
                self.assertEqual(self.b.message, "")

    def test_stamp_timeout_overwrites_only_latest_toast(self):
        self.order("rose")
        self.b.action("畏惧痛苦", 2)
        self.order("rose", 10)
        self.assertEqual(self.b.clip, "Cheers_B")
        self.b.tick(11.999)
        self.assertEqual(self.b.mode, "cheers")
        self.b.tick(16.999)
        self.assertEqual(self.b.mode, "stamp")
        self.assertEqual(self.b.stamp, "畏惧痛苦")
        self.b.tick(17)
        self.assertEqual(self.b.stamp, "没理由")
        self.assertEqual(self.b.table_stamp, "没理由")
        self.assertEqual(self.b.message, RESPONSES["没理由"])
        self.b.tick(50)
        self.assertTrue(self.b.can_roam)

    def test_toast_while_sitting_and_confirmed_close(self):
        self.sit()
        self.order("rose", 1)
        self.b.action("吞下痛苦", 3)
        self.b.tick(7)
        self.assertEqual(self.b.mode, "sit")
        self.assertEqual(self.b.remaining(7), 1493)
        self.order("tea", 10)
        self.assertEqual(self.b.stamp, "吞下痛苦")
        self.assertEqual(self.b.timer, "running")
        self.assertTrue(self.b.action("confirm", 12))
        self.assertEqual(self.b.timer, "off")
        self.assertEqual(self.b.mode, "closed")

    def test_game_ignores_repeated_input_and_keeps_coaster(self):
        self.order("rose")
        self.b.action("畏惧痛苦", 2)
        self.b.action("cup", 3)
        self.assertFalse(self.b.action("pick1", 4.3))
        self.assertIn(self.b.clip, ("Shuffle_A", "Shuffle_B"))
        self.assertAlmostEqual(self.b.clip_started, 4.2)
        self.assertTrue(self.b.action("pick1", 5))
        game = self.b.game
        self.assertEqual(self.b.clip, game.performance.cheers)
        for key in ("bell", "head", "cancel", "pick0", "pick2", "cup"):
            self.assertFalse(self.b.action(key, 6))
        self.assertEqual(game.player, 1)
        (_, raised), (_, drank), (_, end) = game.performance.phases
        self.b.tick(5 + raised)
        self.assertEqual(self.b.clip, game.performance.drink)
        self.assertEqual(self.b.clip_started, 5 + raised)
        self.b.tick(5 + drank)
        self.assertIn(self.b.clip, LOSSES if game.won else ("Victory_B",))
        self.assertEqual(self.b.clip_started, 5 + drank)
        self.assertTrue(self.b.message)
        self.assertEqual(self.b.loop, not game.won)
        self.b.tick(5 + end)
        self.assertTrue(self.b.can_roam)
        self.assertIsNone(self.b.game)
        self.assertEqual(self.b.stamp, "畏惧痛苦")

    def test_game_cleanup_before_or_after_pick_and_after_timeout(self):
        self.b.action("cup", 0)
        stale = self.b.game
        self.b.interrupt(1)
        self.assertFalse(stale.pick(1, 3))
        self.b.action("cup", 4)
        self.b.action("pick2", 6)
        locked = self.b.game
        self.b.interrupt(6.25)
        self.assertIsNotNone(locked.won)
        self.assertIsNone(self.b.game)
        self.assertEqual(self.b.message, "")
        self.b.action("cup", 7)
        self.assertTrue(self.b.action("cancel", 8))
        self.b.action("cup", 9)
        self.b.tick(26)
        self.assertIsNone(self.b.game)
        self.assertTrue(self.b.can_roam)
