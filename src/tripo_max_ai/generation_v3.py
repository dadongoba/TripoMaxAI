"""H3 / P creation through official v3 endpoints, retaining legacy H2 jobs."""
from pathlib import Path
import re
from .domain import WorkflowError
from .generation import VIEWS
from .model_catalog import validate_settings
from .processing import ProcessingClient

class GenerationV3Client(ProcessingClient):
    ROUTES = ProcessingClient.ROUTES | {
        "/generation/text-to-model", "/generation/image-to-model",
        "/generation/multiview-to-model", "/generation/image-to-multiview"}

    def generate(self, mode, prompt, images, settings):
        routes = {"text": "text-to-model", "image": "image-to-model",
                  "multiview": "multiview-to-model", "views": "image-to-multiview"}
        if mode not in routes:
            raise WorkflowError("未知生成方式")
        info = validate_settings(settings) if mode != "views" else None
        if info and info["api"] != "v3":
            raise WorkflowError("当前模型需要旧版创建接口")
        if mode == "text" and not 1 <= len(prompt.strip()) <= 1024:
            raise WorkflowError("文生模型描述须为 1–1024 字符")
        negative = settings.get("negative_prompt", "").strip()
        if mode == "text" and len(negative) > 255:
            raise WorkflowError("反向描述最多 255 字符")
        if mode in {"image", "views", "multiview"} and not images.get("front"):
            raise WorkflowError("请添加正面参考图")
        selected = {view: images[view] for view in VIEWS if images.get(view) and (view == "front" or mode == "multiview")} if mode != "text" else {}
        if mode == "multiview" and len(selected) < 2:
            raise WorkflowError("多视图须包含正面图和至少一个其它视角")
        # Validate all inputs before uploading anything. Shared /files uploader uses PNG/JPEG.
        for filename in selected.values():
            path = Path(filename)
            if path.suffix.lower() not in {".png", ".jpg", ".jpeg"} or not path.is_file() or not 0 < path.stat().st_size <= 20 * 1024 * 1024:
                raise WorkflowError("H3 / P 参考图请使用 PNG/JPEG，每张不超过 20 MB；WEBP 请先另存为 PNG")
        if mode == "views":
            return self.submit("/generation/" + routes[mode], {"input": self.upload(selected["front"], image=True)})
        # The field is model, not model_version; omitting it silently selects H3.1.
        body = {"model": settings["model_version"], "texture": bool(settings.get("texture", True)),
                "pbr": bool(settings.get("pbr", True))}
        if body["pbr"]:
            body["texture"] = True
        if settings.get("face_limit"):
            body["face_limit"] = settings["face_limit"]
        if info["family"] in {"H", "P2"}:
            body["quad"] = bool(settings.get("quad", False))
        if info["family"] == "H":
            body.update(geometry_quality=settings.get("geometry_quality", "standard"),
                        smart_low_poly=bool(settings.get("smart_low_poly", False)),
                        generate_parts=bool(settings.get("generate_parts", False)))
        body["auto_size"] = bool(settings.get("auto_size", False))
        body["export_uv"] = bool(settings.get("export_uv", True))
        if body["texture"]:
            body["texture_version"] = settings.get("texture_version", "v3.0-20250812")
            body["texture_quality"] = settings.get("texture_quality", "standard")
            if body["texture_version"] == "v3.5-20260815":
                body["delight"] = bool(settings.get("delight", True))
        if mode == "text":
            body["prompt"] = prompt.strip()
            if negative:
                body["negative_prompt"] = negative
        elif mode == "image":
            body["input"] = self.upload(selected["front"], image=True)
        else:
            body["inputs"] = [{view: self.upload(filename, image=True)} for view, filename in selected.items()]
        return self.submit("/generation/" + routes[mode], body)

    def convert_fbx(self, task_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]+", task_id or ""):
            raise WorkflowError("无效云端任务 ID")
        return self.submit("/models/convert", {"input": task_id, "format": "FBX", "fbx_preset": "3dsmax",
                          "with_animation": True, "pack_uv": False, "texture_format": "PNG"})
