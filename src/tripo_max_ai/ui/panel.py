"""Studio / API workspaces sharing the original Tripo Bridge and Max host."""
from __future__ import annotations

from pathlib import Path

try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets

from ..domain import Feature, LABELS
from .. import __version__
from .mesh import MeshWidget
from .studio_tool import StudioToolWidget
from .creation import CreationWidget
from .studio import StudioWidget
from .studio_session import StudioSessionWidget
from .bridge_page import BridgePage
from .processing import ProcessingWidget
from .style import STYLE
from .account import AccountDialog
from .help import help_row
from ..account import REGIONS

STAGE_LABELS = {"draft": "草稿", "preparing": "导出输入", "input_ready": "输入就绪", "submitting": "提交中",
                "queued": "排队中", "processing": "AI 处理中", "candidate_ready": "候选就绪",
                "failed": "失败", "submission_unknown": "提交结果未知", "stopped_waiting": "已停止等待"}


class TripoPanel(QtWidgets.QDockWidget):
    def __init__(self, service, parent=None):
        super().__init__("TripoMaxAI", parent)
        self.setObjectName("TripoMaxAI_Dock")
        self.setAllowedAreas(QtCore.Qt.LeftDockWidgetArea | QtCore.Qt.RightDockWidgetArea)
        self.setFeatures(QtWidgets.QDockWidget.DockWidgetMovable | QtWidgets.QDockWidget.DockWidgetFloatable | QtWidgets.QDockWidget.DockWidgetClosable)
        self.service = service
        self.feature = Feature.CREATE
        self.active = {}
        self._disposed = False
        self._history_revision = None
        self._build()
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(1500)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self.refresh()

    def _build(self):
        root = QtWidgets.QWidget()
        root.setObjectName("TripoMaxAICard")
        root.setStyleSheet(STYLE)
        root.setMinimumWidth(430)
        root.setMinimumHeight(560)
        layout = QtWidgets.QVBoxLayout(root)
        layout.setContentsMargins(6,6,6,6)
        layout.setSpacing(5)
        header = QtWidgets.QHBoxLayout()
        logo = QtWidgets.QLabel()
        pixmap = QtGui.QPixmap(str(Path(__file__).parent / "assets/TripoLogo.png"))
        logo.setPixmap(pixmap.scaled(68,24,QtCore.Qt.KeepAspectRatio,QtCore.Qt.SmoothTransformation))
        header.addWidget(logo)
        header.addWidget(QtWidgets.QLabel("TripoMaxAI · " + __version__ + " 开发版"))
        header.addStretch()
        layout.addLayout(header)
        self.workspace_preferences = QtCore.QSettings("TripoMaxAI", "Workspace")
        self.workspace_mode = QtWidgets.QTabBar()
        self.workspace_mode.setExpanding(True)
        self.workspace_mode.addTab("Studio 模式")
        self.workspace_mode.addTab("API 模式")
        self.workspace_mode.addTab("导入服务")
        self.workspace_mode.addTab("账号")
        self.workspace_mode.setCurrentIndex(0 if self.workspace_preferences.value("interfaceMode", "api") == "studio" else 1)
        layout.addWidget(help_row(self.workspace_mode,"workspace_modes"))
        self.api_account = QtWidgets.QWidget()
        account_row = QtWidgets.QHBoxLayout(self.api_account)
        account_row.setContentsMargins(0,0,0,0)
        self.account_status = QtWidgets.QLabel()
        account_row.addWidget(self.account_status)
        account_row.addStretch()
        account_button = QtWidgets.QPushButton("账号设置…")
        account_button.clicked.connect(self._account_settings)
        account_row.addWidget(help_row(account_button,"account"))
        layout.addWidget(self.api_account)
        self._account_status()
        body = QtWidgets.QHBoxLayout()
        body.setSpacing(5)
        self.tabs = QtWidgets.QListWidget()
        self.tabs.setObjectName("TripoNavigation")
        self.tabs.setFixedWidth(74)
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
        self.studio = StudioWidget(on_bridge_requested=self.open_bridge_page)
        self.studio.window_panel = self
        self.widgets["studio"] = self.studio
        self.widgets["upscale"] = StudioToolWidget("upscale",self._open_studio_workspace)
        self.widgets["pbr"] = StudioToolWidget("pbr",self._open_studio_workspace,self._open_pbr_texture)
        self.widgets["upscale"].window_panel = self
        self.widgets["pbr"].window_panel = self
        self.widgets[Feature.REPAINT].studio_open = self._open_studio_workspace
        self.widget_indices = {}
        for key,widget in self.widgets.items():
            # Qt defaults add margins independently to every nested form/card.
            # Cap those defaults while retaining existing zero-margin help rows.
            for child_layout in widget.findChildren(QtWidgets.QLayout):
                margins = child_layout.contentsMargins()
                child_layout.setContentsMargins(*(max(0,min(value,5)) for value in
                    (margins.left(),margins.top(),margins.right(),margins.bottom())))
                if isinstance(child_layout,QtWidgets.QFormLayout):
                    child_layout.setHorizontalSpacing(6)
                    child_layout.setVerticalSpacing(4)
                else:
                    spacing = child_layout.spacing()
                    child_layout.setSpacing(5 if spacing < 0 else min(spacing,5))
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
                      ("绑定",Feature.MOTION,"rig"),("动画",Feature.MOTION,"retarget")]
        self.page_keys = [page[1] for page in self.pages]
        for label,key,view in self.pages:
            item = QtWidgets.QListWidgetItem(label)
            item.setTextAlignment(QtCore.Qt.AlignCenter)
            item.setSizeHint(QtCore.QSize(70,36))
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
        self.api_workspace = QtWidgets.QWidget()
        self.api_workspace.setLayout(body)
        self.studio_workspace = StudioSessionWidget(self.studio.bridge,self.service.root,
                                                  self._expand_studio,"cn",
                                                  open_bridge=self.open_bridge_page)
        self.bridge_page = BridgePage()
        self.workspace = QtWidgets.QStackedWidget()
        self.workspace.addWidget(self.studio_workspace)
        self.workspace.addWidget(self.api_workspace)
        self.workspace.addWidget(self.bridge_page)
        self.account_page = self.studio_workspace.account_page
        self.workspace.addWidget(self.account_page)
        layout.addWidget(self.workspace,1)
        self.tabs.currentRowChanged.connect(self._switch)
        self.creation.generationPageChanged.connect(self._sync_creation_navigation)
        self.setWidget(root)
        self.resize(460,800)
        self.tabs.setCurrentRow(1)
        self.workspace_mode.currentChanged.connect(self._workspace_mode_changed)
        self._workspace_mode_changed(self.workspace_mode.currentIndex())

    def _workspace_mode_changed(self,index):
        studio = index == 0
        self.workspace.setCurrentIndex(index)
        self.api_account.setVisible(index == 1)
        if index < 2:
            self.workspace_preferences.setValue("interfaceMode","studio" if studio else "api")
        pages = (self.studio_workspace,self.api_workspace,self.bridge_page,self.account_page)
        for position,page in enumerate(pages):
            is_active = position == index
            policy = page.sizePolicy()
            policy.setHorizontalPolicy(QtWidgets.QSizePolicy.Preferred if is_active else QtWidgets.QSizePolicy.Ignored)
            policy.setVerticalPolicy(QtWidgets.QSizePolicy.Preferred if is_active else QtWidgets.QSizePolicy.Ignored)
            page.setSizePolicy(policy)
        if studio:
            self.studio_workspace.activate()
        if index == 3:
            self.account_page.activate()

    def open_bridge_page(self):
        """Single-dock entry point: show the embedded import-service page."""
        self.workspace_mode.setCurrentIndex(2)
        self.show()
        self.raise_()
        return True

    def _open_studio_workspace(self):
        if self.workspace_mode.currentIndex() == 0:
            self.studio_workspace.activate()
        else:
            self.workspace_mode.setCurrentIndex(0)

    def _expand_studio(self):
        self.setFloating(True)
        self.resize(1280,900)
        self.show()
        self.raise_()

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

    def _account_status(self):
        settings = self.service.accounts
        self.account_status.setText(REGIONS[settings.region]["label"] + " · " + ("Key 已保存" if settings.configured() else "未设置 Key"))

    def _account_settings(self):
        dialog = AccountDialog(self.service.accounts, self)
        dialog.exec_() if hasattr(dialog, "exec_") else dialog.exec()
        self._account_status()
        dialog.deleteLater()

    def _switch(self,index):
        if index < 0:
            return
        _,self.feature,view = self.pages[index]
        widget = self.widgets[self.feature]
        self.stack.setCurrentIndex(self.widget_indices[self.feature])
        self.footer_stack.setCurrentIndex(self.widget_indices[self.feature])
        self.footer_stack.setFixedHeight(80 if self.feature == Feature.CREATE else 44 if hasattr(widget, "footer") else 0)
        if self.feature == Feature.CREATE:
            self.creation.set_generation_page(view)
        elif self.feature in {Feature.PARTS,Feature.RETOPO,Feature.REPAINT}:
            widget.set_view(view)
        elif self.feature == Feature.MOTION:
            widget.set_motion_view(view)
        for key,page in self.widgets.items():
            policy = page.sizePolicy()
            policy.setVerticalPolicy(QtWidgets.QSizePolicy.Preferred if key == self.feature else QtWidgets.QSizePolicy.Ignored)
            page.setSizePolicy(policy)
        self.stack.adjustSize()

    def _selected(self, feature, operation_id):
        self.active[feature] = operation_id
        self.refresh()

    def refresh(self):
        if self._disposed:
            return
        operations = self.service.store.list()
        revision = tuple((item["id"], item["revision"]) for item in operations)
        if revision == self._history_revision:
            return
        self._history_revision = revision
        self.history.clear()
        for operation in operations:
            feature = Feature(operation["feature"])
            names = operation["body"]["target"].get("names", [])
            row = QtWidgets.QTreeWidgetItem([LABELS[feature] + " · " + ("、".join(names) or "新模型"), STAGE_LABELS.get(operation["stage"], operation["stage"])])
            row.setData(0, QtCore.Qt.UserRole, operation["id"])
            self.history.addTopLevelItem(row)
        self.history.resizeColumnToContents(0)

    def _select_history(self, item, column):
        operation_id = item.data(0, QtCore.Qt.UserRole)
        operation = self.service.store.get(operation_id)
        feature = Feature(operation["feature"])
        self.active[feature] = operation_id
        records = [record for record in self.widgets[feature].tasks.list() if record["operation_id"] == operation_id]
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
        self.tabs.setCurrentRow(row)
        widget = self.widgets[feature]
        records = [record for record in widget.tasks.list() if record["operation_id"] == operation_id]
        if records:
            widget.task_list.setCurrentIndex(widget.task_list.findData(records[0]["id"]))
        if feature != Feature.CREATE:
            widget.active_op = operation_id
            widget.target.setText("任务输入：" + "、".join(operation["body"]["target"].get("names", [])))

    def closeEvent(self, event):
        self.hide()
        event.ignore()

    def dispose(self):
        self._disposed = True
        self.timer.stop()
        self.studio_workspace.dispose()
        self.bridge_page.dispose()
        for widget in self.widgets.values():
            widget.dispose()
        self.service.accounts.close()
