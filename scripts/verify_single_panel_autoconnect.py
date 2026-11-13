"""Offline verification: one dock + login-gated auto-connect with retry.

Static assertions prove no second QDockWidget is attached and no UI button
opens the old separate panel.  The pure AutoConnectPolicy is imported and
driven through login / failure / backoff / link-up / disconnect / auth-loss
scenarios with fixed timestamps, so the retry logic is tested without Max.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "verification" / "single-panel-autoconnect-static-0.6.2.json"
CHECKS = []
ERRORS = []


def check(condition, message):
    CHECKS.append(message)
    if not condition:
        ERRORS.append(message)


def text(rel):
    return (ROOT / rel).read_text(encoding="utf-8-sig")


def load_policy():
    path = ROOT / "src" / "tripo_max_ai" / "bridge_autoconnect.py"
    spec = importlib.util.spec_from_file_location("_verify_auto_connect", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    bootstrap = text("src/tripo_max_ai/bootstrap.py")
    check("embed_panel=True" in bootstrap,
          "bootstrap starts the bundled service in embedded (single-dock) mode")
    check("upstream_bridge.register(show_panel=False, register_menu=True," in bootstrap,
          "bootstrap still owns the one menu and the 60630 service")

    package = text("src/tripo_max_ai/upstream_bridge/__init__.py")
    check("embed_panel: bool = False" in package,
          "bundled service exposes an opt-in embed flag")
    check("attach=not embed_panel" in package,
          "embed flag is forwarded as attach=False to the panel shell")

    shell = text("src/tripo_max_ai/upstream_bridge/ui/panel.py")
    check("def register(show: bool = False, register_menu: bool = True," in shell
          and "attach: bool = True" in shell,
          "panel register supports detached (embedded) shell creation")
    check("if attach and main_window:" in shell
          and shell.count("main_window.addDockWidget(") == 1,
          "addDockWidget is guarded by attach and appears exactly once")
    check("def embedded_content(parent=None):" in shell
          and "content.setParent(parent)" in shell,
          "embedded_content hands the real UI widget to the single dock")
    check("_embedded_content is not None" in shell,
          "embedded mode never shows an empty second dock")
    check("def register(show: bool = False, register_menu: bool = True," in shell
          and "def unregister()" in shell,
          "menu / lifecycle API still present")

    facade = text("src/tripo_max_ai/bridge.py")
    check("open_bridge_page" in facade and "panel.register(show=True" not in facade,
          "show_bridge_panel switches to the single dock's page, never a new window")
    check("show_original_panel = show_bridge_panel" in facade,
          "legacy helper alias still resolves to the merged entry point")

    main_panel = text("src/tripo_max_ai/ui/panel.py")
    check('addTab("导入服务")' in main_panel and "BridgePage()" in main_panel,
          "main dock has an Import Service tab hosting BridgePage")
    check("self.workspace.addWidget(self.bridge_page)" in main_panel
          and "def open_bridge_page(self):" in main_panel,
          "Import Service page is a third workspace page with one entry point")
    check("open_bridge=self.open_bridge_page" in main_panel
          and "on_bridge_requested=self.open_bridge_page" in main_panel,
          "both former popup call sites now target the same dock page")
    check("self.bridge_page.dispose()" in main_panel,
          "embedded page timer is stopped with the main dock")

    page = text("src/tripo_max_ai/ui/bridge_page.py")
    check("embedded_content(" in page and "addDockWidget" not in page,
          "embedded page reuses upstream UI without creating another dock")
    check("不会弹出第二个窗口" in page,
          "degraded mode explicitly refuses a second window")

    studio = text("src/tripo_max_ai/ui/studio.py")
    session = text("src/tripo_max_ai/ui/studio_session.py")
    check("show_bridge_panel" not in studio and "show_bridge_panel" not in session,
          "no UI call site opens the separate import-service dock any more")
    check("打开导入服务状态与设置" not in studio
          and "Bridge 状态与设置" not in session,
          "old popup button labels are gone")
    check("_open_bridge" in studio and "_show_bridge" in session,
          "both buttons now switch to the single dock's Import Service page")
    check("studioSessionAutoBridge" in session
          and "AutoConnectPolicy" in session,
          "auto-connect is a user setting backed by the pure policy")
    check("_auto_session_available" in session
          and "session.bridge_connect" in session,
          "watchdog reuses an existing session for the DCC switch")
    check("def _on_login_ready(self):" in session
          and "def _auto_tick(self):" in session
          and "def _manual_bridge_connect(self):" in session,
          "login trigger, watchdog tick and manual override all exist")
    check("_auto.login_lost()" in session and "_auto.login_ready()" in session,
          "session loss disarms and login confirmation arms the watchdog")
    check("ensure_service" in session and "self.bridge.connect()" in session,
          "a dead local 60630 service is healed idempotently")

    launcher = text("src/tripo_max_ai/launcher.py")
    check('hasattr(panel, "open_bridge_page")' in launcher
          and "tripo_max_ai.unregister()" in launcher,
          "launcher rebuilds a panel created by an older build")
    check("single dock's Import Service page" in facade,
          "single-dock entry point is documented in the bridge facade")

    policy_source = text("src/tripo_max_ai/bridge_autoconnect.py")
    tree = ast.parse(policy_source, filename="bridge_autoconnect.py")
    armed_true = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Assign)
                    and isinstance(sub.value, ast.Constant)
                    and sub.value.value is True
                    and any(isinstance(t, ast.Attribute) and t.attr == "armed"
                            and isinstance(t.value, ast.Name) and t.value.id == "self"
                            for t in sub.targets)):
                armed_true.append(node.name)
    check(armed_true == ["login_ready"],
          "armed can only be set True inside login_ready() (no unattended start)")
    check("never starts" in policy_source or "never start" in policy_source,
          "policy documents that it never starts a browser")
    check("region == 'cn'" in policy_source,
          "policy documents the domestic-region gate")

    # ------------------------------------------------------------ functional
    mod = load_policy()
    P = mod.AutoConnectPolicy
    p = P(True)
    check(not p.can_attempt() and not p.armed,
          "fresh policy is inert until a login is confirmed")
    check(p.bridge_state(False, True, 0.0)[1] == "idle",
          "no DCC request is made before login")
    check(p.bridge_state(False, False, 0.0)[1] == "ensure_service",
          "dead 60630 service is healed even before login (no browser)")
    check(p.login_ready() == 0 and p.can_attempt(),
          "login_ready arms the watchdog and schedules an immediate attempt")
    check(p.mark_attempt(1.0) is True,
          "an armed attempt is allowed")
    delays = []
    for i, now in enumerate((2.0, 6.0, 12.0, 25.0, 50.0, 90.0)):
        delay, action = p.request_result(False, "trigger_not_found", now)
        check(action == "retry", "transient failure #%d schedules a retry" % (i + 1))
        delays.append(delay)
    check(delays == [2, 5, 10, 20, 30, 30],
          "backoff ladder is 2/5/10/20/30 and caps at 30 s")
    check(p.request_result(True, "", 100.0) == (None, "await_link"),
          "success waits for the real WebSocket link instead of claiming victory")
    check(p.bridge_state(False, True, 110.0)[1] == "monitor",
          "switch on but link not up yet: watch, do not spam the page")
    check(p.bridge_state(False, True, 121.0)[1] == "retry_link_timeout",
          "link still absent after the timeout: one idempotent re-check")
    check(p.bridge_state(True, True, 122.0)[1] == "connected" and p.attempts == 0,
          "connected state clears the backoff ladder")
    check(p.bridge_state(False, True, 123.0)[1] == "retry_disconnect",
          "a dropped link immediately triggers another attempt")
    check(p.request_result(False, "authentication_or_permission_required",
                           124.0) == (None, "needs_login"),
          "auth failure stops the loop instead of hammering the page")
    check(not p.can_attempt() and bool(p.fatal),
          "fatal state disables further automatic attempts")
    check(p.login_ready() == 0 and not p.fatal and p.can_attempt(),
          "a fresh login clears the fatal stop and re-arms the watchdog")
    check(p.set_enabled(False) is None and not p.can_attempt(),
          "turning the setting off disarms the watchdog")
    check(P(False).login_ready() is None,
          "disabled policy never schedules an attempt on login")

    # Syntax of every touched Python file.
    for rel in ("src/tripo_max_ai/bootstrap.py", "src/tripo_max_ai/bridge.py",
                "src/tripo_max_ai/bridge_autoconnect.py",
                "src/tripo_max_ai/upstream_bridge/__init__.py",
                "src/tripo_max_ai/upstream_bridge/ui/panel.py",
                "src/tripo_max_ai/ui/panel.py",
                "src/tripo_max_ai/ui/bridge_page.py",
                "src/tripo_max_ai/ui/studio.py",
                "src/tripo_max_ai/ui/studio_session.py"):
        try:
            ast.parse(text(rel), filename=rel)
            ok = True
        except SyntaxError:
            ok = False
        check(ok, "syntax OK: " + rel)

    report = {
        "version": "0.6.2",
        "stage": "single_panel_auto_connect_offline_verified",
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "checks": len(CHECKS),
        "errors": ERRORS,
        "runtimeValidated": False,
        "notes": "Single dock + login-gated DCC auto-connect verified offline; "
                 "Max runtime still requires hotfix.ms or a restart.",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("single-panel/auto-connect: %d checks / %d errors -> %s"
          % (len(CHECKS), len(ERRORS), OUT.name))
    for error in ERRORS:
        print("  FAIL " + error)
    return 1 if ERRORS else 0


if __name__ == "__main__":
    sys.exit(main())
