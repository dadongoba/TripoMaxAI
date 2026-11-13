"""Win32 window visibility helpers for the isolated Edge Studio session.

Only touches top-level windows owned by a PID that this plugin recorded in its
own session state file. No global hooks, no input injection, no enumeration of
unrelated processes. Every function is best-effort: a failure returns a safe
value instead of raising into the 3ds Max / worker event loop.

Non-Windows platforms degrade to no-ops so the rest of the plugin still loads.
"""
from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes

SW_HIDE = 0
SW_SHOW = 5
SW_RESTORE = 9
WM_CLOSE = 0x0010
WINDOW_CLASS = "Chrome_WidgetWin_1"
WAIT_TIMEOUT = 0x102
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_TERMINATE = 0x0001
SYNCHRONIZE = 0x00100000

_LPARAM = getattr(wintypes, "LPARAM", ctypes.c_ssize_t)
_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, _LPARAM) if os.name == "nt" else None
_user32 = None
_kernel32 = None


def is_supported():
    return os.name == "nt"


def _libs():
    global _user32, _kernel32
    if not is_supported():
        return None, None
    if _user32 is None or _kernel32 is None:
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        u.EnumWindows.argtypes = [_ENUM_PROC, _LPARAM]
        u.EnumWindows.restype = wintypes.BOOL
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetClassNameW.restype = ctypes.c_int
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindowVisible.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, _LPARAM]
        u.PostMessageW.restype = wintypes.BOOL
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                 wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        k.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        k.TerminateProcess.restype = wintypes.BOOL
        _user32, _kernel32 = u, k
    return _user32, _kernel32


def _valid_pid(pid):
    return type(pid) is int and pid > 0


def list_windows(pid):
    """Read-only enumeration of Chromium top-level windows owned by pid."""
    if not is_supported() or not _valid_pid(pid):
        return []
    try:
        u, _ = _libs()
        found = []

        def collect(hwnd, _lparam):
            try:
                owner = wintypes.DWORD()
                u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value != pid:
                    return True
                cls = ctypes.create_unicode_buffer(256)
                u.GetClassNameW(hwnd, cls, 256)
                if cls.value != WINDOW_CLASS:
                    return True
                title = ctypes.create_unicode_buffer(512)
                u.GetWindowTextW(hwnd, title, 512)
                found.append({"hwnd": int(hwnd or 0), "class": cls.value,
                              "title": title.value,
                              "visible": bool(u.IsWindowVisible(hwnd))})
            except Exception:
                pass
            return True

        u.EnumWindows(_ENUM_PROC(collect), 0)
        return [w for w in found if w["hwnd"]]
    except Exception:
        return []


def hide_all(pid):
    """Hide every recorded top-level window. Returns the number newly hidden.

    This includes the official Bridge console created by window.open('about:blank').
    Hiding is not closing: the site keeps its 60630 WebSocket alive.
    """
    if not is_supported() or not _valid_pid(pid):
        return 0
    try:
        u, _ = _libs()
        hidden = 0
        for window in list_windows(pid):
            if window["visible"]:
                if u.ShowWindow(window["hwnd"], SW_HIDE):
                    hidden += 1
        return hidden
    except Exception:
        return 0


def show_main(pid):
    """Reveal only the main window (longest title), never the Bridge popup."""
    if not is_supported() or not _valid_pid(pid):
        return None
    try:
        u, _ = _libs()
        windows = list_windows(pid)
        if not windows:
            return None
        target = max(windows, key=lambda w: (len(w["title"]), w["hwnd"]))
        hwnd = target["hwnd"]
        u.ShowWindow(hwnd, SW_RESTORE)
        u.ShowWindow(hwnd, SW_SHOW)
        u.SetForegroundWindow(hwnd)
        return hwnd
    except Exception:
        return None


def bring_to_front(hwnd):
    if not is_supported() or not isinstance(hwnd, int) or hwnd <= 0:
        return False
    try:
        u, _ = _libs()
        return bool(u.SetForegroundWindow(hwnd))
    except Exception:
        return False


def process_alive(pid):
    if not is_supported() or not _valid_pid(pid):
        return False
    try:
        _, k = _libs()
        handle = k.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return False
        try:
            return k.WaitForSingleObject(handle, 0) == WAIT_TIMEOUT
        finally:
            k.CloseHandle(handle)
    except Exception:
        return False


def process_image_name(pid):
    """Lower-case executable basename, used to prove a PID is our Edge."""
    if not is_supported() or not _valid_pid(pid):
        return ""
    try:
        _, k = _libs()
        handle = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buffer = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if not k.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                return ""
            return os.path.basename(buffer.value).lower()
        finally:
            k.CloseHandle(handle)
    except Exception:
        return ""


def request_close(pid):
    """Polite WM_CLOSE to all recorded windows; never kills immediately."""
    if not is_supported() or not _valid_pid(pid):
        return 0
    try:
        u, _ = _libs()
        sent = 0
        for window in list_windows(pid):
            if u.PostMessageW(window["hwnd"], WM_CLOSE, 0, 0):
                sent += 1
        return sent
    except Exception:
        return 0


def terminate(pid):
    """Hard-stop only when the recorded PID still resolves to msedge.exe."""
    if not is_supported() or not _valid_pid(pid):
        return False
    if process_image_name(pid) != "msedge.exe":
        return False
    try:
        _, k = _libs()
        handle = k.OpenProcess(PROCESS_TERMINATE, False, pid)
        if not handle:
            return False
        try:
            return bool(k.TerminateProcess(handle, 0))
        finally:
            k.CloseHandle(handle)
    except Exception:
        return False


def graceful_close(pid, wait_seconds=1.5):
    """Ask windows to close, then hard-stop our own Edge if it lingers."""
    if not _valid_pid(pid):
        return False
    request_close(pid)
    deadline = time.monotonic() + max(0.0, wait_seconds)
    while time.monotonic() < deadline:
        if not process_alive(pid):
            return True
        time.sleep(0.15)
    if not process_alive(pid):
        return True
    return terminate(pid)
