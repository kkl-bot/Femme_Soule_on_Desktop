"""Codex controls use synthetic states and a fake transport, even on a signed-in host."""

from dataclasses import replace
import json
import os
from pathlib import Path
from random import Random
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from src.animations import CLIP_MS
from src.assets import Assets, DEFAULT_ROOT
from src.codex_card import CodexCard, DRINKS, MOODS
from src.codex_feed import Status, Limit, Quota
from src.codex_link import CodexLink, QuotaRequest
from src.codex_props import GLASSES, glass_positions
from src.main import receive_activation
from src.session import Session
from src.settings import Settings
from src.tray import Tray


NOW = 1_790_000_000
QUOTA = Quota((Limit(300, 66., NOW + 600), Limit(10080, 8., NOW + 7200)), NOW)
CURRENT = Status("thinking", "model-example", "persistent", NOW-10, NOW, QUOTA)


class CodexReactions(unittest.TestCase):
    def test_a_new_turn_that_finishes_between_polls_still_gets_a_toast(self):
        card = CodexCard(connected_at=NOW)
        done = replace(CURRENT, state="done")
        card.update(done, "", 0, react=True)
        self.assertFalse(card.line)
        card.update(replace(done, started=NOW+.2, updated=NOW+.6), "", 1, react=True)
        self.assertEqual(card.clip, "Cheers_B")

    def test_historical_result_not_replayed_and_refresh_never_retriggers(self):
        card = CodexCard()
        done = replace(CURRENT, state="done")
        card.update(done, "", 0, react=True)
        self.assertFalse(card.line)
        card.update(CURRENT, "", 1, react=True)
        self.assertEqual(card.clip, MOODS["thinking"][1])
        card.update(done, "", 2, react=True)
        self.assertEqual(card.clip, "Cheers_B")
        card.update(replace(done, quota=None), "查询超时", 4, react=True)
        self.assertEqual(card.since, 2)
        card.prepare(6, NOW)
        self.assertEqual(card.clip, "Drink_B2")
        self.assertEqual(card.since, 4)
        card.prepare(7, NOW)
        self.assertEqual((card.clip, card.line), ("", ""))
        card.update(CURRENT, "", 7, react=True)
        card.update(replace(CURRENT, state="waiting"), "", 7.3, react=True)
        self.assertEqual(card.clip, "Proposal_A")
        self.assertEqual(card.response[0], "陪她等")
        card.update(replace(CURRENT, state="failed"), "", 7.6, react=True)
        self.assertEqual(card.response[0], "安慰她")

    def test_thinking_leaves_actor_alone_and_all_drinks_finish_at_native_times(self):
        card = CodexCard(NOW, rng=Random(4))
        card.update(Status(), "", 0, react=True)
        played = []
        for i in range(6):
            t = 10*i
            s = replace(CURRENT, started=NOW+t, turn_id=f"turn-{i}")
            card.update(s, "", t, react=True)
            self.assertFalse(card.clip)
            self.assertFalse(card.prop)
            done = replace(s, state="done", updated=NOW+t+1)
            card.update(done, "", t+1, react=True)
            toast = card.clip
            self.assertTrue(toast.startswith("Cheers_"))
            drink_at = t+1+CLIP_MS[toast]/1000
            card.prepare(drink_at-.01, NOW+t)
            self.assertEqual(card.clip, toast)
            card.prepare(drink_at+.01, NOW+t)
            played.append(card.clip)
            self.assertIn(card.clip, DRINKS)
            self.assertEqual(toast[7], card.clip[6])
            self.assertAlmostEqual(card.since, drink_at)
            end = drink_at+CLIP_MS[card.clip]/1000
            card.update(replace(done, quota=None), "查询超时", end-.1, react=True)
            card.prepare(end-.01, NOW+end)
            self.assertEqual(played[-1], card.clip)
            card.prepare(end+.01, NOW+end)
            self.assertFalse(card.carrying_cup)
            self.assertFalse(card.line)
        self.assertEqual(set(played[:3]), set(DRINKS))
        self.assertNotEqual(played[2], played[3])

    def test_no_replay_after_hidden_finish_or_history_switch(self):
        card = CodexCard(NOW)
        task = replace(CURRENT, turn_id="task")
        card.update(task, "", 0, react=True)
        card.update(replace(task, state="done", turn_id="old", started=NOW-600), "", 1, react=True)
        self.assertFalse(card.clip)
        card.update(task, "", 2, react=True)
        card.update(replace(task, state="done"), "", 3, react=False)
        card.prepare(4, NOW+4)
        self.assertFalse(card.clip)
        self.assertFalse(card.line)

    def test_completion_only_book_stays_through_tools_but_yields_to_a_question(self):
        card = CodexCard(NOW)
        card.update(replace(CURRENT, compacted_at=NOW-60), "", 0, react=True)
        self.assertFalse(card.prop)
        compact = replace(CURRENT, compacted_at=NOW+1)
        card.update(compact, "", 1, react=True)
        card.update(replace(compact, state="running"), "", 2, react=True)
        card.prepare(4, NOW+4)
        self.assertEqual((card.clip, card.prop), ("Standby_A14", "book"))
        card.prepare(7, NOW+7)
        self.assertEqual(card.prop, "running")
        card.update(replace(CURRENT, state="compacting"), "", 8, react=True)
        card.prepare(19, NOW+19)
        self.assertEqual(card.prop, "book")
        question = replace(CURRENT, state="waiting", request="question", request_at=NOW+20)
        card.update(question, "", 20, react=True)
        self.assertEqual((card.prop, card.alert), ("", "question"))
        card.acknowledge()
        card.update(replace(question, quota=None), "", 21, react=True)
        self.assertFalse(card.alert)
        self.assertEqual(card.status.state, "waiting")
        card.update(replace(question, request="approval", request_at=NOW+22), "", 22, react=True)
        self.assertEqual(card.alert, "approval")
        card.update(replace(CURRENT, state="failed"), "", 23, react=True)
        self.assertEqual(card.alert, "failed")
        card.prepare(33, NOW+33)
        self.assertFalse(card.alert)
        self.assertFalse(card.carrying_cup)

    def test_one_stable_glass_per_active_id_and_no_missing_slots(self):
        card = CodexCard(rng=Random(1))
        keys = tuple(str(i) for i in range(len(GLASSES)))
        card.update(replace(CURRENT, agents=keys), "", 0, react=True)
        before = card.glasses.copy()
        self.assertEqual(set(before.values()), set(GLASSES))
        card.update(replace(CURRENT, agents=keys[1:], state="editing"), "", 2, react=True)
        self.assertEqual(card.glasses, {k: before[k] for k in keys[1:]})
        self.assertEqual(card._slots, [None, *keys[1:]])
        card.update(replace(CURRENT, agents=(*keys[1:], "new")), "", 3, react=True)
        self.assertEqual(card._slots, ["new", *keys[1:]])
        for count in range(33):
            for panel in (False, True):
                slots = glass_positions(count, panel)
                self.assertEqual(len(set(slots)), count)
                for x, y, size in slots:
                    self.assertLessEqual(abs(x)+size*21, 176)
                    self.assertLessEqual(y+size*20, -70)
                    self.assertGreaterEqual(y-size*24, -195)
                    self.assertGreaterEqual(abs(x)-size*18, 42)
                    if panel:
                        self.assertGreater(x-size*20, -96)

    def test_live_book_stops_on_first_end_even_mid_bookmark_and_never_replays(self):
        card = CodexCard(NOW)
        active = replace(CURRENT, state="compacting", compaction_tracked=True, turn_id="same")
        card.update(active, "", 0, react=True)
        card.prepare(315, NOW+315)
        self.assertEqual((card.prop, card.clip, card.since), ("book", "Standby_A14", 0))
        card.react(315)
        self.assertTrue(card.line)
        finished = replace(active, state="working", updated=NOW+315.1, compacted_at=NOW+315.1)
        card.update(finished, "", 315.1, react=True)
        self.assertFalse(card.prop or card.line or card.clip)
        # Both a compacted envelope and item_completed may follow the hook.
        card.update(replace(finished, compacted_at=NOW+315.2), "", 315.2, react=True)
        self.assertFalse(card.prop or card.clip)
        card.update(replace(finished, state="editing"), "", 315.3, react=True)
        self.assertEqual(card.prop, "editing")
        card.update(replace(finished, state="compacting"), "", 316, react=True)
        self.assertEqual(card.prop, "book")
        card.update(replace(finished, compacted_at=NOW+316.2), "", 316.2, react=True)
        self.assertFalse(card.prop or card.clip)

    def test_post_without_seen_pre_cancels_only_a_completion_replay(self):
        card = CodexCard(NOW)
        event = replace(CURRENT, updated=NOW+1, compacted_at=NOW+1)
        card.update(event, "", 1, react=True)
        self.assertEqual(card.prop, "book")
        card.update(replace(event, compaction_tracked=True), "", 1.1, react=True)
        self.assertFalse(card.prop or card.clip)

    def test_clicked_reply_survives_tool_chatter_but_yields_to_an_approval(self):
        card = CodexCard(NOW)
        card.update(CURRENT, "", 0, react=True)
        card.react(.5)
        line = card.line
        card.update(replace(CURRENT, state="checking"), "", 1, react=True)
        self.assertEqual(card.line, line)
        self.assertEqual(card.label, "查资料")
        card.update(replace(CURRENT, state="waiting", request="approval"), "", 2, react=True)
        self.assertFalse(card.line)
        self.assertEqual(card.alert, "approval")

    def test_switching_to_a_long_running_task_does_not_replay_a_past_compaction(self):
        card = CodexCard(NOW-300)
        card.update(replace(CURRENT, compacted_at=NOW-100, started=NOW-150), "", 0, react=True)
        self.assertFalse(card.prop)
        self.assertFalse(card.clip)


class CodexTransportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_second_launch_waits_for_a_complete_edition_request_and_acknowledges_it(self):
        client = QLocalSocket()
        session = Mock()
        with (patch.object(client, "bytesAvailable", side_effect=[0, 2, 5]),
              patch.object(client, "read", return_value=b"codex"),
              patch.object(client, "write") as write,
              patch.object(client, "flush") as flush,
              patch.object(client, "disconnectFromServer") as disconnect):
            receive_activation(client, session)
            client.readyRead.emit()
            session.set_codex.assert_not_called()
            disconnect.assert_not_called()
            client.readyRead.emit()
            session.set_codex.assert_called_once_with(True)
            write.assert_called_once_with(b"ok")
            flush.assert_called_once()
            disconnect.assert_called_once()
        client.deleteLater()

    def test_only_initialize_and_read_quota_and_handle_notifications(self):
        request = QuotaRequest()
        output = []
        request.finished.connect(lambda quota, notice: output.append((quota, notice)))
        lines = [b'invalid\n', b'{"method":"something"}\n', b'{"id":1,"result":{}}\n',
                 b'{"id":2,"result":{"rateLimits":{"primary":{"usedPercent":23}}}}\n']
        with (patch("src.codex_link.codex_executable", return_value="/fake/codex"),
              patch.object(request.process, "start") as start,
              patch.object(request.process, "write") as write,
              patch.object(request.process, "canReadLine", side_effect=lambda: bool(lines)),
              patch.object(request.process, "readLine", side_effect=lambda: lines.pop(0))):
            request.start()
            request.start()
            start.assert_called_once()
            request._initialize()
            request._read()
        called = [json.loads(c.args[0])["method"] for c in write.call_args_list]
        self.assertEqual(called, ["initialize", "initialized", "account/rateLimits/read"])
        self.assertEqual(output[0][0].windows[0].remaining, 77)
        self.assertEqual(output[0][1], "")
        self.assertFalse(request.pending)

    def test_missing_cli_errors_and_new_local_record_keep_latest_known_quota(self):
        link = CodexLink(feed=Mock())
        self.addCleanup(link.stop)
        updates = []
        link.changed.connect(lambda status, notice: updates.append((status, notice)))
        link._local = CURRENT
        with patch("src.codex_link.codex_executable", return_value=None):
            link.refresh_quota()
        self.assertIn("CLI", updates[-1][1])
        self.assertEqual(updates[-1][0].quota, QUOTA)
        live = Quota((Limit(300, 55, NOW+600),), NOW+30, True)
        link._received(live, "")
        link._received(None, "查询超时")
        self.assertEqual(updates[-1], (replace(CURRENT, quota=live), "查询超时"))
        newer = replace(QUOTA, updated=NOW+40)
        link._local = replace(CURRENT, quota=newer)
        link._publish()
        self.assertEqual(updates[-1][0].quota, newer)


@unittest.skipUnless(DEFAULT_ROOT.is_dir(), "Requires local artwork in assets/")
class CodexDeskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("Requires an offscreen display")
        cls.assets = Assets()

    def setUp(self):
        self.now = 0.
        self.full = False
        self.area = self.enterContext(patch.object(self.app.primaryScreen(), "availableGeometry",
                                                   return_value=QRect(0, 0, 1280, 800)))
        self.enterContext(patch("src.roam.visible_windows", return_value=[]))
        self.start = self.enterContext(patch.object(CodexLink, "start"))
        self.root = Path(__file__).resolve().parents[1] / "tmp" / f"codex-ui-{uuid4().hex}"
        self.root.mkdir(parents=True)
        self.addCleanup(self.clean_files)
        self.enterContext(patch.dict(os.environ, CODEX_HOME=str(self.root / "auto")))
        self.s = Session(self.assets, self.root / "settings.json", clock=lambda: self.now,
                         wall_clock=lambda: NOW+self.now, fullscreen=lambda _: self.full)
        self.addCleanup(self.s.stop)
        self.tray = Tray(self.s)
        self.s.refresh()
        self.w = self.s.desk

    def clean_files(self):
        for path in reversed(sorted(self.root.rglob("*"))):
            if path.is_dir():
                path.rmdir()
            else:
                path.unlink()
        self.root.rmdir()

    def advance(self, seconds=.1):
        self.now += seconds
        self.s.refresh(force=True)
        self.app.processEvents()

    def state(self, state):
        self.s.link.changed.emit(replace(CURRENT, state=state), "")
        self.advance()

    def click(self, key):
        self.w.grab()
        center = self.w.buttons[key].center()
        self.assertEqual(self.w.hit(center), key)
        pos = self.w.space.anchor - QPointF(self.w.pos()) + center * self.w.space.scale
        QTest.mouseClick(self.w, Qt.LeftButton, pos=pos.toPoint())
        self.advance()

    def open_location(self):
        self.tray.location.trigger()
        dialog = self.tray.path_dialog
        self.addCleanup(dialog.reject)
        self.assertTrue(dialog.isVisible())
        self.assertTrue(self.s.menu_open)
        return dialog

    def submit_location(self, dialog):
        dialog.save.click()
        for _ in range(200):
            if not dialog.isVisible() or dialog.save.isEnabled():
                return
            QTest.qWait(10)
        self.fail("Path validation did not finish")

    def test_tray_location_persists_without_opt_in_and_can_return_to_automatic(self):
        directory = self.root / "自定义 位置" / "sessions"
        directory.mkdir(parents=True)
        d = self.open_location()
        self.assertEqual(d.path.placeholderText(), str(self.root / "auto"))
        self.assertFalse(d.reset.isEnabled())
        with patch.object(QFileDialog, "getExistingDirectory", return_value=directory.as_posix()):
            d.folder.click()
        self.submit_location(d)
        self.assertIsNone(self.tray.path_dialog)
        self.assertFalse(self.s.menu_open)
        self.start.assert_not_called()
        self.assertIn("手动", self.tray.location.text())
        self.assertEqual(Settings.load(self.s.path).codex_location, str(directory))
        self.tray.linked.trigger()
        self.assertEqual(self.s.link.feed.sessions, directory)
        d = self.open_location()
        self.assertEqual(d.path.text(), str(directory))
        d.reset.click()
        self.assertFalse(d.path.text())
        self.submit_location(d)
        self.assertEqual(Settings.load(self.s.path).codex_location, "")
        self.assertIn("自动", self.tray.location.text())
        self.assertEqual(self.s.link.feed.home, self.root / "auto")
        self.assertEqual(self.start.call_count, 2)

    def test_switch_to_single_file_drops_old_events_and_quota_and_keeps_card_open(self):
        chosen = self.root / "rollout-我的任务.jsonl"
        chosen.write_text(json.dumps({"type": "event_msg", "timestamp": NOW,
                                      "payload": {"type": "exec_command_begin"}}) + "\n")
        self.tray.linked.trigger()
        self.state("thinking")
        self.tray.card.trigger()
        previous = self.s.link
        d = self.open_location()
        with patch.object(QFileDialog, "getOpenFileName", return_value=(chosen.as_posix(), "")):
            d.file.click()
        # Hold the old object for one more signal after the switch.
        with patch.object(previous, "deleteLater") as release:
            self.submit_location(d)
            release.assert_called_once()
        self.assertIsNot(previous, self.s.link)
        self.assertTrue(self.s.codex.opened)
        self.assertIsNone(self.s.codex.status.quota)
        self.s.link.changed.emit(self.s.link.feed.poll(NOW), "")
        previous.changed.emit(CURRENT, "stale")
        previous.deleteLater()
        self.assertEqual(self.s.codex.status.state, "running")
        self.assertFalse(self.s.codex.notice)
        self.assertFalse(self.s.codex.status.model)

    def test_invalid_cancelled_or_unsavable_path_preserves_live_reader(self):
        self.s.set_codex(True)
        current = self.s.link
        d = self.open_location()
        d.path.setText("relative")
        self.submit_location(d)
        self.assertTrue(d.isVisible())
        self.assertIn("绝对路径", d.message.text())
        with patch.object(QFileDialog, "getExistingDirectory", return_value=""):
            d.folder.click()
        with patch.object(QFileDialog, "getOpenFileName", return_value=("", "")):
            d.file.click()
        self.assertEqual(d.path.text(), "relative")
        (self.root / "sessions").mkdir()
        d.path.setText(f'"{self.root}"')
        with patch.object(Settings, "save", side_effect=OSError):
            self.submit_location(d)
        self.assertIn("无法保存", d.message.text())
        d.cancel.click()
        self.assertFalse(self.s.settings.codex_location)
        self.assertIs(self.s.link, current)
        self.assertFalse(self.s.menu_open)

    def test_cancel_while_checking_and_late_result_do_not_apply_a_path(self):
        d = self.open_location()
        d.path.setText(str(self.root))
        with patch("src.codex_location.QThreadPool") as pool:
            d.save.click()
            pool.globalInstance.return_value.start.assert_called_once()
            self.assertFalse(d.save.isEnabled())
            d.cancel.click()
        d.validated.emit(str(self.root), "")
        self.assertFalse(self.s.settings.codex_location)
        self.start.assert_not_called()

    def test_chosen_file_is_not_parsed_until_the_link_is_enabled(self):
        path = self.root / "rollout-not-a-user.jsonl"
        path.write_bytes(b"{}\n")
        d = self.open_location()
        d.path.setText(str(path))
        with patch("src.codex_feed.SessionTail.read") as read:
            self.submit_location(d)
            read.assert_not_called()
        self.assertEqual(self.s.settings.codex_location, str(path))
        self.s.set_codex(True)
        self.assertEqual(self.s.link.feed.poll(NOW).state, "unavailable")
        self.s.set_codex(False)
        isolated = Mock()
        self.s.set_codex(True, feed=isolated)
        self.assertIs(self.s.link.feed, isolated)

    def test_off_by_default_status_card_controls_and_no_buzz_changes(self):
        self.start.assert_not_called()
        self.assertIsNone(self.s.link)
        self.tray.linked.trigger()
        self.start.assert_called_once()
        self.state("thinking")
        self.assertEqual(self.tray.codex_info[2].text(), "5 小时　剩 66%")
        self.assertIn("persistent", self.tray.codex_info[1].text())
        self.click("codex:open")
        with patch.object(self.s.link, "refresh_quota") as refresh:
            self.click("codex:react")
            self.assertEqual(self.s.codex.clip, "ProposalAccepted_B")
            refresh.assert_not_called()
            self.click("codex:refresh")
            refresh.assert_called_once()
        self.state("done")
        self.assertEqual(self.s.codex.clip, "Cheers_B")
        self.click("codex:react")
        self.assertEqual(self.s.codex.clip, "Cheers_A")
        self.assertEqual(self.s.behavior.buzz.value, 0)
        self.assertEqual(self.s.behavior.mode, "idle")
        self.click("codex:close")
        self.tray.linked.trigger()
        self.advance()
        self.assertIsNone(self.s.link)
        self.assertFalse(self.tray.card.isVisible())
        self.assertNotIn("codex:open", self.w.buttons)

    def test_open_card_fits_and_remains_clickable_on_both_sides_of_layout_breakpoint(self):
        self.s.set_codex(True)
        self.state("editing")
        for width, height, percent in [(1920, 1080, 150), (850, 720, 75), (530, 700, 125)]:
            self.area.return_value = QRect(0, 0, width, height)
            self.s.preference("percent", percent)
            self.click("codex:open")
            self.w.grab()
            self.assertTrue(self.s.codex.opened)
            self.assertTrue(self.area.return_value.contains(self.w.geometry()))
            self.assertTrue(self.s.space.order.contains(self.w.buttons["codex:refresh"]))
            QTest.keyClick(self.w, Qt.Key_Escape)
            self.assertFalse(self.s.codex.opened)

    def test_late_updates_never_take_over_a_drink_timer_roam_or_fullscreen(self):
        self.s.set_codex(True)
        self.state("working")
        self.tray.card.trigger()
        self.assertTrue(self.s.codex.opened)
        self.s.action("bell")
        self.state("done")
        self.assertIsNone(self.w.codex)
        self.assertEqual(self.s.behavior.mode, "order")
        self.s.action("soda")
        self.advance(2.)
        self.state("waiting")
        self.assertEqual(self.s.behavior.mode, "sit")
        self.assertFalse(self.s.codex.line)
        self.assertIsNone(self.w.codex)
        self.full = True
        self.state("failed")
        self.assertFalse(self.w.isVisible())
        self.assertFalse(self.s.codex.opened)
        self.assertEqual(self.s.behavior.timer, "running")

    def test_away_state_changes_do_not_recall_and_reduced_motion_stays_still(self):
        self.s.set_codex(True)
        self.state("thinking")
        self.assertTrue(self.s.leave("screen"))
        self.advance(.4)
        self.state("done")
        self.assertEqual(self.s.phase, "away")
        self.assertIs(self.w.codex, self.s.codex)
        self.assertEqual(self.w.codex.label, "本轮完成")
        self.assertFalse(self.w.codex.clip)
        self.assertFalse(self.w.codex.performing)
        self.assertIn("codex:open", self.w.buttons)
        self.s.preference("reduced", True)
        self.advance(4.)
        self.state("running")
        self.state("done")
        key = self.w.actor.cacheKey()
        self.advance(.5)
        self.assertEqual(self.w.actor.cacheKey(), key)

    def test_automatic_roam_still_fires_with_a_live_open_card_and_fresh_effects(self):
        self.s.set_codex(True)
        self.state("idle")
        self.tray.card.trigger()
        self.assertTrue(self.s.codex.opened)
        due = self.s.idle._next
        self.s.idle._rng = Mock()
        self.s.idle._rng.random.return_value = 0.
        self.now = due-.2
        self.state("working")
        self.assertTrue(self.s.codex.line)
        self.assertEqual(self.s.idle._next, due)
        self.advance(.2)
        self.assertEqual(self.s.phase, "leaving")
        self.assertTrue(self.w.codex.opened)
        self.assertFalse(self.w.codex.line)
        self.advance(.4)
        self.assertEqual(self.s.phase, "away")
        deadline = self.s.return_at
        for kind in ("compacting", "waiting", "failed", "editing", "done"):
            self.s.link.changed.emit(replace(CURRENT, state=kind, agents=("a", "b")), "")
            self.advance(.1)
            self.w.grab()
            self.assertEqual((self.s.phase, self.s.return_at), ("away", deadline))
            card = self.w.codex
            self.assertEqual(card.status.state, kind)
            self.assertTrue(card.opened)
            self.assertFalse(card.clip or card.alert or card.prop or card.line or card.performing)
            self.assertIn("codex:refresh", self.w.buttons)
            self.assertNotIn("codex:react", self.w.buttons)
            self.assertIsNone(self.w.actor)
        self.s.recall(manual=False)
        self.advance(2.1)
        self.assertEqual(self.s.phase, "home")
        self.assertTrue(self.w.codex.opened)
        self.assertFalse(self.w.codex.carrying_cup)

    def test_still_pending_on_return_reminds_once_and_dismisses_only_locally(self):
        self.s.set_codex(True)
        self.assertTrue(self.s.leave("screen"))
        self.advance(.4)
        self.s.link.changed.emit(replace(CURRENT, state="waiting", request="question", request_at=NOW), "")
        self.advance()
        self.assertFalse(self.w.codex.alert)
        self.click("codex:open")
        self.assertTrue(self.s.codex.opened)
        self.click("codex:close")
        self.assertEqual(self.s.phase, "away")
        self.s.recall(manual=False)
        self.advance(2.1)
        self.assertEqual(self.s.phase, "home")
        self.assertEqual(self.w.codex.alert, "question")
        with patch.object(self.s.link, "refresh_quota") as refresh:
            self.click("codex:ack")
            refresh.assert_not_called()
        self.assertFalse(self.w.codex.alert)
        self.assertEqual(self.w.codex.label, "等你回答")
        self.assertNotIn("codex:ack", self.w.buttons)

    def test_return_only_opens_a_book_for_a_still_active_compaction(self):
        self.s.set_codex(True)
        self.state("thinking")
        for end_away in (True, False):
            self.assertTrue(self.s.leave("screen"))
            self.advance(.4)
            active = replace(CURRENT, state="compacting", compaction_tracked=True)
            self.s.link.changed.emit(active, "")
            self.advance(.1)
            self.assertEqual((self.s.phase, self.w.codex.label), ("away", "压缩上下文"))
            self.assertFalse(self.w.codex.prop or self.w.codex.clip)
            end = replace(active, state="thinking", compacted_at=NOW+1)
            if end_away:
                self.s.link.changed.emit(end, "")
                self.advance(.1)
                self.assertEqual(self.s.phase, "away")
            self.s.recall(manual=False)
            self.advance(2.1)
            self.assertEqual(self.s.phase, "home")
            self.assertEqual(self.w.codex.prop, "" if end_away else "book")
            self.s.link.changed.emit(end, "")
            self.advance(.1)
            self.assertFalse(self.w.codex.prop or self.w.codex.clip)

    def test_thinking_shares_idle_frame_and_effects_obey_reduced_motion(self):
        self.s.set_codex(True)
        self.state("thinking")
        self.assertFalse(self.w.codex.clip)
        idle = self.s.behavior
        self.assertEqual(self.w.actor.cacheKey(),
                         self.assets.frame(idle.clip, self.now-idle.clip_started, idle.loop).cacheKey())
        self.s.link.changed.emit(replace(CURRENT, state="compacting", agents=("a", "b", "c")), "")
        self.advance()
        self.assertEqual(self.w.codex.clip, "Standby_A14")
        self.assertEqual(self.w.codex.prop, "book")
        self.assertIn("3", self.tray.codex_info[4].text())
        moving = self.w.grab().toImage()
        self.advance(.52)
        self.assertNotEqual(self.w.grab().toImage(), moving)
        self.s.preference("reduced", True)
        still = self.w.grab().toImage()
        self.advance(.51)
        self.assertEqual(self.w.grab().toImage(), still)
        self.state("waiting")
        self.assertIn("codex:ack", self.w.buttons)
        self.assertTrue(self.area.return_value.contains(self.w.geometry()))

    def test_bookmark_and_native_drink_frames_use_the_desk_without_starting_a_game(self):
        self.s.set_codex(True)
        self.state("compacting")
        self.click("codex:open")
        self.assertEqual(self.w.codex.response[0], "夹朵玫瑰")
        self.click("codex:react")
        self.assertIn("这一页", self.w.codex.line)
        self.assertEqual((self.w.codex.clip, self.w.codex.prop), ("Standby_A14", "book"))
        self.click("codex:close")
        self.state("done")
        self.assertTrue(self.w.codex.carrying_cup)
        self.advance(2.25)
        self.assertEqual(self.s.codex.clip, "Drink_B2")
        self.assertEqual(self.w.actor.cacheKey(),
                         self.assets.frame("Drink_B2", self.now - self.s.codex.since).cacheKey())
        self.assertNotEqual(self.w.hit(QPointF(0, -34)), "cup")
        self.advance(3.)
        self.assertFalse(self.w.codex.carrying_cup)
        self.assertEqual(self.w.hit(QPointF(0, -34)), "cup")
        self.assertEqual((self.s.behavior.mode, self.s.behavior.buzz.value), ("idle", 0))
