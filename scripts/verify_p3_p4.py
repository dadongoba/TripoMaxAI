# -*- coding: utf-8 -*-
"""P3/P4 外部验证器：读状态、数 WebView2 子进程、抓 Max 主窗口画面。

用法：python -X utf8 scripts/verify_p3_p4.py
输出：verification/p3-p4-status.json + verification/p3-p4-window.bmp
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
STATUS = Path(os.environ.get("LOCALAPPDATA", "")) / "TripoMaxAI" / "p3_p4_status.json"
OUT_JSON = ROOT / "verification" / "p3-p4-status.json"
OUT_BMP = ROOT / "verification" / "p3-p4-window.bmp"

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
WND_ENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def max_pid():
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "(Get-Process 3dsmax -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Id)"],
        capture_output=True, text=True, timeout=20,
    ).stdout.strip()
    return int(out) if out.isdigit() else None


def webview2_children(pid):
    if not pid:
        return []
    cmd = (
        "powershell -NoProfile -Command "
        "\"Get-CimInstance Win32_Process -Filter \\\"Name='msedgewebview2.exe'\\\" | "
        "Select-Object ProcessId,ParentProcessId | ConvertTo-Json -Compress\""
    )
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=25).stdout.strip()
    if not out:
        return []
    data = json.loads(out)
    if isinstance(data, dict):
        data = [data]
    return [d for d in data if d.get("ParentProcessId") == pid]


def port_open(port=60630):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


def find_main_window(pid):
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


def capture(hwnd, path):
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return False, "empty rect"
    hdc_screen = user32.GetDC(0)
    hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
    hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
    gdi32.SelectObject(hdc_mem, hbmp)
    ok = user32.PrintWindow(hwnd, hdc_mem, 2)
    if not ok:
        gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, rect.left, rect.top, 0x00CC0020)

    class BIH(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
        ]

    bmi = BIH()
    bmi.biSize = ctypes.sizeof(BIH)
    bmi.biWidth, bmi.biHeight = w, h
    bmi.biPlanes, bmi.biBitCount, bmi.biCompression = 1, 24, 0
    stride = ((w * 3 + 3) // 4) * 4
    buf = ctypes.create_string_buffer(stride * h)
    got = gdi32.GetDIBits(hdc_mem, hbmp, 0, h, buf, ctypes.byref(bmi), 0)
    gdi32.DeleteObject(hbmp)
    gdi32.DeleteDC(hdc_mem)
    user32.ReleaseDC(0, hdc_screen)
    if not got:
        return False, "GetDIBits failed"
    header = (
        b"BM" + (14 + 40 + len(buf.raw)).to_bytes(4, "little") + b"\x00\x00\x00\x00"
        + (54).to_bytes(4, "little") + (40).to_bytes(4, "little")
        + w.to_bytes(4, "little", signed=True) + h.to_bytes(4, "little", signed=True)
        + (1).to_bytes(2, "little") + (24).to_bytes(2, "little")
        + (0).to_bytes(4, "little") + len(buf.raw).to_bytes(4, "little") + b"\x00" * 16
    )
    path.write_bytes(header + buf.raw)
    return True, "%dx%d" % (w, h)


def main():
    status = json.loads(STATUS.read_text(encoding="utf-8")) if STATUS.exists() else {}
    pid = max_pid()
    children = webview2_children(pid)
    hwnd = find_main_window(pid)
    captured, note = (False, "")
    if hwnd:
        OUT_BMP.parent.mkdir(parents=True, exist_ok=True)
        captured, note = capture(hwnd, OUT_BMP)

    result = {
        "probe": "P3_P4",
        "checkedAt": datetime.now(timezone.utc).isoformat(),
        "maxPid": pid,
        "webview2ChildrenCount": len(children),
        "webview2Children": children,
        "port60630Listening": port_open(),
        "captured": captured,
        "captureNote": note,
        "probeStatus": status,
    }
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "maxPid": pid,
        "webview2Children": len(children),
        "port60630": result["port60630Listening"],
        "captured": captured,
        "stage": status.get("stage"),
        "ok": status.get("ok"),
        "p3": status.get("p3"),
        "p4": status.get("p4"),
        "errors": status.get("errors", []),
        "stages": {k: ("ok" if v.get("ok") else "FAIL") for k, v in status.get("stages", {}).items()},
        "report": str(OUT_JSON),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
