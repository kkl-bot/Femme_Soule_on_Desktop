"""Non-blocking local status polling and an explicit, read-only quota refresh."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
from time import time

from PySide6.QtCore import QFileSystemWatcher, QObject, QProcess, QTimer, Signal

from .codex_feed import CodexFeed, Status, read_quota


def codex_executable():
    """Find a native CLI, never a shell script or a file in the current project."""
    local = os.environ.get("LOCALAPPDATA")
    if local:
        installed = Path(local) / "Programs/OpenAI/Codex/bin/codex.exe"
        if installed.is_file():
            return str(installed)
    for directory in os.get_exec_path():
        folder = Path(directory)
        if folder.is_absolute() and folder.resolve() != Path.cwd().resolve():
            exe = folder / ("codex.exe" if os.name == "nt" else "codex")
            if shutil.which(str(exe)):
                return str(exe)
    return None


class QuotaRequest(QObject):
    """One stdio connection, with only initialize and account/rateLimits/read."""
    finished = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(Path.home()))
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.started.connect(self._initialize)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.errorOccurred.connect(self._closed)
        self.process.finished.connect(self._closed)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(lambda: self._finish(None, "查询超时"))
        self.reap = QTimer(self)
        self.reap.setSingleShot(True)
        self.reap.timeout.connect(self.process.kill)
        self.pending = 0

    def start(self):
        if self.pending or self.process.state() != QProcess.NotRunning:
            return
        cli = codex_executable()
        if not cli:
            self.finished.emit(None, "未找到 Codex CLI")
            return
        self.pending = 1
        self.deadline.start(12000)
        self.process.start(cli, ["app-server", "--listen", "stdio://"])

    def _send(self, message):
        self.process.write(json.dumps(message).encode() + b"\n")

    def _initialize(self):
        self._send({"method": "initialize", "id": 1, "params": {
            "clientInfo": {"name": "femme_soule_desktop", "version": "1.0.0"}}})

    def _read(self):
        while self.pending and self.process.canReadLine():
            try:
                reply = json.loads(bytes(self.process.readLine()))
            except (ValueError, RecursionError):
                continue
            if not isinstance(reply, dict) or reply.get("id") != self.pending or "method" in reply:
                continue
            if "error" in reply or "result" not in reply:
                self._finish(None, "请检查登录或网络")
            elif self.pending == 1:
                self.pending = 2
                self._send({"method": "initialized", "params": {}})
                self._send({"method": "account/rateLimits/read", "id": 2})
            else:
                quota = read_quota(reply["result"], time(), online=True)
                self._finish(quota, "" if quota else "没有可用额度数据")

    def _closed(self, *_):
        self.reap.stop()
        if self.pending:
            self._finish(None, "Codex CLI 未响应")

    def _finish(self, quota, message):
        self.pending = 0
        self.deadline.stop()
        if self.process.state() != QProcess.NotRunning:
            self.process.closeWriteChannel()
            self.reap.start(800)
        self.finished.emit(quota, message)

    def stop(self):
        self.pending = 0
        self.deadline.stop()
        self.reap.stop()
        if self.process.state() != QProcess.NotRunning:
            self.process.closeWriteChannel()
            if not self.process.waitForFinished(100):
                self.process.kill()
                self.process.waitForFinished(200)


class CodexLink(QObject):
    """Keep disk reads off the GUI thread. There is never a backlog of polls."""
    changed = Signal(object, str)

    def __init__(self, parent=None, feed=None):
        super().__init__(parent)
        self.feed = feed or CodexFeed()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="codex-status")
        self._future = None
        self._dirty = False
        self._watcher = None
        self._local = Status()
        self._online = None
        self._notice = ""
        self._last = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._poll)
        self.request = QuotaRequest(self)
        self.request.finished.connect(self._received)

    def start(self):
        signals = getattr(self.feed, "signals", None)
        if signals and signals.is_dir():
            # Hooks atomically replace their markers. Watch the directory,
            # not a particular turn file that may not even exist yet.
            self._watcher = QFileSystemWatcher([str(signals)], self)
            self._watcher.directoryChanged.connect(self._wake)
        self._poll()

    def _wake(self, _path):
        # An in-flight poll may have already passed the changed file.
        self._dirty = True
        self._timer.start(0)

    def _poll(self):
        if self._future is None:
            self._dirty = False
            self._future = self._pool.submit(self.feed.poll)
        if not self._future.done():
            self._timer.start(25 if self._watcher else 80)
            return
        try:
            self._local = self._future.result()
        except (OSError, ValueError, RuntimeError):
            self._local = Status("unavailable")
        self._future = None
        self._publish()
        self._timer.start(0 if self._dirty else 1000)

    def refresh_quota(self):
        if not self.request.pending and self.request.process.state() == QProcess.NotRunning:
            self._notice = "正在查询…"
            self._publish()
            self.request.start()

    def _received(self, quota, message):
        if quota:
            self._online = quota
        self._notice = message
        self._publish()

    def _publish(self):
        status = self._local
        if self._online and (not status.quota or self._online.updated > status.quota.updated):
            status = replace(status, quota=self._online)
        if (status, self._notice) != self._last:
            self._last = status, self._notice
            self.changed.emit(*self._last)

    def stop(self):
        if self._watcher is not None:
            self._watcher.directoryChanged.disconnect(self._wake)
            self._watcher.deleteLater()
            self._watcher = None
        self._timer.stop()
        self.request.stop()
        self._pool.shutdown(wait=False, cancel_futures=True)
