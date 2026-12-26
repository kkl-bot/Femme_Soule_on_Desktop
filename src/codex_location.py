"""Pick a local Codex source without changing the CLI or enabling the link."""

from pathlib import Path

from PySide6.QtCore import QDir, QThreadPool, Qt, Signal, Slot
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout)

from .codex_feed import default_home, validate_location


STYLE = """
QDialog { background: #2b1c35; }
QLabel, QLineEdit, QPushButton { color: #fff5e2; font: 14px 'Microsoft YaHei UI'; }
QLabel#title { color: #ffe0ad; font: bold 19px 'Microsoft YaHei UI'; }
QLabel#mode { color: #93e2d0; }
QLabel#hint { color: #ddc4d6; font-size: 13px; }
QLabel#error { color: #ffadbe; }
QLineEdit { border: 1px solid #946881; border-radius: 6px; padding: 9px; background: #201629;
            selection-background-color: #854562; placeholder-text-color: #d1b6c9; }
QLineEdit:focus { border-color: #f0c38c; }
QPushButton { border: 1px solid #855872; border-radius: 6px; padding: 6px 14px; background: #422a49; }
QPushButton:hover, QPushButton:focus { background: #6b374f; border-color: #ffadbe; }
QPushButton#save { background: #ffadbe; border-color: #ffadbe; color: #301d35; font-weight: bold; }
QPushButton#save:hover, QPushButton#save:focus { background: #ffd2cc; }
QPushButton:disabled, QPushButton#save:disabled { background: #422a49; color: #b393a9; }
"""


class CodexLocationDialog(QDialog):
    validated = Signal(str, str)

    def __init__(self, session):
        super().__init__()
        self.session = session
        self.setWindowTitle("万魔殿 · Codex 读取路径")
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.setStyleSheet(STYLE)
        self.setMinimumSize(480, 310)
        self.resize(540, 310)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(QLabel("Codex 读取路径", objectName="title"))
        self.mode = QLabel(objectName="mode")
        header.addWidget(self.mode, 0, Qt.AlignRight)
        layout.addLayout(header)

        self.path = QLineEdit(session.settings.codex_location)
        self.path.setMinimumHeight(40)
        self.path.setAccessibleName("Codex 主目录、sessions 目录或会话文件")
        self.path.setPlaceholderText(str(default_home()))
        layout.addWidget(self.path)
        browse = QHBoxLayout()
        self.folder = QPushButton("选择目录…")
        self.file = QPushButton("选择会话文件…")
        self.reset = QPushButton("恢复自动检测")
        browse.addWidget(self.folder)
        browse.addWidget(self.file)
        browse.addStretch()
        browse.addWidget(self.reset)
        layout.addLayout(browse)

        hint = QLabel("可粘贴路径或选择 .codex 主目录。若一直显示「等任务」，试试直接选 "
                      "sessions 目录，跳过索引。选 rollout-*.jsonl 文件可锁定单个会话。",
                      objectName="hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.message = QLabel(objectName="error")
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message, 1)
        actions = QHBoxLayout()
        actions.addWidget(QLabel("联网刷新仍使用当前 CLI 账号。", objectName="hint"))
        actions.addStretch()
        self.cancel = QPushButton("取消")
        self.save = QPushButton("保存", objectName="save")
        actions.addWidget(self.cancel)
        actions.addWidget(self.save)
        layout.addLayout(actions)
        for button in (self.folder, self.file, self.reset, self.cancel):
            button.setAutoDefault(False)
        self.save.setDefault(True)
        self.path.textChanged.connect(self._edited)
        self.folder.clicked.connect(self._folder)
        self.file.clicked.connect(self._file)
        self.reset.clicked.connect(self.path.clear)
        self.cancel.clicked.connect(self.reject)
        self.save.clicked.connect(self._save)
        self.validated.connect(self._apply)
        self._edited()
        if session.codex and session.codex.status.state == "unavailable":
            self.message.setText("当前路径无法读取，请检查位置或恢复自动检测。")

    def _edited(self):
        value = self.path.text().strip()
        path = Path(value.strip('"'))
        if not value:
            mode = "自动检测"
        elif path.match("rollout-*.jsonl"):
            mode = "手动 · 单个会话"
        elif path.name.casefold() == "sessions":
            mode = "手动 · 跳过索引"
        else:
            mode = "手动 · 主目录"
        self.mode.setText(mode)
        self.path.setToolTip(value or self.path.placeholderText())
        self.reset.setEnabled(bool(value))
        self.message.setText("" if self.session.codex else "联动已关闭。保存后将在下次启用时读取。")

    def _initial_dir(self):
        path = Path(self.path.text().strip().strip('"') or self.path.placeholderText())
        return str(path.parent if path.match("rollout-*.jsonl") else path)

    def _folder(self):
        path = QFileDialog.getExistingDirectory(self, "选择 Codex 主目录或 sessions 目录",
                                                self._initial_dir())
        if path:
            self.path.setText(QDir.toNativeSeparators(path))

    def _file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 Codex 会话文件", self._initial_dir(),
                                              "Codex 会话 (rollout-*.jsonl)")
        if path:
            self.path.setText(QDir.toNativeSeparators(path))

    def _save(self):
        value = self.path.text().strip()
        if not value:
            self._apply("", "")
            return
        enabled = self.session.codex is not None
        # A disconnected drive may take time to answer. Keep Cancel responsive.
        for widget in (self.path, self.folder, self.file, self.reset, self.save):
            widget.setEnabled(False)
        self.message.setText("正在检查路径…")

        def check():
            try:
                location = validate_location(value, inspect_file=enabled)
            except ValueError as exc:
                self.validated.emit("", str(exc))
            else:
                self.validated.emit(location, "")

        QThreadPool.globalInstance().start(check)

    @Slot(str, str)
    def _apply(self, location, error):
        if not self.isVisible():
            return  # Cancelled while the drive was being checked.
        if not error:
            try:
                self.session.set_codex_location(location)
            except OSError:
                error = "无法保存设置，请检查本地设置文件的写入权限。"
            else:
                self.accept()
                return
        for widget in (self.path, self.folder, self.file, self.save):
            widget.setEnabled(True)
        self._edited()
        self.message.setText(error)
        self.path.setFocus()
