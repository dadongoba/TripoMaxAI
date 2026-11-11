"""Native generation requests, in addition to the unchanged Studio Bridge."""
from __future__ import annotations

import json
import mimetypes
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from .domain import WorkflowError
from .providers import TripoClient, SubmissionUnknown

VIEWS = ("front", "left", "back", "right")
MODEL_VERSION = "v2.5-20250123"


class GenerationClient(TripoClient):
    def upload_image(self, filename):
        path = Path(filename)
        suffix = path.suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"} or not path.is_file():
            raise WorkflowError("参考图须为 PNG / JPEG / WEBP")
        if not 0 < path.stat().st_size <= 10 * 1024 * 1024:
            raise WorkflowError("单张参考图须大于 0 且不超过 10 MB")
        boundary = "TripoMaxAI" + uuid.uuid4().hex
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()
        if len(data) > 10 * 1024 * 1024:
            raise WorkflowError("参考图超过 10 MB")
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="reference{suffix}"\r\nContent-Type: {mime}\r\n\r\n'.encode()
                + data + f"\r\n--{boundary}--\r\n".encode())
        request = urllib.request.Request(self.BASE + "/upload/sts", data=body,
                  headers={"Authorization": "Bearer " + self._key,
                           "Content-Type": "multipart/form-data; boundary=" + boundary}, method="POST")
        try:
            with self._transport(request, timeout=60) as response:
                raw = response.read(1024 * 1024 + 1)
                if len(raw) > 1024 * 1024:
                    raise WorkflowError("上传响应超过限制")
                result = json.loads(raw)
            token = result.get("data", {}).get("image_token")
            if result.get("code") != 0 or not token:
                raise WorkflowError("参考图上传失败，错误码: " + str(result.get("code")))
            return {"type": "jpg" if suffix == ".jpeg" else suffix[1:], "file_token": token}
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            raise WorkflowError("参考图上传失败，请检查连接后重试；尚未提交生成") from None

    def submit(self, body):
        result = self.request("POST", "/task", body)
        task_id = result.get("task_id")
        if not task_id:
            raise SubmissionUnknown("服务未返回任务 ID；请核对平台任务，不要重复提交")
        return task_id

    def generate(self, mode, prompt, images, settings):
        if mode not in {"text", "image", "multiview", "views"}:
            raise WorkflowError("未知生成方式")
        if mode == "text" and not 1 <= len(prompt.strip()) <= 1024:
            raise WorkflowError("文生模型描述须为 1–1024 字符")
        if mode in {"image", "views"} and not images.get("front"):
            raise WorkflowError("请添加参考图")
        if mode == "multiview" and (not images.get("front") or sum(bool(images.get(v)) for v in VIEWS) < 2):
            raise WorkflowError("多视图须包含正面图，且至少添加两个视角")
        # Validate every file before any upload.
        for filename in images.values():
            if filename:
                path = Path(filename)
                if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"} or not path.is_file() or not 0 < path.stat().st_size <= 10 * 1024 * 1024:
                    raise WorkflowError("参考图须为 PNG/JPEG/WEBP，且每张不超过 10 MB")
        if mode == "views":
            return self.submit({"type": "generate_multiview_image", "file": self.upload_image(images["front"])})
        body = {"type": {"text": "text_to_model", "image": "image_to_model", "multiview": "multiview_to_model"}[mode],
                "model_version": settings.get("model_version", MODEL_VERSION),
                "texture": bool(settings.get("texture", True)), "pbr": bool(settings.get("pbr", True))}
        if mode == "text":
            body["prompt"] = prompt.strip()
            negative = settings.get("negative_prompt", "").strip()
            if negative:
                if len(negative) > 255:
                    raise WorkflowError("反向描述最多 255 字符")
                body["negative_prompt"] = negative
        elif mode == "image":
            body["file"] = self.upload_image(images["front"])
        else:
            body["files"] = [self.upload_image(images[view]) if images.get(view) else {} for view in VIEWS]
        if settings.get("face_limit"):
            body["face_limit"] = int(settings["face_limit"])
        return self.submit(body)

    def convert_fbx(self, task_id):
        if not task_id or not all(c.isalnum() or c in "-_" for c in task_id):
            raise WorkflowError("无效任务 ID")
        return self.submit({"type": "convert_model", "format": "FBX", "original_model_task_id": task_id})


def download_file(url, destination, max_bytes=512 * 1024 * 1024):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise WorkflowError("产物下载地址不是有效的 HTTPS URL")
    path = Path(destination)
    path.parent.mkdir(parents=True, exist_ok=True)
    # No API credentials are sent to the asset CDN.
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "TripoMaxAI/0.1.0"}), timeout=60) as response, path.open("wb") as out:
            if urllib.parse.urlsplit(response.geturl()).scheme != "https":
                raise WorkflowError("拒绝非 HTTPS 产物重定向")
            total = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise WorkflowError("产物超过下载大小限制")
                out.write(chunk)
        if not total:
            raise WorkflowError("下载文件为空")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise WorkflowError("产物下载失败，可重新查询任务获取最新下载地址") from None
    return path
