"""Run only in a fresh 3ds Max Batch process; all generated scenes stay in verification/."""
import json
import sys
import traceback
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "src"))
output = root / "verification" / "max2024"
output.mkdir(parents=True, exist_ok=True)
report = {"checks": [], "failures": [], "scope": "Fresh 3ds Max Batch scene only; no source projects, cloud calls, or existing scenes."}

def check(value, label):
    report["checks"].append({"label": label, "passed": bool(value)})
    if not value:
        raise AssertionError(label)

host = None
try:
    from pymxs import runtime as rt
    from tripo_max_ai.host import MaxHost
    from tripo_max_ai.service import WorkflowService
    from tripo_max_ai.domain import WorkflowError
    host = MaxHost()
    report["environment"] = host.info
    a = rt.box(name="TripoMaxAI_TestBox", width=10, length=15, height=20)
    rt.select(a)
    original_selection = [int(rt.getHandleByAnim(n)) for n in rt.selection]
    target = host.capture()
    check(len(target.handles) == 1, "capture selected Max object")
    before_animation = rt.FBXExporterGetParam("Animation") if hasattr(rt, "FBXExporterGetParam") else None
    snapshot = host.export_snapshot(target, output / "snapshot")
    check(Path(snapshot["path"]).is_file(), "export current target as FBX")
    check([int(rt.getHandleByAnim(n)) for n in rt.selection] == original_selection, "snapshot restores selection")
    check(host.current_for(target) == target, "snapshot preserves target fingerprint")
    if before_animation is not None:
        check(rt.FBXExporterGetParam("Animation") == before_animation, "FBX export settings restored")
    imported = host.import_model(snapshot["path"], target.scene_epoch)
    check(len(imported["handles"]) > 0, "FBX import reports added nodes")
    check(int(rt.getHandleByAnim(a)) in {int(rt.getHandleByAnim(n)) for n in rt.objects}, "original object remains after import")
    check([int(rt.getHandleByAnim(n)) for n in rt.selection] == original_selection, "import restores selection")
    rt.setProperty(a, "width", 12.0)
    check(host.current_for(target).fingerprint != target.fingerprint, "manual geometry edits invalidate snapshot")
    old_epoch = host.scene_epoch
    rt.resetMaxFile(rt.name("noPrompt"))
    check(host.scene_epoch != old_epoch, "scene reset invalidates epoch")
    try:
        host.import_model(snapshot["path"], old_epoch)
        check(False, "late import blocked after scene reset")
    except WorkflowError:
        check(True, "late import blocked after scene reset")
    a = rt.box(name="SaveReopenBox")
    rt.select(a)
    new_target = host.capture()
    rt.saveMaxFile(str(output / "probe.max"), quiet=True)
    rt.loadMaxFile(str(output / "probe.max"), quiet=True)
    check(host.scene_epoch != new_target.scene_epoch, "file open invalidates epoch")
    check(len(list(rt.objects)) == 1, "Max scene save and reopen")
except BaseException:
    report["failures"].append(traceback.format_exc())
finally:
    if host:
        try:
            host.close()
        except Exception:
            report["failures"].append(traceback.format_exc())
    report["passed"] = not report["failures"]
    (output / "probe.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("TRIPOMAXAI_PROBE " + str(report["passed"]))
