"""Animation choices and native GIF lengths, shared by the player and packager."""

from dataclasses import dataclass
from random import Random


# Milliseconds, including any authored hold at the end. The asset test checks
# the catalog against the GIF stream so startup doesn't have to decode it all.
CLIP_MS = {
    **{f"Standby_A{i:02}": 2000 for i in range(1, 16)},
    "Standby_A_Blink": 2000, "Standby_B01": 1000, "Standby_B02": 500,
    "Standby_C01": 250, "Standby_C02": 250, "Standby_C03": 250, "Standby_C05": 1000,
    "Standby_C06": 790, "Standby_C07": 1000, "Bow": 1430,
    **{f"Proposal_{letter}": 580 for letter in "ABC"},
    **{f"ProposalAccepted_{letter}": 330 for letter in "ABC"},
    "Cheers_A": 1370, "Cheers_B": 2000, "Cheers_C1": 1620, "Cheers_C2": 3430,
    "Drink_A_Base": 1250, "Drink_A1": 3290, "Drink_A2": 3580,
    "Drink_B1": 2620, "Drink_B2": 2930, "Drink_C1": 3500, "Drink_C2": 4330,
    "Puke_01": 1370, "Puke_02": 1540, "Puke_03": 1000,
    "Puke_04": 4960, "Puke_05": 1000, "Victory_B": 500,
    "Shuffle_A": 750, "Shuffle_B": 960, "Darling_Trick_CoinToss": 1540,
    "Result_A1": 830, "Result_A2": 540, "Result_B1": 830, "Result_B2": 540, "Result_C": 960,
}


def gif_filename(clip: str) -> str:
    """The coin toss belongs to Darling and already includes its character prefix."""
    stem = clip if clip == "Darling_Trick_CoinToss" else f"FemmeSoule_{clip}"
    return f"{stem}.gif"


EDGE_POSES = ("Standby_C05", "Standby_C06")
RESULT_POSES = ("Result_A2", "Result_B2", "Result_C")
IDLE_POSES = tuple(
    tuple(clip for clip in CLIP_MS
          if clip.startswith(f"Standby_{letter}") and clip not in EDGE_POSES) + (result,)
    for letter, result in zip("ABC", RESULT_POSES)
)
# Rows are low, medium and high buzz. Columns are the A, B and C families.
IDLE_WEIGHTS = ((70, 25, 5), (5, 70, 25), (5, 25, 70))


def is_loop_pose(clip: str) -> bool:
    return clip.startswith("Standby_") or clip in RESULT_POSES


LOSS_DRINKS = ("Drink_A_Base", "Drink_A1", "Drink_B1", "Drink_C1")
WIN_DRINKS = ("Drink_A2", "Drink_B2", "Drink_C2")
LOSSES = tuple(f"Puke_{i:02}" for i in range(1, 6))


@dataclass(frozen=True)
class Performance:
    cheers: str
    drink: str
    result: str

    @property
    def phases(self):
        """Absolute offsets from the accepted pick, never from the last repaint."""
        a = CLIP_MS[self.cheers]
        b = a + CLIP_MS[self.drink]
        repeats = 4 if self.result == "Victory_B" else 1
        end = b + repeats * CLIP_MS[self.result]
        return (("cheers", a / 1000), ("drink", b / 1000), ("result", end / 1000))


class Rotation:
    """Shuffle each group without replacement, avoiding repeats at bag boundaries."""

    def __init__(self, rng: Random | None = None):
        self.rng = rng or Random()
        self._bags = {}
        self._last = {}

    def draw(self, choices: tuple[str, ...], *, lead_first: bool = False) -> str:
        bag = self._bags.setdefault(choices, [])
        if not bag:
            bag.extend(choices)
            self.rng.shuffle(bag)
            if lead_first and choices not in self._last:
                first = bag.index(choices[0])
                bag[first], bag[-1] = bag[-1], bag[first]
            elif bag[-1] == self._last.get(choices):
                bag[0], bag[-1] = bag[-1], bag[0]
        self._last[choices] = bag.pop()
        return self._last[choices]

    def finish(self, player_won: bool) -> Performance:
        # The "2" takes end with cheering or a victory pose. The "1" takes
        # and A_Base end quietly, leaving room for one of the five pratfalls.
        drink = self.draw(LOSS_DRINKS if player_won else WIN_DRINKS)
        family = drink.removeprefix("Drink_")
        cheers = "Cheers_" + (family if family.startswith("C") else family[0])
        result = self.draw(LOSSES) if player_won else "Victory_B"
        return Performance(cheers, drink, result)


class Idle:
    """Select a family by buzz level, then cycle its poses without replacement."""

    SECONDS = 120

    def __init__(self, rotation: Rotation, now: float):
        self.rotation = rotation
        self.hold("Standby_A01", now)

    def hold(self, clip: str, now: float) -> None:
        if not any(clip in group for group in IDLE_POSES):
            raise ValueError(f"Not a desk pose: {clip}")
        self.clip = clip
        self.clip_started = now

    def reset(self, now: float, level: int = 0, *, avoid: str | None = None) -> None:
        group = self.rotation.rng.choices(IDLE_POSES, weights=IDLE_WEIGHTS[level])[0]
        # A forced pose or a pat can be outside the bag's usual order. Each
        # group has at least three choices, so both exclusions can be honored.
        clip = self.rotation.draw(group)
        while clip in (self.clip, avoid):
            clip = self.rotation.draw(group)
        self.hold(clip, now)

    def tick(self, now: float, level: int = 0) -> None:
        elapsed = now - self.clip_started
        if elapsed + 1e-9 >= self.SECONDS:
            # Skip invisible windows of time after sleep, retaining the phase
            # of the current loop rather than accumulating render drift.
            periods = int((elapsed + 1e-9) // self.SECONDS)
            self.reset(self.clip_started + periods * self.SECONDS, level)
