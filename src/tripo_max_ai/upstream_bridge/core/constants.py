"""
Bridge configuration constants (internal single source of truth).

Import from here inside the package, e.g.::

    from .constants import WS_PORT
    from ..core.constants import ws_url

Do not re-export from the package root — callers that need these should import
``Tripo3d_3dsMax_Bridge.core.constants`` explicitly.
"""

# Dedicated local WebSocket endpoint for this bridge.
WS_HOST = "127.0.0.1"
WS_PORT = 60630


def ws_address(host: str = WS_HOST, port: int = WS_PORT) -> str:
    """Return ``host:port`` for status / UI display."""
    return f"{host}:{port}"


def ws_url(host: str = WS_HOST, port: int = WS_PORT) -> str:
    """Return ``ws://host:port``."""
    return f"ws://{host}:{port}"
