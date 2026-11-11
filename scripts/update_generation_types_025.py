from pathlib import Path
import shutil
root=Path(r'E:\AIPJ\TripoMaxAI'); src=root/'src/tripo_max_ai'; backup=root/'backups/0.2.4-before-generation-types'
for rel in ['ui/creation.py','ui/help.py','ui/style.py','generation_tasks.py']:
    dst=backup/rel; dst.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src/rel,dst)
def edit(rel,old,new):
    p=src/rel; text=p.read_text(encoding='utf-8')
    if old not in text: raise RuntimeError('Missing '+rel+' '+old[:60])
    p.write_text(text.replace(old,new),encoding='utf-8')
(src/'image_generation.py').write_text('''"""Tripo image tasks. Uses shared region settings; never generates on selection."""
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
        if model.startswith("chat_image_2"):
            body["quality"] = settings.get("image_quality", "low")
        if "2.5" in model:
            body["background"] = settings.get("image_background", "auto")
        if mode == "edit_image":
            body["input"] = self.upload(images["front"], image=True)
        return self.submit("/generation/" + ("text-to-image" if mode == "text_image" else "image-to-image"), body)
''',encoding='utf-8')
edit('generation_tasks.py','from .model_catalog import model_info','from .model_catalog import model_info\nfrom .image_generation import ImageGenerationClient, IMAGE_MODES')
edit('generation_tasks.py','        return client_type(credential)','        if self.CLIENT is GenerationClient and record is not None and record.get("mode") in IMAGE_MODES and record.get("api_version") == "v3":\n            client_type = ImageGenerationClient\n        return client_type(credential)')
edit('generation_tasks.py','    def submit(self, key, operation_id, mode, prompt, images, settings):\n        record =','''    def submit(self, key, operation_id, mode, prompt, images, settings):
        category = settings.get("generation_type")
        if category == "image" and mode not in IMAGE_MODES:
            raise WorkflowError("生成图片不能提交模型任务")
        if category in {"H", "P"}:
            family = model_info(settings.get("model_version"))["family"]
            if mode not in {"text", "image", "multiview"} or (family.startswith("P")) != (category == "P"):
                raise WorkflowError("生成类型与模型系列不一致，请重新选择")
        record =''')
edit('generation_tasks.py','"api_version": "v3" if mode == "views" else','"api_version": "v3" if mode in IMAGE_MODES else')
edit('generation_tasks.py','if record["status"] != "success" or record["mode"] == "views":','if record["status"] != "success" or record["mode"] in IMAGE_MODES:')
edit('generation_tasks.py','        candidates = []','''        if record["mode"] in {"text_image", "edit_image"}:
            url = output.get("generated_image_url")
            if not isinstance(url, str):
                raise WorkflowError("服务未返回生成图片地址，请核对平台结果")
            suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
            if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
                raise WorkflowError("服务返回了无法识别的图片格式")
            local = download_file(url, folder / ("image" + suffix), 40 * 1024 * 1024)
            record.update(status="success", progress=100, generated_image=str(local), local=str(local))
            return self._save(record)
        candidates = []''')
edit('ui/creation.py','from ..generation_tasks import GenerationTasks','from ..generation_tasks import GenerationTasks\nfrom ..image_generation import IMAGE_MODELS, IMAGE_MODES, validate_image_settings')
edit('ui/creation.py','        self.images = {}','        self._category_versions = {"H": "v3.1-20260211", "P": "P2-20260801"}\n        self._category_modes = {"H": "image", "P": "image", "image": "text_image"}\n        self._active_category = "H"\n        self.images = {}',)
edit('ui/creation.py','        self.mode = QtWidgets.QComboBox()\n        for label, value in (("文生模型", "text"), ("图生模型", "image"), ("多视图生成模型", "multiview"), ("单图生成四视图", "views")):\n            self.mode.addItem(label, value)\n        self.mode.currentIndexChanged.connect(self._mode_changed)\n        form.addWidget(help_row(self.mode, lambda: "create_" + self.mode.currentData()))','''        self.category = QtWidgets.QTabBar()
        self.category.setObjectName("TripoGenerationTypes")
        self.category.setExpanding(True)
        self.category.setDrawBase(False)
        self.category.setUsesScrollButtons(True)
        for label, value in (("高精度模型", "H"), ("智能拓扑网格", "P"), ("生成图片", "image")):
            index = self.category.addTab(label)
            self.category.setTabData(index, value)
        form.addWidget(help_row(self.category, "generation_types"))
        self.mode = QtWidgets.QComboBox()
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.mode_row = help_row(self.mode, lambda: "create_" + (self.mode.currentData() or "image"))
        form.addWidget(self.mode_row)''')
edit('ui/creation.py','        self.prompt.setFixedHeight(88)','        self.prompt.setFixedHeight(100)')
edit('ui/creation.py','            preview.setMinimumHeight(72)','            preview.setMinimumHeight(132)\n            preview.setObjectName("TripoReferencePreview")')
edit('ui/creation.py','        self.options = QtWidgets.QWidget()','''        self.image_options = QtWidgets.QGroupBox("图片设置")
        image_form = QtWidgets.QFormLayout(self.image_options)
        self.image_model = QtWidgets.QComboBox()
        image_form.addRow("图片模型", help_row(self.image_model, "image_options"))
        self.image_size = QtWidgets.QComboBox()
        image_form.addRow("尺寸", help_row(self.image_size, "image_options"))
        self.image_quality = QtWidgets.QComboBox()
        self.image_quality_row = help_row(self.image_quality, "image_options")
        image_form.addRow("质量", self.image_quality_row)
        self.image_quality_label = image_form.labelForField(self.image_quality_row)
        self.image_background = QtWidgets.QComboBox()
        for label, value in (("自动", "auto"), ("不透明", "opaque"), ("透明", "transparent")):
            self.image_background.addItem(label, value)
        self.image_background_row = help_row(self.image_background, "image_options")
        image_form.addRow("背景", self.image_background_row)
        self.image_background_label = image_form.labelForField(self.image_background_row)
        self.image_model.currentIndexChanged.connect(self._image_model_changed)
        form.addWidget(self.image_options)
        self.options = QtWidgets.QGroupBox("模型设置")''')
edit('ui/creation.py','        self.smart_low_poly = QtWidgets.QCheckBox("智能低模拓扑")','        self.smart_low_poly = QtWidgets.QCheckBox("H 系列低模优化")')
edit('ui/creation.py','        form.addWidget(help_heading("任务与结果", "tasks"))','''        self.submit_button.setMinimumHeight(40)
        form.addWidget(help_heading("任务与结果", "tasks"))
        self.image_result_box = QtWidgets.QGroupBox("图片结果")
        result_layout = QtWidgets.QVBoxLayout(self.image_result_box)
        self.result_previews = []
        previews = QtWidgets.QGridLayout()
        for index in range(4):
            preview = self._label("")
            preview.setAlignment(QtCore.Qt.AlignCenter)
            preview.setMinimumHeight(100)
            previews.addWidget(preview, index // 2, index % 2)
            self.result_previews.append(preview)
        result_layout.addLayout(previews)
        use_row = QtWidgets.QHBoxLayout()
        use_row.addWidget(self._button("用于高精度模型", lambda: self.use_image_result("H")))
        use_row.addWidget(self._button("用于智能拓扑网格", lambda: self.use_image_result("P")))
        result_layout.addLayout(use_row)
        form.addWidget(self.image_result_box)
        self.image_result_box.hide()''')
edit('ui/creation.py','        self._mode_changed()\n        self._model_changed()','        self.category.currentChanged.connect(self._category_changed)\n        self._category_changed()')
start='    def _mode_changed(self, *_):'
p=src/'ui/creation.py';text=p.read_text(encoding='utf-8'); a=text.index(start);b=text.index('    def _settings(self):',a)
text=text[:a]+'''    def _category_changed(self, *_):
        if self.mode.currentData():
            self._category_modes[self._active_category] = self.mode.currentData()
        if self.version.currentData() and self._active_category in {"H", "P"}:
            self._category_versions[self._active_category] = self.version.currentData()
        category = self.category.tabData(self.category.currentIndex())
        self._active_category = category
        self.mode.blockSignals(True)
        self.mode.clear()
        choices = (("文生图", "text_image"), ("图生图", "edit_image"), ("单图生成四视图", "views")) if category == "image" else (("图生模型", "image"), ("文生模型", "text"), ("多视图生成模型", "multiview"))
        for label, value in choices:
            self.mode.addItem(label, value)
        self.mode.setCurrentIndex(max(0, self.mode.findData(self._category_modes[category])))
        self.mode.blockSignals(False)
        self.version.blockSignals(True)
        self.version.clear()
        family = category if category != "image" else "H"
        for version, info in MODELS.items():
            if (info["family"].startswith("P")) == (family == "P"):
                self.version.addItem(info["label"], version)
        self.version.setCurrentIndex(max(0, self.version.findData(self._category_versions[family])))
        self.version.blockSignals(False)
        self._mode_changed()
        self._model_changed()

    def _mode_changed(self, *_):
        mode = self.mode.currentData()
        if mode is None:
            return
        is_image = self._active_category == "image"
        self._category_modes[self._active_category] = mode
        text = mode in {"text", "text_image", "edit_image"}
        self.prompt.setVisible(text)
        self.prompt.setPlaceholderText("描述要生成的图片…" if mode == "text_image" else "描述对参考图的编辑要求…" if mode == "edit_image" else "描述要生成的模型：主体、外观、材质、风格…")
        self.negative.setVisible(mode == "text")
        self.image_box.setVisible(mode not in {"text", "text_image"})
        self.options.setVisible(not is_image)
        self.image_options.setVisible(is_image and mode != "views")
        for view, (card, _) in self.image_labels.items():
            card.setVisible(view == "front" or mode == "multiview")
        self.submit_button.setText("生成四视图" if mode == "views" else "生成图片" if is_image else "生成高精度模型" if self._active_category == "H" else "生成智能拓扑网格")
        previous = self.image_model.currentData()
        self.image_model.blockSignals(True)
        self.image_model.clear()
        for model, (label, _) in IMAGE_MODELS.items():
            if mode != "edit_image" or model != "seedream_v4":
                self.image_model.addItem(label, model)
        self.image_model.setCurrentIndex(max(0, self.image_model.findData(previous)))
        self.image_model.blockSignals(False)
        self._image_model_changed()

    def _image_model_changed(self, *_):
        model = self.image_model.currentData()
        if model not in IMAGE_MODELS:
            return
        previous = self.image_size.currentText()
        self.image_size.clear()
        self.image_size.addItems(list(IMAGE_MODELS[model][1]))
        index = self.image_size.findText(previous)
        if index >= 0:
            self.image_size.setCurrentIndex(index)
        previous_quality = self.image_quality.currentData()
        self.image_quality.clear()
        for label, value in (("低", "low"), ("中", "medium"), ("高", "high"), ("超高", "xhigh"), ("最高", "max")):
            if value in {"low", "medium", "high"} or "2.5" in model:
                self.image_quality.addItem(label, value)
        index = self.image_quality.findData(previous_quality)
        if index >= 0:
            self.image_quality.setCurrentIndex(index)
        for widget in (self.image_quality_row, self.image_quality_label):
            widget.setVisible(model.startswith("chat_image_2"))
        for widget in (self.image_background_row, self.image_background_label):
            widget.setVisible("2.5" in model)

    def use_image_result(self, category):
        record = self.current()
        paths = record.get("views") or ({"front": record["generated_image"]} if record.get("generated_image") else {})
        if not paths:
            raise WorkflowError("请先下载图片结果")
        self.category.setCurrentIndex(0 if category == "H" else 1)
        for view in VIEWS:
            self.clear_image(view)
        for view, path in paths.items():
            self._show_image(view, path)
        self.mode.setCurrentIndex(self.mode.findData("multiview" if record.get("views") else "image"))
        self.status.setText("图片已填入参考区；检查参数后点击生成")

    def _show_image_result(self, record):
        paths = record.get("views") or ({"front": record["generated_image"]} if record.get("generated_image") else {})
        self.image_result_box.setVisible(bool(paths))
        ordered = [paths[view] for view in VIEWS if paths.get(view)]
        for index, label in enumerate(self.result_previews):
            label.clear()
            label.setVisible(index < len(ordered))
            if index < len(ordered):
                pixmap = QtGui.QPixmap(ordered[index])
                if not pixmap.isNull():
                    label.setPixmap(pixmap.scaled(160, 140, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
                label.setToolTip(ordered[index])

'''+text[b:];p.write_text(text,encoding='utf-8')
edit('ui/creation.py','    def _settings(self):\n        info =','''    def _settings(self):
        if self._active_category == "image":
            return {"generation_type": "image", "image_model": self.image_model.currentData(),
                    "image_size": self.image_size.currentText(), "image_quality": self.image_quality.currentData(),
                    "image_background": self.image_background.currentData()}
        info =''')
edit('ui/creation.py','        return {"model_version": self.version.currentData(),','        return {"generation_type": self._active_category, "model_version": self.version.currentData(),')
# Model capability updates still need model settings while the image pane is active.
edit('ui/creation.py','        settings = self._settings()\n        lower, upper =','        settings = self._settings() if self._active_category != "image" else {}\n        lower, upper =')
edit('ui/creation.py','        filters = "图片 (*.png *.jpg *.jpeg)" if model_info','        filters = "图片 (*.png *.jpg *.jpeg)" if self._active_category == "image" or model_info')
edit('ui/creation.py','if mode != "text" else {}','if mode not in {"text", "text_image"} else {}')
edit('ui/creation.py','        if mode != "views":\n            validate_settings(settings)','''        if self._active_category == "image":
            validate_image_settings(mode, prompt, images, settings)
            if mode == "edit_image":
                image = QtGui.QImage(images["front"])
                if image.isNull() or min(image.width(), image.height()) < 14 or image.width() * image.height() > 36000000 or not 1/3 <= image.width() / image.height() <= 3:
                    raise WorkflowError("图生图参考图须至少 14 像素、最多 3600 万像素，宽高比在 1:3 到 3:1")
        else:
            validate_settings(settings)''')
edit('ui/creation.py','"views": "四视图", "convert": "FBX 转换"','"views": "四视图", "text_image": "文生图", "edit_image": "图生图", "convert": "FBX 转换"')
edit('ui/creation.py','MODELS.get(record.get("settings", {}).get("model_version"), {}).get("label", "历史任务")','MODELS.get(record.get("settings", {}).get("model_version"), {}).get("label", "生成图片" if record["mode"] in IMAGE_MODES else "历史任务")')
edit('ui/creation.py','        if not self.task_list.currentData():\n            self.apply_button','        if not self.task_list.currentData():\n            self.image_result_box.hide()\n            self.apply_button')
edit('ui/creation.py','        record = self.current()\n        self.task_id.setText','        record = self.current()\n        self._show_image_result(record)\n        self.apply_button.setVisible(record["mode"] not in IMAGE_MODES)\n        self.convert_button.setVisible(record["mode"] not in IMAGE_MODES)\n        self.task_id.setText')
edit('ui/creation.py','record["mode"] not in {"views", "convert"}','record["mode"] not in IMAGE_MODES | {"convert"}')
p=src/'ui/creation.py';text=p.read_text(encoding='utf-8');a=text.index('                    if record.get("views"):',text.index('    def _drain')); b=text.index('            except Exception as exc:',a)
text=text[:a]+'''                    if record.get("views") or record.get("generated_image"):
                        self._show_image_result(record)
                        self.status.setText("图片已下载，可选择用于高精度模型或智能拓扑网格")
                    else:
                        self.select_operation(record["operation_id"])
                        self.status.setText("模型与贴图已归档，可加入 Max 场景")
'''+text[b:];p.write_text(text,encoding='utf-8')
p=src/'ui/style.py';text=p.read_text(encoding='utf-8');text+='''
STYLE += f"""
QTabBar#TripoGenerationTypes::tab {{ padding:9px 5px; border-radius:6px; border:1px solid {BORDER}; }}
QTabBar#TripoGenerationTypes::tab:selected {{ background:{TEXT_MAIN}; color:{LOG_BG}; border-color:{TEXT_MAIN}; }}
QLabel#TripoReferencePreview {{ background:{INPUT_BG}; border:1px dashed {BORDER}; border-radius:8px; }}
QGroupBox {{ border:1px solid {BORDER}; border-radius:8px; margin-top:10px; padding:10px 6px 6px; color:{TEXT_MAIN}; }}
QGroupBox::title {{ subcontrol-origin:margin; left:10px; padding:0 4px; }}
"""
''';p.write_text(text,encoding='utf-8')
p=src/'ui/help.py';text=p.read_text(encoding='utf-8');text=text.replace('TOPICS = {','''TOPICS = {
    "generation_types": ("生成类型", "先选择产物类型。高精度模型使用 H 系列；智能拓扑网格使用 P 系列；生成图片提供文生图、图生图和单图生成四视图。\\n\\n类型决定可选版本、参数与提交接口。图片结果不会当作模型导入，可明确选择填入 H 或 P 的参考区；下一步不会自动提交。"),
    "create_text_image": ("文生图", "填写图片描述，选择图片模型、尺寸及可用质量。只提交文字，不上传参考图。\\n\\n完成后下载图片，可用作模型参考图。反向要求写在描述末尾 --no 后。图片任务使用全局账号设置并单独计费。"),
    "create_edit_image": ("图生图", "选择 PNG/JPEG 主参考图并填写编辑要求。单图不超过 20 MB、至少 14 像素、最多 3600 万像素，宽高比 1:3 至 3:1。\\n\\n生成后下载图片再选择用于 H / P 模型。图片编辑与模型生成分别提交和计费。"),
    "image_options": ("图片设置", "图片使用独立模型，不选择 H / P 几何模型。尺寸随所选图片模型更新。GPT Image 2 提供低 / 中 / 高质量；2.5 提供额外超高 / 最高和透明背景，输出 PNG。高级质量会影响费用与等待时间。\\n\\n四视图为独立接口，不提交图片模型或尺寸参数。现有入口提供单张参考图编辑，未提供多参考图融合。"),''')
text=text.replace('智能低模仅限 H3，用于干净的低面数拓扑','H 系列低模优化仅限 H3，用于干净的低面数拓扑')
p.write_text(text,encoding='utf-8')
print('Updated generation categories, image API tasks, result handoff and UI layout.')
