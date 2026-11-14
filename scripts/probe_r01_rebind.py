"""R-01 重绑失效复现与修复验证（Max 外，PySide6 + WebView2）。

背景（2026-11-14 真机）：面板刷新后 JS 报 E_BRIDGE_MISSING，但 Python 侧
bind_api 显示 ok。根因：auroraview core 的 bind_api 有 namespace 级幂等
（allow_rebind 默认 False），第二次调用被静默跳过，register_api_methods
没有对刷新后的新文档重新执行。

四个检查点（同一子进程内时序驱动，报告经 /report 回传，不依赖桥）：
- doc1_after_bind1   : 首个文档，绑定后调用（预期 OK，基线）
- doc2_no_rebind     : load_url 重导航后不重绑（预期 ERR，复现真机现象）
- doc2_after_rebindA : 再调 QtWebView.bind_api —— 预期被幂等跳过（ERR）
- doc2_after_rebindB : 直通核心层 bind_api(..., allow_rebind=True)（预期 OK，即修复方案）

用法：
    python probe_r01_rebind.py            # 父进程
    python probe_r01_rebind.py --mode child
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
from urllib.parse import unquote, urlparse

DEPS = Path(os.environ["LOCALAPPDATA"]) / "TripoMaxAI" / "probe_deps"
SYS_PY = r"C:/Users/JDWuX/AppData/Local/Programs/Python/Python312/python.exe"
OUT_DIR = Path(os.environ["LOCALAPPDATA"]) / "TripoMaxAI"
HERE = Path(__file__).resolve()

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<style>
body{font-family:sans-serif;background:#fff;color:#111;padding:12px;font-size:14px}
pre{background:#f1efe8;padding:8px;border-radius:6px;white-space:pre-wrap;font-size:12px}
</style></head><body>
<h1 style="font-size:16px">R-01 rebind probe</h1>
<pre id="out">waiting</pre>
<script>
window.__checks = {};
async function startCheck(tag){
  await new Promise(r => setTimeout(r, 250));
  let res;
  const state = (typeof auroraview === 'undefined')
    ? 'no-auroraview'
    : (!window.auroraview.api ? 'no-api' : (!auroraview.api.invoke ? 'no-invoke' : 'has-invoke'));
  try{
    const e = await auroraview.api.echo({message: tag});
    res = 'OK:' + e + ' state=' + state;
  }catch(err){
    res = 'ERR:' + err + ' state=' + state;
  }
  window.__checks[tag] = res;
  document.getElementById('out').textContent = JSON.stringify(window.__checks, null, 1);
  try{ fetch('/report?tag=' + encodeURIComponent(tag) + '&r=' + encodeURIComponent(res),
             {cache:'no-store'}); }catch(e){}
}
window.startCheck = startCheck;
(async()=>{ try{ fetch('/ready', {cache:'no-store'}); }catch(e){} })();
</script></body></html>
"""


def child() -> int:
    sys.path.insert(0, str(DEPS))
    from qtpy import QtCore, QtWidgets  # noqa: PLC0415
    from auroraview import QtWebView  # noqa: PLC0415

    tmp = Path(tempfile.mkdtemp(prefix="tripomaxai_r01_"))
    (tmp / "index.html").write_text(PAGE, encoding="utf-8")

    reports: dict = {}
    ready = {"hits": 0}

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            path = urlparse(self.path).path
            if path == "/ready":
                ready["hits"] += 1
                self.send_response(204)
                self.end_headers()
                return
            if path == "/report":
                from urllib.parse import parse_qs
                qs = parse_qs(urlparse(self.path).query)
                tag = (qs.get("tag") or [""])[0]
                reports[tag] = unquote((qs.get("r") or [""])[0])
                self.send_response(204)
                self.end_headers()
                return
            super().do_GET()

        def log_message(self, *args):  # 静音
            return

    handler = partial(Handler, directory=str(tmp))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/index.html" % server.server_address[1]

    result: dict = {
        "probe": "R01_rebind",
        "url": url,
        "reports": reports,
        "notes": [],
        "nsState": {},
    }

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    class Api:
        def echo(self, message: str = ""):
            return "pong:" + str(message)

    api = Api()
    udf = tempfile.mkdtemp(prefix="tripomaxai_r01_udf_")
    webview = QtWebView(
        title="R-01 rebind",
        width=520,
        height=400,
        url=url,
        data_directory=udf,
    )

    def core():
        return webview._webview  # QtWebView 包装内的核心 webview

    def check(tag: str) -> None:
        webview.eval_js("window.startCheck && window.startCheck('%s')" % tag)

    steps = {"phase": 0, "reloaded": False}

    def tick():
        hits = ready["hits"]
        phase = steps["phase"]
        if phase == 0 and hits >= 1:
            steps["phase"] = 1
            webview.bind_api(api)  # 首绑：QtWebView 包装
            result["notes"].append("bind#1 (QtWebView.bind_api) at hits=%d" % hits)
            result["nsState"]["afterBind1"] = sorted(
                getattr(core(), "_bound_namespaces", [])
            )
            QtCore.QTimer.singleShot(500, lambda: check("doc1_after_bind1"))
        elif phase == 1 and not steps["reloaded"] and reports.get("doc1_after_bind1"):
            steps["reloaded"] = True
            result["notes"].append("reload (load_url) triggered")
            webview.load_url(url)
            steps["phase"] = 2
        elif phase == 2 and hits >= 2:
            steps["phase"] = 3
            QtCore.QTimer.singleShot(
                600,
                lambda: (
                    check("doc2_no_rebind"),
                    QtCore.QTimer.singleShot(900, step_rebind_a),
                ),
            )
            return  # 后续由 step_rebind_a/b 链驱动
        QtCore.QTimer.singleShot(120, tick)

    def step_rebind_a():
        webview.bind_api(api)  # 预期被幂等跳过
        result["nsState"]["afterRebindA"] = sorted(
            getattr(core(), "_bound_namespaces", [])
        )
        result["notes"].append("bind#2 (QtWebView.bind_api, expect skip)")
        check("doc2_after_rebindA")
        QtCore.QTimer.singleShot(900, step_rebind_b)

    def step_rebind_b():
        core().bind_api(api, "api", allow_rebind=True)  # 修复方案
        result["nsState"]["afterRebindB"] = sorted(
            getattr(core(), "_bound_namespaces", [])
        )
        result["notes"].append("bind#3 (core.bind_api allow_rebind=True)")
        check("doc2_after_rebindB")
        QtCore.QTimer.singleShot(1200, finish)

    def finish():
        result["reports"] = dict(reports)
        result["readyHits"] = ready["hits"]
        app.quit()

    webview.show()
    QtCore.QTimer.singleShot(150, tick)
    QtCore.QTimer.singleShot(15000, finish)
    app.exec()

    out = OUT_DIR / "r01-rebind-probe.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def parent() -> int:
    if not (DEPS / "auroraview").exists():
        print("[FAIL] probe deps 缺失：%s" % DEPS)
        return 2
    proc = subprocess.run(
        [SYS_PY, "-X", "utf8", str(HERE), "--mode", "child"],
        capture_output=True,
        text=True,
        timeout=90,
        env={**os.environ, "PYTHONPATH": str(DEPS)},
    )
    print(proc.stdout.strip()[-2500:])
    if proc.returncode != 0:
        print("[stderr]", proc.stderr.strip()[-1200:])
    path = OUT_DIR / "r01-rebind-probe.json"
    if not path.exists():
        print("[FAIL] 无结果文件")
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    reports = data["reports"]
    verdict = {
        "doc1_after_bind1": reports.get("doc1_after_bind1", "").startswith("OK"),
        "doc2_no_rebind": reports.get("doc2_no_rebind", "").startswith("ERR"),
        "doc2_after_rebindA": reports.get("doc2_after_rebindA", "").startswith("ERR"),
        "doc2_after_rebindB": reports.get("doc2_after_rebindB", "").startswith("OK"),
    }
    expected = {"doc1_after_bind1": True, "doc2_no_rebind": True,
                "doc2_after_rebindA": True, "doc2_after_rebindB": True}
    summary = {
        "probe": "R01_rebind_summary",
        "checkedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "verdict": verdict,
        "conclusion": (
            "复现成立且 allow_rebind=True 直通核心层可修复"
            if verdict == expected
            else "与预期不符，需人工看 reports"
        ),
        "reports": reports,
        "nsState": data.get("nsState", {}),
    }
    (OUT_DIR / "r01-rebind-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if verdict == expected else 2


if __name__ == "__main__":
    if DEPS.exists():
        sys.path.insert(0, str(DEPS))
    if "--mode" in sys.argv:
        raise SystemExit(child())
    raise SystemExit(parent())
