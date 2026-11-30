Option Explicit
Dim fso, shell, scriptDir, targetScript
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
targetScript = fso.BuildPath(scriptDir, "tray_monitor.pyw")
shell.Run "pythonw.exe """ & targetScript & """", 0, False
