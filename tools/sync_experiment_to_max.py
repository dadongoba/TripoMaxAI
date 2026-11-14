"""Sync the plugin-login experiment bundle into the live 3ds Max 2024 user-scripts site.

Run with the SYSTEM Python (not Max's Python).  No scene operations, no login,
no network calls, no deletion.  Every pre-existing file is backed up first and
every overwritten byte is verified against the release manifest afterwards.
"""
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
UNPACK_ROOT = ROOT / "releases" / "TripoMaxAI-0.6.2-experiment-install"
PREFIX = "TripoMaxAI/"
PKG_PREFIX = PREFIX + "src/tripo_max_ai/"
ENU = Path(os.environ["LOCALAPPDATA"]) / "Autodesk" / "3dsMax" / "2024 - 64bit" / "ENU"
SCRIPTS = ENU / "scripts"
DST = SCRIPTS / "tripo_max_ai"
DATA = SCRIPTS / "TripoMaxAI_data"
STARTUP = SCRIPTS / "startup"
MACROS = ENU / "usermacros"
MARKER = DST / ".tripo_max_ai_install.json"
INSTALLATION = DATA / "installation.json"
EVIDENCE = ROOT / "verification" / "max-site-sync-0.6.2.json"
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(obj, ensure_ascii=False, indent=2)
    with io.open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    # readback: this environment has produced truncated writes before
    with io.open(p, "r", encoding="utf-8") as f:
        assert json.loads(f.read()) == obj, "readback mismatch: %s" % p


def max_running():
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq 3dsmax.exe"],
                             capture_output=True, text=True, encoding="mbcs",
                             errors="replace", timeout=20).stdout
        return "3dsmax.exe" in (out or "")
    except Exception as exc:
        return "unknown:%s" % exc


def main():
    report = {"schemaVersion": 1, "stamp": STAMP,
              "time": datetime.now().isoformat(timespec="seconds"),
              "bundle": str(ZIP), "site": str(SCRIPTS), "errors": []}
    print("preflight ...")
    assert ZIP.is_file(), "missing bundle: %s" % ZIP
    assert MANIFEST.is_file(), "missing manifest: %s" % MANIFEST
    assert DST.is_dir() and MARKER.is_file(), "site is not a TripoMaxAI install"
    marker_before = json.loads(MARKER.read_text(encoding="utf-8"))
    assert marker_before.get("plugin") == "TripoMaxAI", "ownership marker mismatch"
    running = max_running()
    report["maxProcessRunning"] = running
    if running is True:
        raise RuntimeError("3dsmax.exe is running; refusing to overwrite its modules")
    report["zipSha256"] = sha_file(ZIP)
    report["zipBytes"] = ZIP.stat().st_size

    expected = {}
    with io.open(MANIFEST, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    for item in manifest["files"]:
        expected[PREFIX + item["path"]] = item["sha256"]
    report["manifestFiles"] = len(expected)

    with zipfile.ZipFile(ZIP) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        report["zipFiles"] = len(names)
        missing = [n for n in expected if n not in names]
        mismatched = [n for n in expected if n in names and sha_bytes(z.read(n)) != expected[n]]
        report["manifestMissing"] = missing
        report["manifestMismatched"] = mismatched
        assert not missing and not mismatched, "bundle does not match manifest"
        print("bundle manifest: %d/%d files verified" % (len(expected), len(names)))

        # 1. backup the live site (code, startup bridge, macros, config JSONs)
        backup = SCRIPTS / "TripoMaxAI_backups" / STAMP
        print("backup -> %s" % backup)
        shutil.copytree(DST, backup / "tripo_max_ai",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        config_copies = []
        for src_dir, sub in [(STARTUP, "startup"), (MACROS, "usermacros"), (DATA, "data-config")]:
            if not src_dir.is_dir():
                continue
            for src in sorted(src_dir.iterdir()):
                if not src.is_file():
                    continue
                if sub == "data-config" and src.suffix.lower() != ".json":
                    continue
                dst = backup / sub / src.name
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                config_copies.append(str(src))
        write_json(backup / "backup_manifest.json", {
            "stamp": STAMP, "time": report["time"], "reason": "pre-experiment-bundle-sync",
            "bundleSha256": report["zipSha256"], "package": str(DST),
            "configFiles": config_copies,
            "note": "TripoMaxAI_data artifacts/incoming and older backup folders were NOT copied (size); they are untouched by this sync.",
        })
        report["backupDir"] = str(backup)
        report["backupConfigFiles"] = len(config_copies)

        # 2. unpack the release into a stable, runnable folder (install.ms lives here)
        print("unpack -> %s" % UNPACK_ROOT)
        UNPACK_ROOT.mkdir(parents=True, exist_ok=True)
        z.extractall(UNPACK_ROOT)
        unpacked = UNPACK_ROOT / "TripoMaxAI"
        for rel in ["install.ms", "install.py", "hotfix.ms", "src/tripo_max_ai/__init__.py",
                    "src/tripo_max_ai/login_regions.py", "src/tripo_max_ai/ui/account_page_intl.py"]:
            assert (unpacked / rel).is_file(), "unpack incomplete: %s" % rel
        report["unpackedTo"] = str(unpacked)

        # 3. sync only package files: byte-compare, write changed ones, never delete
        stats = {"new": 0, "changed": 0, "unchanged": 0, "skipped": []}
        changed = []
        for name in names:
            if not name.startswith(PKG_PREFIX):
                continue
            rel = name[len(PKG_PREFIX):]
            target = DST / rel
            payload = z.read(name)
            want = sha_bytes(payload)
            have = sha_file(target) if target.is_file() else None
            if have == want:
                stats["unchanged"] += 1
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with io.open(target, "wb") as f:
                    f.write(payload)
                got = sha_file(target)
                assert got == want, "post-write hash mismatch: %s" % rel
                stats["new" if have is None else "changed"] += 1
                changed.append({"path": rel, "before": have, "after": got})
            except Exception as exc:
                stats["skipped"].append({"path": rel, "error": str(exc)})
        if stats["skipped"]:
            report["errors"].extend(["sync failed: %s" % s["path"] for s in stats["skipped"]])
        report["sync"] = stats
        report["changedFiles"] = changed
        print("sync: new=%d changed=%d unchanged=%d skipped=%d" %
              (stats["new"], stats["changed"], stats["unchanged"], len(stats["skipped"])))

        # 4. post-sync verification against the manifest (authoritative hashes)
        verified, bad = 0, []
        for name in names:
            if not name.startswith(PKG_PREFIX):
                continue
            rel = name[len(PKG_PREFIX):]
            target = DST / rel
            if not target.is_file() or sha_file(target) != expected.get(name):
                bad.append(rel)
            else:
                verified += 1
        if bad:
            report["errors"].extend(["post-sync mismatch: %s" % b for b in bad])
        report["siteFilesVerified"] = verified
        report["siteFilesMismatched"] = bad
        print("post-sync verify: %d ok / %d bad" % (verified, len(bad)))

    # 5. annotate the site records (keep every original key)
    sync_record = {"stamp": STAMP, "time": report["time"],
                   "bundle": str(ZIP), "bundleSha256": report["zipSha256"],
                   "unpackedTo": report["unpackedTo"], "backupDir": report["backupDir"],
                   "branch": "feature/plugin-login", "kind": "plugin-login-experiment",
                   "siteFilesVerified": report["siteFilesVerified"],
                   "note": "Code-only sync from the release bundle; no login, no Bridge start, no data changes."}
    if MARKER.is_file():
        m = json.loads(MARKER.read_text(encoding="utf-8"))
        m["experimentSync"] = sync_record
        write_json(MARKER, m)
    if INSTALLATION.is_file():
        i = json.loads(INSTALLATION.read_text(encoding="utf-8"))
        i["experimentSync"] = sync_record
        write_json(INSTALLATION, i)
    write_json(DATA / "acceptance" / ("sync-%s.json" % STAMP), report)
    write_json(EVIDENCE, report)
    print("evidence: %s" % EVIDENCE)
    print("DONE (errors=%d)" % len(report["errors"]))
    return report


if __name__ == "__main__":
    main()
