"""Read-only Codex desktop/CLI telemetry. No prompt, reply or tool text leaves the parser."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
import json
import os
from pathlib import Path
import re
import sqlite3
from time import time


ACTIVE = {"working", "thinking", "running", "editing", "checking", "replying", "waiting"}
TERMINAL = {"done", "stopped", "failed"}
EVENTS = {
    "task_started": "working", "turn_started": "working", "task_complete": "done",
    "task_completed": "done", "turn_complete": "done", "turn_completed": "done",
    "turn_aborted": "stopped", "task_aborted": "stopped", "turn_failed": "failed",
    "task_failed": "failed", "error": "failed", "exec_command_begin": "running",
    "exec_command_end": "running", "patch_apply_begin": "editing", "patch_apply_end": "editing",
    "agent_reasoning": "thinking", "agent_message": "replying", "web_search_begin": "checking",
    "exec_approval_request": "waiting", "apply_patch_approval_request": "waiting",
    "request_user_input": "waiting", "request_permissions": "waiting",
}
ITEMS = {
    "reasoning": "thinking", "commandexecution": "running", "filechange": "editing",
    "websearch": "checking", "mcptoolcall": "checking", "imageview": "checking",
    "agentmessage": "replying", "usermessage": "working", "requestuserinput": "waiting",
}


def _windows_path(value: str) -> str:
    """Use the same spelling for extended and ordinary drive or UNC paths."""
    if value.startswith("\\\\?\\"):
        if value[4:8].upper() == "UNC\\":
            return "\\\\" + value[8:]
        if re.match(r"[A-Za-z]:\\", value[4:]):
            return value[4:]
    return value


def _codex_path(value) -> Path:
    # Path.resolve() on Windows preserves an explicit \\?\ prefix. pathlib
    # then treats it as a different drive when checking is_relative_to().
    path = Path(value)
    return Path(_windows_path(str(path))) if os.name == "nt" else path


def number(value):
    if type(value) in (int, float) and -1e14 < value < 1e14 and isfinite(value):
        return value
    return None


def timestamp(value):
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except (ValueError, OSError, OverflowError):
            return 0
    value = number(value) or 0
    if value > 1e11:
        value /= 1000
    return value if 0 < value < 1e10 else 0


def identifier(value):
    return value if isinstance(value, str) and re.fullmatch(r"[\w.+:/-]{1,96}", value) else ""


@dataclass(frozen=True)
class Limit:
    minutes: int | None
    remaining: float
    reset: float

    def available(self, now):
        return None if self.reset and self.reset <= now else self.remaining

    @property
    def period(self):
        m = self.minutes
        if not m:
            return "额度"
        if m == 10080:
            return "每周"
        if m % 1440 == 0:
            return f"{m // 1440} 天"
        return f"{m // 60} 小时" if m % 60 == 0 else f"{m} 分钟"


@dataclass(frozen=True)
class Quota:
    windows: tuple[Limit, ...]
    updated: float
    online: bool = False


def read_quota(data, now, *, online=False) -> Quota | None:
    """Accept the local snake_case snapshot and the app-server v2 response."""
    if not isinstance(data, dict):
        return None
    buckets = data.get("rateLimitsByLimitId")
    bucket = buckets.get("codex") if isinstance(buckets, dict) else None
    data = bucket or data.get("rateLimits", data)
    if not isinstance(data, dict) or data.get("limitId", data.get("limit_id")) not in (None, "codex"):
        return None
    windows = []
    for key in ("primary", "secondary"):
        window = data.get(key)
        if not isinstance(window, dict):
            continue
        used = number(window.get("usedPercent", window.get("used_percent")))
        if used is None:
            continue
        minutes = number(window.get("windowDurationMins", window.get("window_minutes")))
        minutes = int(minutes) if minutes and 1 <= minutes <= 525600 else None
        reset = timestamp(window.get("resetsAt", window.get("resets_at")))
        windows.append(Limit(minutes, min(100., max(0., 100 - used)), reset))
    return Quota(tuple(windows), now, online) if windows else None


@dataclass(frozen=True)
class Status:
    state: str = "idle"
    model: str = ""
    effort: str = ""
    started: float = 0
    updated: float = 0
    quota: Quota | None = None


class SessionTail:
    """Only consume complete lines. A large tool result must not stall the desktop."""
    MAX_BYTES = 2 * 1024 * 1024

    def __init__(self):
        self.offset = 0
        self.skip_partial = False
        self.user = True
        self.state = "idle"
        self.model = self.effort = self.turn = ""
        self.started = self.updated = 0
        self.quota = None

    def _settings(self, data):
        if isinstance(data, dict):
            self.model = identifier(data.get("model")) or self.model
            self.effort = identifier(data.get("effort") or data.get("reasoning_effort")) or self.effort

    def _consume(self, line, fallback):
        header = line[:160]
        if not any(key in header for key in (b'"event_msg"', b'"turn_context"', b'"session_meta"',
                                             b'"token_usage_record"', b'"response_item"')):
            return
        # Discard response text, reasoning records, blobs and command output.
        if b'"response_item"' in header and not (b'"function_call"' in header or b'"custom_tool_call"' in header):
            return
        if len(line) > 256 * 1024:
            return
        try:
            record = json.loads(line)
        except (ValueError, RecursionError):
            return
        if not isinstance(record, dict) or not isinstance(record.get("payload"), dict):
            return
        kind, p = record.get("type"), record["payload"]
        when = timestamp(record.get("timestamp")) or fallback
        if kind == "session_meta":
            source = p.get("source")
            self.user = not (isinstance(source, dict) and "subagent" in source
                             or source == "subagent" or p.get("thread_source") not in (None, "user"))
            return
        if kind in ("turn_context", "token_usage_record"):
            self._settings(p)
            self.updated = self.updated or when
            return
        tag = identifier(p.get("type"))
        if kind == "response_item":
            if tag not in ("function_call", "custom_tool_call"):
                return
            name = identifier(p.get("name")).split(".")[-1]
            state = {"apply_patch": "editing", "exec_command": "running",
                     "request_user_input": "waiting", "request_user_input_async": "waiting",
                     "request_permissions": "waiting"}.get(name)
        elif kind == "event_msg":
            if tag == "thread_settings_applied":
                self._settings(p.get("thread_settings"))
                self.updated = self.updated or when
                return
            if tag == "token_count":
                self.quota = read_quota(p.get("rate_limits"), when) or self.quota
                if self.quota:
                    self.updated = self.updated or when
                return
            state = EVENTS.get(tag)
            if tag in ("item_started", "item_completed") and isinstance(p.get("item"), dict):
                item = identifier(p["item"].get("type")).replace("_", "").lower()
                state = ITEMS.get(item)
        else:
            return
        if not state:
            return
        turn = identifier(p.get("turn_id"))
        if tag in ("task_started", "turn_started") or (turn and self.turn and turn != self.turn):
            self.started = timestamp(p.get("started_at")) or when
            self.state = "working"
        elif self.state in TERMINAL and state in ACTIVE:
            return  # Late bookkeeping on a finished turn is not a new task.
        if state in TERMINAL and self.state in ("stopped", "failed") and state == "done":
            return
        self.turn = turn or self.turn
        # A bounded initial tail can begin mid-turn. A completion record
        # carries the actual start even if we did not see the launch.
        self.started = timestamp(p.get("started_at")) or self.started or when
        self.updated = (timestamp(p.get("completed_at")) or when) if state in TERMINAL else when
        self.state = state

    def read(self, path: Path, now: float, model="", effort="") -> Status | None:
        stat = path.stat()
        if stat.st_size < self.offset:
            self.__init__()
        if not self.user:
            return None
        if stat.st_size > self.offset:
            with path.open("rb") as stream:
                if stat.st_size - self.offset > self.MAX_BYTES:
                    if not self.offset:
                        head = stream.read(128 * 1024)
                        for line in head[:head.rfind(b"\n")+1].splitlines():
                            self._consume(line, stat.st_mtime)
                            if not self.user:
                                return None
                    # A resumed thread may have years of history. Only read its tail.
                    self.offset = stat.st_size - self.MAX_BYTES
                    self.skip_partial = True
                stream.seek(self.offset)
                raw = stream.read(self.MAX_BYTES)
            end = raw.rfind(b"\n") + 1
            if not end and len(raw) == self.MAX_BYTES:
                self.offset += len(raw)
                self.skip_partial = True
            elif end:
                self.offset += end
                first = raw.find(b"\n") + 1 if self.skip_partial else 0
                self.skip_partial = False
                for line in raw[first:end].splitlines():
                    self._consume(line, stat.st_mtime)
                    if not self.user:
                        return None
        if not self.user or not self.updated:
            return None
        state = self.state
        age = now - self.updated
        if state in ACTIVE and age > 300:
            state = "quiet"
        elif state in TERMINAL and age > 600:
            state = "idle"
        return Status(state, self.model or identifier(model), self.effort or identifier(effort),
                      self.started, self.updated, self.quota)


class CodexFeed:
    """Track recent user conversations, never approval reviewers or sub-agents."""
    def __init__(self, home=None):
        self.home = _codex_path(home or os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser()
        self.sessions = (self.home / "sessions").resolve()
        self._tails = {}

    def _candidates(self):
        # The index finds a resumed conversation even when its file lives in
        # an old date folder. Restrict both the SQL columns and the path scope.
        indexes = (p for p in self.home.glob("state_*.sqlite") if p.stem[6:].isdigit())
        for db in sorted(indexes, key=lambda p: int(p.stem[6:]), reverse=True):
            try:
                with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=.05)) as con:
                    rows = con.execute("""
                        SELECT rollout_path, model, reasoning_effort FROM threads
                        WHERE archived=0 AND (thread_source IS NULL OR thread_source='user')
                        ORDER BY updated_at DESC LIMIT 6
                    """).fetchall()
                paths = [(_codex_path(p).resolve(), m, e) for p, m, e in rows if isinstance(p, str) and p]
                valid = [(p, m, e) for p, m, e in paths if p.is_relative_to(self.sessions)
                         and p.match("rollout-*.jsonl") and p.is_file()]
                # An empty result can mean every thread has been archived.
                # Only fall back to a directory scan for an absent/older index.
                return valid
            except (sqlite3.Error, OSError, ValueError):
                continue
        # Older clients can run without an index.
        paths = (p.resolve() for p in self.sessions.glob("**/rollout-*.jsonl"))
        recent = sorted((p for p in paths if p.is_relative_to(self.sessions)),
                        key=lambda p: p.stat().st_mtime, reverse=True)
        return [(p, "", "") for p in recent[:8]]

    def poll(self, now=None) -> Status:
        now = time() if now is None else now
        try:
            candidates = self._candidates()
        except (OSError, ValueError):
            return Status("unavailable")
        tails, states = {}, []
        for path, model, effort in candidates:
            tail = tails[path] = self._tails.get(path) or SessionTail()
            try:
                status = tail.read(path, now, model, effort)
            except OSError:
                continue
            if status:
                states.append(status)
        self._tails = tails
        return max(states, key=lambda s: (s.state in ACTIVE, s.updated), default=Status())
