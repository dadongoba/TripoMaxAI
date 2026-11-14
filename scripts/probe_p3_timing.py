"""P3 时序对照实验（Max 外，PySide6 + WebView2）。

目的：证明 bind_api 的时机决定 JS 侧能否拿到 api.* 方法。

- early : 构造 QtWebView 后立刻 bind_api，页面自动 run  —— 复现 P3 首轮报错
- after : 等页面用 fetch('/ready') 回报「JS 已在跑」之后再 bind_api，然后触发 startProbe

为什么用 HTTP 握手而不是 loadFinished 信号：
    实测该信号在 QtWebView 上不一定送达（P3 timing 首轮 after 模式 boundAt=null）。
    fetch 由页面自己发出，不依赖桥也不依赖 Qt 信号，是「JS 真的活着」的硬证据。

用法：
    python probe_p3_timing.py                # 父进程，跑两个 case 并对比
    python probe_p3_timing.py --mode early    # 子进程，单个用例
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEPS = Path(os.environ["LOCALAPPDATA"]) / "TripoMaxAI" / "probe_deps"
SYS_PY = r"C:/Users/JDWuX/AppData/Local/Programs/Python/Python312/python.exe"
OUT_DIR = Path(os.environ["LOCALAPPDATA"]) / "TripoMaxAI"
HERE = Path(__file__).resolve()

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<script>function ping(){try{fetch('/ready',{cache:'no-store'});}catch(e){}}</script>
<style>
body{font-family:sans-serif;background:#fff;color:#111;padding:12px;font-size:14px}
pre{background:#f1efe8;padding:8px;border-radius:6px;white-space:pre-wrap;font-size:12px}
</style></head><body>
<h1 style="font-size:16px">P3 timing / %MODE%</h1>
<pre id="out">waiting</pre>
<script>
window.__result = 'no-run';
async function run(){
  try{
    const e = await auroraview.api.echo({message: 'js-to-py'});
    window.__result = 'OK:' + e;
  }catch(err){
    window.__result = 'ERR:' + err;
  }
  document.getElementById('out').textContent =
    window.__result + '\\napiKeys=' + JSON.stringify(
      (typeof auroraview !== 'undefined' && auroraview.api) ? Object.keys(auroraview.api) : null);
  try{
    await auroraview.api.report({event: 'probe_result', detail: window.__result});
  }catch(e){
    // report 也走 api.* —— 桥不通时这里必然失败，属于被测事实
  }
}
window.startProbe = run;
%AUTORUN%
ping();
</script></body></html>
"""


def child(mode: str) -> int:
    sys.path.insert(0, str(DEPS))
    from qtpy import QtCore, QtWidgets  # noqa: PLC0415
    from auroraview import QtWebView  # noqa: PLC0415

    tmp = Path(tempfile.mkdtemp(prefix="tripomaxai_p3t_"))
    page = PAGE.replace("%MODE%", mode).replace(
        "%AUTORUN%", "run();" if mode == "early" else ""
    )
    (tmp / "index.html").write_text(page, encoding="utf-8")

    ready = {"hits": 0, "at": None}

    class ReadyHandler(SimpleHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/ready"):
                ready["hits"] += 1
                ready["at"] = time.strftime("%H:%M:%S")
                self.send_response(204)
                self.end_headers()
                return
            super().do_GET()

        def log_message(self, *args):  # 静音
            return

    handler = partial(ReadyHandler, directory=str(tmp))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/index.html" % server.server_address[1]

    result = {
        "mode": mode,
        "url": url,
        "readyHits": 0,
        "loadFinishedSignal": None,
        "boundAt": None,
        "bindApiOk": False,
        "jsReported": None,
        "jsToPythonEcho": False,
        "notes": [],
    }

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    class Api:
        def echo(self, message: str = ""):
            result["jsToPythonEcho"] = True
            result["notes"].append("echo called with %r" % message)
            return "pong:" + str(message)

        def report(self, event: str = "", detail: str = ""):
            result["jsReported"] = detail
            result["notes"].append("report %s" % event)
            return True

    api = Api()
    # 独立 WebView2 用户数据目录：共享目录会被 Max 里正在跑的 WebView2 实例锁住，
    # 触发 HRESULT 0x8007139F（组或资源的状态不正确）。
    udf = tempfile.mkdtemp(prefix="tripomaxai_udf_%s_" % mode)
    result["dataDirectory"] = udf
    webview = QtWebView(
        title="P3 timing %s" % mode,
        width=460,
        height=320,
        url=url,
        data_directory=udf,
    )

    def do_bind(at: str):
        try:
            # QtWebView.bind_api(api, namespace="api")：不接受 allow_rebind，
            # 重复绑定靠外层 bindApiOk 守卫控制。
            webview.bind_api(api)
            result["bindApiOk"] = True
            result["boundAt"] = at
            QtCore.QTimer.singleShot(
                400, lambda: webview.eval_js("window.startProbe && window.startProbe()")
            )
        except BaseException as exc:  # noqa: BLE001
            result["notes"].append("bind failed: %s" % exc)

    if mode == "early":
        # 旧时序：页面还在导航就注入，复现首轮失败
        do_bind("before_load_finished")

    def on_loaded(load_ok):
        result["loadFinishedSignal"] = bool(load_ok)

    def poll_ready():
        """等页面自己 ping 回来，再 bind —— 此时注入必然落在当前文档。"""
        if not result["bindApiOk"] and ready["hits"] > 0:
            result["readyHits"] = ready["hits"]
            if mode == "after":
                do_bind("after_page_js_alive")
        if not result.get("_stopped"):
            QtCore.QTimer.singleShot(120, poll_ready)

    def finish():
        result["_stopped"] = True
        result["readyHits"] = ready["hits"]
        result["done"] = True
        app.quit()

    webview.loadFinished.connect(on_loaded)
    webview.show()

    QtCore.QTimer.singleShot(150, poll_ready)
    # report 回来就提前收工；否则 9 秒收口
    QtCore.QTimer.singleShot(
        3000, lambda: finish() if result["jsReported"] is not None else None
    )
    QtCore.QTimer.singleShot(9000, finish)
    app.exec()

    out = OUT_DIR / ("p3_timing_%s.json" % mode)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def parent() -> int:
    if not (DEPS / "auroraview").exists():
        print("[FAIL] probe deps 缺失：%s" % DEPS)
        return 2

    runs = {}
    for mode in ("early", "after"):
        print("\n=== running mode=%s ===" % mode)
        proc = subprocess.run(
            [SYS_PY, "-X", "utf8", str(HERE), "--mode", mode],
            capture_output=True,
            text=True,
            timeout=120,
            env={**os.environ, "PYTHONPATH": str(DEPS)},
        )
        print(proc.stdout.strip()[-1500:])
        if proc.returncode != 0:
            print("[stderr]", proc.stderr.strip()[-800:])
        path = OUT_DIR / ("p3_timing_%s.json" % mode)
        if path.exists():
            runs[mode] = json.loads(path.read_text(encoding="utf-8"))
        else:
            runs[mode] = {"mode": mode, "error": "no result file", "rc": proc.returncode}
        time.sleep(0.5)

    summary = {
        "probe": "P3_bind_timing_ab",
        "checkedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "earlyBind": {
            "boundAt": runs.get("early", {}).get("boundAt"),
            "jsToPythonEcho": runs.get("early", {}).get("jsToPythonEcho"),
            "jsReported": runs.get("early", {}).get("jsReported"),
        },
        "afterBind": {
            "boundAt": runs.get("after", {}).get("boundAt"),
            "jsToPythonEcho": runs.get("after", {}).get("jsToPythonEcho"),
            "jsReported": runs.get("after", {}).get("jsReported"),
            "readyHits": runs.get("after", {}).get("readyHits"),
            "loadFinishedSignal": runs.get("after", {}).get("loadFinishedSignal"),
        },
    }
    summary["conclusion"] = (
        "绑定时机是根因：early 失败、after 成功"
        if (not summary["earlyBind"]["jsToPythonEcho"] and summary["afterBind"]["jsToPythonEcho"])
        else "结论与预期不符，需看 notes"
    )
    out = OUT_DIR / "p3_timing_summary.json"
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    if DEPS.exists():
        sys.path.insert(0, str(DEPS))
    if "--mode" in sys.argv:
        idx = sys.argv.index("--mode")
        raise SystemExit(child(sys.argv[idx + 1]))
    raise SystemExit(parent())
