Option Explicit
Dim fso, shell, scriptDir, repoDir, targetScript
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
repoDir = fso.GetParentFolderName(scriptDir)
targetScript = fso.BuildPath(repoDir, "tray_monitor.pyw")
shell.Run "pythonw.exe """ & targetScript & """", 0, False
