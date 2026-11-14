"""Fixed login-page scripts for the official Studio site (CN only).

Design contract (feature/plugin-login experiment, NOT runtime verified):

* The plugin never calls a login HTTP endpoint. It only writes a value into
  the official page's own input and clicks that page's own button. Sending the
  code, verifying it, signing the request and CSRF stay inside the website.
* Every script is a module constant. Values are NEVER interpolated into the
  JavaScript source: they travel as CDP Runtime.callFunctionOn ``arguments``.
* Smart multi-anchor location is paired with a hard structure check. If the
  DOM is ambiguous or unexpected, the script returns ``dom_changed`` and does
  not write a single character or click a single button. The caller must fall
  back to the human browser window (see login_relay.py).
* No cookie / token / storageState reading, no arbitrary caller-provided JS.

Evidence: verification/login-page-probe-0.6.2.json (three-stage read-only
probe). CN site exposes a phone + SMS-code form and a WeChat OAuth button;
there is NO password login entry in the current UI.
"""
from __future__ import annotations

import re

PASSWORD_LOGIN_AVAILABLE = False
PASSWORD_LOGIN_EVIDENCE = "verification/login-page-probe-0.6.2.json:otherMethods.delta"

PHONE_PATTERN = re.compile(r"1[3-9]\d{9}\Z")
CODE_PATTERN = re.compile(r"\d{6}\Z")
MAX_VALUE_LENGTH = 128

# Result codes the Python side understands. Anything unknown is treated as a
# hard failure and falls back immediately (fail-closed).
DOM_CHANGED_ERRORS = frozenset({
    "dom_changed", "ambiguous_field", "field_not_found", "field_overlap",
    "container_mismatch", "unexpected_password_field", "value_not_applied",
    "ambiguous_button", "button_not_found", "wrong_region", "page_not_ready",
})
FATAL_RESULT_ERRORS = frozenset({
    "rate_limited", "invalid_code", "expired_code", "locked", "auth_failed",
    "business_error", "authentication_or_permission_required",
})
SUCCESS_STATES = frozenset({"code_sent", "submitted", "structure_ok"})


def validate_phone(value):
    """Strictly validate a CN mobile number; never log or persist the value."""
    if not isinstance(value, str) or len(value) > MAX_VALUE_LENGTH:
        raise ValueError("invalid_phone")
    value = value.strip()
    if not PHONE_PATTERN.fullmatch(value):
        raise ValueError("invalid_phone")
    return value


def validate_code(value):
    """The CN code input has no maxlength attribute; enforce 6 digits here."""
    if not isinstance(value, str) or len(value) > MAX_VALUE_LENGTH:
        raise ValueError("invalid_code_format")
    value = value.strip()
    if not CODE_PATTERN.fullmatch(value):
        raise ValueError("invalid_code_format")
    return value


# ---------------------------------------------------------------------------
# Shared, fixed JavaScript helpers. They are concatenated into a fixed
# function declaration; no value and no caller text is ever inserted here.
# ---------------------------------------------------------------------------
_HELPERS = r"""  const HOST = 'studio.tripo3d.com';
  const norm = s => String(s == null ? '' : s).replace(/\s+/g, '');
  const visible = el => !!(el && el.getClientRects && el.getClientRects().length);
  const meta = el => [el.getAttribute('placeholder') || '', el.getAttribute('aria-label') || '',
    el.id || '', el.getAttribute('name') || '', el.getAttribute('inputmode') || ''].join(' ').toLowerCase();
  const wait = ms => new Promise(r => setTimeout(r, ms));
  const inputList = () => [].slice.call(document.querySelectorAll('input'))
    .filter(el => visible(el) && ['text', 'tel', 'number', 'search', 'email', 'password', '']
      .indexOf((el.type || '').toLowerCase()) >= 0);
  const buttonList = () => [].slice.call(document.querySelectorAll('button,[role="button"]'))
    .filter(el => visible(el) && !el.disabled);
  // Multi-anchor scoring: exact/strong wording beats weak wording; structural
  // attributes (inputmode, maxlength) add confidence but never decide alone.
  const score = (el, strong, weak) => {
    const m = meta(el);
    let s = 0;
    if (strong.some(k => m.indexOf(k) >= 0)) s += 10;
    else if (weak.some(k => m.indexOf(k) >= 0)) s += 4;
    const mode = (el.getAttribute('inputmode') || '').toLowerCase();
    const max = Number(el.getAttribute('maxlength') || 0);
    if (mode === 'numeric' || mode === 'tel') s += 2;
    if (max === 11 || max === 6 || max === 4) s += 2;
    if ((el.type || '').toLowerCase() === 'text') s += 1;
    return s;
  };
  const pick = (list, strong, weak, minimum) => {
    const ranked = list.map(el => ({el, s: score(el, strong, weak)}))
      .filter(x => x.s >= minimum).sort((a, b) => b.s - a.s);
    if (!ranked.length) return {error: 'field_not_found'};
    if (ranked.length > 1 && ranked[1].s === ranked[0].s) return {error: 'ambiguous_field', count: ranked.length};
    return {el: ranked[0].el, score: ranked[0].s, runnerUp: ranked.length > 1 ? ranked[1].s : 0};
  };
  const commonLoginContainer = (a, b) => {
    const chain = el => { const out = []; let p = el;
      while (p && out.length < 8) { out.push(p); p = p.parentElement; } return out; };
    const ca = chain(a), cb = chain(b);
    return ca.some(x => cb.indexOf(x) >= 0 && (x.getAttribute('role') === 'dialog'
      || x.tagName === 'FORM' || x.getAttribute('data-state') === 'open'
      || (x.querySelectorAll('input').length >= 2 && x.querySelectorAll('button').length >= 1)));
  };
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
  const writeValue = (el, value) => {
    if (!setter || typeof setter.set !== 'function') return false;
    setter.set.call(el, value);                 // Vue-controlled input: native setter
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
    return el.value === value;                // read back BEFORE any click
  };
  const locate = () => {
    if (location.hostname !== HOST) return {error: 'wrong_region'};
    if (document.readyState !== 'complete') return {error: 'page_not_ready'};
    const ins = inputList();
    const passwords = ins.filter(el => (el.type || '').toLowerCase() === 'password');
    if (passwords.length) return {error: 'unexpected_password_field'};
    const phone = pick(ins, ['请输入您的手机号以继续', '手机号', 'phone', 'mobile'],
      ['手机', '账号', 'account'], 10);
    if (phone.error) return {error: phone.error, field: 'phone'};
    const code = pick(ins, ['验证码', 'verificationcode', 'otp', 'code'],
      ['码'], 10);
    if (code.error) return {error: code.error, field: 'code'};
    if (phone.el === code.el) return {error: 'field_overlap'};
    if (!commonLoginContainer(phone.el, code.el)) return {error: 'container_mismatch'};
    const btns = buttonList();
    const send = btns.filter(b => norm(b.innerText).indexOf('发送验证码') >= 0);
    const submit = btns.filter(b => norm(b.innerText) === '登录/注册');
    if (send.length !== 1) return {error: 'ambiguous_button', button: 'send', count: send.length};
    if (submit.length !== 1) return {error: 'ambiguous_button', button: 'submit', count: submit.length};
    return {phone: phone.el, code: code.el, send: send[0], submit: submit[0],
      diagnosis: {phoneScore: phone.score, codeScore: code.score,
        phoneRunnerUp: phone.runnerUp, codeRunnerUp: code.runnerUp,
        inputCount: ins.length, sendCount: 1, submitCount: 1}};
  };
  const fail = (error, extra) => Object.assign({ok: false, error: 'dom_changed', reason: error}, extra || {});
"""

# Read-only structure probe: never writes, never clicks.
LOGIN_PROBE_JS = r"""(async () => {
__HELPERS__
  const r = locate();
  if (r.error) return {ok:false, error:'dom_changed', reason:r.error, diagnosis:r.diagnosis || null};
  return {ok:true, data:{state:'structure_ok', diagnosis:r.diagnosis}};
})()""".replace("__HELPERS__", _HELPERS)

# Fixed function declarations. ``__value__`` is a CDP CallArgument, not text.
_SEND_BODY = r"""  const r = locate();
  if (r.error) return fail(r.error, {diagnosis: r.diagnosis || null});
  if (!writeValue(r.phone, __value__)) return fail('value_not_applied', {field:'phone'});
  r.send.click();
  await wait(650);
  const txt = norm(document.body.innerText);
  if (/频繁|稍后再试|toomany|ratelimit/i.test(txt)) return {ok:false, error:'rate_limited'};
  const again = buttonList().filter(b => norm(b.innerText).indexOf('发送验证码') >= 0);
  if (!again.length) return {ok:false, error:'dom_changed', reason:'send_button_disappeared'};
  return {ok:true, data:{state:'code_sent', countdownHint: norm(again[0].innerText).slice(0, 40),
    diagnosis:r.diagnosis}};
"""

_VERIFY_BODY = r"""  const r = locate();
  if (r.error) return fail(r.error, {diagnosis: r.diagnosis || null});
  if (!writeValue(r.code, __value__)) return fail('value_not_applied', {field:'code'});
  r.submit.click();
  await wait(400);
  // Success is NEVER inferred from the page: assets.list decides later.
  return {ok:true, data:{state:'submitted', diagnosis:r.diagnosis}};
"""

LOGIN_SEND_CODE_DECLARATION = "async function(__value__) {\n" + _HELPERS + _SEND_BODY + "}"
LOGIN_VERIFY_CODE_DECLARATION = "async function(__value__) {\n" + _HELPERS + _VERIFY_BODY + "}"

# 未登录时工作台是"游客态"：页面正常渲染，但**没有登录表单**，只有一个「注册/登录」
# 按钮。此前的代填假设弹窗已经打开——用户得先自己点那一下，这就是"必须去外部网页
# 操作一次"的根源。这个声明把"点开"也收进插件，规则与代填一致：多锚点定位、
# 歧义即放弃（一个字符都不写、不点）、可用性靠"输入框真的出现了"来确认。
LOGIN_OPEN_JS = r"""(async () => {
  if (location.hostname !== 'studio.tripo3d.com') return {ok:false, error:'wrong_region'};
  const norm = (s) => (s || '').replace(/\s+/g, '').toLowerCase();
  // 幂等：登录框已经开着就直接返回。否则会去点第二个「登录/注册」入口，
  // 既触发了歧义保护（两条入口同时存在），也可能把已打开的弹窗关掉。
  const formVisible = () => Array.from(document.querySelectorAll('input')).some((el) => {
    const meta = [el.placeholder, el.getAttribute('aria-label'), el.id, el.name,
                  el.inputMode].join(' ').toLowerCase();
    return /手机号|phone|mobile|验证码|code|otp/.test(meta) ||
           el.inputMode === 'numeric' || el.type === 'tel';
  });
  if (formVisible()) return {ok:true, data:{state:'already_open'}};
  const cands = Array.from(document.querySelectorAll('button,a,[role="button"]'))
    .filter((el) => {
      const t = norm(el.innerText);
      return t && /^(注册\/?登录|登录\/?注册|登录|login|signin)$/.test(t);
    });
  if (!cands.length) return {ok:false, error:'button_not_found'};
  let target = cands[0];
  if (cands.length > 1) {
    const exact = cands.filter((el) => /注册\/?登录|登录\/?注册/.test(norm(el.innerText)));
    if (exact.length !== 1) return {ok:false, error:'ambiguous_button', count:cands.length};
    target = exact[0];
  }
  target.click();
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  for (let i = 0; i < 10; i++) {
    await wait(300);
    if (formVisible()) return {ok:true, data:{state:'modal_open', waitedMs:i*300}};
  }
  return {ok:false, error:'modal_not_open'};
})()"""

DECLARATIONS = {
    "session.login_open": LOGIN_OPEN_JS,
    "session.login_send_code": LOGIN_SEND_CODE_DECLARATION,
    "session.login_verify_code": LOGIN_VERIFY_CODE_DECLARATION,
}

LOGIN_ACTIONS = frozenset({
    "session.login_open", "session.login_probe", "session.login_send_code",
    "session.login_verify_code",
    "session.login_password",  # OV only; implementation lives in login_scripts_intl.py
})


def declaration_for(action):
    """Return a fixed function declaration; raises for anything unrecognised."""
    if action not in DECLARATIONS:
        raise ValueError("Unknown login action")
    return DECLARATIONS[action]


def argument_for(action, payload):
    """Validate and return ONE CDP CallArgument value, never a JS fragment."""
    if not isinstance(payload, dict):
        raise ValueError("Invalid login payload")
    if action == "session.login_send_code":
        if set(payload) != {"phone"}:
            raise ValueError("Only a phone number is accepted")
        return validate_phone(payload["phone"])
    if action == "session.login_verify_code":
        if set(payload) != {"code"}:
            raise ValueError("Only a verification code is accepted")
        return validate_code(payload["code"])
    raise ValueError("Unknown login action")


def classify(result):
    """Map a page reply to (kind, user_message) for the relay state machine."""
    if not isinstance(result, dict):
        return "fallback", "官网页面返回异常，已转人工登录窗口。"
    if not result.get("ok"):
        error = str(result.get("error") or "")
        reason = str(result.get("reason") or "")
        if error == "rate_limited":
            return "fatal", "官网提示操作过于频繁，请稍后在窗口中手动登录。"
        if error in DOM_CHANGED_ERRORS or reason:
            return "fallback", "官网登录页结构已变化或无法确认（%s），已转人工登录窗口。" % (reason or error)
        if error in FATAL_RESULT_ERRORS:
            return "fatal", "官网拒绝了本次登录（%s），请在窗口中手动登录。" % error
        return "fallback", "官网登录未能完成（%s），已转人工登录窗口。" % (error or "未知错误")
    state = str((result.get("data") or {}).get("state") or "")
    if state not in SUCCESS_STATES:
        return "fallback", "官网登录返回了未知状态，已转人工登录窗口。"
    return state, "结构自检通过，已由官网页面发送验证码。" if state == "code_sent" else (
        "结构自检通过。" if state == "structure_ok" else "已提交验证码，正在确认登录态。")
