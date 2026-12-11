@echo off
rem Start Hamoru Beat in its own app window (v1.1). Browser version: start-browser.bat
cd /d %~dp0
if exist .venv\Scripts\pythonw.exe (
  start "" .venv\Scripts\pythonw.exe app.py
) else (
  start "" pythonw app.py
)
