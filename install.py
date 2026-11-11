"""Install the independent plugin from Max's main thread. No scene operations."""
import importlib
import json
import shutil
import sys
import traceback
from datetime import datetime
from pathlib import Path


def install():
    if sys.version_info < (3, 10):
        raise RuntimeError("TripoMaxAI requires 3ds Max 2024 / Python 3.10 or newer.")
    import pymxs
    rt = pymxs.runtime
    if int(rt.maxVersion()[0]) < 26000:
        raise RuntimeError("TripoMaxAI requires 3ds Max 2024 or newer.")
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
    shutil.copytree(source, destination, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    record = {"plugin": "TripoMaxAI", "version": "0.6.1", "installedAt": stamp,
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
    plugin.register(data_root=str(data), show=True)
    loader.write_text('''# TripoMaxAI startup loader
import sys
from pathlib import Path
import pymxs
_scripts = Path(str(pymxs.runtime.getDir(pymxs.runtime.name("userScripts"))))
if str(_scripts) not in sys.path:
    sys.path.insert(0, str(_scripts))
try:
    import tripo_max_ai
    tripo_max_ai.register(data_root=str(_scripts / "TripoMaxAI_data"), show=True)
except Exception:
    import traceback
    print("TripoMaxAI could not load:\\n" + traceback.format_exc())
''', encoding="utf-8")
    record["status"] = "installed_and_loaded"
    (data / "installation.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    print("TripoMaxAI installed and loaded: " + str(destination))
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
