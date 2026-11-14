"""命令契约：信封、错误码、载荷校验与事件形状。

对应 docs/UI-INTEGRATION.md 第 7 节。UI 与数据层之间只传这一种结构，
避免各处自己拼 dict 导致契约漂移。

M1 起新增两件东西，都在这层定死：
1. **job 信封**：慢动作（CDP 往返、生成任务）不阻塞 Qt 主线程，
   dispatch 立即返回 ``jobId``，结果经事件通道 ``job.result`` / ``job.error`` 回推。
2. **事件形状**：``{"name", "payload", "at"}``，由 panel 转成
   ``window.__tripo.emit(name, payload)`` 推进前端。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Optional

# 错误码是全链路的公共词汇表：前端据此决定文案与是否给重试按钮。
ERROR_CODES: Dict[str, str] = {
    "E_BAD_ACTION": "action 不在白名单",
    "E_BAD_PAYLOAD": "payload 字段缺失或越界",
    "E_NOT_LOGGED_IN": "没有可用的 Studio 会话",
    "E_STUDIO_UNAVAILABLE": "Studio 页面不可用",
    "E_TIMEOUT": "上游超时",
    "E_CANCELLED": "用户取消",
    "E_HOST_BUSY": "场景写事务进行中",
    "E_INTERNAL": "未分类异常",
    # ---- M3a 导出/导入新增 ----
    "E_EXPORT_FAILED": "Studio 导出任务未成功",
    "E_EXPORT_UNKNOWN": "导出提交结果未知（可能已提交，禁止重发）",
    "E_IMPORT_FAILED": "导入 3ds Max 失败",
    "E_QUOTA": "额度不足（生成或导出）",
    # ---- M3b 生成链路新增 ----
    "E_GENERATE_FAILED": "Studio 生成任务未成功",
    "E_GENERATE_UNKNOWN": "生成提交结果未知（可能已提交，禁止重发）",
    # ---- M3c 面板内登录新增 ----
    "E_LOGIN_FAILED": "官网登录未完成（已转人工窗口）",
    "E_BROWSER_UNAVAILABLE": "浏览器会话无法启动",
}

# 这几个码允许前端直接给「重试」按钮；其余重试也没意义（参数错了就是错了）。
# 注意 E_EXPORT_* 一律不在此列：导出失败后重试 = 重新提交 = 可能二次计费，
# 需要用户重新走一次确认。
RETRYABLE_CODES = frozenset({"E_TIMEOUT", "E_STUDIO_UNAVAILABLE", "E_HOST_BUSY"})

# 事件名白名单：新增事件必须同时出现在这里，避免前端监听拼写漂移。
EVENT_NAMES = frozenset(
    {"job.result", "job.error", "job.progress", "app.notice", "host.ready"}
)


class CommandError(Exception):
    """可预期的业务错误；不需要打 traceback。"""

    def __init__(
        self,
        code: str,
        message: str,
        retryable: Optional[bool] = None,
        detail: Optional[Dict[str, Any]] = None,
    ) -> None:
        if code not in ERROR_CODES:
            code, message = "E_INTERNAL", "未登记的错误码 %r：%s" % (code, message)
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message
        self.retryable = code in RETRYABLE_CODES if retryable is None else bool(retryable)
        # 结构化补充信息（如超时任务的 studioJobId）。放进 message 会被前端当文案
        # 显示，前端就没法据此给出「接回」这类可操作按钮了。
        self.detail = dict(detail or {})

    def to_envelope(self) -> Dict[str, Any]:
        error: Dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
        }
        if self.detail:
            error["detail"] = self.detail
        return {"ok": False, "error": error}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def envelope_ok(data: Any = None, **extra: Any) -> Dict[str, Any]:
    envelope: Dict[str, Any] = {"ok": True, "data": data}
    envelope.update(extra)
    return envelope


def envelope_job(job_id: str, **extra: Any) -> Dict[str, Any]:
    """慢动作的受理回执：data 为空，结果走事件通道。"""
    envelope: Dict[str, Any] = {"ok": True, "data": None, "jobId": job_id}
    envelope.update(extra)
    return envelope


def envelope_error(
    code: str,
    message: str,
    retryable: Optional[bool] = None,
    detail: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return CommandError(code, message, retryable, detail).to_envelope()


def event(name: str, payload: Any = None) -> Dict[str, Any]:
    if name not in EVENT_NAMES:
        raise CommandError("E_INTERNAL", "未登记的事件名 %r" % name)
    return {"name": name, "payload": payload, "at": now_iso()}


# ---- 校验小工具 ----------------------------------------------------


def ensure_payload(payload: Any) -> Dict[str, Any]:
    if payload is None:
        return {}
    if not isinstance(payload, dict):
        raise CommandError("E_BAD_PAYLOAD", "payload 必须是对象")
    return payload


def reject_unknown(payload: Dict[str, Any], allowed: Iterable[str]) -> None:
    unknown = sorted(set(payload) - set(allowed))
    if unknown:
        raise CommandError("E_BAD_PAYLOAD", "未知字段: %s" % ", ".join(unknown))


def pick_int(
    payload: Dict[str, Any],
    key: str,
    low: int,
    high: int,
    default: Optional[int] = None,
) -> int:
    """取整数并夹在 [low, high]。布尔不算整数（Python 里 bool 是 int 子类）。"""
    if key not in payload:
        if default is None:
            raise CommandError("E_BAD_PAYLOAD", "缺少字段: %s" % key)
        return default
    value = payload[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise CommandError("E_BAD_PAYLOAD", "%s 必须是整数" % key)
    if value < low or value > high:
        raise CommandError(
            "E_BAD_PAYLOAD", "%s 必须在 %d..%d 之间（收到 %d）" % (key, low, high, value)
        )
    return value


def pick_enum(
    payload: Dict[str, Any],
    key: str,
    allowed: Iterable[str],
    default: Optional[str] = None,
) -> str:
    options = tuple(allowed)
    if key not in payload:
        if default is None:
            raise CommandError("E_BAD_PAYLOAD", "缺少字段: %s" % key)
        return default
    value = payload[key]
    if not isinstance(value, str) or value not in options:
        raise CommandError(
            "E_BAD_PAYLOAD", "%s 只接受 %s（收到 %r）" % (key, "/".join(options), value)
        )
    return value


def require_str(payload: Dict[str, Any], key: str, max_len: int = 128) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value:
        raise CommandError("E_BAD_PAYLOAD", "缺少字段: %s" % key)
    if len(value) > max_len:
        raise CommandError("E_BAD_PAYLOAD", "%s 超长" % key)
    return value
