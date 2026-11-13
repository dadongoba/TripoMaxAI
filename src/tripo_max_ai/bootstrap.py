from __future__ import annotations

from pathlib import Path

from .domain import WorkflowError

_panel = None
_host = None


def register(data_root=None, show=True):
    global _panel, _host
    from .proxy_runtime import auto_start
    auto_start()  # 代理可选：未配置订阅或启动失败时保持直连，不阻断插件加载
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
    from .proxy_runtime import auto_stop
    auto_stop()
