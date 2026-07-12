' ASR 8099 daemon: keep ppt_show asr_server.py alive HIDDEN, restart 8s after it exits.
' Single hidden process = no console flicker. Single-instance is enforced by the
' 8099 port bind (a second instance fails to bind and exits fast - harmless).
' NOTE: keep this file ASCII-only. VBScript reads ANSI/GBK; UTF-8 Chinese
' comments corrupt the following lines (verified on _daemon.vbs 2026-07-02).
Set sh = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
dir_ = fso.GetParentFolderName(WScript.ScriptFullName)
py = dir_ & "\asr_env\Scripts\pythonw.exe"
If Not fso.FileExists(py) Then py = dir_ & "\asr_env\Scripts\python.exe"
If Not fso.FileExists(py) Then py = "pythonw.exe"
sh.CurrentDirectory = dir_
' Keep the ASR server alive: run hidden, wait for exit, restart after 8s.
Do
    sh.Run """" & py & """ """ & dir_ & "\asr_server.py""", 0, True
    WScript.Sleep 8000
Loop
