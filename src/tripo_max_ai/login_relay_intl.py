"""Pure state machine for the INTERNATIONAL plugin-side login.

No Qt, no 3ds Max, no file I/O, no credential storage. Values never enter
this object: the UI passes validation booleans only. Two modes share the
same fail-closed rule as the CN relay - any structural doubt, unknown result
or site rejection escalates to the human browser window and stops every
automatic attempt.

Modes:
* email_code     - email -> Send Code -> 6-digit code -> submit
                   (the code input is not DOM-verified; locate() fails closed)
* email_password - email + password -> submit (fully DOM-verified)
"""
from __future__ import annotations

import time

from .login_regions import code_ttl

MODE_CODE = "email_code"
MODE_PASSWORD = "email_password"
MODES = (MODE_CODE, MODE_PASSWORD)

RESEND_COOLDOWN_SECONDS = 60
CODE_TTL_SECONDS = code_ttl("ov")  # 600 s, international help page
FALLBACK_KINDS = frozenset({"fallback", "fatal"})
NO_AUTO_RETRY = True

STATE_LABELS = {
    "idle": "未开始",
    "probing": "正在核对官网登录页结构…",
    "need_email": "请输入邮箱并获取验证码",
    "need_password": "请输入邮箱与密码",
    "sending": "正在由官网页面发送验证码…",
    "code_sent": "验证码已发送，请在插件中输入（约 10 分钟内有效）",
    "submitting": "正在由官网页面提交…",
    "verifying": "已提交，正在确认登录态…",
    "manual": "已切换为官网窗口人工登录",
    "done": "登录已确认",
}


class LoginRelayIntl:
    """Fail-closed international login orchestration. Holds no credential."""

    def __init__(self, mode=MODE_CODE):
        self.mode = mode if mode in MODES else MODE_CODE
        self.state = "idle"
        self.message = STATE_LABELS["idle"]
        self.attempts = 0
        self.last_send_at = None
        self.fallback_reason = ""
        self._requires_human = False

    def reset(self, mode=None):
        if mode is not None and mode in MODES:
            self.mode = mode
        self.__init__(self.mode)

    def describe(self):
        suffix = " · " + self.fallback_reason if self.fallback_reason else ""
        return STATE_LABELS.get(self.state, self.state) + suffix

    def resend_allowed(self, now=None):
        if self._requires_human or self.last_send_at is None:
            return not self._requires_human
        return (now if now is not None else time.monotonic()) - self.last_send_at >= RESEND_COOLDOWN_SECONDS

    def code_expired(self, now=None):
        if self.last_send_at is None:
            return False
        return (now if now is not None else time.monotonic()) - self.last_send_at >= CODE_TTL_SECONDS

    def _manual(self, message, kind):
        self._requires_human = True
        self.state = "manual"
        self.fallback_reason = ("官网页面结构或状态无法确认" if kind == "fallback"
                                else "官网拒绝了本次登录")
        self.message = message
        return {"state": self.state, "action": "reveal", "message": message,
                "allowRetry": False}

    def _blocked(self):
        return {"state": "manual", "action": "none", "message": self.message,
                "allowRetry": False}

    def transition(self, event, payload=None):
        payload = payload or {}
        kind = payload.get("kind", "")
        message = payload.get("message", "")
        if event == "reset":
            self.reset(payload.get("mode"))
            return {"state": "idle", "action": "none", "message": self.message,
                    "allowRetry": False}
        if self._requires_human and event != "manual_done":
            return self._blocked()
        if event == "start":
            self.state = "probing"
            self.message = STATE_LABELS["probing"]
            return {"state": self.state, "action": "request_probe",
                    "message": self.message, "allowRetry": False}
        if event == "probe_result":
            if kind in FALLBACK_KINDS:
                return self._manual(message, kind)
            if kind != "structure_ok":
                return self._manual("官网登录页结构自检返回未知结果，已转人工登录窗口。", "fallback")
            self.state = "need_password" if self.mode == MODE_PASSWORD else "need_email"
            self.message = STATE_LABELS[self.state]
            return {"state": self.state, "action": "none", "message": self.message,
                    "allowRetry": False}
        if event == "send_request":
            if not payload.get("valid") or not self.resend_allowed(payload.get("now")):
                self.message = "邮箱格式不正确，或请等待重发倒计时。"
                return {"state": self.state, "action": "none", "message": self.message,
                        "allowRetry": False}
            self.attempts += 1
            self.state = "sending"
            self.message = STATE_LABELS["sending"]
            return {"state": self.state, "action": "request_send_code",
                    "message": self.message, "allowRetry": False}
        if event == "send_result":
            if kind in FALLBACK_KINDS:
                return self._manual(message, kind)
            if kind != "code_sent":
                return self._manual("官网未确认验证码已发送，已转人工登录窗口。", "fallback")
            now = payload.get("now")
            self.last_send_at = time.monotonic() if now is None else now
            self.state = "code_sent"
            self.message = STATE_LABELS["code_sent"]
            return {"state": self.state, "action": "none", "message": self.message,
                    "allowRetry": False}
        if event == "verify_request":
            if not payload.get("valid"):
                self.message = "请输入 6 位数字验证码。"
                return {"state": self.state, "action": "none", "message": self.message,
                        "allowRetry": False}
            if self.code_expired(payload.get("now")):
                return self._manual("验证码可能已过期，请在窗口中重新获取。", "fallback")
            self.state = "submitting"
            self.message = STATE_LABELS["submitting"]
            return {"state": self.state, "action": "request_verify_code",
                    "message": self.message, "allowRetry": False}
        if event == "verify_result":
            if kind in FALLBACK_KINDS:
                return self._manual(message, kind)
            if kind != "submitted":
                return self._manual("官网未确认提交，已转人工登录窗口。", "fallback")
            self.state = "verifying"
            self.message = STATE_LABELS["verifying"]
            return {"state": self.state, "action": "verify_assets",
                    "message": self.message, "allowRetry": False}
        if event == "password_request":
            if not payload.get("valid"):
                self.message = "请填写有效邮箱与至少 8 位含字母和数字的密码。"
                return {"state": self.state, "action": "none", "message": self.message,
                        "allowRetry": False}
            self.attempts += 1
            self.state = "submitting"
            self.message = STATE_LABELS["submitting"]
            return {"state": self.state, "action": "request_password",
                    "message": self.message, "allowRetry": False}
        if event == "password_result":
            if kind in FALLBACK_KINDS:
                return self._manual(message, kind)
            if kind != "submitted":
                return self._manual("官网未确认密码登录，已转人工登录窗口。", "fallback")
            self.state = "verifying"
            self.message = STATE_LABELS["verifying"]
            return {"state": self.state, "action": "verify_assets",
                    "message": self.message, "allowRetry": False}
        if event == "manual_done":
            self._requires_human = False
            self.state = "done"
            self.message = STATE_LABELS["done"]
            return {"state": self.state, "action": "verify_assets",
                    "message": self.message, "allowRetry": False}
        return self._manual("登录流程出现未知事件，已转人工登录窗口。", "fallback")
