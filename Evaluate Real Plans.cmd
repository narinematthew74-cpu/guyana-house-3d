@echo off
setlocal EnableExtensions
title Guyana House 3D - Evaluate real plans
rem Double-click: runs the real-plan evaluation (same as "Train AI.cmd" option E) and
rem saves what it printed to real-eval-latest.txt. Evaluation only: nothing is trained.
cd /d "%~dp0ai"
set "PY=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo The Python environment is missing. Run "Run Checks.cmd" once first, then try again.
  pause
  exit /b 1
)
echo Evaluating the real plans - this takes a few minutes...
"%PY%" -m ghai realplan eval > "%~dp0real-eval-latest.txt" 2>&1
echo exit code %ERRORLEVEL% >> "%~dp0real-eval-latest.txt"
type "%~dp0real-eval-latest.txt"
echo.
echo Saved to real-eval-latest.txt. Press any key to close.
pause >nul
