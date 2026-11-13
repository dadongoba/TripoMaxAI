# -*- coding: utf-8 -*-
"""P1 探针子进程：auroraview 独立窗口加载本地 HTML。

由 probe_p1_auroraview.py 以子进程方式启动，独立运行避免阻塞父进程的窗口轮询。
"""
import http.server
import sys
import tempfile
import threading
from functools import partial
from pathlib import Path

def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tripomaxai_p1_"))
    html = tmp / "probe.html"
    # 最小渲染复现用例：一张内嵌 PNG 图片 + 文本，针对 studioRenderingIssue 的图片渲染问题
    png_b64 = (
        "iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAIAAAACUFjqAAAAEElEQVR4nGP8z8DAwMDAxIAE"
        "AF5vBQP3cc6kAAAAAElFTkSuQmCC"
    )
    html.write_text(
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<style>body{font-family:sans-serif;background:#fff;color:#111;"
        "padding:16px;font-size:18px}</style></head>"
        "<body><h1>P1 probe</h1>"
        f"<img src='data:image/png;base64,{png_b64}' width='40' height='40'>"
        "<p id='ok'>webview alive</p></body></html>",
        encoding="utf-8",
    )
    # wry 0.54.4 拒绝 file:// URI（InvalidUri panic），改走本地回环 HTTP
    handler = partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    from auroraview import run_standalone

    run_standalone(
        title="TripoMaxAI P1 Probe",
        url=f"http://127.0.0.1:{port}/probe.html",
        width=800,
        height=600,
    )
    server.shutdown()
    return 0

if __name__ == "__main__":
    sys.exit(main())
