"""把真机运行产生的 web-panel-status.json 固化为 M0 验收证据。

用法：
    python scripts/record_web_m0_acceptance.py
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS = Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "web-panel-status.json"
OUT = ROOT / "verification" / "web-m0-real-max.json"


def main() -> int:
    if not STATUS.exists():
        print(f"[FAIL] 找不到状态文件：{STATUS}")
        return 1

    raw = json.loads(STATUS.read_text(encoding="utf-8"))
    stages = raw.get("stages", {})
    errors = raw.get("errors") or []
    actions = raw.get("actions") or []

    def stage_ok(name: str) -> bool:
        return bool(stages.get(name, {}).get("ok"))

    checks = [
        {
            "id": "asset_server",
            "desc": "本机静态服务可访问，dist 存在",
            "pass": stage_ok("asset_server") and bool(raw.get("distExists")),
            "detail": raw.get("assetUrl", ""),
        },
        {
            "id": "webview",
            "desc": "WebView2 在 Max 内创建并加载页面",
            "pass": stage_ok("webview"),
            "detail": stages.get("webview", {}).get("udf", ""),
        },
        {
            "id": "handshake",
            "desc": "/ready 握手命中且 bind_api 成功一次",
            "pass": stage_ok("bind_api") and int(raw.get("readyHits", 0)) >= 1
            and int(raw.get("bindCount", 0)) >= 1,
            "detail": f"readyHits={raw.get('readyHits')} bindCount={raw.get('bindCount')}",
        },
        {
            "id": "host_ready",
            "desc": "Python → JS 单向推送 hostReady 送达",
            "pass": bool(raw.get("hostReadySent")),
            "detail": "eval_js 推送",
        },
        {
            "id": "capabilities_ack",
            "desc": "JS → Python 首次调用 app.capabilities 成功返回",
            "pass": bool(raw.get("capabilitiesAck")),
            "detail": f"thread={raw.get('callbackThread', '')}",
        },
        {
            "id": "callback_thread",
            "desc": "API 回调落在 Qt 主线程（可安全调用 Max）",
            "pass": str(raw.get("callbackThread", "")).startswith("MainThread"),
            "detail": raw.get("callbackThread", ""),
        },
        {
            "id": "ping_roundtrip",
            "desc": "用户点击 Ping 宿主，往返成功",
            "pass": "app.ping" in actions,
            "detail": f"lastAction={raw.get('lastAction', '')} actions={actions}",
        },
        {
            "id": "no_errors",
            "desc": "整条链路无异常记录",
            "pass": not errors,
            "detail": f"errors={errors}",
        },
    ]

    passed = sum(1 for c in checks if c["pass"])
    total = len(checks)

    payload = {
        "probe": "web_m0_real_max",
        "label": "M0 骨架真机验收（Max 2024 + WebView2 停靠）",
        "recorded": datetime.now().astimezone().isoformat(timespec="seconds"),
        "result": "pass" if passed == total else "fail",
        "score": f"{passed}/{total}",
        "env": {
            "host": "3ds Max 2024",
            "engine": "WebView2 (wry via auroraview.QtWebView)",
            "frontend": "Vue 3 + TS + Naive UI",
        },
        "checks": checks,
        "rawStatus": raw,
        "pendingManual": [
            "8px 边距拖拽手感（需人工确认，代码侧已按 B 方案 setContentsMargins(8,8,8,8)）",
            "中文渲染（面板标题/文案是否正常）",
            "页面刷新后重绑（F5 / 右键刷新后 Ping 是否仍可用）",
        ],
    }

    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[{'PASS' if passed == total else 'FAIL'}] {passed}/{total} -> {OUT}")
    for c in checks:
        print(f"  {'OK ' if c['pass'] else 'NG '} {c['id']}: {c['detail']}")
    return 0 if passed == total else 2


if __name__ == "__main__":
    raise SystemExit(main())
