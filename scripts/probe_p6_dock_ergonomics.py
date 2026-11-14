"""P6 停靠手感探针：同一面板内切换 4 种容器形态，用真实拖拽手感做淘汰。

背景：P3/P4 证明 auroraview QtWebView 能停靠、能双向通信，但用户反馈
「不好拖拽、不好调整大小」。根因是架构性的：
    WebView2 是 Win32 子 HWND，QtWebView.resizeEvent 里
    `container.setGeometry(0, 0, width, height)` 让它严格铺满 widget，
    而 QDockWidget 的 resize 手柄只有 2–4px —— 鼠标几乎必然先落进 WebView，
    win32 子窗口吃掉事件，dock 拿不到。

四种形态：
    A 基线   ：margins 0，即当前 P2/P3 的形态（对照组）
    B 留边距 ：四周 8px Qt 区域，鼠标有地方抓
    C 宽分隔条：B + 改 Max 主窗口 QMainWindow::separator 到 10px（会动全局样式，可还原）
    D 浮动   ：dock.setFloating(True)，退回原生窗口，拖拽缩放交给 Windows

用法：3ds Max → Scripting → Run Script → probe_p6_dock_ergonomics.ms
      面板内点 A/B/C/D，每个模式都试「拖标题栏 / 拖边缘 / 拖去别处停靠」。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import traceback
from datetime import datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEPS = Path(os.environ["LOCALAPPDATA"]) / "TripoMaxAI" / "probe_deps"
STATUS = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "TripoMaxAI" / "p6_dock_status.json"
DOCK_TITLE = "TripoMaxAI P6 手感探针"

_state = {
    "probe": "P6_dock_ergonomics",
    "currentMode": None,
    "stages": {},
    "errors": [],
    "modeSwitches": [],
    "notes": [],
}
_keep: dict = {}


def _now():
    return datetime.now().astimezone().isoformat()


def _flush():
    try:
        payload = dict(_state)
        payload["pid"] = os.getpid()
        payload["python"] = sys.version.split()[0]
        payload["updatedAt"] = _now()
        STATUS.parent.mkdir(parents=True, exist_ok=True)
        STATUS.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        print("[P6] status write failed: %s" % exc)


def _stage(stage_name, **data):
    _state["stages"][stage_name] = {"at": _now(), "ok": True, **data}
    _state["currentMode"] = _state.get("currentMode")
    _flush()
    print("[P6] stage=%s %s" % (stage_name, data or ""))


def _fail(stage_name, exc):
    _state["stages"][stage_name] = {
        "at": _now(), "ok": False,
        "error": "%s: %s" % (type(exc).__name__, exc),
        "traceback": traceback.format_exc()[-2000:],
    }
    _state["errors"].append(_state["stages"][stage_name]["error"])
    _flush()
    print("[P6] FAILED at %s: %s" % (stage_name, exc))


PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{font-family:"Microsoft YaHei",sans-serif;background:#fff;color:#1a1a1a;padding:14px;font-size:13px;line-height:1.6}
h1{font-size:16px;margin:0 0 10px}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px}
button{flex:1 1 45%;padding:10px 6px;font-size:13px;border:1px solid #c9c4bb;background:#f5f2ec;
  border-radius:6px;cursor:pointer;font-family:inherit}
button:hover{background:#e8e3d9}
button.on{background:#0f6e56;color:#fff;border-color:#0f6e56}
#cur{font-weight:600;color:#0f6e56;margin:8px 0 4px}
ol{padding-left:18px;margin:6px 0}
li{margin:3px 0}
.hint{color:#7a7469;font-size:12px;margin-top:10px;border-top:1px solid #e6e1d8;padding-top:8px}
code{background:#f1efe8;padding:1px 4px;border-radius:3px}
</style></head><body>
<h1>P6 停靠手感探针</h1>
<div class="row">
  <button data-m="A">A 基线</button>
  <button data-m="B">B 留边距</button>
  <button data-m="C">C 宽分隔条</button>
  <button data-m="D">D 浮动</button>
</div>
<div id="cur">当前：A</div>
<ol>
  <li>拖面板<b>标题栏</b>——能不能移动 / 变浮动</li>
  <li>把鼠标放面板<b>四条边</b>——能不能改大小</li>
  <li>把面板<b>拖到别处</b>——能不能重新停靠</li>
</ol>
<div class="hint">
每个模式都试这三件事。<br>
C 会临时改 Max 主窗口的 <code>QMainWindow::separator</code> 宽度，切回 A/B/D 自动还原。<br>
D 是原生浮动窗口，拖拽缩放手感最好，但不占停靠位（可随时拖回去再停靠）。
</div>
<script>
async function setMode(m){
  document.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.m === m));
  document.getElementById('cur').textContent = '当前：' + m;
  try{
    const r = await auroraview.api.set_mode({mode: m});
    document.getElementById('cur').textContent = '当前：' + m + '（' + (r && r.note ? r.note : 'ok') + '）';
  }catch(e){
    document.getElementById('cur').textContent = '切换失败：' + e;
  }
}
document.querySelectorAll('button').forEach(b => b.addEventListener('click', () => setMode(b.dataset.m)));
function ping(){try{fetch('/ready',{cache:'no-store'});}catch(e){}}
window.startProbe = async function(){
  try{ await auroraview.api.report({event:'panel_ready', detail:'p6'}); }catch(e){}
};
ping();
</script></body></html>
"""


def main():
    _flush()
    try:
        sys.path.insert(0, str(DEPS))
        import auroraview  # noqa: F401
        import qtpy
        from qtpy import QtCore, QtWidgets
        _stage("import", auroraview=getattr(auroraview, "__version__", "?"),
               binding=qtpy.API_NAME, qt=qtpy.QT_VERSION)
    except BaseException as exc:  # noqa: BLE001
        _fail("import", exc)
        return

    try:
        import qtmax
        parent = qtmax.GetQMaxMainWindow()
        if parent is None:
            raise RuntimeError("GetQMaxMainWindow() 返回 None")
        _state["maxStyleSheetLen"] = len(parent.styleSheet() or "")
        _stage("main_window", title=parent.windowTitle(), styleLen=len(parent.styleSheet() or ""))
    except BaseException as exc:  # noqa: BLE001
        _fail("main_window", exc)
        return

    try:
        tmp = Path(tempfile.mkdtemp(prefix="tripomaxai_p6_"))
        (tmp / "index.html").write_text(PAGE, encoding="utf-8")
        ready = {"hits": 0}

        class ReadyHandler(SimpleHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                if self.path.startswith("/ready"):
                    ready["hits"] += 1
                    self.send_response(204)
                    self.end_headers()
                    return
                super().do_GET()

            def log_message(self, *args):
                return

        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(ReadyHandler, directory=str(tmp)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = "http://127.0.0.1:%d/index.html" % server.server_address[1]
        _keep["server"] = server
        _stage("http", url=url)
    except BaseException as exc:  # noqa: BLE001
        _fail("http", exc)
        return

    try:
        from auroraview import QtWebView

        original_style = parent.styleSheet() or ""
        _keep["orig_style"] = original_style

        dock = QtWidgets.QDockWidget(DOCK_TITLE, parent)
        dock.setObjectName("TripoMaxAIP6Dock")

        container = QtWidgets.QWidget(dock)
        layout = QtWidgets.QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        webview = QtWebView(
            parent=container,
            title="TripoMaxAI P6",
            width=520,
            height=700,
            url=url,
            data_directory=str(Path(tempfile.mkdtemp(prefix="tripomaxai_p6_udf_"))),
        )
        layout.addWidget(webview)
        dock.setWidget(container)

        _keep.update({"dock": dock, "container": container, "layout": layout,
                      "webview": webview, "parent": parent})

        def apply_mode(mode: str) -> str:
            """切换容器形态。每次都先复位，避免模式之间互相污染。"""
            note = ""
            dock.setFloating(False)
            layout.setContentsMargins(0, 0, 0, 0)
            if parent.styleSheet() != original_style:
                parent.setStyleSheet(original_style)  # 还原 Max 原有样式

            if mode == "A":
                note = "裸容器，0 边距（对照）"
            elif mode == "B":
                layout.setContentsMargins(8, 8, 8, 8)
                note = "四周留 8px，鼠标可抓边框"
            elif mode == "C":
                layout.setContentsMargins(8, 8, 8, 8)
                parent.setStyleSheet(
                    original_style
                    + "\nQMainWindow::separator{width:10px;height:10px;background:#8a8578;}"
                )
                note = "8px 边距 + 10px 分隔条（改了 Max 全局样式）"
            elif mode == "D":
                dock.setFloating(True)
                dock.resize(560, 760)
                note = "原生浮动窗口，拖拽缩放手感最好"
            else:
                raise ValueError("未知模式: %s" % mode)

            _state["currentMode"] = mode
            _state["modeSwitches"].append({"at": _now(), "mode": mode, "note": note})
            _stage("mode_" + mode, note=note, margins=[layout.contentsMargins().left(),
                                                       layout.contentsMargins().top(),
                                                       layout.contentsMargins().right(),
                                                       layout.contentsMargins().bottom()],
                   floating=dock.isFloating())
            return note

        _keep["apply_mode"] = apply_mode

        class DockApi:
            def set_mode(self, mode: str = "A"):
                note = apply_mode(str(mode).upper())
                return {"mode": str(mode).upper(), "note": note,
                        "floating": bool(_keep["dock"].isFloating())}

            def report(self, event: str = "", detail: str = ""):
                _stage("js_report_" + str(event), detail=str(detail)[:200])
                return True

        api = DockApi()
        _keep["api"] = api

        def do_bind(at):
            try:
                webview.bind_api(api)  # QtWebView 签名无 allow_rebind
                _stage("bind_api", boundAt=at, readyHits=ready["hits"])
                QtCore.QTimer.singleShot(300, lambda: webview.eval_js("window.startProbe && window.startProbe()"))
            except BaseException as exc:  # noqa: BLE001
                _fail("bind_api", exc)

        def poll_ready():
            if ready["hits"] > 0:
                do_bind("after_page_js_alive")
                return
            _state["readyPolls"] = _state.get("readyPolls", 0) + 1
            if _state["readyPolls"] < 120:
                QtCore.QTimer.singleShot(120, poll_ready)

        parent.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)
        dock.show()
        dock.raise_()
        _state["dockFeatures"] = int(dock.features())
        _state["allowedAreas"] = int(dock.allowedAreas())
        _stage("dock", visible=dock.isVisible(), features=int(dock.features()),
               titleBarHeight=dock.titleBarWidget().height() if dock.titleBarWidget() else None)
        QtCore.QTimer.singleShot(150, poll_ready)
    except BaseException as exc:  # noqa: BLE001
        _fail("dock", exc)
        return

    _stage("ready_for_manual_test")


main()
