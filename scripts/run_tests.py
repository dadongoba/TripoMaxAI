"""No network or Max scene access; writes a machine-readable test report."""
import io
import json
import sys
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
output = io.StringIO()
suite = unittest.defaultTestLoader.discover(str(root / "tests"), pattern="test_core.py")
result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
report = {"python": sys.version.split()[0], "run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors), "details": output.getvalue(), "scope": "Host-independent persistence, import gates, file bundles, recovery and mocked HTTP; no paid calls."}
path = root / "verification" / ("core-tests-py" + str(sys.version_info.major) + str(sys.version_info.minor) + ".json")
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(output.getvalue())
raise SystemExit(0 if result.wasSuccessful() else 1)
