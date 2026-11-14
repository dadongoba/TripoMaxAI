"""M2 数据层通路实测：Max 外直接驱动 WorkerBridge。

证明三件事（不需要打开 3ds Max）：
1. 区域按 CDP 实际页面判定，而不是读 QSettings；
2. Studio 命令经外部解释器里的 ``studio_worker.py --oneshot`` 执行；
3. 返回的是真实资产或可读的业务错误，不是「缺少 websocket-client」。

用法：python -X utf8 scripts/probe_m2_worker_bridge.py
证据：%LOCALAPPDATA%\\TripoMaxAI\\m2-worker-bridge.json
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai.ui.web.studio_link import (  # noqa: E402
    StudioLinkError,
    WorkerBridge,
    detect_region,
    resolve_external_python,
    studio_pages,
)

PORT = 9223
OUT = Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "m2-worker-bridge.json"


def main() -> int:
    report = {
        "probe": "m2-worker-bridge",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "port": PORT,
        "pages": [],
        "region": None,
        "python": "",
        "steps": [],
        "assets": None,
        "error": None,
    }

    def step(name, passed, **extra):
        report["steps"].append({"name": name, "ok": bool(passed), **extra})
        print(("  OK   " if passed else "  FAIL ") + name + (
            (" -> " + json.dumps(extra, ensure_ascii=False)) if extra else ""
        ))

    pages = studio_pages(PORT)
    report["pages"] = pages
    step("CDP 可见 Studio 页面", bool(pages), count=len(pages),
         urls=[p["url"][:80] for p in pages])

    region = detect_region(PORT)
    report["region"] = region
    step("按页面判定区域", bool(region), region=region)

    python = resolve_external_python()
    report["python"] = python
    step("找到外部解释器", bool(python), path=python)

    if not (pages and region and python):
        _write(report)
        return 1

    bridge = WorkerBridge(port=PORT, region="", python=python)
    try:
        reply = bridge.call(
            "assets.list", {"offset": 0, "size": 3, "type": "all", "asset_type": "mine"}
        )
    except StudioLinkError as exc:
        report["error"] = str(exc)
        step("WorkerBridge 调用", False, error=str(exc))
        _write(report)
        return 1

    ok = bool(reply.get("ok"))
    report["assets"] = {
        "ok": ok,
        "error": reply.get("error"),
        "message": reply.get("message"),
        "httpStatus": reply.get("httpStatus"),
        "count": len((reply.get("data") or {}).get("projects") or []),
        "total": (reply.get("data") or {}).get("total"),
    }
    step("WorkerBridge 调用", True, ok=ok, error=reply.get("error"),
         count=report["assets"]["count"])
    step("实际使用区域与探测一致", bridge.last_region == region,
         used=bridge.last_region, detected=region)

    _write(report)
    print("\nM2 worker bridge: %d/%d passed"
          % (sum(1 for s in report["steps"] if s["ok"]), len(report["steps"])))
    return 0 if all(s["ok"] for s in report["steps"]) else 1


def _write(report) -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with io.open(str(OUT), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, ensure_ascii=False, indent=2))
    print("\n证据: %s" % OUT)


if __name__ == "__main__":
    raise SystemExit(main())
