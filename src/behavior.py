"""One foreground interaction plus an independent, pauseable sitting timer."""

from random import Random

from .animations import CLIP_MS, Idle, Rotation, is_loop_pose
from .buzz import Buzz
from .drinks import DRINKS, MENU, Serving
from .round import Round, seconds_left


STAMPS = ("搞定了", "撑过了", "没理由")
VISIT = "来坐过"
RESPONSES = {
    "搞定了": "漂亮。这杯算我的。",
    "撑过了": "嗯。我把杯子放低一点，轻轻碰。",
    "没理由": "好巧，我也正愁找不到借口。",
    VISIT: "坐一会儿也算来过。",
}
GREETINGS = {
    "搞定了": "上回那件难事，已经垫在杯底啦。",
    "撑过了": "今天坐里面吧。那里安静。",
    "没理由": "今天还点那杯“没理由”吗？",
    VISIT: "老位置。给你擦过了。",
}


class Behavior:
    SIT_SECONDS = 25 * 60
    DOUBLE_TAP = .5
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
        self.page = "regular"
        self.drink: Serving | None = None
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

    def _serve(self, key, now):
        self.drink = Serving(key, now, self._bar)
        self.buzz.add(DRINKS[key].abv, now)
        self._enter("drink", now)

    def open(self, stamp: str | None, now: float) -> None:
        """Start a new business day. Ordinary visibility changes never call this."""
        self.interrupt(now)
        self.stamp = VISIT
        self.timer = "off"
        if self.buzz.value:
            self._idle.reset(now, self.buzz.level)
        else:
            self._idle.hold("Standby_A01", now)
        if stamp in GREETINGS:
            self._enter("reply", now, GREETINGS[stamp])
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

    def remaining(self, now: float) -> float:
        if self.timer == "running":
            return seconds_left(self._ends_at, now)
        return self._paused_seconds if self.timer == "paused" else 0.0

    @property
    def message(self) -> str:
        if self.drink:
            return self.drink.step.text
        if self.game and self.game.phase == "result":
            return "眼力不错嘛，今天算你赢。" if self.game.won else "哎呀，这杯好像比你的轻哦。"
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
        while self.mode in self.DURATIONS or self.mode == "cheers":
            duration = CLIP_MS[self._toast] / 1000 if self.mode == "cheers" else self.DURATIONS[self.mode]
            end = self._since + duration
            if end - now > 1e-9:
                return
            if self.mode == "cheers":
                self._enter("stamp", end)
            elif self.mode == "stamp":
                self._apply_stamp("没理由", end)
            else:
                self._rest(end)
        if self.mode in ("idle", "sit"):
            self._idle.tick(now, self.buzz.level)

    def _apply_stamp(self, stamp: str, now: float) -> None:
        self.stamp = stamp
        self._idle.reset(now, self.buzz.level)
        self._enter("reply", now, RESPONSES[stamp])

    def _play(self, now: float) -> None:
        self.game = Round(now, self._rng, self.rotation)
        self._enter("game", now)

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
                return self.game.pick(int(key[-1]), now)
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
                self.buzz.add(DRINKS[key].abv, now)
                self.timer = "running"
                self._ends_at = now + self.SIT_SECONDS
                self._enter("accept", now)
        elif self.mode in ("order", "offer") and key == "rose":
            self.buzz.add(DRINKS[key].abv, now)
            self._enter("cheers", now)
        elif self.mode == "order" and key == "tea":
            self._enter("close", now)
        elif self.mode == "close" and key == "confirm":
            self.buzz.add(DRINKS["tea"].abv, now)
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
