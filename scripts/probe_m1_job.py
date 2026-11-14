"""M1/M2 端到端探针（Max 外，PySide + WebView2，不碰 Studio 会话）。

验证三件事，全部是"真跑"，不是 mock Qt：
1. **job 通道闭环**：JS 调 `api.invoke('assets.list')` → 立即拿 jobId →
   worker 线程干活 → Qt 队列连接回主线程 → eval_js 推 `job.result` → JS 收到。
2. **不阻塞主线程**：假服务故意 sleep 600ms，主线程心跳最大间隔必须远小于它。
3. **前端真的消费了结果**：`capabilitiesAck` + `jobsDone` + `lastJob.state=done`。

假服务注入，因此不需要浏览器会话、不产生任何 Studio 请求与付费动作。

用法：
    python -X utf8 scripts/probe_m1_job.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SYS_PY = r"C:/Users/JDWuX/AppData/Local/Programs/Python/Python312/python.exe"
DEPS = Path(os.environ["LOCALAPPDATA"]) / "TripoMaxAI" / "probe_deps"
OUT_DIR = Path(os.environ["LOCALAPPDATA"]) / "TripoMaxAI"
HERE = Path(__file__).resolve()
SERVICE_DELAY_SEC = 0.6
HEARTBEAT_MS = 50


def child() -> int:
    status_file = Path(tempfile.mkdtemp(prefix="tripomaxai_m1_")) / "status.json"
    os.environ["TRIPOMAX_STATUS_FILE"] = str(status_file)

    sys.path.insert(0, str(ROOT / "src"))
    sys.path.insert(0, str(DEPS))

    from qtpy import QtCore, QtWidgets  # noqa: PLC0415
    from tripo_max_ai.ui.web.commands import CommandRouter  # noqa: PLC0415
    from tripo_max_ai.ui.web.panel_web import WebPanel  # noqa: PLC0415

    class SlowFakeService:
        """0.6 秒的阻塞调用：用来证明它没跑在 Qt 主线程上。"""

        def __init__(self):
            self.calls = 0
            self.thread_name = ""

        def list_assets(self, offset, size, asset_type, asset_filter):
            import threading  # noqa: PLC0415

            self.calls += 1
            self.thread_name = threading.current_thread().name
            time.sleep(SERVICE_DELAY_SEC)
            return {
                "items": [
                    {
                        "projectId": "probe0001aaaa",
                        "shortId": "probe000",
                        "name": "探针资产甲",
                        "isOwner": True,
                        "status": "success",
                        "type": "model",
                        "rigType": "biped",
                        "flags": {"rigged": True, "segmented": False, "textured": True, "smartMesh": False},
                    },
                    {
                        "projectId": "probe0002bbbb",
                        "shortId": "probe000",
                        "name": "探针资产乙",
                        "isOwner": True,
                        "status": "success",
                        "type": "model",
                        "rigType": "",
                        "flags": {"rigged": False, "segmented": False, "textured": False, "smartMesh": True},
                    },
                ],
                "offset": offset,
                "size": size,
                "total": 2,
                "hasMore": False,
                "maxAssets": 100,
                "source": "probe",
                "readOnly": True,
            }

    service = SlowFakeService()
    router = CommandRouter(service=service, region="cn")

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    win = QtWidgets.QMainWindow()
    win.setWindowTitle("M1 job probe")
    win.resize(560, 780)
    panel = WebPanel(win, router=router)
    win.addDockWidget(QtCore.Qt.RightDockWidgetArea, panel)
    win.show()

    heartbeat = {"last": time.monotonic(), "maxGapMs": 0.0, "ticks": 0}

    def beat():
        now = time.monotonic()
        gap = (now - heartbeat["last"]) * 1000.0
        heartbeat["maxGapMs"] = max(heartbeat["maxGapMs"], gap)
        heartbeat["last"] = now
        heartbeat["ticks"] += 1

    timer = QtCore.QTimer()
    timer.setInterval(HEARTBEAT_MS)
    timer.timeout.connect(beat)
    timer.start()

    state = {"done": False, "status": {}}

    def read_status():
        try:
            return json.loads(status_file.read_text(encoding="utf-8"))
        except BaseException:
            return {}

    def poll():
        status = read_status()
        state["status"] = status
        stages = status.get("stages") or {}
        jobs_done = int(status.get("jobsDone") or 0)
        if jobs_done >= 1 and (stages.get("event_pushed") or {}).get("name") in (
            "job.result",
            "job.error",
        ):
            finish()
            return
        if time.monotonic() - started > 30:
            finish()

    def finish():
        state["done"] = True
        state["status"] = read_status()
        state["serviceCalls"] = service.calls
        state["serviceThread"] = service.thread_name
        state["maxTimerGapMs"] = round(heartbeat["maxGapMs"], 1)
        state["timerTicks"] = heartbeat["ticks"]
        timer.stop()
        try:
            panel.dispose()
        except BaseException:
            pass
        win.close()
        app.quit()

    started = time.monotonic()
    poller = QtCore.QTimer()
    poller.setInterval(120)
    poller.timeout.connect(poll)
    poller.start()

    app.exec()

    result = {
        "probe": "M1_job_channel",
        "checkedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "serviceDelaySec": SERVICE_DELAY_SEC,
        "serviceCalls": state.get("serviceCalls"),
        "serviceThread": state.get("serviceThread"),
        "maxTimerGapMs": state.get("maxTimerGapMs"),
        "timerTicks": state.get("timerTicks"),
        "statusFile": str(status_file),
        "status": state.get("status"),
    }
    out = OUT_DIR / "m1-job-probe.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2)[:3000])
    return 0


def main() -> int:
    if not (DEPS / "auroraview").exists():
        print("[FAIL] probe deps 缺失：%s" % DEPS)
        return 2
    env = {**os.environ, "PYTHONPATH": str(DEPS) + os.pathsep + str(ROOT / "src")}
    proc = subprocess.run(
        [SYS_PY, "-X", "utf8", str(HERE), "--child"],
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    print(proc.stdout.strip()[-2500:])
    if proc.returncode != 0:
        print("[stderr]", proc.stderr.strip()[-1500:])
    path = OUT_DIR / "m1-job-probe.json"
    if not path.exists():
        print("[FAIL] 无结果文件")
        return 1
    data = json.loads(path.read_text(encoding="utf-8"))
    status = data.get("status") or {}
    stages = status.get("stages") or {}
    last_job = status.get("lastJob") or {}

    checks = {
        "桥与页面就绪": bool(status.get("capabilitiesAck")),
        "job 由后台线程执行": str(data.get("serviceThread") or "") != "MainThread",
        "job.result 已推给前端": stages.get("event_pushed", {}).get("name") == "job.result",
        "job 状态为 done": last_job.get("state") == "done",
        "action 记录正确": last_job.get("action") == "assets.list",
        "主线程未被阻塞": (data.get("maxTimerGapMs") or 9999)
        < (SERVICE_DELAY_SEC * 1000 * 0.5),
        "无异常": not (status.get("errors") or []),
    }
    passed = sum(1 for v in checks.values() if v)
    summary = {
        "probe": "M1_job_channel_summary",
        "checkedAt": data.get("checkedAt"),
        "result": "pass" if passed == len(checks) else "fail",
        "score": "%d/%d" % (passed, len(checks)),
        "checks": checks,
        "evidence": {
            "serviceCalls": data.get("serviceCalls"),
            "serviceThread": data.get("serviceThread"),
            "maxTimerGapMs": data.get("maxTimerGapMs"),
            "timerTicks": data.get("timerTicks"),
            "lastJob": last_job,
            "jobsDone": status.get("jobsDone"),
        },
    }
    (OUT_DIR / "m1-job-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("\n=== SUMMARY ===")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if passed == len(checks) else 2


if __name__ == "__main__":
    if "--child" in sys.argv:
        raise SystemExit(child())
    raise SystemExit(main())
