"""The timing, replay and input branches of each short drink performance."""

from random import Random
import unittest
from unittest.mock import patch

from src.animations import CLIP_MS, Rotation
from src.behavior import Behavior
from src.drinks import DRINKS, DRINK_LINES, FORTUNES, MENU, PAGES, Serving


class DrinkTests(unittest.TestCase):
    def test_achievement_bottle_names_and_abv(self):
        expected = {4: ("水", -3), 15: ("路西法苦艾酒", 1), 16: ("玛门君度", 5),
                    17: ("阿斯莫德杏仁酒", 1), 18: ("利维坦阿夸维特", 5),
                    19: ("别西卜波本", 5), 20: ("撒旦伏特加", 5), 21: ("贝尔芬格蜂蜜酒", 1),
                    22: ("地狱生命之水", 9), 23: ("阿斯塔龙舌兰", None)}
        self.assertEqual({d.bottle: (d.name, d.abv) for d in DRINKS.values()}, expected)

    def test_charge_each_serving_once_including_water_and_replay(self):
        b = Behavior(0, Random(43))
        def order(*keys):
            for key in keys:
                self.assertTrue(b.action(key, 0), key)
        order("bell", "page:luck", "dice", "cancel",
              "bell", "page:special", "photo", "cancel",
              "bell", "page:luck", "fortune")
        self.assertEqual(b.buzz.value, 15)
        self.assertFalse(b.action("again", 1))
        self.assertTrue(b.action("again", 5))
        b.tick(10)
        self.assertEqual(b.buzz.value, 12)
        for key in ("cancel", "bell", "tea", "cancel", "bell", "soda"):
            self.assertTrue(b.action(key, 10))
        self.assertEqual(b.buzz.value, 13)
        for key in ("bell", "soda", "bell", "rose"):
            self.assertTrue(b.action(key, 12))
        for key in ("畏惧痛苦", "bell", "tea", "confirm"):
            self.assertTrue(b.action(key, 15))
        self.assertEqual(b.buzz.value, 19)

    def test_guess_charges_only_her_pour_at_drink_time(self):
        for delay in (-.01, .01, 40):
            b = Behavior(0, Random(41))
            b.action("cup", 0)
            b.action("pick1", 2)
            game = b.game
            cup = game.cups(2)[game.partner]
            abv = {10: 1, 30: 5, 60: 9}[cup.value]
            self.assertEqual(game.pour.abv, abv)
            b.interrupt(game.sip_at + delay)
            b.tick(80)
            self.assertEqual(b.buzz.value, abv if delay > 0 else 0)

    def test_result_continues_playing_after_the_card_times_out(self):
        b = Behavior(0, Random(3))
        for key in ("bell", "page:luck", "coin", "heads"):
            self.assertTrue(b.action(key, 0))
        b.tick(4)
        clip, start = b.clip, b.clip_started
        self.assertTrue(b.loop)
        b.tick(121)
        self.assertEqual((b.mode, b.clip, b.clip_started), ("idle", clip, start))
        b.tick(start+120)
        self.assertNotEqual(b.clip, clip)

    def setUp(self):
        self.choices = Rotation(Random(15))

    def test_bottles_and_drink_performances_are_distinct(self):
        self.assertEqual(tuple(PAGES), tuple(MENU))
        self.assertEqual(len(DRINKS), 10)
        self.assertEqual({d.bottle for d in DRINKS.values()}, {4, *range(15, 24)})
        sequences = set()
        for page in ("luck", "special"):
            for item in MENU[page]:
                steps = Serving(item.key, 0, self.choices).steps
                sequence = tuple(step.clip for step in steps)
                self.assertTrue(set(sequence) <= CLIP_MS.keys())
                self.assertNotIn(sequence, sequences)
                sequences.add(sequence)

    def test_coin_waits_for_a_guess_and_never_tosses_on_timeout(self):
        b = Behavior(0, Random(21))
        with patch.object(b._bar.rng, "choice") as draw:
            for key in ("bell", "page:luck", "coin"):
                self.assertTrue(b.action(key, 0))
            d = b.drink
            self.assertEqual(d.indicator(0, False), 15)
            self.assertEqual(d.indicator(14.999, True), 1)
            self.assertFalse(b.action("again", 10))
            self.assertEqual(b.message, "猜猜看吧！")
            self.assertIsNone(d.guess)
            self.assertIsNone(d.won)
            self.assertFalse(b.action("tails", 15))
            self.assertEqual(b.mode, "idle")
            self.assertIsNone(b.drink)
            draw.assert_not_called()

    def test_coin_reaction_depends_on_match_not_which_face_landed(self):
        for side in ("heads", "tails"):
            for guess in ("heads", "tails"):
                with self.subTest(side=side, guess=guess), patch.object(
                        self.choices.rng, "choice", return_value=side) as draw:
                    d = Serving("coin", 0, self.choices)
                    t = 14.999
                    d.tick(t)
                    draw.assert_not_called()
                    self.assertTrue(d.act(guess, t))
                    self.assertFalse(d.act("tails" if guess == "heads" else "heads", t))
                    d.tick(t + 1.539)
                    self.assertEqual(d.step.clip, "Darling_Trick_CoinToss")
                    self.assertEqual(d.step.text, "神明真是好欺骗呢。")
                    self.assertFalse(d.result)
                    d.tick(t + 1.54)
                    won = guess == side
                    self.assertEqual((d.guess, d.side, d.won), (guess, side, won))
                    self.assertEqual(d.step.text, "是正面！再来一杯！" if side == "heads" else "反面！小兔子真可爱。")
                    self.assertEqual(d.step.clip, "Victory_B" if won else "Result_C")
                    self.assertFalse(d.result)
                    d.tick(t + 3.14)
                    self.assertTrue(d.result)
                    self.assertEqual(d.step.clip, "Result_A2" if won else "Result_B2")
                    self.assertIn(d.step.text, DRINK_LINES["coin_win" if won else "coin_loss"])
                    self.assertAlmostEqual(d.tick(t + 50), t + 7.14)
                    draw.assert_called_once_with(("heads", "tails"))

    def test_coin_replay_requires_a_fresh_choice_and_charges_once_per_order(self):
        b = Behavior(0, Random(21))
        for key in ("bell", "page:luck", "coin"):
            self.assertTrue(b.action(key, 0))
        self.assertTrue(b.action("heads", 1))
        self.assertFalse(b.action("again", 4.139))
        self.assertEqual(b.buzz.value, 5)
        self.assertTrue(b.action("again", 4.14))
        self.assertEqual(b.buzz.value, 10)
        self.assertEqual((b.drink.guess, b.drink.side), (None, None))
        self.assertTrue(b.action("tails", 5))
        b.tick(12.14)
        self.assertIsNone(b.drink)
        self.assertEqual(b.buzz.value, 10)

    def test_die_animation_is_cosmetic_and_all_six_results_are_reachable(self):
        faces = set()
        for _ in range(48):
            d = Serving("dice", 0, self.choices)
            d.tick(2.62)
            self.assertEqual(d.step.clip, "Shuffle_B")
            self.assertIsNone(d.indicator(2.71, True))
            self.assertNotEqual(d.indicator(2.71, False), d.indicator(2.85, False))
            d.tick(3.58)
            faces.add(d.die)
            self.assertEqual(d.indicator(3.59, False), d.die)
            self.assertEqual(d.indicator(6, True), d.die)
            self.assertEqual(d.step.clip == "Victory_B", d.die == 6)
            self.assertTrue(d.step.text.startswith("一两三四五六"[d.die - 1] + "点！"))
        self.assertEqual(faces, set(range(1, 7)))

    def test_fortunes_rotate_and_match_the_expression(self):
        self.assertEqual(len(FORTUNES), 8)
        self.assertIn("甜签 · Darling比酒甜。", FORTUNES)
        self.assertIn("梦签 · 别过度沉沦哦🩷。", FORTUNES)
        previous = None
        for _ in range(3):
            seen = set()
            for _ in FORTUNES:
                d = Serving("fortune", 0, self.choices)
                d.tick(3.29)
                pose = d.step.clip
                d.tick(4.12)
                self.assertEqual(d.step.clip, pose[:-1] + "2")
                self.assertNotEqual(d.step.text, previous)
                previous = d.step.text
                seen.add(previous)
            self.assertEqual(seen, set(FORTUNES))

    def test_mint_star_grows_and_shrinks_even_when_pose_does_not_change(self):
        d = Serving("mint", 0, self.choices)
        d.tick(1.25)
        self.assertEqual(d.indicator(1.25, False), (3, 6))
        self.assertEqual(d.indicator(4.24, False), (1, 17))
        self.assertEqual(d.indicator(4.24, True), (1, 10))
        d.tick(4.25)
        self.assertEqual(d.indicator(4.25, False), (4, 17))
        self.assertEqual(d.indicator(8.24, False), (1, 6))
        self.assertEqual(d.tick(20), 11.25)

    def test_reaction_early_on_time_and_too_late(self):
        for offset, expected in ((-.01, "Result_C"), (.246, "Drink_B2"), (.79, "Result_C")):
            b = Behavior(0, Random(41))
            for key in ("bell", "page:special", "catch"):
                self.assertTrue(b.action(key, 0))
            flying = b.drink.step.duration
            if offset >= 0:
                b.tick(flying)
                self.assertEqual(b.clip, "Standby_A07")
                self.assertEqual(b.drink.step.cue, "flying")
            t = flying + offset
            self.assertEqual(b.action("grab", t), offset < .79)
            self.assertEqual(b.clip, expected)
            self.assertFalse(b.action("grab", t+.01))
            self.assertFalse(b.action("again", t+.01))
            b.tick(t+3)
            if expected == "Drink_B2":
                self.assertEqual(b.clip, "Victory_B")
                self.assertIn("246", b.message)
            else:
                self.assertEqual(b.clip, "Result_C")
                self.assertTrue(b.loop)
                self.assertIn("接早" if offset < 0 else "溜走", b.message)

    def test_let_her_sleep_or_wake_once(self):
        for wake in (True, False):
            d = Serving("nap", 0, self.choices)
            self.assertFalse(d.act("wake", 0))
            d.tick(3.5)
            self.assertEqual(d.step.clip, "Standby_C07")
            self.assertTrue(d.step.loop)
            if wake:
                self.assertTrue(d.act("wake", 5))
                self.assertFalse(d.act("wake", 5.1))
                self.assertEqual(d.step.clip, "Standby_B02")
                self.assertEqual(d.step.text, "我醒了！")
                d.tick(5.5)
                self.assertEqual(d.step.clip, "Standby_A14")
                self.assertIn(d.step.text, DRINK_LINES["wake"])
            else:
                d.tick(9.5)
                self.assertFalse(d.act("wake", 9.5))
                self.assertEqual(d.step.clip, "Standby_A06")

    def test_countdown_then_hold_the_last_frame(self):
        d = Serving("photo", 100, self.choices)
        for second in (3, 2, 1):
            t = 104.33 - second
            d.tick(t)
            self.assertEqual(d.indicator(t, False), second)
        d.tick(104.33)
        self.assertEqual(d.step.cue, "pose")
        self.assertAlmostEqual(d.clip_started, 100)
        self.assertAlmostEqual(d.tick(200), 108.33)

    def test_replay_rotates_the_line_only_once_per_drink(self):
        b = Behavior(0, Random(42))
        for key in ("bell", "page:special", "photo"):
            self.assertTrue(b.action(key, 0))
        lines = []
        for t in (5, 10, 15):
            b.tick(t)
            self.assertTrue(b.drink.result)
            lines.append(b.message)
            self.assertEqual(b.message, lines[-1])
            self.assertTrue(b.action("again", t))
        self.assertEqual(lines[0], "嘻嘻。要记住现在的我哦。")
        self.assertCountEqual(lines, DRINK_LINES["photo"])

    def test_bar_draws_never_change_the_next_cup_game(self):
        plain, play = Behavior(0, Random(84)), Behavior(0, Random(84))
        for key in ("bell", "page:luck", "coin", "cancel",
                    "bell", "page:luck", "dice", "cancel",
                    "bell", "page:special", "catch", "cancel"):
            self.assertTrue(play.action(key, 0))
        for b in (plain, play):
            self.assertTrue(b.action("cup", 1))
            self.assertTrue(b.action("pick0", 4))
        self.assertEqual(plain.game.swaps, play.game.swaps)
        self.assertEqual(plain.game.cups(4), play.game.cups(4))
        self.assertEqual(plain.game.partner, play.game.partner)
