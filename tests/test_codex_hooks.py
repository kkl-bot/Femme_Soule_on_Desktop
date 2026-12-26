"""Synthetic compact notifications. Never edit a real Codex configuration."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

from src.codex_feed import CodexFeed, COMPACTION_TIMEOUT
from src.shot_compact import EVENTS, marker, notify, signal_at
from tools.codex_hooks import configure


NOW = 1_790_000_000


def message(event, trigger="auto", session="s1", turn="t1"):
    return {"session_id": session, "turn_id": turn, "hook_event_name": event, "trigger": trigger,
            "cwd": "PRIVATE", "transcript_path": "PRIVATE", "extra": "PRIVATE"}


class CompactHooks(unittest.TestCase):
    def setUp(self):
        self.root = Path(__file__).resolve().parents[1] / "tmp" / ("hooks-" + uuid4().hex)
        self.bridge = self.root / "notification script"
        self.signals = self.bridge / "signals"
        self.signals.mkdir(parents=True)
        self.addCleanup(self.clean)
        self.file = self.root / "sessions" / "2026" / "rollout-user.jsonl"
        self.file.parent.mkdir(parents=True)
        self.append("session_meta", NOW, id="s1", thread_source="user")
        self.append("event_msg", NOW, type="task_started", turn_id="t1")
        self.feed = CodexFeed(self.root)
        self.feed.signals = self.signals

    def clean(self):
        for f in reversed(sorted(self.root.rglob("*"))):
            f.unlink() if f.is_file() else f.rmdir()
        self.root.rmdir()

    def append(self, record, when, **fields):
        with self.file.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"timestamp": when, "type": record, "payload": fields}) + "\n")

    def test_notification_stores_only_phase_and_time_and_ignores_other_hooks(self):
        for bad in (None, [], {}, message("Stop"), message("PreCompact", "bad"),
                    message("PreCompact", session=None), message("PostCompact", turn="")):
            notify(self.signals, bad, NOW)
        self.assertFalse(list(self.signals.iterdir()))
        for event in EVENTS:
            notify(self.signals, message(event, session="my-thread", turn="my-turn"), NOW)
            path, = self.signals.iterdir()
            self.assertEqual(path.read_text().split(), [event, f"{NOW:.6f}"])
            self.assertNotIn("my-thread", path.name)
            self.assertNotIn("my-turn", path.name)
            self.assertEqual(signal_at(self.signals, "my-thread", "my-turn"), (event, NOW))

    def test_pre_to_post_outlives_quiet_timer_and_handles_repeated_compactions(self):
        for trigger, t in (("auto", NOW+1), ("manual", NOW+400)):
            notify(self.signals, message("PreCompact", trigger), t)
            self.assertEqual(self.feed.poll(t).state, "compacting")
            self.append("event_msg", t+10, type="exec_command_end")
            self.assertEqual(self.feed.poll(t+310).state, "compacting")
            # A restart halfway through the quiet period sees the same book.
            feed = CodexFeed.from_location(self.file)
            feed.signals = self.signals
            self.assertEqual(feed.poll(t+310).state, "compacting")
            notify(self.signals, message("PostCompact", trigger), t+312)
            end = self.feed.poll(t+312)
            self.assertEqual((end.state, end.compacted_at), ("working", t+312))
            self.assertTrue(end.compaction_tracked)
            self.append("event_msg", t+313, type="item_completed", item={"type": "ContextCompaction"})
            self.append("event_msg", t+314, type="agent_reasoning")
            state = self.feed.poll(t+315)
            self.assertEqual((state.state, state.compacted_at), ("thinking", t+313))
            self.assertTrue(state.compaction_tracked)

    def test_other_session_turn_old_future_and_corrupt_events_are_ignored(self):
        for session, turn, when in (("s2", "t1", NOW), ("s1", "t10", NOW),
                                    ("s1", "t1", NOW-60), ("s1", "t1", NOW+90)):
            notify(self.signals, message("PreCompact", session=session, turn=turn), when)
            self.assertEqual(self.feed.poll(NOW).state, "working")
        path = marker(self.signals, "s1", "t1")
        for value in (b"\xff", b"PreCompact nan", b"PostCompact inf", b"unknown 123"):
            path.write_bytes(value)
            self.assertEqual(self.feed.poll(NOW).state, "working")
        notify(self.signals, message("PreCompact"), NOW+1)
        self.append("event_msg", NOW+3, type="turn_aborted", turn_id="t1")
        self.assertEqual(self.feed.poll(NOW+3).state, "stopped")
        self.append("event_msg", NOW+4, type="task_started", turn_id="t2")
        self.assertEqual(self.feed.poll(NOW+4).state, "working")
        notify(self.signals, message("PreCompact", turn="t2"), NOW+5)
        self.assertEqual(self.feed.poll(NOW+5).state, "compacting")
        self.assertEqual(self.feed.poll(NOW+6+COMPACTION_TIMEOUT).state, "quiet")

    def test_transcript_end_closes_missing_post_and_late_pre_cannot_reopen_it(self):
        notify(self.signals, message("PreCompact"), NOW+1)
        self.assertEqual(self.feed.poll(NOW+2).state, "compacting")
        self.append("compacted", NOW+3, replacement_history=["PRIVATE" * 50000])
        self.assertNotEqual(self.feed.poll(NOW+4).state, "compacting")
        restarted = CodexFeed(self.root)
        restarted.signals = self.signals
        self.assertNotEqual(restarted.poll(NOW+4).state, "compacting")
        self.append("event_msg", NOW+5, type="item_started", item={"type": "ContextCompaction"})
        self.assertEqual(self.feed.poll(NOW+5).state, "compacting")
        self.append("event_msg", NOW+6, type="error")
        self.assertEqual(self.feed.poll(NOW+6).state, "failed")

    def test_runtime_matches_only_this_turn_and_real_engine_span(self):
        db = sqlite3.connect(self.root / "logs_2.sqlite")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE logs(thread_id, ts, ts_nanos, target, module_path, feedback_log_body)")
        target = "codex_core::compact_remote_v2::attempt"

        def insert(session="s1", turn="t1", kind=target, trace=":run_auto_compact{reason=ContextLimit}"):
            body = 'run_turn{turn.id=' + turn + '}' + trace + ': PRIVATE'
            db.execute("INSERT INTO logs VALUES (?,?,?,?,?,?)", (session, NOW+3, 500000000, kind, target, body))
            db.commit()

        insert("s2")
        insert(turn="t10")
        insert(kind="tool_output")
        insert(kind="feedback_tags")
        insert(trace="normal tokens")
        self.assertEqual(self.feed.poll(NOW+5).state, "working")
        insert()
        for source in (self.root, self.root / "sessions", self.file):
            with patch("src.codex_feed.bridge_dir", return_value=self.bridge):
                feed = CodexFeed.from_location(source)
            status = feed.poll(NOW+6)
            self.assertEqual((status.state, status.updated), ("compacting", NOW+3.5))
            self.assertNotIn("PRIVATE", repr(vars(next(iter(feed._tails.values())))))
        self.assertEqual(self.feed.poll(NOW+7).state, "compacting")
        self.append("event_msg", NOW+8, type="context_compacted")
        self.assertEqual(self.feed.poll(NOW+8).state, "working")
        self.assertEqual(self.feed.poll(NOW+10).state, "working")
        # A corrupt optional log database cannot take the user session down.
        (self.root / "logs_3.sqlite").write_bytes(b"not sqlite")
        self.assertEqual(self.feed.poll(NOW+12).state, "working")

    def test_installer_preserves_unrelated_handlers_and_is_reversible(self):
        config = self.root / "hooks.json"
        group = {"hooks": [{"type": "command", "command": "echo existing"}]}
        orig = {"hooks": {"PreCompact": [group], "Stop": [group], "PostCompact": [group]}}
        raw = json.dumps(orig, indent=4).replace("\n", "\r\n").encode()
        config.write_bytes(raw)
        backup = configure(self.root, self.bridge, install=True)
        self.assertEqual(backup.read_bytes(), raw)
        data = json.loads(config.read_bytes())
        self.assertIsNone(configure(self.root, self.bridge, install=True))
        # Verify the actual standalone entry point from an unrelated cwd.
        for event in EVENTS:
            existing, added = data["hooks"][event]
            self.assertEqual(existing, group)
            hook, = added["hooks"]
            self.assertNotIn("async", hook)
            cmd = [sys.executable, "-I", "-S", "-B", str(self.bridge / "shot_compact.py")]
            self.assertEqual(hook["command"], subprocess.list2cmdline(cmd))
            result = subprocess.run(cmd, cwd=self.root, input=json.dumps(message(event)).encode(),
                                    capture_output=True, check=True, timeout=3)
            self.assertEqual((result.stdout, result.stderr), (b"", b""))
            self.assertEqual(signal_at(self.signals, "s1", "t1")[0], event)
        with patch("sys.executable", "another-python.exe"):
            self.assertIsNone(configure(self.root, self.bridge, install=True))
            configure(self.root, self.bridge, install=False)
        self.assertEqual(json.loads(config.read_bytes()), orig)
        self.assertFalse((self.bridge / "shot_compact.py").exists())
        self.assertIsNone(configure(self.root, self.bridge, install=False))

    def test_installer_rejects_broken_config_without_touching_it(self):
        config = self.root / "hooks.json"
        for raw in (b"{", b'{"hooks":[], "hooks":{}}', b'{"hooks":{"PreCompact": 1}}'):
            config.write_bytes(raw)
            with self.assertRaises(ValueError):
                configure(self.root, self.bridge, install=True)
            self.assertEqual(config.read_bytes(), raw)
            self.assertFalse((self.bridge / "shot_compact.py").exists())
