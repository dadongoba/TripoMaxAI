from pathlib import Path
root = Path(r'E:\AIPJ\TripoMaxAI')
path = root / 'src/tripo_max_ai/host.py'
text = path.read_text(encoding='utf-8-sig').replace('elif cls != "PhysicalMaterial":', 'elif cls not in {"PhysicalMaterial", "StandardMaterial"}:').replace('支持 PhysicalMaterial / MultiMaterial', '支持 PhysicalMaterial / StandardMaterial / MultiMaterial')
path.write_text(text, encoding='utf-8')
path = root / 'src/tripo_max_ai/ui/panel.py'
text = path.read_text(encoding='utf-8-sig').replace('        self.resize(440, 900)', '        self.resize(440, 900)\n        self._switch(0)')
path.write_text(text, encoding='utf-8')
path = root / 'src/tripo_max_ai/generation_tasks.py'
text = path.read_text(encoding='utf-8-sig').replace('import uuid', 'import uuid\nfrom datetime import datetime, timezone')
text = text.replace('        with self.lock:\n            path', '        with self.lock:\n            timestamp = datetime.now(timezone.utc).isoformat()\n            record.setdefault("created_at", timestamp)\n            record["updated_at"] = timestamp\n            path')
text = text.replace('key=lambda item: item["id"], reverse=True', 'key=lambda item: item.get("created_at", item["id"]), reverse=True')
path.write_text(text, encoding='utf-8')
path = root / 'src/tripo_max_ai/ui/creation.py'
text = path.read_text(encoding='utf-8-sig').replace('STATUS = {"submitting":', 'STATUS = {"uploading": "上传中", "submitting":')
path.write_text(text, encoding='utf-8')
for name in ('src/tripo_max_ai/__init__.py', 'install.py', 'scripts/build_bundle.py'):
    path = root / name
    text = path.read_text(encoding='utf-8-sig').replace('0.1.1', '0.2.0').replace('"stage": "generation_bridge_unverified"', '"stage": "four_workflows_unverified"')
    path.write_text(text, encoding='utf-8')
