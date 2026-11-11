from pathlib import Path
root=Path(r'E:\AIPJ\TripoMaxAI'); src=root/'src/tripo_max_ai'
def edit(rel,old,new):
    p=src/rel;text=p.read_text(encoding='utf-8')
    if old not in text: raise RuntimeError('Missing '+rel+' '+old[:60])
    p.write_text(text.replace(old,new),encoding='utf-8')
p=src/'ui/help.py';text=p.read_text(encoding='utf-8');text=text.replace('TOPICS = {','''TOPICS = {
    "image_count": ("图片数量", "1–4 张分别提交独立图片任务，每张单独计费。所有已返回任务 ID 都会保存；任一请求失败或结果未知时，停止后续提交，请先核对任务列表和平台记录。\\n\\n不会把数量作为不受支持的 API 参数提交。四视图始终为一个独立任务。"),
    "segment": ("部件拆分", "准备当前 Max 模型，选择几何拆分 v1 或语义拆分 v2 Beta。v2 可选粒度、按连通性拆分或分区参考图；提供参考图时服务忽略粒度与连通性。\\n\\n结果作为新分支导入，保留原对象。可在 Max 检查真实部件名称，再用同一成功拆分任务进行补全或按部件重绘。实际适用性以服务返回为准。"),
    "complete": ("部件补全", "必须选择本插件中已成功的原始部件拆分任务，不直接把任意网格当作已拆分模型提交。选择 AI 几何补全或快速封口；部件名留空表示全部补全。\\n\\n本任务使用拆分时的区域、原对象和输入快照；原对象变化后需重新拆分。结果作为独立分支导入。"),
    "retopology": ("重拓扑", "v3.0 / v2.0 智能重拓扑支持自适应，或 500–20,000 三角面、500–10,000 四边面。v3.0 可同步展开 UV，但不提供展开预览图；需要预览图时使用展UV。\\n\\nv1.0 为基础减面，必须填写目标面数：三角面最高 200 万，四边面最高 15 万，不提交烘焙和部件参数。结果单独导入，不覆盖原修改器。"),
    "repaint": ("局部重绘", "插件内使用公开贴图 API 的 part_names，仅重新生成已拆分模型中指定部件的贴图。选择成功拆分任务，填写实际部件名称与新材质描述。结果作为独立分支导入后检查。\\n\\n此方式按部件限定范围，不提供像素蒙版或三维画笔。Studio 的画笔重绘使用专属入口，需要在 Studio 中选择 / 上传资产并编辑，完成后通过原 Bridge 发送回 Max。"),
    "mesh_parts": ("部件名称", "填写拆分结果中的真实部件名称，使用逗号分隔。补全时留空表示全部部件；部件局部重绘时必须至少填写一个名称。\\n\\n界面不猜测或虚构返回部件名；可先下载并导入拆分结果，在 Max 中检查。服务器会核对提交的名称。"),
    "studio_texture_tools": ("Studio 专属纹理工具", "本次公开 API 文档中未找到与 Studio 画笔蒙版重绘、纯纹理放大、独立 PBR 转换完全对应的接口。这些入口通过原版 Bridge 连接并打开 Studio，实际处理在 Studio 中进行。\\n\\n当前 Max 模型可先在本页准备并导出 FBX，然后在 Studio 手动上传。完成后使用 Studio 发送到 Max。不会将 8K 重新生成贴图写成原贴图放大，也不会将按部件生成写成画笔重绘。Studio 登录、权限与费用由 Studio 管理。"),
    "pbr_route": ("PBR 生成路径", "AI 贴图页开启 PBR，可在生成 / 重新生成贴图时请求 PBR 材质；表面外观可能改变。\\n\\n如需使用截图中的 Studio 独立 PBR 工具，请在 Studio 页面处理并通过 Bridge 接回。这两种流程在界面中分别标明。"),''')
p.write_text(text,encoding='utf-8')
# Hand off an explicitly exported Max file without silently uploading it.
edit('ui/studio_tool.py','        form.addWidget(self.status)','''        form.addWidget(self.status)
        self.exported_path = None
        prepare = QtWidgets.QPushButton("准备当前 Max 模型文件")
        prepare.clicked.connect(lambda: self._run(self.prepare_model))
        form.addWidget(help_row(prepare, "prepare"))
        folder = QtWidgets.QPushButton("打开已准备文件的位置")
        folder.clicked.connect(lambda: self._run(self.open_prepared_folder))
        form.addWidget(folder)''')
edit('ui/studio_tool.py','    def _run(self, action):','''    def prepare_model(self):
        from ..domain import Feature
        service = self.window_panel.service
        operation = service.new_operation(Feature.TEXTURE)
        operation = service.prepare_input(operation["id"])
        self.exported_path = operation["body"]["snapshot"]["path"]
        self.status.setText("已导出：" + self.exported_path)

    def open_prepared_folder(self):
        from pathlib import Path
        try:
            from PySide6 import QtGui
        except ImportError:
            from PySide2 import QtGui
        if not self.exported_path:
            raise RuntimeError("请先准备当前模型文件")
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(Path(self.exported_path).parent)))

    def _run(self, action):''')
edit('ui/studio_tool.py','            self.status.setText("已打开 Studio；选择相应工具，完成后通过 Bridge 发送回 Max")','            if getattr(action, "__name__", "") == "open_studio":\n                self.status.setText("已打开 Studio；选择相应工具，完成后通过 Bridge 发送回 Max")')
# Image ratios are only sent to the documented banana family.
edit('ui/creation.py','        self.image_count = QtWidgets.QSpinBox()','''        self.image_ratio = QtWidgets.QComboBox()
        self.image_ratio.addItems(["1:1", "16:9", "9:16", "4:3", "3:4"])
        self.image_ratio_row = help_row(self.image_ratio, "image_options")
        image_form.addRow("图片比例", self.image_ratio_row)
        self.image_ratio_label = image_form.labelForField(self.image_ratio_row)
        self.image_count = QtWidgets.QSpinBox()''')
edit('ui/creation.py','"image_background": self.image_background.currentData(), "image_count": self.image_count.value()}','"image_background": self.image_background.currentData(), "image_count": self.image_count.value(),\n                    "image_aspect_ratio": self.image_ratio.currentText()}')
edit('ui/creation.py','        for widget in (self.image_background_row, self.image_background_label):','        for widget in (self.image_ratio_row, self.image_ratio_label):\n            widget.setVisible(model in {"banana", "banana_pro", "banana2"})\n        for widget in (self.image_background_row, self.image_background_label):')
edit('image_generation.py','        if model.startswith("chat_image_2"):\n            body["quality"]','        if model in {"banana", "banana_pro", "banana2"}:\n            body["aspect_ratio"] = settings.get("image_aspect_ratio", "1:1")\n        if model.startswith("chat_image_2"):\n            body["quality"]')
edit('image_generation.py','    if model.startswith("chat_image_2"):\n        qualities','    if model in {"banana", "banana_pro", "banana2"} and settings.get("image_aspect_ratio", "1:1") not in {"1:1", "16:9", "9:16", "4:3", "3:4"}:\n        raise WorkflowError("不支持的图片比例")\n    if model.startswith("chat_image_2"):\n        qualities')
# Actual package version must drive the dock title and installer marker.
for rel in ['__init__.py']:
    p=src/rel;text=p.read_text(encoding='utf-8').replace('0.2.4','0.3.0');p.write_text(text,encoding='utf-8')
p=root/'install.py';text=p.read_text(encoding='utf-8').replace('"version": "0.2.3"','"version": "0.3.0"');p.write_text(text,encoding='utf-8')
for rel in ['scripts/build_bundle.py','README.md','RUNNING.md']:
    p=root/rel;text=p.read_text(encoding='utf-8').replace('0.2.4','0.3.0');p.write_text(text,encoding='utf-8')
print('Added help for all new controls, explicit Studio export handoff, image ratios and 0.3.0 version markers.')
