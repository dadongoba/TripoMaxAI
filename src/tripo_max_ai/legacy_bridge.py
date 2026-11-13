"""Retire the standalone Tripo Bridge installation so TripoMaxAI is the only plugin.

The upstream Bridge used to ship as a second 3ds Max plugin: its own package
directory, startup loader, macro, menu and a WebSocket server on port 60630.
TripoMaxAI already vendors the identical code under ``upstream_bridge`` and now
owns that server itself.  Running two copies would fight over the port and show
two menus / two docks.

This module is deliberately dependency-free (standard library only) so it can
be loaded by ``install.py`` before the plugin package is imported, and unit
tested offline.  It never deletes anything: every file it changes is first
copied into a timestamped backup folder and then replaced by an inert stub.
That is both rollback-friendly and safe on Windows where the original loader
may still be held open by the running 3ds Max process.

Runtime work (unregistering the old module in-process, removing its menu) is
injected as callbacks by the caller, because those need pymxs / PySide.
"""
from __future__ import annotations

import shutil
import socket
import sys
import time
from datetime import datetime
from pathlib import Path

LEGACY_PACKAGE = "Tripo3d_3dsMax_Bridge"
LEGACY_LOADER = "tripo_bridge_loader.py"
LEGACY_MACRO = "Tripo Bridge-OpenBridge.mcr"
LEGACY_BACKUP_DIR = "legacy_bridge_backup"

# Written into every stub.  ``already_stubbed`` looks for this marker so
# repeated installs are idempotent and never back up a stub as if it were the
# original legacy file.
STUB_MARKER = "TripoMaxAI merged bridge"

LOADER_STUB = '''# TripoMaxAI merged bridge: standalone Tripo Bridge startup disabled.
# The import service now ships inside the TripoMaxAI plugin (tripo_max_ai.upstream_bridge)
# and is started by tripo_max_ai.register().  This file is intentionally inert.
# The original loader was copied to TripoMaxAI_data/legacy_bridge_backup/<stamp>/.
'''

MACRO_STUB = '''/* TripoMaxAI merged bridge: standalone Tripo Bridge macro disabled.
   The import service is now part of the TripoMaxAI plugin.
   The original macro was copied to TripoMaxAI_data/legacy_bridge_backup/<stamp>/. */
macroScript OpenBridge category:"Tripo Bridge" toolTip:"Merged into TripoMaxAI" buttonText:"Tripo Bridge"
(
    format "Tripo Bridge is now part of TripoMaxAI.\\n"
)
'''


def is_stub(text):
    """True when *text* is one of our own deactivation stubs."""
    return STUB_MARKER in text


def inspect(scripts_dir, startup_dir, macros_dir):
    """Pure, read-only description of the legacy installation. Offline testable."""
    scripts_dir = Path(scripts_dir)
    startup_dir = Path(startup_dir)
    macros_dir = Path(macros_dir)
    loader = startup_dir / LEGACY_LOADER
    macro = macros_dir / LEGACY_MACRO
    package = scripts_dir / LEGACY_PACKAGE
    return {
        "packageDir": str(package),
        "packagePresent": (package / "__init__.py").is_file(),
        "loaderPath": str(loader),
        "loaderPresent": loader.is_file(),
        "loaderActive": loader.is_file() and not is_stub(_read_text(loader)),
        "macroPath": str(macro),
        "macroPresent": macro.is_file(),
        "macroActive": macro.is_file() and not is_stub(_read_text(macro)),
        "legacyModuleLoaded": any(
            name == LEGACY_PACKAGE or name.startswith(LEGACY_PACKAGE + ".")
            for name in sys.modules
        ),
    }


def _read_text(path):
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return ""


def _port_listening(port, timeout=0.15):
    """Read-only probe: is anything still accepting connections on *port*?"""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_port_free(port, timeout=3.0):
    """Bounded wait for the retired server to release the port (no bind)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _port_listening(port):
            return True
        time.sleep(0.1)
    return not _port_listening(port)


def quiesce_legacy_runtime(port=60630):
    """At plugin startup: if the retired package is loaded, stop its server.

    Purely in-process, no file writes.  Protects the merged plugin from a
    stale legacy loader that was restored after our install-time deactivation.
    """
    old = sys.modules.get(LEGACY_PACKAGE)
    if old is None:
        return False
    try:
        old.unregister()
    except Exception:
        pass
    try:
        wait_port_free(port)
    except Exception:
        pass
    return True


def _default_writer(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    # Read back immediately: this environment has shown delayed/partial writes.
    return path.read_text(encoding="utf-8") == text


def _backup(source, backup_dir, writer, report):
    """Copy the original bytes once, before overwriting. Never move/delete."""
    if not source.is_file():
        return False
    target = Path(backup_dir) / source.name
    if target.exists():
        report["backups"].append(str(target))
        return True
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(source, target)
    except OSError as exc:
        report["errors"].append("backup %s: %s" % (source.name, exc))
        return False
    report["backups"].append(str(target))
    return True


def deactivate(scripts_dir, startup_dir, macros_dir, data_root,
               unregister_runtime=None, remove_menu=None, writer=None,
               stamp=None, port=60630):
    """Retire the standalone plugin. Returns a JSON-serialisable report.

    ``unregister_runtime`` / ``remove_menu`` are optional callables supplied by
    ``install.py``; passing ``None`` keeps this function fully offline-testable.
    """
    writer = writer or _default_writer
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = Path(data_root) / LEGACY_BACKUP_DIR / stamp
    report = {
        "merged": True,
        "stamp": stamp,
        "port": port,
        "package": LEGACY_PACKAGE,
        "loader": LEGACY_LOADER,
        "macro": LEGACY_MACRO,
        "backups": [],
        "changed": [],
        "skipped": [],
        "errors": [],
        "runtimeUnregistered": False,
        "menuRemoved": False,
        "modulesEvicted": 0,
    }
    state = inspect(scripts_dir, startup_dir, macros_dir)

    # 1. Stop the old server *before* anything else.  It owns 60630 and the
    #    vendored server cannot bind while it is alive.
    if unregister_runtime is not None:
        try:
            report["runtimeUnregistered"] = bool(unregister_runtime())
        except Exception as exc:
            report["errors"].append("unregister runtime: %s" % exc)
        # The retired server stops asynchronously.  Wait (bounded) so the
        # bundled server started by register() can bind 60630 immediately.
        try:
            report["portReleased"] = bool(wait_port_free(port))
        except Exception as exc:
            report["portReleased"] = False
            report["errors"].append("wait port free: %s" % exc)
    if remove_menu is not None:
        try:
            report["menuRemoved"] = bool(remove_menu())
        except Exception as exc:
            report["errors"].append("remove legacy menu: %s" % exc)

    # 2. Evict cached legacy modules so no later import resurrects the copy.
    for name in [n for n in sys.modules
                 if n == LEGACY_PACKAGE or n.startswith(LEGACY_PACKAGE + ".")]:
        sys.modules.pop(name, None)
        report["modulesEvicted"] += 1

    # 3. Replace the two autostart files with inert stubs (backup first).
    for key, path_attr, stub in (
        ("loader", "loaderPath", LOADER_STUB),
        ("macro", "macroPath", MACRO_STUB),
    ):
        present = state[{"loader": "loaderPresent", "macro": "macroPresent"}[key]]
        active = state[{"loader": "loaderActive", "macro": "macroActive"}[key]]
        source = Path(state[path_attr])
        if not present:
            report["skipped"].append(key + "_absent")
            continue
        if not active:
            report["skipped"].append(key + "_already_stubbed")
            continue
        if not _backup(source, backup_dir, writer, report):
            continue
        try:
            if writer(source, stub):
                report["changed"].append(key)
            else:
                report["errors"].append(key + " stub read-back mismatch")
        except Exception as exc:
            report["errors"].append(key + " stub write: %s" % exc)

    report["backupDir"] = str(backup_dir)
    report["packageKeptForRollback"] = state["packagePresent"]
    report["ok"] = not report["errors"]
    return report


# ---------------------------------------------------------------------------
# Full uninstall (used by uninstall_legacy_bridge.py inside 3ds Max)
# ---------------------------------------------------------------------------

def plan_uninstall(scripts_dir, startup_dir, macros_dir, data_root=None):
    """Pure, read-only plan of a full legacy uninstall. Offline testable."""
    state = inspect(scripts_dir, startup_dir, macros_dir)
    package = Path(state["packageDir"])
    package_files = (
        sorted(p.relative_to(package).as_posix() for p in package.rglob("*")
               if p.is_file())
        if package.is_dir() else []
    )
    return {
        "packageDir": str(package),
        "packagePresent": package.is_dir(),
        "packageFileCount": len(package_files),
        "packageFiles": package_files,
        "loaderPath": state["loaderPath"],
        "loaderPresent": state["loaderPresent"],
        "macroPath": state["macroPath"],
        "macroPresent": state["macroPresent"],
        "legacyModuleLoaded": state["legacyModuleLoaded"],
        "backupDir": str(Path(data_root) / LEGACY_BACKUP_DIR) if data_root else None,
        "port": 60630,
    }


def _default_remover(path):
    """Real removal. Only ever runs inside the 3ds Max Python interpreter."""
    p = Path(path)
    if p.is_dir():
        shutil.rmtree(p)
    elif p.is_file():
        p.unlink()
    return not p.exists()


def uninstall(scripts_dir, startup_dir, macros_dir, data_root,
              unregister_runtime=None, remove_menu=None, remover=None,
              stamp=None, port=60630, remove_package=True):
    """Fully retire the standalone plugin: stop it, back up, then remove.

    Ordering matters: the old server owns 60630, so it is stopped first.
    Every path that is about to disappear is copied into
    ``TripoMaxAI_data/legacy_bridge_backup/<stamp>/`` first; a failed backup
    aborts removal of that path.  ``remover`` is injectable so the whole
    function can be unit tested without touching a real filesystem.
    """
    remover = remover or _default_remover
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = Path(data_root) / LEGACY_BACKUP_DIR / stamp
    report = {
        "uninstalled": False,
        "stamp": stamp,
        "package": LEGACY_PACKAGE,
        "port": port,
        "backupDir": str(backup_dir),
        "backups": [],
        "removed": [],
        "skipped": [],
        "errors": [],
        "runtimeUnregistered": False,
        "menuRemoved": False,
        "portReleased": None,
        "modulesEvicted": 0,
    }
    state = inspect(scripts_dir, startup_dir, macros_dir)

    # 1. Stop the old runtime and its menu *before* removing its files.
    if unregister_runtime is not None:
        try:
            report["runtimeUnregistered"] = bool(unregister_runtime())
        except Exception as exc:
            report["errors"].append("unregister runtime: %s" % exc)
    try:
        report["portReleased"] = bool(wait_port_free(port))
    except Exception as exc:
        report["errors"].append("wait port free: %s" % exc)
    if remove_menu is not None:
        try:
            report["menuRemoved"] = bool(remove_menu())
        except Exception as exc:
            report["errors"].append("remove legacy menu: %s" % exc)

    # 2. Evict cached legacy modules so nothing resurrects the removed copy.
    for name in [n for n in sys.modules
                 if n == LEGACY_PACKAGE or n.startswith(LEGACY_PACKAGE + ".")]:
        sys.modules.pop(name, None)
        report["modulesEvicted"] += 1

    # 3. Back up first, and only queue paths whose backup succeeded.
    targets = []
    for key, path_str in (("loader", state["loaderPath"]),
                          ("macro", state["macroPath"])):
        source = Path(path_str)
        if not source.is_file():
            report["skipped"].append(key + "_absent")
            continue
        if is_stub(_read_text(source)):
            # Our own inert stub from a previous deactivate(): no original
            # content left to preserve, but still remove the dead file.
            report["skipped"].append(key + "_already_stubbed")
            targets.append((key, source))
            continue
        target = backup_dir / source.name
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copy2(source, target)
            report["backups"].append(str(target))
            targets.append((key, source))
        except OSError as exc:
            report["errors"].append("backup %s: %s" % (key, exc))

    package = Path(state["packageDir"])
    if remove_package and package.is_dir():
        target = backup_dir / LEGACY_PACKAGE
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                shutil.copytree(package, target,
                                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            report["backups"].append(str(target))
            targets.append(("package", package))
        except OSError as exc:
            report["errors"].append("backup package: %s" % exc)
    elif not package.is_dir():
        report["skipped"].append("package_absent")

    # 4. Remove only backed-up paths.
    for key, source in targets:
        try:
            if remover(source):
                report["removed"].append(key)
            else:
                report["errors"].append(key + " still present after removal")
        except Exception as exc:
            report["errors"].append("remove %s: %s" % (key, exc))

    report["ok"] = not report["errors"]
    report["uninstalled"] = bool(report["ok"] and "package" in report["removed"])
    return report


def legacy_unregistered_in_process():
    """Default runtime callback: unregister the standalone package if loaded."""
    try:
        import importlib
        old = importlib.import_module(LEGACY_PACKAGE)
        old.unregister()
        return True
    except ImportError:
        return False
    except Exception:
        return False
