"""International account page: email code and email + password.

Values live in Qt widgets only, are handed to the worker over the in-memory
JSON pipe, are never persisted/logged/interpolated into JavaScript, and are
cleared as soon as they leave the widget. Third-party OAuth is deliberately
NOT a native form: RFC 8252 and the official site's popup/cookie requirement
mean it must be completed by a human in the revealed browser window.
"""
from __future__ import annotations

import time

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from ..login_relay_intl import (LoginRelayIntl, MODE_CODE, MODE_PASSWORD,
                                RESEND_COOLDOWN_SECONDS, CODE_TTL_SECONDS)
from ..login_scripts_intl import (classify, validate_email, validate_code,
                                  validate_password)
from ..login_regions import OV_CAPABILITIES


class AccountPageIntl(QtWidgets.QWidget):
    def __init__(self, request, reveal, success, manual_open=None, parent=None):
        super().__init__(parent)
        self.setObjectName("TripoMaxAIAccountPageIntl")
        self._request = request
        self._reveal = reveal
        self._success = success
        self._manual_open = manual_open or reveal
        self.relay = LoginRelayIntl(MODE_CODE)
        self._disposed = False
        self._build()
        self._refresh()

    def activate(self):
        if self._disposed or self.relay.state != "idle":
            return
        self._dispatch(self.relay.transition("start"))

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        title = QtWidgets.QLabel("账号 · 国际 Studio 登录")
        title.setStyleSheet("font-weight:600;")
        layout.addWidget(title)
        note = QtWidgets.QLabel(
            "国际站提供「邮箱 + 验证码」与「邮箱 + 密码」，另有 6 种第三方登录。"
            "插件只把值填进官网自己的登录页；发码 / 验码 / 签名均由官网完成。")
        note.setWordWrap(True)
        layout.addWidget(note)
        caution = QtWidgets.QLabel(
            "验证码输入框在官网点击「发送验证码」后才出现，插件以多锚点 + 结构自检定位；"
            "一旦官网改版或结构不明确，立即转人工窗口，不自动重试。")
        caution.setWordWrap(True)
        layout.addWidget(caution)
        oauth = QtWidgets.QLabel(
            "Google / Apple / Discord / Microsoft / Facebook / X 等第三方登录"
            "需要弹窗与第三方 Cookie，只能在官网窗口中由本人完成。")
        oauth.setWordWrap(True)
        layout.addWidget(oauth)

        self.mode = QtWidgets.QComboBox()
        self.mode.addItem("邮箱 + 验证码", MODE_CODE)
        self.mode.addItem("邮箱 + 密码", MODE_PASSWORD)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        layout.addWidget(self.mode)

        form = QtWidgets.QFormLayout()
        form.setLabelAlignment(QtCore.Qt.AlignRight)
        self.email = QtWidgets.QLineEdit()
        self.email.setPlaceholderText("输入电子邮箱")
        self.email.setMaxLength(128)
        form.addRow("邮箱", self.email)
        self.code = QtWidgets.QLineEdit()
        self.code.setPlaceholderText("6 位邮箱验证码")
        self.code.setMaxLength(6)
        self.code.setValidator(QtGui.QRegularExpressionValidator(
            QtCore.QRegularExpression(r"^[0-9]{0,6}$"), self.code))
        self.code_label = QtWidgets.QLabel("验证码")
        form.addRow(self.code_label, self.code)
        self.password = QtWidgets.QLineEdit()
        self.password.setPlaceholderText("输入密码（至少 8 位，含字母与数字）")
        self.password.setEchoMode(QtWidgets.QLineEdit.Password)
        self.password.setMaxLength(128)
        self.password_label = QtWidgets.QLabel("密码")
        form.addRow(self.password_label, self.password)
        layout.addLayout(form)

        row = QtWidgets.QHBoxLayout()
        self.send_button = QtWidgets.QPushButton("发送验证码")
        self.send_button.clicked.connect(self._send)
        row.addWidget(self.send_button)
        self.submit_button = QtWidgets.QPushButton("登录")
        self.submit_button.setProperty("primary", True)
        self.submit_button.clicked.connect(self._submit)
        row.addWidget(self.submit_button)
        layout.addLayout(row)

        self.state = QtWidgets.QLabel()
        self.state.setWordWrap(True)
        layout.addWidget(self.state)

        row2 = QtWidgets.QHBoxLayout()
        self.manual_button = QtWidgets.QPushButton("在窗口中手动登录 / 第三方登录")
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
        self._apply_mode()

    def _apply_mode(self):
        is_password = self.mode.currentData() == MODE_PASSWORD
        self.code_label.setVisible(not is_password)
        self.code.setVisible(not is_password)
        self.password_label.setVisible(is_password)
        self.password.setVisible(is_password)
        self.send_button.setVisible(not is_password)
        self.submit_button.setText("登录" if is_password else "提交验证码")

    def _mode_changed(self, *_):
        self._clear_values()
        self._dispatch(self.relay.transition("reset", {"mode": self.mode.currentData()}))
        self._apply_mode()
        self._dispatch(self.relay.transition("start"))

    def _clear_values(self):
        self.code.clear()
        self.password.clear()

    def on_busy(self):
        if not self._disposed:
            self.state.setText("会话正忙，请稍后重试或点「重新开始」。")

    def _refresh(self):
        self.state.setText(self.relay.describe())
        locked = self.relay._requires_human
        is_password = self.mode.currentData() == MODE_PASSWORD
        self.email.setEnabled(not locked)
        self.code.setEnabled(not locked and not is_password)
        self.password.setEnabled(not locked and is_password)
        self.send_button.setEnabled(
            not locked and not is_password
            and self.relay.state in {"need_email", "code_sent"})
        self.submit_button.setEnabled(
            not locked and (self.relay.state == "need_password" if is_password
                            else self.relay.state == "code_sent"))

    def _tick(self):
        if self._disposed or self.relay.last_send_at is None:
            return
        elapsed = int(time.monotonic() - self.relay.last_send_at)
        if self.relay.state == "code_sent":
            left = max(0, CODE_TTL_SECONDS - elapsed)
            self.state.setText("验证码已发送 · 约 %d 秒内有效（以官网提示为准）" % left)
        if self.relay.state in {"need_email", "code_sent"}:
            wait = max(0, int(RESEND_COOLDOWN_SECONDS - elapsed))
            self.send_button.setEnabled(wait == 0 and not self.relay._requires_human)
            self.send_button.setText("发送验证码" if wait == 0 else "重发（%ds）" % wait)

    def _dispatch(self, decision):
        action = decision.get("action", "none")
        self._refresh()
        if action == "request_probe":
            QtCore.QTimer.singleShot(0, lambda: self._request("session.login_probe", {}))
        elif action == "verify_assets":
            QtCore.QTimer.singleShot(0, self._success)
        elif action == "reveal":
            QtCore.QTimer.singleShot(0, self._reveal)
        return action

    def _valid_email(self):
        try:
            return validate_email(self.email.text())
        except ValueError:
            return None

    def _send(self):
        if self._disposed:
            return
        email = self._valid_email()
        if email is None:
            self._dispatch(self.relay.transition("send_request", {"valid": False}))
            return
        if self._dispatch(self.relay.transition("send_request", {
                "valid": True, "now": time.monotonic()})) == "request_send_code":
            self._request("session.login_send_code", {"email": email})

    def _submit(self):
        if self._disposed:
            return
        email = self._valid_email()
        if self.mode.currentData() == MODE_PASSWORD:
            try:
                password = validate_password(self.password.text())
            except ValueError:
                password = None
            self.password.clear()
            if email is None or password is None:
                self._dispatch(self.relay.transition("password_request", {"valid": False}))
                return
            if self._dispatch(self.relay.transition("password_request", {
                    "valid": True})) == "request_password":
                self._request("session.login_password",
                              {"email": email, "password": password})
            return
        try:
            code = validate_code(self.code.text())
        except ValueError:
            self._dispatch(self.relay.transition("verify_request", {"valid": False}))
            return
        self.code.clear()
        if self._dispatch(self.relay.transition("verify_request", {
                "valid": True, "now": time.monotonic()})) == "request_verify_code":
            self._request("session.login_verify_code", {"code": code})

    def on_reply(self, action, result):
        if self._disposed:
            return
        kind, message = classify(result)
        events = {"session.login_probe": "probe_result",
                  "session.login_send_code": "send_result",
                  "session.login_verify_code": "verify_result",
                  "session.login_password": "password_result"}
        event = events.get(action)
        if not event:
            return
        self._clear_values()
        self._dispatch(self.relay.transition(event, {
            "kind": kind, "message": message, "now": time.monotonic()}))

    def on_login_confirmed(self):
        if self._disposed:
            return
        self._clear_values()
        self.relay.state = "done"
        self.relay.message = "登录已确认"
        self._refresh()

    def _manual_window(self):
        self._clear_values()
        self.relay._requires_human = True
        self.relay.state = "manual"
        self.relay.message = "已切换为官网窗口人工登录；完成后点「我已在网页里登录好了」。"
        self._refresh()
        self._manual_open()

    def _manual_done(self):
        self._clear_values()
        self._dispatch(self.relay.transition("manual_done"))

    def _restart(self):
        self._clear_values()
        self._dispatch(self.relay.transition("reset", {"mode": self.mode.currentData()}))
        self._dispatch(self.relay.transition("start"))

    def dispose(self):
        self._disposed = True
        self.timer.stop()
        self.email.clear()
        self._clear_values()
