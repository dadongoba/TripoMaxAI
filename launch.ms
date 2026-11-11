/* Run this script in 3ds Max 2024+. No startup or existing plugin files are replaced. */
(
    local loader = (getFilenamePath (getThisScriptFilename())) + "launch.py"
    python.ExecuteFile loader
)
