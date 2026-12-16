"""Render the actual transparent widgets without touching the user's desktop."""

import os
from pathlib import Path
from random import Random
import sys

os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QRect
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication

from src.assets import Assets
from src.behavior import Behavior
from src.layout import Layout
from src.scene import Desk
from src.settings import Settings


def main():
    app = QApplication([])
    fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    if not QFontDatabase.families():
        for name in ("msyh.ttc", "msyhbd.ttc", "consola.ttf", "consolab.ttf"):
            QFontDatabase.addApplicationFont(str(fonts / name))
    directory = Path(__file__).resolve().parents[1] / "output" / "preview"
    directory.mkdir(parents=True, exist_ok=True)
    b = Behavior(0, Random(9))
    desk = Desk(Assets(), b, Settings())
    space = Layout.on_screen(QRect(0, 0, 1440, 900), 150)

    def capture(name, now):
        b.tick(now)
        desk.present(space, now)
        app.processEvents()
        if not desk.grab().save(str(directory / (name + ".png"))):
            raise OSError(name)

    capture("待机", 0)
    b.action("bell", 1)
    capture("点单", 1.7)
    for page, title, now in (("luck", "试手气", 1.8), ("special", "特调", 1.9)):
        if not b.action(f"page:{page}", now) or b.page != page:
            raise RuntimeError(f"Cannot preview menu page {page}")
        capture(title, now)
    b.action("page:regular", 1.95)
    b.action("soda", 2)
    capture("陪坐", 82)
    b.action("cup", 83)
    capture("结束陪坐", 83.1)
    b.action("confirm", 84)
    capture("亮杯", 84.8)
    capture("混洗", 85.39)
    capture("选杯", 87)
    b.action("pick2", 88)
    _, (_, drank), (_, end) = b.game.performance.phases
    capture("揭晓", 88.6)
    capture("回应", 88 + drank + .4)
    start = 88 + end + .5
    b.action("bell", start)
    b.action("rose", start + 1)
    capture("碰杯", start + 3.1)
    b.action("畏惧痛苦", start + 3.5)
    b.action("bell", start + 8)
    b.action("tea", start + 8.5)
    capture("打烊", start + 8.7)
    desk.close()


if __name__ == "__main__":
    main()
