"""Hot-fix the QtWidgets.QIntValidator startup crash (0.6.2 login experiment).

The experiment bundle crashed 3ds Max at startup with::

    AttributeError: module 'PySide2.QtWidgets' has no attribute 'QIntValidator'

This is a FILE-LEVEL repair only. It never starts, injects into, restarts or
operates a 3ds Max process, never logs in, never starts Bridge/proxy/CDP.
Because a running Max has already imported the old modules, the new files only
take effect after the user restarts Max (or re-runs install.ms / hotfix.ms).

Steps: verify the rebuilt bundle -> re-unpack the install folder -> back up the
two live .py files -> overwrite them -> verify every byte against the manifest
-> write verification/hotfix-qt-validators-0.6.2.json.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(r"E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI")
ZIP = ROOT / "releases" / "TripoMaxAI-0.6.2-plugin-login-experiment.zip"
MANIFEST = ROOT / "releases" / "manifest-plugin-login.json"
UNPACK = ROOT / "releases" / "TripoMaxAI-0.6.2-experiment-install"
ENU = Path(os.environ["LOCALAPPDATA"]) / "Autodesk" / "3dsMax" / "2024 - 64bit" / "ENU"
SITE = ENU / "scripts" / "tripo_max_ai"
DATA = ENU / "scripts" / "TripoMaxAI_data"
EVIDENCE = ROOT / "verification" / "hotfix-qt-validators-0.6.2.json"
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S-%f")

TARGETS = [
    "src/tripo_max_ai/ui/account_page.py",
    "src/tripo_max_ai/ui/account_page_intl.py",
]
PREFIX = "TripoMaxAI/"
BAD = b"QtWidgets.QIntValidator"


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def max_processes():
    """Observation only: never touch the process."""
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq 3dsmax.exe"],
                             capture_output=True, text=True, encoding="mbcs",
                             errors="replace", timeout=20).stdout or ""
        return [ln.split()[1] for ln in out.splitlines()
                if ln.lower().startswith("3dsmax.exe")]
    except Exception as exc:
        return ["unknown:%s" % exc]


def main():
    report = {
        "schemaVersion": 1,
        "kind": "qt-validator-startup-crash-hotfix",
        "time": datetime.now().isoformat(timespec="seconds"),
        "stamp": STAMP,
        "bundle": str(ZIP),
        "maxProcessPids": max_processes(),
        "maxProcessTouched": False,
        "requiresUserRestart": True,
        "targets": TARGETS,
        "errors": [],
    }
    assert ZIP.is_file() and MANIFEST.is_file(), "release bundle or manifest missing"
    with io.open(MANIFEST, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    expected = {PREFIX + it["path"]: it["sha256"] for it in manifest["files"]}
    report["manifestFiles"] = len(expected)
    report["bundleSha256"] = sha_file(ZIP)
    report["bundleBytes"] = ZIP.stat().st_size

    with zipfile.ZipFile(ZIP) as z:
        names = z.namelist()
        assert z.testzip() is None, "corrupt bundle"
        mismatched = [n for n in expected
                      if n in names and sha_bytes(z.read(n)) != expected[n]]
        assert not mismatched and all(n in names for n in expected), \
            "bundle does not match manifest: %r" % mismatched[:5]
        report["bundleVerified"] = True

        payloads = {}
        for rel in TARGETS:
            name = PREFIX + rel
            data = z.read(name)
            assert BAD not in data, "%s still contains the crashing reference" % rel
            assert b"QtGui.QRegularExpressionValidator" in data, "%s missing fix" % rel
            payloads[rel] = data

        # 1. refresh the unpacked install folder so install.ms installs the fix.
        UNPACK.mkdir(parents=True, exist_ok=True)
        z.extractall(UNPACK)
        unpacked = []
        for rel in TARGETS:
            p = UNPACK / "TripoMaxAI" / rel
            assert p.is_file() and sha_file(p) == sha_bytes(payloads[rel]), \
                "unpack mismatch: %s" % rel
            assert BAD not in p.read_bytes(), "unpacked file still bad: %s" % rel
            unpacked.append({"path": str(p), "sha256": sha_file(p)})
        report["unpacked"] = unpacked
        report["installMsSafeToRun"] = True

    # 2. back up the two live files, then overwrite (never delete anything).
    backup = DATA / "hotfix_backups" / STAMP
    backup.mkdir(parents=True, exist_ok=True)
    backed = []
    changed = []
    for rel in TARGETS:
        target = SITE / rel.replace("src/tripo_max_ai/", "").replace("/", os.sep)
        assert target.is_file(), "live file missing: %s" % target
        before = sha_file(target)
        dst = backup / Path(rel).name
        shutil.copy2(target, dst)
        assert sha_file(dst) == before, "backup mismatch: %s" % rel
        backed.append({"path": str(target), "sha256Before": before,
                       "backup": str(dst)})
        want = sha_bytes(payloads[rel])
        if before == want:
            changed.append({"path": str(target), "action": "already-fixed"})
            continue
        with io.open(target, "wb") as f:
            f.write(payloads[rel])
        after = sha_file(target)
        assert after == want, "post-write hash mismatch: %s" % rel
        assert BAD not in target.read_bytes(), "live file still bad: %s" % rel
        changed.append({"path": str(target), "action": "overwritten",
                        "sha256Before": before, "sha256After": after})
    report["backupDir"] = str(backup)
    report["backedUp"] = backed
    report["changed"] = changed
    report["result"] = "pass" if not report["errors"] else "fail"

    EVIDENCE.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    with io.open(EVIDENCE, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    with io.open(EVIDENCE, "r", encoding="utf-8") as f:
        assert json.loads(f.read()) == report, "evidence readback mismatch"
    print(json.dumps({k: report[k] for k in
                      ("result", "bundleBytes", "manifestFiles",
                       "installMsSafeToRun", "maxProcessPids", "changed")},
                     ensure_ascii=False, indent=2))
    print("EVIDENCE " + str(EVIDENCE))
    return 0 if report["result"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
