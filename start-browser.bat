@echo off
rem Start Hamoru Beat in the web browser (same as v1.0). Press Ctrl+C to stop.
chcp 65001 > nul
cd /d %~dp0
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe run.py
) else (
  python run.py
)
pause
