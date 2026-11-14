-- P3 + P4 探针入口：在 3ds Max 中 Scripting > Run Script 选择本文件
-- 作用：JS↔Python 全链路（建盒子→推送→回调）+ 与现有插件共存检查
(
    local scriptPath = @"E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI\scripts\probe_p3_p4.py"
    if (doesFileExist scriptPath) then
    (
        try
        (
            python.ExecuteFile scriptPath
            messageBox "P3/P4 探针已执行。\n左侧应出现 \"TripoMaxAI P3/P4 Dock\" 面板，\n约 8 秒后三行状态全部变绿。\n状态文件：%LOCALAPPDATA%\\TripoMaxAI\\p3_p4_status.json" title:"TripoMaxAI P3/P4"
        )
        catch
        (
            messageBox ("P3/P4 探针执行失败：\n" + (getCurrentException())) title:"TripoMaxAI P3/P4 错误"
        )
    )
    else
    (
        messageBox ("找不到探针脚本：\n" + scriptPath) title:"TripoMaxAI P3/P4 错误"
    )
)
