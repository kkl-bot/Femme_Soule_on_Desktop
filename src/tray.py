"""One always-reachable menu, shared by the bar and the notification icon."""

from functools import partial

from PySide6.QtCore import Qt
from PySide6.QtGui import QActionGroup, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QStyleFactory

from .settings import EDGES, SCALES


EDGE_LABELS = {"top": "上边缘", "bottom": "下边缘", "left": "左边缘", "right": "右边缘"}


STYLE = """
QMenu {
    background: #2b1c35; color: #fff5e2; border: 1px solid #af795a;
    padding: 5px; font: 14px 'Microsoft YaHei UI';
}
QMenu::item { padding: 6px 25px 6px 12px; border-radius: 4px; }
QMenu::item:selected { background: #6b374f; color: #ffe6c0; }
QMenu::item:disabled { color: #a38397; }
QMenu::separator { height: 1px; margin: 5px 8px; background: #614156; }
QMenu::indicator:checked { background: #ffadbe; border-radius: 5px; width: 10px; height: 10px; }
QMenu::indicator:unchecked { border: 1px solid #9d748a; border-radius: 5px; width: 8px; height: 8px; }
QMenu::right-arrow { width: 10px; height: 10px; }
"""


def add(menu, title, callback, check=False):
    action = menu.addAction(title)
    action.setCheckable(check)
    if check:
        action.triggered.connect(callback)
    else:
        action.triggered.connect(lambda checked=False: callback())
    return action


def icon_for(assets):
    pixmap = QPixmap(128, 128)
    pixmap.fill(Qt.transparent)
    from PySide6.QtGui import QPainter
    with QPainter(pixmap) as painter:
        painter.drawImage(12, 0, assets.cup.scaledToHeight(128, Qt.FastTransformation))
    return QIcon(pixmap)


class Tray:
    def __init__(self, session):
        self.s = s = session
        self._fullscreen = s.full
        self.icon = QSystemTrayIcon(icon_for(s.assets))
        self.menu = m = QMenu()
        self.style = QStyleFactory.create("Fusion")
        m.setStyle(self.style)
        m.setStyleSheet(STYLE)
        m.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.show_action = add(m, "隐藏酒桌", self.toggle)
        self.recall = add(m, "叫她回来", s.recall)
        self.play = add(m, "猜一杯", lambda: s.action("cup"))
        self.order = add(m, "点单", lambda: s.action("bell"))
        self.reset_buzz = add(m, "重置微醺", lambda: s.action("reset_buzz"))
        m.addSeparator()
        self.sizes = m.addMenu("整体大小")
        self.options(self.sizes, "percent", [(n, f"{n}%") for n in SCALES])
        self.edges = m.addMenu("隐藏位置")
        self.options(self.edges, "edge", [(edge, EDGE_LABELS[edge]) for edge in EDGES])
        self.roam = m.addMenu("离桌巡游")
        self.options(self.roam, "frequency", [(20, "默认 · 20%"), (10, "低频 · 10%"), (0, "关闭自动巡游")])
        self.roam.addSeparator()
        self.bottom = add(self.roam, "去屏幕下沿", partial(s.leave, "screen"))
        self.window = add(self.roam, "沿窗口边缘走", partial(s.leave, "window"))
        self.reduced = add(m, "减弱动态", lambda enabled: s.preference("reduced", enabled), True)
        self.memory = add(m, "记住杯垫", lambda enabled: s.preference("remember", enabled), True)
        self.passing = add(m, "整只穿透", s.set_passthrough, True)
        m.addSeparator()
        add(m, "退出留一杯", QApplication.quit)
        self.icon.setContextMenu(m)
        self.icon.activated.connect(self.activate)
        m.aboutToShow.connect(self.open_menu)
        m.aboutToHide.connect(self.close_menu)
        for surface in s.surfaces:
            surface.context.connect(m.popup)
        s.changed.connect(self.sync)
        s.error.connect(self.warn)
        self.sync()

    def options(self, menu, key, values):
        menu.setStyle(self.style)
        group = QActionGroup(menu)
        for value, caption in values:
            action = menu.addAction(caption)
            action.setData(value)
            action.setCheckable(True)
            action.setChecked(getattr(self.s.settings, key) == value)
            action.triggered.connect(lambda checked, v=value: self.s.preference(key, v))
            group.addAction(action)

    def sync(self):
        s = self.s
        # Dismiss an existing topmost popup on the transition only. The
        # notification icon must still let the user reopen it deliberately.
        if s.full and not self._fullscreen:
            self.menu.close()
        self._fullscreen = s.full
        closed = s.behavior.mode == "closed"
        self.show_action.setText("重新开门" if closed else "显示酒桌" if s.manual_hide else "隐藏酒桌")
        self.recall.setEnabled(s.phase in ("leaving", "away"))
        self.bottom.setEnabled(s.can_leave)
        self.window.setEnabled(s.can_leave)
        clicking = not s.hidden and not s.passthrough and s.phase == "home"
        at_bar = clicking and s.behavior.mode in ("idle", "sit", "reply")
        self.order.setEnabled(at_bar)
        self.play.setEnabled(at_bar)
        buzz = s.behavior.buzz
        self.reset_buzz.setText(f"重置微醺　{buzz.value}/{buzz.MAX} · {'低中高'[buzz.level]}")
        self.reset_buzz.setEnabled(buzz.value > 0)
        self.sizes.setTitle(f"整体大小　{self.s.settings.percent}%")
        for menu, value in ((self.sizes, s.settings.percent), (self.edges, s.settings.edge),
                            (self.roam, s.settings.frequency)):
            for action in menu.actions():
                if action.isCheckable():
                    action.setChecked(action.data() == value)
        self.passing.setChecked(s.passthrough)
        self.reduced.setChecked(s.settings.reduced)
        self.memory.setChecked(s.settings.remember)
        if closed:
            state, tip = "已打烊", "左键重新开门，右键设置"
        elif s.full:
            state, tip = "全屏避让", "右键设置"
        elif s.manual_hide:
            state = f"已收至屏幕{EDGE_LABELS[s.settings.edge]}"
            tip = "点击手臂恢复，右键设置"
        else:
            state = "巡游中" if s.phase == "away" else "桌角小酒馆"
            tip = "左键隐藏酒桌，右键设置"
        if s.passthrough:
            tip = "穿透中，托盘左键恢复"
        self.icon.setToolTip(f"留一杯 · {state}\n{tip}")

    def open_menu(self):
        self.s.menu_open = True
        self.s.idle.reset(self.s.clock())
        self.sync()

    def close_menu(self):
        self.s.menu_open = False
        self.s.idle.reset(self.s.clock())

    def toggle(self):
        s = self.s
        s.set_hidden(not (s.manual_hide or s.behavior.mode == "closed"))

    def activate(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            if self.s.passthrough:
                self.s.set_passthrough(False)
                self.s.set_hidden(False)
            else:
                self.toggle()

    def warn(self, message):
        self.icon.showMessage("留一杯", message, QSystemTrayIcon.Warning, 4500)
