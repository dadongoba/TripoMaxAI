-- P6 停靠手感探针入口：在 3ds Max 中 Scripting > Run Script 选择本文件
-- 作用：同一面板内切换 4 种容器形态（A 基线 / B 留边距 / C 宽分隔条 / D 浮动），
--       用真实拖拽手感决定最终形态。
(
    local scriptPath = @"E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI\scripts\probe_p6_dock_ergonomics.py"
    if (doesFileExist scriptPath) then
    (
        try
        (
            python.ExecuteFile scriptPath
            messageBox "P6 手感探针已执行。\n左侧应出现 \"TripoMaxAI P6 手感探针\" 面板，\n点 A/B/C/D 切换形态，每个都试「拖标题栏 / 拖边缘 / 拖去别处停靠」。\n状态文件：%LOCALAPPDATA%\\TripoMaxAI\\p6_dock_status.json" title:"TripoMaxAI P6"
        )
        catch
        (
            messageBox ("P6 探针执行失败：\n" + (getCurrentException())) title:"TripoMaxAI P6 错误"
        )
    )
    else
    (
        messageBox ("找不到探针脚本：\n" + scriptPath) title:"TripoMaxAI P6 错误"
    )
)
