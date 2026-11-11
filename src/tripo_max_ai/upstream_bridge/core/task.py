"""
TaskManager for Tripo3D 3dsMax Bridge.

Starts the WebSocket server in a daemon thread and processes import tasks
on the 3ds Max main thread via QTimer polling.
"""

import queue
import threading
from pathlib import Path

try:
    from PySide6.QtCore import QTimer
except ImportError:
    from PySide2.QtCore import QTimer

from .ws_server import Server
from .model_loader import ModelImporter
from .status_manager import status
from .constants import WS_PORT
from ..utils.logger import logger


task_manager: "TaskManager" = None


class TaskManager:
    """
    Coordinates the WebSocket server (background thread) and model imports
    (3ds Max main thread).

    The server calls `add_task()` from its asyncio thread.  A QTimer running
    on the main thread polls the queue every 500 ms and runs imports safely.
    """

    POLL_INTERVAL_MS = 500
    # How often the main thread re-checks whether a previous WS thread has exited
    # before starting a new one (must not block the Qt UI).
    _RESTART_POLL_MS = 50

    def __init__(self):
        self._queue: queue.Queue = queue.Queue()
        self._ws_server: Server = None
        self._ws_thread: threading.Thread = None
        # Previous instance still winding down after a non-blocking stop().
        self._dying_server: Server = None
        self._dying_thread: threading.Thread = None
        self._dying_lock = threading.Lock()
        # Restart-pending flag; always read/written under _dying_lock.
        self._start_after_stop: bool = False
        self._timer: QTimer = QTimer()
        self._timer.setInterval(self.POLL_INTERVAL_MS)
        self._timer.timeout.connect(self._poll)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self):
        """Start server thread + main-thread polling timer (idempotent)."""
        # Clear a stale bind error from a previous attempt so the panel does not
        # keep showing "port in use" while we try again.
        status.set_server_error("")

        # A previous stop may still be releasing the port — never join() on the
        # Qt main thread; poll with QTimer until the dying thread exits.
        with self._dying_lock:
            dying = self._dying_thread
            dying_server = self._dying_server
            waiting = dying is not None and dying.is_alive()
            if waiting:
                self._start_after_stop = True
            else:
                self._dying_thread = None
                self._dying_server = None
                self._start_after_stop = False

        if waiting:
            if dying_server is not None:
                try:
                    dying_server._direct_close()
                except Exception:
                    pass
            QTimer.singleShot(self._RESTART_POLL_MS, self._start_when_previous_exits)
            logger.info("Waiting for previous WebSocket thread to exit before restart")
            return

        # Thread exited after a fatal error → drop the dead pair so we can rebuild.
        if self._ws_thread is not None and not self._ws_thread.is_alive():
            self._ws_server = None
            self._ws_thread = None

        if self._ws_server is None:
            self._ws_server = Server(port=WS_PORT)
            # Wire the file-ready callback
            self._ws_server.on_file_ready = self._on_file_ready
            self._ws_thread = threading.Thread(
                target=self._ws_server.run, daemon=True, name="Tripo3dWSServer"
            )
            self._ws_thread.start()
            logger.info(f"WebSocket server thread started on port {WS_PORT}")

        if not self._timer.isActive():
            self._timer.start()
            logger.info(f"Task poll timer started ({self.POLL_INTERVAL_MS} ms)")

    def _start_when_previous_exits(self):
        """QTimer callback: resume start() once the dying WS thread is gone."""
        with self._dying_lock:
            if not self._start_after_stop:
                return
            dying = self._dying_thread
            still_alive = dying is not None and dying.is_alive()
        if still_alive:
            QTimer.singleShot(self._RESTART_POLL_MS, self._start_when_previous_exits)
            return
        self.start()

    def stop(self):
        """Request WS shutdown without blocking the Qt main thread.

        ``join()`` runs on a helper thread. A subsequent ``start()`` polls until
        the previous thread has exited so the port can be rebound safely.
        """
        with self._dying_lock:
            self._start_after_stop = False

        if self._timer.isActive():
            self._timer.stop()
            logger.info("Task poll timer stopped")

        server = self._ws_server
        thread = self._ws_thread
        self._ws_server = None
        self._ws_thread = None

        if server is None and thread is None:
            return

        if server is not None:
            try:
                server._direct_close()
                logger.info("WebSocket server shutdown requested")
            except Exception as e:
                logger.error(f"Error stopping WebSocket server: {e}")

        # Retain refs for restart gating + a non-blocking join/retry.
        start_join = False
        with self._dying_lock:
            self._dying_server = server
            self._dying_thread = thread
            if thread is not None and thread.is_alive():
                start_join = True
            else:
                self._dying_server = None
                self._dying_thread = None

        if start_join:
            threading.Thread(
                target=self._join_dying_thread,
                args=(thread, server),
                daemon=True,
                name="Tripo3dWSJoin",
            ).start()

    def _join_dying_thread(self, thread: threading.Thread, server: "Server"):
        """Background join so panel close never freezes the Max UI."""
        if thread.is_alive() and server is not None:
            # Cover the race where the first _direct_close ran before loop/stop_event.
            try:
                server._direct_close()
            except Exception as e:
                logger.warning(f"Retry shutdown failed: {e}")
        if thread.is_alive():
            thread.join(timeout=5.0)
        if thread.is_alive():
            logger.warning(
                f"WebSocket thread did not exit in time; port {WS_PORT} "
                "may stay occupied until Max restarts"
            )
        with self._dying_lock:
            if self._dying_thread is thread:
                self._dying_thread = None
                self._dying_server = None

    # ------------------------------------------------------------------
    # Task queue
    # ------------------------------------------------------------------

    def _on_file_ready(self, file_path: str, file_type: str, file_name: str, notify_cb=None):
        """
        Called from the WS server thread when a file transfer is complete.
        Enqueues the import task for execution on the main thread.
        """
        self._queue.put({
            "file_path": file_path,
            "file_type": file_type,
            "file_name": file_name,
            "notify_cb": notify_cb,
        })
        logger.info(f"Task queued: {file_name} ({file_type})")

    # ------------------------------------------------------------------
    # Main-thread poll
    # ------------------------------------------------------------------

    def _poll(self):
        """Drain the task queue — executed on the 3ds Max main thread by QTimer."""
        try:
            while not self._queue.empty():
                task = self._queue.get_nowait()
                self._run_import(task)
        except Exception as e:
            logger.error(f"Task poll error: {e}")

    def _run_import(self, task: dict):
        """Execute a single import task on the main thread."""
        file_path = task.get("file_path", "")
        file_type = task.get("file_type", "")
        file_name = task.get("file_name", Path(file_path).name)
        notify_cb = task.get("notify_cb")

        logger.info(f"Importing [{file_type}]: {file_name}")
        status.set_log(f"Importing: {file_name}")
        status.set_progress(0.85, "importing")

        def _on_done(success: bool, message: str):
            if notify_cb:
                try:
                    notify_cb(success, message)
                except Exception as e:
                    logger.warning(f"Import notify callback error: {e}")

            if success:
                # Run texture audit in background (non-blocking)
                try:
                    ModelImporter.audit_missing_textures()
                except Exception:
                    pass

        ModelImporter.import_model(file_path, file_type, on_complete=_on_done)


# ---------------------------------------------------------------------------
# Module-level register / unregister
# ---------------------------------------------------------------------------

def register():
    """Create TaskManager if needed and ensure the WS server is running."""
    global task_manager
    if task_manager is None:
        task_manager = TaskManager()
        logger.info("TaskManager registered")
    task_manager.start()


def unregister():
    """Stop the WS server (non-blocking). Keep the TaskManager instance.

    The instance is retained so a subsequent ``register()`` can wait for the
    dying WS thread via QTimer polling — nulling it here would lose that state
    and risk binding the port while the old thread is still exiting.
    """
    if task_manager:
        task_manager.stop()
        logger.info("TaskManager stopped")
