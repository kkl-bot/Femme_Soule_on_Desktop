"""One foreground interaction plus an independent, pauseable sitting timer."""

from random import Random

from .animations import CLIP_MS, Idle, Rotation, is_loop_pose
from .buzz import Buzz
from .dialogue import (AFTER_TOAST, CLOSING, CONFIDENCES, DOUBLE_PAT, FEMME_WINS, OFFERS, PATS,
                       PLAYER_WINS, REPLIES, RETURNS, SHUFFLE, STAMPS, TOAST, VISIT)
from .drinks import DRINKS, MENU, Serving
from .round import Round, seconds_left


RESPONSES = {stamp: lines[0] for stamp, lines in REPLIES.items()}
GREETINGS = {stamp: lines[0] for stamp, lines in RETURNS.items()}


class Behavior:
    SIT_SECONDS = 25 * 60
    DOUBLE_TAP = .5
    PAT_LINGER = 2.0
    CONFIDENCE_COOLDOWN = 300
    # One-shot GIF durations include their last frame. Keep the accepted
    # gesture on screen for another half second before closing her eyes.
    DURATIONS = {
        "pet": 2.0, "order": 8.0, "accept": 0.83,
        "stamp": 5.0, "reply": 4.0,
    }

    def __init__(self, now: float, rng: Random | None = None):
        self._rng = rng or Random()
        # Cosmetic draws never advance the random stream used to deal cups.
        seed = self._rng.getrandbits(64)
        self.rotation = Rotation(Random(seed))
        self._bar = Rotation(Random(f"drinks-{seed}"))
        self._voice = Rotation(Random(f"dialogue-{seed}"))
        self._next_confidence = now + self.CONFIDENCE_COOLDOWN
        self.page = "regular"
        self.drink: Serving | None = None
        self._last_bottle: int | None = None
        self.buzz = Buzz(now)
        self._idle = Idle(Rotation(Random(f"idle-{seed}")), now)
        self._toast = "Cheers_B"
        self._gesture = "A"
        self._smile = "Standby_A15"
        self.game: Round | None = None
        self.timer = "off"
        self._ends_at = self._paused_seconds = 0.0
        self.stamp = VISIT
        self._enter("idle", now)

    def say(self, lines: tuple[str, ...]) -> str:
        """Draw on interaction, never on repaint or from a gameplay stream."""
        return self._voice.draw(lines, lead_first=True)

    def _pat_line(self, now):
        if now >= self._next_confidence and self._voice.rng.randrange(20) == 0:
            self._next_confidence = now + self.CONFIDENCE_COOLDOWN
            return self._voice.draw(CONFIDENCES if self.stamp == VISIT else AFTER_TOAST)
        return self.say(PATS[self.buzz.level])

    def _enter(self, mode: str, now: float, line: str = "") -> None:
        self.mode = mode
        self._since = now
        self._line = line
        if mode == "order":
            self.page = "regular"
            self._ordered_at = now
            # Keep the label and the action consistent until this menu closes.
            # Expiry between press and release must not start another 25 minutes.
            self.return_to_sit = self.timer in ("running", "paused")
            self._gesture = self.rotation.draw(("A", "B", "C"))
        elif mode == "cheers":
            self._toast = "Cheers_A" if self._toast == "Cheers_B" else "Cheers_B"
            self._line = TOAST
        elif mode == "close":
            self._line = self.say(CLOSING)
            self.closing_hint = self.say(REPLIES[VISIT]) if self.stamp == VISIT else "下次还给你留着。"
        elif mode == "offer":
            self._line = self.say(OFFERS[self.buzz.level])
        elif mode == "pet":
            self._smile = self.rotation.draw(("Standby_A15", "Result_A2", "Result_B2"))

    def _rest(self, now: float) -> None:
        if self.mode == "accept":
            self._idle.hold("Standby_A04", now)
        elif self.drink and self.drink.result and is_loop_pose(self.drink.step.clip):
            # The card is transient. Leave its final animated pose on the desk.
            self._idle.hold(self.drink.step.clip, self.drink.clip_started)
        elif self.mode in ("game", "drink", "cheers", "stamp"):
            self._idle.reset(now, self.buzz.level)
        self.drink = None
        self._enter("idle" if self.timer == "off" else "sit", now)

    def reset_buzz(self, now: float) -> None:
        self.buzz.reset(now)
        self._idle.reset(now, 0)

    def _pour(self, key: str, now: float) -> None:
        """Only actual orders replace the bottle. A sip in a round is separate."""
        item = DRINKS[key]
        self._last_bottle = item.bottle
        self.buzz.add(item.abv, now)

    def _serve(self, key, now):
        self.drink = Serving(key, now, self._bar, self._voice)
        self._pour(key, now)
        self._enter("drink", now)

    def open(self, stamp: str | None, now: float) -> None:
        """Start a new business day. Ordinary visibility changes never call this."""
        self.interrupt(now)
        self._last_bottle = None
        self.stamp = VISIT
        self.timer = "off"
        if self.buzz.value:
            self._idle.reset(now, self.buzz.level)
        else:
            self._idle.hold("Standby_A01", now)
        if stamp in RETURNS:
            self._enter("reply", now, self.say(RETURNS[stamp]))
        else:
            self._enter("idle", now)

    def interrupt(self, now: float) -> None:
        """Drop foreground work on hide, fullscreen or click-through, keeping the clock."""
        self.tick(now)
        if self.mode == "closed":
            return
        if self.game:
            # Won/lost is fixed at pick time. Interrupting the animation
            # requires no new draw, result callback or coaster write.
            self.game.cancel(now)
            self.game = None
        if self.mode in ("cheers", "stamp"):
            self.stamp = STAMPS[-1]
        self._rest(now)

    @property
    def can_roam(self) -> bool:
        return self.mode == "idle" and self.timer == "off"

    @property
    def table_bottle(self) -> int | None:
        if self.game:
            return None
        # Preview bourbon without committing it until the player confirms.
        return DRINKS["tea"].bottle if self.mode == "close" else self._last_bottle

    @property
    def table_stamp(self) -> str | None:
        return self.stamp if self.stamp in STAMPS else None

    def remaining(self, now: float) -> float:
        if self.timer == "running":
            return seconds_left(self._ends_at, now)
        return self._paused_seconds if self.timer == "paused" else 0.0

    def sand_progress(self, now: float) -> float | None:
        """Fraction already fallen. Keep the glass empty on top until the star is collected."""
        if self.timer == "off":
            return None
        return max(0.0, 1.0 - self.remaining(now) / self.SIT_SECONDS)

    @property
    def message(self) -> str:
        if self.drink:
            return self.drink.step.text
        if self.game:
            if self.game.phase == "result":
                return self._result_line
            if self.game.phase not in ("shuffle", "cheers"):
                return ""
        return self._line

    @property
    def clip(self) -> str:
        if self.drink:
            return self.drink.step.clip
        if self.game:
            return self.game.clip
        if self.mode in ("idle", "sit"):
            return self._idle.clip
        if self.mode == "pet":
            return self._smile
        if self.mode == "order":
            return "Proposal_" + self._gesture
        if self.mode == "accept":
            return "ProposalAccepted_" + self._gesture
        if self.mode in ("cheers", "stamp"):
            return self._toast
        return "Standby_A01"

    @property
    def loop(self) -> bool:
        return is_loop_pose(self.clip) or self.clip == "Victory_B" or bool(self.drink and self.drink.step.loop)

    @property
    def clip_started(self) -> float:
        if self.drink:
            return self.drink.clip_started
        if self.game:
            return self.game.phase_started
        if self.mode == "order":
            return self._ordered_at
        if self.mode in ("idle", "sit"):
            return self._idle.clip_started
        if self.mode == "stamp":
            return self._since - CLIP_MS[self._toast] / 1000
        return self._since

    def tick(self, now: float) -> None:
        """Advance by deadlines, including when the window's paint loop was suspended."""
        if self.game and self.game.sip_at is not None and self.game.sip_at - now <= 1e-9:
            # Charge her own cup exactly once at the start of the drinking phase.
            self.buzz.add(self.game.pour.abv, self.game.sip_at)
            self.game.sip_at = None
        self.buzz.tick(now)
        if self.timer == "running" and self._ends_at - now <= 1e-9:
            self.timer = "done"
            if self.mode == "confirm_game":
                # There is no longer a timer to end. Retire the old confirm
                # button so a release cannot discard the new completion star.
                self._rest(self._ends_at)
        if self.drink:
            finished = self.drink.tick(now)
            if finished is not None:
                self._rest(finished)
        if self.game:
            self.game.tick(now)
            if self.game.phase == "done":
                self.game = None
                self._rest(now)
        # Wait for the second tap before drawing a single-pat line. A caption
        # can outlast the pose without delaying a new click or the sit controls.
        if (self.mode == "pet" and self.timer == "off" and not self._line
                and self.DOUBLE_TAP < now - self._since < self.DURATIONS["pet"] + self.PAT_LINGER):
            self._line = self._pat_line(now)
        while self.mode in self.DURATIONS or self.mode == "cheers":
            duration = CLIP_MS[self._toast] / 1000 if self.mode == "cheers" else self.DURATIONS[self.mode]
            end = self._since + duration
            if end - now > 1e-9:
                return
            if self.mode == "cheers":
                self._enter("stamp", end)
            elif self.mode == "stamp":
                self._apply_stamp("没理由", end)
            elif self.mode == "pet" and self._line:
                self._enter("idle", end, self._line)
            else:
                self._rest(end)
        if self.mode == "idle" and now - self._since >= self.PAT_LINGER:
            self._line = ""
        if self.mode in ("idle", "sit"):
            self._idle.tick(now, self.buzz.level)

    def _apply_stamp(self, stamp: str, now: float) -> None:
        self.stamp = stamp
        self._idle.reset(now, self.buzz.level)
        self._enter("reply", now, self.say(REPLIES[stamp]))

    def _play(self, now: float) -> None:
        self.game = Round(now, self._rng, self.rotation)
        self._enter("game", now, self.say(SHUFFLE))

    def action(self, key: str, now: float, *, pressed_at: float | None = None) -> bool:
        """Accept one action only in its current context. Never queue rejected clicks."""
        self.tick(now)
        if key == "reset_buzz" and self.mode == "order":
            self.reset_buzz(now)
            self._since = now
            return True
        if self.mode == "pet" and key == "head" and now - self._since <= self.DOUBLE_TAP:
            self._idle.reset(now, self.buzz.level, avoid=self._smile)
            self._rest(now)
            if self.timer == "off":
                self._line = self.say(DOUBLE_PAT)
            return True
        if self.drink:
            if key == "head" and self.drink.result and is_loop_pose(self.clip):
                self._rest(now)
                self._enter("pet", now)
            elif key == "cancel":
                self._rest(now)
            elif key == "again" and self.drink.result:
                self._serve(self.drink.key, now)
            else:
                return self.drink.act(key, now, pressed_at=pressed_at)
            return True
        if self.game:
            if key in ("pick0", "pick1", "pick2"):
                if not self.game.pick(int(key[-1]), now):
                    return False
                lines = PLAYER_WINS if self.game.won else FEMME_WINS
                self._line = self.say(tuple(lines))
                self._result_line = lines[self._line]
                return True
            if ((key == "cancel" and self.game.cancel(now))
                    or (key == "collect" and self.game.collect())):
                self.game = None
                self._rest(now)
                return True
            return False

        if self.mode == "order" and key != "cancel":
            if key.startswith("page:") and key[5:] in MENU:
                self.page = key[5:]
                self._since = now
                return True
            if not any(item.key == key for item in MENU[self.page]):
                return False
            if self.page != "regular":
                self._serve(key, now)
                return True

        if key == "cancel" and self.mode in ("order", "offer", "confirm_game", "close", "reply"):
            self._rest(now)
        elif self.mode == "stamp" and (key in STAMPS or key == "cancel"):
            self._apply_stamp("没理由" if key == "cancel" else key, now)
        elif self.mode == "order" and key == "soda":
            if self.return_to_sit:
                self._rest(now)
            else:
                self._pour(key, now)
                self.timer = "running"
                self._ends_at = now + self.SIT_SECONDS
                self._enter("accept", now)
        elif self.mode in ("order", "offer") and key == "rose":
            self._pour(key, now)
            self._enter("cheers", now)
        elif self.mode == "order" and key == "tea":
            self._enter("close", now)
        elif self.mode == "close" and key == "confirm":
            self._pour("tea", now)
            self.timer = "off"
            self._enter("closed", now)
        elif self.mode == "confirm_game" and key == "confirm":
            self.timer = "off"
            self._play(now)
        elif self.mode == "sit" and key == "pause" and self.timer == "running":
            self._paused_seconds = self.remaining(now)
            self.timer = "paused"
        elif self.mode == "sit" and key == "resume" and self.timer == "paused":
            self._ends_at = now + self._paused_seconds
            self.timer = "running"
        elif self.mode == "sit" and key == "end" and self.timer in ("running", "paused"):
            self.timer = "off"
            self._rest(now)
        elif self.mode == "sit" and key == "star" and self.timer == "done":
            self.timer = "off"
            self._enter("offer", now)
        elif self.mode in ("idle", "sit", "reply") and key == "head":
            self._enter("pet", now)
        elif self.mode in ("idle", "sit", "reply") and key == "bell":
            self._enter("order", now)
        elif self.mode in ("idle", "sit", "reply") and key == "cup":
            if self.timer in ("running", "paused"):
                self._enter("confirm_game", now)
            else:
                self._play(now)
        else:
            return False
        return True
