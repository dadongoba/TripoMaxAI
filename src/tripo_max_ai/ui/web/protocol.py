"""命令契约：信封、错误码与载荷校验。

对应 docs/UI-INTEGRATION.md 第 7 节。UI 与数据层之间只传这一种结构，
避免各处自己拼 dict 导致契约漂移。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

ERROR_CODES: Dict[str, str] = {
    "E_BAD_ACTION": "action 不在白名单",
    "E_BAD_PAYLOAD": "payload 字段缺失或越界",
    "E_NOT_LOGGED_IN": "没有可用的 Studio 会话",
    "E_STUDIO_UNAVAILABLE": "Studio 页面不可用",
    "E_TIMEOUT": "上游超时",
    "E_CANCELLED": "用户取消",
    "E_HOST_BUSY": "场景写事务进行中",
    "E_INTERNAL": "未分类异常",
}


class CommandError(Exception):
    """可预期的业务错误；不需要打 traceback。"""

    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.retryable = retryable

    def to_envelope(self) -> Dict[str, Any]:
        return {
            "ok": False,
            "error": {
                "code": self.code,
                "message": self.message,
                "retryable": self.retryable,
            },
        }


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def envelope_ok(data: Any = None, **extra: Any) -> Dict[str, Any]:
    envelope: Dict[str, Any] = {"ok": True, "data": data}
    envelope.update(extra)
    return envelope


def envelope_error(code: str, message: str, retryable: bool = False) -> Dict[str, Any]:
    return CommandError(code, message, retryable).to_envelope()


def ensure_payload(payload: Any) -> Dict[str, Any]:
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise CommandError("E_BAD_PAYLOAD", "payload 必须是对象")
    return payload


def reject_unknown(payload: Dict[str, Any], allowed) -> None:
    unknown = sorted(set(payload) - set(allowed))
    if unknown:
        raise CommandError("E_BAD_PAYLOAD", "未知字段: %s" % ", ".join(unknown))
