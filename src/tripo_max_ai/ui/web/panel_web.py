"""Web 面板容器：QDockWidget + 8px Qt 容器 + auroraview QtWebView。

三条硬约束（均来自真机探针，改动前先读 docs/BRANCH-ROUTES.md 第 3 节）：
1. 必须留 8px 边距，禁止 dock.setWidget(webview) 裸放（P6）。
2. bind_api 必须在页面 JS 活着之后调用，就绪判据是 /ready 计数，
   绝不用 QtWebView.loadFinished 信号（P3，实测不送达）。
3. WebView2 用户数据目录必须独立，否则 0x8007139F（P3）。
"""
from __future__ import annotations

import io
import json
import os
import time
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import quote

from auroraview import QtWebView
from qtpy import QtCore, QtWidgets

from .asset_server import AssetServer
from .commands import AssetsService, CommandRouter

PANEL_TITLE = "TripoMaxAI (Web M0)"
# M5 切换为主面板时改为 TripoMaxAI_Dock（与原生面板同名，二者互斥）
OBJECT_NAME = "TripoMaxAI_WebDock"
POLL_MS = 120
READY_TIMEOUT_MS = 8000
# job 结果从 worker 线程回推时，经 Qt 队列连接落到主线程再 eval_js（M1）
_EMIT_JS = "window.__tripo && window.__tripo.emit && window.__tripo.emit(%s, %s)"

_HOST_READY_JS = "window.__tripo && window.__tripo.hostReady && window.__tripo.hostReady()"


def _local_appdata() -> Path:
    raw = os.environ.get("LOCALAPPDATA")
    return Path(raw) if raw else Path.home() / "AppData" / "Local"


def status_path() -> Path:
    override = os.environ.get("TRIPOMAX_STATUS_FILE")
    if override:
        return Path(override)
    return _local_appdata() / "TripoMaxAI" / "web-panel-status.json"


def udf_path() -> Path:
    return _local_appdata() / "TripoMaxAI" / "WebView2" / ("dock-%d" % os.getpid())


class _HostApi:
    """bind_api 暴露给 JS 的对象。方法会被 auroraview 按 kwargs 解包调用。"""

    def __init__(self, panel: "WebPanel") -> None:
        self._panel = panel

    def invoke(self, action: str = "", payload: Optional[Dict[str, Any]] = None, **_kwargs):
        return self._panel.dispatch(action, payload)


class _EventBus(QtCore.QObject):
    """worker 线程 → Qt 主线程的单向通道。

    job 结果在 TripoMaxAIJob 线程里产生，而 eval_js 只能在主线程调；
    信号用 QueuedConnection 自动跨线程投递，这里不直接碰 webview。
    """

    # qtpy 统一为 Signal：PySide2（Max 内）与 PyQt5（Max 外）都可用，
    # 不要写 pyqtSignal，PySide2 下没有这个名字。
    event = QtCore.Signal(str, object)


def _studio_prefs() -> Dict[str, Any]:
    """复用原生面板的 QSettings，保证 web 面板与 Studio 模式看同一个会话。"""
    prefs = {"region": "cn", "port": 9223}
    try:
        settings = QtCore.QSettings("TripoMaxAI", "Workspace")
        region = str(settings.value("studioSessionRegion", "cn") or "cn")
        if region in ("cn", "ov"):
            prefs["region"] = region
        prefs["port"] = int(settings.value("studioSessionPort", 9223) or 9223)
    except BaseException as exc:  # noqa: BLE001 - 读不到就用默认值，面板不该因此起不来
        print("[TripoMaxAI][web] 读取 Studio 偏好失败: %s" % exc)
    return prefs



class WebPanel(QtWidgets.QDockWidget):
    def __init__(
        self,
        parent: QtWidgets.QWidget,
        router: Optional[CommandRouter] = None,
        dev_url: Optional[str] = None,
    ) -> None:
        super().__init__(PANEL_TITLE, parent)
        self.setObjectName(OBJECT_NAME)
        self.setAllowedAreas(QtCore.Qt.AllDockWidgetAreas)

        self._prefs = _studio_prefs()
        self._bus = _EventBus()
        self._bus.event.connect(self._push_event, QtCore.Qt.QueuedConnection)
        if router is not None:
            self._service = None
        else:
            # region="" => 区域由 CDP 上实际打开的页面判定。QSettings 里
            # studioRegion 与 studioSessionRegion 会不一致（真机实测 ov / cn），
            # 拿配置当判据必然指向错误的域名。
            self._service = AssetsService(region="", port=self._prefs["port"])
        self._router = router or CommandRouter(
            service=self._service,
            region=self._prefs["region"],
            emit=self._emit_event,
            port=self._prefs["port"],
        )
        if router is not None and hasattr(router, "set_emitter"):
            router.set_emitter(self._emit_event)
        self._dev_url = (dev_url or os.environ.get("TRIPOMAX_WEB_URL") or "").strip()
        self._boot = uuid.uuid4().hex
        self._bound = 0
        self._disposed = False
        self._started = time.time()
        self._dist = Path(__file__).with_name("dist")

        self._status: Dict[str, Any] = {
            "probe": "web_panel_m0",
            "boot": self._boot,
            "createdAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "assetUrl": "",
            "devUrl": self._dev_url,
            "distExists": False,
            "readyHits": 0,
            "bindCount": 0,
            "hostReadySent": False,
            "capabilitiesAck": False,
            "callbackThread": "",
            "lastAction": "",
            "lastEvent": "",
            "region": self._prefs["region"],
            "studioPort": self._prefs["port"],
            "actions": self._router.actions,
            "stages": {},
            "errors": [],
            "recentJobErrors": [],
            "lastProgress": None,
        }

        self._server = AssetServer(self._dist, boot=self._boot)
        url = self._prepare()
        self._build(url)

        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        QtCore.QTimer.singleShot(READY_TIMEOUT_MS, self._on_timeout)
        self._flush()

    # ---- setup ----------------------------------------------------

    def _prepare(self) -> str:
        base = self._server.start()
        exists = (self._dist / "index.html").is_file()
        self._status["assetUrl"] = base
        self._status["distExists"] = exists
        self._stage("asset_server", url=base, distExists=exists)
        if self._dev_url:
            sep = "&" if "?" in self._dev_url else "?"
            return "%s%sboot=%s&ready=%s" % (
                self._dev_url,
                sep,
                self._boot,
                quote(base, safe=""),
            )
        return "%s/?boot=%s" % (base, self._boot)

    def _build(self, url: str) -> None:
        container = QtWidgets.QWidget(self)
        layout = QtWidgets.QVBoxLayout(container)
        # 8px 事件区：让出 dock 的 resize 手柄，禁止改成 0
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(0)

        udf = udf_path()
        udf.mkdir(parents=True, exist_ok=True)
        self._container = container
        self.webview = QtWebView(
            parent=container,
            title=PANEL_TITLE,
            width=520,
            height=760,
            url=url,
            data_directory=str(udf),
        )
        layout.addWidget(self.webview)
        self.setWidget(container)
        self._stage("webview", url=url, udf=str(udf))

    # ---- handshake ------------------------------------------------

    def _tick(self) -> None:
        if self._disposed:
            return
        hits = self._server.ready_count
        if hits > self._bound:
            self._bound = hits
            self._status["readyHits"] = hits
            self._bind(hits)

    def _bind(self, hits: int) -> None:
        try:
            # R-01（2026-11-14 真机 + 探针 r01-rebind 实证）：auroraview 的
            # bind_api 对 namespace 幂等（allow_rebind 默认 False），页面刷新
            # 后再调会被静默跳过，JS 侧 api.* 全部丢失 → E_BRIDGE_MISSING。
            # QtWebView 包装层不透传 allow_rebind，必须直通核心层强制重绑。
            core = getattr(self.webview, "_webview", None)
            mode = "wrapper"
            bound = False
            if core is not None and hasattr(core, "bind_api"):
                try:
                    core.bind_api(_HostApi(self), "api", allow_rebind=True)
                    mode = "core:allow_rebind"
                    bound = True
                except TypeError:
                    bound = False
            if not bound:
                self.webview.bind_api(_HostApi(self))
            self._status["bindCount"] = self._bound
            self._stage("bind_api", readyHits=hits, bindCount=self._bound, mode=mode)
            self._flush()
            QtCore.QTimer.singleShot(150, self._notify_host_ready)
        except BaseException as exc:  # noqa: BLE001
            self._error("bind_api", exc)

    def _notify_host_ready(self) -> None:
        if self._disposed:
            return
        try:
            self.webview.eval_js(_HOST_READY_JS)
            self._status["hostReadySent"] = True
            self._stage("host_ready_sent")
            self._flush()
        except BaseException as exc:  # noqa: BLE001
            self._error("host_ready", exc)

    def _on_timeout(self) -> None:
        if self._disposed or self._bound > 0:
            return
        message = "8 秒内未收到 /ready 回报：前端产物缺失或脚本报错"
        self._stage("ready_timeout", fatal=True, message=message)
        self._error("ready_timeout", RuntimeError(message))
        try:
            self.webview.load_url("%s/__diag?reason=ready_timeout" % self._server.url)
        except BaseException:
            pass

    # ---- command dispatch -----------------------------------------

    def dispatch(self, action: str, payload: Optional[Dict[str, Any]] = None):
        envelope = self._router.dispatch(action, payload)
        self._status["lastAction"] = self._router.last_action
        self._status["callbackThread"] = self._router.last_thread
        if envelope.get("jobId"):
            self._status["lastJobId"] = envelope["jobId"]
            self._stage("job_queued", jobId=envelope["jobId"], action=self._router.last_action)
        if action == "app.capabilities" and envelope.get("ok"):
            self._status["capabilitiesAck"] = True
            self._stage("capabilities_ack", thread=self._router.last_thread)
        if action.startswith("auth.") and envelope.get("ok"):
            # 只记阶段，不记手机号/验证码——那两个值本来就不会回到这一层。
            data = envelope.get("data") or {}
            if isinstance(data, dict):
                self._status["auth"] = {
                    "stage": data.get("stage"),
                    "region": data.get("region"),
                    "loggedIn": data.get("loggedIn"),
                    "at": datetime.now(timezone.utc).astimezone().isoformat(
                        timespec="seconds"
                    ),
                }
                self._stage("auth_" + str(data.get("stage") or "unknown"))
        if not envelope.get("ok"):
            err = envelope.get("error") or {}
            self._error(
                "action_failed",
                RuntimeError("%s: %s" % (err.get("code"), err.get("message"))),
            )
        self._flush()
        return envelope

    # ---- 事件通道（M1）--------------------------------------------

    def _emit_event(self, name: str, payload: Any) -> None:
        """可从任意线程调用：只发信号，真正的 JS 推送在主线程做。"""
        self._bus.event.emit(str(name), payload)

    def _push_event(self, name: str, payload: Any) -> None:
        if self._disposed:
            return
        try:
            script = _EMIT_JS % (
                json.dumps(name, ensure_ascii=True),
                json.dumps(payload, ensure_ascii=True, default=str),
            )
            self.webview.eval_js(script)
            if name == "job.progress":
                # 进度事件每 2s 一条，写盘会白刷状态文件；只更新内存里的最近进度。
                self._status["lastProgress"] = payload
                return
            self._status["lastEvent"] = name
            if name in ("job.result", "job.error"):
                job_id = (payload or {}).get("jobId") if isinstance(payload, dict) else None
                self._jobs_done = getattr(self, "_jobs_done", 0) + 1
                self._status["jobsDone"] = self._jobs_done
                if job_id:
                    try:
                        self._status["lastJob"] = self._router.job_state(str(job_id))
                    except BaseException:
                        self._status["lastJob"] = {"jobId": str(job_id), "state": "unknown"}
                if name == "job.error" and isinstance(payload, dict):
                    # 只留 lastJob 不够：用户连点几次就只能看到最后一次。
                    errors = self._status.setdefault("recentJobErrors", [])
                    errors.append(
                        {
                            "at": datetime.now(timezone.utc).astimezone().isoformat(
                                timespec="seconds"
                            ),
                            "action": payload.get("action"),
                            "code": (payload.get("error") or {}).get("code"),
                            "message": (payload.get("error") or {}).get("message"),
                        }
                    )
                    del errors[:-5]
            self._stage("event_pushed", name=name)
            self._flush()
        except BaseException as exc:  # noqa: BLE001
            self._error("event_push", exc)

    # ---- lifecycle ------------------------------------------------

    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        try:
            self._timer.stop()
        except BaseException:
            pass
        self._server.stop()
        self._stage("disposed", livedSec=round(time.time() - self._started, 1))
        self._flush()

    # ---- status file ----------------------------------------------

    def _stage(self, stage_name: str, fatal: bool = False, **data: Any) -> None:
        # 形参不能叫 name：调用方常带 name=... 的业务数据（事件名），会撞名。
        self._status["stages"][stage_name] = {
            "at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "ok": not fatal,
            **data,
        }

    def _error(self, stage: str, exc: BaseException) -> None:
        self._status["stages"][stage] = {
            "at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "ok": False,
            "error": str(exc)[:500],
            "traceback": traceback.format_exc()[-1200:],
        }
        self._status["errors"].append("%s: %s" % (stage, str(exc)[:300]))
        self._flush()
        print("[TripoMaxAI][web] %s failed: %s" % (stage, exc))

    def _flush(self) -> None:
        target = status_path()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(self._status, ensure_ascii=False, indent=2)
            with io.open(str(target), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(payload)
        except BaseException as exc:  # noqa: BLE001
            print("[TripoMaxAI][web] 状态文件写入失败: %s" % exc)


def create_web_panel(
    parent: QtWidgets.QWidget,
    router: Optional[CommandRouter] = None,
    dev_url: Optional[str] = None,
    dock_area: Optional[int] = None,
) -> WebPanel:
    panel = WebPanel(parent, router=router, dev_url=dev_url)
    area = QtCore.Qt.RightDockWidgetArea if dock_area is None else dock_area
    parent.addDockWidget(area, panel)
    panel.show()
    return panel
