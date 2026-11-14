"""3ds Max adapter. Every runtime access is guarded by the owning main thread."""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

from .artifacts import file_hash
from .domain import Target, WorkflowError, StaleTarget, canonical

# 3ds Max build 号：26000 = 2024，27000 = 2025（见原版 utils/version_compat.py）。
MIN_MAX_BUILD = 26000
MAX_MAX_BUILD = 26999


def check_max_build(build: int) -> None:
    """显式版本闸门。

    2025+ 不是「还没测」，而是**已知不可用**：Max 2025 起 ``menuMan`` 变成静默
    stub（调用不报错、菜单不出现），而 ``menu_persistence`` 只有 menuMan 后端。
    宁可安装时就明确拒绝，也不要让用户拿到一个「装成功但打不开面板」的插件。
    补上 CUI 菜单后端（``#cuiRegisterMenus`` + CuiMenuMgr）后才能放开上限。
    """
    if build < MIN_MAX_BUILD:
        raise WorkflowError(
            "TripoMaxAI 当前要求 3ds Max 2024（build %d）或更新版本" % MIN_MAX_BUILD
        )
    if build > MAX_MAX_BUILD:
        raise WorkflowError(
            "TripoMaxAI 目前只支持 3ds Max 2024：build %d 需要 CUI 菜单后端，尚未实现。"
            "请不要在这个版本上使用本插件" % build
        )


class MaxHost:
    def __init__(self):
        if threading.current_thread() is not threading.main_thread():
            raise WorkflowError("MaxHost 必须在主线程创建")
        import pymxs
        self.pymxs, self.rt = pymxs, pymxs.runtime
        self.owner = threading.get_ident()
        self.scene_epoch = uuid.uuid4().hex
        self.callback_id = self.rt.name("TripoMaxAI_SceneEpoch")
        self._callbacks = []
        self._subscribe()
        version = int(self.rt.maxVersion()[0])
        if sys.version_info < (3, 10):
            self.close()
            raise WorkflowError(
                "TripoMaxAI 要求 Python 3.10 或更新版本（当前 %s）" % sys.version.split()[0]
            )
        try:
            check_max_build(version)
        except WorkflowError:
            self.close()
            raise
        self.info = {"maxBuild": version, "python": sys.version.split()[0], "sceneCallbacks": list(self._callbacks)}

    def assert_main(self):
        if threading.get_ident() != self.owner:
            raise WorkflowError("禁止在后台线程访问 Max 场景")

    def _subscribe(self):
        def change_scene():
            self.scene_epoch = uuid.uuid4().hex
        self._scene_callback = change_scene
        for event in ("filePreOpen", "systemPreReset", "systemPreNew"):
            try:
                self.rt.callbacks.addScript(self.rt.name(event), change_scene, id=self.callback_id, persistent=False)
                self._callbacks.append(event)
            except Exception:
                self.close()
                raise WorkflowError("无法注册场景生命周期，暂不允许异步应用: " + event)

    def close(self):
        self.assert_main()
        self.rt.callbacks.removeScripts(id=self.callback_id)

    def _nodes(self, handles):
        self.assert_main()
        by_handle = {int(self.rt.getHandleByAnim(n)): n for n in self.rt.objects}
        try:
            return [by_handle[int(handle)] for handle in handles]
        except KeyError:
            raise StaleTarget("原目标已删除") from None

    def _material(self, material, visited=None):
        if material is None:
            return None
        visited = visited if visited is not None else set()
        handle = int(self.rt.getHandleByAnim(material))
        if handle in visited:
            return {"reference": handle}
        if len(visited) > 128:
            raise WorkflowError("材质结构过于复杂，未完成输入指纹")
        visited.add(handle)
        result = {"class": str(self.rt.classOf(material)), "name": str(getattr(material, "name", ""))}
        for prop in ("base_color", "metalness", "roughness", "opacity", "diffuse", "base_color_map", "roughness_map", "metalness_map", "bump_map", "normal_map", "diffuseMap", "filename"):
            if not hasattr(material, prop):
                continue
            value = getattr(material, prop)
            if value is None:
                result[prop] = None
            elif prop.endswith(("_map", "Map")):
                result[prop] = self._material(value, visited)
            elif prop == "filename":
                path = Path(str(value))
                result[prop] = str(path)
                result["fileHash"] = file_hash(path) if path.is_file() else "missing"
            elif isinstance(value, (str, bool, int, float)):
                result[prop] = value
            else:
                result[prop] = str(value)
        try:
            result["subMaterials"] = [self._material(self.rt.getSubMtl(material, i), visited) for i in range(1, int(self.rt.getNumSubMtls(material)) + 1)]
        except RuntimeError:
            pass
        return result

    def fingerprint(self, nodes):
        self.assert_main()
        digest = hashlib.sha256()
        summary = []
        for node in nodes:
            mesh = self.rt.snapshotAsMesh(node)
            if mesh is None:
                raise WorkflowError("目标不是可导出的网格对象")
            vertices, faces = int(mesh.numverts), int(mesh.numfaces)
            if faces > 500_000 or vertices > 1_000_000:
                raise WorkflowError("本批快照最多支持每对象 50 万三角面")
            digest.update(canonical({"handle": int(self.rt.getHandleByAnim(node)), "transform": str(node.transform), "vertices": vertices, "faces": faces}).encode())
            for index in range(1, vertices + 1):
                value = self.rt.getVert(mesh, index)
                digest.update(canonical([float(value.x), float(value.y), float(value.z)]).encode())
            for index in range(1, faces + 1):
                face = self.rt.getFace(mesh, index)
                digest.update(canonical([int(face.x), int(face.y), int(face.z), int(self.rt.getFaceMatID(mesh, index))]).encode())
            channels = []
            for channel in range(1, int(self.rt.meshop.getNumMaps(mesh))):
                if not self.rt.meshop.getMapSupport(mesh, channel):
                    continue
                channels.append(channel)
                digest.update(str(channel).encode())
                for index in range(1, int(self.rt.meshop.getNumMapVerts(mesh, channel)) + 1):
                    uv = self.rt.meshop.getMapVert(mesh, channel, index)
                    digest.update(canonical([float(uv.x), float(uv.y), float(uv.z)]).encode())
                for index in range(1, int(self.rt.meshop.getNumMapFaces(mesh, channel)) + 1):
                    face = self.rt.meshop.getMapFace(mesh, channel, index)
                    digest.update(canonical([int(face.x), int(face.y), int(face.z)]).encode())
            material = self._material(node.material)
            digest.update(canonical(material).encode())
            summary.append({"name": str(node.name), "vertices": vertices, "triangles": faces, "uvChannels": channels})
        return digest.hexdigest(), summary

    def capture(self, existing=True):
        self.assert_main()
        if not existing:
            return Target(self.scene_epoch, kind="new_asset")
        nodes = list(self.rt.selection)
        if not nodes or len(nodes) > 32:
            raise WorkflowError("请选择 1–32 个明确的网格对象")
        nodes.sort(key=lambda node: int(self.rt.getHandleByAnim(node)))
        fingerprint, _ = self.fingerprint(nodes)
        return Target(self.scene_epoch, tuple(int(self.rt.getHandleByAnim(n)) for n in nodes), tuple(str(n.name) for n in nodes), fingerprint)

    def current_for(self, target):
        self.assert_main()
        if target.scene_epoch != self.scene_epoch:
            return Target(self.scene_epoch, kind=target.kind)
        if target.kind == "new_asset":
            return Target(self.scene_epoch, kind="new_asset")
        nodes = self._nodes(target.handles)
        fingerprint, _ = self.fingerprint(nodes)
        return Target(self.scene_epoch, target.handles, tuple(str(n.name) for n in nodes), fingerprint)

    @contextmanager
    def _fbx_settings(self, importing, parameters):
        get = self.rt.FBXImporterGetParam if importing else self.rt.FBXExporterGetParam
        set_value = self.rt.FBXImporterSetParam if importing else self.rt.FBXExporterSetParam
        old = {}
        try:
            for key, value in parameters.items():
                previous = get(key)
                if str(previous).lower() == "unsupplied":
                    raise WorkflowError("FBX 参数不受支持: " + key)
                old[key] = previous
                if str(set_value(key, value)).lower() == "unsupplied":
                    raise WorkflowError("无法设置 FBX 参数: " + key)
            yield
        finally:
            for key, previous in reversed(list(old.items())):
                set_value(key, previous)

    def export_snapshot(self, target, directory):
        self.assert_main()
        if self.current_for(target) != target:
            raise StaleTarget("输入已变化，请重新选择目标")
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=False)
        path = directory / "input.fbx"
        previous_selection = list(self.rt.selection)
        nodes = self._nodes(target.handles)
        try:
            self.rt.pluginManager.loadClass(self.rt.FBXEXP)
            with self._fbx_settings(False, {"Animation": False, "Cameras": False, "Lights": False, "EmbedTextures": True}):
                self.rt.select(nodes)
                result = self.rt.exportFile(str(path), self.rt.name("noPrompt"), selectedOnly=True, using=self.rt.FBXEXP)
                if result is False or not path.is_file() or not path.stat().st_size:
                    raise WorkflowError("Max 未生成有效 FBX 输入")
        finally:
            self.rt.select(previous_selection) if previous_selection else self.rt.clearSelection()
        if self.current_for(target) != target:
            raise StaleTarget("导出期间目标发生变化")
        _, summary = self.fingerprint(nodes)
        return {"path": str(path), "sha256": file_hash(path), "fingerprint": target.fingerprint, "objects": summary, "fingerprintCoverage": "evaluated_geometry_uv_basic_material_transform", "skeletonCompatibilityValidated": False}

    def import_model(self, path, scene_epoch, animation=False):
        self.assert_main()
        if scene_epoch != self.scene_epoch:
            raise StaleTarget("场景已切换，拒绝迟到导入")
        path = Path(path)
        if path.suffix.lower() not in {".fbx", ".obj", ".stl"} or not path.is_file():
            raise WorkflowError("不支持的模型文件")
        previous_selection = list(self.rt.selection)
        before = {int(self.rt.getHandleByAnim(n)) for n in self.rt.objects}
        try:
            if path.suffix.lower() == ".fbx":
                self.rt.pluginManager.loadClass(self.rt.FBXIMP)
                with self._fbx_settings(True, {"Mode": self.rt.name("create"), "Animation": bool(animation), "Cameras": False, "Lights": False}):
                    result = self.rt.importFile(str(path), self.rt.name("noPrompt"), using=self.rt.FBXIMP)
            else:
                importer = self.rt.ObjImp if path.suffix.lower() == ".obj" else self.rt.STLImp
                result = self.rt.importFile(str(path), self.rt.name("noPrompt"), using=importer)
            created = [n for n in self.rt.objects if int(self.rt.getHandleByAnim(n)) not in before]
            if result is False or not created:
                raise WorkflowError("导入器未创建有效对象")
            # Preserve the original Bridge PBR patcher unchanged.
            from .upstream_bridge.core.model_loader import ModelImporter
            ModelImporter._apply_pbr_textures(path, created)
            return {"handles": [int(self.rt.getHandleByAnim(n)) for n in created], "names": [str(n.name) for n in created], "path": str(path)}
        except Exception:
            added = [n for n in self.rt.objects if int(self.rt.getHandleByAnim(n)) not in before]
            if added:
                self.rt.delete(added)
            raise
        finally:
            self.rt.select(previous_selection) if previous_selection else self.rt.clearSelection()

    def select_handles(self, handles):
        self.assert_main()
        self.rt.select(self._nodes(handles))

    def _mesh_geometry(self, node):
        mesh = self.rt.snapshotAsMesh(node)
        if mesh is None:
            raise WorkflowError("对象不是可映射网格")
        vertices = []
        faces = []
        material_ids = []
        for index in range(1, int(mesh.numverts) + 1):
            point = self.rt.getVert(mesh, index)
            vertices.append((float(point.x), float(point.y), float(point.z)))
        for index in range(1, int(mesh.numfaces) + 1):
            face = self.rt.getFace(mesh, index)
            faces.append((int(face.x), int(face.y), int(face.z)))
            material_ids.append(int(self.rt.getFaceMatID(mesh, index)))
        return mesh, vertices, faces, material_ids

    def _uv_corners(self, mesh, channel=1):
        if not self.rt.meshop.getMapSupport(mesh, channel):
            raise WorkflowError("缺少 UV 通道 " + str(channel))
        result = []
        for index in range(1, int(mesh.numfaces) + 1):
            face = self.rt.meshop.getMapFace(mesh, channel, index)
            for vertex in (int(face.x), int(face.y), int(face.z)):
                point = self.rt.meshop.getMapVert(mesh, channel, vertex)
                result.append((round(float(point.x), 7), round(float(point.y), 7), round(float(point.z), 7)))
        return result

    def _material_supported(self, material, visited=None):
        if material is None:
            raise WorkflowError("结果没有可应用材质")
        visited = visited if visited is not None else set()
        handle = int(self.rt.getHandleByAnim(material))
        if handle in visited:
            return
        visited.add(handle)
        cls = str(self.rt.classOf(material))
        if cls == "Multimaterial":
            for index in range(1, int(self.rt.getNumSubMtls(material)) + 1):
                sub = self.rt.getSubMtl(material, index)
                if sub is not None:
                    self._material_supported(sub, visited)
        elif cls not in {"PhysicalMaterial", "StandardMaterial"}:
            raise WorkflowError("原对象材质应用目前支持 PhysicalMaterial / StandardMaterial / MultiMaterial；其它类型请使用结果分支")
        def inspect_maps(value):
            if value is None:
                return
            key = int(self.rt.getHandleByAnim(value))
            if key in visited:
                return
            visited.add(key)
            if str(self.rt.classOf(value)).lower() == "bitmaptexture":
                if int(value.coords.mapChannel) != 1:
                    raise WorkflowError("结果贴图使用了非 UV1 通道，需要单独映射")
            for index in range(1, int(self.rt.getNumSubTexmaps(value)) + 1):
                inspect_maps(self.rt.getSubTexmap(value, index))
        for index in range(1, int(self.rt.getNumSubTexmaps(material)) + 1):
            inspect_maps(self.rt.getSubTexmap(material, index))

    def apply_result_channels(self, target, source_handles, mode, transfer_uv=False):
        """Strict ordered face-corner proof, then reversible UV modifier/material copy."""
        self.assert_main()
        if self.current_for(target) != target:
            raise StaleTarget("原对象已变化，请重新准备输入")
        targets = self._nodes(target.handles)
        sources = [node for node in self._nodes(source_handles) if self.rt.isKindOf(node, self.rt.GeometryClass)]
        if len(targets) != 1 or len(sources) != 1:
            raise WorkflowError("原对象回写要求单个源网格对应单个结果网格；多对象请使用独立结果分支")
        node, source = targets[0], sources[0]
        original, original_vertices, original_faces, original_ids = self._mesh_geometry(node)
        returned, result_vertices, result_faces, result_ids = self._mesh_geometry(source)
        if len(original_vertices) != len(result_vertices) or original_faces != result_faces:
            raise WorkflowError("顶点/逐面角索引不一致，不能证明 UV 与材质映射；保留独立结果分支")
        scale = max((abs(v) for point in original_vertices for v in point), default=1.0)
        tolerance = max(1e-5, scale * 1e-6)
        if any(abs(a - b) > tolerance for left, right in zip(original_vertices, result_vertices) for a, b in zip(left, right)):
            raise WorkflowError("逐顶点几何不一致，拒绝回写原对象；可继续使用结果分支")
        uv = self._uv_corners(returned)
        if mode == "material":
            if original_ids != result_ids:
                raise WorkflowError("逐面材质槽 ID 不匹配，不能直接替换原对象材质")
            if not transfer_uv and self._uv_corners(original) != uv:
                raise WorkflowError("原对象与结果 UV 不一致；检查后选择同时应用结果 UV，或使用独立分支")
            self._material_supported(source.material)
        previous_material = node.material
        previous_modifiers = {int(self.rt.getHandleByAnim(modifier)) for modifier in node.modifiers}
        previous_transform = str(node.transform)
        try:
            with self.pymxs.undo(True, "TripoMaxAI Apply " + mode):
                if mode == "uv" or transfer_uv:
                    self.rt.ChannelInfo.CopyChannel(source, 3, 1)
                    self.rt.ChannelInfo.PasteChannel(node, 3, 1)
                    added = [modifier for modifier in node.modifiers if int(self.rt.getHandleByAnim(modifier)) not in previous_modifiers]
                    if len(added) != 1 or str(self.rt.classOf(added[0])) not in {"UVW_Mapping_Paste", "MapChannelPaste"}:
                        raise WorkflowError("Max 未添加预期的 UV 粘贴修改器")
                    added[0].name = "TripoMaxAI UV1"
                    current_mesh, vertices, faces, ids = self._mesh_geometry(node)
                    if vertices != original_vertices or faces != original_faces or ids != original_ids or str(node.transform) != previous_transform:
                        raise WorkflowError("粘贴 UV 改变了非 UV 数据，已拒绝本次应用")
                    if self._uv_corners(current_mesh) != uv:
                        raise WorkflowError("UV 面角校验失败，已拒绝本次应用")
                if mode == "material":
                    node.material = self.rt.copy(source.material)
                    try:
                        self.rt.showTextureMap(node.material, True)
                    except RuntimeError:
                        pass
            return {"mode": mode, "names": [str(node.name)], "handles": list(target.handles),
                    "uvChannel": 1, "materialCopied": mode == "material", "orderedCornerMappingValidated": True}
        except Exception:
            node.material = previous_material
            for modifier in list(node.modifiers):
                if int(self.rt.getHandleByAnim(modifier)) not in previous_modifiers:
                    self.rt.deleteModifier(node, modifier)
            raise
