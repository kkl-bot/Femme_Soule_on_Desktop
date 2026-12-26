"""Synthetic Codex sessions. Tests never need a login or the user's chat history."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.codex_feed import (CodexFeed, Limit, SessionTail, Status, _windows_path, default_home,
                            read_quota, validate_location)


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

    def test_automatic_location_still_follows_codex_home(self):
        with patch.dict(os.environ, CODEX_HOME=str(self.root)):
            self.assertEqual(default_home(), self.root)
            self.append(event("task_started"))
            for location in (None, ""):
                self.assertEqual(CodexFeed.from_location(location).poll(NOW).state, "working")
        self.assertEqual(CodexFeed(self.root / "missing").poll(NOW), Status())

    def test_manual_home_uses_index_sessions_folder_bypasses_stale_index(self):
        self.append(event("task_started"), event("patch_apply_begin", NOW+1))
        old = self.folder / "rollout-old.jsonl"
        old.write_bytes(event("task_complete", NOW-7200))
        (self.folder / "rollout-agent.jsonl").write_bytes(
            record("session_meta", {"source": "subagent"}) + event("agent_message", NOW+2))
        db = sqlite3.connect(self.root / "state_5.sqlite")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE threads(rollout_path,model,reasoning_effort,archived,thread_source,updated_at)")
        db.execute("INSERT INTO threads VALUES (?,?,?,?,?,?)", (str(old), "old", "low", 0, "user", NOW-7200))
        db.commit()
        home = validate_location(f' "{self.root}" ')
        sessions = validate_location(self.root / "sessions")
        self.assertEqual(home, str(self.root))
        self.assertEqual(sessions, str(self.root / "sessions"))
        self.assertEqual(CodexFeed.from_location(home).poll(NOW+3).model, "old")
        with patch("src.codex_feed.sqlite3.connect", side_effect=AssertionError("unexpected index lookup")):
            self.assertEqual(CodexFeed.from_location(sessions).poll(NOW+3).state, "editing")

    def test_manual_file_tracks_only_that_user_task_and_recovers(self):
        self.append(event("exec_command_begin", NOW+2))
        chosen = self.root / "rollout-测试 文档.jsonl"
        chosen.write_bytes(event("task_started"))
        with patch.dict(os.environ, CODEX_HOME=str(self.root)):
            feed = CodexFeed.from_location(validate_location(chosen))
            self.assertEqual(feed.poll(NOW+3).state, "working")
            self.assertEqual(set(feed._tails), {chosen.resolve()})
            with chosen.open("ab") as stream:
                stream.write(event("task_complete", NOW+4))
            self.assertEqual(feed.poll(NOW+5).state, "done")
            chosen.unlink()
            self.assertEqual(feed.poll(NOW+6), Status("unavailable"))
            self.assertFalse(feed._tails)
            chosen.write_bytes(event("exec_approval_request", NOW+7))
            self.assertEqual(feed.poll(NOW+8).state, "waiting")

    def test_direct_scan_tracks_recent_files_even_when_resuming_an_old_date_folder(self):
        sessions = self.root / "sessions"
        older = sessions / "2025"
        older.mkdir()
        files = []
        for i in range(20):
            path = (self.folder if i else older) / f"rollout-{i}.jsonl"
            path.write_bytes(event("task_started", NOW+i))
            os.utime(path, (NOW+i, NOW+i))
            files.append(path.resolve())
        feed = CodexFeed.from_location(sessions)
        self.assertEqual(feed.poll(NOW+30).updated, NOW+19)
        self.assertEqual(set(feed._tails), set(files[-8:]))
        files[0].write_bytes(event("patch_apply_begin", NOW+31))
        os.utime(files[0], (NOW+31, NOW+31))
        self.assertEqual(feed.poll(NOW+32).state, "editing")
        self.assertEqual(set(feed._tails), {files[0], *files[-7:]})

    def test_missing_manual_directory_retries_without_automatic_fallback_or_gui_io(self):
        self.append(event("exec_command_begin"))
        other = self.root / "offline"
        with patch.dict(os.environ, CODEX_HOME=str(self.root)):
            for directory in (other, other / "sessions"):
                with patch.object(Path, "resolve", side_effect=AssertionError("GUI disk access")), \
                     patch.object(Path, "stat", side_effect=AssertionError("GUI disk access")):
                    feed = CodexFeed.from_location(directory)
                self.assertEqual(feed.poll(NOW), Status("unavailable"))
                sessions = other / "sessions"
                sessions.mkdir(parents=True)
                self.assertEqual(feed.poll(NOW), Status())
                target = sessions / self.file.name
                target.write_bytes(event("task_started"))
                self.assertEqual(feed.poll(NOW).state, "working")
                target.unlink()
                sessions.rmdir()
                self.assertEqual(feed.poll(NOW), Status("unavailable"))

    def test_validation_rejects_invalid_locations_and_background_records(self):
        invalid = self.root / "other.jsonl"
        invalid.write_bytes(event("task_started"))
        self.file.write_bytes(b"{}\n")
        for path in (None, "", "relative", self.folder, invalid, self.file,
                     self.root / "nonexistent", self.folder / "rollout-missing.jsonl"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "[\u4e00-\u9fff]"):
                validate_location(path)
        self.file.write_bytes(record("session_meta", {"thread_source": "guardian"}) + event("task_started"))
        with self.assertRaisesRegex(ValueError, "后台任务"):
            validate_location(self.file)
        self.assertNotIn(CodexFeed.from_location(self.file).poll(NOW).state, {"working", "running"})
        self.file.write_bytes(record("session_meta", {"source": "vscode", "thread_source": "user"}))
        self.assertEqual(validate_location(self.file), str(self.file))
        with patch.object(Path, "open", side_effect=PermissionError):
            with self.assertRaisesRegex(ValueError, "无法读取"):
                validate_location(self.file)
            self.assertEqual(CodexFeed.from_location(self.file).poll(NOW), Status("unavailable"))

    @unittest.skipUnless(os.name == "nt", "Windows extended-length paths")
    def test_manual_windows_paths_are_normalized(self):
        self.append(event("task_started"))
        for path in (self.root, self.root / "sessions", self.file):
            with self.subTest(path=path):
                extended = "\\\\?\\" + str(path)
                self.assertEqual(validate_location(extended), str(path))
                self.assertEqual(CodexFeed.from_location(extended).poll(NOW).state, "working")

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

    def test_subagent_lifetimes_are_unique_and_scoped_to_the_user_turn(self):
        def activity(key, kind):
            return event("item_completed", NOW+1, turn_id="a",
                         item={"type": "SubAgentActivity", "agent_thread_id": key, "kind": kind,
                               "agent_path": "/private", "prompt": "PRIVATE"})

        self.append(event("task_started", turn_id="a"), activity("first", "started"),
                    activity("first", "started"), activity("first", "interacted"),
                    activity("other", "interacted"), activity("second", "started"),
                    event("item_completed", NOW+2, turn_id="a", item={"type": "Reasoning"}))
        s = self.feed.poll(NOW+2)
        self.assertEqual((s.state, s.agent_count, s.agents), ("thinking", 2, ("first", "second")))
        self.assertNotIn("PRIVATE", repr(vars(self.feed._tails[self.file.resolve()])))
        self.append(activity("first", "completed"), activity("first", "completed"))
        self.assertEqual(self.feed.poll(NOW+3).agents, ("second",))
        self.append(activity("second", "interrupted"), activity("third", "started"))
        self.assertEqual(self.feed.poll(NOW+3).agents, ("third",))
        self.append(event("task_complete", NOW+4, turn_id="a"), activity("x", "started"))
        self.assertEqual(self.feed.poll(NOW+4).agent_count, 0)
        self.append(event("task_started", NOW+5, turn_id="b"))
        self.assertEqual(self.feed.poll(NOW+6).agents, ())

    def test_collab_tools_only_count_confirmed_live_agents(self):
        self.append(event("task_started"), event("collab_agent_spawn_end", new_thread_id="a"),
                    event("item_completed", item={"type": "collabAgentToolCall", "tool": "spawnAgent",
                                                  "receiverThreadIds": ["b"], "status": "completed"}),
                    event("item_completed", item={"type": "collabAgentToolCall", "tool": "spawnAgent",
                                                  "receiverThreadIds": ["c"], "status": "failed"}))
        self.assertEqual(self.feed.poll(NOW).agents, ("a", "b"))
        self.append(event("item_completed", item={"type": "collabAgentToolCall", "tool": "wait",
                          "agentsStates": {"a": {"status": "completed"}, "b": {"status": "running"}}}))
        self.assertEqual(self.feed.poll(NOW).agents, ("b",))
        self.append(event("collab_agent_close_end", receiver_thread_id="b"))
        self.assertEqual(self.feed.poll(NOW).agents, ())

    def test_async_question_persists_while_work_continues_until_the_reply(self):
        self.append(event("task_started", turn_id="q"),
                    record("response_item", {"type": "function_call", "name": "request_user_input_async",
                                             "arguments": "PRIVATE"}, NOW+1),
                    record("response_item", {"type": "function_call_output", "output": "accepted"}, NOW+2),
                    event("exec_command_begin", NOW+3), event("agent_reasoning", NOW+4))
        s = self.feed.poll(NOW+4)
        self.assertEqual((s.state, s.request, s.request_at), ("waiting", "question", NOW+1))
        self.append(event("item_completed", NOW+5, item={"type": "UserMessage", "content": "PRIVATE"}))
        self.assertEqual(self.feed.poll(NOW+5).state, "working")
        self.append(event("exec_approval_request", NOW+6))
        self.assertEqual(self.feed.poll(NOW+6).request, "approval")
        self.append(event("exec_command_begin", NOW+7))
        self.assertEqual(self.feed.poll(NOW+7).state, "running")
        self.append(event("request_permissions", NOW+8), event("turn_aborted", NOW+9))
        stopped = self.feed.poll(NOW+9)
        self.assertEqual((stopped.state, stopped.request), ("stopped", ""))

    def test_compaction_marker_survives_same_poll_and_does_not_read_replacement_history(self):
        self.append(event("task_started"), event("item_started", NOW+1, item={"type": "contextCompaction"}),
                    event("agent_reasoning", NOW+2))
        self.assertEqual(self.feed.poll(NOW+3).state, "compacting")
        blob = record("compacted", {"replacement_history": ["PRIVATE" * 42000]}, NOW+4)
        self.append(blob, event("item_completed", NOW+5, item={"type": "ContextCompaction"}),
                    event("exec_command_begin", NOW+6))
        current = self.feed.poll(NOW+6)
        self.assertEqual((current.state, current.compacted_at), ("running", NOW+5))
        self.assertNotIn("PRIVATE", repr(vars(self.feed._tails[self.file.resolve()])))
        self.append(event("task_complete", NOW+7), event("task_started", NOW+8))
        self.assertEqual(self.feed.poll(NOW+8).compacted_at, 0)
        self.append(record("compacted", {"message": "PRIVATE"}, NOW+9))
        self.assertEqual(self.feed.poll(NOW+9).compacted_at, NOW+9)
        self.append(event("context_compaction_started", NOW+10), event("context_compacted", NOW+11))
        self.assertEqual(self.feed.poll(NOW+11).compacted_at, NOW+11)

    def test_plan_review_and_sleep_only_activate_for_matching_events(self):
        self.append(event("task_started", collaboration_mode_kind="plan"), event("agent_reasoning"))
        self.assertEqual(self.feed.poll(NOW).state, "planning")
        self.append(event("task_started", NOW+1, collaboration_mode_kind="default"))
        for tag, kind, expected in (("item_completed", "EnteredReviewMode", "reviewing"),
                                    ("item_completed", "Reasoning", "reviewing"),
                                    ("item_completed", "ExitedReviewMode", "working"),
                                    ("item_started", "Sleep", "sleeping"),
                                    ("item_completed", "Sleep", "working"),
                                    ("item_completed", "Plan", "planning"),
                                    ("item_completed", "Reasoning", "thinking")):
            self.append(event(tag, NOW+2, item={"type": kind}))
            self.assertEqual(self.feed.poll(NOW+3).state, expected)

    def test_attach_after_large_tool_results_recovers_turn_and_active_helpers(self):
        blob = record("response_item", {"type": "function_call_output",
                                         "output": "x" * (SessionTail.MAX_BYTES + 500)})
        self.append(event("task_started", NOW-5000, turn_id="old"), blob,
                    event("task_started", NOW-1000, turn_id="main"),
                    event("item_completed", NOW-999, turn_id="main",
                          item={"type": "SubAgentActivity", "kind": "started", "agent_thread_id": "a"}),
                    blob, event("agent_reasoning", NOW, turn_id="main"))
        s = self.feed.poll(NOW)
        self.assertEqual((s.started, s.turn_id, s.agents, s.state), (NOW-1000, "main", ("a",), "thinking"))
        self.append(event("item_completed", NOW+1, turn_id="main",
                          item={"type": "SubAgentActivity", "kind": "completed", "agent_thread_id": "a"}),
                    blob, event("exec_command_begin", NOW+2))
        self.assertEqual(self.feed.poll(NOW+3).agents, ())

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
