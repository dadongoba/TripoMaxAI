"""Durable UV / texture / animation task chains driven by explicit UI actions."""
from __future__ import annotations

import threading
import urllib.parse
import uuid
from pathlib import Path

from .artifacts import file_hash
from .domain import WorkflowError
from .generation import download_file
from .generation_tasks import GenerationTasks
from .processing import ProcessingClient, ANIMATIONS
from .providers import SubmissionUnknown
from .account import resolve_credential

ROUTES = {"uv": "/mesh/uv", "texture": "/models/texture", "rig_check": "/animations/rig-check",
          "rig": "/animations/rig", "retarget": "/animations/retarget", "convert": "/models/convert",
          "segment": "/mesh/segment", "complete": "/mesh/complete", "retopology": "/mesh/decimate", "repaint": "/models/texture"}


class ProcessingTasks(GenerationTasks):
    CLIENT = ProcessingClient
    def __init__(self, service, feature):
        self.service = service
        self.feature = feature.value
        self.root = service.root / "processing" / self.feature
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def _stage(self, record, stage, **patch):
        operation = self.service.store.get(record["operation_id"])
        if operation["body"].get("cloud_job_id") == record["id"]:
            self.service.store.transition(operation["id"], stage, patch)

    def _start(self, record, key, build):
        record.setdefault("region", resolve_credential(key)[1])
        self._save(record)
        self.service.store.transition(record["operation_id"], "submitting", {"cloud_job_id": record["id"], "provider": "tripo_v3"})
        try:
            client = self._client(key, record)
            body = build(client, record)
            # File tokens and exact submitted parameters are retained; credentials never are.
            record["request"] = body
            record["status"] = "submitting"
            self._save(record)
            record["task_id"] = client.submit(ROUTES[record["kind"]], body)
            record["status"] = "queued"
        except SubmissionUnknown as exc:
            record.update(status="submission_unknown", error=str(exc))
            self._save(record)
            self._stage(record, "submission_unknown", error=str(exc))
            raise
        except Exception as exc:
            record.update(status="failed", error=str(exc))
            self._save(record)
            self._stage(record, "failed", error=str(exc))
            raise
        self._save(record)
        self._stage(record, "queued", cloud_task_id=record["task_id"])
        return record

    def submit(self, key, operation_id, kind, options, parent_id=None):
        if kind not in ROUTES:
            raise WorkflowError("未知 AI 处理类型")
        operation = self.service.store.get(operation_id)
        snapshot = operation["body"].get("snapshot")
        if not snapshot or file_hash(snapshot["path"]) != snapshot["sha256"]:
            raise WorkflowError("输入快照缺失或已被修改，请重新准备模型")
        parent = self.get(parent_id) if parent_id else None
        if parent and (parent["operation_id"] != operation_id or parent["status"] != "success"):
            raise WorkflowError("上游任务必须成功且属于同一个模型输入")
        if kind == "rig" and (not parent or parent["kind"] != "rig_check" or parent.get("riggable") is not True):
            raise WorkflowError("请先完成同一模型的 AI 绑骨检查，确认可绑定")
        if kind == "retarget" and (not parent or parent["kind"] != "rig"):
            raise WorkflowError("请先选择成功的自动绑骨任务")
        if kind == "uv" and sum(item["triangles"] for item in snapshot["objects"]) > 80000:
            raise WorkflowError("Smart UV 输入最多 8 万等效三角面，请在 Max 减面后重新准备")
        if kind == "texture" and not options.get("prompt", "").strip() and not options.get("image"):
            raise WorkflowError("请提供贴图描述或贴图参考图")
        record = {"id": uuid.uuid4().hex, "operation_id": operation_id, "feature": self.feature,
                  "kind": kind, "result_kind": kind, "status": "uploading", "progress": 0,
                  "task_id": None, "options": options, "parent": parent_id,
                  "region": parent.get("region", "ov") if parent else resolve_credential(key)[1]}
        def build(client, record):
            if kind == "rig":
                source = parent["input"]
            elif kind == "retarget":
                source = parent["task_id"]
            else:
                source = client.upload(snapshot["path"])
            record["input"] = source
            if kind == "uv":
                return {"input": source, "model": "default", "bake": bool(options.get("bake", True))}
            if kind == "texture":
                prompt = options.get("prompt", "").strip()
                guidance = {"text": prompt} if prompt else {"image": {"file_token": client.upload(options["image"], image=True)}}
                if prompt and options.get("style_image"):
                    guidance["style_image"] = {"file_token": client.upload(options["style_image"], image=True)}
                return {"input": source, "model": options.get("model", "v3.5-20260815"),
                        "texture_prompt": guidance, "texture_quality": options.get("quality", "standard"),
                        "pbr": bool(options.get("pbr", True)), "texture_alignment": "geometry",
                        "bake": True, "delight": bool(options.get("delight", True))}
            if kind == "rig_check":
                return {"input": source}
            if kind == "rig":
                rig_type = parent.get("rig_type", "biped")
                requested = options.get("rig_type", "auto")
                if requested != "auto":
                    rig_type = requested
                return {"input": source, "model": options.get("model", "v3.0-20260909"),
                        "rig_type": rig_type, "spec": options.get("spec", "tripo"), "out_format": "fbx"}
            if kind == "retarget":
                rig_type = parent["request"]["rig_type"]
                animation = options.get("animation", "")
                if animation not in ["preset:" + name for name in ANIMATIONS.get(rig_type, ())]:
                    raise WorkflowError("动作不属于当前骨架类型支持的预设")
                return {"input": source, "animation": animation, "out_format": "fbx",
                        "export_with_geometry": True, "animate_in_place": bool(options.get("in_place", False))}
            raise WorkflowError("无效处理任务")
        return self._start(record, key, build)

    def query(self, key, task):
        record = self.get(task)
        if not record.get("task_id"):
            raise WorkflowError("没有云端任务 ID；请核对平台记录，可手动接回任务 ID")
        data = self._client(key, record).task(record["task_id"])
        record.update(status=data.get("status", "unknown"), progress=data.get("progress", 0),
                      consumed_credit=data.get("credits_consumed"), error=data.get("error_message", ""))
        output = data.get("output") or {}
        if record["kind"] == "rig_check" and record["status"] == "success":
            record["riggable"] = output.get("riggable") is True
            record["rig_type"] = output.get("rig_type", "biped")
            self._stage(record, "input_ready", rig_check={"riggable": record["riggable"], "rig_type": record["rig_type"]})
        elif record["status"] in {"queued", "running"}:
            self._stage(record, "queued" if record["status"] == "queued" else "processing")
        elif record["status"] in {"failed", "cancelled"}:
            self._stage(record, "failed", error=record["error"] or record["status"])
        return self._save(record)

    def recover(self, key, task, remote_id):
        record = self.get(task)
        if record.get("task_id"):
            raise WorkflowError("已有任务 ID，请直接查询")
        # Confirm the remote ID exists under this key before binding. No POST.
        self._client(key, record).task(remote_id)
        record.update(task_id=remote_id, status="queued")
        self._save(record)
        self._stage(record, "queued", cloud_task_id=remote_id)
        return self.query(key, task)

    def convert(self, key, task):
        parent = self.get(task)
        if parent["status"] != "success" or parent["kind"] in {"rig_check", "convert"}:
            raise WorkflowError("请先选择已成功的 UV、贴图或动画结果")
        if parent.get("conversion"):
            raise WorkflowError("已有转换任务，请选择该转换任务继续查询")
        record = {"id": uuid.uuid4().hex, "operation_id": parent["operation_id"], "feature": self.feature,
                  "kind": "convert", "result_kind": parent["result_kind"], "parent": task,
                  "status": "submitting", "progress": 0, "task_id": None, "preview": parent.get("preview"), "region": parent.get("region", "ov")}
        parent["conversion"] = record["id"]
        self._save(parent)
        def build(client, record):
            return {"input": parent["task_id"], "format": "FBX", "fbx_preset": "3dsmax",
                    "with_animation": True, "pack_uv": False, "texture_format": "PNG"}
        try:
            return self._start(record, key, build)
        except SubmissionUnknown:
            raise
        except Exception:
            child = self.get(record["id"])
            if not child.get("task_id") and child["status"] == "failed":
                parent.pop("conversion", None)
                self._save(parent)
            raise

    def fetch(self, key, task):
        record = self.get(task)
        data = self._client(key, record).task(record["task_id"])
        if data.get("status") != "success":
            raise WorkflowError("任务尚未成功")
        if record["kind"] == "rig_check":
            return self.query(key, task)
        output = data.get("output") or {}
        folder = self.root / record["id"]
        folder.mkdir(exist_ok=True)
        for field in ("uv_render_url", "rendered_image_url"):
            url = output.get(field)
            if isinstance(url, str) and not record.get("preview"):
                suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
                if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
                    record["preview"] = str(download_file(url, folder / ("preview" + suffix), 20 * 1024 * 1024))
        urls = []
        for field in ("model_url", "pbr_model", "model", "base_model"):
            value = output.get(field)
            url = value.get("url") if isinstance(value, dict) else value
            if isinstance(url, str):
                suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
                if suffix in {".fbx", ".obj", ".stl", ".zip", ".glb"}:
                    urls.append((url, suffix))
        urls.sort(key=lambda item: item[1] == ".glb")
        if not urls:
            self._save(record)
            raise WorkflowError("服务未返回可识别的模型下载地址，请核对平台结果")
        url, suffix = urls[0]
        local = download_file(url, folder / ("result" + suffix))
        record.update(status="success", progress=100, local=str(local), needs_conversion=suffix == ".glb")
        if suffix != ".glb":
            candidate = self.service.receive(record["operation_id"], local)
            record["candidate_id"] = candidate["id"]
        return self._save(record)
