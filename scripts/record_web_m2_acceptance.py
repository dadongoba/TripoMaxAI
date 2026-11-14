"""把真机运行产生的 web-panel-status.json 固化为 M2 验收证据。

M2 的验收对象是「首条真实只读链路」：Max 内面板 → job 通道 → 外部解释器 →
Studio 会话 → 资产列表。因此断言集中在「job 真的成功、真的没占主线程、真的没有错误」，
而不是「页面能打开」——后者 M0 已经证明过。

用法：
    python scripts/record_web_m2_acceptance.py
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS = Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "web-panel-status.json"
OUT = ROOT / "verification" / "web-m2-real-max.json"


def _seconds_between(start: str, end: str) -> float:
    """容忍 ISO 串带时区；解析失败返回 -1（不因此判失败）。"""
    try:
        a = datetime.fromisoformat(start)
        b = datetime.fromisoformat(end)
        return round((b - a).total_seconds(), 2)
    except BaseException:
        return -1.0


def main() -> int:
    if not STATUS.exists():
        print(f"[FAIL] 找不到状态文件：{STATUS}")
        return 1

    raw = json.loads(STATUS.read_text(encoding="utf-8"))
    stages = raw.get("stages", {})
    errors = raw.get("errors") or []
    job_errors = raw.get("recentJobErrors") or []
    last_job = raw.get("lastJob") or {}
    jobs_done = int(raw.get("jobsDone", 0))
    job_thread = str(last_job.get("thread", ""))
    callback_thread = str(raw.get("callbackThread", ""))
    elapsed = _seconds_between(
        str(last_job.get("queuedAt", "")), str(last_job.get("finishedAt", ""))
    )

    checks = [
        {
            "id": "asset_job_done",
            "desc": "assets.list 经 job 通道成功完成",
            "pass": last_job.get("state") == "done"
            and last_job.get("action") == "assets.list",
            "detail": f"state={last_job.get('state')} action={last_job.get('action')}",
        },
        {
            "id": "job_off_main_thread",
            "desc": "数据层跑在 TripoMaxAIJob 线程，不占 Qt 主线程",
            "pass": job_thread.startswith("TripoMaxAIJob"),
            "detail": job_thread or "<未记录>",
        },
        {
            "id": "callback_on_main_thread",
            "desc": "JS → Python 回调仍落在 Qt 主线程（可安全调 Max）",
            "pass": callback_thread.startswith("MainThread"),
            "detail": callback_thread or "<未记录>",
        },
        {
            "id": "multiple_calls",
            "desc": "用户实际翻页/切筛选多次（>=2 次 job）",
            "pass": jobs_done >= 2,
            "detail": f"jobsDone={jobs_done}",
        },
        {
            "id": "latency",
            "desc": "单次资产往返 < 5s（含外部解释器冷启动）",
            "pass": 0 <= elapsed < 5.0,
            "detail": f"{elapsed}s",
        },
        {
            "id": "no_job_errors",
            "desc": "最近 5 条 job 失败记录为空",
            "pass": not job_errors,
            "detail": json.dumps(job_errors, ensure_ascii=False),
        },
        {
            "id": "no_errors",
            "desc": "整条链路无异常记录",
            "pass": not errors,
            "detail": json.dumps(errors, ensure_ascii=False),
        },
        {
            "id": "event_channel",
            "desc": "事件通道送达（lastEvent 为 job.result）",
            "pass": raw.get("lastEvent") == "job.result",
            "detail": str(raw.get("lastEvent", "")),
        },
        {
            "id": "capabilities_ack",
            "desc": "握手后的 app.capabilities 成功返回",
            "pass": bool(raw.get("capabilitiesAck")),
            "detail": f"bindCount={raw.get('bindCount')} readyHits={raw.get('readyHits')}",
        },
        {
            "id": "stages_ok",
            "desc": "asset_server / webview / bind_api / host_ready 全部 ok",
            "pass": all(
                bool(stages.get(name, {}).get("ok"))
                for name in ("asset_server", "webview", "bind_api", "host_ready_sent")
            ),
            "detail": ",".join(sorted(stages)),
        },
    ]

    passed = sum(1 for c in checks if c["pass"])
    total = len(checks)

    payload = {
        "probe": "web_m2_real_max",
        "label": "M2 首条只读链路真机验收（assets.list，零付费）",
        "recorded": datetime.now().astimezone().isoformat(timespec="seconds"),
        "result": "pass" if passed == total else "fail",
        "score": f"{passed}/{total}",
        "env": {
            "host": "3ds Max 2024",
            "pythonInMax": "3.10 (PySide2 only)",
            "dataLayer": "external python 3.12 -> studio_worker.py --oneshot -> CDP 9223",
            "frontend": "Vue 3 + TS + Naive UI",
        },
        "checks": checks,
        "job": last_job,
        "rawStatus": raw,
        "pendingManual": [],
    }

    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[{'PASS' if passed == total else 'FAIL'}] {passed}/{total} -> {OUT}")
    for c in checks:
        print(f"  {'OK ' if c['pass'] else 'NG '} {c['id']}: {c['detail']}")
    return 0 if passed == total else 2


if __name__ == "__main__":
    raise SystemExit(main())
