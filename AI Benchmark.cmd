@echo off
cd /d "%~dp0"
set "PYTHONPATH=%CD%\ai"
"%CD%\backend\.venv\Scripts\python.exe" -m ghai.benchmark --run
pause
