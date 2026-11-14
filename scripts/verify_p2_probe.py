# -*- coding: utf-8 -*-
"""P2 外部验证器：读取 Max 内探针状态、核对 WebView2 子进程、抓取停靠面板画面。

用法：python -X utf8 scripts/verify_p2_probe.py
输出：verification/p2-dock-status.json + verification/p2-dock-capture.bmp
"""
import ctypes
import json
import os
import socket
import subprocess
import sys
from ctypes import wintypes
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS = Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "p2_probe_status.json"
OUT_JSON = ROOT / "verification" / "p2-dock-status.json"
OUT_BMP = ROOT / "verification" / "p2-dock-capture.bmp"
DOCK_TITLE = "TripoMaxAI P2 Dock"

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32

WND_ENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def window_text(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def find_window(title):
    hits = []

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) and window_text(hwnd) == title:
            hits.append(hwnd)
        return True

    user32.EnumWindows(WND_ENUMPROC(cb), None)
    return hits[0] if hits else None


def find_main_window_of(pid):
    """停靠态 QDockWidget 不是顶层窗口，退而抓 Max 主窗口。"""
    if not pid:
        return None
    best = {"hwnd": None, "area": 0}

    def cb(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            area = max(0, rect.right - rect.left) * max(0, rect.bottom - rect.top)
            if area > best["area"]:
                best["hwnd"], best["area"] = hwnd, area
        return True

    user32.EnumWindows(WND_ENUMPROC(cb), None)
    return best["hwnd"]


def max_pid():
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "(Get-Process 3dsmax -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Id)"],
            capture_output=True, text=True, timeout=20,
        ).stdout.strip()
        return int(out) if out.isdigit() else None
    except Exception:  # noqa: BLE001
        return None


def webview2_children(pid):
    if not pid:
        return []
    cmd = (
        "powershell -NoProfile -Command "
        "\"Get-CimInstance Win32_Process -Filter \\\"Name='msedgewebview2.exe'\\\" | "
        "Select-Object ProcessId,ParentProcessId | ConvertTo-Json -Compress\""
    )
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=25).stdout.strip()
        if not out:
            return []
        data = json.loads(out)
        if isinstance(data, dict):
            data = [data]
        return [d for d in data if d.get("ParentProcessId") == pid]
    except Exception:  # noqa: BLE001
        return []


def port_open(port=60630):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.5):
            return True
    except OSError:
        return False


def capture(hwnd, path):
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return False, "GetWindowRect failed"
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return False, "empty rect"

    hdc_screen = user32.GetDC(0)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    gdi32.SelectObject(hdc_mem, hbmp)

    # PW_RENDERFULLCONTENT = 2；Chromium 系窗口必须带这个标志
    ok = user32.PrintWindow(hwnd, hdc_mem, 2)
    if not ok:
        gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, rect.left, rect.top, 0x00CC0020)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
        ]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = h
    bmi.biPlanes = 1
    bmi.biBitCount = 24
    bmi.biCompression = 0

    stride = ((w * 3 + 3) // 4) * 4
    buf = ctypes.create_string_buffer(stride * h)
    got = gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_screen)
    if not got:
        return False, "GetDIBits failed"

    header = (
        b"BM" + (14 + 40 + len(buf.raw)) .to_bytes(4, "little") + b"\x00\x00\x00\x00"
        + (54).to_bytes(4, "little") + (40).to_bytes(4, "little")
        + w.to_bytes(4, "little", signed=True) + h.to_bytes(4, "little", signed=True)
        + (1).to_bytes(2, "little") + (24).to_bytes(2, "little")
        + (0).to_bytes(4, "little") + len(buf.raw).to_bytes(4, "little")
        + b"\x00" * 16
    )
    path.write_bytes(header + buf.raw)
    return True, "%dx%d" % (w, h)


def main():
    status = {}
    if STATUS.exists():
        try:
            status = json.loads(STATUS.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            status = {"readError": str(exc)}

    pid = max_pid()
    hwnd = find_window(DOCK_TITLE)
    target_hwnd = hwnd or find_main_window_of(pid)
    children = webview2_children(pid)
    captured = False
    capture_note = ""
    capture_path = OUT_BMP if hwnd else OUT_BMP.with_name("p2-max-window.bmp")
    if target_hwnd:
        OUT_BMP.parent.mkdir(parents=True, exist_ok=True)
        captured, capture_note = capture(target_hwnd, capture_path)

    result = {
        "probe": "P2_dock_in_max",
        "checkedAt": datetime.now(timezone.utc).isoformat(),
        "maxPid": pid,
        "dockWindowFound": bool(hwnd),
        "capturedWindow": "dock" if hwnd else ("max_main" if target_hwnd else None),
        "dockHwnd": hex(hwnd) if hwnd else None,
        "webview2ChildrenOfMax": children,
        "port60630Listening": port_open(),
        "captured": captured,
        "captureNote": capture_note,
        "capturePath": str(OUT_BMP) if captured else None,
        "probeStatus": status,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    stages = status.get("stages", {})
    print(json.dumps({
        "maxPid": pid,
        "dockWindowFound": bool(hwnd),
        "webview2Children": len(children),
        "captured": captured,
        "captureNote": capture_note,
        "stage": status.get("stage"),
        "ok": status.get("ok"),
        "errors": status.get("errors", []),
        "stages": {k: ("ok" if v.get("ok") else "FAIL") for k, v in stages.items()},
        "report": str(OUT_JSON),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
