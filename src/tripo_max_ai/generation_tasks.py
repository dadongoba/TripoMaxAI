"""Persist API task IDs and recover interrupted sessions without re-submission."""
from __future__ import annotations

import json
import os
import threading
import urllib.parse
import uuid
from datetime import datetime, timezone
from pathlib import Path

from .domain import WorkflowError
from .generation import GenerationClient, VIEWS, download_file
from .providers import SubmissionUnknown
from .account import resolve_credential
from .generation_v3 import GenerationV3Client
from .model_catalog import model_info
from .image_generation import ImageGenerationClient, IMAGE_MODES


class GenerationTasks:
    CLIENT = GenerationClient

    def _client(self, credential, record=None):
        _, supplied_region = resolve_credential(credential)
        requested = record.get("region", "ov") if record is not None else supplied_region
        if requested != supplied_region:
            credential = self.service.accounts.credential(requested)
        client_type = self.CLIENT
        if client_type is GenerationClient and record is not None and record.get("api_version", "v2") == "v3":
            client_type = GenerationV3Client
        if self.CLIENT is GenerationClient and record is not None and record.get("mode") in IMAGE_MODES and record.get("api_version") == "v3":
            client_type = ImageGenerationClient
        return client_type(credential)

    def __init__(self, service):
        self.service = service
        self.root = service.root / "generation"
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def _save(self, record):
        with self.lock:
            timestamp = datetime.now(timezone.utc).isoformat()
            record.setdefault("created_at", timestamp)
            record["updated_at"] = timestamp
            path = self.root / (record["id"] + ".json")
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(temporary, path)
        return record

    def list(self):
        records = []
        for path in self.root.glob("*.json"):
            try:
                records.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                continue
        return sorted(records, key=lambda item: item.get("created_at", item["id"]), reverse=True)

    def get(self, task):
        if not task or any(c not in "0123456789abcdef" for c in task):
            raise WorkflowError("无效本地任务 ID")
        return json.loads((self.root / (task + ".json")).read_text(encoding="utf-8"))

    def submit(self, key, operation_id, mode, prompt, images, settings):
        category = settings.get("generation_type")
        if category == "image" and mode not in IMAGE_MODES:
            raise WorkflowError("生成图片不能提交模型任务")
        if category in {"H", "P"}:
            family = model_info(settings.get("model_version"))["family"]
            if mode not in {"text", "image", "multiview"} or (family.startswith("P")) != (category == "P"):
                raise WorkflowError("生成类型与模型系列不一致，请重新选择")
        record = {"id": uuid.uuid4().hex, "operation_id": operation_id, "mode": mode,
                  "prompt": prompt, "images": images, "settings": settings,
                  "api_version": "v3" if mode in IMAGE_MODES else model_info(settings.get("model_version", "v2.5-20250123"))["api"],
                  "status": "submitting", "progress": 0, "task_id": None, "region": resolve_credential(key)[1]}
        self._save(record)
        try:
            record["task_id"] = self._client(key, record).generate(mode, prompt, images, settings)
            record["status"] = "queued"
        except SubmissionUnknown as exc:
            record.update(status="submission_unknown", error=str(exc))
            self._save(record)
            raise
        except Exception as exc:
            record.update(status="failed", error=str(exc))
            self._save(record)
            raise
        return self._save(record)

    def query(self, key, task):
        record = self.get(task)
        if not record.get("task_id"):
            raise WorkflowError("没有云端任务 ID；请到平台核对提交记录")
        data = self._client(key, record).task(record["task_id"])
        record.update(status=data.get("status", "unknown"), progress=data.get("progress", 0),
                      consumed_credit=data.get("credits_consumed", data.get("consumed_credit")),
                      error=data.get("error_message", ""))
        return self._save(record)

    def convert(self, key, task):
        record = self.get(task)
        if record["status"] != "success" or record["mode"] in IMAGE_MODES:
            raise WorkflowError("请先选择已成功的模型任务")
        if record.get("conversion"):
            raise WorkflowError("该任务已发起过格式转换，请选择转换任务继续查询")
        child = {"id": uuid.uuid4().hex, "operation_id": record["operation_id"], "mode": "convert",
                 "api_version": record.get("api_version", "v2"), "settings": record.get("settings", {}),
                 "parent": task, "status": "submitting", "progress": 0, "task_id": None, "region": record.get("region", "ov")}
        # Persist a reservation before POST. Unknown submission must not silently repeat.
        record["conversion"] = child["id"]
        self._save(record)
        self._save(child)
        try:
            child["task_id"] = self._client(key, record).convert_fbx(record["task_id"])
            child["status"] = "queued"
        except SubmissionUnknown as exc:
            child.update(status="submission_unknown", error=str(exc))
            self._save(child)
            raise
        except Exception as exc:
            child.update(status="failed", error=str(exc))
            self._save(child)
            raise
        return self._save(child)

    def fetch(self, key, task):
        record = self.get(task)
        data = self._client(key, record).task(record["task_id"])
        if data.get("status") != "success":
            raise WorkflowError("该云任务尚未成功，无法下载")
        output = data.get("output") or {}
        folder = self.root / record["id"]
        folder.mkdir(exist_ok=True)
        if record["mode"] == "views":
            views = output if record.get("api_version") == "v3" else output.get("generate_multiview_image") or {}
            paths = {}
            for view in VIEWS:
                url = views.get(view + "_view_url")
                if not isinstance(url, str):
                    raise WorkflowError("服务未返回完整四视图，请到平台核对结果")
                paths[view] = str(download_file(url, folder / (view + ".png"), 20 * 1024 * 1024))
            record.update(status="success", views=paths, progress=100)
            return self._save(record)
        if record["mode"] in {"text_image", "edit_image"}:
            url = output.get("generated_image_url")
            if not isinstance(url, str):
                raise WorkflowError("服务未返回生成图片地址，请核对平台结果")
            suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
            if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
                raise WorkflowError("服务返回了无法识别的图片格式")
            local = download_file(url, folder / ("image" + suffix), 40 * 1024 * 1024)
            record.update(status="success", progress=100, generated_image=str(local), local=str(local))
            return self._save(record)
        candidates = []
        for name in ("model_url", "pbr_model", "model", "base_model"):
            value = output.get(name)
            url = value.get("url") if isinstance(value, dict) else value
            if isinstance(url, str):
                suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
                if suffix in {".fbx", ".obj", ".stl", ".zip"}:
                    candidates.append((url, suffix))
        if not candidates:
            raise WorkflowError("结果未返回 Max 可导入格式；请先点击“转换 FBX”，完成后下载转换任务结果")
        url, suffix = candidates[0]
        local = download_file(url, folder / ("model" + suffix))
        candidate = self.service.receive(record["operation_id"], local)
        record.update(status="success", progress=100, candidate_id=candidate["id"], local=str(local))
        return self._save(record)
