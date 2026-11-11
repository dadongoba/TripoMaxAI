"""Reuse the original Bridge code; never start a second server on its port."""
import importlib
import sys

from .domain import WorkflowError


class BridgeAdapter:
    def __init__(self):
        self.package = None
        self.owned = False

    def connect(self):
        if self.package is not None:
            return self.package
        # An already installed Bridge keeps its original server, queue and importer.
        try:
            package = importlib.import_module("Tripo3d_3dsMax_Bridge")
        except ModuleNotFoundError as exc:
            if exc.name != "Tripo3d_3dsMax_Bridge":
                raise
            package = importlib.import_module(__package__ + ".upstream_bridge")
            self.owned = True
        self.package = package
        package.prime_dir_cache()
        manager = package.task.task_manager
        if manager is None:
            package.task.register()
        elif not manager._timer.isActive():
            manager.start()
        return package

    def snapshot(self):
        if self.package is None:
            return {"state": "未连接", "progress": 0, "message": ""}
        status = self.package.status
        names = {"connected": "已连接", "listening": "等待 Studio 连接", "disconnected": "未连接"}
        return {"state": names.get(status.state.value, status.state.value),
                "progress": round(status.progress * 100),
                "message": status.server_error or status.last_log or status.server_address}

    def show_original_panel(self):
        package = self.connect()
        package.panel.register(show=True)

    def close(self):
        # A shared original Bridge belongs to its original installation.
        if self.package is not None and self.owned:
            self.package.task.unregister()
            self.package.panel.unregister()
        self.package = None

    def import_local_result(self, file_path, allowed_root):
        """Explicit UI action: enqueue a downloaded model through the original importer."""
        from pathlib import Path
        path=Path(file_path).resolve()
        root=Path(allowed_root).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() not in {".fbx",".obj",".stl",".zip"}:
            raise WorkflowError("只能导入本插件下载目录中的模型文件")
        package=self.connect()
        manager=package.task.task_manager
        manager._on_file_ready(str(path),path.suffix.lower()[1:],path.name)
        return {"state":"queued","file":str(path)}
