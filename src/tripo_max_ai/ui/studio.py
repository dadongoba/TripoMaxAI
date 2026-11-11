"""Dedicated Studio page; independent of native API creation controls."""
try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from ..bridge import BridgeAdapter
from .help import help_row, help_heading


class StudioWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.bridge = BridgeAdapter()
        self._error = ""
        self._disposed = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(QtCore.Qt.AlignTop)
        layout.setSpacing(6)
        layout.addWidget(help_heading("Tripo Studio", "studio"))
        connect = QtWidgets.QPushButton("连接并打开 Studio")
        connect.setProperty("primary", True)
        connect.clicked.connect(lambda: self._guard(self.open_studio))
        layout.addWidget(help_row(connect, "studio"))
        settings = QtWidgets.QPushButton("打开 Bridge 状态与设置")
        settings.clicked.connect(lambda: self._guard(self.bridge.show_original_panel))
        layout.addWidget(help_row(settings, "studio"))
        self.connection = QtWidgets.QLabel()
        layout.addWidget(self.connection)
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedHeight(3)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.message = QtWidgets.QLabel()
        self.message.setWordWrap(True)
        self.message.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.addWidget(self.message)
        layout.addStretch()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def _guard(self, action):
        self._error = ""
        try:
            action()
        except Exception as exc:
            self._error = str(exc)
        self.refresh()

    def open_studio(self):
        self.bridge.connect()
        QtGui.QDesktopServices.openUrl(QtCore.QUrl("https://studio.tripo3d.com/workspace/generate"))

    def refresh(self):
        if self._disposed:
            return
        state = self.bridge.snapshot()
        self.connection.setText(state["state"])
        self.progress.setValue(state["progress"])
        self.message.setText(self._error or state["message"])

    def dispose(self):
        self._disposed = True
        self.timer.stop()
        self.bridge.close()
