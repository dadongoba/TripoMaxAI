# -*- coding: utf-8 -*-
"""P3 + P4 探针：JS↔Python 全链路 + 与现有插件共存（在 3ds Max 进程内执行）。

由 scripts/probe_p3_p4.ms 调起。
P3 闭环：JS 调 Python 建盒子 → Python 经 eval_js 推 JS → JS 回调 Python 报收 → Python 记录。
P4 共存：不卸载正在运行的插件，只观察 60630 / 插件面板 / 代理环境变量与本探针是否互扰。

不改产品代码；只创建一个临时盒子（TripoMaxAI_P3_Box），结束后删除。
状态文件：%LOCALAPPDATA%/TripoMaxAI/p3_p4_status.json
"""
import json
import os
import socket
import sys
import tempfile
import threading
import traceback
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEPS = Path(r"C:/Users/JDWuX/AppData/Local/TripoMaxAI/probe_deps")
STATUS = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "TripoMaxAI" / "p3_p4_status.json"
DOCK_TITLE = "TripoMaxAI P3/P4 Dock"
BOX_NAME = "TripoMaxAI_P3_Box"

_state = {"stage": "start", "stages": {}, "errors": [], "flags": {}}
_keep = {}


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
                "updatedAt": _now(),
            }
        )
        STATUS.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print("[P3P4] status write failed: %s" % exc)


def _stage(stage_name, **data):
    """stage_name 不叫 name：避免调用方传 name= 业务参数时与形参冲突。"""
    _state["stage"] = stage_name
    _state["stages"][stage_name] = {"at": _now(), "ok": True, **data}
    _flush()
    print("[P3P4] stage=%s %s" % (stage_name, data or ""))


def _fail(name, exc):
    _state["stage"] = name
    _state["stages"][name] = {
        "at": _now(), "ok": False,
        "error": "%s: %s" % (type(exc).__name__, exc),
        "traceback": traceback.format_exc()[-2000:],
    }
    _state["errors"].append(_state["stages"][name]["error"])
    _flush()
    print("[P3P4] FAILED at %s: %s" % (name, exc))


def _port_open(port=60630):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def _proxy_env():
    keys = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy")
    return {k: ("set" if os.environ.get(k) else "unset") for k in keys}


PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{font-family:sans-serif;background:#fff;color:#111;padding:12px;font-size:14px}
pre{background:#f1efe8;padding:8px;border-radius:6px;white-space:pre-wrap;font-size:12px}
.ok{color:#0f6e56}.bad{color:#a32d2d}
</style></head><body>
<h1 style="font-size:17px">P3 / P4 probe</h1>
<div>create_box: <b id="create" class="bad">…</b></div>
<div>echo: <b id="echo" class="bad">…</b></div>
<div>python → js push: <b id="push" class="bad">…</b></div>
<pre id="raw">waiting</pre>
<script>
async function run(){
  try{
    const box = await auroraview.api.create_box({name: "%BOX%"});
    document.getElementById('create').textContent = 'OK';
    document.getElementById('create').className = 'ok';
    const echo = await auroraview.api.echo({message: "js-to-py"});
    document.getElementById('echo').textContent = echo;
    document.getElementById('echo').className = echo.indexOf('pong') === 0 ? 'ok' : 'bad';
    document.getElementById('raw').textContent = JSON.stringify(box);
    window.__createOk = true;
  }catch(e){
    document.getElementById('raw').textContent = 'ERR ' + e;
    await auroraview.api.report({event: 'error', detail: String(e)});
  }
}
window.markDone = async function(v){
  const el = document.getElementById('push');
  el.textContent = 'received: ' + v;
  el.className = 'ok';
  await auroraview.api.report({event: 'push_received', detail: String(v)});
};
// 页面用 fetch('/ready') 告诉 Python「JS 已经在跑」，Python 收到才 bind_api。
// 原因（Max 外对照实验已证）：QtWebView 的 loadFinished 信号不送达；
// 在页面导航完成前 bind，api.* 会被注入到随后被替换掉的旧文档，JS 侧只剩空的 api 对象。
function ping(){try{fetch('/ready',{cache:'no-store'});}catch(e){}}
window.startProbe = async function(){
  // 先回传桥的真实形状，失败时无需再猜全局名/方法表
  try{
    await auroraview.api.report({event: 'bridge_shape', detail: JSON.stringify({
      root: (typeof auroraview !== 'undefined') ? Object.keys(auroraview) : 'undefined',
      apiKeys: (typeof auroraview !== 'undefined' && auroraview.api) ? Object.keys(auroraview.api) : null,
      hasCreateBox: (typeof auroraview !== 'undefined' && auroraview.api) ? (typeof auroraview.api.create_box) : 'no-api'
    })});
  }catch(e){
    document.getElementById('raw').textContent = 'BRIDGE PROBE ERR ' + e;
  }
  await run();
};
ping();
</script></body></html>
"""


def main():
    _flush()
    _state["pluginDetected"] = _port_open()
    _state["proxyEnv"] = _proxy_env()
    try:
        sys.path.insert(0, str(DEPS))
        import auroraview
        import qtpy
        from qtpy import QtCore, QtWidgets

        _stage("import", auroraview=getattr(auroraview, "__version__", "?"), binding=qtpy.API_NAME, qt=qtpy.QT_VERSION)
    except BaseException as exc:  # noqa: BLE001
        _fail("import", exc)
        return

    try:
        import qtmax

        parent = qtmax.GetQMaxMainWindow()
        if parent is None:
            raise RuntimeError("GetQMaxMainWindow() 返回 None")
        _stage("main_window", title=parent.windowTitle())
    except BaseException as exc:  # noqa: BLE001
        _fail("main_window", exc)
        return

    try:
        from pymxs import runtime as rt

        _stage("pymxs", maxVersion=str(rt.maxVersion()))
    except BaseException as exc:  # noqa: BLE001
        _fail("pymxs", exc)
        return

    try:
        tmp = Path(tempfile.mkdtemp(prefix="tripomaxai_p3_"))
        (tmp / "index.html").write_text(PAGE.replace("%BOX%", BOX_NAME), encoding="utf-8")
        ready = {"hits": 0}

        class ReadyHandler(SimpleHTTPRequestHandler):
            """/ready 由页面在 JS 跑起来后自行 fetch —— 不依赖桥、不依赖 Qt 信号。"""

            def do_GET(self):  # noqa: N802
                if self.path.startswith("/ready"):
                    ready["hits"] += 1
                    self.send_response(204)
                    self.end_headers()
                    return
                super().do_GET()

            def log_message(self, *args):  # 静音，避免刷满 MaxScript Listener
                return

        handler = partial(ReadyHandler, directory=str(tmp))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d/index.html" % server.server_address[1]
        _keep["server"] = server
        _stage("http", url=url)
    except BaseException as exc:  # noqa: BLE001
        _fail("http", exc)
        return

    try:
        from auroraview import QtWebView

        class ProbeApi:
            def create_box(self, name: str = BOX_NAME):
                before = len(rt.objects)
                obj = rt.Box(length=10, width=10, height=10, name=name)
                after = len(rt.objects)
                _state["flags"]["js_create_box"] = True
                _state["boxCreated"] = {"name": str(name), "objectsBefore": before, "objectsAfter": after}
                _stage("js_create_box", boxName=str(name), before=before, after=after)
                return {"created": str(obj), "objects": after, "maxVersion": str(rt.maxVersion())}

            def echo(self, message: str = ""):
                _state["flags"]["js_echo"] = True
                return "pong:" + str(message)

            def report(self, event: str = "", detail: str = ""):
                _state["flags"][str(event)] = True
                _stage("js_report_" + str(event), detail=str(detail)[:300])
                return True

        dock = QtWidgets.QDockWidget(DOCK_TITLE, parent)
        dock.setObjectName("TripoMaxAIP3P4Dock")
        webview = QtWebView(parent=dock, title="TripoMaxAI P3/P4", width=520, height=700, url=url)
        _bound = {"done": False}

        def do_bind(at):
            """页面 JS 已经在跑之后才绑定，注入才会落在当前文档。"""
            if _bound["done"]:
                return
            _bound["done"] = True
            try:
                webview.bind_api(ProbeApi())  # QtWebView 签名无 allow_rebind
                _stage("bind_api", boundAt=at, readyHits=ready["hits"], namespace="api")
                QtCore.QTimer.singleShot(
                    400, lambda: webview.eval_js("window.startProbe && window.startProbe()")
                )
                QtCore.QTimer.singleShot(3500, push)
                QtCore.QTimer.singleShot(9000, finalize)
            except BaseException as exc:  # noqa: BLE001
                _fail("bind_api", exc)

        def poll_ready():
            if _bound["done"]:
                return
            if ready["hits"] > 0:
                do_bind("after_page_js_alive")
                return
            _state["readyPolls"] = _state.get("readyPolls", 0) + 1
            if _state["readyPolls"] < 150:  # 最长等 ~18s
                QtCore.QTimer.singleShot(120, poll_ready)

        def on_loaded(load_ok):
            # 仅记录：Max 外对照实验里该信号两种时序都未送达，不可作为就绪判据
            _state["loadFinishedSignal"] = bool(load_ok)
            _flush()

        webview.loadFinished.connect(on_loaded)
        dock.setWidget(webview)
        parent.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)
        dock.show()
        dock.raise_()
        webview.show()
        _keep.update({"dock": dock, "webview": webview, "rt": rt, "parent": parent})
        _stage("dock", visible=dock.isVisible(), port60630=_port_open(), proxyEnv=_proxy_env())
        # 等页面 ping /ready 再 bind（不依赖 loadFinished 信号）
        QtCore.QTimer.singleShot(150, poll_ready)
    except BaseException as exc:  # noqa: BLE001
        _fail("dock", exc)
        return

    def push():
        try:
            _keep["webview"].eval_js("window.markDone && window.markDone('py-to-js')")
            _stage("python_push", sent=True)
        except BaseException as exc:  # noqa: BLE001
            _fail("python_push", exc)

    def finalize():
        if _state.get("_finalized"):
            return
        _state["_finalized"] = True
        try:
            flags = _state["flags"]
            _state["p3"] = {
                "js_to_python_create_box": bool(flags.get("js_create_box")),
                "js_to_python_echo": bool(flags.get("js_echo")),
                "python_to_js_push_delivered": bool(flags.get("push_received")),
                "roundtrip_complete": all(
                    flags.get(k) for k in ("js_create_box", "js_echo", "push_received")
                ),
            }
            if "rt" in _keep and _state.get("boxCreated"):
                try:
                    for obj in list(_keep["rt"].objects):
                        if str(obj.name) == BOX_NAME:
                            _keep["rt"].delete(obj)
                    _state["boxDeleted"] = True
                except BaseException as exc:  # noqa: BLE001
                    _state["boxDeleted"] = "failed: %s" % exc
            _state["p4"] = {
                "pluginPort60630AtStart": _state.get("pluginDetected"),
                "pluginPort60630AfterDock": _port_open(),
                "proxyEnv": _proxy_env(),
                "coexistNoException": not _state["errors"],
                "lifecycleTeardownTested": False,
                "lifecycleNote": "未卸载正在运行的插件；register/unregister 生命周期留单独一轮，避免打断用户现场",
            }
            _state["ok"] = not _state["errors"] and _state["p3"]["roundtrip_complete"]
            _stage("done", ok=_state["ok"])
        except BaseException as exc:  # noqa: BLE001
            _fail("finalize", exc)

    # push / finalize 已由 on_loaded 排程；这里只留「页面始终没加载完成」时的兜底，
    # 避免探针面板挂死没有状态产出。
    QtCore.QTimer.singleShot(25000, finalize)


main()
