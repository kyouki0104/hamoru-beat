@echo off
rem Create a "Hamoru Beat Dev" shortcut on the desktop for this developer copy (run once).
rem The installer (v1.5) makes its own "Hamoru Beat" shortcut, so this one has a different name (DEVLOG #76).
rem Batch files stay ASCII-only: cmd on Chinese/Japanese Windows reads them as GBK/CP932 (DEVLOG #10).
cd /d %~dp0
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
  echo [Hamoru Beat] .venv not found. Please follow the install steps in README first.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Hamoru Beat Dev.lnk'); $s.TargetPath='%PYW%'; $s.Arguments='app.py'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0web\assets\icon.ico'; $s.Description='Hamoru Beat (developer copy)'; $s.Save()"
echo [Hamoru Beat] Shortcut "Hamoru Beat Dev" created on your desktop.
pause
