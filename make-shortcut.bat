@echo off
rem Create a "Hamoru Beat" shortcut on the desktop (run once).
rem Batch files stay ASCII-only: cmd on Chinese/Japanese Windows reads them as GBK/CP932 (DEVLOG #10).
cd /d %~dp0
set "PYW=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PYW%" (
  echo [Hamoru Beat] .venv not found. Please follow the install steps in README first.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Hamoru Beat.lnk'); $s.TargetPath='%PYW%'; $s.Arguments='app.py'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0web\assets\icon.ico'; $s.Description='Hamoru Beat'; $s.Save()"
echo [Hamoru Beat] Shortcut created on your desktop.
pause
