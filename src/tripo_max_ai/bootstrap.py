from __future__ import annotations

from pathlib import Path

from .domain import WorkflowError

_panel = None
_host = None
_proxy_thread = None
_proxy_timer = None
_proxy_polls = 0
_bridge_started = False


def _qt_core():
    try:
        from PySide6 import QtCore
    except ImportError:
        from PySide2 import QtCore
    return QtCore


def _stop_proxy_timer():
    if _proxy_timer is not None:
        _proxy_timer.stop()


def _poll_proxy_activation():
    """只在 Max 主线程执行；注入 os.environ / 全局 opener 不与业务请求抢线程。"""
    global _proxy_polls
    from . import proxy_runtime
    _proxy_polls += 1
    state = proxy_runtime.activation_state()
    if state == "pending":
        proxy_runtime.activate_pending()
        state = proxy_runtime.activation_state()
    if state != "pending" or _proxy_polls >= 280:
        _stop_proxy_timer()
        if state == "pending":
            print("[TripoProxy] 等待内核就绪超时，本轮按直连运行（不阻断插件）")


def _start_proxy():
    """代理是可选增强：后台线程启动内核，主线程完成进程级注入。"""
    global _proxy_thread, _proxy_timer, _proxy_polls
    import threading
    from . import proxy_runtime
    proxy_runtime.arm()
    if _proxy_thread is None or not _proxy_thread.is_alive():

        def run():
            try:
                proxy_runtime.auto_start()
            except Exception as exc:
                print("[TripoProxy] 后台启动异常，插件按直连运行: %s" % exc)

        _proxy_thread = threading.Thread(target=run, name="TripoProxyAutostart", daemon=True)
        _proxy_thread.start()
    try:
        QtCore = _qt_core()
        if QtCore.QCoreApplication.instance() is None:
            print("[TripoProxy] 无 Qt 事件循环，跳过进程级注入（按直连运行）")
            return
        if _proxy_timer is None:
            _proxy_timer = QtCore.QTimer()
            _proxy_timer.setInterval(250)
            _proxy_timer.timeout.connect(_poll_proxy_activation)
        _proxy_polls = 0
        _proxy_timer.start()
    except Exception as exc:
        print("[TripoProxy] 无法在主线程调度注入，按直连运行: %s" % exc)


def show_panel():
    """Macro target: reopen the single TripoMaxAI dock after the user closed it."""
    if _panel is None:
        return False
    _panel.show()
    _panel.raise_()
    return True


def _start_bridge():
    """Start the bundled 60630 service once, as part of this plugin.

    The standalone Tripo Bridge used to own this server.  After the merge,
    TripoMaxAI starts it at register() so the Studio website can connect
    without the user pressing anything (the old plugin autostarted at Max
    startup too).  ``embed_panel=True`` keeps the import-service UI inside
    this plugin's single dock instead of attaching a second QDockWidget.
    """
    global _bridge_started
    if _bridge_started:
        return
    try:
        from . import legacy_bridge
        legacy_bridge.quiesce_legacy_runtime()
    except Exception:
        pass
    try:
        from . import upstream_bridge
        # One menu named TripoMaxAI; the macro opens the main panel.
        upstream_bridge.register(show_panel=False, register_menu=True,
                                 embed_panel=True)
        _bridge_started = True
    except Exception as exc:
        print("[TripoMaxAI] 内置导入服务启动失败（不影响主面板）: %s" % exc)


def _stop_bridge():
    global _bridge_started
    if not _bridge_started:
        return
    _bridge_started = False
    try:
        from . import upstream_bridge
        upstream_bridge.unregister()
    except Exception as exc:
        print("[TripoMaxAI] 内置导入服务停止异常: %s" % exc)


def register(data_root=None, show=True):
    global _panel, _host
    _start_proxy()
    _start_bridge()
    if _panel is not None:
        if show:
            _panel.show()
            _panel.raise_()
        return _panel
    from .host import MaxHost
    from .service import WorkflowService
    from .ui.panel import QtCore, QtWidgets, TripoPanel
    import qtmax
    parent = qtmax.GetQMaxMainWindow()
    if parent is None or QtWidgets.QApplication.instance() is None:
        raise WorkflowError("请在交互式 3ds Max 中加载插件")
    host = MaxHost()
    try:
        root = Path(data_root) if data_root else Path(__file__).resolve().parents[2] / "runtime"
        service = WorkflowService(root, host)
        panel = TripoPanel(service, parent)
        parent.addDockWidget(QtCore.Qt.RightDockWidgetArea, panel)
    except BaseException:
        host.close()
        raise
    _host, _panel = host, panel
    if show:
        panel.show()
    else:
        panel.hide()
    return panel


def unregister():
    global _panel, _host
    if _panel is not None:
        parent = _panel.parent()
        _panel.dispose()
        if parent is not None:
            parent.removeDockWidget(_panel)
        _panel.deleteLater()
        _panel = None
    if _host is not None:
        _host.close()
        _host = None
    _stop_proxy_timer()
    _stop_bridge()
    from .proxy_runtime import auto_stop
    auto_stop()
