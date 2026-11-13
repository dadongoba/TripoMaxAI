/* TripoMaxAI hotfix: apply the startup-bridge fix to the CURRENT Max session
   without restarting. Scripting > Run Script, then click the TripoMaxAI menu.

   The saved macro used to do a bare "import tripo_max_ai", which fails after a
   restart because 3ds Max ignores .py files in startup folders.  This script
   runs the self-bootstrapping launcher, which seeds sys.path and (re)registers
   the plugin; register() also refreshes the in-memory MacroScript definition.
*/
(
    local launcher = (getDir #userScripts) + "/tripo_max_ai/launcher.py"
    if not doesFileExist launcher then (
        messageBox ("TripoMaxAI launcher not found:\n" + launcher +
                    "\n\nRun install.ms from the 0.6.2 package first.") title:"TripoMaxAI"
        return false
    )
    try (
        python.ExecuteFile launcher
        messageBox ("TripoMaxAI hotfix applied.\n\n" +
                    "Single dock: Import Service is now a tab, no second window.\n" +
                    "After Studio login the 3ds Max link is attempted automatically\n" +
                    "and retried on disconnect.\n\n" +
                    "Restart 3ds Max once to verify the MAXScript startup bridge\n" +
                    "auto-loads the plugin; TripoMaxAI_data\\startup_status.json\n" +
                    "records that run.") title:"TripoMaxAI"
    ) catch (
        messageBox ("TripoMaxAI hotfix failed:\n\n" + (getCurrentException())) title:"TripoMaxAI"
        return false
    )
)
