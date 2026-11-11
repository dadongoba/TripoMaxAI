"""Tripo image tasks. Uses shared region settings; never generates on selection."""
from pathlib import Path
from .domain import WorkflowError
from .processing import ProcessingClient

IMAGE_MODELS = {
    "seedream_v5": ("Seedream 5", ("2K", "3K")),
    "seedream_v4": ("Seedream 4", ("2K", "4K")),
    "banana2": ("Banana 2", ("0.5K", "1K", "2K", "4K")),
    "banana_pro": ("Banana Pro", ("1K", "2K", "4K")),
    "banana": ("Banana", ("1024x1024", "832x1248", "1248x832", "864x1184", "1184x864", "896x1152", "1152x896", "768x1344", "1344x768", "1536x672")),
    "chat_image_2": ("GPT Image 2", ("2048x2048", "1024x1024", "1536x1024", "1024x1536", "2048x1152", "3840x2160", "2160x3840", "auto")),
    "chat_image_2.5_flare": ("GPT Image 2.5 Flare", ("2048x2048", "1024x1024", "1536x1024", "1024x1536", "2048x1152", "3840x2160", "2160x3840", "auto")),
    "chat_image_2.5_sunburst": ("GPT Image 2.5 Sunburst", ("2048x2048", "1024x1024", "1536x1024", "1024x1536", "2048x1152", "3840x2160", "2160x3840", "auto")),
}
IMAGE_MODES = {"text_image", "edit_image", "views"}

def validate_image_settings(mode, prompt, images, settings):
    if mode not in IMAGE_MODES:
        raise WorkflowError("未知图片生成方式")
    if mode == "views":
        if not images.get("front"):
            raise WorkflowError("请添加主参考图")
        return
    model = settings.get("image_model", "seedream_v5")
    if model not in IMAGE_MODELS or (mode == "edit_image" and model == "seedream_v4"):
        raise WorkflowError("当前图片生成方式不支持所选模型")
    if not prompt.strip():
        raise WorkflowError("请填写图片描述或编辑要求")
    if mode == "edit_image" and not images.get("front"):
        raise WorkflowError("请添加图片编辑的参考图")
    if settings.get("image_size", IMAGE_MODELS[model][1][0]) not in IMAGE_MODELS[model][1]:
        raise WorkflowError("图片尺寸不适用于所选模型")
    if model in {"banana", "banana_pro", "banana2"} and settings.get("image_aspect_ratio", "1:1") not in {"1:1", "16:9", "9:16", "4:3", "3:4"}:
        raise WorkflowError("不支持的图片比例")
    if model.startswith("chat_image_2"):
        qualities = {"low", "medium", "high"} | ({"xhigh", "max"} if "2.5" in model else set())
        if settings.get("image_quality", "low") not in qualities:
            raise WorkflowError("所选图片模型不支持此质量等级")
    if "2.5" in model and settings.get("image_background", "auto") not in {"auto", "opaque", "transparent"}:
        raise WorkflowError("无效图片背景选项")

class ImageGenerationClient(ProcessingClient):
    ROUTES = ProcessingClient.ROUTES | {"/generation/text-to-image", "/generation/image-to-image", "/generation/image-to-multiview"}

    def generate(self, mode, prompt, images, settings):
        validate_image_settings(mode, prompt, images, settings)
        if mode != "text_image":
            path = Path(images["front"])
            if not path.is_file() or path.suffix.lower() not in {".png", ".jpg", ".jpeg"} or not 0 < path.stat().st_size <= 20 * 1024 * 1024:
                raise WorkflowError("参考图须为 PNG/JPEG，每张不超过 20 MB")
        if mode == "views":
            return self.submit("/generation/image-to-multiview", {"input": self.upload(images["front"], image=True)})
        model = settings.get("image_model", "seedream_v5")
        body = {"model": model, "prompt": prompt.strip(), "size": settings.get("image_size", IMAGE_MODELS[model][1][0]), "output_format": "png"}
        if model in {"banana", "banana_pro", "banana2"}:
            body["aspect_ratio"] = settings.get("image_aspect_ratio", "1:1")
        if model.startswith("chat_image_2"):
            body["quality"] = settings.get("image_quality", "low")
        if "2.5" in model:
            body["background"] = settings.get("image_background", "auto")
        if mode == "edit_image":
            body["input"] = self.upload(images["front"], image=True)
        return self.submit("/generation/" + ("text-to-image" if mode == "text_image" else "image-to-image"), body)
