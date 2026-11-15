@echo off
setlocal EnableExtensions DisableDelayedExpansion
title GuyanaHouse 3D - Local AI evaluation
set "EVAL_REPO=%~dp0"
set "EVAL_PY=%EVAL_REPO%backend\.venv\Scripts\python.exe"
if not exist "%EVAL_PY%" goto missing_python
cd /d "%EVAL_REPO%ai"
if errorlevel 1 exit /b 2
if "%~1"=="" goto inspect
"%EVAL_PY%" -m ghai.realworld.coverage_local %*
set "EVAL_CODE=%ERRORLEVEL%"
goto finished
:inspect
"%EVAL_PY%" -m ghai.realworld.coverage_local inspect
set "EVAL_CODE=%ERRORLEVEL%"
:finished
echo.
echo Evaluation exit code: %EVAL_CODE%
if "%~1"=="" pause
exit /b %EVAL_CODE%
:missing_python
echo The app's existing Python environment was not found:
echo "%EVAL_PY%"
echo Use the Python environment from your installed project to run the local evaluation module.
if "%~1"=="" pause
exit /b 2
