"""A single cup game. All times are monotonic seconds, all positions are unscaled."""

from dataclasses import dataclass
from math import cos, pi, sin
from random import Random

from .animations import Performance, Rotation
from .drinks import GAME_DRINKS


def seconds_left(deadline: float, now: float) -> float:
    """Match tick's nanosecond tolerance before the UI rounds up to whole seconds."""
    left = max(0.0, deadline - now)
    whole = round(left)
    return float(whole) if abs(left - whole) <= 1e-9 else left


@dataclass(frozen=True, slots=True)
class Cup:
    slot: int
    x: float
    y: float
    value: int
    hidden: bool
    owner: str = ""

    @property
    def label(self) -> str:
        return "?" if self.hidden else str(self.value)


class Round:
    SHOW = 1.20
    SWAP = 0.375
    CHOOSE = SHOW + 2 * SWAP
    TIMEOUT = CHOOSE + 15.0

    def __init__(self, now: float, rng: Random | None = None, rotation: Rotation | None = None):
        self._rng = rng or Random()
        self._rotation = rotation or Rotation()
        self.shuffle_clip = self._rotation.draw(("Shuffle_A", "Shuffle_B"))
        self.performance: Performance | None = None
        self.started = self.phase_started = now
        self.phase = "show"
        self._deadline = now + self.SHOW
        self.player: int | None = None
        self.partner: int | None = None
        self.pour = None
        self.sip_at: float | None = None
        self._picked_at: float | None = None

        # Each layout is an immutable snapshot. A dropped frame or a resized
        # window cannot perform a swap twice, nor roll back a completed swap.
        self.swaps = tuple(self._rng.sample(((0, 1), (1, 2), (0, 2)), 2))
        self._layouts = [tuple(self._rng.sample((10, 30, 60), 3))]
        for left, right in self.swaps:
            layout = list(self._layouts[-1])
            layout[left], layout[right] = layout[right], layout[left]
            self._layouts.append(tuple(layout))

    @property
    def won(self) -> bool | None:
        if self.player is None or self.partner is None:
            return None
        final = self._layouts[-1]
        return final[self.player] < final[self.partner]

    @property
    def clip(self) -> str:
        if self.phase == "shuffle":
            return self.shuffle_clip
        if self.performance and self.phase in ("cheers", "drink", "result"):
            return getattr(self.performance, self.phase)
        return "Standby_A01"

    def show_glasses(self, now: float) -> bool:
        return self.player is None or (self.phase == "cheers" and self.phase_started + 1 - now > 1e-9)

    def tick(self, now: float) -> None:
        if self.phase == "done":
            return
        if self._picked_at is None:
            start = self.started
            phases = (("show", self.SHOW), ("shuffle", self.CHOOSE), ("choose", self.TIMEOUT))
        else:
            start = self._picked_at
            phases = self.performance.phases
        for phase, end_offset in phases:
            self._deadline = start + end_offset
            # A computed boundary such as 1.95 + 1.37 can exceed 3.32 by
            # one floating point step. Do not repeat the preceding pose.
            if self._deadline - now > 1e-9:
                self.phase = phase
                return
            self.phase_started = self._deadline
        self.phase = "done"

    def remaining(self, now: float) -> float:
        return 0.0 if self.phase == "done" else seconds_left(self._deadline, now)

    def pick(self, slot: int, now: float) -> bool:
        self.tick(now)
        if self.phase != "choose" or slot not in (0, 1, 2):
            return False
        self.player = slot
        self.partner = self._rng.choice([i for i in range(3) if i != slot])
        self.performance = self._rotation.finish(self.won)
        self.pour = GAME_DRINKS[self._layouts[-1][self.partner]]
        self.sip_at = now + self.performance.phases[0][1]
        self._picked_at = self.phase_started = now
        self.tick(now)
        return True

    def cancel(self, now: float) -> bool:
        self.tick(now)
        if self.phase == "done" or self._picked_at is not None:
            return False
        self.phase = "done"
        return True

    def collect(self) -> bool:
        """Dismiss an already decided round without changing its outcome."""
        if self.phase not in ("drink", "result"):
            return False
        self.phase = "done"
        return True

    def cups(self, now: float) -> tuple[Cup, ...]:
        """Render after tick(). Slot numbers are clickable only in choose."""
        if self.phase == "done":
            return ()
        stage = 0 if self.phase == "show" else 2
        moving = ()
        angle = 0.0
        if self.phase == "shuffle":
            stage = int(now >= self.started + (self.SHOW + self.SWAP))
            moving = self.swaps[stage]
            elapsed = now - (self.started + self.SHOW + stage * self.SWAP)
            angle = pi * min(1.0, max(0.0, elapsed / self.SWAP))
        hidden = self.phase in ("shuffle", "choose")
        cups = []
        for slot, value in enumerate(self._layouts[stage]):
            x = (slot - 1) * 48.0
            y = -18.0
            if slot in moving:
                left, right = moving
                # On a long swap both cups must clear the stationary middle cup.
                target = right if slot == left else left
                lift = 42 * (right - left) if slot == left else 42 * (right - left - 1)
                x += (target - slot) * 24 * (1 - cos(angle))
                y -= lift * sin(angle)
            owner = "你" if slot == self.player else "她" if slot == self.partner else ""
            cups.append(Cup(slot, x, y, value, hidden, owner))
        return tuple(cups)
