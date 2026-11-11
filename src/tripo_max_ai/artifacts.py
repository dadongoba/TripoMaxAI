"""Bounded, persistent model bundles. No deletion API for imported content."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from .domain import WorkflowError, canonical


MODELS = {".fbx", ".obj", ".stl"}
FILES = MODELS | {".mtl", ".png", ".jpg", ".jpeg", ".tga", ".tif", ".tiff", ".bmp", ".exr"}


def file_hash(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def safe_relative(name):
    normalized = name.replace("\\", "/")
    parts = PurePosixPath(normalized).parts
    if not parts or normalized.startswith("/") or any(part in {"", ".", ".."} or ":" in part or part.endswith((".", " ")) for part in parts):
        raise WorkflowError("产物包含非法路径")
    for part in parts:
        if part.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *["COM" + str(i) for i in range(1, 10)], *["LPT" + str(i) for i in range(1, 10)]}:
            raise WorkflowError("产物包含 Windows 保留路径")
    return Path(*parts)


class ArtifactStore:
    def __init__(self, root, max_file=512 * 1024 * 1024, max_total=2 * 1024 * 1024 * 1024, max_entries=1000):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.max_file, self.max_total, self.max_entries = max_file, max_total, max_entries

    def _copy(self, source, destination):
        if source.is_symlink() or not source.is_file() or source.stat().st_size > self.max_file:
            raise WorkflowError("输入文件不存在、为链接或超过大小限制")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with source.open("rb") as src, destination.open("xb") as dst:
            total = 0
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                total += len(chunk)
                if total > self.max_file:
                    raise WorkflowError("文件增长超过大小限制")
                dst.write(chunk)

    def _extract(self, source, destination):
        seen, total, entries = set(), 0, 0
        with zipfile.ZipFile(source) as archive:
            for item in archive.infolist():
                entries += 1
                if entries > self.max_entries:
                    raise WorkflowError("压缩包文件数超过限制")
                relative = safe_relative(item.filename)
                key = relative.as_posix().casefold()
                if key in seen:
                    raise WorkflowError("压缩包存在重复或大小写冲突路径")
                seen.add(key)
                mode = item.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise WorkflowError("不接受压缩包链接")
                if item.is_dir():
                    continue
                if relative.suffix.lower() not in FILES:
                    raise WorkflowError("压缩包包含不支持的文件: " + relative.suffix)
                if item.file_size > self.max_file or (item.file_size > 1024 * 1024 and item.file_size > 200 * max(item.compress_size, 1)):
                    raise WorkflowError("压缩包展开超过资源限制")
                total += item.file_size
                if total > self.max_total:
                    raise WorkflowError("压缩包展开总大小超过限制")
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as src, target.open("xb") as dst:
                    actual = 0
                    for chunk in iter(lambda: src.read(1024 * 1024), b""):
                        actual += len(chunk)
                        if actual > item.file_size or actual > self.max_file:
                            raise WorkflowError("压缩包实际大小超出声明")
                        dst.write(chunk)

    def ingest(self, source, selected_model=None):
        source = Path(source).resolve()
        if not source.is_file() or source.stat().st_size > self.max_file:
            raise WorkflowError("输入文件不存在或超过大小限制")
        suffix = source.suffix.lower()
        if suffix not in MODELS | {".zip"}:
            raise WorkflowError("仅支持 FBX、OBJ、STL 或含模型与贴图的 ZIP")
        scratch = Path(tempfile.mkdtemp(prefix="incoming-", dir=self.root))
        try:
            content = scratch / "content"
            content.mkdir()
            if suffix == ".zip":
                self._extract(source, content)
            else:
                if not source.name.isascii():
                    raise WorkflowError("单文件请先使用 ASCII 文件名或将完整资产打包为 ZIP")
                self._copy(source, content / source.name)
                sidecar = source.parent / (source.stem + ".fbm")
                copied_entries, copied_bytes = 1, source.stat().st_size
                if sidecar.is_dir():
                    for path in sidecar.rglob("*"):
                        if path.is_file() and path.suffix.lower() in FILES:
                            copied_entries += 1
                            copied_bytes += path.stat().st_size
                            if copied_entries > self.max_entries or copied_bytes > self.max_total:
                                raise WorkflowError("FBX 贴图包超过资源限制")
                            self._copy(path, content / sidecar.name / path.relative_to(sidecar))
                if suffix == ".obj" and source.with_suffix(".mtl").exists():
                    raise WorkflowError("OBJ+MTL 请连同贴图打包为 ZIP，避免遗漏外部引用")
            models = sorted(p.relative_to(content).as_posix() for p in content.rglob("*") if p.suffix.lower() in MODELS and p.is_file())
            if selected_model is None and len(models) != 1:
                raise WorkflowError("产物必须明确选择一个模型；检测到 " + str(len(models)) + " 个模型")
            chosen = selected_model or models[0]
            if chosen not in models:
                raise WorkflowError("所选模型不在产物包内")
            records = []
            total = 0
            for path in sorted(content.rglob("*")):
                if path.is_file():
                    total += path.stat().st_size
                    records.append({"path": path.relative_to(content).as_posix(), "bytes": path.stat().st_size, "sha256": file_hash(path)})
            if total > self.max_total or len(records) > self.max_entries:
                raise WorkflowError("资产包超过资源限制")
            fingerprint = hashlib.sha256(canonical({"files": records, "model": chosen}).encode()).hexdigest()
            target = self.root / fingerprint
            if not target.exists():
                os.replace(scratch, target)
            else:
                shutil.rmtree(scratch)
            manifest = {"fingerprint": fingerprint, "model": chosen, "files": records}
            manifest_path = target / "manifest.json"
            if not manifest_path.exists():
                manifest_path.write_text(canonical(manifest), encoding="utf-8")
            self.verify(fingerprint)
            return {"fingerprint": fingerprint, "manifest": str(manifest_path), "model_path": str(target / "content" / chosen), "files": records}
        finally:
            if scratch.exists():
                shutil.rmtree(scratch)

    def verify(self, fingerprint):
        if not re.fullmatch(r"[a-f0-9]{64}", fingerprint):
            raise WorkflowError("无效资产标识")
        directory = self.root / fingerprint
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        for item in manifest["files"]:
            path = directory / "content" / safe_relative(item["path"])
            if not path.is_file() or path.stat().st_size != item["bytes"] or file_hash(path) != item["sha256"]:
                raise WorkflowError("资产文件缺失或内容已改变")
        return manifest
