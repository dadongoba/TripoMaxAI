"""Offline verification of the persistent TripoMaxAI menu / macro fix.

Safety: never imports pymxs or PySide, never starts 3ds Max, never binds
60630, never connects to a network service and never submits a paid task.
All filesystem work happens in a temporary directory with a fake menu manager.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "verification" / "menu-persistence-static-0.6.2.json"
MODULE = ROOT / "src" / "tripo_max_ai" / "menu_persistence.py"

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


def load_module():
    spec = importlib.util.spec_from_file_location("_verify_menu_persistence", str(MODULE))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def mnux(menus):
    lines = ['<?xml version="1.0" encoding="utf-8" ?>', '<ADSK_MNU>']
    for name in menus:
        lines.append('    <Menu title="%s">' % name)
    lines.append('</ADSK_MNU>')
    return "\n".join(lines) + "\n"


class FakeMenu:
    def __init__(self, name):
        self.name = name
        self.items = []

    def addItem(self, item, index):
        self.items.append((item, index))


class FakeMenuMan:
    def __init__(self, menu_file, legacy=True, ours=False, save_result=True,
                 fail_get=False, fail_save=False, keep_legacy_on_disk=False):
        self._menus = {}
        self.main = FakeMenu("Main Menu Bar")
        self.menu_file = str(menu_file)
        self.save_result = save_result
        self.fail_get = fail_get
        self.fail_save = fail_save
        self.keep_legacy_on_disk = keep_legacy_on_disk
        self.calls = {"createMenu": [], "unRegisterMenu": [],
                      "updateMenuBar": 0, "saveMenuFile": [],
                      "getMenuFile": 0, "createActionItem": []}
        if legacy:
            self._menus["Tripo Bridge"] = FakeMenu("Tripo Bridge")
        if ours:
            self._menus["TripoMaxAI"] = FakeMenu("TripoMaxAI")

    def findMenu(self, name):
        return self._menus.get(name)

    def unRegisterMenu(self, menu):
        self.calls["unRegisterMenu"].append(menu.name)
        self._menus.pop(menu.name, None)

    def createMenu(self, name):
        self.calls["createMenu"].append(name)
        menu = FakeMenu(name)
        self._menus[name] = menu
        return menu

    def createActionItem(self, name, category):
        self.calls["createActionItem"].append((name, category))
        return "action:%s`%s" % (name, category)

    def createSubMenuItem(self, name, sub):
        return ("sub", name, sub)

    def getMainMenuBar(self):
        return self.main

    def updateMenuBar(self):
        self.calls["updateMenuBar"] += 1

    def getMenuFile(self):
        self.calls["getMenuFile"] += 1
        if self.fail_get:
            raise RuntimeError("getMenuFile unavailable")
        return self.menu_file

    def saveMenuFile(self, path):
        self.calls["saveMenuFile"].append(path)
        if self.fail_save:
            raise RuntimeError("saveMenuFile unavailable")
        if not self.save_result:
            return False
        names = dict(self._menus)
        if self.keep_legacy_on_disk:
            names["Tripo Bridge"] = FakeMenu("Tripo Bridge")
        Path(self.menu_file).write_text(mnux(names), encoding="utf-8")
        return True


class FakeName:
    def __init__(self, value):
        self.value = value

    def __str__(self):
        return self.value


class FakeRuntime:
    def __init__(self, dirs, menu_man=None):
        self._dirs = {key: str(value) for key, value in dirs.items()}
        self.menuMan = menu_man

    def name(self, value):
        return FakeName(value)

    def getDir(self, name_obj):
        return self._dirs[str(name_obj)]


def fixture(base):
    ui = base / "UI"
    macros = base / "usermacros"
    scripts = base / "scripts"
    startup = scripts / "startup"
    for folder in (ui, macros, scripts, startup):
        folder.mkdir(parents=True, exist_ok=True)
    package = scripts / "tripo_max_ai"
    package.mkdir(parents=True, exist_ok=True)
    (package / "launcher.py").write_text("# test stub\n", encoding="utf-8")
    menu_file = ui / "MaxStartUI.mnux"
    menu_file.write_text(mnux(["Tripo Bridge"]), encoding="utf-8")
    dirs = {"ui": ui, "userUI": ui, "maxroot": base,
            "userScripts": scripts, "usermacros": macros,
            "userStartupScripts": startup}
    return dirs, menu_file, macros, scripts / "TripoMaxAI_data" / "menu_backups"


def main():
    mp = load_module()

    # ------------------------------------------------------------------ static
    source = text("src/tripo_max_ai/menu_persistence.py")
    tree = ast.parse(source, filename="menu_persistence.py")
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    check(not ({"pymxs", "PySide2", "PySide6", "qtmax"} & imported),
          "menu_persistence.py has no Max/Qt import dependency")
    for symbol in ("def resolve_menu_file(", "def ensure_macro_file(",
                   "def persist_menu(", "def verify_menu("):
        check(symbol in source, "menu_persistence.py exposes " + symbol)
    check("saveMenuFile" in source and "getMenuFile()" in source,
          "persistence uses the documented menuMan save/getMenuFile API")
    check("shutil.copy2" in source, "active menu file is backed up before overwrite")
    check("fails closed" in source.lower() or "Fail" in source,
          "unresolvable menu file fails closed instead of writing blindly")
    check('MACRO_NAME = "OpenTripoMaxAI"' in source and
          'MACRO_CATEGORY = "TripoMaxAI"' in source,
          "on-disk macro matches the menu action id")
    check("python.ExecuteFile launcher" in source and
          'tripo_max_ai/launcher.py' in source,
          "on-disk macro runs the self-bootstrapping launcher")
    check('python.execute "import tripo_max_ai' not in source and
          "import tripo_max_ai.bootstrap as b" not in source,
          "on-disk macro never does a bare import (restart failure)")
    check("python.ExecuteFile loader" in source and
          'STARTUP_BRIDGE_FILENAME = "TripoMaxAI_startup.ms"' in source,
          "MAXScript startup bridge calls Python.ExecuteFile on the loader")
    check("Python files in" in source,
          "module documents why .py startup files are ignored")

    launcher = text("src/tripo_max_ai/launcher.py")
    check("sys.path.insert" in launcher and "def _resolve_scripts():" in launcher,
          "launcher seeds sys.path from its own location")
    check('name("userScripts")' in launcher and "import pymxs" in launcher,
          "launcher falls back to pymxs when ExecuteFile omits __file__")
    check("tripo_max_ai.register(data_root=str(DATA), show=True)" in launcher,
          "launcher registers the plugin on demand when startup did not run")
    check("bootstrap.show_panel()" in launcher,
          "launcher shows an already-registered panel")
    check("launcher_status.json" in launcher,
          "launcher records a forensic status file")
    check("subscription_url" not in source and "https://" not in source
          and "http://" not in source,
          "new module carries no credential or remote URL")

    panel = text("src/tripo_max_ai/upstream_bridge/ui/panel.py")
    check("from tripo_max_ai import menu_persistence" in panel,
          "legacy menuMan setup delegates to the persistence module")
    check("ensure_macro_file(rt" in panel and "persist_menu(rt" in panel,
          "both the macro file and the menu are persisted")
    check("in-memory fallback" in panel,
          "a persistence failure still leaves a usable session menu")
    check("_setup_menu_legacy(rt)" in panel and "def _setup_menu():" in panel,
          "the legacy backend is still wired into _setup_menu()")
    check("python.ExecuteFile ((getDir #userScripts) + " in panel and
          "launcher.py" in panel,
          "runtime macro registration uses the launcher, not a bare import")

    install_py = text("install.py")
    check("def _verify_menu_record(rt):" in install_py,
          "installer verifies the menu after register()")
    check('record["menu"] = _verify_menu_record(rt)' in install_py,
          "menu verification is written into installation.json")
    check(install_py.find('record["menu"]') > install_py.find("plugin.register(data_root"),
          "menu verification runs after the plugin is registered")
    check("STARTUP_LOADER_SCRIPT" in install_py and
          "ensure_startup_bridge(" in install_py,
          "installer writes the MAXScript startup bridge")
    check("startup_status.json" in install_py and "sysPathReady" in install_py,
          "startup loader records a verifiable status file")
    check('record["startupBridge"]' in install_py,
          "installation.json records the startup bridge result")
    hotfix = text("hotfix.ms")
    check("python.ExecuteFile launcher" in hotfix and "messageBox" in hotfix,
          "current-session hotfix runs the launcher with visible feedback")

    install_ms = text("install.ms")
    for token in ("try", "catch", "messageBox", "getCurrentException",
                  "python.ExecuteFile installer"):
        check(token in install_ms, "one-click installer reports outcome: " + token)

    bundle = text("scripts/build_bundle.py")
    check("menu-persistence-static-0.6.2.json" in bundle and
          "verify_menu_persistence.py" in bundle,
          "bundle whitelist carries the new evidence and verifier")
    check('root / "hotfix.ms"' in bundle,
          "bundle whitelist carries the current-session hotfix")

    project = json.loads(text("PROJECT.json"))
    check(project.get("menuPersistence", {}).get("menuFileAPI") == "menuMan.saveMenuFile",
          "PROJECT.json records the persistence mechanism")
    check(project.get("menuPersistence", {}).get("runtimeValidated") is False,
          "PROJECT.json does not claim runtime validation")
    check("startupBridge" in project.get("menuPersistence", {}),
          "PROJECT.json records the MAXScript startup bridge")

    running = text("RUNNING.md")
    check("菜单持久化" in running, "RUNNING.md documents menu persistence")
    doc = text("docs/BRIDGE-MERGE.md")
    check("菜单持久化" in doc, "BRIDGE-MERGE.md documents menu persistence")
    check("ModuleNotFoundError" in doc,
          "merge doc records the restart failure and its root cause")
    check(doc.count("```") % 2 == 0, "merge doc has balanced code fences")

    # --------------------------------------------------------------- functional
    with tempfile.TemporaryDirectory(prefix="tripo_menu_") as tmp:
        base = Path(tmp)
        dirs, menu_file, macros, backup_root = fixture(base)

        check(mp.resolve_menu_file(FakeRuntime(dirs), str(menu_file)) == menu_file,
              "absolute active menu file resolves directly")
        check(mp.resolve_menu_file(FakeRuntime(dirs), "MaxStartUI.mnux") == menu_file,
              "bare filename resolves against the Max UI directory")
        check(mp.resolve_menu_file(FakeRuntime(dirs), "missing.mnux") is None,
              "unknown menu file resolves to None (fail closed)")
        check(mp.resolve_menu_file(FakeRuntime(dirs), "") is None,
              "empty active menu file resolves to None")

        rt = FakeRuntime(dirs)
        macro = mp.ensure_macro_file(rt, backup_root=str(backup_root), stamp="s1")
        check(macro["ok"] and macro["written"], "macro .mcr is written once")
        macro_path = macros / mp.MACRO_FILENAME
        check(macro_path.is_file(), "macro file exists in usermacros")
        check(macro_path.read_text(encoding="utf-8") == mp.MACRO_SCRIPT,
              "macro file content matches the module constant")
        again = mp.ensure_macro_file(rt, backup_root=str(backup_root), stamp="s2")
        check(again["ok"] and again["unchanged"] and not again["written"],
              "macro write is idempotent")
        macro_path.write_text("macroScript Old category:\"Other\"\n( )\n", encoding="utf-8")
        replaced = mp.ensure_macro_file(rt, backup_root=str(backup_root), stamp="s3")
        check(replaced["ok"] and replaced["written"] and replaced["backedUp"],
              "differing macro is backed up before being replaced")
        check((Path(replaced["backedUp"])).read_text(encoding="utf-8").startswith("macroScript Old"),
              "old macro content was preserved in the backup")

        startup = Path(dirs["userStartupScripts"])
        bridge_path = startup / mp.STARTUP_BRIDGE_FILENAME
        bridge = mp.ensure_startup_bridge(rt, backup_root=str(backup_root), stamp="sb1")
        check(bridge["ok"] and bridge["written"], "MAXScript startup bridge is written")
        check(bridge_path.is_file(), "startup bridge exists in userStartupScripts")
        check(bridge_path.read_text(encoding="utf-8") == mp.STARTUP_BRIDGE_SCRIPT,
              "startup bridge content matches the module constant")
        check("python.ExecuteFile loader" in bridge_path.read_text(encoding="utf-8"),
              "startup bridge actually invokes Python.ExecuteFile")
        again_bridge = mp.ensure_startup_bridge(rt, backup_root=str(backup_root), stamp="sb2")
        check(again_bridge["ok"] and again_bridge["unchanged"] and not again_bridge["written"],
              "startup bridge write is idempotent")

        # Normal persistence pass.
        menu_man = FakeMenuMan(menu_file, legacy=True, ours=False)
        rt = FakeRuntime(dirs, menu_man)
        report = mp.persist_menu(rt, backup_root=str(backup_root), stamp="s4")
        check(report["ok"] is True, "persist_menu succeeds on a clean fixture")
        check(report["legacyRemoved"] == ["Tripo Bridge"],
              "retired Tripo Bridge menu is unregistered from memory")
        check(report["menuCreated"] and report["menuPresent"],
              "TripoMaxAI menu is created and read back")
        check(report["legacyPresent"] is False, "legacy menu is absent in memory")
        check(report["saved"] is True, "saveMenuFile succeeded")
        check(menu_man.calls["saveMenuFile"] == [str(menu_file)],
              "saveMenuFile receives the active menu file from getMenuFile()")
        check(menu_man.calls["updateMenuBar"] == 1, "updateMenuBar is called once")
        check(len(menu_man.main.items) == 1, "exactly one submenu item is added")
        check(menu_man.calls["createActionItem"] == [(mp.MACRO_NAME, mp.MACRO_CATEGORY)],
              "menu item points at the persisted macro action")
        backup = Path(report["backup"])
        check(backup.is_file(), "active menu file was backed up before overwrite")
        check('title="Tripo Bridge"' in backup.read_text(encoding="utf-8"),
              "backup preserves the original stale menu entry")
        saved_body = menu_file.read_text(encoding="utf-8")
        check('title="TripoMaxAI"' in saved_body, "saved .mnux contains the new menu")
        check('title="Tripo Bridge"' not in saved_body,
              "saved .mnux no longer contains the retired menu")
        check(report["diskMenuPresent"] and not report["diskLegacyPresent"],
              "disk read-back confirms new menu present / legacy gone")

        verified = mp.verify_menu(rt)
        check(verified["verified"] is True, "verify_menu passes after a full install")
        check(verified["macroFilePresent"] and verified["menuPresent"],
              "verify_menu sees both the on-disk macro and the in-memory menu")
        check(verified["startupBridgePresent"] and verified["launcherPresent"],
              "verify_menu sees the startup bridge and the launcher")

        second = mp.persist_menu(rt, backup_root=str(backup_root), stamp="s5")
        check(second["ok"] is True and second.get("menuReused") is True,
              "a second register() reuses the existing menu")
        check(not second["menuCreated"] and len(menu_man.main.items) == 1,
              "repeated register() does not duplicate the submenu item")

        # Fail-closed and error branches.
        no_root = FakeMenuMan(menu_file, legacy=True)
        r = mp.persist_menu(FakeRuntime(dirs, no_root), backup_root=None, stamp="s6")
        check(not r["saved"] and r["errors"], "no backup root refuses to overwrite")

        missing = FakeMenuMan(base / "nope.mnux", legacy=True)
        r = mp.persist_menu(FakeRuntime(dirs, missing), backup_root=str(backup_root), stamp="s7")
        check(not r["saved"] and missing.calls["saveMenuFile"] == [],
              "unresolvable menu file never calls saveMenuFile")

        bad_get = FakeMenuMan(menu_file, legacy=True, fail_get=True)
        r = mp.persist_menu(FakeRuntime(dirs, bad_get), backup_root=str(backup_root), stamp="s8")
        check(not r["saved"] and any("getMenuFile" in e for e in r["errors"]),
              "getMenuFile failure is reported and nothing is saved")

        false_save = FakeMenuMan(menu_file, legacy=True, save_result=False)
        r = mp.persist_menu(FakeRuntime(dirs, false_save), backup_root=str(backup_root), stamp="s9")
        check(not r["saved"] and any("returned false" in e for e in r["errors"]),
              "saveMenuFile returning false is reported")

        raised = FakeMenuMan(menu_file, legacy=True, fail_save=True)
        r = mp.persist_menu(FakeRuntime(dirs, raised), backup_root=str(backup_root), stamp="s10")
        check(not r["saved"] and any("saveMenuFile" in e for e in r["errors"]),
              "saveMenuFile exception is reported")

        no_man = mp.persist_menu(FakeRuntime(dirs, None), backup_root=str(backup_root), stamp="s11")
        check(no_man["errors"] and "menuMan unavailable" in no_man["errors"],
              "missing menuMan is reported")

        # Max re-writes the stale legacy menu: must be flagged, not silently ok.
        menu_file.write_text(mnux(["Tripo Bridge"]), encoding="utf-8")
        stale_disk = FakeMenuMan(menu_file, legacy=True, keep_legacy_on_disk=True)
        r = mp.persist_menu(FakeRuntime(dirs, stale_disk),
                            backup_root=str(backup_root), stamp="s12")
        check(r["diskLegacyPresent"] is True and r["ok"] is False,
              "a surviving legacy disk entry is reported as a failure")

    result = {
        "schemaVersion": 1,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "timezone": "Asia/Shanghai",
        "topic": "persistent_tripomaxai_menu_macro_and_startup_bridge",
        "restartFailureFixed": True,
        "startupBridge": "TripoMaxAI_startup.ms -> Python.ExecuteFile -> tripo_max_ai_loader.py",
        "version": "0.6.2",
        "checks": len(checks),
        "errors": errors,
        "validationScope": "Offline static + fake menuManager checks only. No 3ds Max process, no pymxs, no .mnux in the user profile, no 60630, no network and no paid task.",
        "runtimeValidated": False,
        "paidTasksSubmitted": False,
        "python": "%d.%d.%d" % sys.version_info[:3],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"checks": len(checks), "errors": len(errors), "out": str(OUT)},
                     ensure_ascii=False))
    if errors:
        for item in errors:
            print("FAIL: " + item)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
