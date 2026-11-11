"""Native text/image/multiview creation. Studio has its own page."""
from __future__ import annotations

import queue
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from ..account import REGIONS
from ..domain import Feature, WorkflowError
from ..generation import VIEWS
from ..model_catalog import MODELS, model_info, face_bounds, validate_settings
from ..generation_tasks import GenerationTasks
from ..image_generation import IMAGE_MODELS, IMAGE_MODES, validate_image_settings
from .help import help_row, help_heading

STATUS = {"uploading": "上传中", "submitting": "提交中", "queued": "排队中", "running": "生成中", "success": "已完成",
          "failed": "失败", "banned": "被服务拒绝", "expired": "已过期", "cancelled": "已取消",
          "unknown": "状态未知", "submission_unknown": "提交结果未知"}


class CreationWidget(QtWidgets.QWidget):
    generationPageChanged = QtCore.Signal(str)

    def __init__(self, service, select_operation, parent=None):
        super().__init__(parent)
        self.service, self.select_operation = service, select_operation
        self.tasks = GenerationTasks(service)
        self._category_versions = {"H": "v3.1-20260211", "P": "P2-20260801"}
        self._category_modes = {"H": "image", "P": "image", "image": "text_image"}
        self._active_category = "H"
        self._last_model_category = "H"
        self.images = {}
        self.image_labels = {}
        self._done = queue.Queue()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="TripoMaxAI-Generate")
        self.busy = False
        self.disposed = False
        self._build()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._drain)
        self.timer.start()
        self.poll_timer = QtCore.QTimer(self)
        self.poll_timer.setInterval(6000)
        self.poll_timer.timeout.connect(self._poll)
        self.reload_tasks()

    def _button(self, text, fn):
        button = QtWidgets.QPushButton(text)
        button.clicked.connect(lambda: self._guard(fn))
        return button

    def _label(self, text):
        label = QtWidgets.QLabel(text)
        label.setWordWrap(True)
        return label

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(QtCore.Qt.AlignTop)
        layout.setSpacing(6)
        api = QtWidgets.QGroupBox()
        form = QtWidgets.QVBoxLayout(api)
        self.creation_title = QtWidgets.QLabel("生成模型")
        form.addWidget(help_row(self.creation_title, "generation_types"))

        self.category = QtWidgets.QTabBar()
        self.category.setObjectName("TripoGenerationTypes")
        self.category.setExpanding(True)
        self.category.setDrawBase(False)
        self.category.setUsesScrollButtons(True)
        for label, value in (("高精度模型", "H"), ("智能拓扑网格", "P")):
            index = self.category.addTab(label)
            self.category.setTabData(index, value)
        self.category_row = help_row(self.category, "generation_types")
        form.addWidget(self.category_row)
        self.mode = QtWidgets.QComboBox()
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.mode_row = help_row(self.mode, lambda: "create_" + (self.mode.currentData() or "image"))
        form.addWidget(self.mode_row)
        self.prompt = QtWidgets.QPlainTextEdit()
        self.prompt.setPlaceholderText("描述要生成的模型：主体、外观、材质、风格…")
        self.prompt.setFixedHeight(76)
        form.addWidget(self.prompt)
        self.negative = QtWidgets.QLineEdit()
        self.negative.setPlaceholderText("反向描述（可选）")
        self.negative.setMaxLength(255)
        form.addWidget(self.negative)
        self.image_box = QtWidgets.QWidget()
        grid = QtWidgets.QGridLayout(self.image_box)
        grid.setContentsMargins(0, 0, 0, 0)
        for index, (view, label) in enumerate(zip(VIEWS, ("正面 / 主参考图", "左面", "背面", "右面"))):
            card = QtWidgets.QWidget()
            column = QtWidgets.QVBoxLayout(card)
            preview = self._label("未选择图片")
            preview.setAlignment(QtCore.Qt.AlignCenter)
            preview.setMinimumHeight(96)
            preview.setObjectName("TripoReferencePreview")
            column.addWidget(preview)
            column.addWidget(self._button(label + "…", lambda view=view: self.pick_image(view)))
            column.addWidget(self._button("清除", lambda view=view: self.clear_image(view)))
            grid.addWidget(card, index // 2, index % 2)
            self.image_labels[view] = (card, preview)
        form.addWidget(self.image_box)
        self.image_options = QtWidgets.QGroupBox("图片设置")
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
        self.image_ratio = QtWidgets.QComboBox()
        self.image_ratio.addItems(["1:1", "16:9", "9:16", "4:3", "3:4"])
        self.image_ratio_row = help_row(self.image_ratio, "image_options")
        image_form.addRow("图片比例", self.image_ratio_row)
        self.image_ratio_label = image_form.labelForField(self.image_ratio_row)
        self.image_count = QtWidgets.QSpinBox()
        self.image_count.setRange(1,4)
        image_form.addRow("图片数量", help_row(self.image_count, "image_count"))
        self.image_model.currentIndexChanged.connect(self._image_model_changed)
        form.addWidget(self.image_options)
        self.options = QtWidgets.QGroupBox("模型设置")
        options = QtWidgets.QFormLayout(self.options)
        options.setContentsMargins(0, 0, 0, 0)
        self.version = QtWidgets.QComboBox()
        for version, info in MODELS.items():
            self.version.addItem(info["label"], version)
        options.addRow("模型版本", help_row(self.version, "model_version"))
        self.texture = QtWidgets.QCheckBox("生成贴图")
        self.texture.setChecked(True)
        self.pbr = QtWidgets.QCheckBox("生成 PBR 材质")
        self.pbr.setChecked(True)
        self.pbr.toggled.connect(lambda checked: self.texture.setChecked(True) if checked else None)
        self.texture.toggled.connect(lambda checked: self.pbr.setChecked(False) if not checked else None)
        options.addRow(help_row(self.texture, "create_texture"))
        options.addRow(help_row(self.pbr, "create_texture"))
        self.face_limit = QtWidgets.QSpinBox()
        self.face_limit.setRange(0, 500000)
        self.face_limit.setSpecialValueText("自适应")
        self.face_limit.setSingleStep(1000)
        options.addRow("目标面数", help_row(self.face_limit, "face_limit"))
        self.advanced_rows = {}
        self.advanced_toggle = QtWidgets.QToolButton()
        self.advanced_toggle.setText("几何与纹理设置")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setArrowType(QtCore.Qt.RightArrow)
        self.advanced_toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        options.addRow(self.advanced_toggle)
        self.advanced_box = QtWidgets.QWidget()
        advanced_form = QtWidgets.QFormLayout(self.advanced_box)
        advanced_form.setContentsMargins(0,0,0,0)
        options.addRow(self.advanced_box)
        self.advanced_box.hide()
        def expand(checked):
            self.advanced_box.setVisible(checked)
            self.advanced_toggle.setArrowType(QtCore.Qt.DownArrow if checked else QtCore.Qt.RightArrow)
        self.advanced_toggle.toggled.connect(expand)
        def option(key, label, widget, topic):
            row = help_row(widget, topic)
            advanced_form.addRow(label, row)
            self.advanced_rows[key] = (row, advanced_form.labelForField(row))
        self.quad = QtWidgets.QCheckBox("四边面网格")
        option("quad", "拓扑", self.quad, "create_topology")
        self.geometry_quality = QtWidgets.QComboBox()
        for label, value in (("标准", "standard"), ("超清", "detailed")):
            self.geometry_quality.addItem(label, value)
        option("geometry_quality", "几何质量", self.geometry_quality, "create_geometry")
        self.smart_low_poly = QtWidgets.QCheckBox("H 系列低模优化")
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
        form.addWidget(self.options)
        self.submit_button = self._button("生成模型", self.submit)
        self.submit_button.setProperty("primary", True)
        self.footer = QtWidgets.QWidget()
        footer_layout = QtWidgets.QVBoxLayout(self.footer)
        footer_layout.setContentsMargins(0,0,0,0)
        footer_layout.setSpacing(3)
        self.footer_status = self._label("等待创建任务")
        self.footer_status.setMaximumHeight(32)
        self.footer_status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        footer_layout.addWidget(self.footer_status)
        self.footer_progress = QtWidgets.QProgressBar()
        self.footer_progress.setTextVisible(False)
        self.footer_progress.setFixedHeight(2)
        footer_layout.addWidget(self.footer_progress)
        footer_layout.addWidget(help_row(self.submit_button, lambda: "create_" + self.mode.currentData()))
        self.submit_button.setMinimumHeight(36)
        form.addWidget(help_heading("任务与结果", "tasks"))
        self.image_result_box = QtWidgets.QGroupBox("图片结果")
        result_layout = QtWidgets.QVBoxLayout(self.image_result_box)
        self.result_previews = []
        previews = QtWidgets.QGridLayout()
        for index in range(4):
            preview = self._label("")
            preview.setAlignment(QtCore.Qt.AlignCenter)
            preview.setMinimumHeight(76)
            previews.addWidget(preview, index // 2, index % 2)
            self.result_previews.append(preview)
        result_layout.addLayout(previews)
        use_row = QtWidgets.QHBoxLayout()
        use_row.addWidget(self._button("用于高精度模型", lambda: self.use_image_result("H")))
        use_row.addWidget(self._button("用于智能拓扑网格", lambda: self.use_image_result("P")))
        result_layout.addLayout(use_row)
        form.addWidget(self.image_result_box)
        self.image_result_box.hide()
        self.task_list = QtWidgets.QComboBox()
        self.task_list.currentIndexChanged.connect(self._select_task)
        form.addWidget(self.task_list)
        self.task_id = QtWidgets.QLineEdit()
        self.task_id.setReadOnly(True)
        self.task_id.setPlaceholderText("云端任务 ID")
        form.addWidget(self.task_id)
        query_row = QtWidgets.QHBoxLayout()
        self.query_button = self._button("查询 / 继续等待", self.query)
        self.stop_button = self._button("停止等待", self.stop_waiting)
        query_row.addWidget(help_row(self.query_button, "query"))
        query_row.addWidget(help_row(self.stop_button, "stop"))
        form.addLayout(query_row)
        self.fetch_button = self._button("下载生成结果", self.fetch)
        form.addWidget(help_row(self.fetch_button, "fetch"))
        self.convert_button = self._button("转换 FBX", self.convert)
        form.addWidget(help_row(self.convert_button, "convert"))
        self.apply_button = self._button("将选定模型加入 Max 场景", self.apply)
        self.apply_button.setProperty("primary", True)
        form.addWidget(help_row(self.apply_button, "create_apply"))
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        form.addWidget(self.progress)
        self.status = self._label("等待创建任务")
        self.status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        form.addWidget(self.status)
        layout.addWidget(api)
        self.category.currentChanged.connect(self._category_changed)
        self._category_changed()

    def _set_status(self, message):
        self.status.setText(message)
        self.footer_status.setText(message)
        self.footer_status.setToolTip(message)

    def _show_error(self, exc):
        message = str(exc) or type(exc).__name__
        self._set_status(message)
        QtWidgets.QMessageBox.warning(self,"TripoMaxAI · 请求未完成",message)

    def _guard(self, fn):
        try:
            fn()
        except Exception as exc:
            self._show_error(exc)

    def set_generation_page(self, page):
        self.set_generation_type("image" if page == "image" else self._last_model_category)

    def set_generation_type(self, category):
        if category not in {"H", "P", "image"}:
            raise WorkflowError("未知生成页面")
        if category != self._active_category:
            self._category_changed(category)

    def _category_changed(self, category=None):
        if self.mode.currentData():
            self._category_modes[self._active_category] = self.mode.currentData()
        if self.version.currentData() and self._active_category in {"H", "P"}:
            self._category_versions[self._active_category] = self.version.currentData()
        if not isinstance(category, str):
            category = self.category.tabData(self.category.currentIndex())
        self._active_category = category
        self.category_row.setVisible(category != "image")
        if category in {"H", "P"}:
            self._last_model_category = category
            self.category.blockSignals(True)
            self.category.setCurrentIndex(0 if category == "H" else 1)
            self.category.blockSignals(False)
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
        self.generationPageChanged.emit(category)

    def _mode_changed(self, *_):
        mode = self.mode.currentData()
        if mode is None:
            return
        is_image = self._active_category == "image"
        self.creation_title.setText("生成图片" if is_image else "生成模型")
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
        for widget in (self.image_ratio_row, self.image_ratio_label):
            widget.setVisible(model in {"banana", "banana_pro", "banana2"})
        for widget in (self.image_background_row, self.image_background_label):
            widget.setVisible("2.5" in model)

    def use_image_result(self, category):
        record = self.current()
        paths = record.get("views") or ({"front": record["generated_image"]} if record.get("generated_image") else {})
        if not paths:
            raise WorkflowError("请先下载图片结果")
        self.set_generation_type(category)
        for view in VIEWS:
            self.clear_image(view)
        for view, path in paths.items():
            self._show_image(view, path)
        self.mode.setCurrentIndex(self.mode.findData("multiview" if record.get("views") else "image"))
        self._set_status("图片已填入参考区；检查参数后点击生成")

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

    def _settings(self):
        if self._active_category == "image":
            return {"generation_type": "image", "image_model": self.image_model.currentData(),
                    "image_size": self.image_size.currentText(), "image_quality": self.image_quality.currentData(),
                    "image_background": self.image_background.currentData(), "image_count": self.image_count.value(),
                    "image_aspect_ratio": self.image_ratio.currentText()}
        info = model_info(self.version.currentData())
        advanced = info["api"] == "v3"
        h3 = info["family"] == "H"
        return {"generation_type": self._active_category, "model_version": self.version.currentData(), "texture": self.texture.isChecked(),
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
        settings = self._settings() if self._active_category != "image" else {}
        lower, upper = face_bounds(self.version.currentData(), settings)
        # Reset a previously selected incompatible budget to adaptive, never clamp it silently.
        previous = self.face_limit.value()
        self.face_limit.setMaximum(upper)
        if previous and not lower <= previous <= upper:
            self.face_limit.setValue(0)
        for widget in (self.texture_version, self.texture_quality, self.delight):
            widget.setEnabled(self.texture.isChecked())

    def _show_image(self, view, path):
        label = self.image_labels[view][1]
        pixmap = QtGui.QPixmap(path)
        if pixmap.isNull():
            raise WorkflowError("无法读取参考图")
        self.images[view] = path
        label.setPixmap(pixmap.scaled(128, 96, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))
        label.setToolTip(str(path))

    def pick_image(self, view):
        filters = "图片 (*.png *.jpg *.jpeg)" if self._active_category == "image" or model_info(self.version.currentData())["api"] == "v3" or self.mode.currentData() == "views" else "图片 (*.png *.jpg *.jpeg *.webp)"
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择参考图", "", filters)
        if path:
            self._show_image(view, path)

    def clear_image(self, view):
        self.images.pop(view, None)
        label = self.image_labels[view][1]
        label.clear()
        label.setText("未选择图片")
        label.setToolTip("")

    def _api_key(self, region=None):
        return self.service.accounts.credential(region)

    def _start(self, action, function):
        if self.busy:
            raise WorkflowError("正在处理上一个请求，请等待")
        self.busy = True
        self.submit_button.setEnabled(False)
        self._set_status({"submit": "上传参考图 / 提交生成…", "query": "查询任务…", "fetch": "下载与归档结果…", "convert": "提交格式转换…"}[action])
        self.footer_progress.setRange(0,0)
        try:
            future = self._executor.submit(function)
        except Exception:
            self.busy = False
            self.submit_button.setEnabled(True)
            self.footer_progress.setRange(0,100)
            raise
        future.add_done_callback(lambda result: self._done.put((action, result)))

    def submit(self):
        key = self._api_key()
        if self.busy:
            raise WorkflowError("正在处理请求")
        mode = self.mode.currentData()
        prompt = self.prompt.toPlainText().strip()
        images = {view: path for view, path in self.images.items() if view == "front" or mode == "multiview"} if mode not in {"text", "text_image"} else {}
        if mode == "text" and not 1 <= len(prompt) <= 1024:
            raise WorkflowError("请填写 1–1024 字符的模型描述")
        if mode in {"image", "views"} and not images.get("front"):
            raise WorkflowError("请添加参考图")
        if mode == "multiview" and (not images.get("front") or len(images) < 2):
            raise WorkflowError("请添加正面及至少一个其它视角")
        settings = self._settings()
        if self._active_category == "image":
            validate_image_settings(mode, prompt, images, settings)
            if mode == "edit_image":
                image = QtGui.QImage(images["front"])
                if image.isNull() or min(image.width(), image.height()) < 14 or image.width() * image.height() > 36000000 or not 1/3 <= image.width() / image.height() <= 3:
                    raise WorkflowError("图生图参考图须至少 14 像素、最多 3600 万像素，宽高比在 1:3 到 3:1")
        else:
            validate_settings(settings)
        operation = self.service.new_operation(Feature.CREATE, prompt)
        self.select_operation(operation["id"])
        count = self.image_count.value() if mode in {"text_image", "edit_image"} else 1
        def submit_requests():
            record = None
            for _ in range(count):
                # Each returned ID is saved before continuing. Any error stops remaining submissions.
                record = self.tasks.submit(key, operation["id"], mode, prompt, images, dict(settings))
            return record
        self._start("submit", submit_requests)

    def current(self):
        task = self.task_list.currentData()
        if not task:
            raise WorkflowError("请先选择 API 任务")
        return self.tasks.get(task)

    def query(self):
        record = self.current()
        key = self._api_key(record.get("region", "ov"))
        self.poll_timer.start()
        self._start("query", lambda: self.tasks.query(key, record["id"]))

    def _poll(self):
        if self.busy or self.disposed:
            return
        try:
            record = self.current()
            if record["status"] not in {"queued", "running"}:
                self.poll_timer.stop()
                return
            self.query()
        except Exception as exc:
            self.poll_timer.stop()
            self._set_status(str(exc))

    def stop_waiting(self):
        self.poll_timer.stop()
        self._set_status("已停止后续轮询；已发送的请求会完成，云端任务继续运行，可稍后查询")

    def fetch(self):
        record = self.current()
        key = self._api_key(record.get("region", "ov"))
        self._start("fetch", lambda: self.tasks.fetch(key, record["id"]))

    def convert(self):
        record = self.current()
        key = self._api_key(record.get("region", "ov"))
        self._start("convert", lambda: self.tasks.convert(key, record["id"]))

    def apply(self):
        record = self.current()
        candidate = record.get("candidate_id")
        if not candidate:
            raise WorkflowError("请先下载已完成的模型任务结果")
        self.select_operation(record["operation_id"])
        result = self.service.apply(candidate)
        self._set_status("已加入 Max 场景：" + "、".join(result["names"]))

    def reload_tasks(self, selected=None):
        selected = selected or self.task_list.currentData()
        self.task_list.blockSignals(True)
        self.task_list.clear()
        modes = {"text": "文生模型", "image": "图生模型", "multiview": "多视图模型", "views": "四视图", "text_image": "文生图", "edit_image": "图生图", "convert": "FBX 转换"}
        for record in self.tasks.list():
            self.task_list.addItem(modes.get(record["mode"], record["mode"]) + " · " + MODELS.get(record.get("settings", {}).get("model_version"), {}).get("label", "生成图片" if record["mode"] in IMAGE_MODES else "历史任务") + " · " + STATUS.get(record["status"], record["status"]) + " · " + REGIONS[record.get("region", "ov")]["label"] + " · " + record["id"][:6], record["id"])
        index = self.task_list.findData(selected)
        if index >= 0:
            self.task_list.setCurrentIndex(index)
        self.task_list.blockSignals(False)
        self._select_task()

    def _select_task(self, *_):
        if not self.task_list.currentData():
            self.image_result_box.hide()
            self.apply_button.setEnabled(False)
            self.convert_button.setEnabled(False)
            self.fetch_button.setEnabled(False)
            return
        record = self.current()
        self._show_image_result(record)
        self.apply_button.setVisible(record["mode"] not in IMAGE_MODES)
        self.convert_button.setVisible(record["mode"] not in IMAGE_MODES)
        self.task_id.setText(record.get("task_id") or "")
        self.progress.setValue(int(record.get("progress") or 0))
        if not self.busy:
            self.footer_progress.setRange(0,100)
            self.footer_progress.setValue(int(record.get("progress") or 0))
        ready = record["status"] == "success"
        self.fetch_button.setEnabled(ready and not self.busy)
        self.convert_button.setEnabled(ready and record["mode"] not in IMAGE_MODES | {"convert"} and not record.get("conversion") and not self.busy)
        self.apply_button.setEnabled(bool(record.get("candidate_id")) and not self.busy)

    def _drain(self):
        if self.disposed:
            return
        while not self._done.empty():
            action, future = self._done.get_nowait()
            self.busy = False
            self.submit_button.setEnabled(True)
            self.footer_progress.setRange(0,100)
            try:
                record = future.result()
                self.reload_tasks(record["id"])
                message = STATUS.get(record["status"], record["status"]) + " · " + (record.get("task_id") or "")
                if record.get("error"):
                    message += " · " + str(record["error"])
                self._set_status(message)
                if action in {"submit", "convert"}:
                    self.poll_timer.start()
                if action == "fetch":
                    if record.get("views") or record.get("generated_image"):
                        self._show_image_result(record)
                        self._set_status("图片已下载，可选择用于高精度模型或智能拓扑网格")
                    else:
                        self.select_operation(record["operation_id"])
                        self._set_status("模型与贴图已归档，可加入 Max 场景")
            except Exception as exc:
                self.poll_timer.stop()
                # A malformed local task must not swallow the original request error.
                try:
                    self.reload_tasks()
                except Exception:
                    pass
                self._show_error(exc)

    def dispose(self):
        self.disposed = True
        self.timer.stop()
        self.poll_timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
