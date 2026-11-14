"""本地静态资源服务 + /ready 握手计数。

为什么必须走 HTTP 而不是 file://：wry 0.54.4 对 file:// URI 直接 panic（P1 实测）。
端口由系统分配（bind 127.0.0.1:0），避免与 60630 / 9223 冲突。
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import parse_qs, urlparse

CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; "
    "font-src 'self' data:; "
    "connect-src 'self' http://127.0.0.1:*; "
    "object-src 'none'; "
    "base-uri 'none'"
)

_MISSING_HTML = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>TripoMaxAI · 前端未构建</title>
<style>body{font-family:"Microsoft YaHei UI","Microsoft YaHei",sans-serif;
background:#f7f8fa;color:#1f2329;padding:20px;font-size:13px;line-height:1.7}
code{background:#eef1f5;padding:2px 5px;border-radius:3px}
.box{background:#fff;border-radius:6px;padding:14px 16px;border:1px solid #e5e8ee}</style>
</head><body><div class="box"><h3 style="margin-top:0">前端产物缺失</h3>
<p>没有找到 <code>%s</code>。</p>
<p>在仓库根目录执行：</p>
<p><code>cd web &amp;&amp; npm install &amp;&amp; npm run build</code></p>
<p>构建产物会写到 <code>src/tripo_max_ai/ui/web/dist</code>，然后重开面板。</p>
</div></body></html>"""

_DIAG_HTML = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>TripoMaxAI · 宿主诊断</title>
<style>body{font-family:"Microsoft YaHei UI","Microsoft YaHei",sans-serif;
background:#f7f8fa;color:#1f2329;padding:20px;font-size:13px;line-height:1.7}
pre{background:#fff;border:1px solid #e5e8ee;border-radius:6px;padding:12px;
white-space:pre-wrap;word-break:break-all}</style></head>
<body><h3>宿主未就绪</h3><p>%s</p><pre>%s</pre></body></html>"""


class _State:
    def __init__(self, boot: str, dist: Path) -> None:
        self.boot = boot or ""
        self.dist = dist
        self.ready_count = 0
        self.ack_count = 0
        self.rejected_boot = 0
        self.started_at = datetime.now(timezone.utc).astimezone()
        self.last_boot_seen = ""


class _Handler(SimpleHTTPRequestHandler):
    server_version = "TripoMaxAIAssets/0.1"
    protocol_version = "HTTP/1.1"

    def __init__(self, *args, state: _State, **kwargs) -> None:
        self._state = state
        super().__init__(*args, **kwargs)

    # 不往 MaxScript Listener 刷请求日志
    def log_message(self, *args) -> None:  # noqa: A003
        return

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if urlparse(self.path).path in ("/", "/index.html"):
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/ready":
            self._handle_ready(parsed.query)
            return
        if parsed.path == "/ready-ack":
            self._state.ack_count += 1
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if parsed.path == "/__diag":
            self._serve_diag(parsed.query)
            return
        if parsed.path in ("/", "/index.html") and not self._index_exists():
            self._send_html(_MISSING_HTML % str(self._state.dist / "index.html"), 503)
            return
        super().do_GET()

    # ---- helpers --------------------------------------------------

    def _index_exists(self) -> bool:
        return (self._state.dist / "index.html").is_file()

    def _handle_ready(self, query: str) -> None:
        boot = (parse_qs(query).get("boot") or [""])[0]
        self._state.last_boot_seen = boot
        if self._state.boot and boot != self._state.boot:
            self._state.rejected_boot += 1
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self._state.ready_count += 1
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _serve_diag(self, query: str) -> None:
        reason = (parse_qs(query).get("reason") or ["unknown"])[0]
        snapshot = {
            "reason": reason,
            "boot": self._state.boot,
            "lastBootSeen": self._state.last_boot_seen,
            "readyHits": self._state.ready_count,
            "readyAcks": self._state.ack_count,
            "dist": str(self._state.dist),
            "distIndexExists": self._index_exists(),
            "serverStartedAt": self._state.started_at.isoformat(timespec="seconds"),
        }
        html = _DIAG_HTML % (
            "页面没有在 8 秒内回报 /ready，通常意味着前端产物缺失或脚本报错。",
            json.dumps(snapshot, ensure_ascii=False, indent=2),
        )
        self._send_html(html, 200)

    def _send_html(self, html: str, status: int) -> None:
        body = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class AssetServer:
    def __init__(self, dist_dir: Path, boot: str = "") -> None:
        self.dist_dir = Path(dist_dir)
        self.state = _State(boot, self.dist_dir)
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def ready_count(self) -> int:
        return self.state.ready_count

    @property
    def ack_count(self) -> int:
        return self.state.ack_count

    @property
    def port(self) -> Optional[int]:
        if self._server is None:
            return None
        return int(self._server.server_address[1])

    @property
    def url(self) -> str:
        return "http://127.0.0.1:%d" % (self.port or 0)

    def start(self) -> str:
        if self._server is not None:
            return self.url
        handler = partial(_Handler, directory=str(self.dist_dir), state=self.state)
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="TripoMaxAIAssetServer",
            daemon=True,
        )
        self._thread.start()
        return self.url

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server, self._thread = None, None
        if server is not None:
            try:
                server.shutdown()
            except BaseException:
                pass
            try:
                server.server_close()
            except BaseException:
                pass
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)
