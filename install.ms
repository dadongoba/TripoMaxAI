/* TripoMaxAI installer: drag into Max or use Scripting > Run Script. */
(
    local installer = (getFilenamePath (getThisScriptFilename())) + "install.py"
    if doesFileExist installer then
        python.ExecuteFile installer
    else
        messageBox "Keep install.ms and install.py in the TripoMaxAI project folder." title:"TripoMaxAI"
)
