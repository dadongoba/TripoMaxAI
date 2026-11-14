"""Offline verification of the dual-region plugin login (feature/plugin-login).

Checks both the evidence and the executable policy:

* CN  - phone + SMS code (DOM verified), no password entry, WeChat = human window.
* OV  - email + password (DOM verified), email + code (first step verified,
        code input located with a fail-closed multi-anchor rule), OAuth = human
        window, Bridge still CN-only.
* Both - values travel as CDP CallArguments; no credential is persisted,
         logged or interpolated into JavaScript; every structural doubt
         escalates to the human browser window with no automatic retry.

Never contacts the website, never launches a browser, never imports Qt.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tripo_max_ai import (login_regions, login_relay_intl,
                          login_scripts, login_scripts_intl)  # noqa: E402

OUT = ROOT / "verification" / "dual-region-login-static-0.6.2.json"
checks = []
errors = []
scenarios = []


def check(condition, message):
    checks.append(message)
    if not condition:
        errors.append(message)


def scenario(name, condition, detail=""):
    scenarios.append({"name": name, "ok": bool(condition), "detail": detail})
    check(condition, name + (": " + detail if detail and not condition else ""))


def text(rel):
    return (ROOT / rel).read_text(encoding="utf-8-sig")


regions_src = text("src/tripo_max_ai/login_regions.py")
intl_src = text("src/tripo_max_ai/login_scripts_intl.py")
intl_relay_src = text("src/tripo_max_ai/login_relay_intl.py")
intl_page_src = text("src/tripo_max_ai/ui/account_page_intl.py")
page_src = text("src/tripo_max_ai/ui/account_page.py")
transport_src = text("src/tripo_max_ai/studio_browser_transport.py")
worker_src = text("src/tripo_max_ai/studio_worker.py")
session_src = text("src/tripo_max_ai/ui/studio_session.py")
bundle_src = text("scripts/build_bundle.py")
probe_cn = json.loads((ROOT / "verification" / "login-page-probe-0.6.2.json").read_text(encoding="utf-8"))
probe_ov = json.loads((ROOT / "verification" / "login-page-probe-intl-0.6.2.json").read_text(encoding="utf-8"))

# ----------------------------------------------------------- capability matrix
cn, ov = login_regions.CN_CAPABILITIES, login_regions.OV_CAPABILITIES
check(cn["identityField"] == "phone" and ov["identityField"] == "email",
      "CN uses a phone number; OV uses an email address")
check(cn["phoneCode"] == "dom_verified" and ov["emailPassword"] == "dom_verified",
      "the two DOM-verified automatic flows are exactly CN phone-code and OV email-password")
check(cn["password"] == "blocked" and ov["password"] == "dom_verified",
      "CN has no password entry; OV does (the old CN-only conclusion is corrected)")
check(ov["emailCode"] == "first_step_verified",
      "OV email-code is explicitly marked as only first-step verified")
check(cn["thirdParty"] == "human_window_only" and ov["thirdParty"] == "human_window_only",
      "WeChat and the six OAuth providers stay in the human browser window")
check(cn["bridge"] == "cn_only" and ov["bridge"] == "cn_only",
      "Bridge remains CN-only even though the OV page shows a DCC Bridge button")
check(cn["codeTtlSeconds"] == 300 and ov["codeTtlSeconds"] == 600,
      "code TTL follows each site's own help page (5 min CN / 10 min OV)")
check(login_regions.HOSTS == {"cn": "studio.tripo3d.com", "ov": "studio.tripo3d.ai"},
      "region hosts match the transport whitelist")
check("STUDIO_HOSTS = {\"cn\": \"studio.tripo3d.com\", \"ov\": \"studio.tripo3d.ai\"}" in transport_src,
      "capability matrix hosts equal the shipped transport whitelist")

# ------------------------------------------------------------- region gating
check(login_regions.automatic("cn", "session.login_send_code")
      and login_regions.automatic("ov", "session.login_send_code"),
      "both regions allow the fixed code-send script")
check(not login_regions.automatic("cn", "session.login_password")
      and login_regions.automatic("ov", "session.login_password"),
      "password login is OV-only; CN cannot reach it")
check(not login_regions.automatic("ov", "session.bridge_connect"),
      "Bridge connect is never an automatic login action")
check("if not automatic(region,action):raise ValueError" in worker_src,
      "worker enforces the region capability matrix")
check("if action not in login_scripts_intl.LOGIN_ACTIONS" in transport_src
      and "action == 'session.login_password'" in transport_src,
      "transport refuses CN password login and validates OV actions")
check("if region=='ov' and action=='session.bridge_connect'" in session_src,
      "UI still blocks OV Bridge connection")
check("def set_region(self, region):" in page_src
      and "self._stack.setCurrentIndex" in page_src,
      "one dock switches between the CN and OV account forms")
check("region=self.region.currentData()" in session_src
      and "page.set_region(self.region.currentData())" in session_src,
      "initial region and live region changes are both wired")
check("QStackedWidget" in page_src and "AccountPageIntl" in page_src,
      "OV form is embedded in the same dock, not a second window")

# --------------------------------------------------------------- probe evidence
check(probe_cn.get("ok") is True and probe_cn.get("region") == "cn",
      "CN three-stage probe evidence is present")
check(probe_cn.get("otherMethods", {}).get("delta", {}).get("passwordLoginAvailable") is False,
      "CN stage 3 confirms there is no password entry")
check(probe_ov.get("ok") is True and probe_ov.get("region") == "ov",
      "OV four-stage probe completed")
v = probe_ov.get("verdict", {})
check(v.get("loginFormDetected") is True and v.get("identityField") == "email",
      "OV form was sampled and the identity field is email")
check(v.get("passwordLoginAvailable") is True,
      "OV password input was actually seen in the DOM")
check(v.get("uniqueStudioPageAfter") == 1 and v.get("loginUiIsSamePageModal") is True,
      "OV login is a same-page modal with exactly one host page")
check("发送验证码" in v.get("sendCodeButtons", []),
      "OV send-code button was located by its exact label")
check(probe_ov.get("proxyPreflight", {}).get("status") == 200,
      "OV probe proved the isolated local proxy could serve the page")
for key in ("typed", "submitted", "codeSent", "loginPerformed",
            "clickedSubmitOrSendCode", "clickedWeChatOrOAuth",
            "cookieRead", "tokenRead", "storageStateRead", "callerProvidedJs",
            "existing9223Touched", "subscriptionUrlRecorded",
            "proxyCredentialRecorded"):
    check(probe_ov.get("safety", {}).get(key) is False,
          "OV probe safety.%s is False" % key)

# ------------------------------------------------------------- fixed OV scripts
check("async function(__email__, __password__)" in intl_src
      and "async function(__value__)" in intl_src,
      "OV script values are function parameters, never JS text interpolation")
check("DECLARATIONS = {" in intl_src and "const locate = mode =>" in intl_src,
      "OV scripts are module constants with a single structure-check entry")
check("ambiguous_login_dialog" in intl_src and "ambiguous_email_field" in intl_src
      and "ambiguous_password_field" in intl_src and "field_not_found" in intl_src,
      "OV structural ambiguity is a hard failure")
check("const score =" in intl_src and "const pickCode =" in intl_src,
      "the unverified OV code input is located by multi-anchor scoring, not a fixed selector")
check("SEND_CODE_FIELD_UNVERIFIED = True" in intl_src,
      "the unverified second step is explicitly marked, not hidden")
check("writeValue" in intl_src and "return el.value === value" in intl_src,
      "Vue-controlled inputs use the native setter and are read back before clicking")
check("if (r.error) return fail(r.error" in intl_src,
      "every OV structural doubt returns before any write or click")
for forbidden in ("$request", "fetch(", "XMLHttpRequest", "document.cookie",
                  "localStorage", "sessionStorage", "getItem("):
    check(forbidden not in intl_src,
          "OV scripts contain no %r" % forbidden)
check("'arguments': [{'value': v} for v in values]" in transport_src,
      "OV password values are passed as two ordered CDP CallArguments")
check("values = list(value) if isinstance(value, (list, tuple)) else [value]" in transport_src,
      "transport accepts both single and multiple credential arguments")

# --------------------------------------------------------------- credential safety
check("PASSWORD_LOGIN_AVAILABLE = True" in intl_src,
      "OV password support is tied to real DOM evidence")
check("setEchoMode(QtWidgets.QLineEdit.Password)" in intl_page_src,
      "OV password widget masks its input")
check("QSettings" not in intl_page_src and "write_text" not in intl_page_src
      and "setValue(" not in intl_page_src,
      "OV account page never persists a value")
check("QSettings" not in intl_relay_src and "write_text" not in intl_relay_src,
      "OV relay writes nothing to disk")
check("self._clear_values()" in intl_page_src and "self.password.clear()" in intl_page_src,
      "OV password/code are cleared as soon as they leave the widget")
check("NO_AUTO_RETRY = True" in intl_relay_src
      and "FALLBACK_KINDS = frozenset({\"fallback\", \"fatal\"})" in intl_relay_src,
      "OV relay keeps the fail-closed / no-auto-retry policy")
check("我已在网页里登录好了" in intl_page_src and "在窗口中手动登录" in intl_page_src,
      "OV human fallback is a first-class button (also for OAuth)")

# ------------------------------------------------------------ executable cases
for bad in ("", "not-an-email", "a@b", "a@@b.com", "a b@c.com", None, 12345):
    try:
        login_scripts_intl.validate_email(bad)
        scenario("reject invalid email %r" % (bad,), False, "accepted")
    except ValueError:
        scenario("reject invalid email %r" % (bad,), True)
scenario("accept a valid email",
         login_scripts_intl.validate_email("user.name+tag@example.com") == "user.name+tag@example.com")
for bad in ("", "short1", "allletters", "12345678", "a" * 129 + "1",
            "abc12345\n", None, 12345678):
    try:
        login_scripts_intl.validate_password(bad)
        scenario("reject invalid password %r" % (str(bad)[:12],), False, "accepted")
    except ValueError:
        scenario("reject invalid password %r" % (str(bad)[:12],), True)
scenario("accept a valid password",
         login_scripts_intl.validate_password("Tripo2026max") == "Tripo2026max")
scenario("OV code is validated by the shared 6-digit rule",
         login_scripts.validate_code("012345") == "012345")

args = login_scripts_intl.argument_for("session.login_password",
                                       {"email": "u@example.com", "password": "Tripo2026max"})
scenario("password action yields exactly two ordered arguments",
         args == ["u@example.com", "Tripo2026max"], json.dumps(args))
scenario("send-code action yields exactly one argument",
         login_scripts_intl.argument_for("session.login_send_code",
                                         {"email": "u@example.com"}) == ["u@example.com"])
for action, payload in (("session.login_password", {"email": "u@example.com"}),
                        ("session.login_password", {"email": "u@example.com", "password": "Tripo2026max", "js": "x"}),
                        ("session.login_send_code", {"phone": "13800138000"}),
                        ("session.login_verify_code", {"code": "12345"}),
                        ("unknown", {})):
    try:
        login_scripts_intl.argument_for(action, payload)
        scenario("reject bad OV payload %s" % action, False, "accepted")
    except ValueError:
        scenario("reject bad OV payload %s" % action, True)

kind, message = login_scripts_intl.classify(
    {"ok": False, "error": "dom_changed", "reason": "field_not_found"})
scenario("unverified code field classifies as fallback",
         kind == "fallback" and "人工" in message, kind + " " + message)
kind, _ = login_scripts_intl.classify({"ok": False, "error": "auth_failed"})
scenario("rejected password classifies as fatal", kind == "fatal", kind)

r = login_relay_intl.LoginRelayIntl(login_relay_intl.MODE_PASSWORD)
steps = [
    ("start", {}, "request_probe"),
    ("probe_result", {"kind": "structure_ok"}, "none"),
    ("password_request", {"valid": True}, "request_password"),
    ("password_result", {"kind": "submitted"}, "verify_assets"),
]
for event, payload, expected in steps:
    got = r.transition(event, payload)
    scenario("OV password happy path %s -> %s" % (event, expected),
             got["action"] == expected, json.dumps(got, ensure_ascii=False))

r2 = login_relay_intl.LoginRelayIntl(login_relay_intl.MODE_CODE)
steps2 = [
    ("start", {}, "request_probe"),
    ("probe_result", {"kind": "structure_ok"}, "none"),
    ("send_request", {"valid": True, "now": 100.0}, "request_send_code"),
    ("send_result", {"kind": "code_sent", "now": 100.0}, "none"),
    ("verify_request", {"valid": True, "now": 110.0}, "request_verify_code"),
    ("verify_result", {"kind": "submitted", "now": 111.0}, "verify_assets"),
]
for event, payload, expected in steps2:
    got = r2.transition(event, payload)
    scenario("OV code happy path %s -> %s" % (event, expected),
             got["action"] == expected, json.dumps(got, ensure_ascii=False))
scenario("OV code TTL is 10 minutes", not r2.code_expired(650.0) and r2.code_expired(701.0))
scenario("OV resend is blocked during the 60s cooldown", not r2.resend_allowed(130.0))
scenario("OV resend is allowed after 60s", r2.resend_allowed(161.0))

for bad_kind in ("fallback", "fatal"):
    r3 = login_relay_intl.LoginRelayIntl()
    r3.transition("start")
    got = r3.transition("probe_result", {"kind": bad_kind, "message": "结构异常"})
    scenario("OV %s escalates to reveal" % bad_kind, got["action"] == "reveal",
             json.dumps(got, ensure_ascii=False))
    scenario("OV %s forbids retry" % bad_kind, got["allowRetry"] is False)
    blocked = [r3.transition(e, {"valid": True, "kind": "structure_ok", "now": 999.0})["action"]
               for e in ("start", "probe_result", "send_request", "verify_request", "password_request")]
    scenario("OV %s stops all later automatic attempts" % bad_kind,
             all(a == "none" for a in blocked), json.dumps(blocked, ensure_ascii=False))

# ------------------------------------------------------- Qt ownership regression
# A shipped bundle once crashed Max at startup because QIntValidator was
# referenced through the QtWidgets module (it belongs to QtGui): UI text checks
# never actually constructed a widget, so the error slipped through. Keep both
# a static guard here and the executable offscreen check in
# verify_qt_api_usage.py. The token is assembled so this file itself does not
# introduce the forbidden literal into the bundle.
BAD_INT = "QtWidgets.Q" + "IntValidator"
BAD_DOUBLE = "QtWidgets.Q" + "DoubleValidator"
for label, source in (("CN account page", page_src),
                      ("OV account page", intl_page_src)):
    check(BAD_INT not in source and BAD_DOUBLE not in source,
          "%s has no validator referenced through QtWidgets" % label)
    check("QtGui.QRegularExpressionValidator" in source
          and "QtCore.QRegularExpression" in source,
          "%s uses the QtGui regex validator (no 32-bit int range)" % label)
    check("from PySide6 import QtCore, QtGui, QtWidgets" in source
          and "from PySide2 import QtCore, QtGui, QtWidgets" in source,
          "%s imports QtGui for both bindings" % label)

# ------------------------------------------------------------------- delivery
check("DUAL-REGION-LOGIN.md" in bundle_src
      and "probe_login_page_intl.py" in bundle_src
      and "verify_dual_region_login.py" in bundle_src
      and "verify_qt_api_usage.py" in bundle_src
      and "qt-api-usage-static-0.6.2.json" in bundle_src
      and "login-page-probe-intl-0.6.2.json" in bundle_src,
      "dual-region docs, probe, Qt self-check and evidence are all in the bundle")

report = {
    "schemaVersion": 1,
    "subject": "Dual-region (CN/OV) plugin login capability matrix and fail-closed relay",
    "version": "0.6.2",
    "branch": "feature/plugin-login",
    "generatedAt": datetime.now(timezone.utc).isoformat(),
    "checks": len(checks),
    "errors": errors,
    "scenarios": len(scenarios),
    "scenarioFailures": [s for s in scenarios if not s["ok"]],
    "evidence": {
        "cn": "verification/login-page-probe-0.6.2.json",
        "ov": "verification/login-page-probe-intl-0.6.2.json",
        "ovReachability": "verification/studio-intl-readonly-0.6.2.json",
    },
    "capabilities": {"cn": cn, "ov": ov},
    "runtimeValidated": False,
    "notValidated": [
        "OV Vue-controlled input accepting the native setter with a real value",
        "OV 6-digit code input DOM (appears only after a real send; a read-only probe must not trigger it)",
        "OV password submission outcome, rate limits and account lockout",
        "Headed 9223 session DOM parity with the isolated headless probe",
        "Official ToS / anti-automation posture for both regions",
        "Real 3ds Max host and Qt event loop",
    ],
}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"checks": len(checks), "errors": len(errors),
                  "scenarios": len(scenarios), "evidence": str(OUT)}, ensure_ascii=False))
raise SystemExit(1 if errors else 0)
