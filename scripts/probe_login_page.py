"""P0 read-only probe of the official Studio login UI (design gate).

Three stages, all read-only:

1. Dump the unauthenticated landing page DOM.
2. If the login form is not in the DOM, click ONLY the "注册/登录" entry
   button to reveal it, then dump the resulting modal / route DOM.
3. Click ONLY the "其他登录方式" label (never the WeChat/OAuth button)
   and dump again, to check whether a password/email entry exists.

It never types a value, requests a verification code, submits a form, reads
cookies/tokens/storage, or accepts caller-provided JavaScript. It uses a
private CDP port and a private profile and never touches the 9223 session.

Evidence: verification/login-page-probe-0.6.2.json
"""
from __future__ import annotations
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "verification" / "login-page-probe-0.6.2.json"
PORT = 9333
HOST = "studio.tripo3d.com"
URL = "https://" + HOST + "/workspace/generate"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

# Fixed read-only script. The string is a module constant, never derived from
# a command line argument, config file or user input.
READ_JS = r"""(() => {
  const clip = (s, n) => String(s == null ? '' : s).replace(/\s+/g, ' ').trim().slice(0, n);
  const attrs = el => ({tag: el.tagName.toLowerCase(), type: (el.type || el.getAttribute('type') || '').toLowerCase(),
    name: el.getAttribute('name') || '', id: el.id || '',
    placeholder: el.getAttribute('placeholder') || '',
    autocomplete: el.getAttribute('autocomplete') || '',
    ariaLabel: el.getAttribute('aria-label') || '',
    role: el.getAttribute('role') || '', inputmode: el.getAttribute('inputmode') || '',
    maxlength: el.getAttribute('maxlength') || '',
    outer: clip(el.outerHTML, 240)});
  const inputs = [].slice.call(document.querySelectorAll('input')).slice(0, 30).map(attrs);
  const buttons = [].slice.call(document.querySelectorAll('button,[role="button"],a[href]'))
    .slice(0, 60).map(el => ({tag: el.tagName.toLowerCase(), text: clip(el.innerText, 60),
      id: el.id || '', role: el.getAttribute('role') || '',
      ariaLabel: el.getAttribute('aria-label') || '',
      disabled: !!el.disabled, href: clip(el.getAttribute('href'), 80)}));
  const kw = /登录|注册|验证码|手机号|邮箱|密码|发送|继续|Sign|Login|Email|Password|Code|Verify/;
  const textHits = [].slice.call(document.querySelectorAll('h1,h2,h3,p,span,label,div'))
    .filter(el => el.children.length === 0 && kw.test(clip(el.innerText, 40)))
    .slice(0, 40).map(el => ({tag: el.tagName.toLowerCase(), text: clip(el.innerText, 60),
      id: el.id || '', cls: clip(el.className, 80)}));
  const dialogs = [].slice.call(document.querySelectorAll('[role="dialog"],[data-state="open"],[id^="reka-"],dialog'))
    .slice(0, 25).map(el => ({tag: el.tagName.toLowerCase(), id: el.id || '',
      role: el.getAttribute('role') || '', state: el.getAttribute('data-state') || '',
      cls: clip(el.className, 80), text: clip(el.innerText, 120)}));
  let hasRequestClient = false;
  try { hasRequestClient = typeof window.useNuxtApp?.().$request === 'function'; } catch {}
  return {
    href: location.href, hostname: location.hostname, pathname: location.pathname,
    title: clip(document.title, 120), readyState: document.readyState,
    nuxt: typeof window.useNuxtApp === 'function', hasRequestClient,
    inputCount: document.querySelectorAll('input').length,
    formCount: document.querySelectorAll('form').length,
    iframeCount: document.querySelectorAll('iframe').length,
    shadowHostCount: [].slice.call(document.querySelectorAll('*')).filter(el => el.shadowRoot).length,
    inputs, buttons, textHits, dialogs
  };
})()"""

# Fixed script: ONLY opens the login UI. No value is written, no code is
# requested, no form is submitted, no navigation to a third-party OAuth host.
OPEN_LOGIN_JS = r"""(() => {
  const norm = s => String(s || '').replace(/\s+/g, '');
  const candidates = [].slice.call(document.querySelectorAll('button,[role="button"]'));
  const b = candidates.find(x => norm(x.innerText).includes('注册/登录'))
         || candidates.find(x => /^(登录|注册|Sign in|Log in)$/.test(norm(x.innerText)));
  if (!b) return {ok:false,error:'login_entry_not_found'};
  const before = {text: String(b.innerText||'').trim().slice(0,40), id: b.id||'',
    href: location.href, pathname: location.pathname};
  b.click();
  return {ok:true,data:before};
})()"""

# Fixed script: ONLY toggles the "other login methods" label. It deliberately
# refuses to click anything containing 微信/WeChat/Google/Apple or a submit
# button, so no OAuth flow and no form submission can ever be triggered.
EXPAND_OTHER_JS = r"""(() => {
  const norm = s => String(s || '').replace(/\s+/g, '');
  const leaves = [].slice.call(document.querySelectorAll('div,span,p,button,label,li'))
    .filter(el => el.children.length === 0);
  const target = leaves.find(el => norm(el.innerText) === '其他登录方式')
              || leaves.find(el => norm(el.innerText) === '其他方式登录');
  if (!target) return {ok:false, error:'other_methods_label_not_found'};
  const txt = norm(target.innerText);
  if (/微信|WeChat|Google|Apple|登录\/注册|发送验证码/.test(txt)) {
    return {ok:false, error:'unsafe_target_refused'};
  }
  const before = {tag: target.tagName.toLowerCase(), text: txt,
    cls: String(target.className || '').slice(0, 80),
    parentText: String(target.parentElement?.innerText || '').replace(/\s+/g, ' ').slice(0, 120),
    href: location.href, pathname: location.pathname};
  target.click();
  return {ok:true, data:before};
})()"""

# CDP requests must bypass the environment proxy; the browser keeps the
# original environment so it can reach the public site.
ORIGINAL_ENV = dict(os.environ)
for _key in list(os.environ):
    if "proxy" in _key.lower():
        del os.environ[_key]
LOCAL = build_opener(ProxyHandler({}))


def cdp_json(path, timeout=3.0):
    with LOCAL.open("http://127.0.0.1:%d%s" % (PORT, path), timeout=timeout) as response:
        return json.load(response)


def wait_for_cdp(deadline_seconds=20):
    last = ""
    deadline = time.monotonic() + deadline_seconds
    while time.monotonic() < deadline:
        try:
            version = cdp_json("/json/version", 1.0)
            if str(version.get("Browser", "")).startswith(("Edg/", "Chrome/", "Chromium/")):
                return version
        except Exception as exc:
            last = type(exc).__name__ + ": " + str(exc)[:120]
        time.sleep(0.4)
    raise RuntimeError("cdp_not_ready: " + last)


def list_pages():
    targets = cdp_json("/json/list", 3.0)
    pages = [t for t in targets if t.get("type") == "page"]
    host_pages = [t for t in pages if urlsplit(t.get("url", "")).hostname == HOST]
    return pages, host_pages


def wait_for_studio_page(deadline_seconds=25):
    last = []
    deadline = time.monotonic() + deadline_seconds
    while time.monotonic() < deadline:
        try:
            pages, host_pages = list_pages()
            if host_pages:
                return host_pages, pages
            last = [str(t.get("url", ""))[:120] for t in pages]
        except Exception:
            pass
        time.sleep(0.6)
    raise RuntimeError("studio_page_not_found: " + json.dumps(last, ensure_ascii=False)[:300])


def evaluate(ws_url, expression, timeout_ms=20000):
    import websocket
    ws = websocket.create_connection(ws_url, timeout=timeout_ms / 1000 + 8,
                                     suppress_origin=True,
                                     http_no_proxy=["127.0.0.1", "localhost"])
    try:
        ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
            "expression": expression, "returnByValue": True,
            "awaitPromise": True, "timeout": timeout_ms}}))
        while True:
            message = json.loads(ws.recv())
            if message.get("id") == 1:
                break
        if message.get("error") or message.get("result", {}).get("exceptionDetails"):
            raise RuntimeError("evaluate_failed: " + json.dumps(message.get("error")
                or message.get("result", {}).get("exceptionDetails"), ensure_ascii=False)[:300])
        value = message.get("result", {}).get("result", {}).get("value")
        if not isinstance(value, dict):
            raise RuntimeError("evaluate_no_object")
        return value
    finally:
        ws.close()


def describe_field(item):
    return " ".join([item.get("type", ""), item.get("name", ""), item.get("id", ""),
                     item.get("placeholder", ""), item.get("ariaLabel", ""),
                     item.get("outer", "")])


def form_fields(dom):
    inputs = dom.get("inputs", [])
    # el.type resolves implicit type="text"; keep "" for older snapshots.
    typed = [i for i in inputs if i.get("type") in
             {"", "text", "email", "tel", "password", "number", "search"}]
    identity = [i for i in typed if re.search(
        r"email|mail|phone|mobile|account|user|邮箱|手机|账号", describe_field(i), re.I)]
    code = [i for i in typed if re.search(
        r"code|otp|verif|验证码", describe_field(i), re.I)
        or i.get("maxlength") in {"6", "4"}]
    password = [i for i in typed if i.get("type") == "password"
                or re.search(r"password|密码", describe_field(i), re.I)]
    return typed, identity, code, password


def verdict(dom_before, dom_after, pages_before, pages_after, host_pages_before,
            host_pages_after, opened):
    dom = dom_after or dom_before
    inputs = dom.get("inputs", [])
    buttons = dom.get("buttons", [])
    typed, identity, code, password = form_fields(dom)
    login_buttons = [b for b in buttons
                     if "发送至 3D 软件" not in b.get("text", "")
                     and re.search(
        r"登录|注册|验证码|发送验证码|继续|Sign|Login|Continue|Submit|Get code|确定|确认",
        b.get("text", "") + " " + b.get("ariaLabel", ""), re.I)]
    text_blob = (" ".join(x.get("text", "") for x in dom.get("textHits", []))
                 + " " + " ".join(describe_field(i) for i in inputs))
    phone_hint = bool(re.search(r"手机号|短信|手机验证", text_blob))
    email_hint = bool(re.search(r"邮箱|邮件|email", text_blob, re.I))
    entry = [b for b in dom_before.get("buttons", []) if re.search(
        r"注册/登录|^登录$|Sign in|Log in", b.get("text", ""), re.I)]
    form_detected = bool(typed or password)
    separate_page = len(host_pages_after) > len(host_pages_before)
    route_changed = dom.get("pathname") != dom_before.get("pathname")
    if not form_detected:
        recommendation = "blocked: login form did not appear; needs headed-mode inspection"
    elif len(host_pages_after) != 1:
        recommendation = "caution: multiple same-host pages break the _evaluate unique-page gate"
    else:
        recommendation = "proceed: fixed login scripts can be designed from this evidence"
    return {
        "sameHost": dom.get("hostname") == HOST,
        "uniqueStudioPageBefore": len(host_pages_before) == 1,
        "uniqueStudioPageAfter": len(host_pages_after) == 1,
        "pageCountBefore": len(pages_before), "pageCountAfter": len(pages_after),
        "hostPageCountBefore": len(host_pages_before),
        "hostPageCountAfter": len(host_pages_after),
        "loginEntryDetected": bool(entry),
        "loginEntryClicked": opened,
        "loginFormDetected": form_detected,
        "loginUiIsSamePageModal": bool(form_detected) and not route_changed and not separate_page,
        "loginOpensSeparatePage": separate_page,
        "loginRouteChanged": route_changed,
        "loginPathnameAfter": dom.get("pathname"),
        "identityField": "phone" if phone_hint and not email_hint else
                         "email" if email_hint and not phone_hint else
                         "ambiguous" if phone_hint and email_hint else "unknown",
        "textInputCandidates": [i.get("id") or i.get("name") or i.get("placeholder")
                                for i in typed][:10],
        "identityCandidates": [i.get("id") or i.get("name") or i.get("placeholder")
                               for i in identity][:8],
        "codeCandidates": [i.get("id") or i.get("name") or i.get("placeholder")
                           for i in code][:8],
        "passwordCandidates": [i.get("id") or i.get("name") for i in password][:8],
        "loginButtonCandidates": [b.get("text") or b.get("ariaLabel")
                                  for b in login_buttons][:12],
        "modalOrIframe": bool(dom.get("dialogs")) or dom.get("iframeCount", 0) > 0,
        "shadowDom": dom.get("shadowHostCount", 0) > 0,
        "nuxtClientAvailable": bool(dom.get("hasRequestClient")),
        "recommendation": recommendation,
    }


def other_methods_delta(before_dom, after_dom):
    """Compare two read-only DOM snapshots; never interprets values."""
    def fields(dom):
        return [i for i in dom.get("inputs", [])
                if i.get("type") in {"", "text", "email", "tel", "password",
                                     "number", "search"}]
    def buttons(dom):
        return [str(b.get("text") or b.get("ariaLabel") or "").strip()
                for b in dom.get("buttons", [])]
    before_b, after_b = buttons(before_dom), buttons(after_dom)
    new_buttons = [b for b in after_b if b and b not in before_b]
    _, _, _, pwd_before = form_fields(before_dom)
    _, _, _, pwd_after = form_fields(after_dom)
    after_inputs = fields(after_dom)
    password_inputs = [i for i in after_inputs
                       if i.get("type") == "password"
                       or re.search(r"password|密码", describe_field(i), re.I)]
    email_or_account = [i for i in after_inputs
                        if re.search(r"邮箱|邮件|email|账号|account", describe_field(i), re.I)]
    return {
        "passwordEntryBefore": bool(pwd_before),
        "passwordInputsAfter": [{
            "placeholder": i.get("placeholder", ""),
            "type": i.get("type", ""),
            "id": i.get("id", ""),
            "outer": i.get("outer", "")} for i in password_inputs],
        "emailOrAccountInputsAfter": [i.get("placeholder", "") or i.get("id", "")
                                      for i in email_or_account][:8],
        "newButtons": new_buttons[:20],
        "textHitsAfter": [h.get("text", "") for h in after_dom.get("textHits", [])][:30],
        "inputCountBefore": before_dom.get("inputCount", 0),
        "inputCountAfter": after_dom.get("inputCount", 0),
        "hostnameAfter": after_dom.get("hostname", ""),
        "pathnameAfter": after_dom.get("pathname", ""),
        "passwordLoginAvailable": bool(password_inputs),
        "recommendation": (
            "password-login-entry-found" if password_inputs else
            "no-password-entry: cn site offers phone code + WeChat only"),
    }


def main():
    report = {
        "probe": "login-ui-readonly-three-stage",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "region": "cn", "host": HOST, "url": URL, "port": PORT,
        "mode": "isolated-headless-edge",
        "safety": {"typed": False, "submitted": False, "codeSent": False,
                   "clickedSubmitOrSendCode": False, "cookieRead": False,
                   "tokenRead": False, "storageStateRead": False,
                   "callerProvidedJs": False, "existing9223Touched": False,
                   "clickedLoginEntryOnly": False,
                   "clickedOtherMethodsLabelOnly": False,
                   "clickedWeChatOrOAuth": False,
                   "clickedSubmitOrSendCodeAfterExpand": False},
        "ok": False,
    }
    proc = None
    profile = Path(tempfile.mkdtemp(prefix="TripoMaxAI-login-probe-"))
    report["profile"] = str(profile)
    try:
        if not Path(EDGE).is_file():
            raise RuntimeError("edge_not_found")
        args = [EDGE, "--headless=new", "--disable-gpu",
                "--remote-debugging-address=127.0.0.1",
                "--remote-debugging-port=%d" % PORT,
                "--user-data-dir=" + str(profile),
                "--no-first-run", "--no-default-browser-check",
                "--disable-background-timer-throttling",
                "--disable-features=CalculateNativeWinOcclusion", URL]
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                env=ORIGINAL_ENV)
        report["browserPid"] = proc.pid
        report["browserVersion"] = wait_for_cdp().get("Browser", "")
        host_pages_before, pages_before = wait_for_studio_page()
        time.sleep(4.0)
        host_pages_before, pages_before = wait_for_studio_page(10)
        report["pageTargetsBefore"] = [{"url": str(t.get("url", ""))[:200],
                                        "type": t.get("type")} for t in pages_before]

        dom_before = evaluate(host_pages_before[0]["webSocketDebuggerUrl"], READ_JS)
        report["domBefore"] = dom_before

        opened = False
        dom_after = None
        _, _, _, password_before = form_fields(dom_before)
        if not password_before and not [i for i in dom_before.get("inputs", [])
                                        if i.get("type") in {"text", "email", "tel"}]:
            reply = evaluate(host_pages_before[0]["webSocketDebuggerUrl"], OPEN_LOGIN_JS)
            report["loginEntryAction"] = reply
            opened = bool(reply.get("ok"))
            report["safety"]["clickedLoginEntryOnly"] = opened
            if opened:
                time.sleep(3.5)
                pages_after, host_pages_after = list_pages()
                report["pageTargetsAfter"] = [
                    {"url": str(t.get("url", ""))[:200], "type": t.get("type")}
                    for t in pages_after]
                snapshots = []
                for page in host_pages_after[:3]:
                    try:
                        snapshots.append(evaluate(page["webSocketDebuggerUrl"], READ_JS))
                    except Exception as exc:
                        snapshots.append({"evaluateError": str(exc)[:200]})
                report["domAfterPages"] = snapshots
                usable = [d for d in snapshots if "inputs" in d]
                if usable:
                    dom_after = max(usable, key=lambda d: len(form_fields(d)[0]))
                report["domAfter"] = dom_after
        else:
            pages_after, host_pages_after = pages_before, host_pages_before

        # ---- Stage 3: reveal "other login methods" (read-only) ----
        report["otherMethods"] = {"attempted": False}
        if dom_after is not None:
            try:
                _, host_now = list_pages()
                if host_now:
                    reply3 = evaluate(host_now[0]["webSocketDebuggerUrl"],
                                      EXPAND_OTHER_JS)
                    report["otherMethods"]["attempted"] = True
                    report["otherMethods"]["action"] = reply3
                    clicked = bool(reply3.get("ok"))
                    report["safety"]["clickedOtherMethodsLabelOnly"] = clicked
                    if clicked:
                        time.sleep(2.0)
                        dom_third = evaluate(host_now[0]["webSocketDebuggerUrl"],
                                             READ_JS)
                        report["domThird"] = dom_third
                        report["otherMethods"]["delta"] = other_methods_delta(
                            dom_after, dom_third)
            except Exception as exc:
                report["otherMethods"]["error"] = type(exc).__name__ + ": " + str(exc)[:200]

        if "pageTargetsAfter" not in report:
            pages_after, host_pages_after = list_pages()
            report["pageTargetsAfter"] = [
                {"url": str(t.get("url", ""))[:200], "type": t.get("type")}
                for t in pages_after]
        report["verdict"] = verdict(dom_before, dom_after, pages_before,
                                    pages_after, host_pages_before,
                                    host_pages_after, opened)
        report["ok"] = True
    except Exception as exc:
        report["error"] = type(exc).__name__ + ": " + str(exc)[:500]
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=6)
            except Exception:
                proc.kill()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    v = report.get("verdict", {})
    print(json.dumps({"ok": report["ok"], "error": report.get("error", ""),
                      "recommendation": v.get("recommendation", ""),
                      "loginFormDetected": v.get("loginFormDetected", False),
                      "identityField": v.get("identityField", ""),
                      "codeCandidates": v.get("codeCandidates", []),
                      "hostPageCountAfter": v.get("hostPageCountAfter", 0),
                      "otherMethods": report.get("otherMethods", {}).get("delta", {}),
                      "evidence": str(OUT)}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
