"""Local preferences. Only a confirmed closing can leave a coaster on disk."""

from dataclasses import asdict, dataclass
from datetime import date
import json
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths


from .buzz import Buzz, BuzzState
from .dialogue import STAMPS as CHOICES, VISIT

STAMPS = (*CHOICES, VISIT)
# Through v0.2.0 the saved coaster used the previous button captions.
LEGACY_STAMPS = {"搞定了": "吞下痛苦", "撑过了": "畏惧痛苦"}
SCALES = range(75, 151, 5)
EDGES = ("top", "bottom", "left", "right")


def default_path() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    return Path(base) / "settings.json"


@dataclass
class Settings:
    percent: int = 100
    frequency: int = 20
    reduced: bool = False
    remember: bool = True
    coaster: dict[str, str] | None = None
    edge: str = "bottom"
    buzz: BuzzState | None = None
    codex_location: str = ""

    @classmethod
    def load(cls, path: Path) -> "Settings":
        settings = cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                return settings
            for name, values in (("percent", SCALES), ("frequency", (0, 10, 20))):
                value = data.get(name)
                if type(value) is int and value in values:
                    setattr(settings, name, value)
            for name in ("reduced", "remember"):
                if isinstance(data.get(name), bool):
                    setattr(settings, name, data[name])
            if data.get("edge") in EDGES:
                settings.edge = data["edge"]
            # A temporarily missing drive must not reset a manual selection.
            # Loading ordinary preferences never probes a Codex directory.
            location = data.get("codex_location")
            if (isinstance(location, str) and Path(location).is_absolute()
                    and not any(ord(c) < 32 or "\ud800" <= c <= "\udfff" for c in location)):
                settings.codex_location = location
            settings.buzz = Buzz.parse(data.get("buzz"))
            card = data.get("coaster")
            if settings.remember and isinstance(card, dict) and isinstance(card.get("stamp"), str):
                stamp = LEGACY_STAMPS.get(card["stamp"], card["stamp"])
                if stamp in STAMPS:
                    day = date.fromisoformat(card["date"])
                    settings.coaster = {"stamp": stamp, "date": day.isoformat()}
        except (OSError, KeyError, TypeError, ValueError, RecursionError):
            # Corrupt or older fields must not prevent opening the bar.
            pass
        return settings

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(asdict(self), ensure_ascii=False, indent=2).encode("utf-8")
        file = QSaveFile(str(path))
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            raise OSError(file.errorString())
        if file.write(raw) != len(raw) or not file.commit():
            raise OSError(file.errorString())

    def close_shop(self, stamp: str) -> None:
        self.coaster = None
        if self.remember and stamp in STAMPS:
            self.coaster = {"stamp": stamp, "date": date.today().isoformat()}

    def take_coaster(self) -> str | None:
        card, self.coaster = self.coaster, None
        return card["stamp"] if self.remember and card else None

    def set_memory(self, enabled: bool) -> None:
        self.remember = enabled
        if not enabled:
            self.coaster = None
