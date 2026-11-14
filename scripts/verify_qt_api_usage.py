"""Verify Qt API ownership AND really construct the account pages offscreen.

Why this exists
---------------
A 0.6.2 experiment bundle crashed 3ds Max at startup with::

    AttributeError: module 'PySide2.QtWidgets' has no attribute 'QIntValidator'

Every offline check passed because the UI check was SKIPPED when no QApplication
existed. A text-only assertion cannot see a module-attribute typo. This script
closes that hole in two layers, with no 3ds Max license or GUI session needed:

1. AST scan: every ``QtWidgets.X`` / ``QtGui.X`` / ``QtCore.X`` reference in
   the package is checked against the real Qt binding. Any missing attribute
   is an error. ``QtWidgets.*Validator`` is additionally forbidden outright
   (validators live in QtGui on both Qt5 and Qt6).
2. Widget construction: an offscreen QApplication is created and both account
   pages are instantiated. Input validators are exercised with real strings,
   including an 11-digit phone number (which a 32-bit QIntValidator cannot
   represent) and a 6-digit code.

Read-only with respect to the product: no login, no network, no CDP, no Bridge,
no scene, no settings. Writes only the evidence JSON.
"""
from __future__ import annotations

import ast
import io
import json
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
PKG = SRC / "tripo_max_ai"
EVIDENCE = Path(os.environ.get(
    "TRIPOMAXAI_QT_EVIDENCE",
    str(ROOT / "verification" / "qt-api-usage-static-0.6.2.json")))

def configure_qpa():
    """Choose a platform plugin that this Qt binding actually ships.

    3ds Max 2024's PySide2 has no qoffscreen plugin: forcing offscreen there
    aborts the process (exit 127) before Python can print a traceback. Its
    default plugin works in an interactive session, and no widget is ever
    shown here, so falling back to the default is safe.
    """
    if os.environ.get("QT_QPA_PLATFORM"):
        return os.environ["QT_QPA_PLATFORM"]
    try:
        from PySide6 import QtCore as _core
    except ImportError:
        from PySide2 import QtCore as _core
    folders = []
    try:
        loc = _core.QLibraryInfo.PluginsPath
        loc = getattr(loc, "value", loc)
        folders.append(os.path.join(_core.QLibraryInfo.location(loc), "platforms"))
    except Exception:
        pass
    for base in {os.path.dirname(_core.__file__),
                 os.path.join(sys.prefix, "Lib", "site-packages")}:
        for pkg in ("PySide2", "PySide6"):
            folders.append(os.path.join(base, pkg, "plugins", "platforms"))
    for folder in folders:
        try:
            names = os.listdir(folder)
        except OSError:
            continue
        if any(n.startswith("qoffscreen") for n in names):
            os.environ["QT_QPA_PLATFORM"] = "offscreen"
            return "offscreen"
    return "default"


_QPA_PLATFORM = configure_qpa()

report = {
    "schemaVersion": 1,
    "kind": "qt-api-ownership-and-offscreen-construction",
    "time": datetime.now().isoformat(timespec="seconds"),
    "python": sys.version.split()[0],
    "qpaPlatform": _QPA_PLATFORM,
    "checks": [],
    "errors": [],
}
_ctx = {}


def check(name, condition, detail=""):
    ok = bool(condition)
    report["checks"].append({"name": name, "ok": ok, "detail": detail})
    if not ok:
        report["errors"].append(name + (": " + detail if detail else ""))
    print("[%s] %s" % ("PASS" if ok else "FAIL", name))
    return ok


def load_binding():
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
        flavor = "PySide6"
    except ImportError:
        from PySide2 import QtCore, QtGui, QtWidgets
        flavor = "PySide2"
    _ctx.update(flavor=flavor, QtCore=QtCore, QtGui=QtGui,
                QtWidgets=QtWidgets, Qt=QtCore.Qt)
    return flavor


# Qt5 -> Qt6 moves: still valid under PySide2, absent from PySide6 QtWidgets.
QT5_ONLY_MOVES = {
    "QAction", "QActionGroup", "QDesktopWidget", "QShortcut",
    "QStyleOptionViewItemV4", "QRegExpValidator",
}


def ast_scan():
    """Fail on any Qt attribute that the installed binding does not expose."""
    mods = {"QtWidgets": _ctx["QtWidgets"], "QtGui": _ctx["QtGui"],
            "QtCore": _ctx["QtCore"], "Qt": _ctx["Qt"]}
    files = sorted(p for p in PKG.rglob("*.py") if "__pycache__" not in p.parts)
    refs, missing, forbidden = 0, [], []
    for path in files:
        tree = ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute) or not isinstance(node.value, ast.Name):
                continue
            mod, attr = node.value.id, node.attr
            if mod not in mods:
                continue
            refs += 1
            if mod == "QtWidgets" and attr.endswith("Validator"):
                forbidden.append("%s:%d QtWidgets.%s" % (
                    path.relative_to(ROOT).as_posix(), node.lineno, attr))
            if hasattr(mods[mod], attr):
                continue
            if mod == "QtWidgets" and attr in QT5_ONLY_MOVES:
                continue  # valid on PySide2/Qt5, moved in Qt6
            missing.append("%s:%d %s.%s" % (
                path.relative_to(ROOT).as_posix(), node.lineno, mod, attr))
    report["astScan"] = {"pythonFiles": len(files), "qtAttributeRefs": refs,
                         "missing": missing, "forbiddenValidatorRefs": forbidden}
    check("AST scan covers the whole package", len(files) > 20, "%d files" % len(files))
    check("no Qt attribute is missing from the binding", not missing, ", ".join(missing))
    check("no validator is referenced through QtWidgets", not forbidden,
          ", ".join(forbidden))


def _validator_state(validator, text):
    """0=Invalid 1=Intermediate 2=Acceptable, stable across Qt5/Qt6."""
    state, _out, _pos = validator.validate(text, 0)
    # PySide6 returns a QValidator.State enum (no int()); PySide2 returns int.
    return int(getattr(state, "value", state))


def construct_pages():
    QtCore, QtGui, QtWidgets = _ctx["QtCore"], _ctx["QtGui"], _ctx["QtWidgets"]
    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication([])
    report["qApplication"] = type(app).__name__
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))

    from tripo_max_ai.ui.account_page import AccountPage
    from tripo_max_ai.ui.account_page_intl import AccountPageIntl

    noop = lambda *a, **k: None
    page = AccountPage(noop, noop, noop)
    intl = page.intl_page
    report["widgetConstruction"] = "ok"

    # Both pages must actually construct (this is what used to crash Max).
    check("AccountPage constructs without AttributeError", page is not None)
    check("AccountPageIntl constructs without AttributeError", intl is not None)

    for label, widget, good, bad in (
        ("CN phone", page.phone, "13800138000", "1380013800a"),
        ("CN code", page.code, "123456", "12a456"),
        ("OV code", intl.code, "654321", "65a321"),
    ):
        v = widget.validator()
        ok = isinstance(v, QtGui.QValidator) and \
            _validator_state(v, good) == 2 and _validator_state(v, bad) == 0
        check("%s validator accepts digits, rejects letters" % label, ok,
              "type=%s" % type(v).__name__ if v is not None else "None")

    # The 11-digit phone is the regression QIntValidator could not express.
    v = page.phone.validator()
    check("CN phone accepts a full 11-digit number",
          v is not None and _validator_state(v, "13800138000") == 2)
    check("CN phone rejects a 12th digit",
          v is not None and _validator_state(v, "138001380000") == 0)

    check("OV password field masks input",
          intl.password.echoMode() == QtWidgets.QLineEdit.Password)

    page.set_region("ov")
    ov_index = page._stack.currentIndex()
    page.set_region("cn")
    check("region switch works in a real Qt event loop",
          ov_index == 1 and page._stack.currentIndex() == 0 and page.region == "cn")

    page.dispose()
    intl.dispose()
    page.deleteLater()


def main():
    flavor = load_binding()
    report["binding"] = flavor
    report["qtVersion"] = _ctx["QtCore"].qVersion()
    try:
        ast_scan()
    except Exception:
        report["errors"].append("ast_scan: " + traceback.format_exc())
    try:
        construct_pages()
    except Exception:
        report["errors"].append("construct_pages: " + traceback.format_exc())
    report["summary"] = {
        "total": len(report["checks"]),
        "passed": sum(1 for c in report["checks"] if c["ok"]),
        "failed": sum(1 for c in report["checks"] if not c["ok"]),
    }
    report["result"] = "pass" if not report["errors"] and \
        report["summary"]["failed"] == 0 else "fail"
    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    with io.open(EVIDENCE, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    with io.open(EVIDENCE, "r", encoding="utf-8") as f:
        assert json.loads(f.read()) == report, "evidence readback mismatch"
    print("EVIDENCE %s" % EVIDENCE)
    print("QT_API_USAGE %s %s" % (report["result"], json.dumps(report["summary"])))
    return 0 if report["result"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
