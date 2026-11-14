# -*- coding: utf-8 -*-
"""P2 探针：把 auroraview QtWebView 停靠进 3ds Max（在 Max 进程内执行）。

由 scripts/probe_p2_dock.ms 通过 Python.ExecuteFile 调起。
只写探针状态文件，不改产品代码、不注册插件、不占用 60630。
状态文件：%LOCALAPPDATA%/TripoMaxAI/p2_probe_status.json
"""
import json
import os
import sys
import tempfile
import threading
import traceback
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from pathlib import Path

DEPS = Path(r"C:/Users/JDWuX/AppData/Local/TripoMaxAI/probe_deps")
STATUS = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "TripoMaxAI" / "p2_probe_status.json"
DOCK_TITLE = "TripoMaxAI P2 Dock"

_state = {"stage": "start", "stages": {}, "errors": []}
_keepalive = {}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _flush():
    try:
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(_state)
        payload.update(
            {
                "dockTitle": DOCK_TITLE,
                "pid": os.getpid(),
                "python": sys.version.split()[0],
                "deps": str(DEPS),
                "updatedAt": _now(),
            }
        )
        STATUS.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print("[P2] status write failed: %s" % exc)


def _stage(name, **data):
    _state["stage"] = name
    entry = {"at": _now(), "ok": True}
    entry.update(data)
    _state["stages"][name] = entry
    _flush()
    print("[P2] stage=%s %s" % (name, data or ""))


def _fail(name, exc):
    _state["stage"] = name
    _state["stages"][name] = {
        "at": _now(),
        "ok": False,
        "error": "%s: %s" % (type(exc).__name__, exc),
        "traceback": traceback.format_exc()[-2000:],
    }
    _state["errors"].append(_state["stages"][name]["error"])
    _flush()
    print("[P2] FAILED at %s: %s" % (name, exc))


def main():
    _flush()
    try:
        sys.path.insert(0, str(DEPS))
        import auroraview
        import qtpy
        from qtpy import QtCore, QtWidgets

        _stage("import", auroraview=getattr(auroraview, "__version__", "?"), qtpy=qtpy.__version__, binding=qtpy.API_NAME, qt=qtpy.QT_VERSION)
    except BaseException as exc:  # noqa: BLE001
        _fail("import", exc)
        return

    try:
        import qtmax

        parent = qtmax.GetQMaxMainWindow()
        if parent is None:
            raise RuntimeError("GetQMaxMainWindow() 返回 None")
        _stage("main_window", title=parent.windowTitle(), cls=type(parent).__name__)
    except BaseException as exc:  # noqa: BLE001
        _fail("main_window", exc)
        return

    try:
        tmp = Path(tempfile.mkdtemp(prefix="tripomaxai_p2_"))
        (tmp / "index.html").write_text(
            "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
            "body{font-family:sans-serif;background:#fff;color:#111;padding:14px;font-size:15px}"
            ".bar{height:18px;background:#185FA5;border-radius:4px;width:80%}"
            "</style></head><body>"
            "<h1 style='font-size:18px'>P2 dock probe</h1>"
            "<div class='bar'></div><p>如果这行字和蓝色条都正常显示，说明 WebView2 在 Max 内渲染正常。</p>"
            "<p style='color:#185FA5'>auroraview / WebView2</p>"
            "</body></html>",
            encoding="utf-8",
        )
        handler = partial(SimpleHTTPRequestHandler, directory=str(tmp))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d/index.html" % server.server_address[1]
        _keepalive["server"] = server
        _stage("http", url=url)
    except BaseException as exc:  # noqa: BLE001
        _fail("http", exc)
        return

    try:
        from auroraview import QtWebView

        dock = QtWidgets.QDockWidget(DOCK_TITLE, parent)
        dock.setObjectName("TripoMaxAIP2Dock")
        dock.setFeatures(
            QtWidgets.QDockWidget.DockWidgetMovable
            | QtWidgets.QDockWidget.DockWidgetFloatable
            | QtWidgets.QDockWidget.DockWidgetClosable
        )
        webview = QtWebView(parent=dock, title="TripoMaxAI P2", width=520, height=700, url=url)
        dock.setWidget(webview)
        parent.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
        dock.show()
        dock.raise_()
        webview.show()
        _keepalive.update({"dock": dock, "webview": webview, "parent": parent})
        _stage("dock", dockVisible=dock.isVisible(), size=[dock.width(), dock.height()])
    except BaseException as exc:  # noqa: BLE001
        _fail("dock", exc)
        return

    # P3 预烟测：bind_api 是否能挂上（不调用 JS，仅记录可用性）
    try:
        class ProbeApi:
            def ping(self, message="hello"):
                return {"pong": message, "from": "3ds Max"}

        bind = getattr(_keepalive["webview"], "bind_api", None)
        if bind is None:
            _stage("bind_api", available=False, note="QtWebView 无 bind_api 方法")
        else:
            bind(ProbeApi())
            _stage("bind_api", available=True, bound=True)
    except BaseException as exc:  # noqa: BLE001
        _fail("bind_api", exc)

    _state["ok"] = not _state["errors"]
    _stage("done", ok=_state["ok"])


main()
