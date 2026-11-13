"""Persistent state and watchdog for the hidden Edge Studio session.

Standard library only, so the Max-side UI can import close_browser() on
shutdown without pulling in Qt, websocket-client or any browser dependency.
The state file lives under the plugin data root and contains a PID, never a
credential, cookie, token or subscription URL.

The watchdog runs as a daemon thread inside the external session worker. It
only performs local CDP/process probes and window visibility changes; it never
re-submits a generation or an export.
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import studio_window_manager as windows

STATE_NAME = "studio_session_state.json"
WATCHDOG_INTERVAL = 2.5
RESTART_WINDOW = 300.0
RESTART_LIMIT = 3

_LOCK = threading.RLock()

OFF = "off"
RUNNING_HIDDEN = "running_hidden"
RUNNING_VISIBLE = "running_visible"
PAGE_LOST = "page_lost"
PROCESS_LOST = "process_lost"
PORT_BUSY = "port_busy"
PAGE_NOT_UNIQUE = "page_not_unique"
RESTART_LIMIT_HIT = "restart_limit"

LABELS = {
    OFF: "后台会话未启用",
    RUNNING_HIDDEN: "后台运行中（窗口与任务栏均不显示）",
    RUNNING_VISIBLE: "窗口已显示",
    PAGE_LOST: "页面已丢失，正在恢复",
    PROCESS_LOST: "浏览器已退出，正在按原 profile 恢复（通常免登录）",
    PORT_BUSY: "调试端口被占用",
    PAGE_NOT_UNIQUE: "官网页面不唯一，请只保留一个",
    RESTART_LIMIT_HIT: "浏览器反复退出，请手动重新打开登录窗口",
}


def state_path(data_root):
    return Path(data_root) / STATE_NAME


def read_state(data_root):
    try:
        value = json.loads(state_path(data_root).read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except Exception:
        return {}


def write_state(data_root, state):
    """Single small overwrite; no rename/delete so file guards stay quiet."""
    with _LOCK:
        try:
            path = state_path(data_root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(state, ensure_ascii=True, indent=2), encoding="utf-8")
            return True
        except Exception:
            return False


def update(data_root, **fields):
    with _LOCK:
        state = read_state(data_root)
        state.update(fields)
        write_state(data_root, state)
        return state


def note_start(data_root, pid, port, region, profile, hidden, login_pending,
               keep_on_exit, enabled=True):
    return write_state(data_root, {
        "enabled": bool(enabled), "browser": "edge", "pid": int(pid), "port": int(port),
        "region": region, "profile": str(profile), "startedAt": time.time(),
        "hidden": bool(hidden), "loginPending": bool(login_pending),
        "keepOnExit": bool(keep_on_exit), "restarts": [], "lastState": "",
        "needsRevalidate": False, "shuttingDown": False,
    })


def classify(data_root, region="cn"):
    """Local, read-only probe. Returns one of the state constants above."""
    state = read_state(data_root)
    if not state.get("enabled") or state.get("shuttingDown"):
        return OFF, state
    # The worker's --region defaults to cn; follow the region actually recorded
    # at startup so an international session is not misclassified as page_lost.
    region = state.get("region", region)
    try:
        from .studio_session_bootstrap import probe_cdp, studio_pages, port_is_free
        port = int(state.get("port", 9223))
        probe = probe_cdp(port, timeout=0.7)
        if probe.get("ready"):
            count = len(studio_pages(probe, region))
            if count > 1:
                return PAGE_NOT_UNIQUE, state
            if count == 0:
                return PAGE_LOST, state
            return (RUNNING_HIDDEN if state.get("hidden") else RUNNING_VISIBLE), state
        return (PROCESS_LOST if port_is_free(port) else PORT_BUSY), state
    except Exception:
        return OFF, state


def snapshot(data_root, region="cn", resolved=None):
    code, state = resolved if resolved is not None else classify(data_root, region)
    pid = state.get("pid", 0)
    return {
        "state": code, "label": LABELS.get(code, code), "enabled": bool(state.get("enabled")),
        "browser": "edge", "pid": pid, "port": int(state.get("port", 9223)),
        "region": state.get("region", region), "hidden": bool(state.get("hidden")),
        "loginPending": bool(state.get("loginPending")),
        "keepOnExit": bool(state.get("keepOnExit")),
        "needsRevalidate": bool(state.get("needsRevalidate")),
        "processAlive": windows.process_alive(pid) if pid else False,
        "windowCount": len(windows.list_windows(pid)) if pid else 0,
        "windowManagerSupported": windows.is_supported(),
    }


def _can_restart(state):
    now = time.time()
    recent = [t for t in state.get("restarts", [])
              if isinstance(t, (int, float)) and now - t < RESTART_WINDOW]
    return len(recent) < RESTART_LIMIT, recent


def _recover(data_root, region, emit, code, state):
    allowed, recent = _can_restart(state)
    if not allowed:
        emit(snapshot(data_root, region, (RESTART_LIMIT_HIT, state)))
        return False
    try:
        from .studio_session_bootstrap import open_studio_session, new_studio_page
        port = int(state.get("port", 9223))
        keep = bool(state.get("keepOnExit"))
        if code == PAGE_LOST:
            new_studio_page(port, None, region)
            if state.get("loginPending"):
                windows.show_main(state.get("pid", 0))
                update(data_root, hidden=False)
            else:
                windows.hide_all(state.get("pid", 0))
                update(data_root, hidden=True)
            update(data_root, lastState=code, needsRevalidate=True)
        else:
            pid = state.get("pid", 0)
            for _ in range(6):
                if not windows.process_alive(pid):
                    break
                time.sleep(0.25)
            result = open_studio_session(port, None, None, region, data_root=data_root,
                                         background=True, reveal=False, keep_on_exit=keep)
            if not result.get("ok"):
                return False
            recent.append(time.time())
            update(data_root, restarts=recent, lastState=code, needsRevalidate=True)
        emit(snapshot(data_root, region))
        return True
    except Exception:
        return False


def watchdog_loop(data_root, region, emit, stop_event, interval=WATCHDOG_INTERVAL):
    """Emit only on state changes; recover a lost page/process automatically."""
    last = None
    while not stop_event.wait(interval):
        try:
            resolved = classify(data_root, region)
            code, state = resolved
            if code != last:
                emit(snapshot(data_root, region, resolved))
                last = code
            if code in (PAGE_LOST, PROCESS_LOST):
                _recover(data_root, region, emit, code, state)
        except Exception:
            pass


def _owned(pid):
    """PIDs are reused; never show/hide/close windows of another process."""
    if not pid or type(pid) is not int:
        return False
    if not windows.is_supported():
        return True
    return windows.process_image_name(pid) == "msedge.exe"


def hide_popups(data_root):
    state = read_state(data_root)
    if not state.get("enabled") or not _owned(state.get("pid", 0)):
        return 0
    count = windows.hide_all(state.get("pid", 0))
    update(data_root, hidden=True)
    return count


def reveal(data_root):
    state = read_state(data_root)
    if not state.get("enabled") or not _owned(state.get("pid", 0)):
        return False
    hwnd = windows.show_main(state.get("pid", 0))
    update(data_root, hidden=hwnd is None, loginPending=True)
    return hwnd is not None


def background(data_root):
    state = read_state(data_root)
    if not state.get("enabled") or not _owned(state.get("pid", 0)):
        return False
    windows.hide_all(state.get("pid", 0))
    update(data_root, hidden=True, loginPending=False)
    return True


def close_browser(data_root):
    """Close only the Edge recorded by this plugin; never touch other browsers."""
    with _LOCK:
        state = read_state(data_root)
        pid = state.get("pid", 0)
        closed = False
        if state.get("enabled") and _owned(pid):
            closed = windows.graceful_close(pid)
        state.update({"enabled": False, "shuttingDown": True, "hidden": True,
                      "loginPending": False, "needsRevalidate": False,
                      "lastState": OFF, "pid": 0})
        write_state(data_root, state)
        return {"ok": True, "data": {"closed": closed, "browser": "edge"}}
