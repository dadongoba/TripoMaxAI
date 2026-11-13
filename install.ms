/* TripoMaxAI one-click installer: drag into Max or Scripting > Run Script. */
(
    local installer = (getFilenamePath (getThisScriptFilename())) + "install.py"
    if not doesFileExist installer then (
        messageBox "Keep install.ms and install.py in the TripoMaxAI project folder." title:"TripoMaxAI"
        return false
    )
    try (
        python.ExecuteFile installer
        messageBox ("TripoMaxAI 0.6.2 installed and loaded.\n\n" +
                    "Menu, macro, launcher and the MAXScript startup bridge were written to\n" +
                    "your Max user scripts folders. Details are in\n" +
                    "TripoMaxAI_data\\installation.json (also printed to the MAXScript Listener).\n\n" +
                    "Restart 3ds Max once to confirm the startup bridge auto-loads the plugin\n" +
                    "and the TripoMaxAI menu still opens the panel.") title:"TripoMaxAI"
    ) catch (
        messageBox ("TripoMaxAI installation failed:\n\n" + (getCurrentException())) title:"TripoMaxAI"
        return false
    )
)
