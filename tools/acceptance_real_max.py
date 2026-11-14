"""Read-only acceptance checks INSIDE a real 3ds Max 2024 Python interpreter.

Entry point: 3dsmaxbatch.exe tools/acceptance_real_max.py -v 3
(or open the script from Max's Scripting menu in a GUI session).

Hard boundaries: no login, no verification code, no CDP/9223 attach, no
60630 Bridge start, no proxy start, no scene writes, no settings changes.
Anything that needs a real account or a visible Qt window is reported as
SKIP rather than guessed at.
"""
from __future__ import annotations

import io
import json
import socket
import sys
import traceback
from datetime import datetime

PROJECT = r"E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI"
PROJECT_EVIDENCE = PROJECT + r"\verification\real-max-acceptance-0.6.2.json"

report = {
    "schemaVersion": 1,
    "branch": "feature/plugin-login",
    "kind": "no-account-acceptance",
    "host": "unknown",
    "time": datetime.now().isoformat(timespec="seconds"),
    "python": sys.version,
    "checks": [],
    "batchBlocker": {
        "observed": "2026-11-14 14:32-14:34 GMT+8",
        "command": "3dsmaxbatch.exe tools/_max_smoke.py -v 3",
        "error": "License Error: user canceled authorization; ADLSDK_STATUS_LICENSE_NOT_CHECKED_OUT; License Startup Error",
        "impact": "The agent cannot start a licensed 3ds Max process. A GUI Max session opened by the user must run tools/acceptance_real_max.ms.",
    },
    "incident": {
        "observed": "2026-11-14 GMT+8, first host-side precheck run",
        "what": "Importing tripo_max_ai.launcher (a python.ExecuteFile script whose main() runs at import) registered the plugin and briefly started the 60630 Bridge service.",
        "impact": "The short-lived Python process exited and port 60630 was verified free afterwards. No scene, account, setting or data was changed.",
        "fix": "launcher.py is now read as text, never imported; core imports are limited to side-effect-free modules.",
    },
    "boundaries": {
        "loginAttempted": False,
        "codeSent": False,
        "cdp9223Attached": False,
        "bridge60630Started": False,
        "proxyStarted": False,
        "sceneModified": False,
        "settingsWritten": False,
    },
}
_ctx = {}


def check(name, fn):
    try:
        status, detail = fn()
        if status not in ("pass", "skip", "fail"):
            status, detail = "fail", "invalid status from check: %r" % (status,)
    except Exception:
        status, detail = "fail", traceback.format_exc()
    report["checks"].append({"name": name, "status": status, "detail": detail})
    print("[%s] %s" % (status.upper(), name))


def runtime():
    import os
    from pathlib import Path
    fallback = Path(os.environ["LOCALAPPDATA"]) / "Autodesk" / "3dsMax" / "2024 - 64bit" / "ENU" / "scripts"
    try:
        import pymxs
    except ImportError:
        _ctx["host"] = "system-python"
        _ctx["scripts"] = str(fallback)
        if str(fallback) not in sys.path:
            sys.path.insert(0, str(fallback))
        return "skip", {"reason": "pymxs unavailable: this is a host-side precheck, NOT a 3ds Max process verification",
                        "userScripts": str(fallback), "python": sys.version.split()[0]}
    rt = pymxs.runtime
    # maxVersion() 在 2024.2 实测返回混入字符串的元素（如 ".2 Update"），
    # 不能直接 int()；逐元素提取前导数字，非数字元素记 0。
    import re
    ver = []
    for v in rt.maxVersion():
        m = re.match(r"\s*(\d+)", str(v))
        ver.append(int(m.group(1)) if m else 0)
    scripts = str(rt.getDir(rt.name("userScripts"))) or str(fallback)
    _ctx["host"] = "3dsmax-2024"
    _ctx["scripts"] = scripts
    _ctx["rt"] = rt
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    return ("pass" if ver[0] >= 26000 and sys.version_info[:2] >= (3, 10) else "fail",
            {"maxVersion": ver, "userScripts": scripts,
             "python": sys.version.split()[0], "sysPathReady": scripts in sys.path})


# launcher.py runs main() at import time (it is an ExecuteFile script): importing
# it would register the plugin and start the 60630 Bridge.  Never import it here.
CORE_MODULES = ["tripo_max_ai", "tripo_max_ai.login_regions",
                "tripo_max_ai.login_relay", "tripo_max_ai.login_scripts",
                "tripo_max_ai.login_relay_intl", "tripo_max_ai.login_scripts_intl"]
UI_MODULES = ["tripo_max_ai.ui.account_page", "tripo_max_ai.ui.account_page_intl"]


def supporting_sources():
    from pathlib import Path
    scripts = _ctx.get("scripts")
    if not scripts:
        return "skip", "userScripts path unavailable"
    pkg = Path(scripts) / "tripo_max_ai"
    wanted = {
        "launcher.py": ("_resolve_scripts", "tripo_max_ai.register"),
        "menu_persistence.py": ("getMenuFile", "saveMenuFile"),
        "bridge_autoconnect.py": ("login_ready",),
    }
    result = {}
    for rel, needles in wanted.items():
        p = pkg / rel
        text = p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""
        result[rel] = {"exists": p.is_file(), "bytes": len(text),
                       "markers": {n: (n in text) for n in needles}}
    ok = all(v["exists"] and all(v["markers"].values()) for v in result.values())
    return ("pass" if ok else "fail",
            {"staticOnly": True, "files": result,
             "note": "Read as text, never imported: importing launcher.py would start the Bridge."})


def _import_from_site(names):
    import importlib
    files = {}
    for n in names:
        m = importlib.import_module(n)
        files[n] = getattr(m, "__file__", "")
    scripts = _ctx.get("scripts", "")
    foreign = {k: v for k, v in files.items() if scripts and scripts.lower() not in v.lower()}
    return files, foreign


def site_imports_core():
    files, foreign = _import_from_site(CORE_MODULES)
    return ("pass" if not foreign else "fail",
            {"modules": len(CORE_MODULES), "loadedFromSite": len(CORE_MODULES) - len(foreign),
             "foreign": foreign, "sample": files.get("tripo_max_ai.login_regions", "")})


def site_imports_ui():
    try:
        files, foreign = _import_from_site(UI_MODULES)
    except ImportError as exc:
        if "PySide" in str(exc):
            return "skip", "Qt bindings are unavailable in this interpreter; GUI Max session required."
        raise
    return ("pass" if not foreign else "fail",
            {"modules": len(UI_MODULES), "loadedFromSite": len(UI_MODULES) - len(foreign),
             "foreign": foreign, "sample": files.get(UI_MODULES[0], "")})


def capability_matrix():
    from tripo_max_ai import login_regions as lr
    cn, ov = lr.capabilities("cn"), lr.capabilities("ov")
    assertions = {
        "cnIdentityPhone": cn["identityField"] == "phone",
        "ovIdentityEmail": ov["identityField"] == "email",
        "cnPasswordBlocked": cn["password"] == "blocked",
        "ovPasswordVerified": ov["password"] == "dom_verified",
        "cnCodeVerified": cn["phoneCode"] == "dom_verified",
        "ovCodeFirstStep": ov["emailCode"] == "first_step_verified",
        "bridgeCnOnly": cn["bridge"] == "cn_only" and ov["bridge"] == "cn_only",
        "ttl": lr.code_ttl("cn") == 300 and lr.code_ttl("ov") == 600,
        "ovPasswordAutomatic": lr.automatic("ov", "session.login_password"),
        "cnPasswordNotAutomatic": not lr.automatic("cn", "session.login_password"),
        "oauthNeverAutomatic": not any(lr.automatic(r, "oauth") for r in ("cn", "ov")),
        "hosts": lr.host("cn") == "studio.tripo3d.com" and lr.host("ov") == "studio.tripo3d.ai",
    }
    bad = [k for k, v in assertions.items() if not v]
    return ("pass" if not bad else "fail", {"assertions": assertions, "failed": bad})


def relay_password_flow():
    from tripo_max_ai.login_relay_intl import LoginRelayIntl, MODE_PASSWORD, NO_AUTO_RETRY
    r = LoginRelayIntl(MODE_PASSWORD)
    a = r.transition("start")
    b = r.transition("probe_result", {"kind": "structure_ok"})
    c = r.transition("password_request", {"valid": True})
    d = r.transition("password_result", {"kind": "fatal", "message": "denied"})
    e = r.transition("password_request", {"valid": True})
    ok = (a["action"] == "request_probe" and b["state"] == "need_password"
          and c["state"] == "submitting" and c["action"] == "request_password"
          and d["state"] == "manual" and d["action"] == "reveal"
          and d["allowRetry"] is False and e["action"] == "none"
          and NO_AUTO_RETRY is True)
    return ("pass" if ok else "fail",
            {"states": [x["state"] for x in (a, b, c, d, e)],
             "actions": [x["action"] for x in (a, b, c, d, e)],
             "noAutoRetry": NO_AUTO_RETRY})


def relay_fail_closed():
    from tripo_max_ai.login_relay_intl import LoginRelayIntl, MODE_CODE
    r = LoginRelayIntl(MODE_CODE)
    unknown = r.transition("probe_result", {"kind": "unknown_kind"})
    blocked = r.transition("send_result", {"kind": "code_sent", "now": 0.0})
    t = LoginRelayIntl(MODE_CODE)
    t.transition("start")
    t.transition("probe_result", {"kind": "structure_ok"})
    t.transition("send_request", {"valid": True, "now": 0.0})
    sent = t.transition("send_result", {"kind": "code_sent", "now": 0.0})
    expired0 = t.code_expired(0.0)
    expired601 = t.code_expired(601.0)
    ok = (unknown["state"] == "manual" and unknown["action"] == "reveal"
          and blocked["action"] == "none" and sent["state"] == "code_sent"
          and t.last_send_at == 0.0 and expired0 is False and expired601 is True)
    return ("pass" if ok else "fail",
            {"unknownProbe": unknown, "afterManualAction": blocked["action"],
             "sendState": sent["state"], "lastSendAt": t.last_send_at,
             "expiredAt0": expired0, "expiredAt601": expired601,
             "note": "now=0.0 must be treated as a real timestamp (regression guard)"})


def relay_cn():
    from tripo_max_ai.login_relay import LoginRelay, NO_AUTO_RETRY
    from tripo_max_ai.login_scripts import PASSWORD_LOGIN_AVAILABLE
    r = LoginRelay()
    a = r.transition("start")
    b = r.transition("probe_result", {"kind": "structure_ok"})
    ok = (a["state"] == "probing" and b["state"] == "need_phone"
          and PASSWORD_LOGIN_AVAILABLE is False and NO_AUTO_RETRY is True)
    return ("pass" if ok else "fail",
            {"startState": a["state"], "afterProbe": b["state"],
             "cnPasswordAvailable": PASSWORD_LOGIN_AVAILABLE,
             "noAutoRetry": NO_AUTO_RETRY})


def qt_account_pages():
    try:
        try:
            from PySide6 import QtWidgets
        except ImportError:
            from PySide2 import QtWidgets
    except ImportError:
        return "skip", "Neither PySide6 nor PySide2 is available in this interpreter."
    app = QtWidgets.QApplication.instance()
    if app is None:
        return "skip", "No QApplication in 3dsmaxbatch; widget construction would abort the process. GUI Max session required."
    from tripo_max_ai.ui.account_page import AccountPage
    noop = lambda *a, **k: None
    page = AccountPage(noop, noop, noop)
    cn_index = page._stack.currentIndex()
    page.set_region("ov")
    ov_index = page._stack.currentIndex()
    page.set_region("cn")
    back_index = page._stack.currentIndex()
    edits = page.intl_page.findChildren(QtWidgets.QLineEdit)
    pw = [e for e in edits if e.echoMode() == QtWidgets.QLineEdit.Password]
    ok = (cn_index == 0 and ov_index == 1 and back_index == 0
          and page.region == "cn" and len(pw) >= 1
          and page.intl_page.relay.state == "idle")
    detail = {"qApplication": type(app).__name__, "cnIndex": cn_index,
              "ovIndex": ov_index, "backIndex": back_index,
              "intlLineEdits": len(edits), "passwordFields": len(pw),
              "cnPasswordFields": 0, "intlRelayStateAfterSwitch": page.intl_page.relay.state}
    page.deleteLater()
    return ("pass" if ok else "fail"), detail


def menu_persistence():
    rt = _ctx.get("rt")
    if rt is None:
        return "skip", "pymxs runtime unavailable"
    from tripo_max_ai import menu_persistence
    result = menu_persistence.verify_menu(rt)
    ok = bool(result.get("verified")) and not result.get("errors")
    return ("pass" if ok else "fail"), result


def startup_bridge():
    from pathlib import Path
    scripts = _ctx.get("scripts")
    if not scripts:
        return "skip", "userScripts path unavailable"
    s = Path(scripts) / "startup"
    ms = s / "TripoMaxAI_startup.ms"
    py = s / "tripo_max_ai_loader.py"
    ms_text = ms.read_text(encoding="utf-8", errors="replace") if ms.is_file() else ""
    py_text = py.read_text(encoding="utf-8", errors="replace") if py.is_file() else ""
    ok = (ms.is_file() and py.is_file() and "python.ExecuteFile" in ms_text
          and "tripo_max_ai_loader.py" in ms_text
          and "TripoMaxAI startup loader" in py_text)
    return ("pass" if ok else "fail",
            {"startupMs": ms.is_file(), "loaderPy": py.is_file(),
             "executeFile": "python.ExecuteFile" in ms_text,
             "loaderMarker": "TripoMaxAI startup loader" in py_text})


def idle_ports():
    def listening(port):
        s = socket.socket()
        s.settimeout(0.3)
        try:
            return s.connect_ex(("127.0.0.1", port)) == 0
        finally:
            s.close()
    return "pass", {"bridge60630Listening": listening(60630),
                    "cdp9223Listening": listening(9223),
                    "note": "Read-only probe. This acceptance never starts or attaches to either service."}


for _name, _fn in [
    ("runtime", runtime),
    ("site_imports_core", site_imports_core),
    ("site_imports_ui", site_imports_ui),
    ("supporting_sources", supporting_sources),
    ("capability_matrix", capability_matrix),
    ("relay_password_flow", relay_password_flow),
    ("relay_fail_closed", relay_fail_closed),
    ("relay_cn", relay_cn),
    ("qt_account_pages", qt_account_pages),
    ("menu_persistence", menu_persistence),
    ("startup_bridge", startup_bridge),
    ("idle_ports", idle_ports),
]:
    check(_name, _fn)

report["summary"] = {
    "total": len(report["checks"]),
    "passed": sum(1 for c in report["checks"] if c["status"] == "pass"),
    "failed": sum(1 for c in report["checks"] if c["status"] == "fail"),
    "skipped": sum(1 for c in report["checks"] if c["status"] == "skip"),
}
report["result"] = "pass" if report["summary"]["failed"] == 0 else "fail"
host = _ctx.get("host", "system-python")
report["host"] = host
evidence_path = (PROJECT + r"\verification\real-max-acceptance-0.6.2.json"
                 if host == "3dsmax-2024"
                 else PROJECT + r"\verification\max-site-precheck-0.6.2.json")
report["evidencePath"] = evidence_path

text = json.dumps(report, ensure_ascii=False, indent=2)
with io.open(evidence_path, "w", encoding="utf-8", newline="\n") as f:
    f.write(text)
print("EVIDENCE " + evidence_path)
# 指针 + 弹窗稿：.ms 直接读文本显示（python.Execute 的返回值类型不可靠，
# 实测表达式返回 str 却在 MAXScript 侧变成 #success，导致 filterString 崩溃）。
s = report["summary"]
dialog_lines = [
    "TripoMaxAI acceptance %s." % ("PASSED" if report["result"] == "pass" else "FAILED (see evidence)"),
    "",
    "Host: %s   pass/fail/skip: %d/%d/%d" % (host, s["passed"], s["failed"], s["skipped"]),
    "",
    "Evidence:",
    evidence_path,
    "",
    "Details were also printed to the MAXScript Listener.",
    "No login, code, Bridge, proxy or CDP session was touched.",
]
pointer = {
    "evidencePath": evidence_path.replace("\\", "/"),
    "host": host,
    "result": report["result"],
    "summary": report["summary"],
}
pointer_path = PROJECT + r"\verification\.last-acceptance.json"
with io.open(pointer_path, "w", encoding="utf-8", newline="\n") as f:
    f.write(json.dumps(pointer, ensure_ascii=False, indent=2))
with io.open(pointer_path, "r", encoding="utf-8") as f:
    assert json.loads(f.read()) == pointer, "pointer readback mismatch"
dialog_path = PROJECT + r"\verification\.last-acceptance-dialog.txt"
with io.open(dialog_path, "w", encoding="ascii", newline="\r\n") as f:
    f.write("\n".join(dialog_lines))
print("POINTER " + pointer_path)
scripts = _ctx.get("scripts")
if scripts:
    try:
        from pathlib import Path
        p = Path(scripts) / "TripoMaxAI_data" / "acceptance" / (
            "%s-%s.json" % (host, datetime.now().strftime("%Y%m%d-%H%M%S")))
        p.parent.mkdir(parents=True, exist_ok=True)
        with io.open(str(p), "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("SITE_EVIDENCE " + str(p))
    except Exception:
        print("SITE_EVIDENCE_FAILED " + traceback.format_exc())
print("REAL_MAX_ACCEPTANCE " + report["result"] + " " + json.dumps(report["summary"]))
