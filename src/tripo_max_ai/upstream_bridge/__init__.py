"""
Bundled import service for TripoMaxAI (formerly the standalone Tripo Bridge).
=========================================================================

WebSocket bridge for importing 3D models (FBX / OBJ / STL) from the Tripo3D
web frontend directly into the active 3ds Max scene.

WebSocket endpoint: ``core.constants`` (``WS_HOST`` / ``WS_PORT``)
Protocol         : chunked binary transfer (5 MB / chunk)
Compatibility    : 3ds Max 2022+ (Python 3.9+), PySide2 / PySide6

This package is **not** a standalone plugin any more.  It ships inside
``tripo_max_ai`` and its lifecycle is owned by ``tripo_max_ai.bootstrap``::

    import tripo_max_ai
    tripo_max_ai.register()      # starts the 60630 service + main panel
    tripo_max_ai.unregister()    # stops both

There is one startup loader (``tripo_max_ai_loader.py``), one installer
(``install.ms``) and one menu.  ``register()`` / ``unregister()`` below are
kept as the package-level lifecycle API for that owner; ``register_menu``
defaults to True for standalone use but the merged plugin passes False.
"""

from .core.model_loader import prime_dir_cache
from .core import task
from .core.status_manager import status
from .ui import panel
from .utils.logger import logger

__version__ = "1.0.2"
__author__ = "Tripo3D"


def register(show_panel: bool = False, register_menu: bool = True,
             embed_panel: bool = False):
    """Start the bridge: launch WS server, register menu + panel shell.

    Panel show/hide does not start or stop the WebSocket server (same as Maya).
    WS runs from ``register()`` until ``unregister()``.

    Parameters
    ----------
    show_panel:
        False (default) — panel stays hidden until the user opens it.
        True — show the panel immediately.
    embed_panel:
        True in merged mode — the panel shell is created but NOT attached to
        the Max main window; ``tripo_max_ai.ui.bridge_page`` takes its content
        widget into the single TripoMaxAI dock.  Menu / macro / WS are intact.
    register_menu:
        False in merged mode: TripoMaxAI owns the single menu, so this
        package must not create a second "Tripo Bridge" menu or macro.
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
        panel.register(show=show_panel, register_menu=register_menu,
                       attach=not embed_panel)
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
