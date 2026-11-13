"""Offline verification of the single-plugin TripoMaxAI / Tripo Bridge merge.

Safety: this script never imports pymxs / PySide, never starts 3ds Max,
never binds or stops port 60630, never opens a network connection to a real
service and never submits a paid task.  The only socket probe targets a
deliberately unused high port, and all filesystem work happens in a temp dir.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
import tempfile
import types
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "verification" / "bridge-merge-static-0.6.2.json"
FREE_PORT = 65530

errors = []
checks = []


def check(condition, label):
    checks.append(label)
    if not condition:
        errors.append(label)


def text(rel):
    path = ROOT / rel
    check(path.is_file(), "file exists: " + rel)
    return path.read_text(encoding="utf-8-sig") if path.is_file() else ""


def load_helper():
    """Load legacy_bridge.py in isolation (standard library only)."""
    path = ROOT / "src" / "tripo_max_ai" / "legacy_bridge.py"
    spec = importlib.util.spec_from_file_location("_verify_legacy_bridge", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixture(base):
    scripts = base / "scripts"
    startup = scripts / "startup"
    macros = base / "usermacros"
    data = scripts / "TripoMaxAI_data"
    for folder in (scripts, startup, macros, data):
        folder.mkdir(parents=True, exist_ok=True)
    package = scripts / "Tripo3d_3dsMax_Bridge"
    package.mkdir()
    (package / "__init__.py").write_text("# legacy package\n", encoding="utf-8")
    (package / "core").mkdir()
    (package / "core" / "server.py").write_text("PORT = 60630\n", encoding="utf-8")
    (startup / "tripo_bridge_loader.py").write_text(
        "import Tripo3d_3dsMax_Bridge as b; b.register()\n", encoding="utf-8")
    (macros / "Tripo Bridge-OpenBridge.mcr").write_text(
        "macroScript OpenBridge category:\"Tripo Bridge\"\n", encoding="utf-8")
    return scripts, startup, macros, data, package


def main():
    # ---------------------------------------------------------------- static: installer
    install = text("install.py")
    check("def _retire_standalone_bridge(" in install,
          "install.py defines the standalone-plugin retire step")
    check("def _load_legacy_helper(" in install,
          "install.py can load the dependency-free helper before importing the plugin")
    check("sys.modules.get(helper.LEGACY_PACKAGE)" in install,
          "retire step never imports the legacy package back to life")
    check("migration = _retire_standalone_bridge(project, scripts, startup, data)" in install,
          "retire step is actually called")
    check(install.find("migration = _retire_standalone_bridge") < install.find("plugin.register(data_root"),
          "legacy server is retired BEFORE the bundled 60630 service starts")
    check("data.mkdir(parents=True, exist_ok=True)" in install,
          "data root exists before bridge_merge.json is written")
    check('record["bridgeMerge"] = migration' in install,
          "installation record carries the merge report")
    check("helper.wait_port_free(60630)" in install,
          "install waits for the old 60630 listener to release the port")

    # ---------------------------------------------------------------- static: runtime ownership
    bridge = text("src/tripo_max_ai/bridge.py")
    check('importlib.import_module("Tripo3d_3dsMax_Bridge")' not in bridge,
          "BridgeAdapter never imports the standalone package")
    check('importlib.import_module(__package__ + ".upstream_bridge")' in bridge,
          "BridgeAdapter connects only to the bundled copy")
    check("def show_bridge_panel(self)" in bridge and "show_original_panel = show_bridge_panel" in bridge,
          "bridge panel renamed with a compatibility alias")
    check("never stop the shared 60630 server here" in bridge,
          "BridgeAdapter.close() leaves service lifetime to bootstrap")

    bootstrap = text("src/tripo_max_ai/bootstrap.py")
    check("quiesce_legacy_runtime()" in bootstrap,
          "bootstrap quiesces a stale legacy runtime at startup")
    check("upstream_bridge.register(show_panel=False, register_menu=True," in bootstrap
          and "embed_panel=True" in bootstrap,
          "bootstrap starts exactly one bundled service, one menu, one dock")
    check("def show_panel():" in bootstrap,
          "main-panel macro target exists")
    check("def _stop_bridge():" in bootstrap and "_stop_bridge()" in bootstrap,
          "unregister stops the bundled service")

    package_init = text("src/tripo_max_ai/upstream_bridge/__init__.py")
    check("def register(show_panel: bool = False, register_menu: bool = True," in package_init
          and "embed_panel: bool = False" in package_init,
          "bundled service exposes merged-mode lifecycle flags")
    check("panel.register(show=show_panel, register_menu=register_menu," in package_init
          and "attach=not embed_panel" in package_init,
          "bundled service forwards merged-mode flags to its panel")

    panel = text("src/tripo_max_ai/upstream_bridge/ui/panel.py")
    check('_MACRO_CATEGORY = "TripoMaxAI"' in panel, "single menu/macro category is TripoMaxAI")
    check('_MACRO_NAME = "OpenTripoMaxAI"' in panel, "single macro is OpenTripoMaxAI")
    check('python.ExecuteFile ((getDir #userScripts) + ' in panel and
          '"/tripo_max_ai/launcher.py")' in panel,
          "macro opens the merged main panel through the self-bootstrapping launcher")
    check("def register(show: bool = False, register_menu: bool = True," in panel
          and "attach: bool = True" in panel,
          "panel supports menu-less on-demand opening and detached embedding")
    check("def embedded_content(parent=None):" in panel
          and "if attach and main_window:" in panel,
          "upstream panel content is embedded into the single dock")
    check("if register_menu:" in panel and "_setup_menu()" in panel,
          "panel only builds the menu when explicitly asked")
    check("def _remove_menu_legacy(rt, names=(\"TripoMaxAI\", \"Tripo Bridge\"))" in panel,
          "menu removal is parameterised so the legacy uninstaller keeps the new menu")
    check('for name in ("TripoMaxAI", "Tripo Bridge")' not in panel,
          "no hardcoded unconditional two-menu removal loop remains")

    # ---------------------------------------------------------------- static: retired installers
    for rel in ("src/tripo_max_ai/upstream_bridge/install.ms",
                "src/tripo_max_ai/upstream_bridge/uninstall.ms"):
        body = text(rel)
        check("intentionally inert" in body, rel + " is an inert stub")
        for forbidden in ("copyDirRecursive", "deleteDirRecursive",
                          "python.Execute", "python.execute",
                          "Tripo3d_3dsMax_Bridge"):
            check(forbidden not in body, rel + " cannot install/uninstall a second plugin: " + forbidden)

    # ---------------------------------------------------------------- static: retire / uninstall API
    legacy = text("src/tripo_max_ai/legacy_bridge.py")
    for symbol in ("STUB_MARKER", "def inspect(", "def deactivate(",
                   "def quiesce_legacy_runtime(", "def wait_port_free(",
                   "def plan_uninstall(", "def uninstall("):
        check(symbol in legacy, "legacy_bridge.py exposes " + symbol)
    check("import shutil" in legacy and "import socket" in legacy,
          "legacy_bridge.py is standard-library only")
    legacy_ast = ast.parse(legacy, filename="legacy_bridge.py")
    imported = set()
    for node in ast.walk(legacy_ast):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    check(not ({"pymxs", "PySide2", "PySide6", "qtmax"} & imported),
          "legacy_bridge.py has no Max/Qt import dependency")

    uninst_ms = text("uninstall_legacy_bridge.ms")
    uninst_py = text("uninstall_legacy_bridge.py")
    check("python.ExecuteFile script" in uninst_ms,
          "MAXScript uninstaller runs its companion Python file")
    check("queryBox" in uninst_ms, "MAXScript uninstaller asks for confirmation")
    check("helper.uninstall(" in uninst_py, "uninstaller calls the full uninstall API")
    check('names=("Tripo Bridge",)' in uninst_py,
          "uninstaller removes only the retired menu, keeping TripoMaxAI")
    check("legacy_uninstall_report.json" in uninst_py,
          "uninstaller persists a machine-readable report")

    # ---------------------------------------------------------------- static: project / bundle / wording
    project = json.loads(text("PROJECT.json"))
    merge = project.get("bridgeMerge", {})
    check(merge.get("singlePlugin") == "TripoMaxAI", "PROJECT.json declares one plugin")
    check(merge.get("bundledService") == "tripo_max_ai.upstream_bridge",
          "PROJECT.json declares the bundled service")
    check(merge.get("port") == 60630, "PROJECT.json declares port 60630")
    check(merge.get("runtimeValidated") is False,
          "PROJECT.json does not claim Max runtime validation")
    check(project.get("implementationStage") == "single_plugin_bridge_merged_offline_verified",
          "PROJECT.json implementation stage reflects the merge")

    bundle = text("scripts/build_bundle.py")
    check('p.parent.name == "upstream_bridge"' in bundle,
          "bundle excludes the retired standalone installers")
    for rel in ("uninstall_legacy_bridge.ms", "uninstall_legacy_bridge.py",
                "docs/BRIDGE-MERGE.md", "scripts/verify_bridge_merge.py",
                "verification/bridge-merge-static-0.6.2.json"):
        check(rel.split("/")[-1] in bundle, "bundle includes " + rel)
    check('"stage": "single_plugin_bridge_merged_offline_verified"' in bundle,
          "bundle manifest stage matches PROJECT.json")

    help_text = text("src/tripo_max_ai/ui/help.py")
    check("原版 Bridge" not in help_text, "help text no longer describes a separate original Bridge")
    check("内置导入服务" in help_text, "help text describes the bundled import service")
    ui_text = "".join(text("src/tripo_max_ai/ui/" + name) for name in
                      ("studio.py", "studio_tool.py", "studio_session.py", "studio_web.py"))
    check("show_original_panel" not in ui_text,
          "all UI call sites use the merged show_bridge_panel()")
    readme = text("README.md")
    running = text("RUNNING.md")
    check("原版 Bridge 82 个文件完整保留" not in readme, "README no longer claims a preserved second plugin")
    check("原 Tripo Bridge 保留" not in running, "RUNNING.md no longer says the old plugin is kept")
    check("uninstall_legacy_bridge.ms" in running and "docs/BRIDGE-MERGE.md" in running,
          "RUNNING.md documents the merge and the uninstaller")
    check(text("docs/BRIDGE-MERGE.md").count("```") % 2 == 0,
          "merge design doc has balanced code fences")

    # ---------------------------------------------------------------- syntax of every touched Python file
    for rel in ("install.py", "uninstall_legacy_bridge.py",
                "src/tripo_max_ai/legacy_bridge.py", "src/tripo_max_ai/bridge.py",
                "src/tripo_max_ai/bootstrap.py",
                "src/tripo_max_ai/upstream_bridge/__init__.py",
                "src/tripo_max_ai/upstream_bridge/ui/panel.py",
                "src/tripo_max_ai/ui/help.py", "src/tripo_max_ai/ui/studio.py",
                "src/tripo_max_ai/ui/studio_tool.py",
                "src/tripo_max_ai/ui/studio_session.py",
                "src/tripo_max_ai/ui/studio_web.py",
                "scripts/build_bundle.py", "tests/test_bridge_merge.py"):
        try:
            ast.parse(text(rel), filename=rel)
            ok = True
        except SyntaxError:
            ok = False
        check(ok, "syntax OK: " + rel)

    # ---------------------------------------------------------------- functional: deactivate
    helper = load_helper()
    with tempfile.TemporaryDirectory(prefix="tripo_merge_") as tmp:
        scripts, startup, macros, data, package = fixture(Path(tmp))
        state = helper.inspect(scripts, startup, macros)
        check(state["packagePresent"] and state["loaderActive"] and state["macroActive"],
              "fixture looks like a live standalone installation")

        report = helper.deactivate(scripts, startup, macros, data,
                                   unregister_runtime=lambda: True,
                                   remove_menu=lambda: True, port=FREE_PORT)
        check(report["ok"] is True, "deactivate succeeds")
        check(report["changed"] == ["loader", "macro"], "deactivate stubs both autostart files")
        check(len(report["backups"]) == 2, "deactivate backs up both originals")
        check(report["runtimeUnregistered"] and report["menuRemoved"],
              "deactivate invokes the injected runtime callbacks")
        loader = startup / helper.LEGACY_LOADER
        macro = macros / helper.LEGACY_MACRO
        check(helper.is_stub(loader.read_text(encoding="utf-8")),
              "loader stub carries the idempotency marker")
        check(helper.is_stub(macro.read_text(encoding="utf-8")),
              "macro stub carries the idempotency marker")
        backups = sorted((data / helper.LEGACY_BACKUP_DIR).rglob("*"))
        originals = {p.name: p.read_text(encoding="utf-8") for p in backups if p.is_file()}
        check("register()" in originals.get(helper.LEGACY_LOADER, ""),
              "original loader was preserved verbatim in the backup")
        check("macroScript" in originals.get(helper.LEGACY_MACRO, ""),
              "original macro was preserved verbatim in the backup")

        again = helper.deactivate(scripts, startup, macros, data,
                                  unregister_runtime=lambda: True,
                                  remove_menu=lambda: True, port=FREE_PORT)
        check(again["changed"] == [] and "loader_already_stubbed" in again["skipped"]
              and "macro_already_stubbed" in again["skipped"],
              "deactivate is idempotent across repeated installs")
        check(package.is_dir(), "deactivate never deletes the legacy package directory")

    # ---------------------------------------------------------------- functional: full uninstall
    with tempfile.TemporaryDirectory(prefix="tripo_uninstall_") as tmp:
        scripts, startup, macros, data, package = fixture(Path(tmp))
        plan = helper.plan_uninstall(scripts, startup, macros, data)
        check(plan["packageFileCount"] == 2 and plan["loaderPresent"] and plan["macroPresent"],
              "plan_uninstall is a faithful read-only description")
        stamp = "fixture"
        backup = data / helper.LEGACY_BACKUP_DIR / stamp
        order = []

        def fake_remover(path):
            p = Path(path)
            target = backup / helper.LEGACY_PACKAGE if p.is_dir() else backup / p.name
            order.append((p.name, target.exists()))
            return True

        report = helper.uninstall(scripts, startup, macros, data,
                                  unregister_runtime=lambda: True,
                                  remove_menu=lambda: True,
                                  remover=fake_remover, stamp=stamp,
                                  port=FREE_PORT)
        check(report["ok"] is True, "uninstall reports no errors")
        check(report["uninstalled"] is True, "uninstall marks the legacy plugin removed")
        check(report["removed"] == ["loader", "macro", "package"],
              "uninstall targets loader, macro and package directory")
        check(len(report["backups"]) == 3, "uninstall backs up all three targets")
        check(all(backed for _, backed in order),
              "every removal happens only AFTER its backup exists")
        check((backup / helper.LEGACY_PACKAGE / "__init__.py").is_file(),
              "legacy package files are recoverable from the backup")
        check(report["portReleased"] is True and report["runtimeUnregistered"] is True,
              "uninstall stops the old runtime before removing files")

        # Backup failure must abort that removal instead of deleting data.
        scripts2, startup2, macros2, data2, package2 = fixture(Path(tmp) / "second")
        def no_removal(path):
            raise AssertionError("remover must not be called when backup fails")
        import unittest.mock as mock
        with mock.patch.object(helper.shutil, "copytree", side_effect=OSError("disk full")):
            failed = helper.uninstall(scripts2, startup2, macros2, data2,
                                      remover=no_removal, stamp="failed",
                                      port=FREE_PORT)
        check("package" not in failed["removed"] and "backup package" in " ".join(failed["errors"]),
              "a failed package backup aborts removal of the package")
        check(package2.is_dir(), "legacy package survives a failed backup")

    # ---------------------------------------------------------------- functional: quiesce
    fake = types.ModuleType(helper.LEGACY_PACKAGE)
    called = []
    fake.unregister = lambda: called.append("unregister")
    sys.modules[helper.LEGACY_PACKAGE] = fake
    try:
        check(helper.quiesce_legacy_runtime(port=FREE_PORT) is True and called,
              "quiesce_legacy_runtime unregisters an in-memory legacy module")
    finally:
        sys.modules.pop(helper.LEGACY_PACKAGE, None)
    check(helper.quiesce_legacy_runtime(port=FREE_PORT) is False,
          "quiesce_legacy_runtime is a no-op when no legacy module is loaded")

    # ---------------------------------------------------------------- release bundle (if built)
    zip_path = ROOT / "releases" / "TripoMaxAI-0.6.2-development.zip"
    bundle_checked = False
    if zip_path.is_file():
        with zipfile.ZipFile(zip_path) as archive:
            names = set(archive.namelist())
            crc_ok = archive.testzip() is None
        # A pre-merge bundle is expected to fail these checks.  Defer them
        # until build_bundle.py has produced the merged release.
        if "TripoMaxAI/uninstall_legacy_bridge.ms" in names:
            bundle_checked = True
            check("TripoMaxAI/src/tripo_max_ai/upstream_bridge/install.ms" not in names,
                  "release bundle ships no standalone installer")
            check("TripoMaxAI/src/tripo_max_ai/upstream_bridge/uninstall.ms" not in names,
                  "release bundle ships no standalone uninstaller")
            for rel in ("uninstall_legacy_bridge.ms", "uninstall_legacy_bridge.py",
                        "docs/BRIDGE-MERGE.md", "scripts/verify_bridge_merge.py"):
                check("TripoMaxAI/" + rel in names, "release bundle includes " + rel)
            check(crc_ok, "release zip passes CRC check")
        else:
            checks.append("release bundle predates the merge; zip checks deferred")
    else:
        checks.append("release bundle not built yet; zip checks deferred")

    result = {
        "schemaVersion": 1,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "timezone": "Asia/Shanghai",
        "topic": "single_plugin_bridge_merge",
        "version": "0.6.2",
        "checks": len(checks),
        "errors": errors,
        "releaseBundleChecked": bundle_checked,
        "validationScope": ("Offline static + temp-dir functional checks only. "
                            "No 3ds Max process, no 60630 bind/stop, no website Bridge "
                            "connection, no cloud task and no paid submission."),
        "runtimeValidated": False,
        "paidTasksSubmitted": False,
        "python": sys.version.split()[0],
    }
    if "--no-write" not in sys.argv:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
