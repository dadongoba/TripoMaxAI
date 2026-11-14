"""Verify local design files and reference hashes; never import or run the bridge."""

import ast
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path


def verify(root):
    errors = []
    checks = []

    def check(condition, message):
        checks.append(message)
        if not condition:
            errors.append(message)

    project = json.loads((root / "PROJECT.json").read_text(encoding="utf-8-sig"))
    check(isinstance(project.get("implementationStage"), str) and bool(project["implementationStage"].strip())
          and project["implementationStage"] != "design", "project explicitly records current implementation stage")
    check((root / ".gitignore").is_file(), "local project keeps a .gitignore for local-only artifacts")

    report_path = root / "verification" / "latest.json"
    markdown_files = sorted(root.rglob("*.md"))
    for path in markdown_files:
        parts = path.relative_to(root).parts
        # Generated / extracted release bundles are build outputs, not sources.
        # node_modules / dist 是前端依赖与构建产物，第三方 README 的相对链接不代表本项目契约。
        if (
            "upstream" in parts
            or "backups" in parts
            or "releases" in parts
            or "node_modules" in parts
            or "dist" in parts
        ):
            continue
        content = path.read_text(encoding="utf-8-sig")
        rel = path.relative_to(root).as_posix()
        check(content.count("```") % 2 == 0, rel + ": balanced code fences")
        for target in re.findall(r"\]\(([^)]+)\)", content):
            if "://" in target or target.startswith("#"):
                continue
            resolved = (path.parent / target.split("#")[0]).resolve()
            check(resolved.is_relative_to(root), rel + ": link stays inside local project: " + target)
            check(resolved.exists() or resolved == report_path, rel + ": local target exists: " + target)

    contract = json.loads((root / "contracts" / "features.json").read_text(encoding="utf-8"))
    expected = {"create": "AI 创建", "uv": "展UV", "texture": "贴图", "motion": "动画"}
    extended = {"parts": "部件拆分 / 补全", "retopology": "重拓扑", "repaint": "按部件局部重绘"}
    declared = {**expected, **extended}
    features = {item["id"]: item for item in contract["features"]}
    check(len(contract["features"]) == len(declared) and set(features) == set(declared),
          "feature contract contains exactly %d unique declared features" % len(declared))
    check(set(project["primaryFeatures"]) == set(declared) and len(project["primaryFeatures"]) == len(declared),
          "project primary feature identifiers match the feature contract")
    check(contract["runtimeValidated"] is False, "feature contract does not claim runtime validation")
    required_fields = {"id", "label", "targetType", "inputDigests", "resultTypes", "applyActions", "gates"}
    for feature_id, label in expected.items():
        feature = features[feature_id]
        check(required_fields <= set(feature), feature_id + ": contract fields complete")
        check(feature["label"] == label, feature_id + ": product label consistent")
        check(bool(feature["applyActions"]) and bool(feature["gates"]), feature_id + ": result application has explicit gates")
        check("scene_epoch" in feature["gates"], feature_id + ": target scene is checked")
        if feature_id != "create":
            check(feature["targetType"] == "existing_asset", feature_id + ": existing Max object required")
            check("source_version" in feature["gates"], feature_id + ": source version is checked")
    for feature_id, label in extended.items():
        feature = features[feature_id]
        check(feature["label"] == label, feature_id + ": product label consistent")
        check(bool(feature["applyActions"]) and bool(feature["gates"]), feature_id + ": result application has explicit gates")
        check(feature["targetType"] == "existing_asset", feature_id + ": existing Max object required")
        check("scene_epoch" in feature["gates"], feature_id + ": target scene is checked")
        check(feature.get("runtimeValidated") is False, feature_id + ": contract does not claim runtime validation")
    check("applied" not in contract["jobStages"] and "applied" in contract["applicationStates"], "provider job completion is distinct from scene application")
    check("submission_unknown" in contract["jobStages"], "unknown submission has its own recovery state")

    manifest = json.loads((root / "references" / "upstream-manifest.json").read_text(encoding="utf-8"))
    vendor_root = root / "references" / "upstream" / "Tripo3d_3dsMax_Bridge"
    recorded = {item["path"] for item in manifest["files"]}
    actual = {path.relative_to(vendor_root).as_posix() for path in vendor_root.rglob("*") if path.is_file()}
    check(recorded == actual, "upstream file set matches reference manifest")
    parsed = 0
    for item in manifest["files"]:
        path = vendor_root / item["path"]
        check(path.is_file(), "upstream file exists: " + item["path"])
        if not path.is_file():
            continue
        raw = path.read_bytes()
        check(hashlib.sha256(raw).hexdigest() == item["sha256"], "upstream hash unchanged: " + item["path"])
        if path.suffix == ".py":
            try:
                ast.parse(raw.decode("utf-8-sig"), filename=item["path"])
                parsed += 1
            except (SyntaxError, UnicodeError) as exc:
                errors.append("upstream Python syntax: " + str(exc))

    ast.parse(Path(__file__).read_text(encoding="utf-8"), filename=__file__)
    result = {
        "schemaVersion": 1,
        "date": datetime.now().strftime("%Y-%m-%d"),
        "timezone": "Asia/Shanghai",
        "project": project["name"],
        "designVersion": project["designVersion"],
        "checks": len(checks),
        "errors": errors,
        "referenceFiles": len(manifest["files"]),
        "referencePythonFilesParsed": parsed,
        "parserVersion": sys.version.split()[0],
        "validationScope": "Local links, design contract and reference file integrity only; no Max imports, network, cloud tasks or runtime compatibility validation.",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    result = verify(Path(__file__).resolve().parents[1])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(1 if result["errors"] else 0)
