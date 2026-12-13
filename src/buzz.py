"""Local, game-only intoxication points. Wall time is used only at save/load."""

BuzzState = dict[str, int | float]


class Buzz:
    MAX = 20
    DECAY_SECONDS = 120

    def __init__(self, now: float):
        self.value = 0
        self.revision = 0
        self._since = now

    @property
    def level(self) -> int:
        return 2 if self.value >= 10 else 1 if self.value >= 5 else 0

    def tick(self, now: float) -> None:
        """Consume whole intervals at once and keep the fractional remainder."""
        if self.value and now > self._since:
            steps = min(self.value, int((now - self._since + 1e-9) // self.DECAY_SECONDS))
            self.value -= steps
            self._since += steps * self.DECAY_SECONDS

    def add(self, abv: int | None, now: float) -> None:
        """None is Astaquila, whose strength is the current pre-drink value."""
        if abv is not None and type(abv) is not int:
            raise TypeError("ABV must be an integer or None")
        self.tick(now)
        delta = self.value if abv is None else abv
        value = max(0, min(self.MAX, self.value + delta))
        if value != self.value:
            self.value = value
            self._since = now
        self.revision += 1

    def reset(self, now: float) -> None:
        self.value = 0
        self._since = now
        self.revision += 1

    @classmethod
    def parse(cls, state: object) -> BuzzState | None:
        if not isinstance(state, dict):
            return None
        value, stamp = state.get("value"), state.get("timestamp")
        if type(value) is not int or not 1 <= value <= cls.MAX:
            return None
        # Reject booleans, NaN, infinities and oversized JSON integers.
        if type(stamp) not in (float, int) or not 0 <= stamp < 253402300800:
            return None
        return {"value": value, "timestamp": stamp}

    def snapshot(self, now: float, wall_time: float) -> BuzzState | None:
        self.tick(now)
        if not self.value:
            return None
        # Store the start of the current interval so saving never buys extra time.
        elapsed = max(0, now - self._since)
        return {"value": self.value, "timestamp": wall_time - elapsed}

    def restore(self, snapshot: object, now: float, wall_time: float) -> None:
        state = self.parse(snapshot)
        self.value = int(state["value"]) if state else 0
        # A clock set backwards cannot increase the score or delay the next
        # decrement by more than one normal interval.
        elapsed = max(0, wall_time - state["timestamp"]) if state else 0
        self._since = now - elapsed
        self.tick(now)
