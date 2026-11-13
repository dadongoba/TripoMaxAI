/*
    TripoMaxAI 0.6.2 - merged single plugin.

    This file is intentionally inert.  Tripo Bridge is no longer a standalone
    3ds Max plugin: its import service now ships inside TripoMaxAI as
    tripo_max_ai.upstream_bridge and is started by tripo_max_ai.register().

    Install or upgrade ONLY with the installer at the project root:
        <project>/install.ms

    Running this file would create a second plugin and a second 60630 server,
    which conflicts with the bundled import service.
*/
(
    messageBox "Tripo Bridge 已合并进 TripoMaxAI，不再是独立插件。\n\n请使用项目根目录的 install.ms 安装或升级 TripoMaxAI。\n本文件不会安装任何东西。" title:"TripoMaxAI"
    false
)
