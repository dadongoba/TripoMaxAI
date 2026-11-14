"""P0 read-only probe of the INTERNATIONAL Studio login UI.

Four stages, all read-only:

1. Dump the unauthenticated landing / workspace DOM.
2. Click ONLY the "注册/登录 / Sign up / Log in" entry to reveal the modal.
3. If an email/password chooser appears, click ONLY "Continue with Email"
   (or the password tab) to reveal the actual form, then dump again.
4. Record (never click) every OAuth / send-code / submit button.

Never types a value, requests a code, submits a form, reads cookies/tokens/
storage, follows an OAuth redirect, or accepts caller-provided JavaScript.

Isolation: private CDP port 9334, private Edge profile, private short-lived
local proxy kernel. The existing 9223 Studio session is never touched. The
subscription URL and proxy credentials stay in memory only.

Evidence: verification/login-page-probe-intl-0.6.2.json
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
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "verification" / "login-page-probe-intl-0.6.2.json"
PORT = 9334
HOST = "studio.tripo3d.ai"
URL = "https://" + HOST + "/zh/workspace/generate"
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

# CDP requests are strictly local and must bypass every proxy. The browser
# gets an explicit --proxy-server instead, so its environment is also cleaned.
for _key in list(os.environ):
    if _key.lower().endswith("_proxy"):
        os.environ.pop(_key, None)
LOCAL = build_opener(ProxyHandler({}))
BROWSER_ENV = dict(os.environ)

# ---------------------------------------------------------------------------
# Fixed read-only scripts. None of them is derived from user input.
# ---------------------------------------------------------------------------
READ_JS = r"""(() => {
  const clip = (s, n) => String(s == null ? '' : s).replace(/\s+/g, ' ').trim().slice(0, n);
  const attrs = el => ({tag: el.tagName.toLowerCase(),
    type: (el.type || el.getAttribute('type') || '').toLowerCase(),
    name: el.getAttribute('name') || '', id: el.id || '',
    placeholder: el.getAttribute('placeholder') || '',
    autocomplete: el.getAttribute('autocomplete') || '',
    ariaLabel: el.getAttribute('aria-label') || '',
    role: el.getAttribute('role') || '', inputmode: el.getAttribute('inputmode') || '',
    maxlength: el.getAttribute('maxlength') || '',
    outer: clip(el.outerHTML, 240)});
  const inputs = [].slice.call(document.querySelectorAll('input')).slice(0, 30).map(attrs);
  const buttons = [].slice.call(document.querySelectorAll('button,[role="button"],a[href]'))
    .slice(0, 80).map(el => ({tag: el.tagName.toLowerCase(), text: clip(el.innerText, 70),
      id: el.id || '', role: el.getAttribute('role') || '',
      ariaLabel: el.getAttribute('aria-label') || '',
      disabled: !!el.disabled, href: clip(el.getAttribute('href'), 100)}));
  const kw = /登录|注册|验证码|手机号|邮箱|邮件|密码|发送|继续|Sign|Log ?in|Email|Password|Code|Verify|Continue|Get code|OAuth|Google|Apple|Discord|Microsoft|Facebook/;
  const textHits = [].slice.call(document.querySelectorAll('h1,h2,h3,p,span,label,div'))
    .filter(el => el.children.length === 0 && kw.test(clip(el.innerText, 50)))
    .slice(0, 60).map(el => ({tag: el.tagName.toLowerCase(), text: clip(el.innerText, 70),
      id: el.id || '', cls: clip(el.className, 80)}));
  const dialogs = [].slice.call(document.querySelectorAll('[role="dialog"],[data-state="open"],[id^="reka-"],dialog'))
    .slice(0, 25).map(el => ({tag: el.tagName.toLowerCase(), id: el.id || '',
      role: el.getAttribute('role') || '', state: el.getAttribute('data-state') || '',
      cls: clip(el.className, 80), text: clip(el.innerText, 140)}));
  let hasRequestClient = false;
  try { hasRequestClient = typeof window.useNuxtApp?.().$request === 'function'; } catch {}
  return {
    href: location.href, hostname: location.hostname, pathname: location.pathname,
    title: clip(document.title, 140), readyState: document.readyState,
    nuxt: typeof window.useNuxtApp === 'function', hasRequestClient,
    inputCount: document.querySelectorAll('input').length,
    formCount: document.querySelectorAll('form').length,
    iframeCount: document.querySelectorAll('iframe').length,
    shadowHostCount: [].slice.call(document.querySelectorAll('*')).filter(el => el.shadowRoot).length,
    inputs, buttons, textHits, dialogs
  };
})()"""

# Every click script carries the same refusal guard: an OAuth provider,
# send-code or submit control is NEVER a valid probe target.
_GUARD = r"""  const UNSAFE = /微信|WeChat|Google|Apple|Discord|Microsoft|Facebook|Twitter|发送验证码|获取验证码|Sendcode|Getcode|提交|提交登录|Submit|Verify|确认/;
  const norm = s => String(s || '').replace(/\s+/g, '');
  const leaves = () => [].slice.call(document.querySelectorAll('button,[role="button"],a,div,span,p,label,li'))
    .filter(el => el.children.length === 0 && el.getClientRects().length);
"""

OPEN_LOGIN_JS = r"""(() => {
__GUARD__
  const all = [].slice.call(document.querySelectorAll('button,[role="button"],a,div,span,p,label'))
    .filter(el => el.getClientRects().length &&
      /^(注册\/登录|登录|注册|Signup|SignUp|Login|SignIn)$/i.test(norm(el.innerText)));
  if (!all.length) return {ok:false,error:'login_entry_not_found'};
  const rank = el => el.tagName === 'BUTTON' ? 4 :
                     el.getAttribute('role') === 'button' ? 3 :
                     el.tagName === 'A' ? 2 : 1;
  all.sort((a,b) => rank(b)-rank(a) || a.querySelectorAll('*').length - b.querySelectorAll('*').length);
  const b = all[0];
  if (UNSAFE.test(norm(b.innerText))) return {ok:false,error:'unsafe_target_refused'};
  const before = {text: String(b.innerText||'').trim().slice(0,50), id: b.id||'',
    tag: b.tagName.toLowerCase(), candidates: all.length,
    href: location.href, pathname: location.pathname};
  try {
    b.dispatchEvent(new PointerEvent('pointerdown', {bubbles:true}));
    b.dispatchEvent(new MouseEvent('mousedown', {bubbles:true}));
    b.dispatchEvent(new PointerEvent('pointerup', {bubbles:true}));
    b.dispatchEvent(new MouseEvent('mouseup', {bubbles:true}));
    b.click();
    b.dispatchEvent(new MouseEvent('click', {bubbles:true}));
  } catch(e) { return {ok:false,error:'click_failed',data:before}; }
  return {ok:true,data:before};
})()""".replace("__GUARD__", _GUARD)

# Stage 3: reveal the email/password chooser's actual form. Only the entry
# labelled "Continue with Email / 邮箱 / password tab" may be clicked.
EMAIL_ENTRY_JS = r"""(() => {
__GUARD__
  const candidates = leaves();
  const wanted = /继续使用电子邮件|使用邮箱|邮箱登录|邮箱验证|ContinuewithEmail|Email|密码登录|Usepassword|Password/;
  const b = candidates.find(x => wanted.test(norm(x.innerText)) &&
    !UNSAFE.test(norm(x.innerText)));
  if (!b) return {ok:false,error:'email_entry_not_found'};
  const before = {text: String(b.innerText||'').trim().slice(0,50), id: b.id||'',
    tag: b.tagName.toLowerCase(), href: location.href, pathname: location.pathname};
  b.click();
  return {ok:true,data:before};
})()""".replace("__GUARD__", _GUARD)

PASSWORD_TAB_JS = r"""(() => {
__GUARD__
  const candidates = leaves();
  const wanted = /密码登录|使用密码|Passwordlogin|Signinwithpassword|Usepassword|Password$/;
  const b = candidates.find(x => wanted.test(norm(x.innerText)) &&
    !UNSAFE.test(norm(x.innerText)));
  if (!b) return {ok:false,error:'password_tab_not_found'};
  const before = {text: String(b.innerText||'').trim().slice(0,50), id: b.id||'',
    tag: b.tagName.toLowerCase(), href: location.href, pathname: location.pathname};
  b.click();
  return {ok:true,data:before};
})()""".replace("__GUARD__", _GUARD)


def cdp_json(path, timeout=3.0):
    with LOCAL.open("http://127.0.0.1:%d%s" % (PORT, path), timeout=timeout) as response:
        return json.load(response)


def wait_for_cdp(deadline_seconds=25):
    last = ""
    deadline = time.monotonic() + deadline_seconds
    while time.monotonic() < deadline:
        try:
            version = cdp_json("/json/version", 1.5)
            if str(version.get("Browser", "")).startswith(("Edg/", "Chrome/", "Chromium/")):
                return version
        except Exception as exc:
            last = type(exc).__name__ + ": " + str(exc)[:120]
        time.sleep(0.4)
    raise RuntimeError("cdp_not_ready: " + last)


def list_pages():
    targets = cdp_json("/json/list", 4.0)
    pages = [t for t in targets if t.get("type") == "page"]
    host_pages = [t for t in pages if urlsplit(t.get("url", "")).hostname == HOST]
    return pages, host_pages


def wait_for_studio_page(deadline_seconds=45):
    last = []
    deadline = time.monotonic() + deadline_seconds
    while time.monotonic() < deadline:
        try:
            pages, host_pages = list_pages()
            if host_pages:
                return host_pages, pages
            last = [str(t.get("url", ""))[:140] for t in pages]
        except Exception:
            pass
        time.sleep(0.8)
    raise RuntimeError("studio_page_not_found: " + json.dumps(last, ensure_ascii=False)[:400])


def evaluate(ws_url, expression, timeout_ms=25000):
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
            raise RuntimeError("evaluate_failed: " + json.dumps(
                message.get("error") or message.get("result", {}).get("exceptionDetails"),
                ensure_ascii=False)[:300])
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
    typed = [i for i in inputs if i.get("type") in
             {"", "text", "email", "tel", "password", "number", "search"}]
    identity = [i for i in typed if re.search(
        r"email|mail|phone|mobile|account|user|邮箱|邮件|手机|账号", describe_field(i), re.I)]
    code = [i for i in typed if re.search(r"code|otp|verif|验证码", describe_field(i), re.I)
            or i.get("maxlength") in {"6", "4"}]
    password = [i for i in typed if i.get("type") == "password"
                or re.search(r"password|密码", describe_field(i), re.I)]
    return typed, identity, code, password


def button_labels(dom):
    return [str(b.get("text") or b.get("ariaLabel") or "").strip()
            for b in dom.get("buttons", [])]


def collect_ui(dom):
    """Read-only classification of the login controls actually seen."""
    typed, identity, code, password = form_fields(dom)
    labels = button_labels(dom)
    blob = " ".join(labels + [x.get("text", "") for x in dom.get("textHits", [])]
                    + [describe_field(i) for i in typed])
    oauth = sorted({name for name, pattern in (
        ("Google", r"google"), ("Apple", r"apple"), ("Discord", r"discord"),
        ("Microsoft", r"microsoft"), ("Facebook", r"facebook"),
        ("X/Twitter", r"twitter|x\(|xtwitter"), ("WeChat", r"微信|wechat"))
        if re.search(pattern, blob, re.I)})
    send = [x for x in labels if re.search(
        r"发送验证码|获取验证码|Sendcode|SendCode|Getcode|Sendverification", re.sub(r"\s+", "", x), re.I)]
    submit = [x for x in labels if re.search(
        r"^(登录|注册|登录/注册|Signin|Login|Submit|Continue|确认)$", re.sub(r"\s+", "", x), re.I)]
    email_hint = bool(re.search(r"邮箱|邮件|email", blob, re.I))
    phone_hint = bool(re.search(r"手机号|短信|手机验证|phone|mobile", blob, re.I))
    return {
        "inputCount": dom.get("inputCount", 0),
        "typedInputCount": len(typed),
        "identityCandidates": [i.get("placeholder") or i.get("id") or i.get("name") or "?"
                               for i in identity][:10],
        "codeCandidates": [i.get("placeholder") or i.get("id") or i.get("name") or "?"
                           for i in code][:10],
        "passwordInputs": [{"placeholder": i.get("placeholder", ""),
                            "type": i.get("type", ""), "id": i.get("id", ""),
                            "maxlength": i.get("maxlength", "")}
                           for i in password][:10],
        "oauthButtons": oauth,
        "sendCodeButtons": send[:10],
        "submitButtons": submit[:10],
        "identityField": ("email" if email_hint and not phone_hint else
                          "phone" if phone_hint and not email_hint else
                          "ambiguous" if email_hint and phone_hint else "unknown"),
        "passwordLoginAvailable": bool(password),
        "modalOrIframe": bool(dom.get("dialogs")) or dom.get("iframeCount", 0) > 0,
        "shadowDom": dom.get("shadowHostCount", 0) > 0,
        "nuxtClientAvailable": bool(dom.get("hasRequestClient")),
        "href": dom.get("href", ""), "pathname": dom.get("pathname", ""),
        "hostname": dom.get("hostname", ""), "title": dom.get("title", ""),
    }


def start_local_proxy():
    """Short-lived mihomo kernel WITHOUT HTTP auth, so Edge can use it.

    proxy_runtime.build_config is wrapped only inside this probe process;
    the shipped module is never modified. No subscription URL, node detail
    or credential is written to the evidence file.
    """
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from tripo_max_ai import proxy_runtime as pr
    original = pr.build_config

    def without_auth(segment, selected, port, user, password, *args, **kwargs):
        cfg = original(segment, selected, port, user, password, *args, **kwargs)
        block = "authentication:\n  - %s\nskip-auth-prefixes: []\n" % json.dumps(
            user + ":" + password, ensure_ascii=False)
        stripped = cfg.replace(block, "")
        if block not in cfg or "authentication:" in stripped:
            raise RuntimeError("auth_block_not_removed: refusing a proxy Edge cannot use")
        return stripped

    pr.build_config = without_auth
    proxy = pr.auto_start()
    if proxy is None:
        raise RuntimeError("local_proxy_unavailable")
    return pr, proxy, int(proxy.summary.get("port", 0))


def main():
    report = {
        "probe": "login-ui-readonly-international",
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "region": "ov", "host": HOST, "url": URL, "port": PORT,
        "mode": "isolated-headless-edge-through-local-proxy",
        "safety": {
            "typed": False, "submitted": False, "codeSent": False,
            "loginPerformed": False, "clickedSubmitOrSendCode": False,
            "clickedWeChatOrOAuth": False, "oauthRedirectFollowed": False,
            "cookieRead": False, "tokenRead": False, "storageStateRead": False,
            "callerProvidedJs": False, "existing9223Touched": False,
            "subscriptionUrlRecorded": False, "proxyCredentialRecorded": False,
            "clickedLoginEntryOnly": False, "clickedEmailEntryOnly": False,
            "clickedPasswordTabOnly": False,
        },
        "ok": False,
    }
    proc = None
    proxy_runtime = None
    profile = Path(tempfile.mkdtemp(prefix="TripoMaxAI-intl-probe-"))
    report["profileDir"] = str(profile)
    try:
        if not Path(EDGE).is_file():
            raise RuntimeError("edge_not_found")
        proxy_runtime, proxy, proxy_port = start_local_proxy()
        report["localProxyActive"] = True
        report["localProxyPort"] = proxy_port
        # Preflight: prove the no-auth local proxy serves the target before
        # asking Edge to use it. A browser-like UA is required (plain urllib
        # receives 403 from the international site).
        try:
            opener = build_opener(ProxyHandler({
                "http": "http://127.0.0.1:%d" % proxy_port,
                "https": "http://127.0.0.1:%d" % proxy_port}))
            req = Request(URL, headers={"User-Agent":
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"})
            with opener.open(req, timeout=25) as resp:
                report["proxyPreflight"] = {"status": resp.status,
                                            "bytes": len(resp.read(200000))}
        except Exception as exc:
            report["proxyPreflight"] = {"error": type(exc).__name__ + ": " + str(exc)[:160]}
        time.sleep(6.0)  # let the fallback group finish its first health probe
        args = [EDGE, "--headless=new", "--disable-gpu",
                "--remote-debugging-address=127.0.0.1",
                "--remote-debugging-port=%d" % PORT,
                "--user-data-dir=" + str(profile),
                "--proxy-server=http://127.0.0.1:%d" % proxy_port,
                "--proxy-bypass-list=127.0.0.1;localhost",
                "--ignore-certificate-errors",
                "--disable-blink-features=AutomationControlled",
                "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0",
                "--no-first-run", "--no-default-browser-check",
                "--disable-background-timer-throttling",
                "--disable-features=CalculateNativeWinOcclusion", URL]
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                env=BROWSER_ENV)
        report["browserPid"] = proc.pid
        report["browserVersion"] = wait_for_cdp().get("Browser", "")
        host_pages_before, pages_before = wait_for_studio_page()
        time.sleep(6.0)
        host_pages_before, pages_before = wait_for_studio_page(20)
        report["pageTargetsBefore"] = [
            {"url": str(t.get("url", ""))[:200], "type": t.get("type")}
            for t in pages_before]

        ws = host_pages_before[0]["webSocketDebuggerUrl"]
        dom_before = evaluate(ws, READ_JS)
        if str(dom_before.get("href", "")).startswith("chrome-error://"):
            report["initialNavigation"] = "chrome-error; one reload attempted"
            time.sleep(8.0)
            try:
                evaluate(ws, "(() => { location.reload(); return {ok:true}; })()")
            except Exception:
                pass
            time.sleep(10.0)
            _, host_retry = wait_for_studio_page(25)
            ws = host_retry[0]["webSocketDebuggerUrl"]
            dom_before = evaluate(ws, READ_JS)
        # Cloudflare may show an interstitial before the SPA boots. Poll the
        # same fixed read-only script; never click or solve the challenge.
        challenge = False
        for _ in range(10):
            blob = " ".join([dom_before.get("title", "")]
                            + [b.get("text", "") for b in dom_before.get("buttons", [])])
            if dom_before.get("nuxt") or not re.search(
                    r"请稍候|Just a moment|Cloudflare|Checking your browser", blob, re.I):
                break
            challenge = True
            time.sleep(3.0)
            try:
                dom_before = evaluate(ws, READ_JS)
            except Exception:
                break
        report["cloudflareChallenge"] = challenge
        report["cloudflareResolved"] = bool(challenge and dom_before.get("nuxt"))
        report["domBefore"] = dom_before
        report["stage1"] = collect_ui(dom_before)

        # ---- Stage 2: open the login modal (read-only click) ----
        dom_after = None
        opened = False
        if not form_fields(dom_before)[0]:
            reply = evaluate(ws, OPEN_LOGIN_JS)
            report["loginEntryAction"] = reply
            opened = bool(reply.get("ok"))
            report["safety"]["clickedLoginEntryOnly"] = opened
            if opened:
                best_dom, best_ws, best_count = None, ws, -1
                for attempt in range(4):
                    time.sleep(4.0)
                    all_pages, host_now = list_pages()
                    report["pageTargetsAfter"] = [
                        {"url": str(t.get("url", ""))[:200], "type": t.get("type")}
                        for t in all_pages]
                    for page in host_now[:3]:
                        try:
                            snapshot = evaluate(page["webSocketDebuggerUrl"], READ_JS)
                        except Exception:
                            continue
                        count = len(form_fields(snapshot)[0])
                        if count > best_count:
                            best_dom, best_ws, best_count = snapshot, page["webSocketDebuggerUrl"], count
                    if best_count > 0:
                        break
                dom_after, ws = best_dom, best_ws
                report["modalPollAttempts"] = attempt + 1
                report["modalTypedInputsFound"] = max(best_count, 0)
                report["domAfter"] = dom_after
        if dom_after is not None:
            report["stage2"] = collect_ui(dom_after)

        # ---- Stage 3: reveal the email form / password tab (read-only) ----
        if dom_after is not None:
            best = dom_after
            for label, script, flag in (
                    ("email", EMAIL_ENTRY_JS, "clickedEmailEntryOnly"),
                    ("password", PASSWORD_TAB_JS, "clickedPasswordTabOnly")):
                try:
                    reply = evaluate(ws, script)
                    report[label + "EntryAction"] = reply
                    if not reply.get("ok"):
                        continue
                    report["safety"][flag] = True
                    time.sleep(3.0)
                    snapshot = evaluate(ws, READ_JS)
                    report["dom" + label.capitalize()] = snapshot
                    report["stage3_" + label] = collect_ui(snapshot)
                    if len(form_fields(snapshot)[0]) >= len(form_fields(best)[0]):
                        best = snapshot
                except Exception as exc:
                    report[label + "EntryError"] = type(exc).__name__ + ": " + str(exc)[:200]
            report["domBest"] = best
            report["stage3"] = collect_ui(best)

        final_dom = report.get("domBest") or dom_after or dom_before
        ui = collect_ui(final_dom)
        _, host_after = list_pages()
        entry = [b for b in dom_before.get("buttons", []) if re.search(
            r"注册/登录|^登录$|Signup|Login|Sign ?in", b.get("text", ""), re.I)]
        route_changed = final_dom.get("pathname") != dom_before.get("pathname")
        form_detected = bool(form_fields(final_dom)[0]) or ui["passwordLoginAvailable"]
        report["verdict"] = {
            "sameHost": final_dom.get("hostname") == HOST,
            "uniqueStudioPageBefore": len(host_pages_before) == 1,
            "uniqueStudioPageAfter": len(host_after) == 1,
            "hostPageCountBefore": len(host_pages_before),
            "hostPageCountAfter": len(host_after),
            "loginEntryDetected": bool(entry),
            "loginEntryClicked": opened,
            "loginFormDetected": form_detected,
            "loginUiIsSamePageModal": form_detected and not route_changed,
            "loginRouteChanged": route_changed,
            "finalPathname": final_dom.get("pathname", ""),
            "identityField": ui["identityField"],
            "passwordLoginAvailable": ui["passwordLoginAvailable"],
            "oauthProviders": ui["oauthButtons"],
            "sendCodeButtons": ui["sendCodeButtons"],
            "submitButtons": ui["submitButtons"],
            "modalOrIframe": ui["modalOrIframe"],
            "shadowDom": ui["shadowDom"],
            "nuxtClientAvailable": ui["nuxtClientAvailable"],
            "recommendation": (
                "proceed: international login UI sampled; fixed scripts can be designed"
                if form_detected and len(host_after) == 1 else
                "blocked: cloudflare challenge did not resolve in this environment"
                if challenge else
                "blocked: form not detected or unique-host-page gate broken"),
        }
        report["ok"] = True
    except Exception as exc:
        report["error"] = type(exc).__name__ + ": " + str(exc)[:500]
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except Exception:
                proc.kill()
        if proxy_runtime is not None:
            try:
                proxy_runtime.auto_stop()
            except Exception:
                pass
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    v = report.get("verdict", {})
    print(json.dumps({"ok": report["ok"], "error": report.get("error", ""),
                      "recommendation": v.get("recommendation", ""),
                      "loginFormDetected": v.get("loginFormDetected", False),
                      "identityField": v.get("identityField", ""),
                      "passwordLoginAvailable": v.get("passwordLoginAvailable", False),
                      "oauthProviders": v.get("oauthProviders", []),
                      "sendCodeButtons": v.get("sendCodeButtons", []),
                      "hostPageCountAfter": v.get("hostPageCountAfter", 0),
                      "evidence": str(OUT)}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
