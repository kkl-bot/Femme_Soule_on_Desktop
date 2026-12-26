"""The optional Codex status card and the actor's task-driven performances."""

from collections import deque
from datetime import datetime

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetricsF

from .animations import CLIP_MS, Rotation
from .cards import CREAM, GOLD, INK, LEFT, MUTED, PINK, PLUM, face
from .codex_feed import ACTIVE, TERMINAL, Status
from .codex_props import GLASSES, draw_alert, draw_flight, draw_prop
from .dialogue import CODEX_ALERTS, CODEX_ASIDES, CODEX_OPENING, CODEX_REPLIES, CODEX_TOASTS


BADGE = QRectF(-174, -127, 86, 40)
MINT = "#93e2d0"
RIGHT = Qt.AlignRight | Qt.AlignVCenter
EFFORTS = {"none": "关闭", "minimal": "最低", "low": "低", "medium": "中", "high": "高",
           "xhigh": "极高", "max": "最高", "persistent": "持续"}

# An empty clip lets the normal idle rotation keep its pose and playback time.
MOODS = {
    "idle": ("等任务", ""),
    "connecting": ("正在连接", ""),
    "working": ("进行中", ""),
    "thinking": ("思考中", ""),
    "running": ("执行命令", "Standby_A_Blink"),
    "editing": ("改文件", "Standby_A13"),
    "checking": ("查资料", "Standby_A07"),
    "replying": ("写回复", "Standby_A03"),
    "compacting": ("压缩上下文", "Standby_A14"),
    "planning": ("做计划", "Standby_A02"),
    "reviewing": ("审查中", "Standby_A09"),
    "sleeping": ("等待中", "Standby_A04"),
    "waiting": ("等你确认", "Proposal_A"),
    "done": ("本轮完成", ""),
    "failed": ("任务出错", "Standby_A10"),
    "stopped": ("已中断", "Standby_A11"),
    "quiet": ("暂无更新", ""),
    "unavailable": ("读取失败", ""),
}
DRINKS = ("Drink_B2", "Drink_A2", "Drink_C2")
PROPS = {"editing", "replying", "checking", "reviewing", "running", "planning", "sleeping"}


def percent(limit, now):
    value = limit.available(now)
    return "待更新" if value is None else f"剩 {round(value, 1):g}%"


def local_time(epoch, *, day=False):
    return datetime.fromtimestamp(epoch).strftime("%m/%d %H:%M" if day else "%H:%M")


class CodexCard:
    """The information card always follows the feed. Only the actor may be busy."""

    def __init__(self, connected_at=0., *, rng=None):
        self.status = Status("connecting")
        self.connected_at = connected_at
        self.opened = False
        self.notice = self.line = self.clip = self.prop = self.alert = ""
        self.since = self.until = 0.
        self._book_since = self._book_until = 0.
        self._drink = ""
        self._finished = deque(maxlen=32)
        self._acknowledged = None
        self._rotation = Rotation(rng)
        self.glasses = {}
        self._slots = []
        self._initialized = self._responding = False
        self.performing = True
        self.motion = 0.

    @property
    def label(self):
        if self.status.state == "waiting":
            return {"question": "等你回答", "approval": "等你审批"}.get(self.status.request, "等你确认")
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
        if self.prop == "book":
            state = "compacting"
        elif self.glasses and state in ("thinking", "working"):
            state = "agents"
        elif state == "stopped":
            state = "failed"
        return CODEX_REPLIES.get(state, CODEX_REPLIES["working" if state in ACTIVE else "idle"])

    def react(self, now):
        if not self.performing:
            return
        self.acknowledge()
        self._drink = ""
        self._responding = True
        _, self.clip, self.line = self.response
        self.since, self.until = now, now + 3.5

    def _request_key(self):
        s = self.status
        return s.turn_id, s.started, s.request_at, s.request

    def acknowledge(self):
        if self.status.state == "waiting":
            self._acknowledged = self._request_key()
        self.alert = ""

    def silence(self):
        """Discard one-shots, preserving the card, live agent identities and data."""
        self.performing = False
        self._responding = False
        self.prop = self.alert = self.clip = self.line = self._drink = ""
        self.until = self._book_until = 0.

    def dismiss(self):
        self.silence()
        self.opened = False

    def _ongoing(self, now):
        state = self.status.state
        self.prop = state if state in PROPS else ""
        self.since = now
        self.clip = MOODS[state][1] if state in ACTIVE else ""
        if state == "waiting" and self._acknowledged != self._request_key():
            self.alert = self.status.request or "question"
        if state == "compacting" or (state in ACTIVE - {"waiting"} and now < self._book_until):
            self.prop = "book"
            self.clip = "Standby_A14"
            self.since = self._book_since

    def _finish(self, now):
        if self.status.state == "done":
            self._drink = self._rotation.draw(DRINKS, lead_first=True)
            family = self._drink.removeprefix("Drink_")
            self.clip = "Cheers_" + (family if family.startswith("C") else family[0])
            self.line = self._rotation.draw(CODEX_TOASTS, lead_first=True)
            duration = CLIP_MS[self.clip] / 1000
        elif self.status.state == "failed":
            self.clip, self.alert, duration = "Standby_A10", "failed", 9.
        else:
            self.clip, self.line, duration = "Standby_A11", CODEX_ASIDES["stopped"], 3.5
        self.since, self.until = now, now + duration

    def _team(self, agents):
        # Preserve each remaining cup's place as well as its style when a
        # neighbour finishes. Incoming helpers take the vacant places first.
        keep = set(agents)
        self.glasses = {k: v for k, v in self.glasses.items() if k in keep}
        self._slots = [k if k in keep else None for k in self._slots]
        empty = iter(i for i, k in enumerate(self._slots) if k is None)
        for key in agents:
            if key in self.glasses:
                continue
            self.glasses[key] = self._rotation.draw(GLASSES)
            index = next(empty, None)
            if index is None:
                self._slots.append(key)
            else:
                self._slots[index] = key
        while self._slots and self._slots[-1] is None:
            self._slots.pop()

    def update(self, status: Status, notice: str, now: float, *, react: bool):
        old, initial = self.status, not self._initialized
        self._initialized = True
        self.status, self.notice = status, notice
        if old.agents != status.agents:
            self._team(status.agents)
        state = status.state
        changed_turn = (old.turn_id or old.started) != (status.turn_id or status.started)
        changed_request = (old.request, old.request_at) != (status.request, status.request_at)
        compacted = status.compacted_at and (changed_turn or status.compacted_at != old.compacted_at)
        # A delayed Post may follow the transcript's end on a later poll.
        # Stop even a legacy completion-only animation in that case.
        closed = (self._book_until and status.compaction_tracked and state != "compacting")
        if not react:
            self.silence()
            return
        if old.state == state and not (changed_turn or changed_request or compacted or closed):
            return
        if state != "waiting":
            self._acknowledged = None
        # Give an explicit click time to finish across routine tool updates.
        # A real question, compaction or end of turn always takes precedence.
        if (self._responding and now < self.until and not changed_turn and not compacted and not closed
                and old.state in ACTIVE - {"waiting", "compacting"} and state in ACTIVE - {"waiting", "compacting"}):
            return
        self._responding = False
        self.performing = True
        self.prop = self.alert = self.clip = self.line = self._drink = ""
        self.until = 0.
        if (changed_turn or state not in ACTIVE or state == "waiting"
                or status.compaction_tracked or old.state == "compacting"):
            self._book_until = 0.
        if state in TERMINAL:
            # Do not toast old history or a different thread that became visible.
            key = state, status.turn_id or status.started
            observed = old.state in ACTIVE | {"quiet"} and not (
                old.turn_id and status.turn_id and old.turn_id != status.turn_id)
            fresh = self.connected_at and status.started >= self.connected_at and status.started > old.started
            if (observed or fresh) and (not key[1] or key not in self._finished):
                if key[1]:
                    self._finished.append(key)
                self._finish(now)
            return
        if state not in ACTIVE:
            return
        if state == "compacting":
            self._book_since = now
        elif (compacted and state != "waiting" and old.state != "compacting" and not status.compaction_tracked
              and status.compacted_at >= self.connected_at
              and status.updated - status.compacted_at <= 6):
            # Only legacy sources with no observable start get a short replay.
            self._book_since, self._book_until = now, now + 5.4
        self._ongoing(now)
        if state == "working" and old.state not in ACTIVE and not initial and not self.prop:
            self.line = self._rotation.draw(CODEX_OPENING, lead_first=True)
            self.until = now + 3.

    def prepare(self, now, wall, *, perform=True, reduced=False):
        self.wall = wall
        if not perform:
            self.silence()
        elif not self.performing:
            self.performing = True
            self._book_since = now
            self._ongoing(now)
        if self._book_until and now >= self._book_until:
            self._book_until = 0.
            if self.prop == "book" and not self.until:
                self._ongoing(now)
        if self.until and now >= self.until:
            if self._drink:
                self.clip, self._drink = self._drink, ""
                self.since = self.until
                self.until += CLIP_MS[self.clip] / 1000
            if now >= self.until:
                self.until = 0.
                self._responding = False
                self.line = self.alert = ""
                self._ongoing(now)
        animate = self.performing and (self.glasses or self.prop or self.alert)
        self.motion = int(now * 24) / 24 if animate and not reduced else 0.
        return (self.opened, self.status, self.notice, self.line, self.clip, self.prop, self.alert,
                self.performing, self.motion, int(wall) if self.opened else 0)

    @property
    def carrying_cup(self):
        return self.clip.startswith(("Cheers_", "Drink_"))

    def draw_props(self, ui, rect):
        if not self.performing:
            return
        if self.prop:
            t = max(0., self.motion - self._book_since) if self.prop == "book" else self.motion
            draw_prop(ui, self.prop, t, bookmark=self._responding)
        if self.glasses:
            styles = [self.glasses.get(k) for k in self._slots]
            draw_flight(ui, styles, self.motion, self.opened and rect.right() < 0)

    def draw(self, ui, rect):
        if self.opened:
            self._details(ui, rect)
        else:
            over = ui.hover == "codex:open"
            ui.box(BADGE, PLUM if over else INK, GOLD if over else "#af795a", 9)
            n = self.status.agent_count
            if n:
                ui.text(BADGE.adjusted(0, 3, 0, -20), f"Codex ×{n}", 12, CREAM, True)
            else:
                ui.spark(BADGE.left()+15, BADGE.top()+13, 5, self.tint)
                ui.text(BADGE.adjusted(14, 3, 0, -20), "Codex", 12, CREAM, True)
            ui.text(BADGE.adjusted(0, 18, 0, -2), self.label, 13, self.tint, True)
            ui.buttons["codex:open"] = BADGE
            if self.line and not self.alert:
                ui.line(self.line, 288)
        if self.alert and (not self.opened or rect.right() < 0):
            draw_alert(ui, self.alert, CODEX_ALERTS[self.alert], self.motion, self.opened)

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
            updated = "尚未读到任务记录" if not self.status.updated else "会话未提供额度"
        ui.text(QRectF(x+12, y+154, 240, 20), updated, 11, MUTED)
        state = self.status.state
        prompt = CODEX_ASIDES.get(state, "Darling，要来万魔殿坐坐吗？")
        if state == "unavailable" or (state == "idle" and not self.status.updated):
            prompt = "右键 → Codex → 读取路径"
        elif state == "waiting":
            prompt = "请回到 Codex 回答" if self.status.request == "question" else "请在 Codex 中确认"
        elif self.status.agents:
            prompt = f"子代理工作中  × {self.status.agent_count}"
        elif self.prop == "book":
            prompt = CODEX_ASIDES["compacting"]
        line = self.line or self.notice or prompt
        row = QRectF(x+10, y+175, 244, 21)
        if self.alert and rect.right() >= 0:
            ui.box(row, PINK, radius=5)
            ui.text(row, "Codex · " + self.label + "　×", 14, INK, True)
            ui.buttons["codex:ack"] = row
        else:
            ui.text(row, line, 12, GOLD, True)
        ui.button(QRectF(x+15, y+202, 108, 28), "codex:refresh", "联网刷新")
        reaction = QRectF(x+132, y+202, 117, 28)
        if self.performing:
            ui.button(reaction, "codex:react", self.response[0], True)
        else:
            ui.text(reaction, "巡游中", 12, MUTED)
