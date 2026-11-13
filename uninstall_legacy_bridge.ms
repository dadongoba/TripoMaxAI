/*
    TripoMaxAI 0.6.2 - one-time uninstaller for the retired standalone
    Tripo Bridge plugin.

    Usage: Scripting > Run Script, or drag this file into the 3ds Max viewport.
    Keep it next to uninstall_legacy_bridge.py.

    It stops the old 60630 service, removes the old "Tripo Bridge" menu, then
    backs up and removes:
      * <userScripts>/Tripo3d_3dsMax_Bridge/
      * <userStartupScripts>/tripo_bridge_loader.py
      * <usermacros>/Tripo Bridge-OpenBridge.mcr
    Backups: <userScripts>/TripoMaxAI_data/legacy_bridge_backup/<stamp>/
    Report:  <userScripts>/TripoMaxAI_data/legacy_uninstall_report.json

    TripoMaxAI itself is NOT touched. Restart 3ds Max afterwards so the merged
    plugin is the only one that binds 60630.
*/
(
    local script = (getFilenamePath (getThisScriptFilename())) + "uninstall_legacy_bridge.py"
    if doesFileExist script then (
        local confirmed = queryBox "确定卸载旧的独立 Tripo Bridge 插件吗？\n\n将停止旧的 60630 服务、移除旧菜单，并在备份后删除旧插件目录、启动脚本和宏。\nTripoMaxAI 本身不会被卸载。\n\n备份位置：TripoMaxAI_data/legacy_bridge_backup/" title:"TripoMaxAI 旧插件卸载"
        if confirmed then (
            python.ExecuteFile script
            messageBox "旧插件卸载流程已执行。\n\n详细结果见 TripoMaxAI_data/legacy_uninstall_report.json。\n请重启 3ds Max，让 TripoMaxAI 的内置导入服务单独接管 60630。" title:"TripoMaxAI"
        )
    ) else (
        messageBox "Keep uninstall_legacy_bridge.ms and uninstall_legacy_bridge.py in the same TripoMaxAI project folder." title:"TripoMaxAI"
    )
)
