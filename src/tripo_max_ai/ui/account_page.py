"""Plugin-side account page: ONE dock, two region-specific forms.

CN  - phone + SMS code (the original, DOM-verified flow).
OV  - email + code / email + password, delegated to AccountPageIntl.

Values typed here live in Qt widgets only. They are handed to the worker over
the in-memory JSON pipe, are never written to disk, never stored in settings,
never logged, and never interpolated into JavaScript (see login_scripts*.py).
Any structural doubt escalates to the official browser window immediately.
"""
from __future__ import annotations

import time

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from ..login_relay import LoginRelay, RESEND_COOLDOWN_SECONDS, CODE_TTL_SECONDS
from ..login_scripts import (classify, validate_phone, validate_code,
                             PASSWORD_LOGIN_AVAILABLE)
from .account_page_intl import AccountPageIntl


class AccountPage(QtWidgets.QWidget):
    def __init__(self, request, reveal, success, manual_open=None, parent=None,
                 region="cn"):
        super().__init__(parent)
        self.setObjectName("TripoMaxAIAccountPage")
        self._request = request
        self._reveal = reveal
        self._success = success
        self._manual_open = manual_open or reveal
        self.relay = LoginRelay()
        self.region = region if region in ("cn", "ov") else "cn"
        self._disposed = False
        self._stack = QtWidgets.QStackedWidget(self)
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._stack)
        self.cn_page = QtWidgets.QWidget()
        self._stack.addWidget(self.cn_page)
        self.intl_page = AccountPageIntl(request, reveal, success, manual_open)
        self._stack.addWidget(self.intl_page)
        self._build()
        self._stack.setCurrentIndex(0 if self.region == "cn" else 1)
        self._refresh()

    def set_region(self, region):
        """Switch forms when the Studio region combo changes. No network call."""
        if region not in ("cn", "ov") or self._disposed:
            return
        self.region = region
        self._stack.setCurrentIndex(0 if region == "cn" else 1)
        self.code.clear()
        self._dispatch(self.relay.transition("reset"))
        self.intl_page.relay.reset()

    def activate(self):
        """Probe only when the user actually opens the Account tab."""
        if self._disposed:
            return
        if self.region == "ov":
            self.intl_page.activate()
            return
        if self.relay.state != "idle":
            return
        self._dispatch(self.relay.transition("start"))

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self.cn_page)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("账号 · 官网登录")
        title.setStyleSheet("font-weight:600;")
        layout.addWidget(title)
        note = QtWidgets.QLabel(
            "国内 Studio 当前提供「手机号 + 短信验证码」与「微信登录」。"
            "插件只把值填进官网自己的登录页，发码 / 验码 / 签名均由官网完成。")
        note.setWordWrap(True)
        layout.addWidget(note)
        if not PASSWORD_LOGIN_AVAILABLE:
            limitation = QtWidgets.QLabel(
                "官网国内站当前未开放密码登录入口，故本页不提供密码输入框；"
                "微信等第三方登录请在官网窗口中由本人点击完成。")
            limitation.setWordWrap(True)
            layout.addWidget(limitation)

        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        self.phone = QtWidgets.QLineEdit()
        self.phone.setPlaceholderText("请输入您的手机号以继续")
        self.phone.setMaxLength(11)
        self.phone.setValidator(QtGui.QRegularExpressionValidator(
            QtCore.QRegularExpression(r"^[0-9]{0,11}$"), self.phone))
        form.addRow("手机号", self.phone)
        self.code = QtWidgets.QLineEdit()
        self.code.setPlaceholderText("6 位短信验证码")
        self.code.setMaxLength(6)
        self.code.setValidator(QtGui.QRegularExpressionValidator(
            QtCore.QRegularExpression(r"^[0-9]{0,6}$"), self.code))
        form.addRow("验证码", self.code)
        layout.addLayout(form)

        row = QtWidgets.QHBoxLayout()
        self.send_button = QtWidgets.QPushButton("发送验证码")
        self.send_button.clicked.connect(self._send)
        row.addWidget(self.send_button)
        self.submit_button = QtWidgets.QPushButton("登录")
        self.submit_button.setProperty("primary", True)
        self.submit_button.clicked.connect(self._verify)
        row.addWidget(self.submit_button)
        layout.addLayout(row)

        self.state = QtWidgets.QLabel()
        self.state.setWordWrap(True)
        layout.addWidget(self.state)

        row2 = QtWidgets.QHBoxLayout()
        self.manual_button = QtWidgets.QPushButton("在窗口中手动登录")
        self.manual_button.clicked.connect(self._manual_window)
        row2.addWidget(self.manual_button)
        self.done_button = QtWidgets.QPushButton("我已在网页里登录好了")
        self.done_button.clicked.connect(self._manual_done)
        row2.addWidget(self.done_button)
        layout.addLayout(row2)
        row3 = QtWidgets.QHBoxLayout()
        self.restart_button = QtWidgets.QPushButton("重新开始")
        self.restart_button.clicked.connect(self._restart)
        row3.addWidget(self.restart_button)
        row3.addStretch()
        layout.addLayout(row3)
        layout.addStretch()

        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def on_busy(self):
        if self._disposed:
            return
        if self.region == "ov":
            self.intl_page.on_busy()
            return
        self.state.setText("会话正忙，请稍后重试或点「重新开始」。")

    def _refresh(self):
        self.state.setText(self.relay.describe())
        locked = self.relay._requires_human
        self.phone.setEnabled(not locked)
        self.code.setEnabled(not locked)
        self.send_button.setEnabled(not locked and self.relay.state in {"need_phone", "code_sent"})
        self.submit_button.setEnabled(not locked and self.relay.state == "code_sent")

    def _tick(self):
        if self._disposed or self.relay.last_send_at is None:
            return
        elapsed = int(time.monotonic() - self.relay.last_send_at)
        if self.relay.state == "code_sent":
            left = max(0, CODE_TTL_SECONDS - elapsed)
            self.state.setText("验证码已发送 · 约 %d 秒内有效（以官网提示为准）" % left)
        if self.relay.state in {"need_phone", "code_sent"}:
            wait = max(0, int(RESEND_COOLDOWN_SECONDS - elapsed))
            self.send_button.setEnabled(wait == 0 and not self.relay._requires_human)
            self.send_button.setText("发送验证码" if wait == 0 else "重发（%ds）" % wait)

    def _dispatch(self, decision):
        action = decision.get("action", "none")
        self._refresh()
        # request_send_code / request_verify_code are dispatched by the button
        # handlers themselves: they must read and clear the widget value exactly
        # once. Re-entering them from here would loop.
        if action == "request_probe":
            QtCore.QTimer.singleShot(0, lambda: self._request("session.login_probe", {}))
        elif action == "verify_assets":
            QtCore.QTimer.singleShot(0, self._success)
        elif action == "reveal":
            QtCore.QTimer.singleShot(0, self._reveal)
        return action

    def _request_send_code(self):
        if self._disposed:
            return
        value = self.phone.text()
        try:
            phone = validate_phone(value)
        except ValueError:
            self._dispatch(self.relay.transition("send_request", {"valid": False}))
            return
        if self._dispatch(self.relay.transition("send_request", {
                "valid": True, "now": time.monotonic()})) == "request_send_code":
            self._request("session.login_send_code", {"phone": phone})

    def _request_verify_code(self):
        if self._disposed:
            return
        value = self.code.text()
        try:
            code = validate_code(value)
        except ValueError:
            self._dispatch(self.relay.transition("verify_request", {"valid": False}))
            return
        self.code.clear()  # one-time secret: drop it the moment it leaves the widget
        if self._dispatch(self.relay.transition("verify_request", {
                "valid": True, "now": time.monotonic()})) == "request_verify_code":
            self._request("session.login_verify_code", {"code": code})

    def _send(self):
        self._request_send_code()

    def _verify(self):
        self._request_verify_code()

    def on_reply(self, action, result):
        """Worker reply for one of the fixed login actions."""
        if self._disposed:
            return
        if self.region == "ov":
            self.intl_page.on_reply(action, result)
            return
        kind, message = classify(result)
        events = {"session.login_probe": "probe_result",
                  "session.login_send_code": "send_result",
                  "session.login_verify_code": "verify_result"}
        event = events.get(action)
        if not event:
            return
        self.code.clear()
        self._dispatch(self.relay.transition(event, {
            "kind": kind, "message": message, "now": time.monotonic()}))

    def on_login_confirmed(self):
        if self._disposed:
            return
        if self.region == "ov":
            self.intl_page.on_login_confirmed()
        self.code.clear()
        self.relay.state = "done"
        self.relay.message = "登录已确认，正在自动连接 3ds Max"
        self._refresh()

    def _manual_window(self):
        self.code.clear()
        self.relay._requires_human = True
        self.relay.state = "manual"
        self.relay.message = "已切换为官网窗口人工登录；完成后点「我已在网页里登录好了」。"
        self._refresh()
        self._manual_open()

    def _manual_done(self):
        self.code.clear()
        self._dispatch(self.relay.transition("manual_done"))

    def _restart(self):
        self.code.clear()
        self._dispatch(self.relay.transition("reset"))
        self._dispatch(self.relay.transition("start"))

    def dispose(self):
        self._disposed = True
        self.timer.stop()
        self.phone.clear()
        self.code.clear()
        self.intl_page.dispose()
