@echo off
rem Install the parts for furigana (fugashi + unidic-lite). About 50 MB. ASCII-only (DEVLOG #10, #68).
chcp 65001 > nul
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [Hamoru Beat] .venv not found. Please follow the install steps in README first.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m pip install "fugashi>=1.3" "unidic-lite>=1.0.8"
if errorlevel 1 (
  echo [Hamoru Beat] Install failed. Check your internet connection and try again.
) else (
  echo [Hamoru Beat] Furigana is ready. Please restart Hamoru Beat.
)
echo.
pause
