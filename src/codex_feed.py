"""Read-only Codex desktop/CLI telemetry. No prompt, reply or tool text leaves the parser."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from heapq import nlargest
from math import isfinite
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from time import time

from .shot_compact import bridge_dir, signal_at


ACTIVE = {"working", "thinking", "running", "editing", "checking", "replying", "waiting",
          "compacting", "planning", "reviewing", "sleeping"}
TERMINAL = {"done", "stopped", "failed"}
# A real compaction can go quiet for more than five minutes. This only
# expires orphaned starts (e.g. after the client crashed without a Post).
COMPACTION_TIMEOUT = 30 * 60
EVENTS = {
    "task_started": "working", "turn_started": "working", "task_complete": "done",
    "task_completed": "done", "turn_complete": "done", "turn_completed": "done",
    "turn_aborted": "stopped", "task_aborted": "stopped", "turn_failed": "failed",
    "task_failed": "failed", "error": "failed", "exec_command_begin": "running",
    "exec_command_end": "running", "patch_apply_begin": "editing", "patch_apply_end": "editing",
    "agent_reasoning": "thinking", "agent_message": "replying", "web_search_begin": "checking",
    "exec_approval_request": "waiting", "apply_patch_approval_request": "waiting",
    "request_user_input": "waiting", "request_user_input_async": "waiting", "request_permissions": "waiting",
    "context_compaction_started": "compacting", "compaction_started": "compacting",
    "context_compaction_begin": "compacting", "compaction_begin": "compacting",
    "plan_update": "planning", "plan_updated": "planning", "entered_review_mode": "reviewing",
    "exited_review_mode": "working", "user_message": "working", "user_input_response": "working",
    "request_user_input_response": "working", "approval_response": "working",
}
ITEMS = {
    "reasoning": "thinking", "commandexecution": "running", "filechange": "editing",
    "websearch": "checking", "mcptoolcall": "checking", "imageview": "checking",
    "agentmessage": "replying", "usermessage": "working", "requestuserinput": "waiting",
    "plan": "planning", "enteredreviewmode": "reviewing", "exitedreviewmode": "working",
    "imagegeneration": "editing", "dynamictoolcall": "running", "sleep": "sleeping",
}
COMPACTED = {"context_compacted", "compaction_completed", "context_compaction_completed",
             "compaction_end", "context_compaction_end"}
TOOLS = {"apply_patch": "editing", "exec_command": "running", "shell_command": "running",
         "request_user_input": "waiting", "request_user_input_async": "waiting",
         "request_permissions": "waiting", "update_plan": "planning", "sleep": "sleeping",
         "web_search": "checking", "view_image": "checking"}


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


def default_home() -> Path:
    """The automatic location, without probing the filesystem."""
    return _codex_path(os.getenv("CODEX_HOME") or Path.home() / ".codex").expanduser()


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
    agents: tuple[str, ...] = ()
    compacted_at: float = 0
    request: str = ""
    request_at: float = 0
    turn_id: str = ""
    compaction_tracked: bool = False

    @property
    def agent_count(self):
        return len(self.agents)


def _tag(value):
    return identifier(value).replace("_", "").lower()


def _runtime_compaction(home, thread, turn, since, now):
    """Optional fallback for desktops that only persist the completed item.

    Restrict the query to a real compact span in this thread AND turn. Only
    its timestamp leaves SQLite. A token count or mention in tool text is
    never a start signal.
    """
    try:
        db = max((p for p in home.glob("logs_*.sqlite") if p.stem[5:].isdigit()),
                 key=lambda p: int(p.stem[5:]), default=None)
        if db is None or db.is_symlink():
            return 0
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=.025)) as con:
            row = con.execute("""
                SELECT ts, ts_nanos FROM logs
                WHERE thread_id=? AND ts BETWEEN ? AND ?
                  AND (target='codex_core::compact_remote_v2::attempt' OR
                       (target='feedback_tags' AND module_path='codex_feedback'))
                  AND instr(feedback_log_body, ':run_auto_compact{') > 0
                  AND (instr(feedback_log_body, ?) > 0 OR instr(feedback_log_body, ?) > 0)
                ORDER BY ts DESC, ts_nanos DESC LIMIT 1
            """, (thread, int(since), int(now), 'turn.id="' + turn + '"', "turn.id=" + turn + "}")).fetchone()
        if row and number(row[0]) and number(row[1]) is not None and 0 <= row[1] < 1e9:
            return row[0] + row[1] / 1e9
    except (sqlite3.Error, OSError, ValueError, RuntimeError):
        pass  # Missing, locked or incompatible runtime logs never disable the session feed.
    return 0


def _agent_changes(tag, item):
    """Only confirmed agent lifetimes count. Tool calls can fail, repeat or resume."""
    if tag == "subagentactivity":
        key = identifier(item.get("agent_thread_id") or item.get("agentThreadId"))
        kind = _tag(item.get("kind"))
        if key and kind in ("started", "resumed", "running"):
            yield key, True
        elif key and kind in ("completed", "closed", "failed", "interrupted", "stopped",
                              "errored", "shutdown", "cancelled", "aborted"):
            yield key, False
        return
    states = item.get("agentsStates") or item.get("agents_states") or item.get("statuses") or {}
    if not isinstance(states, dict):
        states = {}
    tool = _tag(item.get("tool"))
    if tag == "collabagenttoolcall":
        ids = item.get("receiverThreadIds") or item.get("receiver_thread_ids") or []
        if isinstance(ids, list) and _tag(item.get("status")) != "failed":
            for key in ids:
                if identifier(key) and key not in states and tool in ("spawnagent", "resumeagent", "closeagent"):
                    yield key, tool != "closeagent"
    elif tag in ("collabagentspawnend", "collabagentcloseend", "collabagentresumeend"):
        key = identifier(item.get("new_thread_id") or item.get("receiver_thread_id"))
        if key:
            yield key, tag != "collabagentcloseend" and _tag(item.get("status")) not in (
                "failed", "errored", "completed", "shutdown", "notfound")
    for key, data in states.items():
        status = _tag(data.get("status") if isinstance(data, dict) else data)
        if identifier(key) and status:
            if status in ("pendinginit", "running", "started"):
                yield key, True
            elif status in ("interrupted", "completed", "errored", "shutdown", "notfound", "failed"):
                yield key, False


class SessionTail:
    """Only consume complete lines. A large tool result must not stall the desktop."""
    MAX_BYTES = 2 * 1024 * 1024
    # An attachment or tool output can separate a spawn from the latest event.
    # At startup or after a burst, scan bounded lines for lifecycle events only.
    MAX_LOOKBACK = 16 * 1024 * 1024

    def __init__(self):
        self.offset = 0
        self.skip_partial = False
        self.user = True
        self.has_meta = False
        self.state = "idle"
        self.model = self.effort = self.turn = self.thread = ""
        self.started = self.updated = 0
        self.quota = None
        self._reset_activity()

    def _reset_activity(self):
        self._agents = {}
        self._compact_start = self._last_signal = self._last_probe = 0
        self._async_question = False
        self._mode = self.request = ""
        self.compacted_at = self.request_at = 0

    def _sync_compaction(self, signals, runtime, now):
        if self.state not in ACTIVE or not self.thread or not self.turn:
            return
        signal = signal_at(signals, self.thread, self.turn)
        if signal:
            event, stamp = signal
            if (max(self._last_signal, now - COMPACTION_TIMEOUT) < stamp <= now + 2
                    and stamp >= self.started - 1):
                self._last_signal = stamp
                if event == "PreCompact" and stamp > self.compacted_at:
                    self._compact_start = stamp
                elif event == "PostCompact" and stamp >= self._compact_start:
                    self.compacted_at = max(self.compacted_at, stamp)
                    if self.updated <= stamp:
                        self.state = "working"
                self.updated = max(self.updated, stamp)
        if not runtime or (self._compact_start > self.compacted_at
                           and now - self._compact_start <= COMPACTION_TIMEOUT):
            return
        # Runtime logs flush in batches, so overlap probes. Once a start is
        # observed, only the hook / transcript can close the interval.
        since = max(self.started - 1, self.compacted_at, self._last_probe - 30, now - COMPACTION_TIMEOUT)
        self._last_probe = now
        stamp = _runtime_compaction(runtime, self.thread, self.turn, since, now)
        if stamp > since and stamp <= now + 1:
            self._compact_start = stamp
            self.updated = max(self.updated, stamp)

    def _settings(self, data):
        if isinstance(data, dict):
            self.model = identifier(data.get("model")) or self.model
            self.effort = identifier(data.get("effort") or data.get("reasoning_effort")) or self.effort

    def _consume(self, line, fallback):
        header = line[:160]
        # A compaction snapshot can contain a very large replacement history.
        # Read its envelope only. Modern desktops also emit a tiny item_completed.
        if b'"compacted"' in header:
            marker = re.match(rb'^\s*\{\s*"timestamp"\s*:\s*("[\dT:.Z+-]+"|(?:0|[1-9]\d*)(?:\.\d+)?)'
                              rb'\s*,\s*"type"\s*:\s*"compacted"', header)
            if marker and self.state in ACTIVE:
                self.compacted_at = max(self.compacted_at, timestamp(json.loads(marker[1])) or fallback)
                self.updated = max(self.updated, self.compacted_at)
                return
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
            self.has_meta = True
            self.thread = identifier(p.get("id"))
            source = p.get("source")
            self.user = not (isinstance(source, dict) and "subagent" in source
                             or source == "subagent" or p.get("thread_source") not in (None, "user"))
            return
        if kind in ("turn_context", "token_usage_record"):
            self._settings(p)
            self.updated = self.updated or when
            return
        tag = identifier(p.get("type"))
        name = item = ""
        data = {}
        if kind == "response_item":
            if tag not in ("function_call", "custom_tool_call"):
                return
            name = identifier(p.get("name")).split(".")[-1]
            state = TOOLS.get(name)
        elif kind == "event_msg":
            self.thread = self.thread or identifier(p.get("thread_id"))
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
                data = p["item"]
                item = _tag(data.get("type"))
                state = ITEMS.get(item)
                if item == "contextcompaction":
                    state = "compacting" if tag == "item_started" else "compacted"
                elif item in ("subagentactivity", "collabagenttoolcall"):
                    state = "agents"
                elif item == "sleep" and tag == "item_completed":
                    state = "working"
            elif tag in COMPACTED:
                state = "compacted"
            elif tag in ("collab_agent_spawn_end", "collab_agent_close_end", "collab_agent_resume_end",
                         "collab_waiting_end", "sub_agent_activity"):
                item, data, state = _tag(tag), p, "agents"
        else:
            return
        if not state:
            return
        turn = identifier(p.get("turn_id"))
        if tag in ("task_started", "turn_started") or (turn and self.turn and turn != self.turn):
            self._reset_activity()
            self.turn = turn
            self.started = timestamp(p.get("started_at")) or when
            self.state = "working"
            if _tag(p.get("collaboration_mode_kind")) == "plan":
                self._mode = state = "planning"
        elif self.state in TERMINAL and state not in TERMINAL:
            return  # Late bookkeeping on a finished turn is not a new task.
        if state in TERMINAL and self.state in ("stopped", "failed") and state == "done":
            return
        self.turn = turn or self.turn
        # A bounded initial tail can begin mid-turn. A completion record
        # carries the actual start even if we did not see the launch.
        self.started = timestamp(p.get("started_at")) or self.started or when
        self.updated = (timestamp(p.get("completed_at")) or when) if state in TERMINAL else when
        if state in TERMINAL:
            self._reset_activity()
        elif state == "agents":
            for key, active in _agent_changes(item, data):
                if active:
                    self._agents[key] = None
                else:
                    self._agents.pop(key, None)
            if self.state == "idle":
                self.state = "working"
            return
        elif state == "compacting":
            self._compact_start = when
            # Layer the reading pose over the underlying work state, just
            # like hook starts. Late tool completions do not close the book.
            state = "working"
        elif state == "compacted":
            self.compacted_at = max(when, self.compacted_at)
            state = "working"
        elif state == "waiting":
            self._async_question = (name or tag) == "request_user_input_async"
            self.request = ("approval" if "approval" in tag or "permissions" in (name or tag)
                            else "question")
            self.request_at = when
        elif (not self._async_question or item == "usermessage" or tag in
              ("user_message", "user_input_response", "request_user_input_response", "approval_response")):
            self.request = ""
            self.request_at = 0
            self._async_question = False
        if item == "enteredreviewmode" or tag == "entered_review_mode":
            self._mode = "reviewing"
        elif item == "exitedreviewmode" or tag == "exited_review_mode":
            self._mode = ""
        if self._mode and state in ("thinking", "working"):
            state = self._mode
        self.state = state

    def _catch_up(self, stream, stop, fallback):
        """Recover turn/agent boundaries without buffering old images or transcripts."""
        start = max(self.offset, stop - self.MAX_LOOKBACK)
        if start > self.offset:
            if not self.offset:
                head = stream.read(min(start, 128 * 1024))
                for line in head[:head.rfind(b"\n")+1].splitlines():
                    if b'"session_meta"' in line[:160] or b'"turn_context"' in line[:160]:
                        self._consume(line, fallback)
            self.offset = start
            stream.seek(start-1)
            self.skip_partial = stream.read(1) != b"\n"
        else:
            stream.seek(start)
        while self.user and self.offset < stop:
            line = stream.readline(256 * 1024)
            if not line:
                break
            self.offset += len(line)
            skip, self.skip_partial = self.skip_partial, not line.endswith(b"\n")
            if skip or self.skip_partial:
                continue
            header = line[:420]
            if b'"response_item"' in header and b'"request_user_input' not in header:
                continue
            if b'"item_completed"' in header or b'"item_started"' in header:
                if not any(tag in header for tag in (b'AgentActivity', b'AgentToolCall', b'ContextCompaction',
                                                     b'UserMessage', b'ReviewMode', b'agent_activity',
                                                     b'agent_tool_call', b'context_compaction', b'user_message')):
                    continue
            self._consume(line, fallback)

    def read(self, path: Path, now: float, model="", effort="", *, signals=None, runtime=None) -> Status | None:
        stat = path.stat()
        if stat.st_size < self.offset:
            self.__init__()
        if not self.user:
            return None
        if stat.st_size > self.offset:
            with path.open("rb") as stream:
                if stat.st_size - self.offset > self.MAX_BYTES:
                    self._catch_up(stream, stat.st_size - self.MAX_BYTES, stat.st_mtime)
                    if not self.user:
                        return None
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
        self._sync_compaction(signals, runtime, now)
        reading = (self._compact_start > self.compacted_at
                   and now - self._compact_start <= COMPACTION_TIMEOUT)
        state = "waiting" if self.request else "compacting" if reading else self.state
        updated = max(self.updated, self._compact_start, self.compacted_at)
        age = now - updated
        if state in ACTIVE and not reading and age > 300:
            state = "quiet"
        elif state in TERMINAL and age > 600:
            state = "idle"
        return Status(state, self.model or identifier(model), self.effort or identifier(effort),
                      self.started, updated, self.quota,
                      tuple(self._agents) if state in ACTIVE else (), self.compacted_at,
                      self.request if state == "waiting" else "", self.request_at, self.turn,
                      bool(self._compact_start or self._last_signal))


def _manual_target(path: Path):
    """Check the saved selection on every poll, including after a drive reconnects."""
    if not path.is_absolute() or "\0" in str(path):
        raise ValueError("请填写完整的绝对路径。")
    if path.match("rollout-*.jsonl"):
        target = path.resolve(strict=True)
        if not target.is_file() or not target.match("rollout-*.jsonl"):
            raise ValueError("请选择 rollout-*.jsonl 会话文件。")
        return "file", target
    direct = path.name.casefold() == "sessions"
    sessions = (path if direct else path / "sessions").resolve(strict=True)
    # glob() can silently return no matches on a permissions error.
    with os.scandir(sessions):
        pass
    return ("scan" if direct else "index"), sessions


def validate_location(value, *, inspect_file=True) -> str:
    """Validate a manual choice before saving. Keep a sessions link's own name."""
    try:
        if isinstance(value, str):
            value = value.strip()
            if value.startswith('"') and value.endswith('"'):
                value = value[1:-1]
        path = _codex_path(value).expanduser()
        mode, target = _manual_target(path)
        if mode == "file" and inspect_file:
            tail = SessionTail()
            status = tail.read(target, time())
            if not tail.user:
                raise ValueError("这是后台任务，请选择用户会话。")
            if not status and not tail.has_meta:
                raise ValueError("未识别到 Codex 会话记录，请检查所选文件。")
        return os.path.abspath(path)
    except (OSError, TypeError, RuntimeError) as exc:
        raise ValueError("无法读取该路径。请选择包含 sessions 的 Codex 主目录、"
                         "sessions 文件夹或 rollout-*.jsonl 会话文件。") from exc


def _log_times(sessions):
    """Windows directory listings already include modification times."""
    pending = [sessions]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if entry.is_dir(follow_symlinks=False):
                        if (os.name == "nt" and entry.stat(follow_symlinks=False).st_reparse_tag
                                == stat.IO_REPARSE_TAG_MOUNT_POINT):
                            continue  # Do not follow Windows junctions into other trees.
                        pending.append(entry.path)
                        continue
                    name = os.path.normcase(entry.name)
                    if (name.startswith("rollout-") and name.endswith(".jsonl")
                            and entry.is_file(follow_symlinks=False)):
                        try:
                            yield entry.stat(follow_symlinks=False).st_mtime_ns, entry.path
                        except OSError:
                            continue  # Rotated while enumerating.
        except OSError:
            if directory == sessions:
                raise


class CodexFeed:
    """Track recent user conversations, never approval reviewers or sub-agents."""
    def __init__(self, home=None):
        self.home = _codex_path(home).expanduser() if home else default_home()
        self.sessions = self.home / "sessions"
        self.runtime = self.home
        bridge = bridge_dir() if home is None else None
        self.signals = bridge / "signals" if bridge else None
        self._manual = None
        self._tails = {}

    @classmethod
    def from_location(cls, location=None):
        """Restore a validated path without touching a possibly offline drive on the UI thread."""
        if not location:
            return cls()
        path = _codex_path(location)
        feed = cls(path.parent if path.name.casefold() == "sessions" or path.match("rollout-*.jsonl") else path)
        bridge = bridge_dir()
        feed.signals = bridge / "signals" if bridge else None
        if path.match("rollout-*.jsonl"):
            feed.runtime = next((p.parent for p in path.parents if p.name.casefold() == "sessions"), None)
        feed._manual = path
        return feed

    def _candidates(self):
        if self._manual is not None:
            mode, sessions = _manual_target(self._manual)
            if mode == "file":
                return [(sessions, "", "")]
            if mode == "scan":
                return self._scan(sessions)
        else:
            sessions = self.sessions.resolve()
            if not sessions.is_dir():
                return []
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
                valid = [(p, m, e) for p, m, e in paths if p.is_relative_to(sessions)
                         and p.match("rollout-*.jsonl") and p.is_file()]
                # An empty result can mean every thread has been archived.
                # Only fall back to a directory scan for an absent/older index.
                return valid
            except (sqlite3.Error, OSError, ValueError):
                continue
        # Older clients can run without an index.
        return self._scan(sessions)

    @staticmethod
    def _scan(sessions):
        # Resolve only the short list, even for years of daily session folders.
        recent = []
        for _, name in nlargest(8, _log_times(sessions)):
            path = Path(name).resolve()
            if path.is_relative_to(sessions) and path.match("rollout-*.jsonl") and path.is_file():
                recent.append((path, "", ""))
        return recent

    def poll(self, now=None) -> Status:
        now = time() if now is None else now
        try:
            candidates = self._candidates()
        except (OSError, ValueError, RuntimeError):
            self._tails.clear()
            return Status("unavailable")
        tails, states = {}, []
        for path, model, effort in candidates:
            tail = tails[path] = self._tails.get(path) or SessionTail()
            try:
                status = tail.read(path, now, model, effort, signals=self.signals, runtime=self.runtime)
            except OSError:
                del tails[path]
                continue
            if status:
                states.append(status)
        self._tails = tails
        if self._manual is not None and candidates:
            if not tails:
                return Status("unavailable")
            if self._manual.match("rollout-*.jsonl") and not states:
                tail = next(iter(tails.values()))
                if not tail.user or not tail.has_meta:
                    return Status("unavailable")
        return max(states, key=lambda s: (s.state in ACTIVE, s.updated), default=Status())
