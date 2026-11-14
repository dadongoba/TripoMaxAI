"""Build a local development bundle without upstream installer, user data or credentials."""
import hashlib
import json
import os
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
paths = [root / "launch.py", root / "launch.ms", root / "install.ms", root / "hotfix.ms", root / "install.py", root / "RUNNING.md", root / "docs" / "PROCESSING-WORKFLOWS.md", root / "docs" / "ACCOUNT-SETTINGS.md", root / "docs" / "MODEL-CAPABILITIES.md", root / "docs" / "STUDIO-WORKSPACE.md", root / "docs" / "STUDIO-API-MODES.md", root / "docs" / "STUDIO-FOCUS-DISPLAY.md", root / "docs" / "STUDIO-LAYOUT-RECOVERY.md"]
paths += [root / "requirements-studio-session.txt", root / "docs" / "STUDIO-NATIVE-ASSETS.md", root / "docs" / "STUDIO-WORKBENCH-ENTRIES.md", root / "docs" / "STUDIO-TEXT-WORKFLOW.md", root / "docs" / "STUDIO-CONNECTION-FIX.md", root / "docs" / "PROXY-RUNTIME.md", root / "docs" / "STUDIO-INTL.md", root / "docs" / "STUDIO-PROTOCOL-EVIDENCE-CN.md"]
paths += [root / "verification" / "studio-intl-readonly-0.6.2.json",
          root / "verification" / "studio-landing-paths-0.6.2.json",
          root / "verification" / "bridge-connect-readonly-0.6.2.json",
          root / "verification" / "export-to-max-readonly-0.6.2.json",
          root / "docs" / "STUDIO-BRIDGE-CONNECT.md",
          root / "docs" / "STUDIO-EXPORT-TO-MAX.md",
          root / "docs" / "STUDIO-BACKGROUND-SESSION.md",
          root / "verification" / "background-session-static-0.6.2.json",
          root / "scripts" / "verify_background_session.py"]
paths += [p for p in (root / "src" / "tripo_max_ai").rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".py", ".png", ".svg", ".ms", ".typed", ".pyi", ".c", ".js", ".dat", ".exe"} and not (p.suffix == ".ms" and p.parent.name == "upstream_bridge") and "web" not in p.relative_to(root / "src" / "tripo_max_ai").parts]
# "ui/web/" is an untracked, in-progress work line (Vite/auroraview container).
# Excluding it keeps the login-experiment bundle limited to tracked plugin code
# and prevents untracked frontend assets from being synced into a live Max site.
paths += [root / "uninstall_legacy_bridge.ms", root / "uninstall_legacy_bridge.py",
          root / "docs" / "BRIDGE-MERGE.md",
          root / "docs" / "STUDIO-CHANNEL.md",
          root / "verification" / "bridge-merge-static-0.6.2.json",
          root / "scripts" / "verify_bridge_merge.py",
          root / "verification" / "menu-persistence-static-0.6.2.json",
          root / "scripts" / "verify_menu_persistence.py",
          root / "verification" / "single-panel-autoconnect-static-0.6.2.json",
          root / "scripts" / "verify_single_panel_autoconnect.py",
          root / "docs" / "SINGLE-PANEL-AUTOCONNECT.md",
          root / "docs" / "PLUGIN-LOGIN-DESIGN.md",
          root / "docs" / "STUDIO-SESSION-ADAPTER.md",
          root / "docs" / "DECISIONS.md",
          root / "scripts" / "probe_login_page.py",
          root / "scripts" / "verify_login_relay.py",
          root / "verification" / "login-page-probe-0.6.2.json",
          root / "verification" / "login-relay-static-0.6.2.json",
          root / "docs" / "DUAL-REGION-LOGIN.md",
          root / "scripts" / "probe_login_page_intl.py",
          root / "scripts" / "verify_dual_region_login.py",
          root / "verification" / "login-page-probe-intl-0.6.2.json",
          root / "verification" / "dual-region-login-static-0.6.2.json",
          root / "scripts" / "verify_qt_api_usage.py",
          root / "verification" / "qt-api-usage-static-0.6.2.json",
          root / "verification" / "qt-api-usage-pyside2-0.6.2.json",
          root / "verification" / "qt-api-usage-pyside6-0.6.2.json"]
output = root / "releases"
output.mkdir(exist_ok=True)
bundle = output / os.environ.get("TRIPOMAXAI_BUNDLE", "TripoMaxAI-0.6.2-development.zip")
manifest_path = output / os.environ.get("TRIPOMAXAI_MANIFEST", "manifest.json")
records = []
with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix()
        archive.write(path, "TripoMaxAI/" + relative)
        records.append({"path": relative, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
(manifest_path).write_text(json.dumps({"version": "0.6.2", "stage": "single_plugin_bridge_merged_offline_verified", "files": records, "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest()}, ensure_ascii=False, indent=2), encoding="utf-8")
print(str(bundle))

