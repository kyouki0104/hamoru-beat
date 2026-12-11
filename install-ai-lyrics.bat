@echo off
rem Install the parts for "AI lyric timing" (stable-ts + Whisper). About 1 GB. ASCII-only (DEVLOG #10).
chcp 65001 > nul
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [Hamoru Beat] .venv not found. Please follow the install steps in README first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m hamoru.setup_ai
echo.
pause
