"""面板内登录：把 Studio 登录收进面板，默认在后台静默完成。

三条不可放宽的边界（继承 0.6.2 的既有约定，见 ``login_relay`` / ``login_scripts``）：

1. **插件从不调用登录接口**。手机号/验证码只作为 CDP 参数写进官网页面自己的
   输入框，发码、校验、签名、CSRF 全部留在官网。本模块不拼任何 JS 源码。
2. **凭据不落盘**。``phone`` / ``code`` 只做格式校验后立刻交给 CDP，不写状态
   文件、不进日志、不进异常消息。
3. **失败即转人工**。DOM 结构不符、站点拒绝、验证码过期，一律把浏览器窗口
   显示出来并停止自动尝试；不自动重发、不自动重提（``NO_AUTO_RETRY``）。

**为什么不在面板里内嵌 studio 网页**：面板内核是 Chromium 83 的 QtWebEngine，
跑不动 studio 的 Nuxt 前端；更致命的是登录态留在面板内核里，而外部 worker 的
CDP 连的是另一个浏览器实例——等于还要搬运一次 cookie，比现在还脆。让插件
自己管理那个 Edge（持久 profile、隐藏窗口、anti-throttle），用户不感知，
是唯一自洽的做法。

**隐藏窗口的前提**（``studio_session_bootstrap`` 已实现，不得去掉）：
``ANTI_THROTTLE_FLAGS`` + 持久 profile + 记录 PID。缺任何一项，隐藏的 Edge 会被
Chromium 按分钟级节流，验证码提交后登录态迟迟不落，看起来像"登录没反应"。
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from .protocol import now_iso

# 前端状态机的合法 stage：面板只认这几个，别在别处新造字符串。
STAGE_NEED_BROWSER = "need_browser"
STAGE_NEED_PHONE = "need_phone"
STAGE_CODE_SENT = "code_sent"
STAGE_LOGGED_IN = "logged_in"
STAGE_MANUAL = "manual"

# 验证码提交后等登录态落地的上限。页面会整页跳转，CDP 目标短暂消失是正常的。
VERIFY_WAIT_SECONDS = 9.0
VERIFY_POLL_SECONDS = 0.8
# 刚启动的浏览器还在加载工作台：这段时间 assets 接口会报 session_unavailable，
# 表现为 status="unknown"。必须等，绝不能当成"登录页结构异常"去弹窗。
BOOT_WAIT_SECONDS = 15.0
# 导航回工作台后等登录态判定的上限。比 BOOT 短：页面是现成的，只差路由切换。
RECOVER_WAIT_SECONDS = 9.0

# 登录失败的用户可读原因。站点原始错误码不直接抛给用户（看不懂），
# 但会放在 detail.reason 里，方便真机排查时对日志。
_LOGIN_REASONS: Dict[str, str] = {
    "dom_changed": "官网登录页结构和插件预置的不一致",
    "ambiguous_field": "登录页出现了多个可疑输入框，无法安全判断",
    "field_not_found": "没找到手机号或验证码输入框",
    "field_overlap": "手机号与验证码指向了同一个输入框",
    "container_mismatch": "登录弹窗结构发生变化",
    "unexpected_password_field": "登录页出现了意料之外的密码框",
    "value_not_applied": "输入框没有接受插件写入的值",
    "ambiguous_button": "页面上有多个可疑的提交按钮",
    "button_not_found": "没找到提交按钮",
    "wrong_region": "当前页面与所选区域不一致",
    "page_not_ready": "Studio 页面还没加载完",
    # 未登录时工作台是游客态：没有表单，只有「注册/登录」按钮。
    "button_not_found": "页面上找不到「注册/登录」入口",
    "ambiguous_button": "页面上有多个疑似登录入口，无法安全判断该点哪个",
    "modal_not_open": "点了登录入口，但登录框没有出现",
    "login_open_failed": "无法打开官网登录框",
    "rate_limited": "官网提示操作过于频繁",
    "invalid_code": "验证码不正确",
    "expired_code": "验证码已过期",
    "locked": "账号被临时锁定",
    "auth_failed": "官网拒绝了这次登录",
    "business_error": "官网返回了业务错误",
    "authentication_or_permission_required": "需要重新登录",
}

_BROWSER_REASONS: Dict[str, str] = {
    "cdp_port_busy": "调试端口被其它程序占用",
    "edge_not_found": "找不到 Microsoft Edge",
    "edge_launch_failed": "Edge 启动失败",
    "edge_opened_cdp_not_ready": "Edge 已打开但调试端口没有就绪",
    "studio_page_not_unique": "已经打开了多个 Studio 标签页，请只保留一个",
    "unsupported_region": "不支持的区域",
    "websocket_dependency_missing": "外部解释器缺少 websocket-client",
}


class AuthError(Exception):
    """登录链路的可预期失败；commands 层折成错误信封。"""

    def __init__(
        self, code: str, message: str, detail: Optional[Dict[str, Any]] = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = dict(detail or {})


def _brief(exc: BaseException) -> str:
    return (str(exc).strip() or exc.__class__.__name__)[:300]


def _reason_of(reply: Dict[str, Any]) -> str:
    """站点回包里的机器可读原因：error 优先，其次 reason。"""
    for key in ("error", "reason"):
        value = reply.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _human_reason(code: str, fallback: str) -> str:
    return _LOGIN_REASONS.get(code) or fallback


class AuthService:
    """登录编排。所有 CDP 动作都经外部解释器，Max 进程内不碰 websocket。

    依赖全部可注入（``pages`` / ``detect`` / ``ensure`` / ``reveal`` /
    ``probe_login`` / ``link_factory``），单测不需要 CDP、不需要浏览器。
    """

    def __init__(
        self,
        port: int = 9223,
        region: str = "",
        data_root: Any = None,
        link_factory: Optional[Callable[[], Any]] = None,
        pages: Optional[Callable[[], Any]] = None,
        detect: Optional[Callable[[], Any]] = None,
        ensure: Optional[Callable[[str], Dict[str, Any]]] = None,
        reveal: Optional[Callable[[], bool]] = None,
        probe_login: Optional[Callable[[], Tuple[str, Dict[str, Any]]]] = None,
    ) -> None:
        self.port = int(port)
        self.region = region if region in ("cn", "ov") else ""
        self._data_root = data_root
        self._link_factory = link_factory
        self._pages = pages
        self._detect = detect
        self._ensure = ensure
        self._reveal = reveal
        self._probe_login = probe_login
        self._link: Any = None
        # 登录必须串行：并发发码会触发站点风控，也会让状态机错乱。
        self._lock = threading.RLock()

    # ---- 依赖 ------------------------------------------------------

    def data_root(self):
        if self._data_root is None:
            from .studio_link import resolve_data_root

            self._data_root = resolve_data_root()
        return self._data_root

    def _channel(self):
        with self._lock:
            if self._link is None:
                if self._link_factory is not None:
                    self._link = self._link_factory()
                else:
                    from .studio_link import WorkerBridge

                    # region="" => 每次调用按 CDP 上实际页面重探：用户切站点后
                    # 不必重启面板（配置键 studioRegion / studioSessionRegion 会漂移）。
                    self._link = WorkerBridge(port=self.port, region=self.region)
            return self._link

    def _pages_now(self):
        if self._pages is not None:
            return list(self._pages() or [])
        from .studio_link import studio_pages

        return studio_pages(self.port)

    def _region_now(self) -> str:
        if self._detect is not None:
            return str(self._detect() or "")
        from .studio_link import detect_region

        return detect_region(self.port) or ""

    def _call(self, action: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        reply = self._channel().call(action, dict(payload or {}))
        return reply if isinstance(reply, dict) else {}

    def _login_call(self, action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return self._call(action, payload)
        except BaseException as exc:  # noqa: BLE001 - 数据层异常统一折成契约错误
            raise AuthError("E_STUDIO_UNAVAILABLE", _brief(exc)) from None

    def _show_window(self) -> bool:
        """把插件自己启动的那个 Edge 显示出来（只认自己记录过的 PID）。"""
        if self._reveal is not None:
            try:
                return bool(self._reveal())
            except BaseException:
                return False
        try:
            from ...studio_session_bootstrap import reveal_session

            reply = reveal_session(self.data_root()) or {}
            return bool((reply.get("data") or {}).get("revealed"))
        except BaseException:
            return False

    def _capabilities(self, region: str) -> Dict[str, Any]:
        try:
            from ...login_regions import capabilities

            return dict(capabilities(region or "cn"))
        except BaseException:
            return {}

    # ---- 登录态探测 ------------------------------------------------

    def _detect_login(self) -> Tuple[str, Dict[str, Any]]:
        """返回 ``("in" | "out" | "unknown", extra)``。

        一次 ``size=1`` 的只读查询就是最可靠的登录态判据：登录页会把资产接口
        挡成 401，登录后才有数据。比读 cookie 稳（cookie 名会变）。
        """
        if self._probe_login is not None:
            return self._probe_login()
        try:
            reply = self._call(
                "assets.list",
                {"offset": 0, "size": 1, "type": "all", "asset_type": "mine"},
            )
        except BaseException as exc:  # noqa: BLE001
            return "unknown", {"reason": _brief(exc)}
        if reply.get("ok"):
            data = reply.get("data") or {}
            extra: Dict[str, Any] = {}
            total = data.get("total")
            if isinstance(total, int):
                extra["total"] = total
            return "in", extra
        code = _reason_of(reply)
        if code in ("authentication_or_permission_required", "not_logged_in"):
            return "out", {}
        return "unknown", {"reason": _human_reason(code, "Studio 页面尚未就绪")}

    def _probe_structure(self) -> Tuple[bool, str, str]:
        """只读结构自检：不改 DOM、不点按钮、不发请求。"""
        try:
            reply = self._call("session.login_probe")
        except BaseException as exc:  # noqa: BLE001
            return False, _brief(exc), ""
        if reply.get("ok"):
            state = (reply.get("data") or {}).get("state")
            if state == "structure_ok":
                return True, "", ""
            return False, "登录页返回了未知状态", str(state or "")
        code = _reason_of(reply)
        return False, _human_reason(code, "登录页结构无法确认"), code

    def _ensure_form(self) -> Tuple[bool, str, str]:
        """确认登录表单**已经出现**；没有就先点开官网自己的「注册/登录」。

        未登录时工作台是游客态：页面渲染正常、资产接口 401，但**没有登录表单**。
        以前这一步要用户自己去浏览器里点一下——这就是"必须打开外部网页"的根源。
        连点都点不开就如实转人工，不做第二次尝试（可能是活动页/AB 实验）。
        """
        ok, message, reason = self._probe_structure()
        if ok:
            return ok, message, reason
        if reason not in ("field_not_found", "dom_changed"):
            return ok, message, reason
        try:
            opened = self._call("session.login_open")
        except BaseException as exc:  # noqa: BLE001
            return False, _brief(exc), "login_open_failed"
        if not opened.get("ok"):
            code = _reason_of(opened) or "login_open_failed"
            return False, _human_reason(code, "无法打开官网登录框"), code
        return self._probe_structure()

    def _on_workspace(self, pages: Optional[List[Any]] = None) -> bool:
        """当前打开的 Studio 标签页是否停在工作台路由下。

        活动页（/event/...）等路由上 assets 接口根本没有判据，登录态探测
        只能返回 unknown——这不是登录问题，是路由问题，处理方式完全不同。
        """
        for page in (self._pages_now() if pages is None else pages):
            path = urlsplit(str((page or {}).get("url") or "")).path
            if path.startswith("/workspace/"):
                return True
        return False

    def _recover_workspace(self) -> bool:
        """把停在活动页等其它路由的标签页送回工作台（后台导航，不弹窗）。

        返回 True 表示已导航、值得再判一次登录态；False 表示页面本来就在
        工作台（unknown 另有原因）或导航失败。
        """
        if self._on_workspace():
            return False
        try:
            reply = self._call(
                "session.workspace", {"module": "generate", "reveal": False}
            )
        except BaseException:  # noqa: BLE001 - 导航失败按"没法恢复"处理
            return False
        return bool(reply.get("ok"))

    # ---- 结果组装 --------------------------------------------------

    def _payload(
        self, region: str, stage: str, extra: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        region = region or "cn"
        data: Dict[str, Any] = {
            "stage": stage,
            "region": region,
            "loggedIn": stage == STAGE_LOGGED_IN,
            "identity": "phone" if region == "cn" else "email",
            # 目前只有国内站有可验证的手机号+验证码表单；国际站走人工窗口。
            "auto": region == "cn",
            "capabilities": self._capabilities(region),
            "checkedAt": now_iso(),
        }
        for key, value in (extra or {}).items():
            if value is not None:
                data[key] = value
        return data

    def _manual(self, region: str, message: str, reason: str = "") -> Dict[str, Any]:
        revealed = self._show_window()
        return self._payload(
            region,
            STAGE_MANUAL,
            {
                "message": message,
                "reason": reason or None,
                "revealed": revealed,
                "fallback": True,
            },
        )

    # ---- 对外动作 --------------------------------------------------

    def state(self) -> Dict[str, Any]:
        """当前登录态。**不启动浏览器**，只探测已存在的东西。"""
        pages = self._pages_now()
        region = self._region_now()
        if not region:
            return self._payload(
                self.region or "cn",
                STAGE_NEED_BROWSER,
                {"browserReady": False, "pageOpen": False, "loggedIn": False},
            )
        status, extra = self._detect_login()
        if status == "in":
            return self._payload(
                region, STAGE_LOGGED_IN,
                {"browserReady": True, "pageOpen": True, **extra},
            )
        if status == "out":
            return self._payload(
                region, STAGE_NEED_PHONE, {"browserReady": True, "pageOpen": True}
            )
        message = str(extra.get("reason") or "Studio 页面尚未就绪")
        if not self._on_workspace(pages):
            message = "当前 Studio 标签页不在工作台：点「我已登录，重新检测」会自动回到工作台"
        return self._payload(
            region,
            STAGE_MANUAL,
            {
                "browserReady": bool(pages),
                "pageOpen": True,
                "message": message,
            },
        )

    def begin(self) -> Dict[str, Any]:
        """确保有一台浏览器 + 打开工作台，然后判定登录态。

        这是「插件里先显示登录」的第一步：用户点进来时可能连浏览器都没开过。
        """
        with self._lock:
            region = self._region_now()
            if not region:
                target = self.region or "cn"
                reply = self._run_ensure(target)
                if not reply.get("ok"):
                    reason = str(reply.get("error") or "")
                    raise AuthError(
                        "E_BROWSER_UNAVAILABLE",
                        "无法启动 Studio 会话：%s"
                        % (_BROWSER_REASONS.get(reason) or reason or "未知原因"),
                        detail={"reason": reason},
                    )
                region = self._region_now() or target
            status, extra = self._detect_login()
            if status == "unknown":
                if self._recover_workspace():
                    # 标签页停在活动页等路由：assets 探口不存在，等再久也白等。
                    # 先导航回工作台，再等它稳定。
                    status, extra = self._wait_login(
                        timeout=RECOVER_WAIT_SECONDS, stop_on_out=True
                    )
                else:
                    # 页面在工作台上：unknown 只可能是首屏还在渲染。等它稳定再判，
                    # 否则第一次使用的用户会先被弹一次窗口，观感完全是"插件坏了"。
                    status, extra = self._wait_login(
                        timeout=BOOT_WAIT_SECONDS, stop_on_out=True
                    )
            if status == "in":
                return self._payload(region, STAGE_LOGGED_IN, extra)
            if status != "out":
                return self._manual(region, str(extra.get("reason") or "Studio 页面尚未就绪"))
            ok, message, reason = self._ensure_form()
            if not ok:
                return self._manual(region, message, reason)
            return self._payload(
                region, STAGE_NEED_PHONE, {"browserReady": True, "pageOpen": True}
            )

    def _run_ensure(self, region: str) -> Dict[str, Any]:
        if self._ensure is not None:
            return self._ensure(region) or {}
        from ...studio_session_bootstrap import open_studio_session

        return open_studio_session(
            self.port,
            None,
            None,
            region,
            data_root=self.data_root(),
            # 关键：后台隐藏 + 持久 profile。用户全程看不见浏览器，
            # 只有脚本对不上结构时才由 _show_window 弹出来。
            background=True,
            reveal=False,
        )

    def send_code(self, phone: str) -> Dict[str, Any]:
        from ...login_scripts import classify, validate_phone

        try:
            clean = validate_phone(phone)
        except ValueError:
            raise AuthError("E_BAD_PAYLOAD", "手机号格式不正确（需 11 位大陆手机号）") from None
        region = self._region_now() or self.region or "cn"
        if region != "cn":
            raise AuthError("E_BAD_PAYLOAD", "当前区域不支持短信验证码登录")
        with self._lock:
            reply = self._login_call("session.login_send_code", {"phone": clean})
        kind, message = classify(reply)
        if kind != "code_sent":
            return self._manual(region, message, _reason_of(reply))
        return self._payload(
            region,
            STAGE_CODE_SENT,
            {"message": message, "resendAfterSec": 60, "browserReady": True, "pageOpen": True},
        )

    def verify(self, code: str) -> Dict[str, Any]:
        from ...login_scripts import classify, validate_code

        try:
            clean = validate_code(code)
        except ValueError:
            raise AuthError("E_BAD_PAYLOAD", "请输入 6 位数字验证码") from None
        region = self._region_now() or self.region or "cn"
        with self._lock:
            reply = self._login_call("session.login_verify_code", {"code": clean})
        kind, message = classify(reply)
        if kind != "submitted":
            return self._manual(region, message, _reason_of(reply))
        status, extra = self._wait_login()
        if status == "in":
            return self._payload(
                region, STAGE_LOGGED_IN,
                {"message": "登录已确认", "browserReady": True, "pageOpen": True, **extra},
            )
        return self._manual(region, "验证码已提交，但没有确认到登录态，请在窗口中完成")

    def _wait_login(
        self, timeout: Optional[float] = None, stop_on_out: bool = False
    ) -> Tuple[str, Dict[str, Any]]:
        """轮询登录态。``stop_on_out=True`` 用于启动等待：一看到明确的未登录就返回，
        不必空等满 15s。提交验证码后不能用它——那一刻 401 是跳转途中的瞬态。

        默认值必须在这里取（不能写进形参）：写成 ``timeout=VERIFY_WAIT_SECONDS``
        会在函数定义时绑定成常量，之后改模块变量对已定义函数无效。
        """
        if timeout is None:
            timeout = VERIFY_WAIT_SECONDS
        deadline = time.monotonic() + timeout
        status, extra = "unknown", {}
        while time.monotonic() < deadline:
            status, extra = self._detect_login()
            if status == "in":
                return status, extra
            if stop_on_out and status == "out":
                return status, extra
            time.sleep(VERIFY_POLL_SECONDS)
        return status, extra

    def reveal(self) -> Dict[str, Any]:
        return {"revealed": self._show_window(), "at": now_iso()}
