import json
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
output = root / "verification" / "max2024"
output.mkdir(parents=True, exist_ok=True)
command = [r"D:\Max\3ds Max 2024\3dsmaxbatch.exe", str(root / "scripts" / "max_probe.py"), "-dm", "on", "-v", "2", "-log", str(output / "max.log"), "-listenerlog", str(output / "listener.log")]
result = subprocess.run(command, cwd=r"D:\Max\3ds Max 2024", capture_output=True, timeout=180)
raw = result.stdout + result.stderr
text = raw.decode("utf-16-le", errors="replace") if b"\0" in raw[:200] else raw.decode("utf-8", errors="replace")
(output / "batch-console.txt").write_text(text, encoding="utf-8")
print(json.dumps({"exit_code": result.returncode, "report_exists": (output / "probe.json").exists(), "console_tail": text[-1800:]}, ensure_ascii=False, indent=2))
if (output / "probe.json").exists():
    print((output / "probe.json").read_text(encoding="utf-8"))
raise SystemExit(result.returncode)
