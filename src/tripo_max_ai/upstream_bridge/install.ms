/*
    Tripo3D Bridge for 3ds Max - One-Click Installer
    Usage: Drag and drop this file into 3ds Max viewport.
    Compatible with 3ds Max 2022 – 2027.
*/

(
    -- Compatibility macros (Max 2022–2027). Branch here instead of scattering
    -- version checks through the rest of the installer.
    -- HAS_REMOVE_DIR: native removeDir (newer Max); else .NET / rd fallback.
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

    -- makeDir may return false on some Max versions when the directory already
    -- exists; treat an existing path as success.
    fn ensureDir p = (
        p = normalizePath p
        dirExists p or ((makeDir p all:true) == true) or (dirExists p)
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

    fn copyDirRecursive src dest = (
        src = normalizePath src
        dest = normalizePath dest
        if not (ensureDir dest) then return false

        local ok = true
        local destFile
        local leaf
        for f in getFiles (src + "\\*") do (
            destFile = dest + "\\" + filenameFromPath f
            if doesFileExist destFile then deleteFile destFile
            if not (copyFile f destFile) then ok = false
        )
        for d in getDirectories (src + "\\*") do (
            leaf = pathConfig.stripPathToLeaf (normalizePath d)
            if leaf != "__pycache__" then (
                if not (copyDirRecursive d (dest + "\\" + leaf)) then ok = false
            )
        )
        ok
    )

    local scriptFile = getThisScriptFilename()
    if scriptFile == undefined or scriptFile == "" then (
        messageBox "Installation failed: Could not determine installer path.\nPlease use Scripting > Run Script and select install.ms." title:"Tripo3D Bridge"
        return false
    )

    local pluginName = "Tripo3d_3dsMax_Bridge"
    local sourceFolder = normalizePath (getFilenamePath scriptFile)
    local userScripts = normalizePath (getDir #userScripts)
    local userStartup = normalizePath (getDir #userStartupScripts)
    local destFolder = userScripts + "\\" + pluginName

    -- 1. Validate source (check if __init__.py exists in current folder)
    if not doesFileExist (sourceFolder + "\\__init__.py") then (
        messageBox "Installation failed: Plugin files not found.\nPlease make sure you are running 'install.ms' from within the 'Tripo3d_3dsMax_Bridge' folder." title:"Tripo3D Bridge"
        return false
    )

    if not (ensureDir userScripts) then (
        messageBox ("Installation failed: Scripts folder is not writable:\n" + userScripts) title:"Tripo3D Bridge"
        return false
    )

    -- 2. Stop a running instance so files can be overwritten on reinstall
    try (
        python.execute "try:\n    import Tripo3d_3dsMax_Bridge as _old\n    _old.unregister()\nexcept Exception:\n    pass\n"
    ) catch ()

    -- 3. Cleanup old version if it exists (skip when installing from the destination itself)
    if (stricmp sourceFolder destFolder) != 0 then (
        if dirExists destFolder then (
            if not (deleteDirRecursive destFolder) then (
                messageBox "Could not remove old version. Please restart 3ds Max and try again." title:"Tripo3D Bridge"
                return false
            )
        )

        -- Native MAXScript copy: HiddenDOSCommand/xcopy is blocked or unreliable in 3ds Max 2027
        if not (copyDirRecursive sourceFolder destFolder) then (
            messageBox ("Failed to copy files to scripts folder:\n" + destFolder) title:"Tripo3D Bridge"
            return false
        )
    )

    if not doesFileExist (destFolder + "\\__init__.py") then (
        messageBox ("Failed to copy files to scripts folder:\n" + destFolder) title:"Tripo3D Bridge"
        return false
    )

    -- 4. Create Startup Python Script
    ensureDir userStartup
    local startupScript = userStartup + "\\tripo_bridge_loader.py"
    local startupCode = ""
    startupCode += "import sys\n"
    startupCode += "import os\n"
    startupCode += "import pymxs\n\n"
    startupCode += "rt = pymxs.runtime\n"
    startupCode += "scripts_dir = rt.getDir(rt.name(\"userScripts\"))\n"
    startupCode += "if scripts_dir not in sys.path:\n"
    startupCode += "    sys.path.append(scripts_dir)\n\n"
    startupCode += "try:\n"
    startupCode += "    import Tripo3d_3dsMax_Bridge as bridge\n"
    startupCode += "    bridge.register()\n"
    startupCode += "except Exception as e:\n"
    startupCode += "    print(f\"[Tripo3D] Failed to auto-load: {e}\")\n"

    try (
        local f = createFile startupScript
        format "%" startupCode to:f
        close f
    ) catch (
        messageBox "Failed to create startup script." title:"Tripo3D Bridge"
    )

    -- 5. Execute now
    local reloadCode = ""
    reloadCode += "import sys\n"
    reloadCode += "import os\n"
    reloadCode += "import pymxs\n\n"
    reloadCode += "rt = pymxs.runtime\n"
    reloadCode += "scripts_dir = rt.getDir(rt.name(\"userScripts\"))\n"
    reloadCode += "if scripts_dir not in sys.path:\n"
    reloadCode += "    sys.path.append(scripts_dir)\n\n"
    reloadCode += "# Gracefully unregister previous instance if still running\n"
    reloadCode += "try:\n"
    reloadCode += "    import Tripo3d_3dsMax_Bridge as _old\n"
    reloadCode += "    _old.unregister()\n"
    reloadCode += "except Exception:\n"
    reloadCode += "    pass\n\n"
    reloadCode += "# Evict all cached bridge modules so the freshly copied files are loaded\n"
    reloadCode += "to_remove = [k for k in sys.modules if k == 'Tripo3d_3dsMax_Bridge' or k.startswith('Tripo3d_3dsMax_Bridge.')]\n"
    reloadCode += "for mod in to_remove:\n"
    reloadCode += "    del sys.modules[mod]\n\n"
    reloadCode += "try:\n"
    reloadCode += "    import Tripo3d_3dsMax_Bridge as bridge\n"
    reloadCode += "    # One-shot: show panel only for this install run; startup loader still uses register()\n"
    reloadCode += "    # WS starts with register() regardless of panel visibility (same as Maya).\n"
    reloadCode += "    bridge.register(show_panel=True)\n"
    reloadCode += "except Exception as e:\n"
    reloadCode += "    print(f\"[Tripo3D] Failed to load bridge: {e}\")\n"

    python.execute reloadCode

    messageBox "Tripo Bridge installed successfully!\n\nThe panel is open now. Later you can reopen it from the Tripo Bridge menu." title:"Tripo Bridge"
)
