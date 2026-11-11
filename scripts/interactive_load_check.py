"""Load-check inside an existing Max session. Never create, delete, load or save scene objects."""
import json
import sys
import traceback
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
output = root / "verification" / "interactive-max2024"
output.mkdir(parents=True, exist_ok=True)
report = {"scope": "Existing Max session: panel registration/layout only. No scene creation, deletion, imports, exports, resets, saves or cloud calls.", "checks": [], "errors": []}

try:
    from pymxs import runtime as rt
    from tripo_max_ai import register
    from tripo_max_ai.ui.panel import QtCore, QtWidgets
    before = {"objects": [int(rt.getHandleByAnim(n)) for n in rt.objects], "selection": [int(rt.getHandleByAnim(n)) for n in rt.selection]}
    panel = register(data_root=root / "runtime")
    again = register(data_root=root / "runtime")
    report["checks"].append({"label": "registration is idempotent", "passed": panel is again})
    report["checks"].append({"label": "four AI tabs", "passed": panel.tabs.count() == 4})
    report["environment"] = panel.service.host.info
    report["environment"]["qt"] = QtCore.qVersion()
    for index, feature in enumerate(("create", "uv", "texture", "motion")):
        panel.tabs.setCurrentIndex(index)
        QtWidgets.QApplication.processEvents()
        image_path = output / (feature + ".png")
        report["checks"].append({"label": feature + " screenshot", "passed": panel.grab().save(str(image_path))})
    panel.tabs.setCurrentIndex(0)
    QtWidgets.QApplication.processEvents()
    after = {"objects": [int(rt.getHandleByAnim(n)) for n in rt.objects], "selection": [int(rt.getHandleByAnim(n)) for n in rt.selection]}
    report["checks"].append({"label": "scene objects and selection unchanged", "passed": before == after})
    report["passed"] = all(c["passed"] for c in report["checks"])
except BaseException:
    report["errors"].append(traceback.format_exc())
    report["passed"] = False

(output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("TripoMaxAI interactive load: " + str(report["passed"]))
