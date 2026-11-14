"""Install the single merged plugin from Max's main thread. No scene operations."""
import importlib
import importlib.util
import json
import shutil
import sys
import traceback
from datetime import datetime
from pathlib import Path

# 3ds Max ignores .py in startup folders; TripoMaxAI_startup.ms (a MAXScript
# file in the same folder) is what actually calls Python.ExecuteFile on this.
# The loader records startup_status.json so a restart can be verified offline.
STARTUP_LOADER_SCRIPT = '''# TripoMaxAI startup loader (invoked by TripoMaxAI_startup.ms)
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path


def _status(ok, detail=""):
    try:
        import pymxs
        _scripts = Path(str(pymxs.runtime.getDir(pymxs.runtime.name("userScripts"))))
        _data = _scripts / "TripoMaxAI_data"
        _data.mkdir(parents=True, exist_ok=True)
        (_data / "startup_status.json").write_text(json.dumps({
            "ok": ok,
            "detail": detail,
            "time": datetime.now().isoformat(timespec="seconds"),
            "python": sys.version,
            "scripts": str(_scripts),
            "sysPathReady": str(_scripts) in sys.path,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


try:
    import pymxs
    _scripts = Path(str(pymxs.runtime.getDir(pymxs.runtime.name("userScripts"))))
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))
    import tripo_max_ai
    tripo_max_ai.register(data_root=str(_scripts / "TripoMaxAI_data"), show=True)
    _status(True, "registered from startup bridge")
except Exception:
    _detail = traceback.format_exc()
    print("TripoMaxAI could not load:\\n" + _detail)
    _status(False, _detail)
'''


def _load_legacy_helper(project):
    """Load the dependency-free retire helper straight from the source tree."""
    path = project / "src" / "tripo_max_ai" / "legacy_bridge.py"
    spec = importlib.util.spec_from_file_location("_tripo_legacy_bridge", str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _retire_standalone_bridge(project, scripts, startup, data):
    """Stop, back up and disable the old standalone Tripo Bridge plugin.

    Called BEFORE plugin.register(): both copies own TCP 60630, so the old
    server must release it first.  Nothing is deleted here; originals are
    copied to TripoMaxAI_data/legacy_bridge_backup/<stamp>/ and the two
    autostart files are replaced by inert, idempotent stubs.
    """
    try:
        helper = _load_legacy_helper(project)
        macros = scripts.parent / "usermacros"

        def unregister_runtime():
            # Only touch the module if it is already live.  Importing it here
            # would resurrect the very plugin we are retiring.
            old = sys.modules.get(helper.LEGACY_PACKAGE)
            if old is None:
                return False
            try:
                old.unregister()
            except Exception:
                pass
            return helper.wait_port_free(60630)

        def remove_menu():
            # Prefer the freshly copied bundled panel: it removes both the
            # retired "Tripo Bridge" menu and the stale "TripoMaxAI" menu,
            # which plugin.register() recreates a moment later.
            for name in ("tripo_max_ai.upstream_bridge.ui.panel",
                         helper.LEGACY_PACKAGE + ".ui.panel"):
                try:
                    importlib.import_module(name)._remove_menu()
                    return True
                except Exception:
                    continue
            return False

        report = helper.deactivate(scripts, startup, macros, data,
                                   unregister_runtime=unregister_runtime,
                                   remove_menu=remove_menu)
    except Exception as exc:
        report = {"merged": False, "ok": False, "errors": [str(exc)]}
    try:
        (data / "bridge_merge.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass
    print("TripoMaxAI bridge merge: " + json.dumps(report, ensure_ascii=False))
    return report


def _verify_menu_record(rt):
    """Read-only post-install evidence for the persisted menu and macro."""
    try:
        from tripo_max_ai import menu_persistence
        result = menu_persistence.verify_menu(rt)
        result["source"] = "menu_persistence.verify_menu"
        return result
    except Exception as exc:
        return {"verified": False, "errors": [str(exc)],
                "source": "menu_persistence.verify_menu"}


def install():
    if sys.version_info < (3, 10):
        raise RuntimeError("TripoMaxAI requires 3ds Max 2024 / Python 3.10 or newer.")
    import pymxs
    rt = pymxs.runtime
    build = int(rt.maxVersion()[0])
    if build < 26000:
        raise RuntimeError("TripoMaxAI requires 3ds Max 2024 or newer.")
    if build >= 27000:
        # 2025+ 的 menuMan 是静默 stub：菜单不出现也不报错，插件等于没有入口。
        # 与其让用户以为装好了，不如在这里直说。
        raise RuntimeError(
            "TripoMaxAI 目前只支持 3ds Max 2024：build %d 需要 CUI 菜单后端（尚未实现）。"
            "请改用 3ds Max 2024。" % build
        )
    project = Path(__file__).resolve().parent
    source = project / "src" / "tripo_max_ai"
    if not (source / "__init__.py").is_file():
        raise RuntimeError("Missing src/tripo_max_ai. Extract the complete plugin folder first.")
    scripts = Path(str(rt.getDir(rt.name("userScripts"))))
    startup = Path(str(rt.getDir(rt.name("userStartupScripts"))))
    destination = scripts / "tripo_max_ai"
    marker = destination / ".tripo_max_ai_install.json"
    loader = startup / "tripo_max_ai_loader.py"
    data = scripts / "TripoMaxAI_data"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    if destination.exists() and not marker.is_file():
        raise RuntimeError("Destination already exists without a TripoMaxAI ownership marker: " + str(destination))
    if loader.exists() and "# TripoMaxAI startup loader" not in loader.read_text(encoding="utf-8-sig"):
        raise RuntimeError("Startup filename is occupied by an unrelated script: " + str(loader))
    existing = sys.modules.get("tripo_max_ai")
    if existing is not None:
        existing.unregister()
    if destination.exists():
        backup = scripts / "TripoMaxAI_backups" / stamp
        shutil.copytree(destination, backup / "tripo_max_ai")
        if loader.exists():
            shutil.copy2(loader, backup / loader.name)
    scripts.mkdir(parents=True, exist_ok=True)
    startup.mkdir(parents=True, exist_ok=True)
    data.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    record = {"plugin": "TripoMaxAI", "version": "0.6.2", "installedAt": stamp,
              "source": str(project), "package": str(destination),
              "startup": str(loader), "data": str(data)}
    marker.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    for name in list(sys.modules):
        if name == "tripo_max_ai" or name.startswith("tripo_max_ai."):
            sys.modules.pop(name, None)
    if str(scripts) in sys.path:
        sys.path.remove(str(scripts))
    sys.path.insert(0, str(scripts))
    importlib.invalidate_caches()
    plugin = importlib.import_module("tripo_max_ai")
    from tripo_max_ai import menu_persistence
    # A MAXScript startup bridge is mandatory: Max ignores .py in startup
    # folders, so without it a restart never seeds sys.path and the saved
    # menu macro fails with ModuleNotFoundError.
    bridge = menu_persistence.ensure_startup_bridge(
        rt, backup_root=str(data / menu_persistence.BACKUP_DIR_NAME), stamp=stamp)
    # Retire the standalone Tripo Bridge BEFORE starting the bundled
    # service: both use port 60630.  Backups live in TripoMaxAI_data.
    migration = _retire_standalone_bridge(project, scripts, startup, data)
    plugin.register(data_root=str(data), show=True)
    loader.write_text(STARTUP_LOADER_SCRIPT, encoding="utf-8")
    record["status"] = "installed_and_loaded"
    record["bridgeMerge"] = migration
    record["startupBridge"] = {
        "file": bridge.get("path"),
        "ok": bridge.get("ok"),
        "written": bridge.get("written"),
        "unchanged": bridge.get("unchanged"),
        "backedUp": bridge.get("backedUp"),
        "errors": bridge.get("errors"),
        "note": "3ds Max ignores .py in startup folders; this .ms calls Python.ExecuteFile on tripo_max_ai_loader.py",
        "loader": str(loader),
    }
    record["menu"] = _verify_menu_record(rt)
    (data / "installation.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print("TripoMaxAI installed and loaded: " + str(destination))
    print("TripoMaxAI startup bridge: " + json.dumps(record["startupBridge"], ensure_ascii=False))
    print("TripoMaxAI menu verification: " + json.dumps(record["menu"], ensure_ascii=False))
    return record


try:
    install()
except Exception:
    detail = traceback.format_exc()
    print(detail)
    try:
        from PySide2.QtWidgets import QMessageBox
        import qtmax
        QMessageBox.critical(qtmax.GetQMaxMainWindow(), "TripoMaxAI installation failed", detail)
    except ImportError:
        pass
    raise
