from pathlib import Path
root=Path(r'E:\AIPJ\TripoMaxAI'); src=root/'src/tripo_max_ai'
def edit(rel,old,new):
    p=src/rel;text=p.read_text(encoding='utf-8')
    if old not in text: raise RuntimeError('Missing '+rel+' '+old[:65])
    p.write_text(text.replace(old,new),encoding='utf-8')
# Persistent footer and collapsed model parameter details.
edit('ui/creation.py','        self.advanced_rows = {}','''        self.advanced_rows = {}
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
        self.advanced_toggle.toggled.connect(expand)''')
edit('ui/creation.py','            options.addRow(label, row)\n            self.advanced_rows[key] = (row, options.labelForField(row))','            advanced_form.addRow(label, row)\n            self.advanced_rows[key] = (row, advanced_form.labelForField(row))')
edit('ui/creation.py','        form.addWidget(help_row(self.submit_button, lambda: "create_" + self.mode.currentData()))','        self.footer = help_row(self.submit_button, lambda: "create_" + self.mode.currentData())')
# Image count is explicit independent requests; do not invent an undocumented API n parameter.
edit('ui/creation.py','        self.image_model.currentIndexChanged.connect(self._image_model_changed)','''        self.image_count = QtWidgets.QSpinBox()
        self.image_count.setRange(1,4)
        image_form.addRow("图片数量", help_row(self.image_count, "image_count"))
        self.image_model.currentIndexChanged.connect(self._image_model_changed)''')
edit('ui/creation.py','"image_background": self.image_background.currentData()}','"image_background": self.image_background.currentData(), "image_count": self.image_count.value()}')
edit('ui/creation.py','        self._start("submit", lambda: self.tasks.submit(key, operation["id"], mode, prompt, images, settings))','''        count = self.image_count.value() if mode in {"text_image", "edit_image"} else 1
        def submit_requests():
            record = None
            for _ in range(count):
                # Each returned ID is saved before continuing. Any error stops remaining submissions.
                record = self.tasks.submit(key, operation["id"], mode, prompt, images, dict(settings))
            return record
        self._start("submit", submit_requests)''')
# Add generation source filename in result help without putting explanatory copy in main UI.
edit('ui/mesh.py','        if self.window().studio is not None:\n            self.window().studio.connect()','        if getattr(self, "studio_open", None):\n            self.studio_open()')
# Processing forms: large input card, fixed bottom generation actions and separate rig / animation views.
edit('ui/processing.py','        self.prepare_button = self._button("准备当前模型", self.prepare)\n        layout.addWidget(help_row(self.prepare_button, "prepare"))\n        self.target = self._label("尚未准备当前模型")\n        layout.addWidget(self.target)','''        input_card = QtWidgets.QGroupBox("模型输入")
        source = QtWidgets.QVBoxLayout(input_card)
        self.target = self._label("请选择当前 Max 模型")
        self.target.setMinimumHeight(110)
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
            button.setMinimumHeight(40)
            row = help_row(button, topic)
            self.footer_layout.addWidget(row)
            return row''')
edit('ui/processing.py','            layout.addWidget(help_row(self._button("生成 UV", lambda: self.submit("uv")), "uv"))','            primary("生成 UV", lambda: self.submit("uv"), "uv")')
edit('ui/processing.py','            layout.addWidget(help_row(self._button("生成贴图 / 材质", lambda: self.submit("texture")), "texture"))','            primary("生成贴图 / 材质", lambda: self.submit("texture"), "texture")')
edit('ui/processing.py','            layout.addWidget(help_row(self._button("1 · 检查模型", lambda: self.submit("rig_check")), "rig_check"))','            self.rig_check_row = help_row(self._button("1 · 检查模型", lambda: self.submit("rig_check")), "rig_check")\n            layout.addWidget(self.rig_check_row)\n            self.rig_rows = [self.rig_check_row]')
for attr,topic in [('rig_model','rig'),('rig_type','rig'),('spec','rig')]:
    edit('ui/processing.py',f'            layout.addWidget(help_row(self.{attr}, "{topic}"))',f'            row = help_row(self.{attr}, "{topic}")\n            self.rig_rows.append(row)\n            layout.addWidget(row)')
edit('ui/processing.py','            layout.addWidget(help_row(self._button("2 · 自动绑骨", lambda: self.submit("rig")), "rig"))','            self.rig_submit_row = primary("自动绑骨", lambda: self.submit("rig"), "rig")')
edit('ui/processing.py','            layout.addWidget(help_row(self.animation, "retarget"))','            self.animation_row = help_row(self.animation, "retarget")\n            layout.addWidget(self.animation_row)')
edit('ui/processing.py','            layout.addWidget(help_row(self.in_place, "in_place"))','            self.in_place_row = help_row(self.in_place, "in_place")\n            layout.addWidget(self.in_place_row)')
edit('ui/processing.py','            layout.addWidget(help_row(self._button("3 · 生成动作", lambda: self.submit("retarget")), "retarget"))','            self.animation_submit_row = primary("生成动作", lambda: self.submit("retarget"), "retarget")')
edit('ui/processing.py','    def _guard(self, fn):','''    def set_motion_view(self, view):
        rig = view == "rig"
        for row in self.rig_rows:
            row.setVisible(rig)
        self.rig_submit_row.setVisible(rig)
        for row in (self.animation_row, self.in_place_row, self.animation_submit_row):
            row.setVisible(not rig)

    def _guard(self, fn):''')
# Shared Studio handoff pages: exact vendor-only tools remain vendor workflows, clearly named.
(src/'ui/studio_tool.py').write_text('''"""Explicit Studio-only workflows, preserving the original Bridge return path."""
try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets
from .help import help_heading, help_row

class StudioToolWidget(QtWidgets.QWidget):
    def __init__(self, kind, open_studio, open_texture=None, parent=None):
        super().__init__(parent)
        title = {"upscale":"纹理放大", "pbr":"PBR 生成"}[kind]
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.addWidget(help_heading(title, "studio_texture_tools"))
        card = QtWidgets.QGroupBox("Tripo Studio")
        form = QtWidgets.QVBoxLayout(card)
        self.status = QtWidgets.QLabel("Studio 专属处理")
        self.status.setAlignment(QtCore.Qt.AlignCenter)
        self.status.setMinimumHeight(200)
        form.addWidget(self.status)
        bridge = QtWidgets.QPushButton("打开 Bridge 状态与设置")
        bridge.clicked.connect(lambda: self._run(lambda: self.window_panel.studio.bridge.show_original_panel()))
        form.addWidget(help_row(bridge, "studio"))
        if kind == "pbr" and open_texture:
            native = QtWidgets.QPushButton("进入 AI 贴图生成 PBR")
            native.clicked.connect(open_texture)
            form.addWidget(help_row(native, "pbr_route"))
        layout.addWidget(card)
        layout.addStretch()
        button = QtWidgets.QPushButton("在 Studio 使用" + title)
        button.setProperty("primary", True)
        button.setMinimumHeight(40)
        button.clicked.connect(lambda: self._run(open_studio))
        self.footer = help_row(button, "studio_texture_tools")

    def _run(self, action):
        try:
            action()
            self.status.setText("已打开 Studio；选择相应工具，完成后通过 Bridge 发送回 Max")
        except Exception as exc:
            self.status.setText(str(exc))

    def dispose(self):
        pass
''',encoding='utf-8')
# Replace only panel layout/routing; keep account persistence, history and disposal.
p=src/'ui/panel.py';text=p.read_text(encoding='utf-8');text=text.replace('from ..domain import Feature, LABELS','from ..domain import Feature, LABELS\nfrom .. import __version__\nfrom .mesh import MeshWidget\nfrom .studio_tool import StudioToolWidget')
a=text.index('    def _build(self):');b=text.index('    def _account_status(self):',a)
text=text[:a]+'''    def _build(self):
        root = QtWidgets.QWidget()
        root.setObjectName("TripoMaxAICard")
        root.setStyleSheet(STYLE)
        root.setMinimumWidth(430)
        root.setMinimumHeight(640)
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(8,8,8,8)
        layout.setSpacing(8)
        header = QtWidgets.QHBoxLayout()
        logo = QtWidgets.QLabel()
        pixmap = QtGui.QPixmap(str(Path(__file__).parent / "assets/TripoLogo.png"))
        logo.setPixmap(pixmap.scaled(68,24,QtCore.Qt.KeepAspectRatio,QtCore.Qt.SmoothTransformation))
        header.addWidget(logo)
        header.addWidget(QtWidgets.QLabel("TripoMaxAI · " + __version__))
        header.addStretch()
        layout.addLayout(header)
        account_row = QtWidgets.QHBoxLayout()
        self.account_status = QtWidgets.QLabel()
        account_row.addWidget(self.account_status)
        account_row.addStretch()
        account_button = QtWidgets.QPushButton("账号设置…")
        account_button.clicked.connect(self._account_settings)
        account_row.addWidget(help_row(account_button,"account"))
        layout.addLayout(account_row)
        self._account_status()
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(8)
        self.tabs = QtWidgets.QListWidget()
        self.tabs.setObjectName("TripoNavigation")
        self.tabs.setFixedWidth(80)
        self.tabs.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        body.addWidget(self.tabs)
        content = QtWidgets.QVBoxLayout()
        self.stack = QtWidgets.QStackedWidget()
        self.footer_stack = QtWidgets.QStackedWidget()
        self.creation = CreationWidget(self.service,lambda op:self._selected(Feature.CREATE,op))
        self.widgets = {Feature.CREATE:self.creation}
        for feature in (Feature.PARTS,Feature.RETOPO,Feature.UV,Feature.TEXTURE,Feature.REPAINT,Feature.MOTION):
            cls = MeshWidget if feature in {Feature.PARTS,Feature.RETOPO,Feature.REPAINT} else ProcessingWidget
            self.widgets[feature] = cls(self.service,feature,lambda op,feature=feature:self._selected(feature,op))
        self.studio = StudioWidget()
        self.widgets["studio"] = self.studio
        self.widgets["upscale"] = StudioToolWidget("upscale",self.studio.open_studio)
        self.widgets["pbr"] = StudioToolWidget("pbr",self.studio.open_studio,self._open_pbr_texture)
        self.widgets["upscale"].window_panel = self
        self.widgets["pbr"].window_panel = self
        self.widgets[Feature.REPAINT].studio_open = self.studio.open_studio
        self.widget_indices = {}
        for key,widget in self.widgets.items():
            self.widget_indices[key] = self.stack.addWidget(widget)
            footer = getattr(widget,"footer",None)
            if footer is None:
                footer = QtWidgets.QWidget()
                footer.setMaximumHeight(0)
            self.footer_stack.addWidget(footer)
        self.pages = [("图片",Feature.CREATE,"image"),("模型",Feature.CREATE,"model"),
                      ("部件拆分",Feature.PARTS,"segment"),("部件补全",Feature.PARTS,"complete"),
                      ("重拓扑",Feature.RETOPO,"retopology"),("展UV",Feature.UV,None),
                      ("贴图",Feature.TEXTURE,None),("局部重绘",Feature.REPAINT,"repaint"),
                      ("纹理放大","upscale",None),("PBR","pbr",None),
                      ("绑定",Feature.MOTION,"rig"),("动画",Feature.MOTION,"retarget"),
                      ("Studio","studio",None)]
        self.page_keys = [page[1] for page in self.pages]
        for label,key,view in self.pages:
            item = QtWidgets.QListWidgetItem(label)
            item.setTextAlignment(QtCore.Qt.AlignCenter)
            item.setSizeHint(QtCore.QSize(76,48))
            self.tabs.addItem(item)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self.stack)
        content.addWidget(scroll,1)
        content.addWidget(self.footer_stack)
        history_toggle = QtWidgets.QToolButton()
        history_toggle.setText("任务历史")
        history_toggle.setCheckable(True)
        self.history = QtWidgets.QTreeWidget()
        self.history.setHeaderLabels(["需求与来源","状态"])
        self.history.setRootIsDecorated(False)
        self.history.setMaximumHeight(110)
        self.history.itemClicked.connect(self._select_history)
        self.history.hide()
        history_toggle.toggled.connect(self.history.setVisible)
        content.addWidget(history_toggle)
        content.addWidget(self.history)
        button = QtWidgets.QPushButton("打开插件数据目录")
        button.clicked.connect(lambda:QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(self.service.root))))
        content.addWidget(button)
        body.addLayout(content,1)
        layout.addLayout(body,1)
        self.tabs.currentRowChanged.connect(self._switch)
        self.creation.category.currentChanged.connect(self._sync_creation_navigation)
        self.setWidget(root)
        self.resize(480,900)
        self.tabs.setCurrentRow(1)

    def _sync_creation_navigation(self,*_):
        if self.feature != Feature.CREATE:
            return
        row = 0 if self.creation._active_category == "image" else 1
        self.tabs.blockSignals(True)
        self.tabs.setCurrentRow(row)
        self.tabs.blockSignals(False)

    def _open_pbr_texture(self):
        self.tabs.setCurrentRow(self.page_keys.index(Feature.TEXTURE))
        self.widgets[Feature.TEXTURE].pbr.setChecked(True)

'''+text[b:]
a=text.index('    def _switch(self, index):');b=text.index('    def _selected(',a)
text=text[:a]+'''    def _switch(self,index):
        if index < 0:
            return
        _,self.feature,view = self.pages[index]
        widget = self.widgets[self.feature]
        self.stack.setCurrentIndex(self.widget_indices[self.feature])
        self.footer_stack.setCurrentIndex(self.widget_indices[self.feature])
        if self.feature == Feature.CREATE:
            if view == "image":
                self.creation.category.setCurrentIndex(2)
            elif self.creation._active_category == "image":
                self.creation.category.setCurrentIndex(0)
        elif self.feature in {Feature.PARTS,Feature.RETOPO,Feature.REPAINT}:
            widget.set_view(view)
        elif self.feature == Feature.MOTION:
            widget.set_motion_view(view)
        for key,page in self.widgets.items():
            policy = page.sizePolicy()
            policy.setVerticalPolicy(QtWidgets.QSizePolicy.Preferred if key == self.feature else QtWidgets.QSizePolicy.Ignored)
            page.setSizePolicy(policy)
        self.stack.adjustSize()

'''+text[b:]
text=text.replace('        self.tabs.setCurrentIndex(self.page_keys.index(feature))','''        records = [record for record in self.widgets[feature].tasks.list() if record["operation_id"] == operation_id]
        row = self.page_keys.index(feature)
        if records:
            mode = records[0].get("mode")
            kind = records[0].get("kind")
            if feature == Feature.CREATE:
                row = 0 if mode in {"text_image","edit_image","views"} else 1
            elif feature == Feature.PARTS and kind == "complete":
                row += 1
            elif feature == Feature.MOTION and kind == "retarget":
                row += 1
        self.tabs.setCurrentRow(row)''')
p.write_text(text,encoding='utf-8')
p=src/'ui/style.py';text=p.read_text(encoding='utf-8');text+='''
STYLE += """
QWidget#TripoMaxAICard { background:#252729; }
QListWidget#TripoNavigation { background:#1b1d1f; border:none; border-radius:8px; outline:0; }
QListWidget#TripoNavigation::item { color:#e2e2e2; padding:4px 0; border-bottom:1px solid #2b2d30; }
QListWidget#TripoNavigation::item:selected { color:#ffe000; background:#292c2f; border-left:3px solid #ffe000; }
QListWidget#TripoNavigation::item:hover { background:#303236; }
QPushButton[primary="true"] { background:#ffe000; color:#171717; border:1px solid #ffe000; border-radius:18px; padding:9px 12px; }
QPushButton[primary="true"]:hover { background:#ffeb55; }
QPushButton[primary="true"]:disabled { background:#3b3d40; color:#777; border-color:#3b3d40; }
"""
''';p.write_text(text,encoding='utf-8')
print('Reorganized navigation, fixed action footers, grouped settings and Studio tool handoffs.')
