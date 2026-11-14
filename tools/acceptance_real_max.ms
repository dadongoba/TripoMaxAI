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
    if not doesFileExist py then (
        messageBox ("Acceptance script not found:\n" + py) title:"TripoMaxAI"
        return false
    )
    try (
        python.ExecuteFile py
        -- 弹窗以指针文件为准：此前硬编码 "finished" 与 real-max 路径，会掩盖失败
        local q = ("(lambda d: d['evidencePath'] + '|' + d['result'] + '|' + "
                   "str(d['summary']['passed']) + '|' + str(d['summary']['failed']) + '|' + "
                   "str(d['summary']['skipped']) + '|' + d['host'])"
                   "(__import__('json').load(open(r'E:/AIPJ/Tripo3dsMaxAI/TripoMaxAI/verification/.last-acceptance.json', encoding='utf-8')))")
        local info = python.Execute q
        local parts = filterString info "|"
        if parts.count >= 6 then (
            local ev = parts[1]
            local res = parts[2]
            local passed = parts[3]
            local failed = parts[4]
            local skipped = parts[5]
            local host = parts[6]
            local verdict = if res == "pass" then "PASSED" else "FAILED (see evidence)"
            local lines = "TripoMaxAI acceptance " + verdict + ".\n\n"
            lines += "Host: " + host + "   pass/fail/skip: " + passed + "/" + failed + "/" + skipped + "\n\n"
            lines += "Evidence:\n" + ev + "\n\n"
            lines += "Details were also printed to the MAXScript Listener.\n"
            lines += "No login, code, Bridge, proxy or CDP session was touched."
            messageBox lines title:"TripoMaxAI"
        ) else (
            messageBox ("TripoMaxAI acceptance ran, but the result pointer was unreadable.\nCheck the MAXScript Listener for REAL_MAX_ACCEPTANCE output.") title:"TripoMaxAI"
        )
    ) catch (
        messageBox ("TripoMaxAI acceptance failed:\n\n" + (getCurrentException())) title:"TripoMaxAI"
        return false
    )
)
