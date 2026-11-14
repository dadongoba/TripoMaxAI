"""文生模型链路：``text.submit`` → 轮询 → ``text.export`` → ``text.download``。

与 M3a 导出最大的不同是**时间尺度**：导出一两分钟能等完，生成往往几分钟到十几
分钟。所以这里刻意把「提交」和「等待」拆开：

* ``submit`` 只做提交，几秒返回。真正的等待由前端每隔几秒调 ``status`` 完成。
* 面板被关掉、Max 重启都不影响任务——任务记录落在 ``runtime/studio_tasks``，
  ``list_jobs`` 能把它捞回来继续看。前端只是观察者，不是任务的持有者。

两条计费纪律与导出完全一致：

1. **一次确认只提交一次**。``submission_unknown`` 表示请求可能已到达服务器，
   直接报错并保留任务记录，绝不自动重发。
2. **失败不给「重试」**。重试 = 第二次付费生成；前端只给「回到 Studio 核对」。

生成出来的模型还要再走一次导出（Studio 侧另计费），因此 ``export_model`` 是
第二个付费动作，必须再确认一次——不能借「用户刚才已经同意生成了」省略。
"""
from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from . import asset_export
# 与 studio_text_workflow.validate_model 保持同一份取值，避免前端下拉框里
# 出现数据层不接受的版本（那种错只有点下去才会暴露）。
MODEL_VERSIONS = (
    "v3.1-20260211",
    "v3.0-20250812",
    "Nexus-v2.0-20260801",
    "Nexus-v1.0-20260214",
)
MODEL_VERSION_LABELS = {
    "v3.1-20260211": "H3.1（默认）",
    "v3.0-20250812": "H3.0",
    "Nexus-v2.0-20260801": "P2",
    "Nexus-v1.0-20260214": "P1（不支持四边面）",
}
DEFAULT_MODEL_VERSION = "v3.1-20260211"

GENERATED_STAGES = {"success"}
FAILED_STAGES = {"failed", "expired", "banned", "cancelled", "canceled", "error"}


class GenerateError(Exception):
    """生成链路失败。``code`` 已是契约错误码。"""

    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool = False,
        local_job: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.local_job = local_job


def local_job_detail(exc: BaseException) -> Dict[str, Any]:
    """把 localJobId 结构化带回前端：失败后用户还能靠它找回任务。"""
    job = getattr(exc, "local_job", None) or {}
    job_id = job.get("id") if isinstance(job, dict) else None
    return {"localJobId": job_id} if isinstance(job_id, str) and job_id else {}


def _reply_job(reply: Dict[str, Any], *, phase: str) -> Dict[str, Any]:
    """取本地任务记录，并把 worker 的失败折成契约错误。

    ``phase`` 只影响错误码：生成失败说「生成」，导出失败说「导出」——用户在
    界面上看到的位置不同，混用同一个码会让人以为点错了按钮。
    """
    reply = reply if isinstance(reply, dict) else {}
    data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
    job = data.get("job") if isinstance(data.get("job"), dict) else None
    if reply.get("ok") and job is not None:
        return job

    failed = "E_GENERATE_FAILED" if phase == "generate" else "E_EXPORT_FAILED"
    unknown = "E_GENERATE_UNKNOWN" if phase == "generate" else "E_EXPORT_UNKNOWN"
    code = str(reply.get("error") or "unknown")
    detail = str(reply.get("message") or "").strip()

    if code == "submission_unknown":
        raise GenerateError(
            unknown,
            "提交结果未知：可能已经在 Studio 创建成功，请先到官网核对，不要重复提交",
            False,
            job,
        )
    if code in ("session_unavailable", "page_not_ready", "client_unavailable"):
        raise GenerateError("E_STUDIO_UNAVAILABLE", detail or "Studio 会话不可用", True, job)
    if code == "wrong_region":
        raise GenerateError("E_STUDIO_UNAVAILABLE", "当前 Studio 页面与所选区域不一致", True, job)
    if code in ("authentication_or_permission_required", "not_logged_in"):
        raise GenerateError("E_NOT_LOGGED_IN", detail or "Studio 会话需要重新登录", False, job)
    if code == "invalid_command":
        raise GenerateError("E_BAD_PAYLOAD", detail or "参数不被 Studio 接受", False, job)
    if code in ("quota_exceeded", "insufficient_credits"):
        raise GenerateError("E_QUOTA", detail or "额度不足", False, job)
    raise GenerateError(failed, detail or ("Studio 返回失败：%s" % code), False, job)


def summarize(job: Dict[str, Any]) -> Dict[str, Any]:
    """任务记录 → 前端可渲染的形状（只出白名单字段，不透传内部结构）。"""
    operations = job.get("operations") if isinstance(job.get("operations"), list) else []
    percent: Optional[int] = None
    statuses: List[str] = []
    for op in operations:
        if not isinstance(op, dict):
            continue
        statuses.append(str(op.get("status") or ""))
        if isinstance(op.get("progress"), (int, float)) and percent is None:
            percent = int(max(0, min(100, op["progress"])))
    return {
        "localJobId": str(job.get("id") or ""),
        "kind": str(job.get("kind") or ""),
        "stage": str(job.get("stage") or ""),
        "percent": percent,
        "statuses": statuses,
        "projectId": str(job.get("project_id") or ""),
        "modelVersion": str(job.get("model_version") or ""),
        "prompt": str(job.get("prompt") or ""),
        "sourceJob": str(job.get("source_job") or ""),
        "errorCode": str(job.get("error_code") or ""),
        "localFile": str(job.get("local_file") or ""),
        "updatedAt": job.get("updated_at"),
    }


def _emit(callback: Optional[Callable[[Dict[str, Any]], None]], **payload: Any) -> None:
    """进度回调失败不能中断付费动作——任务已经提交出去了。"""
    if callback is None:
        return
    try:
        callback(payload)
    except BaseException:  # noqa: BLE001
        pass


def submit(
    bridge: Any, body: Dict[str, Any], on_progress: Optional[Callable[[Dict[str, Any]], None]] = None
) -> Dict[str, Any]:
    """提交一次生成。**唯一允许创建生成任务的入口**，前端必须先拿到用户确认。"""
    if not isinstance(body, dict):
        raise GenerateError("E_BAD_PAYLOAD", "生成参数无效")
    _emit(on_progress, phase="submitting")
    try:
        reply = bridge.call("text.submit", body)
    except BaseException as exc:  # noqa: BLE001 - 子进程/网络异常折成契约错误
        raise GenerateError(
            "E_STUDIO_UNAVAILABLE",
            str(exc)[:300] or type(exc).__name__,
            bool(getattr(exc, "retryable", True)),
        ) from None
    job = _reply_job(reply, phase="generate")
    _emit(on_progress, phase="submitted", localJobId=job.get("id"))
    return summarize(job)


def status(bridge: Any, local_job_id: str) -> Dict[str, Any]:
    """查一次任务状态。只读，可反复调用；前端靠它推进度条。"""
    try:
        reply = bridge.call("text.query", {"job_id": local_job_id})
    except BaseException as exc:  # noqa: BLE001
        raise GenerateError(
            "E_STUDIO_UNAVAILABLE",
            str(exc)[:300] or type(exc).__name__,
            bool(getattr(exc, "retryable", True)),
        ) from None
    return summarize(_reply_job(reply, phase="generate"))


def list_jobs(bridge: Any, limit: int = 20) -> List[Dict[str, Any]]:
    """最近任务（新的在前）。生成很慢，面板重开必须能把任务找回来。"""
    try:
        reply = bridge.call("text.jobs", {})
    except BaseException as exc:  # noqa: BLE001
        raise GenerateError(
            "E_STUDIO_UNAVAILABLE",
            str(exc)[:300] or type(exc).__name__,
            bool(getattr(exc, "retryable", True)),
        ) from None
    reply = reply if isinstance(reply, dict) else {}
    if not reply.get("ok"):
        raise _map_list_error(reply)
    data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
    jobs = data.get("jobs") if isinstance(data.get("jobs"), list) else []
    items = [summarize(job) for job in jobs if isinstance(job, dict)]
    return items[: max(1, limit)]


def _map_list_error(reply: Dict[str, Any]) -> GenerateError:
    code = str(reply.get("error") or "unknown")
    message = str(reply.get("message") or "").strip()
    if code in ("session_unavailable", "page_not_ready", "client_unavailable"):
        return GenerateError("E_STUDIO_UNAVAILABLE", message or "Studio 会话不可用", True)
    return GenerateError("E_STUDIO_UNAVAILABLE", message or ("Studio 返回失败：%s" % code), True)


def export_model(
    bridge: Any,
    local_job_id: str,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    poll: float = asset_export.DEFAULT_POLL_SEC,
    timeout: float = asset_export.DEFAULT_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """把已生成成功的模型导出并下载。**第二个付费动作，需要单独确认。**"""
    try:
        reply = bridge.call("text.export", {"job_id": local_job_id})
    except BaseException as exc:  # noqa: BLE001
        raise GenerateError(
            "E_STUDIO_UNAVAILABLE",
            str(exc)[:300] or type(exc).__name__,
            bool(getattr(exc, "retryable", True)),
        ) from None
    job = _reply_job(reply, phase="export")
    _emit(on_progress, phase="submitted", studioJobId=job.get("id"))
    try:
        # 复用导出的轮询与下载：状态机、超时语义、文件头校验都只有一份实现。
        job = asset_export.wait_for_export(
            bridge, job, on_progress, poll, timeout, query_action="text.query"
        )
        return asset_export.download_export(
            bridge, job, on_progress, download_action="text.download"
        )
    except asset_export.ExportError as exc:
        raise GenerateError(exc.code, str(exc), exc.retryable, exc.studio_job) from None


def is_finished(stage: str) -> bool:
    return stage in GENERATED_STAGES


def is_failed(stage: str) -> bool:
    return stage in FAILED_STAGES
