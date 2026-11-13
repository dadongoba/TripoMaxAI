"""Embedded import-service page: TripoMaxAI stays a single dock.

The bundled upstream Bridge used to own a second QDockWidget.  In merged mode
``upstream_bridge.register(..., embed_panel=True)`` creates its panel shell
without attaching it to the Max main window; this page takes the shell's
content widget and hosts it inside the one TripoMaxAI dock.

No second window, no second menu, no second 60630 owner.  If embedding ever
fails (older Max build, missing qtmax), the page degrades to a read-only
status label instead of silently opening the old separate dock.
"""
from __future__ import annotations

try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets

from .help import help_heading


class BridgePage(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("TripoMaxAI_BridgePage")
        self._disposed = False
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(help_heading("导入服务 · 60630", "studio_session_bridge"))
        self.notice = QtWidgets.QLabel()
        self.notice.setWordWrap(True)
        layout.addWidget(self.notice)
        self.scroll = QtWidgets.QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll, 1)
        self.fallback = QtWidgets.QLabel("读取导入服务状态…")
        self.fallback.setWordWrap(True)
        self.fallback.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        self.fallback.hide()
        layout.addWidget(self.fallback)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self._refresh_fallback)
        content = None
        try:
            from ..upstream_bridge.ui import panel as bridge_panel
            content = bridge_panel.embedded_content(self.scroll)
        except Exception as exc:
            self.notice.setText("导入服务界面未能挂载：%s" % str(exc)[:140])
        if content is not None:
            self.scroll.setWidget(content)
            self.notice.setText(
                "本机 60630 服务随插件自动启动；连接状态、传输进度、缓存目录与日志都在此页，"
                "不再有独立 Bridge 窗口。官网开关在 Studio 登录后自动尝试连接。")
        else:
            self.notice.setText(
                "导入服务界面未挂载，仅显示只读状态；不会弹出第二个窗口。")
            self.fallback.show()
            self.timer.start()
            self._refresh_fallback()

    def _refresh_fallback(self):
        if self._disposed or not self.fallback.isVisible():
            return
        try:
            from ..bridge import BridgeAdapter
            state = BridgeAdapter().snapshot()
            self.fallback.setText("状态：%s\n%s" % (state["state"], state["message"]))
        except Exception as exc:
            self.fallback.setText("状态读取失败：%s" % str(exc)[:120])

    def dispose(self):
        self._disposed = True
        self.timer.stop()
