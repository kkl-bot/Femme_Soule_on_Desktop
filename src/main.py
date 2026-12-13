"""Windows entry point for 留一杯."""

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


def connect_instance(app, path):
    # A second launch, even from a shortcut, recovers an invisible pet.
    name = "LiuYiBei-" + sha256(str(path).encode()).hexdigest()[:20]
    server = QLocalServer(app)
    server.setSocketOptions(QLocalServer.UserAccessOption)
    socket = QLocalSocket()
    socket.connectToServer(name)
    if socket.waitForConnected(250):
        socket.disconnectFromServer()
        return None
    if not server.listen(name):
        raise OSError(server.errorString())
    return server


def main():
    parser = argparse.ArgumentParser(description="留一杯 · 桌角小酒馆")
    parser.add_argument("--assets", type=Path, help="指定本地运行素材目录")
    parser.add_argument("--check", action="store_true", help="仅测试包内素材和桌面窗口，然后退出")
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("LiuYiBei")
    app.setApplicationDisplayName("留一杯")
    app.setQuitOnLastWindowClosed(False)
    try:
        path = default_path()
        if not args.check:
            server = connect_instance(app, path)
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
            QTimer.singleShot(450, app.quit)
        else:
            def recover():
                while server.hasPendingConnections():
                    server.nextPendingConnection().deleteLater()
                session.set_passthrough(False)
                session.set_hidden(False)
                session.recall()
            server.newConnection.connect(recover)
        app.aboutToQuit.connect(session.stop)
        app.aboutToQuit.connect(tray.icon.hide)
        tray.icon.show()
        session.start()
        return app.exec()
    except (OSError, ValueError, RuntimeError) as error:
        if args.check:
            if sys.stderr is not None:
                print(error, file=sys.stderr)
        else:
            QMessageBox.critical(None, "留一杯 · 启动失败", str(error))
        return 1


if __name__ == "__main__":
    sys.exit(main())
