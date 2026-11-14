/* TripoMaxAI 0.6.2 dual-region login: ONE-SHOT real-Max acceptance.
   Run this from Scripting > Run Script inside your own licensed 3ds Max 2024
   session (the agent cannot start a licensed Max process from its sandbox).

   It only calls python.ExecuteFile on acceptance_real_max.py. That script:
   - imports the code from the live user-scripts site,
   - checks the capability matrix, both login state machines, Qt account
     pages, the persisted menu and the startup bridge,
   - never logs in, never sends a code, never starts Bridge/proxy/CDP,
   - writes verification/real-max-acceptance-0.6.2.json (real Max) or
     verification/max-site-precheck-0.6.2.json (precheck fallback), plus
     verification/.last-acceptance.json pointer with the ACTUAL result.
*/
(
    local py = "E:/AIPJ/Tripo3dsMaxAI/TripoMaxAI/tools/acceptance_real_max.py"
    local dlg = "E:/AIPJ/Tripo3dsMaxAI/TripoMaxAI/verification/.last-acceptance-dialog.txt"
    if not doesFileExist py then (
        messageBox ("Acceptance script not found:\n" + py) title:"TripoMaxAI"
        return false
    )
    try (
        python.ExecuteFile py
        -- 弹窗稿由 Python 侧写好，这里只读文件显示（不做任何解析/拼接，
        -- python.Execute 返回值类型不可靠，此前 filterString 因此崩溃）
        if not doesFileExist dlg then (
            messageBox ("TripoMaxAI acceptance ran, but the dialog file is missing.\nCheck the MAXScript Listener for REAL_MAX_ACCEPTANCE output.") title:"TripoMaxAI"
        ) else (
            local txt = ""
            local f = openFile dlg
            if f == undefined then (
                messageBox ("TripoMaxAI acceptance ran, but the dialog file is unreadable.\nCheck the MAXScript Listener for REAL_MAX_ACCEPTANCE output.") title:"TripoMaxAI"
            ) else (
                while not eof f do txt += (readLine f) + "\n"
                close f
                messageBox txt title:"TripoMaxAI"
            )
        )
    ) catch (
        messageBox ("TripoMaxAI acceptance failed:\n\n" + (getCurrentException())) title:"TripoMaxAI"
        return false
    )
)
