"""action 白名单、路由、job 通道与资产服务。

三条硬规则（M1 定死，M3 只做了最小修订，不得再放宽）：

1. **白名单即权限**：不在 ``_handlers`` 里的 action 一律 ``E_BAD_ACTION``，
   前端拿不到任何未登记的入口。
2. **慢动作不许占主线程**：CDP 往返、导出轮询都标 ``slow=True``，dispatch 立刻
   返回 ``jobId``，结果经事件通道回推。Qt 主线程被卡住 = Max 卡死。
   **唯一的例外**是 ``asset.import``：pymxs 只能主线程调用，它必须同步执行。
3. **付费动作必须显式点名**：M1~M2 时 ``paidActions`` 为空。M3a 引入导出后，
   ``asset.export`` 成为第一个 ``paid=True`` 的动作——它会在 Studio 创建一次
   真实的 FBX 导出任务，可能消耗额度。这个集合由 ``app.capabilities`` 回传，
   前端据此强制二次确认；新增付费动作必须同时更新这里和前端确认文案。
"""
from __future__ import annotations

import re
import sys
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from ... import __version__
from . import asset_export, max_link, model_gen
from .protocol import (
    EVENT_NAMES,
    CommandError,
    ensure_payload,
    envelope_job,
    envelope_ok,
    event,
    now_iso,
    pick_enum,
    pick_int,
    reject_unknown,
)

Handler = Callable[[Dict[str, Any]], Any]
Emitter = Callable[[str, Any], None]

# 与数据层共用同一份枚举，避免两处各写一套导致前端筛出空列表。
ASSET_TYPES = ("all", "rigged", "smart_mesh", "textured", "untextured")
ASSET_FILTERS = ("mine", "collected")
MAX_PAGE_SIZE = 20
JOB_HISTORY = 40
# 本地任务 ID 与 runtime/studio_tasks/<id>.json 的文件名同源。
_LOCAL_JOB_RE = re.compile(r"[0-9a-f]{32}")

# job handler 需要知道自己的 jobId 才能推进度；payload 是业务参数，不能塞进去。
_current_job = threading.local()


@dataclass(frozen=True)
class ActionSpec:
    handler: Handler
    slow: bool = False  # True 走 job 通道
    mutating: bool = False  # True 才可能产生付费/写操作
    paid: bool = False  # True 表示会消耗额度，前端必须二次确认
    # 同步校验：慢动作的参数必须在 dispatch 时就挡掉。否则「点了确认 → 立刻拿到
    # jobId → 2 秒后才报参数错」，用户会以为任务已经提交出去了。
    # 返回规范化后的 payload，handler 直接信任它。
    validate: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None


# ---- 资产服务 ------------------------------------------------------


class AssetsService:
    """只读资产来源：交给外部解释器的 worker 子进程，不在 Max 进程内直连 CDP。

    历史修正（2026-11-14 真机）：M2 初版在这里直接 ``create_readonly_studio_channel``，
    而 ``StudioBrowserTransport`` 需要 ``websocket-client``——Max 内嵌 Python 3.10 没有，
    于是 M2 在真机上必然落到 ``E_STUDIO_UNAVAILABLE``。既有架构本来就把 CDP 隔离在
    外部解释器里，见 ``studio_link`` 模块头注释。
    """

    def __init__(
        self,
        region: str = "",
        port: int = 9223,
        channel_factory: Optional[Callable[[], Any]] = None,
        python: str = "",
    ) -> None:
        # "" / "auto" => 按 CDP 实际打开的页面判定区域（配置键会漂移，不可信）
        self.region = region if region in ("cn", "ov") else ""
        self.port = int(port)
        self.python = python
        self._factory = channel_factory
        self._channel: Any = None
        self._lock = threading.Lock()

    def _get_channel(self) -> Any:
        with self._lock:
            if self._channel is not None:
                return self._channel
            if self._factory is not None:
                self._channel = self._factory()
                return self._channel
            from .studio_link import WorkerBridge

            self._channel = WorkerBridge(
                port=self.port, region=self.region, python=self.python
            )
            return self._channel

    def describe(self) -> Dict[str, Any]:
        channel = self._get_channel()
        describe = getattr(channel, "describe", None)
        return describe() if callable(describe) else {"kind": type(channel).__name__}

    def channel(self) -> Any:
        """给导出链路用的原始通道（``asset.export`` 系列的调用方需要直接 call）。"""
        return self._get_channel()

    def list_assets(
        self,
        offset: int,
        size: int,
        asset_type: str,
        asset_filter: str,
    ) -> Dict[str, Any]:
        channel = self._get_channel()
        try:
            reply = channel.call(
                "assets.list",
                {"offset": offset, "size": size, "type": asset_type, "asset_type": asset_filter},
            )
        except CommandError:
            raise
        except BaseException as exc:  # noqa: BLE001 - 数据层异常统一折成契约错误
            # StudioLinkError 自带 retryable：缺解释器是配置问题，重试无意义。
            raise CommandError(
                "E_STUDIO_UNAVAILABLE", _brief(exc),
                retryable=bool(getattr(exc, "retryable", True)),
            ) from None

        reply = reply if isinstance(reply, dict) else {}
        if not reply.get("ok"):
            raise _map_reply_error(reply)
        data = reply.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("projects"), list):
            raise CommandError(
                "E_STUDIO_UNAVAILABLE", "Studio 返回结构不符合预期", retryable=True
            )
        result = _normalize_assets(data, offset, size)
        # 实际用到的区域回给前端：配置键有两份且会漂移，界面只该显示真实值。
        region = getattr(channel, "last_region", "") or self.region
        if region:
            result["region"] = region
        return result


def _default_auth(port: int):
    """默认登录服务。``region=""`` => 按 CDP 上实际页面判定，不用配置值。

    配置键（studioRegion / studioSessionRegion）实测会互相矛盾，拿它当判据
    必然把国内站当国际站，登录表单就找不到。
    """
    from .auth import AuthService

    return AuthService(port=port)


def _brief(exc: BaseException) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    return text[:300]


def _job_detail(exc: BaseException) -> Dict[str, Any]:
    """把 studioJobId 结构化带回前端——超时后只能靠它「接回」，不能重新导出。"""
    job = getattr(exc, "studio_job", None) or {}
    job_id = job.get("id") if isinstance(job, dict) else None
    return {"studioJobId": job_id} if isinstance(job_id, str) and job_id else {}


def _map_reply_error(reply: Dict[str, Any]) -> CommandError:
    code = str(reply.get("error") or "unknown")
    # worker 子进程把异常折成 session_unavailable，原始原因在 message 里。
    detail = str(reply.get("message") or "").strip()
    if code == "session_unavailable":
        return CommandError(
            "E_STUDIO_UNAVAILABLE", detail or "Studio 会话不可用", retryable=True
        )
    if code == "invalid_command":
        return CommandError("E_BAD_PAYLOAD", detail or "命令参数不被接受")
    if code in ("authentication_or_permission_required", "not_logged_in"):
        return CommandError("E_NOT_LOGGED_IN", detail or "Studio 会话需要重新登录")
    if code == "wrong_region":
        return CommandError(
            "E_STUDIO_UNAVAILABLE", "当前 Studio 页面与所选区域不一致", retryable=True
        )
    if code in ("page_not_ready", "client_unavailable"):
        return CommandError("E_STUDIO_UNAVAILABLE", "Studio 页面尚未就绪", retryable=True)
    if code == "response_schema_changed":
        return CommandError(
            "E_STUDIO_UNAVAILABLE", "Studio 返回结构变化，需更新数据层脚本", retryable=True
        )
    # 官方提示词增强真机返回 400 / code=2005「提示词生成失败」。给用户一句能懂的
    # 话，而不是笼统的「Studio 调用失败」；前端据此保留原文不覆盖。
    if code == "request_failed" and reply.get("businessCode") == 2005:
        return CommandError(
            "E_STUDIO_UNAVAILABLE",
            "官方提示词增强服务暂不可用（提示词生成失败，错误 2005），原文未改动",
            retryable=True,
        )
    return CommandError("E_STUDIO_UNAVAILABLE", "Studio 调用失败：%s" % code, retryable=True)


def _normalize_assets(data: Dict[str, Any], offset: int, size: int) -> Dict[str, Any]:
    raw = data.get("projects") or []
    items: List[Dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        project_id = str(entry.get("project_id") or "")
        flags = entry.get("flags") if isinstance(entry.get("flags"), dict) else {}
        items.append(
            {
                "projectId": project_id,
                "shortId": project_id[:8],
                "name": str(entry.get("name") or "") or "(未命名)",
                "isOwner": entry.get("is_owner"),
                "status": str(entry.get("status") or ""),
                "type": str(entry.get("type") or ""),
                "rigType": str(entry.get("rig_type") or ""),
                "flags": {
                    "rigged": flags.get("rigged"),
                    "segmented": flags.get("segmented"),
                    "textured": flags.get("textured"),
                    "smartMesh": flags.get("smart_mesh"),
                },
            }
        )
    total = data.get("total")
    total = total if isinstance(total, int) and total >= 0 else None
    has_more = None if total is None else (offset + len(items)) < total
    return {
        "items": items,
        "offset": offset,
        "size": size,
        "total": total,
        "maxAssets": data.get("max_assets"),
        "hasMore": has_more,
        "source": "studio-session",
        "readOnly": True,
    }


# ---- 参数校验（慢动作在 dispatch 阶段同步跑） ----------------------


def _validate_project_id(payload: Dict[str, Any]) -> Dict[str, Any]:
    reject_unknown(payload, ("projectId",))
    project_id = payload.get("projectId")
    if not isinstance(project_id, str) or len(project_id.strip()) < 8:
        raise CommandError("E_BAD_PAYLOAD", "缺少有效的 projectId")
    return {"projectId": project_id.strip()}


def _validate_studio_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    reject_unknown(payload, ("studioJobId",))
    job_id = payload.get("studioJobId")
    if not isinstance(job_id, str) or not job_id.strip():
        raise CommandError("E_BAD_PAYLOAD", "缺少 studioJobId")
    return {"studioJobId": job_id.strip()}


def _validate_no_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    reject_unknown(payload, ())
    return {}


def _validate_local_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    """本地任务 ID 是 32 位十六进制（与磁盘上的任务文件名一致）。"""
    reject_unknown(payload, ("localJobId",))
    job_id = payload.get("localJobId")
    if not isinstance(job_id, str) or not _LOCAL_JOB_RE.fullmatch(job_id.strip()):
        raise CommandError("E_BAD_PAYLOAD", "缺少有效的本地任务 ID")
    return {"localJobId": job_id.strip()}


def _validate_generate(payload: Dict[str, Any]) -> Dict[str, Any]:
    """把前端的 camelCase 翻成数据层的 snake_case body。

    这些校验必须在 dispatch 阶段同步跑：慢动作晚几秒才报「提示词为空」，
    用户会以为任务已经提交出去了。
    """
    reject_unknown(
        payload, ("prompt", "modelVersion", "faceLimit", "texture", "quad", "geometryQuality")
    )
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise CommandError("E_BAD_PAYLOAD", "请先输入模型描述")
    prompt = prompt.strip()
    if len(prompt) > 1024:
        raise CommandError("E_BAD_PAYLOAD", "模型描述不能超过 1024 字（当前 %d）" % len(prompt))
    version = pick_enum(
        payload, "modelVersion", model_gen.MODEL_VERSIONS, model_gen.DEFAULT_MODEL_VERSION
    )
    body: Dict[str, Any] = {
        "prompt": prompt,
        "model_version": version,
        "face_limit": pick_int(payload, "faceLimit", 0, 1_500_000, 0),
    }
    for key in ("texture", "quad"):
        if key in payload:
            if not isinstance(payload[key], bool):
                raise CommandError("E_BAD_PAYLOAD", "%s 必须是布尔值" % key)
            body[key] = payload[key]
    if version.startswith("Nexus-v1") and body.get("quad"):
        raise CommandError("E_BAD_PAYLOAD", "P1 不支持四边面（quad）")
    if version == "v3.1-20260211" and "geometryQuality" in payload:
        body["geometry_quality"] = pick_enum(
            payload, "geometryQuality", ("standard", "detailed"), "standard"
        )
    return body


def _validate_prompt_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """提示词增强走 job 通道，参数必须在 dispatch 时同步挡掉。"""
    reject_unknown(payload, ("prompt",))
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise CommandError("E_BAD_PAYLOAD", "请先输入模型描述")
    clean = prompt.strip()
    if len(clean) > 1024:
        raise CommandError("E_BAD_PAYLOAD", "模型描述不能超过 1024 字")
    return {"prompt": clean}


def _validate_phone_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """手机号必须在这里挡住：慢动作晚两秒报格式错，用户会以为短信已经发出去了。"""
    reject_unknown(payload, ("phone",))
    phone = payload.get("phone")
    if not isinstance(phone, str) or len(phone) > 32:
        raise CommandError("E_BAD_PAYLOAD", "缺少有效的手机号")
    from ...login_scripts import validate_phone

    try:
        return {"phone": validate_phone(phone)}
    except ValueError:
        raise CommandError("E_BAD_PAYLOAD", "手机号格式不正确（需 11 位大陆手机号）") from None


def _validate_code_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    reject_unknown(payload, ("code",))
    code = payload.get("code")
    if not isinstance(code, str) or len(code) > 16:
        raise CommandError("E_BAD_PAYLOAD", "缺少验证码")
    from ...login_scripts import validate_code

    try:
        return {"code": validate_code(code)}
    except ValueError:
        raise CommandError("E_BAD_PAYLOAD", "验证码必须是 6 位数字") from None


# ---- 路由 ----------------------------------------------------------


class CommandRouter:
    def __init__(
        self,
        service: Any = None,
        region: str = "cn",
        backend: str = "web",
        emit: Optional[Emitter] = None,
        runner: Optional[Callable[[Callable[[], None]], None]] = None,
        auth: Any = None,
        port: int = 9223,
    ) -> None:
        self._service = service
        self._region = region
        self._backend = backend
        self._emit = emit or (lambda name, payload: None)
        self._runner = runner or _run_in_thread
        self._started_at = time.time()
        self._lock = threading.Lock()
        self._jobs: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
        self.last_action = ""
        self.last_thread = ""
        self.last_event = ""
        self.call_count = 0
        self._handlers: Dict[str, ActionSpec] = {}
        self._auth = auth if auth is not None else _default_auth(port)
        self._register("app.ping", self._app_ping)
        self._register("app.capabilities", self._app_capabilities)
        self._register("app.job", self._app_job)
        self._register("assets.list", self._assets_list, slow=True)
        # 官方免费 GET；服务端当前可能不可用（真机 400/2005），失败时前端保留原文。
        self._register("prompt.enhance", self._prompt_enhance, slow=True,
                       validate=_validate_prompt_payload)
        # M3a：导出 → 下载 → 导入 Max。导出是唯一会花钱的动作（Studio 侧建真实导出任务）。
        self._register("asset.export", self._asset_export, slow=True, mutating=True,
                       paid=True, validate=_validate_project_id)
        self._register("asset.resume", self._asset_resume, slow=True, mutating=True,
                       paid=True, validate=_validate_studio_job)
        # 导入必须同步：pymxs 只能在主线程碰场景，丢进 job 线程会随机崩 Max。
        self._register("asset.import", self._asset_import, slow=False, mutating=True)
        # M3b：文生模型。提交与等待刻意拆开——生成要几分钟，让一个 job 挂着等
        # 会把「面板关了任务就丢了」写进架构。前端轮询 model.status，任务记录在
        # Studio 侧落盘，重开面板用 model.jobs 找回来。
        self._register("model.generate", self._model_generate, slow=True, mutating=True,
                       paid=True, validate=_validate_generate)
        self._register("model.status", self._model_status, slow=True,
                       validate=_validate_local_job)
        self._register("model.jobs", self._model_jobs, slow=True,
                       validate=_validate_no_payload)
        # 生成成功的模型还要再导出一次，那是第二个付费动作，必须单独确认。
        self._register("model.export", self._model_export, slow=True, mutating=True,
                       paid=True, validate=_validate_local_job)
        # M3c：面板内登录。全部走 job 通道——ensure 可能拉起浏览器（最长 12s），
        # verify 要等登录态落地（最长 9s），都不能占 Qt 主线程。
        # 登录动作不算 mutating：它不写资产、不碰场景，只是改变会话状态。
        # 把它们塞进 mutating 会让前端弹"写操作确认"，而登录本来就不该再确认一次。
        self._register("auth.state", self._auth_state, slow=True, validate=_validate_no_payload)
        self._register("auth.begin", self._auth_begin, slow=True,
                       validate=_validate_no_payload)
        self._register("auth.send_code", self._auth_send_code, slow=True,
                       validate=_validate_phone_payload)
        self._register("auth.verify", self._auth_verify, slow=True,
                       validate=_validate_code_payload)
        # 显示窗口是 ctypes 调用，毫秒级，不必绕 job。
        self._register("auth.reveal", self._auth_reveal, slow=False,
                       validate=_validate_no_payload)

    # ---- registry -------------------------------------------------

    def set_emitter(self, emit: Optional[Emitter]) -> None:
        """允许容器（Qt 面板）在路由构造之后接管事件出口。"""
        self._emit = emit or (lambda name, payload: None)

    def _register(self, action: str, handler: Handler, slow: bool = False,
                  mutating: bool = False, paid: bool = False,
                  validate: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None) -> None:
        self._handlers[action] = ActionSpec(
            handler=handler, slow=slow, mutating=mutating, paid=paid, validate=validate
        )

    @property
    def actions(self) -> List[str]:
        return sorted(self._handlers)

    @property
    def mutating_actions(self) -> List[str]:
        return sorted(a for a, spec in self._handlers.items() if spec.mutating)

    @property
    def paid_actions(self) -> List[str]:
        """会消耗额度的动作。前端必须对这些逐个二次确认。"""
        return sorted(a for a, spec in self._handlers.items() if spec.paid)

    # ---- dispatch -------------------------------------------------

    def dispatch(self, action: Any, payload: Any = None) -> Dict[str, Any]:
        """永不抛异常：任何失败都折成错误信封，保证 JS 侧总能拿到结构。"""
        self.call_count += 1
        self.last_action = str(action or "").strip()
        self.last_thread = "%s#%s" % (
            threading.current_thread().name,
            threading.get_ident(),
        )
        try:
            spec = self._handlers.get(self.last_action)
            if spec is None:
                raise CommandError("E_BAD_ACTION", "不支持的 action: %r" % self.last_action)
            data = ensure_payload(payload)
            if spec.validate is not None:
                data = spec.validate(data)
            if not spec.slow:
                return envelope_ok(spec.handler(data))
            job_id = self._new_job(self.last_action)
            self._runner(lambda: self._run_job(job_id, self.last_action, spec, data))
            return envelope_job(job_id, action=self.last_action)
        except CommandError as exc:
            return exc.to_envelope()
        except BaseException as exc:  # noqa: BLE001 - 契约要求兜住一切
            return {
                "ok": False,
                "error": {
                    "code": "E_INTERNAL",
                    "message": str(exc)[:500],
                    "retryable": False,
                },
            }

    # ---- job 通道 -------------------------------------------------

    def _new_job(self, action: str) -> str:
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._jobs[job_id] = {
                "jobId": job_id,
                "action": action,
                "state": "queued",
                "queuedAt": now_iso(),
                "thread": "",
            }
            while len(self._jobs) > JOB_HISTORY:
                self._jobs.popitem(last=False)
        return job_id

    def _run_job(self, job_id: str, action: str, spec: ActionSpec,
                 payload: Dict[str, Any]) -> None:
        record = self._jobs.get(job_id)
        if record is not None:
            record["state"] = "running"
            record["thread"] = "%s#%s" % (
                threading.current_thread().name,
                threading.get_ident(),
            )
        try:
            _current_job.id = job_id
            data = spec.handler(payload)
        except CommandError as exc:
            self._finish_job(job_id, action, record, error=exc.to_envelope()["error"])
            return
        except BaseException as exc:  # noqa: BLE001
            self._finish_job(
                job_id,
                action,
                record,
                error={"code": "E_INTERNAL", "message": str(exc)[:500], "retryable": False},
            )
            return
        finally:
            _current_job.id = None
        self._finish_job(job_id, action, record, data=data)

    def _job_progress(self, payload: Dict[str, Any]) -> None:
        """job 内部回报进度 → ``job.progress`` 事件（前端按 jobId 挂监听）。"""
        job_id = getattr(_current_job, "id", None)
        if not job_id:
            return
        self._emit_event("job.progress", {"jobId": job_id, **dict(payload or {})})

    def _finish_job(self, job_id: str, action: str, record: Optional[Dict[str, Any]],
                    data: Any = None, error: Optional[Dict[str, Any]] = None) -> None:
        state = "failed" if error else "done"
        if record is not None:
            record["state"] = state
            record["finishedAt"] = now_iso()
            if error:
                record["error"] = error
        if error:
            self._emit_event(
                "job.error",
                {"jobId": job_id, "action": action, "error": error},
            )
        else:
            self._emit_event("job.result", {"jobId": job_id, "action": action, "data": data})

    def _emit_event(self, name: str, payload: Any) -> None:
        try:
            self.last_event = name
            self._emit(name, payload)
        except BaseException as exc:  # noqa: BLE001 - 推送失败不能影响业务结果
            print("[TripoMaxAI][web] 事件推送失败 %s: %s" % (name, exc))

    def job_state(self, job_id: str) -> Dict[str, Any]:
        record = self._jobs.get(job_id)
        if record is None:
            raise CommandError("E_BAD_PAYLOAD", "未知的 jobId: %s" % job_id)
        return dict(record)

    # ---- handlers -------------------------------------------------

    def _app_ping(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "pong": True,
            "hostTime": now_iso(),
            "python": sys.version.split()[0],
            "thread": self.last_thread,
            "uptimeSec": round(time.time() - self._started_at, 1),
            "calls": self.call_count,
            "jobs": len(self._jobs),
        }

    def _app_capabilities(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "version": __version__ + "-m3b",
            "backend": self._backend,
            "region": self._region,
            "maxVersion": self._max_version(),
            "actions": self.actions,
            "mutating": self.mutating_actions,
            "events": sorted(EVENT_NAMES),
            "features": {
                "handshake": "ready-counter",
                "dockMarginsPx": 8,
                "nativePanelFallback": True,
                "dataLayer": "studio-headless-session",
                "jobs": True,
                "assetPaging": {"defaultSize": 12, "maxSize": MAX_PAGE_SIZE},
                # 导出会真实消耗额度：前端必须逐个确认，不能静默调用。
                "paidActions": self.paid_actions,
                "importToMax": "asset.import",
                # 面板内登录：浏览器由插件在后台静默拉起，失败才弹窗。
                # 只有国内站有可代填的手机号+验证码表单，国际站走人工窗口。
                "login": {
                    "actions": [
                        "auth.state", "auth.begin", "auth.send_code",
                        "auth.verify", "auth.reveal",
                    ],
                    "autoRegions": ["cn"],
                    "identity": {"cn": "phone", "ov": "email"},
                    "background": True,
                },
                # 生成：提交与等待分离（生成要几分钟，且任务在 Studio 侧落盘）。
                # 前端每隔 pollSeconds 调一次 model.status，关面板不会丢任务。
                "generation": {
                    "actions": [
                        "model.generate", "model.status", "model.jobs", "model.export",
                    ],
                    "submitAction": "model.generate",
                    "statusAction": "model.status",
                    "exportAction": "model.export",
                    "importAction": "asset.import",
                    "versions": list(model_gen.MODEL_VERSIONS),
                    "labels": dict(model_gen.MODEL_VERSION_LABELS),
                    "defaultVersion": model_gen.DEFAULT_MODEL_VERSION,
                    "pollSeconds": 3,
                    "durableJobs": True,
                    "regions": ["cn"],
                },
            },
        }

    def _app_job(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        job_id = payload.get("jobId")
        if not isinstance(job_id, str) or not job_id:
            raise CommandError("E_BAD_PAYLOAD", "缺少 jobId")
        return self.job_state(job_id)

    def _assets_list(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        reject_unknown(payload, ("offset", "size", "assetType", "assetFilter"))
        offset = pick_int(payload, "offset", 0, 1_000_000, 0)
        size = pick_int(payload, "size", 1, MAX_PAGE_SIZE, 12)
        asset_type = pick_enum(payload, "assetType", ASSET_TYPES, "all")
        asset_filter = pick_enum(payload, "assetFilter", ASSET_FILTERS, "mine")
        service = self._service
        if service is None:
            raise CommandError(
                "E_NOT_LOGGED_IN", "没有可用的 Studio 会话：先在 Studio 模式登录"
            )
        result = service.list_assets(
            offset=offset, size=size, asset_type=asset_type, asset_filter=asset_filter
        )
        if not isinstance(result, dict):
            raise CommandError("E_INTERNAL", "资产服务返回了非对象结果")
        result.setdefault("requestedAt", now_iso())
        return result

    def _prompt_enhance(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """调用官方免费提示词增强。失败一律上抛，前端不覆盖原文。"""
        channel = self._require_service().channel()
        try:
            reply = channel.call("prompt.enhance", {"prompt": payload["prompt"]})
        except CommandError:
            raise
        except BaseException as exc:  # noqa: BLE001 - 数据层异常统一折成契约错误
            raise CommandError(
                "E_STUDIO_UNAVAILABLE", _brief(exc),
                retryable=bool(getattr(exc, "retryable", True)),
            ) from None
        reply = reply if isinstance(reply, dict) else {}
        if not reply.get("ok"):
            raise _map_reply_error(reply)
        data = reply.get("data")
        text = data.get("prompt") if isinstance(data, dict) else None
        if not isinstance(text, str) or not text.strip():
            raise CommandError(
                "E_STUDIO_UNAVAILABLE", "提示词增强未返回文本，原文未改动", retryable=True
            )
        return {"prompt": text.strip()[:1024]}

    # ---- M3a：导出 → 下载 → 导入 Max ------------------------------

    def _require_service(self) -> Any:
        if self._service is None:
            raise CommandError(
                "E_NOT_LOGGED_IN", "没有可用的 Studio 会话：先在 Studio 模式登录"
            )
        return self._service

    def _asset_export(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """提交一次真实导出并下载。**前端必须先拿到用户确认才能调用。**"""
        channel = self._require_service().channel()
        try:
            return asset_export.export_and_download(
                channel, payload["projectId"], on_progress=self._job_progress
            )
        except asset_export.ExportError as exc:
            raise CommandError(
                exc.code, str(exc), retryable=exc.retryable, detail=_job_detail(exc)
            ) from None
        except BaseException as exc:  # noqa: BLE001 - 子进程/网络异常统一折成契约错误
            raise CommandError(
                "E_STUDIO_UNAVAILABLE",
                _brief(exc),
                retryable=bool(getattr(exc, "retryable", True)),
            ) from None

    def _asset_resume(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """接回一条已提交过的导出（超时/关面板后继续下载），**不会再次提交**。"""
        channel = self._require_service().channel()
        try:
            return asset_export.resume_export(
                channel, payload["studioJobId"], on_progress=self._job_progress
            )
        except asset_export.ExportError as exc:
            raise CommandError(
                exc.code, str(exc), retryable=exc.retryable, detail=_job_detail(exc)
            ) from None
        except BaseException as exc:  # noqa: BLE001
            raise CommandError(
                "E_STUDIO_UNAVAILABLE",
                _brief(exc),
                retryable=bool(getattr(exc, "retryable", True)),
            ) from None

    def _asset_import(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """把下载好的文件导入场景。同步：pymxs 只能主线程。"""
        reject_unknown(payload, ("path", "animation"))
        if threading.current_thread() is not threading.main_thread():
            # 正常路径不会走到这里（回调落在 Qt 主线程）。真走到了宁可失败，
            # 也不能在后台线程碰 pymxs —— 那是随机崩 Max。
            raise CommandError("E_INTERNAL", "导入 Max 必须在主线程执行")
        animation = payload.get("animation", False)
        if not isinstance(animation, bool):
            raise CommandError("E_BAD_PAYLOAD", "animation 必须是布尔值")
        try:
            return max_link.import_model(payload.get("path"), animation)
        except max_link.MaxImportError as exc:
            raise CommandError(exc.code, str(exc)) from None

    # ---- M3c：面板内登录 ------------------------------------------

    def _auth_call(self, method: str, *args: Any) -> Dict[str, Any]:
        """把 AuthError 折成契约错误。

        **不设 retryable**：登录动作重试等于二次发码/二次提交，站点会按风控
        处理（``login_relay.NO_AUTO_RETRY``）。前端只给「重新填写」，不给「重试」。
        """
        from .auth import AuthError

        try:
            return getattr(self._auth, method)(*args)
        except AuthError as exc:
            raise CommandError(
                exc.code, exc.message, retryable=False, detail=exc.detail
            ) from None

    def _auth_state(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        reject_unknown(payload, ())
        return self._auth_call("state")

    def _auth_begin(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        reject_unknown(payload, ())
        return self._auth_call("begin")

    def _auth_send_code(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        reject_unknown(payload, ("phone",))
        phone = payload.get("phone")
        if not isinstance(phone, str) or not phone.strip() or len(phone) > 32:
            raise CommandError("E_BAD_PAYLOAD", "缺少有效的手机号")
        return self._auth_call("send_code", phone)

    def _auth_verify(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        reject_unknown(payload, ("code",))
        code = payload.get("code")
        if not isinstance(code, str) or not code.strip() or len(code) > 16:
            raise CommandError("E_BAD_PAYLOAD", "缺少验证码")
        return self._auth_call("verify", code)

    def _auth_reveal(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        reject_unknown(payload, ())
        return self._auth_call("reveal")

    # ---- M3b：文生模型 --------------------------------------------

    def _model_call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        """统一把 GenerateError 折成契约错误。

        **不设 retryable**：生成/导出都是付费动作，重试等于第二次提交。传输层
        暂时不可用（E_STUDIO_UNAVAILABLE）是例外，它发生在提交之前，重试安全。
        """
        channel = self._require_service().channel()
        try:
            return getattr(model_gen, method)(channel, *args, **kwargs)
        except model_gen.GenerateError as exc:
            raise CommandError(
                exc.code, str(exc), retryable=exc.retryable,
                detail=model_gen.local_job_detail(exc),
            ) from None
        except BaseException as exc:  # noqa: BLE001
            raise CommandError(
                "E_STUDIO_UNAVAILABLE",
                _brief(exc),
                retryable=bool(getattr(exc, "retryable", True)),
            ) from None

    def _model_generate(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """提交一次生成。**前端必须先拿到用户确认才能调用。**"""
        return self._model_call("submit", payload, on_progress=self._job_progress)

    def _model_status(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._model_call("status", payload["localJobId"])

    def _model_jobs(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        jobs = self._model_call("list_jobs", 20)
        return {"jobs": jobs, "versions": list(model_gen.MODEL_VERSIONS)}

    def _model_export(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """生成成功后导出并下载。**第二个付费动作，同样要单独确认。**"""
        return self._model_call(
            "export_model", payload["localJobId"], on_progress=self._job_progress
        )

    def _max_version(self):
        try:
            from pymxs import runtime as rt

            return str(rt.maxVersion())
        except BaseException:
            return None


def _run_in_thread(task: Callable[[], None]) -> None:
    thread = threading.Thread(
        target=task, name="TripoMaxAIJob", daemon=True
    )
    thread.start()


def make_event(name: str, payload: Any = None) -> Dict[str, Any]:
    """给外部调用方留的便捷入口（panel 推事件时复用同一形状）。"""
    return event(name, payload)
