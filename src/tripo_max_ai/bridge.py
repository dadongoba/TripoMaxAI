"""Facade over the import service bundled inside TripoMaxAI (single plugin).

The standalone ``Tripo3d_3dsMax_Bridge`` installation is retired by
``install.py``.  This adapter must never import it again: two copies would
compete for port 60630 and show two menus / two dock panels.

Lifecycle (WebSocket server + importer queue) belongs to
:mod:`tripo_max_ai.bootstrap`.  Several UI widgets share one adapter, so
disposing a widget must never stop the service.
"""
import importlib

from .domain import WorkflowError


class BridgeAdapter:
    def __init__(self):
        self.package = None

    def connect(self):
        if self.package is not None:
            return self.package
        # Only the bundled copy.  The standalone plugin is never imported here.
        package = importlib.import_module(__package__ + ".upstream_bridge")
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
            # The service is started by bootstrap.register(), so its status
            # singleton already carries the real connection state.  Reading it
            # must not start anything or require a widget to be open first.
            try:
                from .upstream_bridge.core.status_manager import status
            except Exception:
                return {"state": "未连接", "progress": 0, "message": ""}
        else:
            status = self.package.status
        names = {"connected": "已连接", "listening": "等待 Studio 连接", "disconnected": "未连接"}
        return {"state": names.get(status.state.value, status.state.value),
                "progress": round(status.progress * 100),
                "message": status.server_error or status.last_log or status.server_address}

    def show_bridge_panel(self):
        """Open the single dock's Import Service page (never a second window).

        Legacy helpers may still call this name.  In merged mode the upstream
        panel content is embedded in TripoMaxAI's one dock, so we only ask
        that dock to switch to its Import Service tab.  If no main panel is
        alive (e.g. a headless helper), just make sure the service is running
        and report that no UI was opened.
        """
        from . import bootstrap
        main_panel = getattr(bootstrap, "_panel", None)
        opener = getattr(main_panel, "open_bridge_page", None)
        if callable(opener):
            opener()
            return True
        self.connect()
        return False

    # Compatibility alias for older helper scripts and saved UI code.
    show_original_panel = show_bridge_panel

    def close(self):
        # bootstrap.register()/unregister() own the service lifetime.  Just
        # drop the reference; never stop the shared 60630 server here.
        self.package = None

    def import_local_result(self, file_path, allowed_root):
        """Explicit UI action: enqueue a downloaded model through the bundled importer."""
        from pathlib import Path
        path=Path(file_path).resolve()
        root=Path(allowed_root).resolve()
        if not path.is_relative_to(root) or not path.is_file() or path.suffix.lower() not in {".fbx",".obj",".stl",".zip"}:
            raise WorkflowError("只能导入本插件下载目录中的模型文件")
        package=self.connect()
        manager=package.task.task_manager
        manager._on_file_ready(str(path),path.suffix.lower()[1:],path.name)
        return {"state":"queued","file":str(path)}
