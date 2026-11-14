"""M0 Web 面板：自建前端 + auroraview 容器 + 命令契约。

设计见 docs/UI-INTEGRATION.md。导入本包不会启动任何东西；
Max 内由 scripts/run_web_panel.py 调用 create_web_panel。
"""
from .asset_server import AssetServer
from .commands import CommandRouter
from .protocol import CommandError, envelope_error, envelope_ok

__all__ = [
    "AssetServer",
    "CommandRouter",
    "CommandError",
    "envelope_error",
    "envelope_ok",
]
