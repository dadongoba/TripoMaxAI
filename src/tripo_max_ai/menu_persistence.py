"""Persist the single TripoMaxAI menu, macro and startup bridge for 3ds Max.

Why this module exists
----------------------
3ds Max 2022-2024 keeps the main menu bar in a ``.mnux`` file (legacy menuMan).
``createMenu()`` / ``addItem()`` / ``updateMenuBar()`` only mutate the
*in-memory* bar.  The retired standalone Tripo Bridge had its menu saved into
``MaxStartUI.mnux`` once, so it reappeared on every Max start even when its
loader failed.  Our menu was never saved and its MacroScript was only created
at runtime, so it vanished whenever ``unregister()`` ran or a startup loader
failed -- and it had no on-disk macro to point at either.

Autodesk MAXScript reference, "Interface: menuMan":

    menuMan.getMenuFile()       -> currently loaded and active menu file
    menuMan.saveMenuFile(file)  -> write the current menu bar to disk
    menuMan.loadMenuFile(file)  -> load and apply a menu file

Autodesk MAXScript Python docs, "Creating Startup Scripts": Python files in
Max's startup folders are IGNORED; a MAXScript file there must invoke the
Python loader with ``Python.ExecuteFile()``.  That is why this module also
writes ``TripoMaxAI_startup.ms`` next to ``tripo_max_ai_loader.py``.  Without
it a restart leaves ``sys.path`` unseeded and the saved macro fails with
``ModuleNotFoundError: No module named 'tripo_max_ai'``.  The macro therefore
calls ``tripo_max_ai/launcher.py``, which bootstraps itself.

Everything here is standard-library only and takes ``rt`` (pymxs.runtime) by
injection, so the whole flow is testable offline with a fake menu manager.
Nothing is ever deleted: the active menu file and any differing config file
are copied to a timestamped backup before being overwritten, and an
unresolvable menu file fails closed instead of writing blindly.
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

MENU_NAME = "TripoMaxAI"
LEGACY_MENU_NAMES = ("Tripo Bridge",)
MACRO_CATEGORY = "TripoMaxAI"
MACRO_NAME = "OpenTripoMaxAI"
MACRO_FILENAME = "TripoMaxAI-OpenTripoMaxAI.mcr"
BACKUP_DIR_NAME = "menu_backups"
STARTUP_BRIDGE_FILENAME = "TripoMaxAI_startup.ms"
LAUNCHER_RELPATH = "tripo_max_ai/launcher.py"

# Same action id as menuMan.createActionItem(_MACRO_NAME, _MACRO_CATEGORY),
# i.e. "OpenTripoMaxAI`TripoMaxAI".  A real .mcr file makes that action survive
# a Max restart; macros.new() alone registers it only for the current session.
# The body must NOT import tripo_max_ai directly: sys.path is only seeded by
# the startup bridge or by launcher.py itself.
MACRO_SCRIPT = '''macroScript OpenTripoMaxAI
    category:"TripoMaxAI"
    toolTip:"Open TripoMaxAI Panel"
    buttonText:"TripoMaxAI"
(
    local launcher = (getDir #userScripts) + "/tripo_max_ai/launcher.py"
    if doesFileExist launcher then (
        python.ExecuteFile launcher
    ) else (
        messageBox ("TripoMaxAI launcher is missing:\\n" + launcher) title:"TripoMaxAI"
    )
)
'''

# 3ds Max startup folders execute MAXScript files only.  This .ms is the
# bridge that actually runs the .py loader.  getThisScriptFilename() is used
# first (no hardcoded user name), with a #userScripts fallback.
STARTUP_BRIDGE_SCRIPT = '''/* TripoMaxAI startup bridge.
   3ds Max ignores .py files in startup folders (Autodesk "Creating Startup
   Scripts": "Python scripts in these locations are ignored").  A MAXScript
   file here is required to call Python.ExecuteFile() on the Python loader. */
(
    local loader = ""
    try (
        local selfFile = getThisScriptFilename()
        if selfFile != undefined and selfFile != "" do
            loader = (getFilenamePath selfFile) + "tripo_max_ai_loader.py"
    ) catch ( loader = "" )
    if loader == "" or not doesFileExist loader do
        loader = (getDir #userScripts) + "/startup/tripo_max_ai_loader.py"
    if doesFileExist loader then (
        try (
            python.ExecuteFile loader
        ) catch (
            format "TripoMaxAI startup bridge failed: %\\n" (getCurrentException())
        )
    ) else (
        format "TripoMaxAI startup loader missing: %\\n" loader
    )
)
'''


def _truthy(value):
    """menuMan.findMenu() returns undefined / None when a menu is absent."""
    return value is not None and bool(value)


def _dir(rt, name):
    try:
        return Path(str(rt.getDir(rt.name(name))))
    except Exception:
        return None


def _startup_dir(rt):
    """userStartupScripts, falling back to userScripts/startup."""
    direct = _dir(rt, "userStartupScripts")
    if direct is not None:
        return direct
    scripts = _dir(rt, "userScripts")
    return scripts / "startup" if scripts is not None else None


def resolve_menu_file(rt, active):
    """Best-effort resolution of getMenuFile()'s return value to a real path.

    Some Max builds return an absolute path, others a bare filename that Max
    resolves against its UI directories.  Return None when nothing matches so
    callers can fail closed instead of guessing.
    """
    raw = str(active or "")
    if not raw:
        return None
    direct = Path(raw)
    if direct.is_file():
        return direct
    name = direct.name
    if not name:
        return None
    candidates = []
    for dirname in ("ui", "userUI", "maxroot", "userScripts"):
        base = _dir(rt, dirname)
        if base is None:
            continue
        candidates.append(base / name)
        if dirname == "maxroot":
            candidates.append(base / "en-US" / "UI" / name)
    scripts = _dir(rt, "userScripts")
    if scripts is not None:
        candidates.append(scripts.parent / "en-US" / "UI" / name)
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def _backup(rt, active, backup_root, stamp):
    """Copy the active menu file once. Returns (path, error_note)."""
    resolved = resolve_menu_file(rt, active)
    if resolved is None:
        return None, "active menu file could not be resolved for backup"
    target = Path(backup_root) / stamp / resolved.name
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copy2(resolved, target)
        return target, ""
    except OSError as exc:
        return None, "menu file backup failed: %s" % exc


def _write_idempotent(target, content, backup_root, stamp):
    """Write a config file once; back up a differing file before replacing it."""
    report = {"path": str(target), "written": False, "unchanged": False,
              "backedUp": "", "ok": False, "errors": []}
    try:
        if target.is_file():
            current = target.read_text(encoding="utf-8-sig")
            if current == content:
                report["unchanged"] = True
                report["ok"] = True
                return report
            if backup_root:
                backup = Path(backup_root) / stamp / target.name
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not backup.exists():
                    shutil.copy2(target, backup)
                report["backedUp"] = str(backup)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        report["written"] = target.read_text(encoding="utf-8") == content
    except OSError as exc:
        report["errors"].append("file write: %s" % exc)
    report["ok"] = not report["errors"] and (report["written"] or report["unchanged"])
    return report


def ensure_macro_file(rt, backup_root=None, stamp=None):
    """Write the on-disk .mcr once (idempotent, backs up any differing file)."""
    macros = _dir(rt, "usermacros")
    if macros is None:
        return {"path": "", "written": False, "unchanged": False,
                "backedUp": "", "ok": False,
                "errors": ["usermacros directory could not be resolved"]}
    return _write_idempotent(macros / MACRO_FILENAME, MACRO_SCRIPT,
                             backup_root, stamp or _stamp())


def ensure_startup_bridge(rt, backup_root=None, stamp=None):
    """Write the .ms startup bridge that Max actually executes on launch.

    Without this, ``tripo_max_ai_loader.py`` in the startup folder is ignored
    and a restarted Max has neither sys.path nor a registered plugin.
    """
    startup = _startup_dir(rt)
    if startup is None:
        return {"path": "", "written": False, "unchanged": False,
                "backedUp": "", "ok": False,
                "errors": ["startup directory could not be resolved"]}
    return _write_idempotent(startup / STARTUP_BRIDGE_FILENAME,
                             STARTUP_BRIDGE_SCRIPT,
                             backup_root, stamp or _stamp())


def persist_menu(rt, backup_root=None, stamp=None):
    """Build the single menu in memory AND save it into the active .mnux.

    Fails closed: without a resolvable, backed-up menu file nothing is saved,
    so a bad path can never silently damage the user's UI configuration.
    """
    stamp = stamp or _stamp()
    report = {
        "menu": MENU_NAME,
        "legacyRemoved": [],
        "menuCreated": False,
        "menuPresent": False,
        "legacyPresent": False,
        "activeMenuFile": "",
        "backup": "",
        "saved": False,
        "diskMenuPresent": False,
        "diskLegacyPresent": False,
        "ok": False,
        "errors": [],
    }
    menu_man = getattr(rt, "menuMan", None)
    if menu_man is None:
        report["errors"].append("menuMan unavailable")
        return report

    try:
        for name in LEGACY_MENU_NAMES:
            stale = menu_man.findMenu(name)
            if _truthy(stale):
                menu_man.unRegisterMenu(stale)
                report["legacyRemoved"].append(name)
        existing = menu_man.findMenu(MENU_NAME)
        if _truthy(existing):
            # Already registered in this session.  Re-adding a submenu item to
            # the main bar would duplicate it: unRegisterMenu() only drops the
            # menu definition, not the bar item.  Reuse and just re-save.
            # ``menuReused`` is only present on this path; callers use .get().
            report["menuReused"] = True
        else:
            tripo_menu = menu_man.createMenu(MENU_NAME)
            tripo_menu.addItem(
                menu_man.createActionItem(MACRO_NAME, MACRO_CATEGORY), -1)
            menu_man.getMainMenuBar().addItem(
                menu_man.createSubMenuItem(MENU_NAME, tripo_menu), -1)
            report["menuCreated"] = True
        menu_man.updateMenuBar()
        report["menuPresent"] = _truthy(menu_man.findMenu(MENU_NAME))
        report["legacyPresent"] = any(
            _truthy(menu_man.findMenu(name)) for name in LEGACY_MENU_NAMES)
    except Exception as exc:
        report["errors"].append("menu build: %s" % exc)
        return report

    try:
        active = str(menu_man.getMenuFile() or "")
    except Exception as exc:
        report["errors"].append("getMenuFile: %s" % exc)
        return report
    report["activeMenuFile"] = active
    if not active:
        report["errors"].append("getMenuFile returned no active menu file")
        return report
    if not backup_root:
        report["errors"].append("no backup root supplied; refusing to overwrite menu file")
        return report

    backup, note = _backup(rt, active, backup_root, stamp)
    if backup is None:
        report["errors"].append(note)
        return report
    report["backup"] = str(backup)

    try:
        report["saved"] = bool(menu_man.saveMenuFile(active))
    except Exception as exc:
        report["errors"].append("saveMenuFile: %s" % exc)
        return report
    if not report["saved"]:
        report["errors"].append("saveMenuFile returned false")
        return report

    saved_path = resolve_menu_file(rt, active)
    if saved_path is None:
        report["errors"].append("saved menu file could not be read back")
        return report
    try:
        body = saved_path.read_text(encoding="utf-8-sig", errors="ignore")
        report["diskMenuPresent"] = ('title="%s"' % MENU_NAME) in body
        report["diskLegacyPresent"] = any(
            ('title="%s"' % name) in body for name in LEGACY_MENU_NAMES)
        if not report["diskMenuPresent"]:
            report["errors"].append("TripoMaxAI menu missing from saved .mnux")
        if report["diskLegacyPresent"]:
            report["errors"].append("retired Tripo Bridge menu still present in saved .mnux")
    except OSError as exc:
        report["errors"].append("read back .mnux: %s" % exc)

    report["ok"] = not report["errors"]
    return report


def verify_menu(rt):
    """Read-only post-install check: memory, disk config, macro and bridge."""
    report = {
        "verified": False,
        "menuPresent": False,
        "legacyPresent": False,
        "activeMenuFile": "",
        "diskMenuPresent": False,
        "diskLegacyPresent": False,
        "macroFilePresent": False,
        "startupBridgePresent": False,
        "launcherPresent": False,
        "errors": [],
    }
    menu_man = getattr(rt, "menuMan", None)
    if menu_man is None:
        report["errors"].append("menuMan unavailable")
        return report
    try:
        report["menuPresent"] = _truthy(menu_man.findMenu(MENU_NAME))
        report["legacyPresent"] = any(
            _truthy(menu_man.findMenu(name)) for name in LEGACY_MENU_NAMES)
        report["activeMenuFile"] = str(menu_man.getMenuFile() or "")
    except Exception as exc:
        report["errors"].append("menuMan probe: %s" % exc)

    scripts = _dir(rt, "userScripts")
    macros = _dir(rt, "usermacros")
    startup = _startup_dir(rt)
    if scripts is not None:
        report["launcherPresent"] = (scripts / LAUNCHER_RELPATH).is_file()
    if macros is not None:
        report["macroFilePresent"] = (macros / MACRO_FILENAME).is_file()
    else:
        report["errors"].append("usermacros directory could not be resolved")
    if startup is not None:
        report["startupBridgePresent"] = (startup / STARTUP_BRIDGE_FILENAME).is_file()
    else:
        report["errors"].append("startup directory could not be resolved")

    if report["activeMenuFile"]:
        saved_path = resolve_menu_file(rt, report["activeMenuFile"])
        if saved_path is None:
            report["errors"].append("active menu file could not be read")
        else:
            try:
                body = saved_path.read_text(encoding="utf-8-sig", errors="ignore")
                report["diskMenuPresent"] = ('title="%s"' % MENU_NAME) in body
                report["diskLegacyPresent"] = any(
                    ('title="%s"' % name) in body for name in LEGACY_MENU_NAMES)
            except OSError as exc:
                report["errors"].append("read .mnux: %s" % exc)

    report["verified"] = bool(
        report["menuPresent"] and not report["legacyPresent"]
        and report["diskMenuPresent"] and not report["diskLegacyPresent"]
        and report["macroFilePresent"] and report["startupBridgePresent"]
        and report["launcherPresent"] and not report["errors"])
    return report
