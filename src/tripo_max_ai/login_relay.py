"""Pure login state machine: smart selectors are paired with hard fallback.

No Qt, no 3ds Max, no file I/O, no credential storage. The relay never holds a
phone number or a code; the UI passes validation booleans only. Any structural
ambiguity, unknown result or site-side rejection escalates to the human
browser window (``session.reveal``) and stops all automatic attempts.

This mirrors the fixed JavaScript in login_scripts.py. The JS is authoritative
at runtime; ``locate_fields`` below is the executable oracle used by offline
self-checks and unit tests for the same multi-anchor / ambiguity rules.
"""
from __future__ import annotations

import time

# Keep in sync with _HELPERS.score() in login_scripts.py.
STRONG_SCORE = 10
WEAK_SCORE = 4
HINT_SCORE = 2
MINIMUM_SCORE = 10

PHONE_STRONG = ("请输入您的手机号以继续", "手机号", "phone", "mobile")
PHONE_WEAK = ("手机", "账号", "account")
CODE_STRONG = ("验证码", "verificationcode", "otp", "code")
CODE_WEAK = ("码",)

# Official-site limits (CN help page: SMS code ~5 min, resend ~60 s).
RESEND_COOLDOWN_SECONDS = 60
CODE_TTL_SECONDS = 300

FALLBACK_KINDS = frozenset({"fallback", "fatal"})
NO_AUTO_RETRY = True  # explicit policy: never re-send a code or re-submit

STATE_LABELS = {
    "idle": "未开始",
    "probing": "正在核对官网登录页结构…",
    "need_phone": "请输入手机号并获取验证码",
    "sending": "正在由官网页面发送验证码…",
    "code_sent": "验证码已发送，请在插件中输入（约 5 分钟内有效）",
    "submitting": "正在由官网页面提交验证码…",
    "verifying": "已提交，正在确认登录态…",
    "manual": "已切换为官网窗口人工登录",
    "done": "登录已确认，正在自动连接 3ds Max",
}


def score_field(field, strong, weak):
    """Mirror of the JS multi-anchor score, used by offline checks."""
    meta = " ".join(str(field.get(k, "")) for k in
                    ("placeholder", "ariaLabel", "id", "name", "inputmode")).lower()
    score = 0
    if any(k in meta for k in strong):
        score += STRONG_SCORE
    elif any(k in meta for k in weak):
        score += WEAK_SCORE
    mode = str(field.get("inputmode", "")).lower()
    try:
        maxlength = int(field.get("maxlength") or 0)
    except (TypeError, ValueError):
        maxlength = 0
    if mode in {"numeric", "tel"}:
        score += HINT_SCORE
    if maxlength in {11, 6, 4}:
        score += HINT_SCORE
    if str(field.get("type", "")).lower() == "text":
        score += 1
    return score


def locate_fields(fields):
    """Executable oracle for the JS structure check.

    ``fields`` is a list of metadata dicts (never real values). Returns
    ``(ok, reason, diagnosis)``. A tie at the top score is a hard failure:
    a smarter selector must never quietly fill the wrong input.
    """
    typed = [f for f in fields
             if str(f.get("type", "")).lower() in
             {"text", "tel", "number", "search", "email", "password", ""}]
    if any(str(f.get("type", "")).lower() == "password" for f in typed):
        return False, "unexpected_password_field", {}

    def pick(strong, weak):
        ranked = sorted(((score_field(f, strong, weak), i) for i, f in enumerate(typed)
                         if score_field(f, strong, weak) >= MINIMUM_SCORE),
                        key=lambda pair: (-pair[0], pair[1]))
        if not ranked:
            return None, "field_not_found", 0
        if len(ranked) > 1 and ranked[1][0] == ranked[0][0]:
            return None, "ambiguous_field", len(ranked)
        return ranked[0][1], "", ranked[0][0]

    phone, reason, phone_score = pick(PHONE_STRONG, PHONE_WEAK)
    if phone is None:
        return False, reason, {"field": "phone"}
    code, reason, code_score = pick(CODE_STRONG, CODE_WEAK)
    if code is None:
        return False, reason, {"field": "code"}
    if phone == code:
        return False, "field_overlap", {}
    return True, "", {"phoneScore": phone_score, "codeScore": code_score,
                      "phoneIndex": phone, "codeIndex": code,
                      "inputCount": len(typed)}


class LoginRelay:
    """Fail-closed login orchestration. Values never enter this object."""

    def __init__(self):
        self.state = "idle"
        self.message = STATE_LABELS["idle"]
        self.attempts = 0
        self.last_send_at = None
        self.fallback_reason = ""
        self._requires_human = False

    def reset(self):
        self.__init__()

    def describe(self):
        suffix = " · " + self.fallback_reason if self.fallback_reason else ""
        return STATE_LABELS.get(self.state, self.state) + suffix

    def resend_allowed(self, now=None):
        if self._requires_human:
            return False
        if self.last_send_at is None:
            return True
        return (now if now is not None else time.monotonic()) - self.last_send_at >= RESEND_COOLDOWN_SECONDS

    def code_expired(self, now=None):
        if self.last_send_at is None:
            return False
        return (now if now is not None else time.monotonic()) - self.last_send_at >= CODE_TTL_SECONDS

    def _manual(self, message, kind):
        self._requires_human = True
        self.state = "manual"
        self.fallback_reason = "官网页面结构或状态无法确认" if kind == "fallback" else "官网拒绝了本次登录"
        self.message = message
        # The ONLY automatic action after a failure is showing the human window.
        return {"state": self.state, "action": "reveal", "message": message,
                "allowRetry": False}

    def transition(self, event, payload=None):
        """Return {state, action, message, allowRetry}. Never auto-retries."""
        payload = payload or {}
        kind = payload.get("kind", "")
        message = payload.get("message", "")
        if event == "reset":
            self.reset()
            return {"state": "idle", "action": "none", "message": self.message, "allowRetry": False}
        if self._requires_human and event in {"start", "send_request", "verify_request",
                                              "probe_result", "send_result", "verify_result"}:
            return {"state": "manual", "action": "none", "message": self.message,
                    "allowRetry": False}
        if event == "start":
            self.state = "probing"
            self.message = STATE_LABELS["probing"]
            return {"state": self.state, "action": "request_probe", "message": self.message,
                    "allowRetry": False}
        if event == "probe_result":
            if kind in FALLBACK_KINDS:
                return self._manual(message, kind)
            if kind != "structure_ok":
                return self._manual("官网登录页结构自检返回未知结果，已转人工登录窗口。", "fallback")
            self.state = "need_phone"
            self.message = STATE_LABELS["need_phone"]
            return {"state": self.state, "action": "none", "message": self.message,
                    "allowRetry": False}
        if event == "send_request":
            if not payload.get("valid") or not self.resend_allowed(payload.get("now")):
                self.message = "手机号格式不正确，或请等待重发倒计时。"
                return {"state": self.state, "action": "none", "message": self.message,
                        "allowRetry": False}
            self.attempts += 1
            self.state = "sending"
            self.message = STATE_LABELS["sending"]
            return {"state": self.state, "action": "request_send_code", "message": self.message,
                    "allowRetry": False}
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
            return {"state": self.state, "action": "request_verify_code", "message": self.message,
                    "allowRetry": False}
        if event == "verify_result":
            if kind in FALLBACK_KINDS:
                return self._manual(message, kind)
            if kind != "submitted":
                return self._manual("官网未确认验证码提交，已转人工登录窗口。", "fallback")
            self.state = "verifying"
            self.message = STATE_LABELS["verifying"]
            return {"state": self.state, "action": "verify_assets", "message": self.message,
                    "allowRetry": False}
        if event == "manual_done":
            self._requires_human = False
            self.state = "done"
            self.message = STATE_LABELS["done"]
            return {"state": self.state, "action": "verify_assets", "message": self.message,
                    "allowRetry": False}
        return self._manual("登录流程出现未知事件，已转人工登录窗口。", "fallback")
