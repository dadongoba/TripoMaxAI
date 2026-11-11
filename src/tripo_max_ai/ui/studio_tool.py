"""Explicit Studio-only workflows, preserving the original Bridge return path."""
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
        layout.setAlignment(QtCore.Qt.AlignTop)
        layout.addWidget(help_heading(title, "studio_texture_tools"))
        card = QtWidgets.QGroupBox("Tripo Studio")
        form = QtWidgets.QVBoxLayout(card)
        self.status = QtWidgets.QLabel("Studio 专属处理")
        self.status.setAlignment(QtCore.Qt.AlignCenter)
        self.status.setMinimumHeight(64)
        form.addWidget(self.status)
        self.exported_path = None
        prepare = QtWidgets.QPushButton("准备当前 Max 模型文件")
        prepare.clicked.connect(lambda: self._run(self.prepare_model))
        form.addWidget(help_row(prepare, "prepare"))
        folder = QtWidgets.QPushButton("打开已准备文件的位置")
        folder.clicked.connect(lambda: self._run(self.open_prepared_folder))
        form.addWidget(folder)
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
        button.setMinimumHeight(36)
        button.clicked.connect(lambda: self._run(open_studio))
        self.footer = help_row(button, "studio_texture_tools")

    def prepare_model(self):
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

    def _run(self, action):
        try:
            action()
            if getattr(action, "__name__", "") == "open_studio":
                self.status.setText("已打开 Studio；选择相应工具，完成后通过 Bridge 发送回 Max")
        except Exception as exc:
            self.status.setText(str(exc))

    def dispose(self):
        pass
