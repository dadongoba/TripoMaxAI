"""Fixed login-page scripts for the INTERNATIONAL Studio site (OV).

Evidence: verification/login-page-probe-intl-0.6.2.json (four-stage read-only
DOM probe). Confirmed on studio.tripo3d.ai, same-page modal, ONE host page:

* two open dialogs: "验证码登录" (email input + 发送验证码 button) and
  "密码登录" (email input + password input + 继续 button + 忘记密码);
* email input: type=email, inputmode=email, placeholder=输入电子邮箱;
* password input: type=password, placeholder=输入密码;
* entry switches: 使用邮箱登录 / 使用密码登录.

NOT sampled on purpose: the 6-digit code input only appears AFTER a real
"发送验证码" click, which a read-only probe must never perform. The verify
step therefore uses multi-anchor location with a hard uniqueness check and
returns dom_changed (-> human window) unless the field is unambiguous.

Contract (same as the CN module):
* no login HTTP endpoint is called - the official page submits its own form;
* values NEVER enter JS source, they travel as CDP callFunctionOn arguments;
* every structural doubt fails closed BEFORE any write or click;
* no cookie / token / storageState access, no caller-provided JS.
"""
from __future__ import annotations

import re

from .login_scripts import (DOM_CHANGED_ERRORS, FATAL_RESULT_ERRORS,
                            validate_code, classify)

HOST = "studio.tripo3d.ai"
PASSWORD_LOGIN_AVAILABLE = True
PASSWORD_LOGIN_EVIDENCE = "verification/login-page-probe-intl-0.6.2.json:domBest.inputs"

EMAIL_PATTERN = re.compile(
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\Z")
MAX_EMAIL_LENGTH = 128
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128

SEND_CODE_FIELD_UNVERIFIED = True  # the code input is located, not hard-coded


def validate_email(value):
    """Strict ASCII email validation; never log or persist the value."""
    if not isinstance(value, str) or len(value) > MAX_EMAIL_LENGTH:
        raise ValueError("invalid_email")
    value = value.strip()
    if not EMAIL_PATTERN.fullmatch(value):
        raise ValueError("invalid_email")
    return value


def validate_password(value):
    """Official rule: >=8 chars with at least one letter and one digit.

    Kept printable-only so no control character can reach the page. The value
    is never stored, logged or written to disk by the plugin.
    """
    if not isinstance(value, str) or not MIN_PASSWORD_LENGTH <= len(value) <= MAX_PASSWORD_LENGTH:
        raise ValueError("invalid_password_format")
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("invalid_password_format")
    if not all(c.isprintable() for c in value):
        raise ValueError("invalid_password_format")
    return value


# ---------------------------------------------------------------------------
# Fixed JavaScript helpers. No value and no caller text is inserted here.
# ---------------------------------------------------------------------------
_HELPERS = r"""  const HOST = 'studio.tripo3d.ai';
  const norm = s => String(s == null ? '' : s).replace(/\s+/g, '');
  const visible = el => !!(el && el.getClientRects && el.getClientRects().length);
  const meta = el => [el.getAttribute('placeholder') || '', el.getAttribute('aria-label') || '',
    el.id || '', el.getAttribute('name') || '', el.getAttribute('inputmode') || '',
    el.getAttribute('autocomplete') || ''].join(' ').toLowerCase();
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const openDialogs = () => [].slice.call(document.querySelectorAll('[role="dialog"]'))
    .filter(d => visible(d) && d.getAttribute('data-state') !== 'closed');
  const inputsIn = d => [].slice.call(d.querySelectorAll('input')).filter(visible);
  const buttonsIn = d => [].slice.call(d.querySelectorAll('button,[role="button"]'))
    .filter(el => visible(el) && !el.disabled);
  const exact = (list, text) => list.filter(b => norm(b.innerText) === text);
  const score = (el, strong, weak) => {
    const m = meta(el);
    let s = 0;
    if (strong.some(k => m.indexOf(k) >= 0)) s += 10;
    else if (weak.some(k => m.indexOf(k) >= 0)) s += 4;
    const mode = (el.getAttribute('inputmode') || '').toLowerCase();
    const max = Number(el.getAttribute('maxlength') || 0);
    if (mode === 'numeric' || mode === 'tel' || mode === 'email') s += 2;
    if (max === 6 || max === 4) s += 2;
    return s;
  };
  const pickCode = d => {
    const list = inputsIn(d).filter(el =>
      ['text', 'tel', 'number', 'search', ''].indexOf((el.type || '').toLowerCase()) >= 0);
    const ranked = list.map(el => ({el, s: score(el,
      ['验证码', 'verificationcode', 'otp', 'code'], ['码', 'code'])}))
      .filter(x => x.s >= 10).sort((a, b) => b.s - a.s);
    if (!ranked.length) return {error: 'field_not_found'};
    if (ranked.length > 1 && ranked[1].s === ranked[0].s) return {error: 'ambiguous_field'};
    return {el: ranked[0].el, score: ranked[0].s};
  };
  const submitIn = d => buttonsIn(d).filter(b => {
    const t = norm(b.innerText);
    if (/发送验证码|忘记密码|注册\/登录/.test(t)) return false;
    return /^(继续|登录|提交|确认|Continue|Login|Submit|Verify)$/i.test(t);
  });
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
  const writeValue = (el, value) => {
    if (!setter || typeof setter.set !== 'function') return false;
    setter.set.call(el, value);
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
    return el.value === value;
  };
  const locate = mode => {
    if (location.hostname !== HOST) return {error: 'wrong_region'};
    if (document.readyState !== 'complete') return {error: 'page_not_ready'};
    const dialogs = openDialogs();
    if (!dialogs.length) return {error: 'login_dialog_not_found'};
    const sendDialogs = dialogs.filter(d => exact(buttonsIn(d), '发送验证码').length === 1);
    const pwdDialogs = dialogs.filter(d => inputsIn(d).some(
      el => (el.type || '').toLowerCase() === 'password'));
    let d;
    if (mode === 'password') {
      if (pwdDialogs.length !== 1) return {error: 'ambiguous_login_dialog', count: pwdDialogs.length};
      d = pwdDialogs[0];
    } else {
      if (sendDialogs.length !== 1) return {error: 'ambiguous_login_dialog', count: sendDialogs.length};
      d = sendDialogs[0];
    }
    const emails = inputsIn(d).filter(el => (el.type || '').toLowerCase() === 'email'
      || /email|mail|邮箱|邮件/.test(meta(el)));
    if (emails.length !== 1) return {error: 'ambiguous_email_field', count: emails.length};
    const email = emails[0];
    const send = exact(buttonsIn(d), '发送验证码');
    const submit = submitIn(d);
    const diagnosis = {dialogCount: dialogs.length, sendDialogCount: sendDialogs.length,
      passwordDialogCount: pwdDialogs.length, emailCount: emails.length,
      sendCount: send.length, submitCount: submit.length};
    if (mode === 'send_code') {
      if (send.length !== 1) return {error: 'ambiguous_button', button: 'send', count: send.length, diagnosis};
      return {email, send: send[0], diagnosis};
    }
    if (mode === 'verify_code') {
      const code = pickCode(d);
      if (code.error) return {error: code.error, field: 'code', diagnosis};
      if (code.el === email) return {error: 'field_overlap', diagnosis};
      if (submit.length !== 1) return {error: 'ambiguous_button', button: 'submit', count: submit.length, diagnosis};
      return {email, code: code.el, submit: submit[0], diagnosis};
    }
    if (mode === 'password') {
      const passwords = inputsIn(d).filter(el => (el.type || '').toLowerCase() === 'password');
      if (passwords.length !== 1) return {error: 'ambiguous_password_field', count: passwords.length, diagnosis};
      if (submit.length !== 1) return {error: 'ambiguous_button', button: 'submit', count: submit.length, diagnosis};
      return {email, password: passwords[0], submit: submit[0], diagnosis};
    }
    return {error: 'unknown_mode'};
  };
  const fail = (error, extra) => Object.assign(
    {ok: false, error: 'dom_changed', reason: error}, extra || {});
"""

# Read-only structure probe: never writes, never clicks.
LOGIN_PROBE_JS = r"""(async () => {
__HELPERS__
  const a = locate('send_code');
  const b = locate('password');
  if (a.error || b.error) return {ok:false, error:'dom_changed',
    reason:a.error || b.error, diagnosis:(a.diagnosis || b.diagnosis || null)};
  return {ok:true, data:{state:'structure_ok', diagnosis:{
    send:a.diagnosis, password:b.diagnosis,
    codeInputUnverified: true}}};
})()""".replace("__HELPERS__", _HELPERS)

_SEND_BODY = r"""  const r = locate('send_code');
  if (r.error) return fail(r.error, {diagnosis: r.diagnosis || null});
  if (!writeValue(r.email, __value__)) return fail('value_not_applied', {field:'email'});
  r.send.click();
  await wait(650);
  const txt = norm(document.body.innerText);
  if (/频繁|稍后再试|toomany|ratelimit/i.test(txt)) return {ok:false, error:'rate_limited'};
  const dialogs = openDialogs();
  const again = dialogs.filter(d => exact(buttonsIn(d), '发送验证码').length === 1);
  if (!again.length) return {ok:false, error:'dom_changed', reason:'send_button_disappeared'};
  return {ok:true, data:{state:'code_sent', diagnosis:r.diagnosis}};
"""

_VERIFY_BODY = r"""  const r = locate('verify_code');
  // The code input is NOT hard-coded: it only appears after a real send, so
  // locate() either finds one unambiguous field or fails closed here.
  if (r.error) return fail(r.error, {diagnosis: r.diagnosis || null});
  if (!writeValue(r.code, __value__)) return fail('value_not_applied', {field:'code'});
  r.submit.click();
  await wait(400);
  return {ok:true, data:{state:'submitted', diagnosis:r.diagnosis}};
"""

_PASSWORD_BODY = r"""  const r = locate('password');
  if (r.error) return fail(r.error, {diagnosis: r.diagnosis || null});
  if (!writeValue(r.email, __email__)) return fail('value_not_applied', {field:'email'});
  if (!writeValue(r.password, __password__)) return fail('value_not_applied', {field:'password'});
  r.submit.click();
  await wait(400);
  const txt = norm(document.body.innerText);
  if (/密码错误|不正确|incorrect|invalidpassword|锁定|locked/i.test(txt)) {
    return {ok:false, error:'auth_failed'};
  }
  return {ok:true, data:{state:'submitted', diagnosis:r.diagnosis}};
"""

LOGIN_SEND_CODE_DECLARATION = "async function(__value__) {\n" + _HELPERS + _SEND_BODY + "}"
LOGIN_VERIFY_CODE_DECLARATION = "async function(__value__) {\n" + _HELPERS + _VERIFY_BODY + "}"
LOGIN_PASSWORD_DECLARATION = ("async function(__email__, __password__) {\n"
                              + _HELPERS + _PASSWORD_BODY + "}")

DECLARATIONS = {
    "session.login_send_code": LOGIN_SEND_CODE_DECLARATION,
    "session.login_verify_code": LOGIN_VERIFY_CODE_DECLARATION,
    "session.login_password": LOGIN_PASSWORD_DECLARATION,
}

LOGIN_ACTIONS = frozenset({
    "session.login_probe", "session.login_send_code",
    "session.login_verify_code", "session.login_password",
})


def declaration_for(action):
    if action not in DECLARATIONS:
        raise ValueError("Unknown international login action")
    return DECLARATIONS[action]


def argument_for(action, payload):
    """Return ONE value or an ordered list of CDP CallArgument values."""
    if not isinstance(payload, dict):
        raise ValueError("Invalid login payload")
    if action == "session.login_send_code":
        if set(payload) != {"email"}:
            raise ValueError("Only an email address is accepted")
        return [validate_email(payload["email"])]
    if action == "session.login_verify_code":
        if set(payload) != {"code"}:
            raise ValueError("Only a verification code is accepted")
        return [validate_code(payload["code"])]
    if action == "session.login_password":
        if set(payload) != {"email", "password"}:
            raise ValueError("Email and password are required")
        return [validate_email(payload["email"]),
                validate_password(payload["password"])]
    raise ValueError("Unknown international login action")
