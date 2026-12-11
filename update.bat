@echo off
rem Install or update the libraries Hamoru Beat needs (run after each update).
rem ASCII-only on purpose (DEVLOG #10).
chcp 65001 > nul
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [Hamoru Beat] .venv not found. Please follow the install steps in README first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install -r requirements.txt
echo.
echo [Hamoru Beat] Done. You can now start the app with start.bat
pause
