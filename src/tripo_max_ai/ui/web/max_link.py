"""把导出结果导入当前 Max 场景（M3a 的最后一环）。

**两条硬约束**：

1. **只能在主线程执行**。所有 ``pymxs`` 调用都受此限制（``MaxHost.assert_main``
   会直接拒绝后台线程）。dispatch 的 JS 回调实测落在 Qt 主线程（M0 证据：
   ``callbackThread=MainThread#27032``），所以同步 handler 直接调是安全的；
   **绝不能把这个动作丢进 job 线程**——那会变成随机崩 Max。
   代价是导入期间界面会短暂无响应，与 Max 自身的导入行为一致，可接受。

2. **不接受任意路径**。如果这个入口变成「给个路径我就 import」，它就成了
   任意文件读取 + 任意内容进场景的接口，违背 ``docs/03-architecture.md``
   「不得把文件接收协议扩成任意脚本执行接口」。所以只认本项目导出目录下的文件；
   确实需要别的来源时，用 ``TRIPOMAXAI_IMPORT_ROOTS`` 显式追加受信根，
   而不是让前端传路径。
"""
from __future__ import annotations

import os
import shutil
import stat
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from ...artifacts import FILES, MODELS, safe_relative
from .studio_link import resolve_data_root

MAX_FILE = 512 * 1024 * 1024
MAX_TOTAL = 2 * 1024 * 1024 * 1024
MAX_ENTRIES = 1000


class MaxImportError(Exception):
    """导入失败。``code`` 已是契约错误码。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# ---- 路径白名单 ----------------------------------------------------


def _staging_root() -> Path:
    """非 ASCII 环境下的导入暂存根（默认 ``%LOCALAPPDATA%\\TripoMaxAI\\imports``）。"""
    override = os.environ.get("TRIPOMAXAI_IMPORT_STAGING", "").strip()
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "C:\\Windows\\Temp"
    return Path(base) / "TripoMaxAI" / "imports"


def allowed_roots() -> List[Path]:
    roots = [resolve_data_root() / "studio_tasks", _staging_root()]
    extra = os.environ.get("TRIPOMAXAI_IMPORT_ROOTS", "").strip()
    if extra:
        roots.extend(Path(item) for item in extra.split(os.pathsep) if item.strip())
    return roots


def _resolve_allowed(source: str) -> Path:
    if not isinstance(source, str) or not source.strip():
        raise MaxImportError("E_BAD_PAYLOAD", "缺少本地文件路径")
    path = Path(source)
    try:
        resolved = path.resolve(strict=True)
    except OSError:
        raise MaxImportError("E_BAD_PAYLOAD", "文件不存在：%s" % path.name) from None
    if not resolved.is_file():
        raise MaxImportError("E_BAD_PAYLOAD", "不是文件：%s" % resolved.name)
    for root in allowed_roots():
        try:
            resolved.relative_to(root.resolve())
        except (ValueError, OSError):
            continue
        return resolved
    raise MaxImportError(
        "E_BAD_PAYLOAD",
        "只允许导入本项目导出目录下的文件（拒绝任意路径导入）",
    )


# ---- ZIP 解包 ------------------------------------------------------

ASCII_HINT = (
    "解包目录必须位于纯英文（ASCII）路径：3ds Max 的 FBX 导入器在非 ASCII 路径下"
    "解不开内嵌贴图，模型会变成白模且不报错。请把插件或数据目录移到英文路径，"
    "或设置 TRIPOMAXAI_IMPORT_STAGING 指向一个 ASCII 目录"
)


def _ascii_unpack_target(source: Path) -> Path:
    """解包目录必须 ASCII。

    原版 Bridge 直接拒绝非 ASCII 缓存目录（core/model_loader.py:161），原因写得很
    清楚：Max 的 C++ FBX SDK 在非 ASCII 路径下解不出 ``<fbx>.fbm`` 里的贴图，
    结果是「导入成功但全白」，没有任何报错。资源目录不在 ASCII 路径下时改解到
    系统盘的暂存根，而不是让用户拿到一个白模。
    """
    preferred = source.parent / (source.stem + "_unpacked")
    if str(preferred).isascii():
        return preferred
    staging = _staging_root() / source.stem
    if not str(staging).isascii():
        raise MaxImportError("E_BAD_PAYLOAD", ASCII_HINT)
    return staging


def _stage_if_non_ascii(model: Path) -> Path:
    """直接把非 ASCII 目录下的模型（无 zip）复制到暂存根再导入。"""
    if str(model).isascii():
        return model
    staging = _staging_root() / ("direct-" + model.parent.name)
    if not str(staging).isascii():
        raise MaxImportError("E_BAD_PAYLOAD", ASCII_HINT)
    staging.mkdir(parents=True, exist_ok=True)
    target = staging / model.name
    # 同名同大小视为已复制过，避免重复搬 2GB 文件。
    if not (target.is_file() and target.stat().st_size == model.stat().st_size):
        shutil.copy2(model, target)
    sidecar = model.parent / (model.stem + ".fbm")
    if sidecar.is_dir():
        target_sidecar = staging / sidecar.name
        if not target_sidecar.is_dir():
            shutil.copytree(sidecar, target_sidecar)
    return target


def unpack_if_zip(source: Path) -> Path:
    """导出包是 ``texture_packaging: zip``，里面是 FBX + 贴图。解包并返回模型文件。

    复用 ``artifacts`` 的路径白名单与大小限制，不自己写一套（zip slip / 压缩炸弹
    都要防）。解包目录与 FBX 同级——Max 会把贴图解到 ``<fbx>.fbm``，不能事后删。
    同级目录不是 ASCII 时改解到暂存根：非 ASCII 路径下 Max 解不出贴图（见
    ``_ascii_unpack_target``）。
    """
    if source.suffix.lower() != ".zip":
        if source.suffix.lower() not in MODELS:
            raise MaxImportError("E_BAD_PAYLOAD", "不支持的文件类型：%s" % source.suffix)
        return _stage_if_non_ascii(source)
    target_dir = _ascii_unpack_target(source)
    model: Optional[Path] = None
    if target_dir.is_dir():
        # 解包过就直接找，避免重复展开同一份 2GB 内容。
        found = [p for p in target_dir.rglob("*") if p.suffix.lower() in MODELS]
        if found:
            return sorted(found, key=lambda p: (p.suffix.lower() != ".fbx", p.name))[0]
    target_dir.mkdir(parents=True, exist_ok=True)
    total = entries = 0
    seen = set()
    try:
        with zipfile.ZipFile(source) as archive:
            for item in archive.infolist():
                entries += 1
                if entries > MAX_ENTRIES:
                    raise MaxImportError("E_BAD_PAYLOAD", "压缩包文件数超过限制")
                relative = safe_relative(item.filename)
                key = relative.as_posix().casefold()
                if key in seen:
                    raise MaxImportError("E_BAD_PAYLOAD", "压缩包含重复路径")
                seen.add(key)
                if stat.S_ISLNK(item.external_attr >> 16):
                    raise MaxImportError("E_BAD_PAYLOAD", "压缩包含链接，已拒绝")
                if item.is_dir():
                    continue
                if relative.suffix.lower() not in FILES:
                    raise MaxImportError(
                        "E_BAD_PAYLOAD", "压缩包含不支持的文件：%s" % relative.suffix
                    )
                if item.file_size > MAX_FILE:
                    raise MaxImportError("E_BAD_PAYLOAD", "压缩包内单文件过大")
                total += item.file_size
                if total > MAX_TOTAL:
                    raise MaxImportError("E_BAD_PAYLOAD", "压缩包展开总量过大")
                out = target_dir / relative
                out.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, out.open("wb") as dst:
                    written = 0
                    for chunk in iter(lambda: src.read(1024 * 1024), b""):
                        written += len(chunk)
                        if written > item.file_size or written > MAX_FILE:
                            raise MaxImportError("E_BAD_PAYLOAD", "压缩包实际大小超出声明")
                        dst.write(chunk)
                if relative.suffix.lower() in MODELS:
                    # .fbx 优先：obj/stl 丢材质，有 fbx 就不该退回它们。
                    if model is None or relative.suffix.lower() == ".fbx":
                        model = out
    except zipfile.BadZipFile:
        raise MaxImportError("E_BAD_PAYLOAD", "导出包不是有效压缩文件") from None
    except MaxImportError:
        raise
    except BaseException as exc:  # noqa: BLE001 - safe_relative 抛的是 WorkflowError
        raise MaxImportError("E_BAD_PAYLOAD", "导出包结构不被接受：%s" % str(exc)[:200]) from None
    if model is None:
        raise MaxImportError("E_BAD_PAYLOAD", "导出包里没有可导入的模型文件")
    return model


# ---- Max 侧 --------------------------------------------------------

_fallback_host: Any = None


def _host() -> Any:
    """优先复用插件已注册的 host（共享 scene_epoch 与场景回调）。"""
    global _fallback_host
    try:
        from ... import bootstrap

        host = getattr(bootstrap, "_host", None)
        if host is not None:
            return host
    except BaseException:
        pass
    if _fallback_host is None:
        from ...host import MaxHost

        _fallback_host = MaxHost()
    return _fallback_host


def import_model(source: str, animation: bool = False) -> Dict[str, Any]:
    """把一份导出结果导入当前场景。必须在主线程调用。"""
    path = _resolve_allowed(source)
    model = unpack_if_zip(path)
    host = _host()
    try:
        result = host.import_model(model, host.scene_epoch, animation=bool(animation))
    except BaseException as exc:  # noqa: BLE001 - 统一折成契约错误
        detail = str(exc).strip() or exc.__class__.__name__
        raise MaxImportError("E_IMPORT_FAILED", "导入 Max 失败：%s" % detail[:300]) from None
    handles = result.get("handles") or []
    return {
        "path": str(model),
        "source": str(path),
        "handles": handles,
        "names": result.get("names") or [],
        "objectCount": len(handles),
        "animation": bool(animation),
    }
