"""One-time cleanup of the retired standalone Tripo Bridge plugin.

Run it from 3ds Max via ``uninstall_legacy_bridge.ms`` (MAXScript > Run Script).
Reinstalling TripoMaxAI with ``install.ms`` already retires the old plugin, so
this script is only needed to physically remove the leftover package directory,
startup loader and macro from an existing Max installation.

Everything removed is backed up to
``<userScripts>/TripoMaxAI_data/legacy_bridge_backup/<stamp>/`` first.
"""
import importlib.util
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path


def _load_helper(scripts, project):
    """Prefer the installed package; fall back to the source tree."""
    try:
        import tripo_max_ai.legacy_bridge as helper
        return helper
    except ImportError:
        pass
    for base in (scripts / "tripo_max_ai", project / "src" / "tripo_max_ai"):
        path = base / "legacy_bridge.py"
        if path.is_file():
            spec = importlib.util.spec_from_file_location(
                "_tripo_legacy_bridge", str(path))
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    raise RuntimeError("legacy_bridge.py not found in the installed plugin or source tree")


def uninstall():
    import pymxs
    rt = pymxs.runtime
    scripts = Path(str(rt.getDir(rt.name("userScripts"))))
    startup = Path(str(rt.getDir(rt.name("userStartupScripts"))))
    macros = scripts.parent / "usermacros"
    data = scripts / "TripoMaxAI_data"
    data.mkdir(parents=True, exist_ok=True)
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    project = Path(__file__).resolve().parent
    helper = _load_helper(scripts, project)

    def unregister_runtime():
        old = sys.modules.get(helper.LEGACY_PACKAGE)
        if old is None:
            return False
        try:
            old.unregister()
        except Exception:
            pass
        return helper.wait_port_free(60630)

    def remove_menu():
        # Only the retired name: the merged plugin keeps its "TripoMaxAI" menu.
        try:
            import tripo_max_ai.upstream_bridge.ui.panel as panel
            import tripo_max_ai.upstream_bridge.utils.version_compat as vc
            panel._remove_menu_legacy(vc.runtime(), names=("Tripo Bridge",))
            return True
        except Exception:
            return False

    report = helper.uninstall(scripts, startup, macros, data,
                              unregister_runtime=unregister_runtime,
                              remove_menu=remove_menu)
    report["ranAt"] = datetime.now().isoformat(timespec="seconds")
    (data / "legacy_uninstall_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[TripoMaxAI] legacy bridge uninstall: " + json.dumps(report, ensure_ascii=False))
    return report


try:
    uninstall()
except Exception:
    detail = traceback.format_exc()
    print("[TripoMaxAI] legacy bridge uninstall failed:\n" + detail)
    try:
        from PySide2.QtWidgets import QMessageBox
        import qtmax
        QMessageBox.critical(qtmax.GetQMaxMainWindow(),
                             "TripoMaxAI legacy uninstall failed", detail)
    except ImportError:
        pass
    raise
