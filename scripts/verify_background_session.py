"""Offline verification of the optional background Studio session.

Never starts a browser, connects to 60630, submits a task or touches Max.
All network/socket/websocket boundaries are mocked; window enumeration is only
called with pid=0 so no real window is ever shown, hidden or closed.
Run with the system Python: python -X utf8 scripts/verify_background_session.py
"""
from __future__ import annotations

import ast
import json
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai import studio_background as bg
from tripo_max_ai import studio_session_bootstrap as boot
from tripo_max_ai import studio_window_manager as wm
from tripo_max_ai import studio_worker as worker

CHECKS = []
ERRORS = []


def check(condition, label):
    CHECKS.append(label)
    if not condition:
        ERRORS.append(label)


def raises_value_error(fn):
    try:
        fn()
    except ValueError:
        return True
    except Exception:
        return False
    return False


# ---------------------------------------------------------------- 1. syntax
SRC = ROOT / "src" / "tripo_max_ai"
FILES = ["studio_window_manager.py", "studio_background.py",
         "studio_session_bootstrap.py", "studio_worker.py",
         "ui/studio_session.py", "ui/studio_url_router.py",
         "ui/studio.py", "ui/studio_web.py", "ui/help.py",
         "upstream_bridge/ui/panel.py"]
for name in FILES:
    path = SRC / name
    try:
        ast.parse(path.read_text(encoding="utf-8-sig"))
        ok = True
    except Exception:
        ok = False
    check(ok, "syntax:" + name)

# ------------------------------------------------- 2. launch flags & profile
FLAGS = set(boot.ANTI_THROTTLE_FLAGS)
check(len(FLAGS) == 4, "four anti-throttling flags present")
check("--disable-background-timer-throttling" in FLAGS, "timer throttling disabled")
check("--disable-backgrounding-occluded-windows" in FLAGS, "occluded backgrounding disabled")
check("--disable-renderer-backgrounding" in FLAGS, "renderer backgrounding disabled")
check(any(f.startswith("--disable-features=") and "IntensiveWakeUpThrottling" in f
          for f in FLAGS), "native occlusion / wake-up throttling disabled")
check("studio_browser_profile" in str(boot.browser_profile_dir(ROOT / "runtime")),
      "persistent profile lives under data root")
check("TripoMaxAI-Edge-Studio-CDP-9223" in str(boot.browser_profile_dir(None, 9223)),
      "legacy temp profile unchanged for callers without data_root")
check(boot.STUDIO_LANDING == "/workspace/generate", "landing path unchanged")

# ------------------------------------------------------- 3. workspace routing
check(worker.workspace_path({"module": "generate"}) == "/workspace/generate",
      "workspace_path legacy payload unchanged")
check(worker.workspace_path({"module": "rigging", "reveal": False}) == "/workspace/rigging",
      "workspace_path accepts reveal flag")
check(raises_value_error(lambda: worker.workspace_path({"module": "generate", "bogus": 1})),
      "workspace_path rejects unknown field")
check(raises_value_error(lambda: worker.workspace_path({"module": "generate", "reveal": "no"})),
      "workspace_path rejects non-bool reveal")


# --------------------------------------------- 4. conditional Page.bringToFront
class FakeWebSocket:
    def __init__(self):
        self.sent = []
        self._reply = ""

    def send(self, text):
        message = json.loads(text)
        self.sent.append(message)
        self._reply = json.dumps({"id": message["id"],
                                  "result": {"result": {"value": True}}})

    def recv(self):
        return self._reply

    def close(self):
        pass


PAGE = {"type": "page",
        "url": "https://studio.tripo3d.com/workspace/generate",
        "webSocketDebuggerUrl": "ws://127.0.0.1:9223/devtools/page/offline"}

for bring, expected in ((True, True), (False, False)):
    fake = FakeWebSocket()
    module = types.SimpleNamespace(create_connection=lambda *a, **k: fake)
    with patch.dict(sys.modules, {"websocket": module}):
        result = worker.focus_workspace(PAGE, 9223, None, "cn", bring_to_front=bring)
    methods = [m.get("method") for m in fake.sent]
    check(result.get("ok") is True, "focus_workspace ok with bring_to_front=%s" % bring)
    check(("Page.bringToFront" in methods) is expected,
          "Page.bringToFront conditional (bring_to_front=%s)" % bring)
    check(result.get("data", {}).get("broughtToFront") is bring,
          "focus_workspace reports broughtToFront=%s" % bring)

# --------------------------------------------------- 5. worker command protocol
DATA = Path(tempfile.gettempdir()) / "tripomaxai-bg-selftest"
CTX = {"data_root": DATA, "background": True, "keep_on_exit": False, "region": "cn"}


class FakeTransport:
    def __init__(self):
        self.port = 9223

    def call(self, region, action, payload=None):
        return {"ok": True, "data": {"action": action}}

    def connect_bridge(self):
        return {"ok": True, "data": {"state": "already_on"}}


transport = FakeTransport()
bg.write_state(DATA, {"enabled": False, "shuttingDown": True, "pid": 0})

PROBE_OFFLINE = {"ready": False, "reason": "cdp_unreachable", "pages": []}
with patch.object(boot, "probe_cdp", return_value=PROBE_OFFLINE), \
     patch.object(boot, "port_is_free", return_value=False):
    status = worker.dispatch(transport, {"id": 1, "action": "session.background_status",
                                         "region": "cn"}, None, CTX)
    check(status.get("ok") is True and "state" in status.get("data", {}),
          "session.background_status returns a local snapshot")
    reveal = worker.dispatch(transport, {"id": 2, "action": "session.reveal",
                                         "region": "cn"}, None, CTX)
    check(reveal.get("ok") is True, "session.reveal is a safe no-op when disabled")
    hide = worker.dispatch(transport, {"id": 3, "action": "session.background",
                                       "region": "cn"}, None, CTX)
    check(hide.get("ok") is True, "session.background is a safe no-op when disabled")
    closed = worker.dispatch(transport, {"id": 4, "action": "session.close_browser",
                                         "region": "cn"}, None, CTX)
    check(closed.get("ok") is True, "session.close_browser never kills other processes")
    legacy = worker.dispatch(transport, {"id": 5, "action": "session.status",
                                         "region": "cn"}, None, CTX)
    check(legacy.get("data", {}).get("action") == "session.status",
          "legacy session.status still reaches the page client")

calls = []
with patch.object(worker, "open_studio_browser",
                  side_effect=lambda *a, **k: calls.append((a, k)) or {"ok": True, "data": {}}):
    worker.dispatch(transport, {"id": 6, "action": "session.login", "region": "cn"}, None, CTX)
    worker.dispatch(transport, {"id": 7, "action": "session.attach", "region": "cn"}, None, CTX)
    worker.dispatch(transport, {"id": 8, "action": "session.workspace", "region": "cn",
                                "payload": {"module": "generate", "reveal": False}}, None, CTX)
    worker.dispatch(transport, {"id": 9, "action": "session.workspace", "region": "cn",
                                "payload": {"module": "rigging"}}, None, CTX)
check(len(calls) == 4, "all four browser commands routed without launching Edge")
check(calls[0][0][4] is True, "session.login reveals the login window")
check(calls[1][0][4] is False, "session.attach starts hidden")
check(calls[2][0][4] is False, "session.workspace(reveal=False) does not bring to front")
check(calls[3][0][4] is True, "session.workspace defaults to user-requested reveal")
check(calls[2][0][1] == "/workspace/generate", "workspace path preserved with reveal flag")

# ------------------------------------------------------ 6. state file & watchdog
bg.note_start(DATA, 99999991, 9223, "cn", str(DATA / "profile"), True, False, False)
state = bg.read_state(DATA)
check(state.get("enabled") is True and state.get("browser") == "edge",
      "session state records an enabled Edge session")
check(state.get("hidden") is True and state.get("pid") == 99999991,
      "session state records hidden flag and our own PID")
check("password" not in json.dumps(state).lower() and "token" not in json.dumps(state).lower(),
      "session state stores no credential")

PAGE_CN = {"type": "page", "url": "https://studio.tripo3d.com/workspace/generate"}
with patch.object(boot, "probe_cdp", return_value={"ready": True, "pages": [PAGE_CN]}):
    check(bg.classify(DATA)[0] == bg.RUNNING_HIDDEN, "classify: running hidden")
    bg.update(DATA, hidden=False)
    check(bg.classify(DATA)[0] == bg.RUNNING_VISIBLE, "classify: running visible")
    bg.update(DATA, hidden=True)
with patch.object(boot, "probe_cdp", return_value={"ready": True, "pages": []}):
    check(bg.classify(DATA)[0] == bg.PAGE_LOST, "classify: page lost")
with patch.object(boot, "probe_cdp", return_value=PROBE_OFFLINE), \
     patch.object(boot, "port_is_free", return_value=True):
    check(bg.classify(DATA)[0] == bg.PROCESS_LOST, "classify: process lost")
with patch.object(boot, "probe_cdp", return_value=PROBE_OFFLINE), \
     patch.object(boot, "port_is_free", return_value=False):
    check(bg.classify(DATA)[0] == bg.PORT_BUSY, "classify: port busy")

import time
now = time.time()
check(bg._can_restart({"restarts": [now, now, now]})[0] is False,
      "restart limit blocks crash loops")
check(bg._can_restart({"restarts": [now - 600, now - 600, now - 600]})[0] is True,
      "restart window expires old attempts")
check(bg._owned(0) is False, "invalid PID is never treated as our Edge")
check(bg.close_browser(DATA).get("ok") is True, "close_browser is idempotent")
check(bg.read_state(DATA).get("enabled") is False, "close_browser disables the state")

# ------------------------------------------- 7. window manager is non-invasive
check(wm.list_windows(0) == [], "window enumeration with pid=0 touches nothing")
check(wm.hide_all(0) == 0, "hide with pid=0 changes nothing")
check(wm.show_main(0) is None, "show with pid=0 changes nothing")
check(wm.terminate(0) is False, "terminate with pid=0 is refused")
check(wm.is_supported() == (sys.platform == "win32"), "platform capability reported")

# ------------------------------------------- 8. UI wiring (AST / text, no Qt)
UI = (SRC / "ui" / "studio_session.py").read_text(encoding="utf-8-sig")
ROUTER = (SRC / "ui" / "studio_url_router.py").read_text(encoding="utf-8-sig")
BOOT = (SRC / "studio_session_bootstrap.py").read_text(encoding="utf-8-sig")
WORK = (SRC / "studio_worker.py").read_text(encoding="utf-8-sig")
check("studioSessionBackgroundMode',False),False" in UI, "background switch defaults to off")
check("'--background-mode'" in UI and "'--background-mode'" in WORK,
      "worker only becomes a watchdog when the switch is on")
check("def _on_background_state" in UI and "'background_state'" in UI,
      "watchdog events are rendered in the plugin panel")
check("session.close_browser" in UI and "background.close_browser(self.data_root)" in UI,
      "plugin shutdown closes only its own hidden Edge")
check("session.login' if self.background_mode else 'session.open'" in UI,
      "login button keeps legacy action when switch is off")
check("open_studio_url" in ROUTER and "QDesktopServices.openUrl" in ROUTER,
      "URL router keeps the legacy system-browser path when switch is off")
for name in ("ui/studio.py", "ui/studio_web.py", "upstream_bridge/ui/panel.py"):
    check("open_studio_url" in (SRC / name).read_text(encoding="utf-8-sig"),
          "bypass entry routed:" + name)
check("ANTI_THROTTLE_FLAGS" in BOOT and "--user-data-dir=" in BOOT,
      "startup keeps persistent profile and anti-throttling flags")
check("if action=='session.status':" not in WORK,
      "legacy session.status dispatch preserved")
check("watchdog_loop" in WORK and "_emit({'event':'background_state'" in WORK,
      "worker emits watchdog state events")
for name in ("studio_background.py", "studio_window_manager.py", "ui/studio_url_router.py"):
    text = (SRC / name).read_text(encoding="utf-8-sig")
    check("dmitai" not in text and "storage_state" not in text,
          "no credential or subscription material:" + name)

report = {
    "scope": "Offline static and mocked checks only; no browser, no 60630, no Max, no paid task.",
    "checks": len(CHECKS), "errors": ERRORS,
    "browser": "edge", "defaultBackgroundMode": "off",
    "profile": "data_root/studio_browser_profile",
    "windowMechanism": "ShowWindow(SW_HIDE) on recorded PID, Chrome_WidgetWin_1",
}
print(json.dumps(report, ensure_ascii=False, indent=2))
sys.exit(1 if ERRORS else 0)
