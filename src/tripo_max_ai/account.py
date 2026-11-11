"""One user-wide account configuration; Windows DPAPI-protected regional keys."""
from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import threading
import uuid

from .domain import WorkflowError

REGIONS = {
    "cn": {"label": "国内", "v2": "https://api.tripo3d.com/v2/openapi", "v3": "https://openapi.tripo3d.com/v3"},
    "ov": {"label": "国际", "v2": "https://api.tripo3d.ai/v2/openapi", "v3": "https://openapi.tripo3d.ai/v3"},
}


@dataclass(frozen=True)
class Credential:
    key: str = field(repr=False)
    region: str = "ov"


def resolve_credential(value, region=None):
    if isinstance(value, Credential):
        if region is not None and region != value.region:
            raise WorkflowError("凭据和请求区域不一致")
        key, selected = value.key, value.region
    else:
        key, selected = value, region or "ov"
    if selected not in REGIONS:
        raise WorkflowError("请选择国内或国际区域")
    if not isinstance(key, str) or not key.strip() or any(c in key for c in "\r\n\x00"):
        raise WorkflowError("请在全局账号设置中配置有效 API Key")
    return key.strip(), selected


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data, protect):
    if os.name != "nt":
        raise WorkflowError("持久保存 Key 需要 Windows 用户加密服务")
    buffer = ctypes.create_string_buffer(data)
    incoming = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    outgoing = _Blob()
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if protect:
        function = crypt.CryptProtectData
        function.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
        args = (ctypes.byref(incoming), "TripoMaxAI account", None, None, None, 1, ctypes.byref(outgoing))
    else:
        function = crypt.CryptUnprotectData
        function.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
        args = (ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(outgoing))
    function.restype = wintypes.BOOL
    if not function(*args):
        raise WorkflowError("Windows 无法加密或读取已保存的 Key，请在当前 Windows 账户重新设置")
    try:
        return ctypes.string_at(outgoing.pbData, outgoing.cbData)
    finally:
        kernel.LocalFree(ctypes.cast(outgoing.pbData, ctypes.c_void_p))


class AccountSettings:
    def __init__(self, path=None):
        local = os.environ.get("LOCALAPPDATA")
        if path is None and not local:
            raise WorkflowError("找不到 Windows 用户配置目录")
        self.path = Path(path) if path else Path(local) / "TripoMaxAI" / "account.json"
        self._lock = threading.RLock()
        self._keys = {}
        self._encrypted = {}
        self.region = "ov"
        self.load_error = ""
        try:
            if self.path.is_file():
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if data.get("region") in REGIONS:
                    self.region = data["region"]
                self._encrypted = {region: value for region, value in data.get("keys", {}).items()
                                   if region in REGIONS and isinstance(value, str)}
        except (OSError, ValueError, AttributeError):
            self.load_error = "账号配置读取失败，请重新保存设置"

    def configured(self, region=None):
        with self._lock:
            return bool(self._keys.get(region or self.region) or self._encrypted.get(region or self.region))

    def credential(self, region=None):
        selected = region or self.region
        if selected not in REGIONS:
            raise WorkflowError("无效区域")
        with self._lock:
            if selected not in self._keys and self._encrypted.get(selected):
                try:
                    self._keys[selected] = _dpapi(base64.b64decode(self._encrypted[selected], validate=True), False).decode("utf-8")
                except (ValueError, UnicodeError):
                    raise WorkflowError("保存的 Key 无法读取，请重新设置该区域") from None
            key, selected = resolve_credential(self._keys.get(selected), selected)
            return Credential(key, selected)

    def save(self, region, key):
        key, region = resolve_credential(key, region)
        with self._lock:
            encrypted = dict(self._encrypted)
            encrypted[region] = base64.b64encode(_dpapi(key.encode("utf-8"), True)).decode("ascii")
            self._write(region, encrypted)
            self.region, self._encrypted = region, encrypted
            self._keys[region] = key
            self.load_error = ""

    def clear(self, region):
        if region not in REGIONS:
            raise WorkflowError("无效区域")
        with self._lock:
            encrypted = dict(self._encrypted)
            encrypted.pop(region, None)
            self._write(self.region, encrypted)
            self._encrypted = encrypted
            self._keys.pop(region, None)

    def _write(self, region, encrypted):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + "." + uuid.uuid4().hex + ".tmp")
        try:
            temporary.write_text(json.dumps({"schemaVersion": 1, "region": region, "protection": "Windows-DPAPI-current-user", "keys": encrypted}, indent=2), encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError:
            raise WorkflowError("无法保存账号设置；原配置未被替换") from None
        finally:
            if temporary.exists():
                temporary.unlink()

    def close(self):
        with self._lock:
            self._keys.clear()
