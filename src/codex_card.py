"""The optional Codex desk tag, detail card and short cosmetic reactions."""

from datetime import datetime

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetricsF

from .cards import CREAM, GOLD, INK, LEFT, MUTED, PINK, PLUM, face
from .codex_feed import ACTIVE, TERMINAL, Status


BADGE = QRectF(-174, -127, 86, 40)
MINT = "#93e2d0"
RIGHT = Qt.AlignRight | Qt.AlignVCenter
EFFORTS = {"none": "关闭", "minimal": "最低", "low": "低", "medium": "中", "high": "高",
           "xhigh": "极高", "max": "最高", "persistent": "持续"}

# Label, character pose, automatic line. Routine tool events only change her
# expression, so a busy task doesn't produce a stream of speech bubbles.
MOODS = {
    "idle": ("等任务", "Standby_A01", ""),
    "connecting": ("正在连接", "Standby_A01", ""),
    "working": ("进行中", "Standby_A07", ""),
    "thinking": ("思考中", "Standby_A09", ""),
    "running": ("执行命令", "Standby_A_Blink", ""),
    "editing": ("改文件", "Standby_A02", ""),
    "checking": ("查资料", "Standby_A07", ""),
    "replying": ("写回复", "Standby_A03", ""),
    "waiting": ("等你确认", "Proposal_A", "Darling，去看看 Codex 吧。"),
    "done": ("本轮完成", "Cheers_B", "忙完啦！这一杯敬你。"),
    "failed": ("任务出错", "Standby_A10", "卡住了吗？我陪你看。"),
    "stopped": ("已中断", "Standby_A11", "先歇会儿？我给你留座。"),
    "quiet": ("暂无更新", "Standby_A06", ""),
    "unavailable": ("读取失败", "Standby_A14", ""),
}


def percent(limit, now):
    value = limit.available(now)
    return "待更新" if value is None else f"剩 {round(value, 1):g}%"


def local_time(epoch, *, day=False):
    return datetime.fromtimestamp(epoch).strftime("%m/%d %H:%M" if day else "%H:%M")


class CodexCard:
    def __init__(self, connected_at=0.):
        self.status = Status("connecting")
        self.connected_at = connected_at
        self.opened = False
        self.notice = self.line = self.clip = ""
        self.since = self.until = 0.
        self._initialized = False

    @property
    def label(self):
        return MOODS[self.status.state][0]

    @property
    def tint(self):
        if self.status.state in ("waiting", "failed", "stopped", "unavailable"):
            return PINK
        if self.status.state in ACTIVE or self.status.state == "done":
            return MINT
        return GOLD

    @property
    def effort(self):
        key = self.status.effort
        return f"{EFFORTS[key]} · {key}" if key in EFFORTS else key or "未提供"

    @property
    def response(self):
        state = self.status.state
        if state == "done":
            return "碰个杯", "Cheers_A", "叮！这次也一起做到了。"
        if state in ("failed", "stopped"):
            return "安慰她", "Standby_A08", "嗯。有你在就好。"
        if state == "waiting":
            return "陪她等", "Standby_A04", "我在这儿等你点头。"
        if state == "thinking":
            return "给点灵感", "ProposalAccepted_B", "啊，有主意了！……好像是。"
        if state == "editing":
            return "递支笔", "Standby_A13", "借我写个名字。……写你的。"
        if state == "checking":
            return "一起找找", "Standby_A14", "先找找我的酒杯去哪儿了。"
        if state in ACTIVE:
            return "给她打气", "ProposalAccepted_A", "收到！给你也分一点好运。"
        return "打个招呼", "Standby_A15", "还没开工？先陪我坐坐。"

    def react(self, now):
        _, self.clip, self.line = self.response
        self.since, self.until = now, now + 3.5

    def dismiss(self):
        self.opened = False
        self.clip = self.line = ""

    def update(self, status: Status, notice: str, now: float, *, react: bool):
        old, initial = self.status, not self._initialized
        self._initialized = True
        self.status, self.notice = status, notice
        if not react or (old.state, old.started) == (status.state, status.started):
            return
        state = status.state
        if state not in ACTIVE | TERMINAL:
            self.clip = self.line = ""
            return
        # A short turn can both start and finish between two one-second polls.
        fresh_turn = self.connected_at and status.started >= self.connected_at and status.started > old.started
        if state in TERMINAL and not fresh_turn and (initial or old.state not in ACTIVE | {"quiet"}):
            self.clip = self.line = ""
            return  # Loading a historical result must not replay the celebration.
        if state in ACTIVE - {"waiting"} and old.state in ACTIVE - {"waiting"} and now < self.until:
            return
        _, self.clip, self.line = MOODS[state]
        if state in ACTIVE - {"waiting"} and old.state not in ACTIVE and not initial:
            self.line = "开工啦？我帮你看着。"
        self.since, self.until = now, now + (4. if self.line else 3.)

    def prepare(self, now, wall):
        if now >= self.until:
            self.clip = self.line = ""
        self.wall = wall
        return self.opened, self.status, self.notice, self.line, self.clip, int(wall) if self.opened else 0

    def draw(self, ui, rect):
        if self.opened:
            self._details(ui, rect)
            return
        over = ui.hover == "codex:open"
        ui.box(BADGE, PLUM if over else INK, GOLD if over else "#af795a", 9)
        ui.spark(BADGE.left()+15, BADGE.top()+13, 5, self.tint)
        ui.text(BADGE.adjusted(14, 3, 0, -20), "Codex", 12, CREAM, True)
        ui.text(BADGE.adjusted(0, 18, 0, -2), self.label, 13, self.tint, True)
        ui.buttons["codex:open"] = BADGE
        if self.line:
            ui.line(self.line, 260)

    def _details(self, ui, rect):
        x, y = rect.x(), rect.y()
        ui.panel(rect)
        ui.spark(x+19, y+21, 6, GOLD)
        ui.text(QRectF(x+30, y+7, 62, 26), "Codex", 16, CREAM, True, LEFT)
        chip = QRectF(x+91, y+10, 71, 22)
        ui.box(chip, self.tint, radius=11)
        ui.text(chip, self.label, 12, INK, True)
        if self.status.started and self.status.state in ACTIVE | TERMINAL:
            end = self.wall if self.status.state in ACTIVE else self.status.updated
            duration = max(0, int(end - self.status.started))
            minutes, seconds = divmod(duration, 60)
            clock = f"{minutes:02}:{seconds:02}" if minutes < 60 else f"{minutes//60}h{minutes%60:02}m"
            ui.text(QRectF(x+163, y+10, 61, 22), clock, 12, MUTED, mono=True)
        close = QRectF(x+224, y+6, 28, 28)
        ui.buttons["codex:close"] = close
        ui.text(close, "×", 19, GOLD if ui.hover == "codex:close" else MUTED)

        for row, label, value in ((40, "模型", self.status.model or "未检测到任务"),
                                  (62, "思考模式", self.effort)):
            ui.text(QRectF(x+15, y+row, 62, 20), label, 12, MUTED, False, LEFT)
            clipped = QFontMetricsF(face(13, True)).elidedText(value, Qt.ElideMiddle, 166)
            ui.text(QRectF(x+78, y+row, 170, 20), clipped, 13, CREAM, True, RIGHT)
        ui.box(QRectF(x+15, y+87, 234, 1), "#614156", radius=0)
        quota = self.status.quota
        if quota:
            for i, window in enumerate(quota.windows):
                top = y + (103 if len(quota.windows) == 1 else 91 + 32*i)
                label = f"{window.period}  {percent(window, self.wall)}"
                left = window.available(self.wall)
                tint = MUTED if left is None else PINK if left <= 15 else MINT
                ui.text(QRectF(x+15, top, 121, 20), label, 12, tint, True, LEFT)
                if window.reset and left is not None:
                    reset = local_time(window.reset, day=True) + " 重置"
                    ui.text(QRectF(x+131, top, 118, 20), reset, 11, MUTED, False, RIGHT)
                ui.box(QRectF(x+15, top+22, 234, 5), "#574056", radius=2.5)
                if left:
                    ui.box(QRectF(x+15, top+22, 234*left/100, 5), tint, radius=2.5)
            source = "账户查询" if quota.online else "本地记录"
            updated = f"{source} · {local_time(quota.updated, day=True)}"
        else:
            ui.text(QRectF(x+14, y+101, 236, 26), "暂未收到额度数据", 13, MUTED)
            updated = "本机尚无任务记录" if not self.status.updated else "会话未提供额度"
        ui.text(QRectF(x+12, y+154, 240, 20), updated, 11, MUTED)
        prompts = {"waiting": "请在 Codex 中确认", "done": "收工啦，要庆祝一下吗？",
                   "failed": "先喘口气，再想想办法。", "thinking": "嘘……让我再想想。",
                   "editing": "这里，还差一笔。", "running": "我替你盯着进度。"}
        line = self.line or self.notice or prompts.get(self.status.state, "要来桌边坐一会儿吗？")
        ui.text(QRectF(x+10, y+175, 244, 21), line, 12, GOLD, True)
        ui.button(QRectF(x+15, y+202, 108, 28), "codex:refresh", "联网刷新")
        ui.button(QRectF(x+132, y+202, 117, 28), "codex:react", self.response[0], True)
