"""Self-bootstrapping entry point for the on-disk TripoMaxAI MacroScript.

Why this file exists
--------------------
3ds Max ignores ``.py`` files in startup folders (Autodesk MAXScript docs,
"Creating Startup Scripts": *"Python scripts in these locations are ignored"*).
A ``.mcr`` that does ``python.execute "import tripo_max_ai..."`` therefore
raises ``ModuleNotFoundError: No module named 'tripo_max_ai'`` after a restart,
because nothing seeded ``sys.path`` yet.  The saved macro now calls
``python.ExecuteFile`` on this file instead: it fixes ``sys.path`` from its own
location and, when the startup bridge did not run, registers the plugin on
demand before showing the panel.

Standard-library only at module scope; pymxs is optional and used solely to
show an error dialog.  Never starts a server or a paid task by itself beyond
the normal ``tripo_max_ai.register()`` path.
"""
from __future__ import annotations

import json
import sys
import traceback
from datetime import datetime
from pathlib import Path

def _resolve_scripts():
    """Locate userScripts even when ExecuteFile does not define __file__."""
    try:
        candidate = Path(__file__).resolve().parents[1]
        if (candidate / "tripo_max_ai" / "__init__.py").is_file():
            return candidate
    except Exception:
        pass
    import pymxs
    return Path(str(pymxs.runtime.getDir(pymxs.runtime.name("userScripts"))))


SCRIPTS = _resolve_scripts()
DATA = SCRIPTS / "TripoMaxAI_data"
STATUS_FILE = DATA / "launcher_status.json"


def _status(ok, detail=""):
    """Persist a forensic trace so a restart can be verified without a GUI."""
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        STATUS_FILE.write_text(json.dumps({
            "ok": ok,
            "detail": detail,
            "time": datetime.now().isoformat(timespec="seconds"),
            "python": sys.version,
            "scripts": str(SCRIPTS),
            "sysPathReady": str(SCRIPTS) in sys.path,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def main():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import tripo_max_ai
    from tripo_max_ai import bootstrap
    panel = getattr(bootstrap, "_panel", None)
    if panel is not None and not hasattr(panel, "open_bridge_page"):
        # A panel built by an older build is still alive in this Max session.
        # Rebuild it so the single-dock Import Service page and the
        # login-gated auto-connect watchdog are actually loaded.
        tripo_max_ai.unregister()
    if bootstrap.show_panel():
        _status(True, "existing panel shown")
        return True
    # The startup bridge did not run (or the plugin was unregistered): the
    # menu click is the first interaction of this session, so load it now.
    tripo_max_ai.register(data_root=str(DATA), show=True)
    _status(True, "plugin registered on demand")
    return True


try:
    main()
except Exception:
    detail = traceback.format_exc()
    _status(False, detail)
    print("TripoMaxAI launcher failed:\n" + detail)
    try:
        import pymxs
        pymxs.runtime.messageBox(
            "TripoMaxAI could not open:\n\n" + detail, title="TripoMaxAI")
    except Exception:
        pass
