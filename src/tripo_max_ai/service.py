"""Shared workflow execution. Host changes occur only through explicit application."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from .artifacts import ArtifactStore
from .domain import Feature, Target, WorkflowError, application_gate, digest
from .store import Store
from .account import AccountSettings


class WorkflowService:
    def __init__(self, root, host):
        self.root = Path(root).resolve()
        if not str(self.root).isascii():
            raise WorkflowError("请为 FBX 持久文件选择 ASCII 数据目录")
        self.root.mkdir(parents=True, exist_ok=True)
        self.host = host
        self.accounts = AccountSettings()
        self.store = Store(self.root / "workflow.sqlite")
        self.artifacts = ArtifactStore(self.root / "artifacts")

    def new_operation(self, feature, prompt="", reference=""):
        feature = Feature(feature)
        target = self.host.capture(existing=feature != Feature.CREATE)
        return self.store.create(feature, {"target": target.to_dict(), "prompt": prompt, "reference": reference, "provider": "studio", "snapshot": None})

    def prepare_input(self, operation_id):
        operation = self.store.get(operation_id)
        if operation["feature"] == "create":
            raise WorkflowError("AI 创建不需要导出当前模型")
        self.store.transition(operation_id, "preparing")
        try:
            target = Target.from_dict(operation["body"]["target"])
            path = self.root / "operations" / operation_id / ("input-" + uuid.uuid4().hex)
            snapshot = self.host.export_snapshot(target, path)
            return self.store.transition(operation_id, "input_ready", {"snapshot": snapshot, "error": None})
        except Exception as exc:
            self.store.transition(operation_id, "failed", {"error": str(exc)[:500]})
            raise

    def receive(self, operation_id, source):
        operation = self.store.get(operation_id)
        if operation["stage"] not in {"draft", "input_ready", "queued", "processing", "failed", "candidate_ready"}:
            raise WorkflowError("当前任务状态不能登记产物")
        if operation["feature"] != "create" and not operation["body"].get("snapshot"):
            raise WorkflowError("请先准备并记录当前模型输入")
        artifact = self.artifacts.ingest(source)
        feature = Feature(operation["feature"])
        action = {Feature.CREATE: "add_scene_objects", Feature.UV: "add_model_branch", Feature.TEXTURE: "add_textured_branch", Feature.MOTION: "import_rigged_branch", Feature.PARTS: "add_model_branch",
                  Feature.RETOPO: "add_model_branch", Feature.REPAINT: "add_textured_branch"}[feature]
        candidate = self.store.add_candidate(operation_id, artifact["fingerprint"], {"artifact": artifact, "action": action, "source": "local_file", "mappingValidated": False})
        self.store.transition(operation_id, "candidate_ready")
        return candidate

    def application_report(self, candidate_id):
        candidate = self.store.candidate(candidate_id)
        operation = self.store.get(candidate["operation_id"])
        target = Target.from_dict(operation["body"]["target"])
        current = self.host.current_for(target)
        return application_gate(operation["feature"], candidate["body"]["action"], target, current)

    def apply(self, candidate_id):
        candidate = self.store.candidate(candidate_id)
        operation = self.store.get(candidate["operation_id"])
        target = Target.from_dict(operation["body"]["target"])
        report = self.application_report(candidate_id)
        if not report.allowed:
            raise WorkflowError(report.reason)
        artifact = candidate["body"]["artifact"]
        self.artifacts.verify(artifact["fingerprint"])
        key = digest({"candidate": candidate_id, "target": target.to_dict(), "action": report.action})
        application, is_new = self.store.reserve_application(candidate_id, key, {"target": target.to_dict(), "action": report.action})
        if not is_new:
            if application["state"] == "applied":
                return json.loads(application["body"])
            raise WorkflowError("应用事务已存在，需要核对本次导入，不能重复执行")
        try:
            result = self.host.import_model(artifact["model_path"], target.scene_epoch, animation=operation["feature"] == "motion")
        except Exception as exc:
            self.store.finish_application(application["id"], "failed", {"error": str(exc)[:500]})
            raise
        # A journal write failure after a successful host import intentionally stays pending.
        result["application_id"] = application["id"]
        self.store.finish_application(application["id"], "applied", result)
        return result

    def apply_channels(self, candidate_id, source_handles, mode, transfer_uv=False):
        if mode not in {"uv", "material"}:
            raise WorkflowError("无效应用类型")
        candidate = self.store.candidate(candidate_id)
        operation = self.store.get(candidate["operation_id"])
        expected = "uv" if mode == "uv" else "texture"
        if operation["feature"] != expected:
            raise WorkflowError("候选与应用类型不一致")
        self.artifacts.verify(candidate["body"]["artifact"]["fingerprint"])
        target = Target.from_dict(operation["body"]["target"])
        report = self.application_report(candidate_id)
        if not report.allowed:
            raise WorkflowError(report.reason)
        key = digest({"candidate": candidate_id, "source": list(source_handles), "mode": mode,
                      "transfer_uv": bool(transfer_uv), "target": target.to_dict()})
        transaction, fresh = self.store.reserve_application(candidate_id, key, {"action": mode})
        if not fresh:
            if transaction["state"] == "applied":
                return json.loads(transaction["body"])
            raise WorkflowError("此应用事务已存在，请先核对场景；不能重复执行")
        try:
            result = self.host.apply_result_channels(target, source_handles, mode, transfer_uv)
        except Exception as exc:
            self.store.finish_application(transaction["id"], "failed", {"error": str(exc)[:500]})
            raise
        self.store.finish_application(transaction["id"], "applied", result)
        return result
