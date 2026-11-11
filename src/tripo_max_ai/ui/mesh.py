"""Native mesh workflow forms sharing durable task controls with processing pages."""
import queue
from concurrent.futures import ThreadPoolExecutor
try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
from ..domain import Feature, Target, WorkflowError, LABELS
from ..mesh_tasks import MeshTasks
from .processing import ProcessingWidget
from .help import help_heading, help_row

class MeshWidget(ProcessingWidget):
    def __init__(self, service, feature, select_operation, parent=None):
        QtWidgets.QWidget.__init__(self, parent)
        self.service, self.feature, self.select_operation = service, Feature(feature), select_operation
        self.tasks = MeshTasks(service, self.feature)
        self.active_op = None
        self.busy = self.disposed = False
        self._done = queue.Queue()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="TripoMaxAI-Mesh")
        self.view = "segment" if self.feature == Feature.PARTS else "retopology" if self.feature == Feature.RETOPO else "repaint"
        self._build()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._drain)
        self.timer.start()
        self.poll_timer = QtCore.QTimer(self)
        self.poll_timer.setInterval(6000)
        self.poll_timer.timeout.connect(self._poll)
        self.reload_tasks()

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(QtCore.Qt.AlignTop)
        layout.setSpacing(6)
        self.heading = QtWidgets.QLabel(LABELS[self.feature])
        layout.addWidget(help_row(self.heading, lambda: self.view))
        self.input_card = QtWidgets.QGroupBox("模型输入")
        source = QtWidgets.QVBoxLayout(self.input_card)
        self.target = self._label("请选择当前 Max 模型")
        self.target.setMinimumHeight(36)
        self.target.setAlignment(QtCore.Qt.AlignCenter)
        source.addWidget(self.target)
        self.prepare_button = self._button("使用当前 Max 模型", self.prepare)
        source.addWidget(help_row(self.prepare_button, "prepare"))
        layout.addWidget(self.input_card)
        self.settings = QtWidgets.QGroupBox("处理设置")
        form = QtWidgets.QFormLayout(self.settings)
        self.fields = {}
        def field(key, label, widget, topic):
            row = help_row(widget, topic)
            form.addRow(label, row)
            self.fields[key] = (row, form.labelForField(row))
        self.segment_model = self._combo((("语义拆分 v2 · Beta", "v2.0-20260430"), ("几何拆分 v1", "v1.0-20250506")))
        field("segment_model", "拆分版本", self.segment_model, "segment")
        self.granularity = self._combo((("简单", "simple"), ("均衡", "balanced"), ("精细", "detailed")))
        self.granularity.setCurrentIndex(1)
        field("granularity", "粒度", self.granularity, "segment")
        self.connectivity = QtWidgets.QCheckBox("按连通部件拆分")
        self.connectivity.setChecked(True)
        field("connectivity", "连通性", self.connectivity, "segment")
        self.ref_image = QtWidgets.QLineEdit()
        self.ref_image.setReadOnly(True)
        ref = QtWidgets.QWidget()
        ref_row = QtWidgets.QHBoxLayout(ref)
        ref_row.setContentsMargins(0,0,0,0)
        ref_row.addWidget(self.ref_image, 1)
        ref_row.addWidget(self._button("选择…", lambda: self.pick_image(self.ref_image)))
        ref_row.addWidget(self._button("清除", self.ref_image.clear))
        field("ref_image", "分区参考图", ref, "segment")
        self.parent_task = QtWidgets.QComboBox()
        field("parent", "拆分任务", self.parent_task, "complete")
        self.refresh_parent = self._button("刷新拆分记录", self.refresh_parents)
        field("refresh", "", self.refresh_parent, "complete")
        self.completion = self._combo((("AI 几何补全", "ai_completion"), ("快速封口", "quick_cap")))
        field("completion", "方式", self.completion, "complete")
        self.parts = QtWidgets.QLineEdit()
        self.parts.setPlaceholderText("实际部件名称，逗号分隔")
        field("parts", "部件", self.parts, "mesh_parts")
        self.retopo_model = self._combo((("智能重拓扑 v3.0", "v3.0"), ("智能重拓扑 v2.0", "v2.0"), ("基础减面 v1.0", "v1.0")))
        field("retopo_model", "版本", self.retopo_model, "retopology")
        self.face_limit = QtWidgets.QSpinBox()
        self.face_limit.setRange(0,2000000)
        self.face_limit.setSingleStep(500)
        self.face_limit.setSpecialValueText("自适应")
        field("face_limit", "目标面数", self.face_limit, "retopology")
        self.quad = QtWidgets.QCheckBox("四边面")
        field("quad", "拓扑", self.quad, "retopology")
        self.smart_uv = QtWidgets.QCheckBox("同时展开 UV")
        field("smart_uv", "UV", self.smart_uv, "retopology")
        self.bake = QtWidgets.QCheckBox("烘焙原有贴图")
        self.bake.setChecked(True)
        field("bake", "贴图", self.bake, "retopology")
        self.prompt = QtWidgets.QPlainTextEdit()
        self.prompt.setPlaceholderText("描述所选部件的新颜色、材质与细节…")
        self.prompt.setFixedHeight(76)
        field("prompt", "重绘描述", self.prompt, "repaint")
        self.quality = self._combo((("标准", "standard"), ("快速", "fast"), ("精细", "detailed"), ("8K", "extreme")))
        field("quality", "贴图质量", self.quality, "repaint")
        layout.addWidget(self.settings)
        self.studio_button = self._button("在 Studio 使用画笔重绘…", self.open_studio)
        layout.addWidget(help_row(self.studio_button, "studio_texture_tools"))
        layout.addWidget(help_heading("任务与结果", "tasks"))
        self.task_list = QtWidgets.QComboBox()
        self.task_list.currentIndexChanged.connect(self._choose_task)
        layout.addWidget(self.task_list)
        self.task_id = QtWidgets.QLineEdit()
        self.task_id.setReadOnly(True)
        self.task_id.setPlaceholderText("云端任务 ID")
        layout.addWidget(self.task_id)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self._button("查询 / 继续等待", self.query))
        row.addWidget(self._button("停止等待", self.stop_waiting))
        layout.addLayout(row)
        layout.addWidget(help_row(self._button("接回已有任务…", self.recover), "recover"))
        self.fetch_button = self._button("下载结果", self.fetch)
        layout.addWidget(help_row(self.fetch_button, "fetch"))
        self.convert_button = self._button("转换 FBX", self.convert)
        layout.addWidget(help_row(self.convert_button, "convert"))
        self.preview = QtWidgets.QLabel()
        self.preview.setAlignment(QtCore.Qt.AlignCenter)
        self.preview.setMaximumHeight(200)
        layout.addWidget(self.preview)
        self.import_button = self._button("导入结果分支", self.import_result)
        layout.addWidget(help_row(self.import_button, "branch"))
        layout.addWidget(self._button("打开结果文件夹", self.open_folder))
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0,100)
        layout.addWidget(self.progress)
        self.status = self._label("等待准备模型")
        layout.addWidget(self.status)
        layout.addStretch()
        self.submit_button = self._button("开始处理", self.submit_mesh)
        self.submit_button.setProperty("primary", True)
        self.submit_button.setMinimumHeight(36)
        self.footer = help_row(self.submit_button, lambda: self.view)
        self.segment_model.currentIndexChanged.connect(self._fields_changed)
        self.retopo_model.currentIndexChanged.connect(self._fields_changed)
        self.ref_image.textChanged.connect(self._fields_changed)
        self.set_view(self.view)

    def set_view(self, view):
        self.view = view
        labels = {"segment": "部件拆分", "complete": "部件补全", "retopology": "重拓扑", "repaint": "局部重绘"}
        self.heading.setText(labels[view])
        self.submit_button.setText({"segment":"开始拆分", "complete":"开始补全", "retopology":"开始重拓扑", "repaint":"生成所选部件贴图"}[view])
        self._fields_changed()
        self.refresh_parents()

    def _fields_changed(self, *_):
        groups = {"segment": {"segment_model", "granularity", "connectivity", "ref_image"},
                  "complete": {"parent", "refresh", "completion", "parts"},
                  "retopology": {"retopo_model", "face_limit", "quad", "smart_uv", "bake"},
                  "repaint": {"parent", "refresh", "parts", "prompt", "quality"}}
        visible = set(groups[self.view])
        if self.segment_model.currentData() != "v2.0-20260430":
            visible -= {"granularity", "connectivity", "ref_image"}
        if self.retopo_model.currentData() != "v3.0":
            visible.discard("smart_uv")
        if self.retopo_model.currentData() == "v1.0":
            visible.discard("bake")
        for name, (row,label) in self.fields.items():
            row.setVisible(name in visible)
            if label is not None:
                label.setVisible(name in visible)
        for widget in (self.granularity, self.connectivity):
            widget.setEnabled(not bool(self.ref_image.text()))
        self.studio_button.setVisible(self.view == "repaint")

    def refresh_parents(self):
        selected = self.parent_task.currentData()
        self.parent_task.clear()
        for record in self.tasks.segmented_tasks():
            self.parent_task.addItem(record["task_id"] + " · " + record.get("region", "ov"), record["id"])
        index = self.parent_task.findData(selected)
        if index >= 0:
            self.parent_task.setCurrentIndex(index)

    def open_studio(self):
        if getattr(self, "studio_open", None):
            self.studio_open()

    def submit_mesh(self):
        if self.busy:
            raise WorkflowError("请等待当前请求完成")
        parent = self.tasks.segment_parent(self.parent_task.currentData()) if self.view in {"complete", "repaint"} else None
        if self.view == "complete":
            operation_id = parent["operation_id"]
            self.active_op = operation_id
        else:
            if not self.active_op:
                self.prepare()
            operation_id = self.active_op
        operation = self.service.store.get(operation_id)
        target = Target.from_dict(operation["body"]["target"])
        if self.service.host.current_for(target) != target:
            raise WorkflowError("原模型已改变，请重新准备输入")
        if operation["stage"] == "submission_unknown":
            raise WorkflowError("先核对上次提交并接回任务 ID，不要重复生成")
        options = {"part_names": [name.strip() for name in self.parts.text().replace("，", ",").split(",") if name.strip()]}
        if self.view == "segment":
            options.update(model=self.segment_model.currentData(), granularity=self.granularity.currentData(),
                           connectivity=self.connectivity.isChecked(), ref_image=self.ref_image.text())
        elif self.view == "complete":
            options["completion_mode"] = self.completion.currentData()
        elif self.view == "retopology":
            options.update(model=self.retopo_model.currentData(), face_limit=self.face_limit.value(),
                           quad=self.quad.isChecked(), smart_uv=self.smart_uv.isChecked() and self.retopo_model.currentData() == "v3.0", bake=self.bake.isChecked())
        else:
            options.update(prompt=self.prompt.toPlainText().strip(), quality=self.quality.currentData())
        key = self._api_key(parent.get("region", "ov") if parent else None)
        view = self.view
        self._start("submit", lambda: self.tasks.submit(key, operation_id, view, options, parent["id"] if parent else None))
