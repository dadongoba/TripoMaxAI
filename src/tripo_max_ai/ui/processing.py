"""UV, texture and motion controls backed by actual Tripo v3 tasks."""
from __future__ import annotations

import queue
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from ..account import REGIONS
from ..domain import Feature, Target, WorkflowError
from ..processing import ANIMATIONS
from ..processing_tasks import ProcessingTasks
from .creation import STATUS
from .help import help_row, help_heading

KINDS = {"uv": "AI 展 UV", "texture": "AI 贴图", "rig_check": "绑骨检查", "rig": "AI 绑骨", "retarget": "生成动作", "convert": "FBX 转换", "segment": "部件拆分", "complete": "部件补全", "retopology": "重拓扑", "repaint": "部件局部重绘"}


class ProcessingWidget(QtWidgets.QWidget):
    def __init__(self, service, feature, select_operation, parent=None):
        super().__init__(parent)
        self.service, self.feature, self.select_operation = service, Feature(feature), select_operation
        self.tasks = ProcessingTasks(service, self.feature)
        self.active_op = None
        self.busy = False
        self.disposed = False
        self._done = queue.Queue()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="TripoMaxAI-" + self.feature.value)
        self._build()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self._drain)
        self.timer.start()
        self.poll_timer = QtCore.QTimer(self)
        self.poll_timer.setInterval(6000)
        self.poll_timer.timeout.connect(self._poll)
        self.reload_tasks()

    def _label(self, text):
        label = QtWidgets.QLabel(text)
        label.setWordWrap(True)
        return label

    def _button(self, text, fn):
        button = QtWidgets.QPushButton(text)
        button.clicked.connect(lambda: self._guard(fn))
        return button

    def _combo(self, items):
        combo = QtWidgets.QComboBox()
        for label, value in items:
            combo.addItem(label, value)
        return combo

    def _build(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setAlignment(QtCore.Qt.AlignTop)
        layout.setSpacing(6)
        title = {Feature.UV: "展UV", Feature.TEXTURE: "贴图", Feature.MOTION: "动画"}[self.feature]
        self.title_label = QtWidgets.QLabel(title)
        layout.addWidget(help_row(self.title_label, self.feature.value))
        input_card = QtWidgets.QGroupBox("模型输入")
        source = QtWidgets.QVBoxLayout(input_card)
        self.target = self._label("请选择当前 Max 模型")
        self.target.setMinimumHeight(36)
        self.target.setAlignment(QtCore.Qt.AlignCenter)
        source.addWidget(self.target)
        self.prepare_button = self._button("使用当前 Max 模型", self.prepare)
        source.addWidget(help_row(self.prepare_button, "prepare"))
        layout.addWidget(input_card)
        self.footer = QtWidgets.QWidget()
        self.footer_layout = QtWidgets.QVBoxLayout(self.footer)
        self.footer_layout.setContentsMargins(0,0,0,0)
        def primary(text, fn, topic):
            button = self._button(text, fn)
            button.setProperty("primary", True)
            button.setMinimumHeight(36)
            row = help_row(button, topic)
            self.footer_layout.addWidget(row)
            return row
        if self.feature == Feature.UV:
            self.bake = QtWidgets.QCheckBox("将已有贴图烘焙到新的 UV 布局")
            self.bake.setChecked(True)
            layout.addWidget(help_row(self.bake, "uv_bake"))
            primary("生成 UV", lambda: self.submit("uv"), "uv")
        elif self.feature == Feature.TEXTURE:
            self.guidance = self._combo((("文字描述", "text"), ("参考图生成材质", "image")))
            layout.addWidget(help_row(self.guidance, "texture_guidance"))
            self.prompt = QtWidgets.QPlainTextEdit()
            self.prompt.setPlaceholderText("描述材质、颜色、磨损和风格…")
            self.prompt.setFixedHeight(72)
            layout.addWidget(self.prompt)
            self.reference = QtWidgets.QLineEdit()
            self.reference.setReadOnly(True)
            self.reference.setPlaceholderText("贴图参考图 PNG / JPEG")
            layout.addWidget(self.reference)
            layout.addWidget(self._button("选择贴图参考图…", lambda: self.pick_image(self.reference)))
            self.style = QtWidgets.QLineEdit()
            self.style.setReadOnly(True)
            self.style.setPlaceholderText("风格参考图（可选）")
            layout.addWidget(self.style)
            layout.addWidget(self._button("选择风格参考图…", lambda: self.pick_image(self.style)))
            self.texture_model = self._combo((("Tripo 纹理 v3.5", "v3.5-20260815"), ("Tripo 纹理 v3.0", "v3.0-20250812"), ("Tripo 纹理 v2.5", "v2.5-20250123")))
            layout.addWidget(help_row(self.texture_model, "texture_options"))
            self.quality = self._combo((("标准", "standard"), ("快速（v3.5）", "fast"), ("精细", "detailed"), ("极致", "extreme")))
            layout.addWidget(help_row(self.quality, "texture_options"))
            self.pbr = QtWidgets.QCheckBox("生成 PBR")
            self.pbr.setChecked(True)
            layout.addWidget(help_row(self.pbr, "texture_options"))
            self.delight = QtWidgets.QCheckBox("去除参考光照")
            self.delight.setChecked(True)
            layout.addWidget(help_row(self.delight, "texture_options"))
            primary("生成贴图 / 材质", lambda: self.submit("texture"), "texture")
        else:
            self.rig_check_row = help_row(self._button("1 · 检查模型", lambda: self.submit("rig_check")), "rig_check")
            layout.addWidget(self.rig_check_row)
            self.rig_rows = [self.rig_check_row]
            self.rig_model = self._combo((("Rig v3.0 · 推荐人形", "v3.0-20260909"), ("Rig v2.5 · 生物", "v2.5-20260210")))
            row = help_row(self.rig_model, "rig")
            self.rig_rows.append(row)
            layout.addWidget(row)
            self.rig_type = self._combo((("采用检查结果", "auto"), ("双足", "biped"), ("四足", "quadruped"), ("六足", "hexapod"), ("八足", "octopod"), ("鸟类", "avian"), ("蛇形", "serpentine"), ("水生", "aquatic"), ("其它（v3.0）", "others")))
            row = help_row(self.rig_type, "rig")
            self.rig_rows.append(row)
            layout.addWidget(row)
            self.spec = self._combo((("Tripo 骨骼", "tripo"), ("Mixamo 骨骼（v3.0）", "mixamo"), ("ActorCore（v3.0）", "actorcore"), ("Unity（v3.0）", "unity"), ("Unreal（v3.0）", "unreal"), ("VRM（v3.0）", "vrm")))
            row = help_row(self.spec, "rig")
            self.rig_rows.append(row)
            layout.addWidget(row)
            self.rig_submit_row = primary("自动绑骨", lambda: self.submit("rig"), "rig")
            self.animation = QtWidgets.QComboBox()
            self.animation_row = help_row(self.animation, "retarget")
            layout.addWidget(self.animation_row)
            self.in_place = QtWidgets.QCheckBox("原地动作")
            self.in_place_row = help_row(self.in_place, "in_place")
            layout.addWidget(self.in_place_row)
            self.animation_submit_row = primary("生成动作", lambda: self.submit("retarget"), "retarget")
        layout.addWidget(help_heading("任务与结果", "tasks"))
        self.task_list = QtWidgets.QComboBox()
        self.task_list.currentIndexChanged.connect(self._choose_task)
        layout.addWidget(self.task_list)
        self.task_id = QtWidgets.QLineEdit()
        self.task_id.setReadOnly(True)
        self.task_id.setPlaceholderText("云端任务 ID")
        layout.addWidget(self.task_id)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(help_row(self._button("查询 / 继续等待", self.query), "query"))
        row.addWidget(help_row(self._button("停止等待", self.stop_waiting), "stop"))
        layout.addLayout(row)
        layout.addWidget(help_row(self._button("接回已有任务…", self.recover), "recover"))
        self.fetch_button = self._button("下载模型与预览结果", self.fetch)
        layout.addWidget(help_row(self.fetch_button, "fetch"))
        self.convert_button = self._button("转换 FBX", self.convert)
        layout.addWidget(help_row(self.convert_button, "convert"))
        self.preview = QtWidgets.QLabel()
        self.preview.setAlignment(QtCore.Qt.AlignCenter)
        self.preview.setMaximumHeight(200)
        layout.addWidget(self.preview)
        self.import_button = self._button("导入结果预览分支" if self.feature != Feature.MOTION else "导入带骨架 / 动作的角色", self.import_result)
        layout.addWidget(help_row(self.import_button, "branch"))
        if self.feature == Feature.TEXTURE:
            self.transfer_uv = QtWidgets.QCheckBox("同时应用结果 UV1")
            layout.addWidget(help_row(self.transfer_uv, "transfer_uv"))
        if self.feature in {Feature.UV, Feature.TEXTURE}:
            self.apply_button = self._button("仅将 UV1 应用到原对象" if self.feature == Feature.UV else "复制结果材质到原对象", self.apply_original)
            layout.addWidget(help_row(self.apply_button, "apply_uv" if self.feature == Feature.UV else "apply_material"))
        layout.addWidget(self._button("打开此任务结果文件夹", self.open_folder))
        self.progress = QtWidgets.QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)
        self.status = self._label("等待准备模型")
        self.status.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        layout.addWidget(self.status)

    def set_motion_view(self, view):
        rig = view == "rig"
        self.title_label.setText("绑定" if rig else "动画")
        for row in self.rig_rows:
            row.setVisible(rig)
        self.rig_submit_row.setVisible(rig)
        for row in (self.animation_row, self.in_place_row, self.animation_submit_row):
            row.setVisible(not rig)

    def _guard(self, fn):
        try:
            fn()
        except Exception as exc:
            self.status.setText(str(exc))

    def _api_key(self, region=None):
        return self.service.accounts.credential(region)

    def pick_image(self, edit):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择参考图", "", "参考图 (*.png *.jpg *.jpeg)")
        if path:
            edit.setText(path)

    def prepare(self):
        if self.busy:
            raise WorkflowError("请求正在处理，请等待")
        self.poll_timer.stop()
        operation = self.service.new_operation(self.feature)
        operation = self.service.prepare_input(operation["id"])
        self.active_op = operation["id"]
        self.select_operation(operation["id"])
        snapshot = operation["body"]["snapshot"]
        triangles = sum(item["triangles"] for item in snapshot["objects"])
        self.target.setText("已固定输入：" + "、".join(operation["body"]["target"]["names"]) + " · " + str(triangles) + " 三角面")
        self.status.setText("输入已保存；生成将使用此快照，切换选择不会换掉本次输入")

    def current(self):
        task = self.task_list.currentData()
        if not task:
            raise WorkflowError("请先选择本模块任务")
        return self.tasks.get(task)

    def _start(self, action, fn):
        if self.busy:
            raise WorkflowError("正在处理请求，请等待")
        self.busy = True
        self.prepare_button.setEnabled(False)
        self._select_task()
        self.status.setText({"submit": "上传当前输入并提交 AI 处理…", "query": "查询云端进度…", "fetch": "下载并归档结果…", "convert": "提交 FBX 转换…", "recover": "接回云端任务…"}[action])
        future = self._executor.submit(fn)
        future.add_done_callback(lambda result: self._done.put((action, result)))

    def submit(self, kind):
        if self.busy:
            raise WorkflowError("正在处理请求，请等待")
        parent = None
        if kind in {"rig", "retarget"}:
            parent = self.current()
            key = self._api_key(parent.get("region", "ov"))
            operation_id = parent["operation_id"]
        else:
            key = self._api_key()
            if not self.active_op:
                self.prepare()
            operation_id = self.active_op
        operation = self.service.store.get(operation_id)
        target = Target.from_dict(operation["body"]["target"])
        if self.service.host.current_for(target) != target:
            raise WorkflowError("原模型已变化，请重新准备当前输入")
        if operation["stage"] == "submission_unknown":
            raise WorkflowError("上次提交结果未知，请先核对并接回任务 ID，或明确准备新的模型输入")
        options = {}
        if kind == "uv":
            options["bake"] = self.bake.isChecked()
        elif kind == "texture":
            text_mode = self.guidance.currentData() == "text"
            options = {"prompt": self.prompt.toPlainText().strip() if text_mode else "", "image": self.reference.text() if not text_mode else "",
                       "style_image": self.style.text() if text_mode else "", "model": self.texture_model.currentData(),
                       "quality": self.quality.currentData(), "pbr": self.pbr.isChecked(), "delight": self.delight.isChecked()}
            if not options["prompt"] and not options["image"]:
                raise WorkflowError("请填写材质描述或选择参考图")
            if options["quality"] == "fast" and options["model"] != "v3.5-20260815":
                raise WorkflowError("快速质量只支持纹理 v3.5")
        elif kind == "rig":
            options = {"model": self.rig_model.currentData(), "rig_type": self.rig_type.currentData(), "spec": self.spec.currentData()}
            if options["model"] == "v2.5-20260210" and (options["spec"] != "tripo" or options["rig_type"] == "others"):
                raise WorkflowError("所选骨骼规范或其它骨架类型要求 Rig v3.0")
        elif kind == "retarget":
            options = {"animation": self.animation.currentData(), "in_place": self.in_place.isChecked()}
            if not options["animation"]:
                raise WorkflowError("请选择成功的绑骨任务及其支持的动作")
        self._start("submit", lambda: self.tasks.submit(key, operation_id, kind, options, parent["id"] if parent else None))

    def query(self):
        record = self.current()
        key = self._api_key(record.get("region", "ov"))
        self.poll_timer.start()
        self._start("query", lambda: self.tasks.query(key, record["id"]))

    def _poll(self):
        if self.busy or self.disposed:
            return
        try:
            if self.current()["status"] not in {"queued", "running"}:
                self.poll_timer.stop()
                return
            self.query()
        except Exception as exc:
            self.poll_timer.stop()
            self.status.setText(str(exc))

    def stop_waiting(self):
        self.poll_timer.stop()
        self.status.setText("已停止后续轮询；当前请求会完成，云端任务继续运行，可稍后查询")

    def fetch(self):
        record = self.current()
        key = self._api_key(record.get("region", "ov"))
        self._start("fetch", lambda: self.tasks.fetch(key, record["id"]))

    def convert(self):
        record = self.current()
        key = self._api_key(record.get("region", "ov"))
        self._start("convert", lambda: self.tasks.convert(key, record["id"]))

    def recover(self):
        record = self.current()
        remote, accepted = QtWidgets.QInputDialog.getText(self, "接回已有任务", "填写平台核对的云端任务 ID；此操作只查询，不重新提交")
        if accepted and remote.strip():
            key = self._api_key(record.get("region", "ov"))
            self._start("recover", lambda: self.tasks.recover(key, record["id"], remote.strip()))

    def import_result(self):
        if self.busy:
            raise WorkflowError("请等待当前请求完成")
        record = self.current()
        if not record.get("candidate_id"):
            raise WorkflowError("请先下载 Max 可导入结果；GLB 结果需先转换 FBX")
        result = self.service.apply(record["candidate_id"])
        record["imported"] = result
        self.tasks._save(record)
        self.select_operation(record["operation_id"])
        self.status.setText("已导入结果分支：" + "、".join(result["names"]) + "；可在 Max 中检查")
        self._select_task()

    def apply_original(self):
        if self.busy:
            raise WorkflowError("请等待当前请求完成")
        record = self.current()
        if not record.get("imported"):
            raise WorkflowError("请先导入并检查结果预览分支")
        result = self.service.apply_channels(record["candidate_id"], record["imported"]["handles"],
                                            "uv" if self.feature == Feature.UV else "material",
                                            self.transfer_uv.isChecked() if self.feature == Feature.TEXTURE else False)
        self.status.setText("已应用到原对象：" + "、".join(result["names"]) + "；可使用 Max 撤销")

    def open_folder(self):
        record = self.current()
        folder = self.tasks.root / record["id"]
        folder.mkdir(exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder)))

    def reload_tasks(self, selected=None):
        selected = selected or self.task_list.currentData()
        self.task_list.blockSignals(True)
        self.task_list.clear()
        for record in self.tasks.list():
            self.task_list.addItem(KINDS[record["kind"]] + " · " + STATUS.get(record["status"], record["status"]) + " · " + REGIONS[record.get("region", "ov")]["label"] + " · " + record["id"][:6], record["id"])
        index = self.task_list.findData(selected)
        if index >= 0:
            self.task_list.setCurrentIndex(index)
        self.task_list.blockSignals(False)
        self._select_task()

    def _choose_task(self, *_):
        if self.task_list.currentData():
            record = self.current()
            self.active_op = record["operation_id"]
            operation = self.service.store.get(self.active_op)
            self.target.setText("任务输入：" + "、".join(operation["body"]["target"].get("names", [])))
        self._select_task()

    def _select_task(self, *_):
        record = self.current() if self.task_list.currentData() else None
        ready = bool(record and record["status"] == "success" and not self.busy)
        self.fetch_button.setEnabled(ready and record["kind"] != "rig_check")
        self.convert_button.setEnabled(ready and record["kind"] not in {"rig_check", "convert"} and not record.get("conversion"))
        self.import_button.setEnabled(bool(record and record.get("candidate_id") and not self.busy))
        if hasattr(self, "apply_button"):
            self.apply_button.setEnabled(bool(record and record.get("imported") and not self.busy))
        if not record:
            return
        self.task_id.setText(record.get("task_id") or "")
        self.progress.setValue(int(record.get("progress") or 0))
        if self.feature == Feature.MOTION:
            selected = self.animation.currentData()
            self.animation.clear()
            rig_type = record.get("request", {}).get("rig_type") if record["kind"] == "rig" else None
            for value in ANIMATIONS.get(rig_type, ()):
                self.animation.addItem(value, "preset:" + value)
            index = self.animation.findData(selected)
            if index >= 0:
                self.animation.setCurrentIndex(index)
        preview = record.get("preview")
        self.preview.clear()
        if preview and Path(preview).is_file():
            pixmap = QtGui.QPixmap(preview)
            self.preview.setPixmap(pixmap.scaled(300, 200, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))

    def _drain(self):
        if self.disposed:
            return
        while not self._done.empty():
            action, future = self._done.get_nowait()
            self.busy = False
            self.prepare_button.setEnabled(True)
            try:
                record = future.result()
                self.reload_tasks(record["id"])
                self.active_op = record["operation_id"]
                operation = self.service.store.get(self.active_op)
                self.target.setText("任务输入：" + "、".join(operation["body"]["target"].get("names", [])))
                self.select_operation(self.active_op)
                message = STATUS.get(record["status"], record["status"]) + " · " + KINDS[record["kind"]]
                if record["kind"] == "rig_check" and record["status"] == "success":
                    message += " · " + ("可绑定：" + record.get("rig_type", "") if record.get("riggable") else "不适合绑定，请调整模型后重新准备")
                if action == "fetch":
                    message += " · GLB 与预览已下载，请转换 FBX" if record.get("needs_conversion") else " · 结果已归档，可导入预览分支"
                if record.get("error"):
                    message += " · " + record["error"]
                self.status.setText(message)
                if action in {"submit", "convert", "recover"} and record["status"] in {"queued", "running"}:
                    self.poll_timer.start()
            except Exception as exc:
                self.poll_timer.stop()
                self.reload_tasks()
                self.status.setText(str(exc))

    def dispose(self):
        self.disposed = True
        self.timer.stop()
        self.poll_timer.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)
