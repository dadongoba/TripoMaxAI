"""Build a local development bundle without upstream installer, user data or credentials."""
import hashlib
import json
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
paths = [root / "launch.py", root / "launch.ms", root / "install.ms", root / "install.py", root / "RUNNING.md", root / "docs" / "PROCESSING-WORKFLOWS.md", root / "docs" / "ACCOUNT-SETTINGS.md", root / "docs" / "MODEL-CAPABILITIES.md", root / "docs" / "STUDIO-WORKSPACE.md", root / "docs" / "STUDIO-API-MODES.md", root / "docs" / "STUDIO-FOCUS-DISPLAY.md", root / "docs" / "STUDIO-LAYOUT-RECOVERY.md"]
paths += [root / "requirements-studio-session.txt", root / "docs" / "STUDIO-NATIVE-ASSETS.md", root / "docs" / "STUDIO-WORKBENCH-ENTRIES.md", root / "docs" / "STUDIO-TEXT-WORKFLOW.md", root / "docs" / "STUDIO-CONNECTION-FIX.md"]
paths += [p for p in (root / "src" / "tripo_max_ai").rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix in {".py", ".png", ".svg", ".ms", ".typed", ".pyi", ".c", ".js"}]
output = root / "releases"
output.mkdir(exist_ok=True)
bundle = output / "TripoMaxAI-0.6.1-development.zip"
records = []
with zipfile.ZipFile(bundle, "w", zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(paths):
        relative = path.relative_to(root).as_posix()
        archive.write(path, "TripoMaxAI/" + relative)
        records.append({"path": relative, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
(output / "manifest.json").write_text(json.dumps({"version": "0.6.1", "stage": "native_studio_text_workflow_unverified", "files": records, "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest()}, ensure_ascii=False, indent=2), encoding="utf-8")
print(str(bundle))

