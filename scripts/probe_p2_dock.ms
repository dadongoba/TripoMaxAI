-- P2 探针入口：在 3ds Max 中 Scripting > Run Script 选择本文件
-- 作用：调用 scripts/probe_p2_dock.py，在其右侧停靠一个 auroraview WebView2 面板
(
    local scriptPath = @"E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI\scripts\probe_p2_dock.py"
    if (doesFileExist scriptPath) then
    (
        try
        (
            python.ExecuteFile scriptPath
            messageBox "P2 探针已执行。\n请检查右侧是否出现 \"TripoMaxAI P2 Dock\" 面板。\n状态文件：%LOCALAPPDATA%\\TripoMaxAI\\p2_probe_status.json" title:"TripoMaxAI P2"
        )
        catch
        (
            messageBox ("P2 探针执行失败：\n" + (getCurrentException())) title:"TripoMaxAI P2 错误"
        )
    )
    else
    (
        messageBox ("找不到探针脚本：\n" + scriptPath) title:"TripoMaxAI P2 错误"
    )
)
