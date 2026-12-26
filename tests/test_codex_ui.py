"""Codex controls use synthetic states and a fake transport, even on a signed-in host."""

from dataclasses import replace
import json
import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, QRect, Qt
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from src.assets import Assets, DEFAULT_ROOT
from src.codex_card import CodexCard, MOODS
from src.codex_feed import Status, Limit, Quota
from src.codex_link import CodexLink, QuotaRequest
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
        self.assertEqual((card.clip, card.line), ("", ""))
        card.update(CURRENT, "", 7, react=True)
        card.update(replace(CURRENT, state="waiting"), "", 7.3, react=True)
        self.assertEqual(card.clip, "Proposal_A")
        self.assertEqual(card.response[0], "陪她等")
        card.update(replace(CURRENT, state="failed"), "", 7.6, react=True)
        self.assertEqual(card.response[0], "安慰她")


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
        self.enterContext(patch.object(Settings, "load", return_value=Settings()))
        self.enterContext(patch("src.roam.visible_windows", return_value=[]))
        self.start = self.enterContext(patch.object(CodexLink, "start"))
        self.s = Session(self.assets, None, clock=lambda: self.now,
                         wall_clock=lambda: NOW+self.now, fullscreen=lambda _: self.full)
        self.addCleanup(self.s.stop)
        self.tray = Tray(self.s)
        self.s.refresh()
        self.w = self.s.desk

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
        self.assertIsNone(self.w.codex)
        self.s.preference("reduced", True)
        self.advance(4.)
        self.state("running")
        self.state("done")
        key = self.w.actor.cacheKey()
        self.advance(.5)
        self.assertEqual(self.w.actor.cacheKey(), key)
