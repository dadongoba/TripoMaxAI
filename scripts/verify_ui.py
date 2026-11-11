"""Real bundled Qt offscreen verification; fake scene host, no cloud or Max scene changes."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "src"), str(root / "tests")]
from test_core import FakeHost
from tripo_max_ai.domain import Feature
from tripo_max_ai.service import WorkflowService
from tripo_max_ai.ui.panel import QtCore, QtGui, QtWidgets, TripoPanel

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setFont(QtGui.QFont("Segoe UI", 9))
checks = []
output = root / "verification" / "ui"
output.mkdir(parents=True, exist_ok=True)

def check(value, label):
    checks.append({"label": label, "passed": bool(value)})
    if not value:
        raise AssertionError(label)

with tempfile.TemporaryDirectory() as data:
    panel = TripoPanel(WorkflowService(Path(data) / "runtime", FakeHost()))
    panel.show()
    app.processEvents()
    check(panel.tabs.count() == 4, "four primary AI tabs")
    panel.prompt.setPlainText("未提交的椅子描述")
    panel.tabs.setCurrentIndex(1)
    panel.tabs.setCurrentIndex(0)
    check(panel.prompt.toPlainText() == "未提交的椅子描述", "switching tools preserves unsubmitted input")
    panel.new_operation()
    check(panel.history.topLevelItemCount() == 0, "refresh is explicit after direct controller action")
    panel.refresh()
    check(panel.history.topLevelItemCount() == 1, "new operation appears in history")
    for index, feature in enumerate(Feature):
        panel.tabs.setCurrentIndex(index)
        if feature != Feature.CREATE:
            panel.prepare_input()
        panel.refresh()
        app.processEvents()
        check(panel.feature == feature, feature.value + ": context switches to correct workflow")
        if feature == Feature.TEXTURE:
            check(not panel.receive_button.isEnabled() and not panel.apply_button.isEnabled(), "unverified material application stays disabled")
        if feature == Feature.CREATE:
            check(not panel.prepare_button.isVisible(), "creation requires no selected model snapshot")
        if feature != Feature.CREATE:
            check("Chair" in panel.target_label.text(), feature.value + ": captured target name visible")
        for width in (360, 440, 600):
            panel.resize(width, 900)
            app.processEvents()
            check(panel.tabs.geometry().right() <= panel.widget().width(), feature.value + ": tabs contained at width " + str(width))
            check(panel.apply_button.width() > 100, feature.value + ": main action readable at width " + str(width))
        panel.resize(440, 900)
        app.processEvents()
        check(panel.grab().save(str(output / (feature.value + ".png"))), feature.value + ": screenshot written")
    panel.close()
    app.processEvents()
    check(not panel.isVisible(), "closing hides the dock without deleting task state")
    check(len(panel.service.store.list()) == 4, "all workflow records persist after close")
    panel.dispose()
    panel.deleteLater()
    app.processEvents()

report = {"python": sys.version.split()[0], "qt": QtCore.qVersion(), "scope": "Real PySide2/6 offscreen UI, fake scene host; no Max host or cloud validation.", "checks": checks, "passed": all(c["passed"] for c in checks)}
(output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({"checks": len(checks), "passed": report["passed"], "qt": report["qt"]}, ensure_ascii=False))
