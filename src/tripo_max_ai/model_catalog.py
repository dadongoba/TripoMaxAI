"""Explicit model snapshots and capability gates; no network or account access."""
from .domain import WorkflowError

MODELS = {
    "v3.1-20260211": {"label": "H3.1 · v3.1-20260211", "api": "v3", "family": "H", "max": 1500000},
    "P2-20260801": {"label": "P2 Preview · P2-20260801", "api": "v3", "family": "P2", "max": 50000},
    "v3.0-20250812": {"label": "H3.0 · v3.0-20250812", "api": "v3", "family": "H", "max": 1000000},
    "P1-20260311": {"label": "P1 · P1-20260311", "api": "v3", "family": "P1", "max": 20000},
    "v2.5-20250123": {"label": "H2 · v2.5-20250123", "api": "v2", "family": "H2", "max": 500000},
    "v2.0-20240919": {"label": "H2 · v2.0-20240919", "api": "v2", "family": "H2", "max": 500000},
}
DEFAULT_MODEL = "v3.1-20260211"

def model_info(version):
    if version not in MODELS:
        raise WorkflowError("不支持的模型版本，请重新选择")
    return MODELS[version]

def face_bounds(version, settings):
    info = model_info(version)
    family = info["family"]
    quad = bool(settings.get("quad"))
    if family == "P1":
        return 50, 20000
    if family == "P2":
        return 48, 25000 if quad else 50000
    if family == "H" and settings.get("smart_low_poly"):
        return 500, 10000 if quad else 20000
    if family == "H" and quad:
        return 1, 150000
    return 1, 2000000 if family == "H" and settings.get("geometry_quality") == "detailed" else info["max"]

def validate_settings(settings):
    version = settings.get("model_version", DEFAULT_MODEL)
    info = model_info(version)
    family = info["family"]
    if settings.get("quad") and family not in {"H", "P2"}:
        raise WorkflowError("当前模型版本不支持四边面输出")
    if family != "H" and (settings.get("smart_low_poly") or settings.get("generate_parts") or settings.get("geometry_quality", "standard") != "standard"):
        raise WorkflowError("智能低模、分部件及超清几何仅支持 H3 系列")
    if settings.get("generate_parts") and any(settings.get(name) for name in ("texture", "pbr", "quad", "smart_low_poly")):
        raise WorkflowError("分部件生成需要关闭贴图、PBR、四边面和智能低模")
    value = settings.get("face_limit", 0)
    lower, upper = face_bounds(version, settings)
    if not isinstance(value, int) or isinstance(value, bool) or (value != 0 and not lower <= value <= upper):
        raise WorkflowError("目标面数须为自适应（0）或 %s–%s" % (lower, upper))
    if settings.get("texture_quality", "standard") not in {"standard", "fast", "detailed", "extreme"}:
        raise WorkflowError("无效贴图质量")
    if settings.get("texture", True) and settings.get("texture_quality") == "fast" and settings.get("texture_version") != "v3.5-20260815":
        raise WorkflowError("快速贴图质量需要贴图 v3.5")
    return info
