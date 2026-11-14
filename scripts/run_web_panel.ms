-- M0 Web 面板入口：3ds Max -> Scripting -> Run Script 选择本文件
-- 作用：把自建前端（Vue3 + Naive UI）停靠进 Max，验证握手与命令契约
(
    local scriptPath = @"E:\AIPJ\Tripo3dsMaxAI\TripoMaxAI\scripts\run_web_panel.py"
    if (doesFileExist scriptPath) then
    (
        try
        (
            python.ExecuteFile scriptPath
            messageBox "M0 Web 面板已执行。\n右侧应出现 \"TripoMaxAI (Web M0)\" 面板，\n约 1-2 秒后状态变为「宿主已连接」。\n\n状态文件：%LOCALAPPDATA%\\TripoMaxAI\\web-panel-status.json" title:"TripoMaxAI M0"
        )
        catch
        (
            messageBox ("M0 Web 面板执行失败：\n" + (getCurrentException())) title:"TripoMaxAI M0 错误"
        )
    )
    else
    (
        messageBox ("找不到入口脚本：\n" + scriptPath) title:"TripoMaxAI M0 错误"
    )
)
