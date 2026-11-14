"""Offline verification of the plugin-login experiment (feature/plugin-login).

Two strategies are BOTH mandatory and both are checked here:

1. Smart multi-anchor location: exact wording, weak wording and structural
   hints; unique top score required; container / button / host checks.
2. Fail-closed fallback: any ambiguity, unexpected field, unknown result or
   site rejection immediately escalates to the human browser window, with no
   automatic retry and no second write.

This script never contacts the website, never launches a browser, never
imports Qt, and never reads a real credential.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai import login_relay, login_scripts  # noqa: E402

OUT = ROOT / "verification" / "login-relay-static-0.6.2.json"
checks = []
errors = []
scenarios = []


def check(condition, message):
    checks.append(message)
    if not condition:
        errors.append(message)


def text(rel):
    return (ROOT / rel).read_text(encoding="utf-8-sig")


def scenario(name, condition, detail=""):
    scenarios.append({"name": name, "ok": bool(condition), "detail": detail})
    check(condition, name + (": " + detail if detail and not condition else ""))


# --------------------------------------------------------------- static policy
scripts_src = text("src/tripo_max_ai/login_scripts.py")
relay_src = text("src/tripo_max_ai/login_relay.py")
page_src = text("src/tripo_max_ai/ui/account_page.py")
transport_src = text("src/tripo_max_ai/studio_browser_transport.py")
worker_src = text("src/tripo_max_ai/studio_worker.py")
session_src = text("src/tripo_max_ai/ui/studio_session.py")
panel_src = text("src/tripo_max_ai/ui/panel.py")

# Strategy 1: smart selectors, but only as a FIXED script.
check("__value__" in scripts_src and "async function(__value__)" in scripts_src,
      "login values are a function parameter, never JS text interpolation")
check("LOGIN_SEND_CODE_DECLARATION" in scripts_src and "DECLARATIONS = {" in scripts_src,
      "login scripts are module-level constants selected by a fixed action table")
check("const score =" in scripts_src and "const pick =" in scripts_src,
      "multi-anchor scoring and ranked selection exist in the fixed JS")
check("请输入您的手机号以继续" in scripts_src and "验证码" in scripts_src,
      "anchors come from the three-stage read-only probe")
check("ambiguous_field" in scripts_src and "field_not_found" in scripts_src
      and "container_mismatch" in scripts_src and "unexpected_password_field" in scripts_src,
      "ambiguity, missing field, container mismatch and surprise password field are hard failures")
check("commonLoginContainer" in scripts_src and "const locate = () =>" in scripts_src,
      "structure is checked before any write or click")
check("Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')" in scripts_src,
      "Vue-controlled inputs are written through the native setter")
check("el.dispatchEvent(new Event('input'" in scripts_src and "return el.value === value" in scripts_src,
      "input/change events are dispatched and the value is read back before clicking")
check("writeValue(r.phone, __value__)" in scripts_src and "writeValue(r.code, __value__)" in scripts_src,
      "only the validated value reaches an input, and only after locate() succeeds")
check("if (r.error) return fail(r.error" in scripts_src,
      "every structural doubt returns before any write")
check("$request" not in scripts_src and "fetch(" not in scripts_src and "XMLHttpRequest" not in scripts_src,
      "no direct login HTTP call; the official page submits its own form")
check("document.cookie" not in scripts_src and "localStorage" not in scripts_src
      and "sessionStorage" not in scripts_src and "getItem(" not in scripts_src,
      "no cookie/token/storageState API access in login scripts")
check("PASSWORD_LOGIN_AVAILABLE = False" in scripts_src,
      "CN site has no password entry: the plugin does not invent one")

# Values travel as CDP arguments, not expression text.
check("Runtime.callFunctionOn" in transport_src and "'arguments': [{'value': v} for v in values]" in transport_src,
      "CDP callFunctionOn passes one or many values as CallArguments, never inside JS source")
check("'expression': 'globalThis'" in transport_src,
      "the fixed declaration is bound to the page global object")
check("login_probe" in transport_src and "login_action" in transport_src,
      "transport exposes exactly the fixed login actions")
check("login_scripts_intl" in transport_src and "region == 'cn'" in transport_src,
      "transport routes login actions to region-specific fixed scripts")
check("LOGIN_ACTIONS" in worker_src and "if action in LOGIN_ACTIONS:" in worker_src,
      "worker dispatches login actions through the fixed transport")
check("if not automatic(region,action):raise ValueError" in worker_src,
      "worker gates login actions through the dual-region capability matrix")
check("payload.get('url'" not in worker_src and "payload.get('js'" not in worker_src,
      "worker accepts no caller-provided URL or JavaScript")

# Strategy 2: fail-closed human fallback.
check("FALLBACK_KINDS = frozenset({\"fallback\", \"fatal\"})" in relay_src,
      "fallback and fatal are explicitly enumerated")
check("NO_AUTO_RETRY = True" in relay_src,
      "automatic retry is forbidden by policy")
check("\"action\": \"reveal\"" in relay_src and "allowRetry\": False" in relay_src,
      "every failure returns the single reveal action with allowRetry False")
check("self._requires_human" in relay_src and "return {\"state\": \"manual\"" in relay_src,
      "after a failure the state machine refuses further automatic attempts")
check("QSettings" not in relay_src and "write_text" not in relay_src and "open(" not in relay_src,
      "relay writes nothing to disk and stores no credential")
check("self.phone =" not in relay_src and "self.code =" not in relay_src,
      "relay keeps no phone/code attribute")

# UI: no password box, no persistence, explicit human entry point.
check("setEchoMode" not in page_src and "QLineEdit.Password" not in page_src,
      "the CN account form has no password field (OV form lives in its own module)")
check("QSettings" not in page_src and "write_text" not in page_src and "setValue(" not in page_src,
      "account page never persists a value")
check("self.code.clear()" in page_src,
      "the one-time code is cleared as soon as it leaves the widget")
check("def activate(self):" in page_src and "def on_busy(self):" in page_src,
      "probing happens only when the tab is opened; busy is not a fallback")
check("self._manual_open()" in page_src
      and "QtCore.QTimer.singleShot(0, self._reveal)" in page_src,
      "explicit manual login is a user action, separate from automatic fallback")
check("我已在网页里登录好了" in page_src,
      "human fallback is a first-class button, not a hidden recovery path")
check("AccountPage(request=" in session_src and "manual_open=self._login_manual_open" in session_src,
      "session widget owns the account page and distinguishes reveal from manual open")
check("self.account_page.on_reply(pending['action'],result)" in session_src,
      "worker login replies are routed to the account page")
check("def _login_reveal(self):" in session_src and "open_studio_browser" not in session_src.split("def _login_reveal")[1].split("def ")[0],
      "automatic fallback reuses an existing window and never launches a browser")
check("self.account_page.dispose()" in session_src and "self.account_page.on_login_confirmed()" in session_src,
      "account page is disposed and informed when assets.list confirms login")
check("self.workspace_mode.addTab(\"账号\")" in panel_src
      and "self.workspace.addWidget(self.account_page)" in panel_src
      and "if index == 3:" in panel_src,
      "single dock gains a fourth Account tab without a second window")

# Probe evidence: three-stage, read-only, no password entry.
probe = json.loads((ROOT / "verification" / "login-page-probe-0.6.2.json").read_text(encoding="utf-8"))
check(probe.get("probe") == "login-ui-readonly-three-stage", "three-stage probe evidence is current")
check(probe.get("ok") is True, "probe completed successfully")
check(all(probe.get("safety", {}).get(k) is False for k in
          ("typed", "submitted", "codeSent", "cookieRead", "tokenRead",
           "storageStateRead", "callerProvidedJs", "clickedWeChatOrOAuth")),
      "probe never typed, submitted, read credentials or clicked OAuth")
check(probe.get("otherMethods", {}).get("delta", {}).get("passwordLoginAvailable") is False,
      "stage 3 confirms CN site has no password login entry")

# ------------------------------------------------------------- executable cases
PHONE = {"type": "text", "placeholder": "请输入您的手机号以继续",
         "inputmode": "numeric", "maxlength": "11"}
CODE = {"type": "text", "placeholder": "验证码"}

ok, reason, diag = login_relay.locate_fields([PHONE, CODE])
scenario("two unique anchors resolve phone and code", ok and not reason, reason)
scenario("scores come from multiple anchors", diag.get("phoneScore", 0) > diag.get("codeScore", 0),
         json.dumps(diag, ensure_ascii=False))

dup = dict(PHONE)
dup["id"] = "duplicate"
ok, reason, _ = login_relay.locate_fields([PHONE, CODE, dup])
scenario("tied top score fails closed", not ok and reason == "ambiguous_field", reason)

ok, reason, _ = login_relay.locate_fields([PHONE, CODE, {"type": "password"}])
scenario("unexpected password input fails closed", not ok and reason == "unexpected_password_field", reason)

ok, reason, _ = login_relay.locate_fields([PHONE])
scenario("missing code input fails closed", not ok and reason == "field_not_found", reason)

weak = {"type": "text", "placeholder": "请输入内容", "inputmode": "numeric", "maxlength": "11"}
ok, reason, _ = login_relay.locate_fields([weak, CODE])
scenario("structural hints alone never decide a field", not ok and reason == "field_not_found", reason)

for bad in ("", "12345", "abcdefghijk", "1380013800a", None, 13800138000):
    try:
        login_scripts.validate_phone(bad)
        scenario("reject invalid phone %r" % (bad,), False, "accepted")
    except ValueError:
        scenario("reject invalid phone %r" % (bad,), True)
scenario("accept a valid CN phone", login_scripts.validate_phone("13800138000") == "13800138000")
for bad in ("", "12345", "1234567", "abcdef", None, 123456):
    try:
        login_scripts.validate_code(bad)
        scenario("reject invalid code %r" % (bad,), False, "accepted")
    except ValueError:
        scenario("reject invalid code %r" % (bad,), True)
scenario("accept a 6-digit code", login_scripts.validate_code("012345") == "012345")

r = login_relay.LoginRelay()
steps = [
    ("start", {}, "request_probe"),
    ("probe_result", {"kind": "structure_ok"}, "none"),
    ("send_request", {"valid": True, "now": 100.0}, "request_send_code"),
    ("send_result", {"kind": "code_sent", "now": 100.0}, "none"),
    ("verify_request", {"valid": True, "now": 110.0}, "request_verify_code"),
    ("verify_result", {"kind": "submitted", "now": 111.0}, "verify_assets"),
]
for event, payload, expected in steps:
    got = r.transition(event, payload)
    scenario("happy path %s -> %s" % (event, expected), got["action"] == expected,
             json.dumps(got, ensure_ascii=False))
scenario("resend is blocked during cooldown", not r.resend_allowed(130.0))
scenario("resend allowed after 60s", r.resend_allowed(161.0))

for bad_kind in ("fallback", "fatal"):
    r2 = login_relay.LoginRelay()
    r2.transition("start")
    got = r2.transition("probe_result", {"kind": bad_kind, "message": "结构异常"})
    scenario("%s escalates to reveal" % bad_kind, got["action"] == "reveal", json.dumps(got, ensure_ascii=False))
    scenario("%s forbids retry" % bad_kind, got["allowRetry"] is False)
    blocked = [r2.transition(e, {"valid": True, "kind": "structure_ok", "now": 999.0})["action"]
               for e in ("start", "probe_result", "send_request", "verify_request")]
    scenario("%s stops all later automatic attempts" % bad_kind,
             all(a == "none" for a in blocked), json.dumps(blocked, ensure_ascii=False))

r3 = login_relay.LoginRelay()
r3.transition("start")
r3.transition("probe_result", {"kind": "structure_ok"})
got = r3.transition("send_result", {"kind": "rate_limited"})
scenario("rate limit never auto-retries a code", got["action"] == "reveal" and got["allowRetry"] is False)

r4 = login_relay.LoginRelay()
for event, payload in [("start", {}), ("probe_result", {"kind": "structure_ok"}),
                       ("send_request", {"valid": True, "now": 0.0}),
                       ("send_result", {"kind": "code_sent", "now": 0.0})]:
    r4.transition(event, payload)
got = r4.transition("verify_request", {"valid": True, "now": 301.0})
scenario("expired code escalates instead of resubmitting", got["action"] == "reveal",
         json.dumps(got, ensure_ascii=False))

classify_cases = [
    ({"ok": False, "error": "dom_changed", "reason": "ambiguous_field"}, "fallback"),
    ({"ok": False, "error": "rate_limited"}, "fatal"),
    ({"ok": False, "error": "unknown_new_error"}, "fallback"),
    ({"ok": True, "data": {"state": "submitted"}}, "submitted"),
    ({"ok": True, "data": {"state": "mystery"}}, "fallback"),
    ("not a dict", "fallback"),
]
for reply, expected in classify_cases:
    kind, _ = login_scripts.classify(reply)
    scenario("classify %s -> %s" % (str(reply)[:60], expected), kind == expected, kind)

report = {
    "check": "plugin-login-smart-selector-and-fail-closed-fallback",
    "branch": "feature/plugin-login",
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "runtimeValidated": False,
    "checks": len(checks), "errors": errors,
    "scenarios": len(scenarios), "scenarioFailures": [s for s in scenarios if not s["ok"]],
    "policies": {"smartMultiAnchor": True, "failClosedFallback": True,
                 "autoRetry": False, "passwordEntryAvailable": False,
                 "credentialsViaCdpArguments": True, "browserAutoLaunchOnFallback": False},
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"checks": len(checks), "errors": len(errors),
                  "scenarios": len(scenarios), "evidence": str(OUT)}, ensure_ascii=False))
raise SystemExit(1 if errors else 0)
