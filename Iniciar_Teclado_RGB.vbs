Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = baseDir

pyw = "pythonw.exe"
localApp = sh.ExpandEnvironmentStrings("%LOCALAPPDATA%") & "\Programs\Python"
If fso.FolderExists(localApp) Then
    For Each subf In fso.GetFolder(localApp).SubFolders
        cand = subf.Path & "\pythonw.exe"
        If fso.FileExists(cand) Then
            pyw = cand
            Exit For
        End If
    Next
End If

sh.Run """" & pyw & """ -m razer_rgb_hotkeys.app", 0, False
