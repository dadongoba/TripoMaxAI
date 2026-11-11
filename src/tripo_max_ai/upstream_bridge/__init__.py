"""
Tripo3D 3dsMax Bridge — Plugin Entry Point
==========================================

WebSocket bridge for importing 3D models (FBX / OBJ / STL) from the Tripo3D
web frontend directly into the active 3ds Max scene.

WebSocket endpoint: ``core.constants`` (``WS_HOST`` / ``WS_PORT``)
Protocol         : chunked binary transfer (5 MB / chunk)
Compatibility    : 3ds Max 2022+ (Python 3.9+), PySide2 / PySide6

Usage (3ds Max Python Listener or startup script)::

    import sys
    sys.path.insert(0, r"<folder containing Tripo3d_3dsMax_Bridge>")

    import Tripo3d_3dsMax_Bridge as bridge
    bridge.register()       # start WS server + menu/panel shell

    # To stop:
    bridge.unregister()
"""

from .core.model_loader import prime_dir_cache
from .core import task
from .core.status_manager import status
from .ui import panel
from .utils.logger import logger

__version__ = "1.0.2"
__author__ = "Tripo3D"


def register(show_panel: bool = False):
    """Start the bridge: launch WS server, register menu + panel shell.

    Panel show/hide does not start or stop the WebSocket server (same as Maya).
    WS runs from ``register()`` until ``unregister()``.

    Parameters
    ----------
    show_panel:
        False (default, used by Max startup) — panel stays hidden until the
        user opens it from the menu.
        True (install-time only) — show the panel once after install so the
        user sees it immediately.
    """
    logger.info(f"Tripo3D 3dsMax Bridge v{__version__} — registering…")

    # Resolve pymxs-backed Max directories NOW, on the main thread. pymxs is not
    # thread-safe, so the background WebSocket thread must never call it to
    # locate the cache dir — otherwise transfers silently fall back to the OS
    # temp dir and ignore the user's configured directory.
    try:
        prime_dir_cache()
    except Exception as e:
        logger.warning(f"Failed to prime Max dir cache (non-fatal): {e}")

    # 1. Start WebSocket server + main-thread task poller.
    #    Non-fatal: menu/panel must still appear so the user can see status and
    #    retry (re-register) after a WS startup failure.
    try:
        task.register()
    except Exception as e:
        logger.error(f"Failed to start TaskManager (non-fatal): {e}")
        detail = str(e) or type(e).__name__
        status.set_server_error(f"Server error: {detail[:60]}")

    # 2. Create dock panel + menu (visibility independent of WS).
    try:
        panel.register(show=show_panel)
    except Exception as e:
        logger.warning(f"Panel registration failed (non-fatal): {e}")

    logger.info(
        f"Tripo3D 3dsMax Bridge registered successfully (show_panel={show_panel})."
    )


def unregister():
    """Stop the bridge: hide UI, stop server."""
    logger.info("Tripo3D 3dsMax Bridge — unregistering…")

    try:
        panel.unregister()
    except Exception as e:
        logger.warning(f"Panel unregistration error (non-fatal): {e}")

    try:
        task.unregister()
    except Exception as e:
        logger.error(f"TaskManager unregistration error: {e}")

    logger.info("Tripo3D 3dsMax Bridge unregistered.")
