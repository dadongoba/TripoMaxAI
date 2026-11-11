/*
    Tripo3D Bridge for 3ds Max - Uninstaller
    Usage: Drag and drop this file into 3ds Max viewport.
    Compatible with 3ds Max 2022 – 2027.
*/

(
    -- Compatibility macros (Max 2022–2027). Branch here instead of scattering
    -- version checks through the rest of the uninstaller.
    fn HAS_REMOVE_DIR = (try (removeDir != undefined) catch (false))

    fn normalizePath p = (
        local s = substituteString (p as string) "/" "\\"
        while s.count > 3 and s[s.count] == "\\" do
            s = substring s 1 (s.count - 1)
        s
    )

    fn dirExists p = (
        doesDirectoryExist (normalizePath p)
    )

    fn deleteDirRecursive dir = (
        dir = normalizePath dir
        if not dirExists dir then return true

        for f in getFiles (dir + "\\*") do deleteFile f
        for d in getDirectories (dir + "\\*") do deleteDirRecursive d

        local removed = false
        if HAS_REMOVE_DIR() do (
            try ( removed = ((removeDir dir) == true) ) catch ()
        )
        if not removed do (
            try (
                (dotNetClass "System.IO.Directory").Delete dir true
                removed = not dirExists dir
            ) catch ()
        )
        if not removed do (
            try (
                hiddenDOSCommand ("cmd.exe /c rd /s /q \"" + dir + "\"") startpath:"C:\\Windows\\System32" prompt:""
            ) catch ()
        )
        not dirExists dir
    )

    local pluginName = "Tripo3d_3dsMax_Bridge"
    local userScripts = normalizePath (getDir #userScripts)
    local userStartup = normalizePath (getDir #userStartupScripts)
    local destFolder = userScripts + "\\" + pluginName
    local startupScript = userStartup + "\\tripo_bridge_loader.py"

    local confirmed = queryBox "Are you sure you want to uninstall Tripo Bridge?\n\nThis will remove the plugin and stop the service." title:"Tripo Bridge Uninstall"

    if confirmed then (
        -- 1. Try to unregister currently running instance
        try (
            python.execute "try:\n    import Tripo3d_3dsMax_Bridge as bridge\n    bridge.unregister()\nexcept:\n    pass"
        ) catch ()

        -- 2. Remove Startup Script
        if doesFileExist startupScript then (
            try (
                deleteFile startupScript
            ) catch (
                messageBox ("Could not remove startup script. You may need to delete it manually from:\n" + startupScript) title:"Tripo3D Bridge"
            )
        )

        -- 3. Remove Plugin Folder
        if dirExists destFolder then (
            if not (deleteDirRecursive destFolder) then (
                messageBox "Could not remove plugin folder completely. It might be in use. Please restart 3ds Max and try again." title:"Tripo3D Bridge"
            )
        )

        -- 4. Final Cleanup of Menu (just in case)
        try (
            python.execute "import Tripo3d_3dsMax_Bridge.ui.panel as p; p._remove_menu()"
        ) catch ()

        messageBox "Tripo Bridge has been uninstalled successfully." title:"Tripo Bridge"
    )
)
