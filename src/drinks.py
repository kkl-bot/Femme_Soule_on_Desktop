"""Drink menu and short performances. All times use the session clock."""

from dataclasses import dataclass
from math import ceil

from .animations import CLIP_MS, Rotation


@dataclass(frozen=True)
class Drink:
    key: str
    bottle: int
    name: str
    abv: int | None  # Astaquila matches the current buzz.
    detail: str
    tint: str

    @property
    def strength(self):
        return "×2" if self.abv is None else f"{self.abv:+d}"


PAGES = {"regular": "常点", "luck": "试手气", "special": "特调"}
MENU = {
    "regular": (
        Drink("soda", 21, "贝尔芬格蜂蜜酒", 1, "安静陪坐 25 分钟", "#a6e5ff"),
        Drink("rose", 17, "阿斯莫德杏仁酒", 1, "为今天碰一杯", "#ffacc5"),
        Drink("tea", 19, "别西卜波本", 5, "留张杯垫，打烊", "#ffd18b"),
    ),
    "luck": (
        Drink("coin", 16, "玛门君度", 5, "抛硬币，二选一", "#ffc679"),
        Drink("dice", 22, "地狱生命之水", 9, "摇一颗六面骰", "#f7a3eb"),
        Drink("fortune", 4, "水", -3, "抽一张今晚的签", "#e0c1ff"),
    ),
    "special": (
        Drink("mint", 18, "利维坦阿夸维特", 5, "一起深呼吸", "#86ebcd"),
        Drink("catch", 20, "撒旦伏特加", 5, "接飞杯，测反应", "#ff93a6"),
        Drink("nap", 15, "路西法苦艾酒", 1, "叫醒瞌睡鬼", "#d7acf9"),
        Drink("photo", 23, "阿斯塔龙舌兰", None, "倒数三秒比耶", "#efa7df"),
    ),
}
DRINKS = {item.key: item for page in MENU.values() for item in page}
# The cup game keeps its own score. Each of the three pours has a menu ABV.
GAME_DRINKS = {10: DRINKS["soda"], 30: DRINKS["coin"], 60: DRINKS["dice"]}
COIN_SIDES = {"heads": "正面", "tails": "反面"}
FORTUNES = (
    "上签 · 我签在上面啦！",
    "恋签 · 对象？当然是我。",
    "酒签 · 宜干杯，忌空杯。",
    "水签 · 咦，字泡没了！",
    "魔签 · 今天宜偏心我。",
    "甜签 · Darling比酒甜。",
    "梦签 · 别过度沉沦哦🩷。",
    "神签 · 你的愿望，我听见了。",
)
DIE_LINES = (
    "一点！只喜欢我一点点？",
    "两点！你和我，刚刚好。",
    "三点！喜、欢、你！",
    "四点！最、喜、欢、你！",
    "五点！最、喜、欢、你、啦！",
    "六点！夸我六次，好吗？",
)
DRINK_LINES = {
    "coin_win": ("猜对啦！奖品？当然是我！", "Darling，连命运都听你的呀！", "猜得真准！那你猜我喜欢谁？"),
    "coin_loss": ("猜错啦！这杯归我咯！", "嘻嘻，硬币也偏心我。", "差一点点。要我借你点运气吗？"),
    "dice": ("借你的杯子摇一摇。", "嘻嘻，要赌点什么？", "让命运也晕一会儿！"),
    "fortune": ("先把愿望藏在杯底。", "咦，水？让我变个戏法！", "偷偷许愿吧。我不偷听。"),
    "mint": ("呼……连叹气都成双了呢。", "欸嘿嘿，呼吸也合拍呢。", "再慢一点，星星又不催你。"),
    "early": ("接早啦。想牵手就说嘛。", "接早啦！你要接的是我？", "接早啦。杯子还舍不得我。"),
    "miss": ("哎呀，杯子溜走啦。", "杯子溜走啦。你可别学它。", "咦？奖杯自己溜走了！"),
    "wake": ("刚才是杯子在打呼噜。", "我只是在替酒做个梦，你也想一起做梦。", "酒醒了？……咦，是我呀。"),
    "photo": ("嘻嘻。要记住现在的我哦。", "我数到三，你就喜欢我！", "刚才那一眼，算约会哦？"),
}


@dataclass(frozen=True)
class Step:
    clip: str
    text: str
    seconds: float = 0
    cue: str = ""
    loop: bool = False

    @property
    def duration(self):
        return self.seconds or CLIP_MS[self.clip] / 1000


class Serving:
    """Only an order or a deliberate guess can draw a new outcome."""

    def __init__(self, key: str, now: float, choices: Rotation, voice: Rotation | None = None):
        self.key = key
        self.started = now
        self.die = 0
        self.guess: str | None = None
        self.side: str | None = None
        self._choices = choices
        self._voice = voice or Rotation()
        self.steps = self._recipe()

    def _line(self, key):
        return self._voice.draw(DRINK_LINES[key], lead_first=True)

    def _recipe(self):
        choices = self._choices
        if self.key == "coin":
            # The opening gesture plays once. An unanswered prompt simply expires.
            return [Step("Drink_A_Base", "猜猜看吧！", 15, "guess")]
        if self.key == "dice":
            self.die = choices.rng.randint(1, 6)
            return [
                Step("Drink_B1", self._line("dice")),
                Step("Shuffle_B", "咕噜咕噜……", cue="roll"),
                Step("Victory_B" if self.die == 6 else "Standby_A15",
                     DIE_LINES[self.die - 1], 4, "die", True),
            ]
        if self.key == "fortune":
            side = choices.rng.choice("AB")
            return [
                Step("Drink_A1", self._line("fortune")),
                Step(f"Result_{side}1", "让我看看……"),
                Step(f"Result_{side}2", choices.draw(FORTUNES), 5),
            ]
        if self.key == "mint":
            return [
                Step("Drink_A_Base", "跟着这颗星，一起呼吸。"),
                Step("Standby_A04", "慢慢吸气", 3, "inhale", True),
                Step("Standby_A06", "轻轻呼气", 4, "exhale", True),
                Step("Standby_B01", self._line("mint"), 3),
            ]
        if self.key == "catch":
            return [
                Step("Cheers_C1", "等我抛出杯子再接！",
                     CLIP_MS["Cheers_C1"] / 1000 + choices.rng.uniform(.5, 1.7), "ready"),
                Step("Standby_A07", "就是现在！", .79, "flying"),
                *self._miss(self._line("miss")),
            ]
        if self.key == "nap":
            return [
                Step("Drink_C1", "喝完这口就……就……"),
                Step("Standby_C07", "睡着了，点点她试试？", 6, "asleep", True),
                Step("Standby_A06", "嘘，让她再睡一会儿。", 3),
            ]
        if self.key == "photo":
            return [
                Step("Drink_C2", "准备好，一起比耶！", cue="countdown"),
                Step("Drink_C2", self._line("photo"), 4, "pose"),
            ]
        raise ValueError(f"Unknown special drink: {self.key}")

    @property
    def won(self) -> bool | None:
        return None if self.side is None else self.guess == self.side

    def _toss(self, guess):
        self.guess = guess
        self.side = self._choices.rng.choice(tuple(COIN_SIDES))
        reveal = "是正面！再来一杯！" if self.side == "heads" else "反面！小兔子真可爱。"
        # The coin determines the face. Matching the guess determines her reaction.
        return [
            Step("Darling_Trick_CoinToss", "神明真是好欺骗呢。", cue="toss"),
            Step("Victory_B" if self.won else "Result_C", reveal, 1.6, "reveal", True),
            Step("Result_A2" if self.won else "Result_B2",
                 self._line("coin_win" if self.won else "coin_loss"), 4),
        ]

    @staticmethod
    def _miss(text):
        # One full wobble before replay is enabled, then continue the same loop.
        return [Step("Result_C", text), Step("Result_C", text, 3)]

    @property
    def step(self):
        return self.steps[0]

    @property
    def result(self):
        return len(self.steps) == 1 and self.step.cue != "guess"

    @property
    def clip_started(self):
        # Keep the authored final pose for the photo instead of restarting it.
        if self.step.cue == "pose":
            return self.started - CLIP_MS[self.step.clip] / 1000
        return self.started

    def tick(self, now):
        """Return the exact end time on completion, even after a suspended frame."""
        while self.started + self.step.duration - now <= 1e-9:
            if len(self.steps) == 1:
                return self.started + self.step.duration
            self.started += self.step.duration
            self.steps.pop(0)
        return None

    def act(self, key, now, *, pressed_at=None):
        cue = self.step.cue
        reaction = now if pressed_at is None else pressed_at
        if cue == "guess" and key in COIN_SIDES:
            if self.started + self.step.duration - now <= 1e-9:
                return False
            self.steps = self._toss(key)
        elif key == "grab" and (cue == "ready" or (cue == "flying" and reaction < self.started)):
            self.steps = self._miss(self._line("early"))
        elif key == "grab" and cue == "flying":
            ms = round((reaction - self.started) * 1000)
            score = f"接住啦！用了 {ms} 毫秒。"
            self.steps = [Step("Drink_B2", score), Step("Victory_B", score, 2, loop=True)]
        elif key == "wake" and cue == "asleep":
            self.steps = [Step("Standby_B02", "我醒了！"),
                          Step("Standby_A14", self._line("wake"), 4)]
        else:
            return False
        self.started = now
        return True

    def indicator(self, now, reduced):
        """Only changes to this value or the current step need an overlay repaint."""
        cue = self.step.cue
        elapsed = max(0, now - self.started)
        if cue == "guess":
            return max(0, ceil(self.step.duration - elapsed - 1e-9))
        if cue == "flying":
            # Keep the same catch window with a stationary, visible target in reduced mode.
            return .5 if reduced else min(1., elapsed / self.step.duration)
        if cue in ("inhale", "exhale"):
            fraction = elapsed / self.step.duration
            if cue == "exhale":
                fraction = 1 - fraction
            return ceil(self.step.duration - elapsed - 1e-9), 10 if reduced else round(6 + 11 * fraction)
        if cue == "countdown":
            return min(4, ceil(self.step.duration - elapsed - 1e-9))
        if cue == "roll" and not reduced:
            return (1, 4, 2, 6, 3, 5)[int(elapsed * 12) % 6]
        if cue == "die":
            return self.die
        return None
