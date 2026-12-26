"""Synthetic Codex sessions. Tests never need a login or the user's chat history."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import unittest
from uuid import uuid4

from src.codex_feed import CodexFeed, Limit, SessionTail, Status, _windows_path, read_quota


NOW = 1_790_000_000


def record(kind, payload, when=NOW):
    stamp = datetime.fromtimestamp(when, timezone.utc).isoformat().replace("+00:00", "Z")
    return json.dumps({"timestamp": stamp, "type": kind, "payload": payload}).encode() + b"\n"


def event(tag, when=NOW, **fields):
    return record("event_msg", {"type": tag, **fields}, when)


class WindowsPathTests(unittest.TestCase):
    def test_extended_drive_and_unc_only(self):
        self.assertEqual(_windows_path(r"\\?\C:\用户\会话"), r"C:\用户\会话")
        self.assertEqual(_windows_path(r"\\?\unc\host\share\logs"), r"\\host\share\logs")
        for path in (r"\\host\share\logs", r"\\?\GLOBALROOT\Device", r"\\.\C:\logs",
                     r"\\?\C:relative", r"\\?\Volume{abc}\logs", r"C:\logs"):
            self.assertEqual(_windows_path(path), path)


class LimitsTests(unittest.TestCase):
    def test_account_prefers_codex_bucket_and_does_not_assume_period_order(self):
        data = {"rateLimits": {"primary": {"usedPercent": 92}},
                "rateLimitsByLimitId": {"codex": {
                    "primary": {"usedPercent": 18, "windowDurationMins": 10080, "resetsAt": NOW+60},
                    "secondary": {"usedPercent": 52.5, "windowDurationMins": 300}}}}
        quota = read_quota(data, NOW, online=True)
        self.assertTrue(quota.online)
        a, b = quota.windows
        self.assertEqual((a.period, a.available(NOW)), ("每周", 82))
        self.assertIsNone(a.available(NOW + 60))
        self.assertEqual((b.period, b.available(NOW)), ("5 小时", 47.5))

    def test_missing_values_are_unknown_and_percentages_are_bounded(self):
        for invalid in (False, "33", None, float("nan"), float("inf")):
            self.assertIsNone(read_quota({"primary": {"used_percent": invalid}}, NOW))
        self.assertIsNone(read_quota({"limit_id": "other", "primary": {"used_percent": 3}}, NOW))
        data = {"primary": {"used_percent": -10, "window_minutes": 15},
                "secondary": {"used_percent": 150, "window_minutes": 1440}}
        quota = read_quota(data, NOW)
        self.assertEqual(quota.windows, (Limit(15, 100, 0), Limit(1440, 0, 0)))
        self.assertEqual([w.period for w in quota.windows], ["15 分钟", "1 天"])


class LocalFeedTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1] / "tmp" / f"feed-{uuid4().hex}"
        self.feed = CodexFeed(self.root)
        self.folder = self.root / "sessions/2026/12/25"
        self.folder.mkdir(parents=True)
        self.addCleanup(self.clean_files)
        self.file = self.folder / "rollout-user.jsonl"

    def clean_files(self):
        for item in reversed(sorted(self.root.rglob("*"))):
            if item.is_file():
                item.unlink()
            else:
                item.rmdir()
        self.root.rmdir()

    def append(self, *lines):
        with self.file.open("ab") as stream:
            for line in lines:
                stream.write(line)

    def test_incremental_read_ignores_incomplete_records_and_never_stores_text(self):
        self.assertEqual(self.feed.poll(NOW), Status())
        self.append(record("session_meta", {"source": "vscode", "thread_source": "user"}),
                    event("task_started", turn_id="first"),
                    record("turn_context", {"model": "gpt-demo", "effort": "persistent"}),
                    record("response_item", {"type": "message", "content": "PRIVATE"}),
                    event("item_completed", item={"type": "Reasoning", "content": "PRIVATE"}),
                    event("token_count", rate_limits={"primary": {
                        "used_percent": 5, "window_minutes": 10080, "resets_at": NOW + 100}}))
        s = self.feed.poll(NOW)
        self.assertEqual((s.state, s.model, s.effort), ("thinking", "gpt-demo", "persistent"))
        self.assertEqual(s.quota.windows[0].remaining, 95)
        tail = self.feed._tails[self.file.resolve()]
        self.assertNotIn("PRIVATE", repr(vars(tail)))
        offset = tail.offset
        part = event("item_completed", NOW+4, item={"type": "FileChange", "path": "PRIVATE"})
        self.append(part[:60])
        self.assertEqual(self.feed.poll(NOW+4), s)
        self.assertEqual(tail.offset, offset)
        self.append(part[60:], b"broken\n", b"{}\n", b"[]\n", event("token_count", rate_limits=None))
        updated = self.feed.poll(NOW+5)
        self.assertEqual(updated.state, "editing")
        self.assertEqual(updated.quota, s.quota)
        self.assertEqual(tail.offset, self.file.stat().st_size)
        self.assertNotIn("PRIVATE", repr(vars(tail)))
        self.file.write_bytes(event("task_started", NOW+10, turn_id="second"))
        self.assertEqual(self.feed.poll(NOW+10).state, "working")
        self.assertIsNone(self.feed.poll(NOW+10).quota)

    def test_transitions_quiet_task_abort_error_and_restart(self):
        self.append(event("task_started", NOW, turn_id="x"),
                    event("thread_settings_applied", thread_settings={
                        "model": "demo-latest", "reasoning_effort": "xhigh"}))
        for index, (tag, expected) in enumerate([
                ("exec_command_begin", "running"), ("exec_approval_request", "waiting"),
                ("patch_apply_begin", "editing"), ("agent_message", "replying"),
                ("turn_aborted", "stopped"), ("task_complete", "stopped")]):
            self.append(event(tag, NOW+index, turn_id="x"))
            s = self.feed.poll(NOW+index)
            self.assertEqual((s.state, s.model, s.effort), (expected, "demo-latest", "xhigh"))
        self.append(event("task_started", NOW+8, turn_id="y"))
        self.assertEqual(self.feed.poll(NOW+330).state, "quiet")
        self.append(event("error", NOW+331), event("task_complete", NOW+332))
        self.assertEqual(self.feed.poll(NOW+333).state, "failed")
        self.append(event("task_started", NOW+350), event("task_complete", NOW+355),
                    event("item_completed", NOW+356, item={"type": "AgentMessage"}))
        self.assertEqual(self.feed.poll(NOW+360).state, "done")
        self.assertEqual(self.feed.poll(NOW+999).state, "idle")

    def test_ignore_reviewers_and_prefer_active_user_over_completed_tasks(self):
        self.append(event("task_started"), event("item_completed", item={"type": "CommandExecution"}))
        (self.folder / "rollout-newer.jsonl").write_bytes(event("task_complete", NOW+3))
        (self.folder / "rollout-review.jsonl").write_bytes(
            record("session_meta", {"source": {"subagent": {"other": "guardian"}}}) +
            event("patch_apply_begin", NOW+5))
        self.assertEqual(self.feed.poll(NOW+6).state, "running")
        self.append(event("task_complete", NOW+7))
        self.assertEqual(self.feed.poll(NOW+8).updated, NOW+7)

    def test_completion_can_restore_the_true_start_after_a_mid_turn_attach(self):
        self.append(event("item_completed", NOW, turn_id="late", item={"type": "Reasoning"}),
                    event("task_complete", NOW+4, turn_id="late",
                          started_at=NOW-7200, completed_at=NOW+3))
        result = self.feed.poll(NOW+6)
        self.assertEqual((result.state, result.started, result.updated), ("done", NOW-7200, NOW+3))

    def test_large_results_skipped_on_start_and_when_appended(self):
        result = record("response_item", {"type": "function_call_output",
                                          "output": "x" * (SessionTail.MAX_BYTES + 4)})
        self.append(event("task_started"), record("turn_context", {"model": "model1", "effort": "high"}),
                    result, event("item_completed", NOW+1, item={"type": "WebSearch"}))
        s = self.feed.poll(NOW+2)
        self.assertEqual((s.model, s.effort, s.state), ("model1", "high", "checking"))
        self.append(result, event("task_complete", NOW+5))
        self.assertEqual(self.feed.poll(NOW+5).state, "done")

    @unittest.skipUnless(os.name == "nt", "Windows extended-length paths")
    def test_index_accepts_mixed_windows_prefixes_and_keeps_the_active_tail(self):
        # A resumed desktop thread may have a verbatim SQLite path even when
        # CODEX_HOME and older threads use ordinary drive paths.
        prefix = "\\\\?\\"
        self.append(event("task_started"), event("exec_command_begin", NOW+1))
        old = self.folder / "rollout-old.jsonl"
        old.write_bytes(event("task_complete", NOW-7200))
        outside = self.root / "sessions-other" / "rollout-elsewhere.jsonl"
        outside.parent.mkdir()
        outside.write_bytes(event("turn_started", NOW+5))
        db = sqlite3.connect(self.root / "state_5.sqlite")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE threads(rollout_path,model,reasoning_effort,archived,thread_source,updated_at)")
        db.executemany("INSERT INTO threads VALUES (?,?,?,?,?,?)", [
            (str(old), "old", "low", 0, "user", NOW-7200),
            (prefix+str(self.file), "current", "high", 0, "user", NOW),
            (prefix+str(outside), "outside", "low", 0, "user", NOW+5),
            (prefix+str(self.root / "sessions" / ".." / "sessions-other" / outside.name),
             "escaped", "low", 0, "user", NOW+5),
        ])
        db.commit()
        s = self.feed.poll(NOW+6)
        self.assertEqual((s.state, s.model, s.effort), ("running", "current", "high"))
        self.assertEqual(set(self.feed._tails), {self.file.resolve(), old.resolve()})
        tail = self.feed._tails[self.file.resolve()]
        db.execute("UPDATE threads SET rollout_path=? WHERE model='current'", (str(self.file),))
        db.commit()
        self.append(event("patch_apply_begin", NOW+7))
        self.assertEqual(self.feed.poll(NOW+8).state, "editing")
        self.assertIs(self.feed._tails[self.file.resolve()], tail)
        other = CodexFeed(prefix+str(self.root))
        self.assertEqual(other.poll(NOW+8).state, "editing")

    def test_read_only_index_respects_path_scope_archives_and_task_settings(self):
        self.append(event("task_started"), record("turn_context", {"effort": "persistent"}))
        outside = self.root / "rollout-outside.jsonl"
        outside.write_bytes(event("agent_message", NOW+5))
        archived = self.folder / "rollout-archived.jsonl"
        archived.write_bytes(event("turn_started", NOW+5))
        index = self.root / "state_5.sqlite"
        db = sqlite3.connect(index)
        db.execute("CREATE TABLE threads(rollout_path,model,reasoning_effort,archived,thread_source,updated_at)")
        db.executemany("INSERT INTO threads VALUES (?,?,?,?,?,?)", [
            (str(outside), "bad", "low", 0, "user", NOW+5),
            (str(archived), "old", "low", 1, "user", NOW+5),
            (str(self.file), "model2", "high", 0, "user", NOW),
        ])
        db.commit()
        db.close()
        before = index.read_bytes()
        s = self.feed.poll(NOW+6)
        self.assertEqual((s.model, s.effort), ("model2", "persistent"))
        self.assertEqual(index.read_bytes(), before)
        self.assertEqual(list(self.feed._tails), [self.file.resolve()])
        db = sqlite3.connect(index)
        db.execute("UPDATE threads SET archived=1")
        db.commit()
        db.close()
        self.assertEqual(self.feed.poll(NOW+7), Status())
        self.assertFalse(self.feed._tails)
