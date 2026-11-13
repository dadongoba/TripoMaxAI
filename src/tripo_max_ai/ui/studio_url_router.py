"""Route official Studio URLs into the isolated session in background mode.

With the switch off this is a plain QDesktopServices.openUrl call, so 0.6.2
behaviour is unchanged. With the switch on we never spawn a second, visible
system-default browser: the request goes through session.workspace /
session.login on the hidden isolated Edge instead. If no Studio session widget
is mounted we explain the situation instead of silently opening a window.
"""
from __future__ import annotations

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets


def _enabled(settings):
    value = settings.value("studioSessionBackgroundMode", False)
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _find_session_widget():
    app = QtWidgets.QApplication.instance()
    if app is None:
        return None
    for top in app.topLevelWidgets():
        for widget in top.findChildren(QtWidgets.QWidget):
            if type(widget).__name__ == "StudioSessionWidget" and hasattr(widget, "open_studio_url"):
                return widget
    return None


def open_studio_url(url, requester=None, settings=None):
    """Returns 'system_browser', 'session' or 'no_session'."""
    prefs = settings or QtCore.QSettings("TripoMaxAI", "Workspace")
    if not _enabled(prefs):
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(str(url)))
        return "system_browser"
    session = _find_session_widget()
    if session is None:
        parent = requester if isinstance(requester, QtWidgets.QWidget) else None
        QtWidgets.QMessageBox.information(
            parent, "Studio 后台会话",
            "后台模式已开启：请在插件的 Studio 页使用「重新打开登录窗口」或官网工具入口打开页面，"
            "避免额外弹出一个系统浏览器窗口。")
        return "no_session"
    session.open_studio_url(str(url))
    return "session"
