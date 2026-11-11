"""Single global account dialog, shared by all four workflows."""
try:
    from PySide6 import QtWidgets
except ImportError:
    from PySide2 import QtWidgets

from ..account import REGIONS
from .style import STYLE
from .help import help_row


class AccountDialog(QtWidgets.QDialog):
    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle("TripoMaxAI · 全局账号设置")
        self.setMinimumWidth(430)
        self.setStyleSheet(STYLE)
        layout = QtWidgets.QVBoxLayout(self)
        form = QtWidgets.QFormLayout()
        self.region = QtWidgets.QComboBox()
        for value, region in REGIONS.items():
            self.region.addItem(region["label"], value)
        self.region.setCurrentIndex(self.region.findData(settings.region))
        form.addRow("服务区域", help_row(self.region, "region"))
        self.key = QtWidgets.QLineEdit()
        self.key.setEchoMode(QtWidgets.QLineEdit.Password)
        self.key.setPlaceholderText("填写该区域 API Key")
        form.addRow("API Key", help_row(self.key, "account"))
        layout.addLayout(form)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QtWidgets.QHBoxLayout()
        clear = QtWidgets.QPushButton("清除本区域 Key")
        clear.clicked.connect(self._clear)
        row.addWidget(clear)
        row.addStretch()
        cancel = QtWidgets.QPushButton("取消")
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        save = QtWidgets.QPushButton("保存设置")
        save.setProperty("primary", True)
        save.clicked.connect(self._save)
        row.addWidget(save)
        layout.addLayout(row)
        self.region.currentIndexChanged.connect(self._load)
        self._load()
        self.finished.connect(lambda _: self.key.clear())

    def _load(self, *_):
        self.key.clear()
        region = self.region.currentData()
        try:
            if self.settings.configured(region):
                self.key.setText(self.settings.credential(region).key)
            self.status.setText(self.settings.load_error or ("已保存此区域 Key" if self.key.text() else "此区域尚未配置"))
        except Exception as exc:
            self.status.setText(str(exc))

    def _save(self):
        try:
            self.settings.save(self.region.currentData(), self.key.text())
            self.accept()
        except Exception as exc:
            self.status.setText(str(exc))

    def _clear(self):
        try:
            self.settings.clear(self.region.currentData())
            self.key.clear()
            self.status.setText("已清除本区域 Key")
        except Exception as exc:
            self.status.setText(str(exc))
