"""Official Tripo v3 processing endpoints. Explicit POSTs, no automatic retries."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .domain import WorkflowError
from .account import REGIONS, resolve_credential
from .providers import NoRedirect, SubmissionUnknown

ANIMATIONS = {
    "biped": ("idle", "walk", "run", "dive", "climb", "jump", "slash", "shoot", "hurt", "fall", "turn"),
    "quadruped": ("quadruped:walk",), "hexapod": ("hexapod:walk",),
    "octopod": ("octopod:walk",), "serpentine": ("serpentine:march",),
    "aquatic": ("aquatic:march",), "avian": (), "others": (),
}


class ProcessingClient:
    BASE = "https://openapi.tripo3d.ai/v3"
    ROUTES = {"/files", "/mesh/uv", "/models/texture", "/animations/rig-check",
              "/animations/rig", "/animations/retarget", "/models/convert",
              "/mesh/segment", "/mesh/complete", "/mesh/decimate"}

    def __init__(self, key, region=None):
        self._key, self.region = resolve_credential(key, region)
        self.BASE = REGIONS[self.region]["v3"]
        self.opener = urllib.request.build_opener(NoRedirect())

    def _send(self, method, path, body=None, content_type="application/json", length=None):
        if path not in self.ROUTES and not re.fullmatch(r"/tasks/[A-Za-z0-9_-]+", path):
            raise WorkflowError("不允许的 API 路径")
        headers = {"Authorization": "Bearer " + self._key, "Content-Type": content_type}
        if length is not None:
            headers["Content-Length"] = str(length)
        request = urllib.request.Request(self.BASE + path, data=body, headers=headers, method=method)
        try:
            with self.opener.open(request, timeout=180 if path == "/files" else 45) as response:
                raw = response.read(4 * 1024 * 1024 + 1)
            if len(raw) > 4 * 1024 * 1024:
                raise ValueError("oversize response")
            result = json.loads(raw)
            if not isinstance(result, dict) or not isinstance(result.get("data"), dict) or result.get("code") != 0:
                raise WorkflowError("Tripo 请求失败，错误码: " + str(result.get("code") if isinstance(result, dict) else "unknown"))
            return result["data"]
        except urllib.error.HTTPError as exc:
            if method == "POST" and path != "/files" and exc.code >= 500:
                raise SubmissionUnknown("服务异常，提交结果未知；请核对平台任务，不能自动重发") from None
            raise WorkflowError("Tripo HTTP " + str(exc.code)) from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            if method == "POST" and path != "/files":
                raise SubmissionUnknown("连接中断，提交结果未知；请核对平台任务，不能自动重发") from None
            raise WorkflowError("上传或查询失败；没有重新提交生成") from None

    def upload(self, filename, image=False):
        path = Path(filename)
        maximum = (20 if image else 150) * 1024 * 1024
        extensions = {".png", ".jpg", ".jpeg"} if image else {".fbx", ".glb", ".gltf", ".obj", ".stl"}
        if not path.is_file() or path.suffix.lower() not in extensions or not 0 < path.stat().st_size <= maximum:
            raise WorkflowError("上传文件格式或大小不符合要求（图片 20 MB，模型 150 MB）")
        boundary = "TripoMaxAI" + uuid.uuid4().hex
        size = path.stat().st_size
        head = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="input{path.suffix.lower()}"\r\nContent-Type: application/octet-stream\r\n\r\n').encode()
        tail = f"\r\n--{boundary}--\r\n".encode()
        def chunks():
            yield head
            sent = 0
            with path.open("rb") as stream:
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    sent += len(chunk)
                    if sent > size:
                        raise OSError("Input changed while uploading")
                    yield chunk
            if sent != size:
                raise OSError("Input changed while uploading")
            yield tail
        result = self._send("POST", "/files", chunks(), "multipart/form-data; boundary=" + boundary, len(head) + size + len(tail))
        if not result.get("file_token"):
            raise WorkflowError("服务未返回上传文件标识；尚未提交 AI 任务")
        return result["file_token"]

    def submit(self, path, body):
        result = self._send("POST", path, json.dumps(body).encode("utf-8"))
        task_id = result.get("task_id")
        if not isinstance(task_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", task_id):
            raise SubmissionUnknown("没有有效云端任务 ID，请核对平台记录，不能自动重发")
        return task_id

    def task(self, task_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", task_id or ""):
            raise WorkflowError("无效云端任务 ID")
        return self._send("GET", "/tasks/" + task_id)
