/* TripoMaxAI 0.6.2 dual-region login: ONE-SHOT real-Max acceptance.
   Run this from Scripting > Run Script inside your own licensed 3ds Max 2024
   session (the agent cannot start a licensed Max process from its sandbox).

   It only calls python.ExecuteFile on acceptance_real_max.py. That script:
   - imports the code from the live user-scripts site,
   - checks the capability matrix, both login state machines, Qt account
     pages, the persisted menu and the startup bridge,
   - never logs in, never sends a code, never starts Bridge/proxy/CDP,
   - writes verification/real-max-acceptance-0.6.2.json.
*/
(
    local py = "E:/AIPJ/Tripo3dsMaxAI/TripoMaxAI/tools/acceptance_real_max.py"
    local evidence = "E:/AIPJ/Tripo3dsMaxAI/TripoMaxAI/verification/real-max-acceptance-0.6.2.json"
    if not doesFileExist py then (
        messageBox ("Acceptance script not found:\n" + py) title:"TripoMaxAI"
        return false
    )
    try (
        python.ExecuteFile py
        messageBox ("TripoMaxAI acceptance finished.\n\nEvidence:\n" + evidence +
                    "\n\nDetails were also printed to the MAXScript Listener." +
                    "\nNo login, code, Bridge, proxy or CDP session was touched.") title:"TripoMaxAI"
    ) catch (
        messageBox ("TripoMaxAI acceptance failed:\n\n" + (getCurrentException())) title:"TripoMaxAI"
        return false
    )
)
