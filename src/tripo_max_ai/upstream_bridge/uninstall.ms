/*
    TripoMaxAI 0.6.2 - merged single plugin.

    This file is intentionally inert.  The standalone Tripo Bridge installer
    and uninstaller have been retired.  Use one of these instead:

      * <project>/install.ms              - install / upgrade (retires the old
                                           plugin automatically)
      * <project>/uninstall_legacy_bridge.ms - one-time cleanup of leftover
                                           standalone-plugin files

    Do not run this file.
*/
(
    messageBox "独立 Tripo Bridge 已卸载。\n\n清理旧插件残留请用项目根目录的 uninstall_legacy_bridge.ms；\n安装或升级请用 install.ms。本文件不会删除任何东西。" title:"TripoMaxAI"
    false
)
