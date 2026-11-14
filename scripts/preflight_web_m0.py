"""M0 预检：不依赖 Qt / pymxs，在 Max 外验证资产服务、握手计数与命令契约。

跑法：
  python -X utf8 scripts/preflight_web_m0.py
"""
from __future__ import annotations

import gzip
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DIST = ROOT / "src" / "tripo_max_ai" / "ui" / "web" / "dist"
BUDGET_GZIP = 300 * 1024

results = []


def check(label: str, passed: bool, detail: str = "") -> None:
    results.append((label, passed, detail))


def http_get(url: str, timeout: float = 3.0):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), b""


def gzip_total(folder: Path) -> int:
    total = 0
    for path in folder.rglob("*"):
        if path.is_file():
            total += len(gzip.compress(path.read_bytes(), 9))
    return total


def main() -> int:
    check("dist/index.html 存在", (DIST / "index.html").is_file(), str(DIST))

    if (DIST / "index.html").is_file():
        size = gzip_total(DIST)
        check(
            "dist gzip 总体积 <= 300KB",
            size <= BUDGET_GZIP,
            "%.1f KB" % (size / 1024),
        )

    from tripo_max_ai.ui.web.asset_server import AssetServer
    from tripo_max_ai.ui.web.commands import CommandRouter

    server = AssetServer(DIST, boot="boot-test")
    base = server.start()
    try:
        status, headers, _ = http_get(base + "/?boot=boot-test")
        check("GET / 返回 200", status == 200, "status=%s" % status)
        check(
            "index 带 CSP 头",
            "Content-Security-Policy" in headers,
            headers.get("Content-Security-Policy", "")[:40],
        )

        status, _, _ = http_get(base + "/ready?boot=boot-test")
        check("正确 boot 的 /ready 返回 204", status == 204, "status=%s" % status)
        check("/ready 计数递增", server.ready_count == 1, "count=%s" % server.ready_count)

        status, _, _ = http_get(base + "/ready?boot=wrong")
        check("错误 boot 的 /ready 被拒", status == 403, "status=%s" % status)
        check(
            "错误 boot 不增加计数",
            server.ready_count == 1,
            "count=%s" % server.ready_count,
        )

        status, _, body = http_get(base + "/__diag?reason=preflight")
        check("诊断页可访问", status == 200 and b"readyHits" in body, "status=%s" % status)

        status, _, _ = http_get(base + "/assets/not-exist.js")
        check("未知静态资源返回 404", status == 404, "status=%s" % status)
    finally:
        server.stop()

    router = CommandRouter()
    ping = router.dispatch("app.ping", {})
    check(
        "app.ping 返回 pong",
        ping.get("ok") and ping["data"]["pong"] is True,
        json.dumps(ping, ensure_ascii=False)[:80],
    )

    caps = router.dispatch("app.capabilities", {})
    actions = (caps.get("data") or {}).get("actions") or []
    check(
        "app.capabilities 列出 action",
        caps.get("ok") and "app.ping" in actions,
        ",".join(actions),
    )
    check(
        "能力表记录 8px 边距契约",
        (caps.get("data") or {}).get("features", {}).get("dockMarginsPx") == 8,
        "",
    )

    bad = router.dispatch("app.nope", {})
    check(
        "未知 action 返回 E_BAD_ACTION",
        (bad.get("error") or {}).get("code") == "E_BAD_ACTION",
        json.dumps(bad.get("error"), ensure_ascii=False),
    )

    bad_payload = router.dispatch("app.ping", ["not-a-dict"])
    check(
        "非对象 payload 返回 E_BAD_PAYLOAD",
        (bad_payload.get("error") or {}).get("code") == "E_BAD_PAYLOAD",
        json.dumps(bad_payload.get("error"), ensure_ascii=False),
    )

    check("回调线程已记录", bool(router.last_thread), router.last_thread)

    failures = [r for r in results if not r[1]]
    for label, passed, detail in results:
        print(("  OK   " if passed else "  FAIL ") + label + ((" -> " + detail) if detail else ""))
    print("\n%d/%d passed" % (len(results) - len(failures), len(results)))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
