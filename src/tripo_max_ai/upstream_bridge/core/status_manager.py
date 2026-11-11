"""
Status manager for Tripo3D 3dsMax Bridge.

Replaces bpy.app.timers with Qt Signals for thread-safe UI notification.
Compatible with PySide2 (Max 2022-2024) and PySide6 (Max 2025+).
"""

import time
from enum import Enum

try:
    from PySide6.QtCore import QObject, Signal, QTimer
except ImportError:
    from PySide2.QtCore import QObject, Signal, QTimer

from ..utils.logger import logger
from .constants import ws_address


class ConnectionState(Enum):
    """Three connection states for the bridge server.

    DISCONNECTED — server is not running.
    LISTENING    — server is running and waiting for a client to connect.
    CONNECTED    — a client is actively connected.
    """
    DISCONNECTED = "disconnected"
    LISTENING = "listening"
    CONNECTED = "connected"


class TripoBridgeStatus(QObject):
    """
    Singleton status container.

    Thread-safe: Signals are emitted directly. Qt's QueuedConnection mechanism
    ensures the UI (TripoPanel) receives updates on the main thread.
    """

    updated = Signal()   # UI subscribes to this to refresh itself

    def __init__(self):
        super().__init__()
        self.state: ConnectionState = ConnectionState.DISCONNECTED
        self.client_name: str = "None"
        self.server_address: str = ws_address()
        self.server_error: str = ""
        self.last_log: str = ""
        self.progress: float = 0.0        # 0.0 ~ 1.0
        self.progress_stage: str = ""     # "receiving" | "extracting" | "importing" | "done"

    @property
    def is_connected(self) -> bool:
        """Backward-compatible flag: True only when a client is connected."""
        return self.state == ConnectionState.CONNECTED

    def _notify(self):
        """Emit the update signal."""
        # Directly emitting from a background thread to a main-thread receiver
        # works perfectly in Qt via QueuedConnection.
        self.updated.emit()

    # ------------------------------------------------------------------
    # Public API (safe to call from any thread)
    # ------------------------------------------------------------------

    def set_connected(self, client_name: str):
        logger.info(f"Connection established: {client_name}")
        self.state = ConnectionState.CONNECTED
        self.client_name = client_name
        # Always start a fresh transfer state on each new connection
        self.progress = 0.0
        self.progress_stage = ""
        self._notify()

    def set_listening(self):
        logger.info("Server listening, waiting for client")
        self.state = ConnectionState.LISTENING
        self.client_name = "None"
        # Successfully listening means any prior startup error (e.g. port in
        # use) has recovered — clear it so the disconnected guard and the panel
        # error label don't stay stuck on stale state.
        self.server_error = ""
        self._notify()

    def set_disconnected(self):
        logger.info("Server stopped")
        self.state = ConnectionState.DISCONNECTED
        self.client_name = "None"
        self._notify()

    def set_server_error(self, msg: str):
        """Surface or clear a bind/startup failure and refresh the UI.

        Pass a non-empty message to show the error (forces Disconnected), or
        ``""`` to clear a prior error. Safe to call from the WebSocket thread —
        ``updated`` uses QueuedConnection onto the Max UI thread.
        """
        msg = msg or ""
        # Avoid spamming the UI while the server quietly retries the same error.
        if msg == self.server_error and (not msg or self.state == ConnectionState.DISCONNECTED):
            return
        self.server_error = msg
        if msg:
            self.state = ConnectionState.DISCONNECTED
            self.client_name = "None"
            logger.warning(msg)
        self._notify()

    def set_log(self, msg: str):
        self.last_log = msg
        self._notify()

    def set_progress(self, value: float, stage: str = ""):
        self.progress = max(0.0, min(1.0, value))
        self.progress_stage = stage
        self._notify()

    def reset_progress(self):
        self.progress = 0.0
        self.progress_stage = ""
        self._notify()


# Module-level singleton
status = TripoBridgeStatus()
