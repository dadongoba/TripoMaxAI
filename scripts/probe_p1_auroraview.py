# -*- coding: utf-8 -*-
"""P1 探针父进程：验证 auroraview 独立窗口能起、WebView2 内核能初始化。

只读探针，不改任何产品代码。判定依据：
1. 子进程存活；
2. 可见顶层窗口 "TripoMaxAI P1 Probe" 存在；
3. 出现由该子进程派生的 msedgewebview2.exe 进程（WebView2 运行时真正初始化的铁证）。
渲染正确性（图片是否真的画出来）本探针无法自动判定，留待目视确认。
"""
import ctypes
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# auroraview 装在系统 Python 3.12；WorkBuddy 内置 3.13 没有该包
PY = r"C:/Users/JDWuX/AppData/Local/Programs/Python/Python312/python.exe"
TITLE = "TripoMaxAI P1 Probe"
WAIT_SECONDS = 20
WM_CLOSE = 0x0010

user32 = ctypes.windll.user32
EnumWindows = user32.EnumWindows
GetWindowTextW = user32.GetWindowTextW
IsWindowVisible = user32.IsWindowVisible
PostMessageW = user32.PostMessageW

WND_ENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def _window_text(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    GetWindowTextW(hwnd, buf, 256)
    return buf.value


def find_probe_windows():
    found = []

    def cb(hwnd, _lparam):
        if IsWindowVisible(hwnd) and _window_text(hwnd) == TITLE:
            found.append(hwnd)
        return True

    EnumWindows(WND_ENUMPROC(cb), None)
    return found


def webview_children(parent_pid: int):
    """列出 msedgewebview2.exe 进程（不依赖 psutil，走 PowerShell CIM）。"""
    cmd = (
        "powershell -NoProfile -Command "
        "\"Get-CimInstance Win32_Process -Filter "
        "\\\"Name='msedgewebview2.exe'\\\" | "
        "Select-Object ProcessId,ParentProcessId,CommandLine | "
        "ConvertTo-Json -Compress\""
    )
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
        if not out:
            return []
        data = json.loads(out)
        if isinstance(data, dict):
            data = [data]
        return [d for d in data if d.get("ParentProcessId") == parent_pid]
    except Exception as exc:  # noqa: BLE001 - 探针允许宽松
        print(f"[warn] webview_children: {exc}", file=sys.stderr)
        return []


def main() -> int:
    child = subprocess.Popen(
        [PY, "-X", "utf8", str(ROOT / "scripts" / "probe_p1_child.py")],
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    result = {
        "probe": "P1_auroraview_standalone",
        "startedAt": datetime.now(timezone.utc).isoformat(),
        "childPid": child.pid,
        "childPython": PY,
        "auroraviewVersion": "0.5.11",
        "windowFound": False,
        "webview2Processes": [],
        "childAliveAtStart": child.poll() is None,
    }
    deadline = time.time() + WAIT_SECONDS
    while time.time() < deadline:
        if child.poll() is not None:
            break
        if not result["windowFound"] and find_probe_windows():
            result["windowFound"] = True
        if result["windowFound"]:
            result["webview2Processes"] = webview_children(child.pid)
            if result["webview2Processes"]:
                break
        time.sleep(0.5)

    result["childExitCode"] = child.poll()
    windows = find_probe_windows()
    result["windowHandleAtEnd"] = bool(windows)
    result["windowFoundFinal"] = result["windowFound"] or bool(windows)
    if result["webview2Processes"]:
        result["webview2ProcessCount"] = len(result["webview2Processes"])
        result["webview2SampleCmd"] = result["webview2Processes"][0].get("CommandLine", "")[:160]

    # 收尾：WM_CLOSE 关窗口，再 terminate 兜底
    for hwnd in windows:
        PostMessageW(hwnd, WM_CLOSE, 0, 0)
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        child.terminate()
        result["forceTerminated"] = True
    result["finishedAt"] = datetime.now(timezone.utc).isoformat()
    result["pass"] = (
        result["windowFoundFinal"] and bool(result["webview2Processes"]) and child.poll() is not None
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["pass"] else 1

if __name__ == "__main__":
    sys.exit(main())
