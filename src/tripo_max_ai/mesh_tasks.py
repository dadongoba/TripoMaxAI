"""Official mesh segmentation, completion, retopology and part texturing chains."""
from pathlib import Path
import uuid
from .domain import Feature, WorkflowError, Target
from .artifacts import file_hash
from .processing_tasks import ProcessingTasks

class MeshTasks(ProcessingTasks):
    def segmented_tasks(self):
        tasks = ProcessingTasks(self.service, Feature.PARTS)
        return [record for record in tasks.list() if record.get("kind") == "segment" and record.get("status") == "success"]

    def segment_parent(self, parent_id):
        if not parent_id:
            raise WorkflowError("请先选择成功的部件拆分任务")
        parent = ProcessingTasks(self.service, Feature.PARTS).get(parent_id)
        if parent.get("kind") != "segment" or parent.get("status") != "success" or not parent.get("task_id"):
            raise WorkflowError("部件补全 / 部件重绘需要已成功的原始拆分任务")
        return parent

    def submit(self, key, operation_id, kind, options, parent_id=None):
        expected = {"segment": Feature.PARTS.value, "complete": Feature.PARTS.value,
                    "retopology": Feature.RETOPO.value, "repaint": Feature.REPAINT.value}
        if expected.get(kind) != self.feature:
            raise WorkflowError("处理类型与当前页面不一致")
        operation = self.service.store.get(operation_id)
        snapshot = operation["body"].get("snapshot")
        if not snapshot or file_hash(snapshot["path"]) != snapshot["sha256"]:
            raise WorkflowError("输入快照缺失或改变，请重新准备模型")
        parent = self.segment_parent(parent_id) if kind in {"complete", "repaint"} else None
        if parent:
            original = self.service.store.get(parent["operation_id"])
            if Target.from_dict(original["body"]["target"]) != Target.from_dict(operation["body"]["target"]):
                raise WorkflowError("请选择拆分任务提交时的同一原对象，并保持其几何、UV 和材质未改变")
        parts = options.get("part_names", [])
        if not isinstance(parts, list) or any(not isinstance(name, str) or not name.strip() for name in parts):
            raise WorkflowError("无效部件名称")
        if kind == "repaint" and (not parts or not options.get("prompt", "").strip()):
            raise WorkflowError("请填写实际部件名称和重绘描述")
        if kind == "segment" and options.get("model") not in {"v1.0-20250506", "v2.0-20260430"}:
            raise WorkflowError("无效拆分模型")
        if kind == "complete" and options.get("completion_mode") not in {"ai_completion", "quick_cap"}:
            raise WorkflowError("无效补全方式")
        if kind == "retopology":
            model = options.get("model", "v3.0")
            if model not in {"v3.0", "v2.0", "v1.0"}:
                raise WorkflowError("无效重拓扑版本")
            budget = options.get("face_limit", 0)
            maximum = (150000 if options.get("quad") else 2000000) if model == "v1.0" else (10000 if options.get("quad") else 20000)
            minimum = 1 if model == "v1.0" else 500
            if (model == "v1.0" and budget == 0) or (budget != 0 and not minimum <= budget <= maximum):
                raise WorkflowError("目标面数须为 %s–%s%s" % (minimum, maximum, "；当前版本必须填写" if model == "v1.0" else "，或 0 自适应"))
            if options.get("smart_uv") and model != "v3.0":
                raise WorkflowError("同步展开 UV 仅支持重拓扑 v3.0")
        record = {"id": uuid.uuid4().hex, "operation_id": operation_id, "feature": self.feature,
                  "kind": kind, "result_kind": kind, "status": "uploading", "progress": 0,
                  "task_id": None, "options": options, "parent": parent_id}
        if parent:
            record["region"] = parent.get("region", "ov")
        def build(client, record):
            source = parent["task_id"] if parent else client.upload(snapshot["path"])
            record["input"] = source
            if kind == "segment":
                body = {"input": source, "model": options["model"]}
                if options["model"] == "v2.0-20260430":
                    if options.get("ref_image"):
                        body["ref_image"] = client.upload(options["ref_image"], image=True)
                    else:
                        body.update(segmentation_granularity=options.get("granularity", "balanced"),
                                    split_by_connectivity=bool(options.get("connectivity", True)))
                return body
            if kind == "complete":
                body = {"input": source, "model": "v1.0-20250506", "completion_mode": options["completion_mode"]}
                if parts:
                    body["part_names"] = parts
                return body
            if kind == "repaint":
                return {"input": source, "model": "v3.5-20260815", "part_names": parts,
                        "texture_prompt": {"text": options["prompt"].strip()},
                        "texture_quality": options.get("quality", "standard"), "pbr": True,
                        "texture_alignment": "geometry", "bake": True, "delight": True}
            body = {"input": source, "model": options["model"], "quad": bool(options.get("quad"))}
            if options.get("face_limit"):
                body["face_limit"] = options["face_limit"]
            if options["model"] == "v3.0":
                body["smart_uv"] = bool(options.get("smart_uv"))
            if options["model"] != "v1.0":
                body["bake"] = bool(options.get("bake", True))
                if parts:
                    body["part_names"] = parts
            return body
        return self._start(record, key, build)
