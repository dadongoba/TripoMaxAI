"""资产导出到本地：Studio ``export`` → 轮询 → ``download``。

**这是本项目第一个会产生费用的链路**（导出会创建一次真实 Studio FBX 任务，
可能消耗导出额度）。因此这里严格遵守两条：

1. **一次调用只提交一次导出**。超时、轮询失败、下载失败都**不重试提交**——
   重复提交就是重复计费。失败时把 ``studioJobId`` 带回前端，用户可以稍后用
   ``asset.resume`` 接回同一条任务继续下载。
2. **未知即停**。``submission_unknown`` 表示请求可能已到达服务器也可能没到，
   只有 Studio 里能看到真相；这种情况直接报错并保留任务记录，绝不自动重发。

状态机（Studio 侧 stage，由 ``studio_text_workflow`` 维护并落盘）：
``submitting → queued → running → success``；异常分支 ``failed`` /
``submission_unknown``。
"""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

OK_STAGES = {"success"}
BAD_STAGES = {"failed", "cancelled", "canceled", "error"}
# 导出本身可能很慢（排队 + 烘焙 2K 贴图），给足时间但仍要收敛。
DEFAULT_POLL_SEC = 2.0
DEFAULT_TIMEOUT_SEC = 240.0
# 下载这一步的子进程窗口必须盖住 worker 内部的下载实现：CDN 下载超时 90s、
# 最多原地重试 3 次，最坏 ≈273s。真机踩过：oneshot 包装层 60s 先杀进程，
# 报「Studio 命令超时（60s）」，而资产页那次 53MB 只是碰巧 CDN 快跑赢了 60s。
DOWNLOAD_TIMEOUT_SEC = 300.0


class ExportError(Exception):
    """导出链路失败。``code`` 已是契约错误码，commands 层原样转出。"""

    def __init__(
        self,
        code: str,
        message: str,
        retryable: bool = False,
        studio_job: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable
        self.studio_job = studio_job


def _job_of(reply: Dict[str, Any]) -> Dict[str, Any]:
    """从 worker 回复里取任务记录，顺便把失败分支折成 ExportError。"""
    reply = reply if isinstance(reply, dict) else {}
    data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
    job = data.get("job") if isinstance(data.get("job"), dict) else None
    if reply.get("ok") and job is not None:
        return job

    code = str(reply.get("error") or "unknown")
    detail = str(reply.get("message") or "").strip()
    if code == "submission_unknown":
        raise ExportError(
            "E_EXPORT_UNKNOWN",
            "导出请求的提交结果未知：请先到 Studio 核对，不要重复导出",
            studio_job=job,
        )
    if code == "session_unavailable":
        raise ExportError("E_STUDIO_UNAVAILABLE", detail or "Studio 会话不可用", True, job)
    if code == "invalid_command":
        if job is not None and job.get("stage") == "success":
            # 导出已完成、只是下载/落盘环节失败：重新下载零费用、不触发提交，
            # 必须允许接回。上一版把这种情况判成不可重试的 E_BAD_PAYLOAD，
            # 真机上一次网络抖动就把用户挡死了。
            raise ExportError("E_EXPORT_FAILED", detail or "导出已完成但下载失败", True, job)
        raise ExportError("E_BAD_PAYLOAD", detail or "导出参数不被接受", False, job)
    if code in ("authentication_or_permission_required", "not_logged_in"):
        raise ExportError("E_NOT_LOGGED_IN", detail or "Studio 会话需要重新登录", False, job)
    if code == "quota_exceeded":
        raise ExportError("E_QUOTA", detail or "导出额度不足", False, job)
    raise ExportError(
        "E_EXPORT_FAILED", detail or ("导出失败：%s" % code), code != "request_failed", job
    )


def _progress_of(job: Dict[str, Any]) -> Optional[int]:
    operations = job.get("operations")
    if not isinstance(operations, list):
        return None
    for op in operations:
        if isinstance(op, dict) and isinstance(op.get("progress"), (int, float)):
            return int(max(0, min(100, op["progress"])))
    return None


def _emit(callback: Optional[Callable[[Dict[str, Any]], None]], **payload: Any) -> None:
    if callback is None:
        return
    try:
        callback(payload)
    except BaseException:  # noqa: BLE001 - 进度回调失败不能中断导出
        pass


def wait_for_export(
    bridge: Any,
    job: Dict[str, Any],
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    poll: float = DEFAULT_POLL_SEC,
    timeout: float = DEFAULT_TIMEOUT_SEC,
    query_action: str = "asset.query",
) -> Dict[str, Any]:
    """把已经提交的导出任务推到终态。可被 ``asset.export`` 与 ``asset.resume`` 共用。

    ``query_action`` 让 M3b 的生成链路复用同一套轮询：文生任务的导出走
    ``text.export`` / ``text.query``，但任务记录、状态机、超时语义完全一致。
    两处各写一套轮询只会让「超时能不能接回」这种规则慢慢漂开。
    """
    deadline = time.monotonic() + timeout
    while True:
        stage = str(job.get("stage") or "")
        if stage in OK_STAGES:
            return job
        if stage in BAD_STAGES:
            raise ExportError(
                "E_EXPORT_FAILED",
                "Studio 导出任务未成功（%s）" % (job.get("error_code") or stage),
                False,
                job,
            )
        _emit(on_progress, phase="exporting", stage=stage, percent=_progress_of(job))
        if time.monotonic() > deadline:
            raise ExportError(
                "E_TIMEOUT",
                "导出等待超时：任务可能仍在 Studio 进行，稍后可用任务 ID 接回，不要重复提交",
                True,
                job,
            )
        time.sleep(max(0.01, poll))
        job = _job_of(bridge.call(query_action, {"job_id": job["id"]}))


def download_export(
    bridge: Any,
    job: Dict[str, Any],
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    download_action: str = "asset.download",
    timeout: float = DOWNLOAD_TIMEOUT_SEC,
) -> Dict[str, Any]:
    _emit(on_progress, phase="downloading", stage=str(job.get("stage") or ""))
    job = _job_of(bridge.call(download_action, {"job_id": job["id"]}, timeout=timeout))
    if job.get("reused"):
        _emit(on_progress, phase="reused")
    local_file = job.get("local_file")
    if not isinstance(local_file, str) or not Path(local_file).is_file():
        raise ExportError("E_EXPORT_FAILED", "下载完成但本地文件不存在", True, job)
    size = Path(local_file).stat().st_size
    _emit(on_progress, phase="downloaded", bytes=size)
    return {
        "studioJobId": job["id"],
        "projectId": str(job.get("project_id") or ""),
        "localFile": local_file,
        "bytes": size,
        "suffix": Path(local_file).suffix.lower(),
        "reused": bool(job.get("reused")),
    }


def export_and_download(
    bridge: Any,
    project_id: str,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    poll: float = DEFAULT_POLL_SEC,
    timeout: float = DEFAULT_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """提交一次导出并下载到本地。**唯一允许创建计费动作的入口。**"""
    if not isinstance(project_id, str) or len(project_id) < 8:
        raise ExportError("E_BAD_PAYLOAD", "缺少有效的项目 ID")
    _emit(on_progress, phase="submitting", percent=0)
    job = _job_of(bridge.call("asset.export", {"project_id": project_id}))
    _emit(on_progress, phase="submitted", studioJobId=job.get("id"), percent=0)
    job = wait_for_export(bridge, job, on_progress, poll, timeout)
    return download_export(bridge, job, on_progress)


def resume_export(
    bridge: Any,
    studio_job_id: str,
    on_progress: Optional[Callable[[Dict[str, Any]], None]] = None,
    poll: float = DEFAULT_POLL_SEC,
    timeout: float = DEFAULT_TIMEOUT_SEC,
) -> Dict[str, Any]:
    """接回一条已在 Studio 提交过的导出任务（超时/关面板后继续），不再提交。"""
    job = _job_of(bridge.call("asset.query", {"job_id": studio_job_id}))
    job = wait_for_export(bridge, job, on_progress, poll, timeout)
    return download_export(bridge, job, on_progress)
