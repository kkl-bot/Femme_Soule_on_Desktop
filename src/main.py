"""Windows entry point for 万魔殿."""

import argparse
from hashlib import sha256
from pathlib import Path
import sys

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from .assets import Assets
from .session import Session
from .settings import default_path
from .tray import Tray, icon_for


def connect_instance(app, path, *, codex=False):
    # A second launch, even from a shortcut, recovers an invisible pet.
    name = "LiuYiBei-" + sha256(str(path).encode()).hexdigest()[:20]
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.UserAccessOption)
    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(250):
        if codex:
            socket.write(b"codex")
            socket.flush()
            # Windows can discard unread pipe bytes when the short-lived
            # launcher exits while its peer is still initializing the desk.
            socket.waitForReadyRead(2000)
        socket.disconnectFromServer()
        return None
    if not server.listen(name):
        raise OSError(server.errorString())
    return server


def receive_activation(client, session):
    """Read a possible edition switch without blocking the existing UI."""
    def read():
        if client.bytesAvailable() < 5:
            return
        if bytes(client.read(5)) == b"codex":
            session.set_codex(True)
            client.write(b"ok")
            client.flush()
        client.disconnectFromServer()

    client.readyRead.connect(read)
    client.disconnected.connect(client.deleteLater)
    QTimer.singleShot(2500, client, client.deleteLater)
    read()


def main(*, codex=False):
    parser = argparse.ArgumentParser(description="万魔殿 · 桌角小酒馆")
    parser.add_argument("--assets", type=Path, help="指定本地运行素材目录")
    parser.add_argument("--check", action="store_true", help="离线自检包内素材、桌面窗口和已启用的模块")
    parser.add_argument("--codex", action="store_true", default=codex, help="启用本机 Codex 任务状态牌")
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("LiuYiBei")
    app.setApplicationDisplayName("万魔殿")
    app.setQuitOnLastWindowClosed(False)
    try:
        path = default_path()
        if not args.check:
            server = connect_instance(app, path, codex=args.codex)
            if server is None:
                return 0
        assets = Assets(args.assets)
        assets.validate(decode=args.check)
        app.setWindowIcon(icon_for(assets))
        assets.preload("Standby_A01")
        if not QSystemTrayIcon.isSystemTrayAvailable():
            raise RuntimeError("未找到 Windows 系统托盘，请在桌面会话中运行。")
        if args.check:
            # No read or write to the player's settings during package validation.
            path = assets.root / ".check" / "unused.json"
        session = Session(assets, path)
        tray = Tray(session)
        if args.check:
            if args.codex:
                from .codex_feed import CodexFeed
                # Inspect the packaged reader and widget without ever opening
                # the player's sessions, starting a CLI or contacting a server.
                session.set_codex(True, feed=CodexFeed(path.parent))

            def check():
                if args.codex:
                    if session.codex.status.state in ("connecting", "unavailable"):
                        return app.exit(1)
                    if session.can_show_codex and "codex:refresh" not in session.desk.buttons:
                        return app.exit(1)
                app.quit()
            QTimer.singleShot(800 if args.codex else 450, check)
        else:
            if args.codex:
                session.set_codex(True)

            def recover():
                while server.hasPendingConnections():
                    receive_activation(server.nextPendingConnection(), session)
                session.set_passthrough(False)
                session.set_hidden(False)
                session.recall()
            server.newConnection.connect(recover)
        app.aboutToQuit.connect(session.stop)
        app.aboutToQuit.connect(tray.icon.hide)
        tray.icon.show()
        session.start()
        if args.check and args.codex:
            session.action("codex:open")
        return app.exec()
    except (OSError, ValueError, RuntimeError) as error:
        if args.check:
            if sys.stderr is not None:
                print(error, file=sys.stderr)
        else:
            QMessageBox.critical(None, "万魔殿 · 启动失败", str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
