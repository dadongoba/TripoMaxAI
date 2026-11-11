from pathlib import Path
import json, shutil
root=Path(r'E:\AIPJ\TripoMaxAI')
src=root/'src/tripo_max_ai'
backup=root/'backups/0.2.3-before-model-catalog'
for rel in ['generation_tasks.py','ui/creation.py','ui/help.py','__init__.py']:
    dest=backup/rel; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src/rel,dest)
def write(rel,text):
    (src/rel).write_text(text,encoding='utf-8')
def edit(rel,old,new):
    p=src/rel; text=p.read_text(encoding='utf-8')
    if old not in text: raise RuntimeError('Missing replacement: '+rel+' '+old[:70])
    p.write_text(text.replace(old,new),encoding='utf-8')
write('model_catalog.py','''"""Explicit model snapshots and capability gates; no network or account access."""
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
    if settings.get("texture_quality") == "fast" and settings.get("texture_version") != "v3.5-20260815":
        raise WorkflowError("快速贴图质量需要贴图 v3.5")
    return info
''')
write('generation_v3.py','''"""H3 / P creation through official v3 endpoints, retaining legacy H2 jobs."""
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
''')
edit('generation_tasks.py','from .account import resolve_credential','from .account import resolve_credential\nfrom .generation_v3 import GenerationV3Client\nfrom .model_catalog import model_info')
edit('generation_tasks.py','        return self.CLIENT(credential)','        client_type = self.CLIENT\n        if client_type is GenerationClient and record is not None and record.get("api_version", "v2") == "v3":\n            client_type = GenerationV3Client\n        return client_type(credential)')
edit('generation_tasks.py','                  "prompt": prompt, "images": images, "settings": settings,','                  "prompt": prompt, "images": images, "settings": settings,\n                  "api_version": "v3" if mode == "views" else model_info(settings.get("model_version", "v2.5-20250123"))["api"],')
edit('generation_tasks.py','consumed_credit=data.get("consumed_credit"))','consumed_credit=data.get("credits_consumed", data.get("consumed_credit")),\n                      error=data.get("error_message", ""))')
edit('generation_tasks.py','                 "parent": task, "status": "submitting",','                 "api_version": record.get("api_version", "v2"), "settings": record.get("settings", {}),\n                 "parent": task, "status": "submitting",')
edit('generation_tasks.py','            views = output.get("generate_multiview_image") or {}','            views = output if record.get("api_version") == "v3" else output.get("generate_multiview_image") or {}')
edit('generation_tasks.py','for name in ("pbr_model", "model", "base_model"):','for name in ("model_url", "pbr_model", "model", "base_model"):')
edit('ui/creation.py','from ..generation import VIEWS, MODEL_VERSION','from ..generation import VIEWS\nfrom ..model_catalog import MODELS, model_info, face_bounds, validate_settings')
edit('ui/creation.py','        self.version.addItem("H2 · v2.5-20250123", MODEL_VERSION)\n        self.version.addItem("H2 · v2.0-20240919", "v2.0-20240919")','        for version, info in MODELS.items():\n            self.version.addItem(info["label"], version)')
edit('ui/creation.py','        form.addWidget(self.options)','''        self.advanced_rows = {}
        def option(key, label, widget, topic):
            row = help_row(widget, topic)
            options.addRow(label, row)
            self.advanced_rows[key] = (row, options.labelForField(row))
        self.quad = QtWidgets.QCheckBox("四边面网格")
        option("quad", "拓扑", self.quad, "create_topology")
        self.geometry_quality = QtWidgets.QComboBox()
        for label, value in (("标准", "standard"), ("超清", "detailed")):
            self.geometry_quality.addItem(label, value)
        option("geometry_quality", "几何质量", self.geometry_quality, "create_geometry")
        self.smart_low_poly = QtWidgets.QCheckBox("智能低模拓扑")
        option("smart_low_poly", "低模", self.smart_low_poly, "create_topology")
        self.generate_parts = QtWidgets.QCheckBox("分部件生成")
        option("generate_parts", "部件", self.generate_parts, "create_parts")
        self.texture_version = QtWidgets.QComboBox()
        for label, value in (("纹理 v3.0", "v3.0-20250812"), ("纹理 v3.5", "v3.5-20260815")):
            self.texture_version.addItem(label, value)
        option("texture_version", "贴图版本", self.texture_version, "texture_options")
        self.texture_quality = QtWidgets.QComboBox()
        for label, value in (("标准", "standard"), ("快速（v3.5）", "fast"), ("精细", "detailed"), ("8K", "extreme")):
            self.texture_quality.addItem(label, value)
        option("texture_quality", "贴图质量", self.texture_quality, "texture_options")
        self.delight = QtWidgets.QCheckBox("参考图去光照")
        self.delight.setChecked(True)
        option("delight", "光照", self.delight, "texture_options")
        self.auto_size = QtWidgets.QCheckBox("真实尺寸")
        option("auto_size", "尺寸", self.auto_size, "create_size_uv")
        self.export_uv = QtWidgets.QCheckBox("生成 UV")
        self.export_uv.setChecked(True)
        option("export_uv", "UV", self.export_uv, "create_size_uv")
        for widget in (self.version, self.geometry_quality, self.texture_version, self.texture_quality):
            widget.currentIndexChanged.connect(self._model_changed)
        for widget in (self.quad, self.smart_low_poly, self.generate_parts, self.texture, self.pbr):
            widget.toggled.connect(self._model_changed)
        form.addWidget(self.options)''')
edit('ui/creation.py','        self._mode_changed()\n','        self._mode_changed()\n        self._model_changed()\n')
insert='''    def _settings(self):
        info = model_info(self.version.currentData())
        advanced = info["api"] == "v3"
        h3 = info["family"] == "H"
        return {"model_version": self.version.currentData(), "texture": self.texture.isChecked(),
                "pbr": self.pbr.isChecked(), "face_limit": self.face_limit.value(),
                "negative_prompt": self.negative.text(),
                "quad": self.quad.isChecked() if info["family"] in {"H", "P2"} else False,
                "geometry_quality": self.geometry_quality.currentData() if h3 else "standard",
                "smart_low_poly": self.smart_low_poly.isChecked() if h3 else False,
                "generate_parts": self.generate_parts.isChecked() if h3 else False,
                "texture_version": self.texture_version.currentData() if advanced else "v2.5-20250123",
                "texture_quality": self.texture_quality.currentData() if advanced else "standard",
                "delight": self.delight.isChecked(), "auto_size": self.auto_size.isChecked() if advanced else False,
                "export_uv": self.export_uv.isChecked() if advanced else True}

    def _model_changed(self, *_):
        info = model_info(self.version.currentData())
        advanced = info["api"] == "v3"
        h3 = info["family"] == "H"
        visible = {"quad": info["family"] in {"H", "P2"}, "geometry_quality": h3,
                   "smart_low_poly": h3, "generate_parts": h3,
                   "texture_version": advanced, "texture_quality": advanced,
                   "delight": advanced and self.texture_version.currentData() == "v3.5-20260815",
                   "auto_size": advanced, "export_uv": advanced}
        for key, (row, label) in self.advanced_rows.items():
            row.setVisible(visible[key])
            if label is not None:
                label.setVisible(visible[key])
        settings = self._settings()
        lower, upper = face_bounds(self.version.currentData(), settings)
        # Reset a previously selected incompatible budget to adaptive, never clamp it silently.
        previous = self.face_limit.value()
        self.face_limit.setMaximum(upper)
        if previous and not lower <= previous <= upper:
            self.face_limit.setValue(0)
        for widget in (self.texture_version, self.texture_quality, self.delight):
            widget.setEnabled(self.texture.isChecked())

'''
edit('ui/creation.py','    def _show_image(self, view, path):',insert+'    def _show_image(self, view, path):')
edit('ui/creation.py','        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择参考图", "", "图片 (*.png *.jpg *.jpeg *.webp)")','        filters = "图片 (*.png *.jpg *.jpeg)" if model_info(self.version.currentData())["api"] == "v3" or self.mode.currentData() == "views" else "图片 (*.png *.jpg *.jpeg *.webp)"\n        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择参考图", "", filters)')
edit('ui/creation.py','        operation = self.service.new_operation(Feature.CREATE, prompt)','        settings = self._settings()\n        if mode != "views":\n            validate_settings(settings)\n        operation = self.service.new_operation(Feature.CREATE, prompt)')
edit('ui/creation.py','        settings = {"model_version": self.version.currentData(), "texture": self.texture.isChecked(),\n                    "pbr": self.pbr.isChecked(), "face_limit": self.face_limit.value(), "negative_prompt": self.negative.text()}\n','')
# Preserve original help artwork and alignment. Explanations remain click-only.
p=src/'ui/help.py'; text=p.read_text(encoding='utf-8')
a=text.index('    "model_version":'); b=text.index('\n',a)
text=text[:a]+'''    "model_version": ("模型版本", "H3.1 / H3.0 用于高精度生成；P2 Preview / P1 用于低面数资产。P2 支持原生四边面，P1 不支持。保留 H2 历史版本。\\n\\nH3 与 P 使用 v3 API，并显式提交完整模型版本；H2 使用原接口。文生、图生和多视图均按所选版本提交；单图生成四视图是独立图像任务，不选择几何模型。任务保存版本与区域，切换不会改变旧任务。"),'''+text[b:]
a=text.index('    "face_limit":'); b=text.index('\n',a)
text=text[:a]+'''    "face_limit": ("目标面数", "0 为自适应。P1：50–20,000；P2 三角面：48–50,000，四边面：48–25,000。\\n\\nH3.1 标准最高 150 万、超清最高 200 万；H3.0 标准最高 100 万、超清最高 200 万。H3 四边面最高 15 万。智能低模三角面 500–20,000，四边面 500–10,000。\\n\\n切换后不兼容的已有面数会重置为自适应；其它超出范围的输入在提交前提示。最终面数以服务输出为准。"),
    "create_topology": ("拓扑", "H3 与 P2 支持四边面输出，P1 不支持。H3 四边面输出 FBX，未指定面数时服务默认 10,000 面。P2 为 Preview，四边面预算 48–25,000。\\n\\n智能低模仅限 H3，用于干净的低面数拓扑，与 P 系列原生低面数生成分别管理。高级选项会影响额度消耗。"),
    "create_geometry": ("几何质量", "仅 H3 提供标准 / 超清几何选项。超清提高几何细节和面数上限，并额外消耗额度。P 系列不提交此参数。"),
    "create_parts": ("分部件生成", "仅 H3 支持。启用前请关闭生成贴图、PBR、四边面和智能低模。参数冲突会在提交前提示，不会自动替你关闭其它选项。返回部件布局以服务结果为准。"),
    "create_size_uv": ("真实尺寸与 UV", "真实尺寸请求服务按米输出。生成 UV 控制创建阶段的 UV 展开。后续仍可在展UV页面处理模型。\\n\\n导入后的场景尺寸需要在 Max 中按当前单位检查；不会自动修改场景全局单位。"),'''+text[b:]
text=text.replace('支持 PNG、JPEG、WEBP，每张不超过 10 MB。','H3 / P 直接上传使用 PNG / JPEG，每张不超过 20 MB；WEBP 请先另存 PNG。H2 支持 PNG / JPEG / WEBP，每张不超过 10 MB。')
p.write_text(text,encoding='utf-8')
for rel in ['src/tripo_max_ai/__init__.py','scripts/build_bundle.py','README.md','RUNNING.md']:
    p=root/rel; p.write_text(p.read_text(encoding='utf-8').replace('0.2.3','0.2.4'),encoding='utf-8')
p=root/'PROJECT.json'; data=json.loads(p.read_text(encoding='utf-8')); data.update(sourceVersion='0.2.4',implementationVersion='0.2.4',latestSourceLoadedInMax=False,generationModels=list(__import__('ast').literal_eval('{}')))
data['generationModels']=['v3.1-20260211','P2-20260801','v3.0-20250812','P1-20260311','v2.5-20250123','v2.0-20240919']
data['generationApiVersions']=['v3','v2']; data['generationCloudValidated']=False; data['sourceSyntaxChecked']=False
p.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
p=root/'RUNNING.md'; text=p.read_text(encoding='utf-8'); text=text.replace('## Tripo Studio','''创建版本新增 H3.1（默认）、H3.0、P2 Preview、P1；H2 保留旧接口。H3 与 P 使用 v3 的生成、查询及 Max 预设 FBX 转换，历史任务按其原接口继续查询。

四边面、H3 超清几何、智能低模、分部件、独立贴图版本与质量、去光照、真实尺寸和生成 UV 随模型能力显示。参数不兼容会在提交前提示；面数上限随版本与拓扑变化。P 系列不提交 H3 专用参数。H3 / P 上传使用 PNG/JPEG，每张最多 20 MB。

## Tripo Studio'''); p.write_text(text,encoding='utf-8')
print('Updated independent project source to 0.2.4; no Max or cloud execution.')
