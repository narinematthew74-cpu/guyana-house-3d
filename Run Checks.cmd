@echo off
title Guyana House 3D - project checks
rem Double-click to run the project's real checks:
rem   frontend: npm install, npm test (Vitest), npm run typecheck, npm run lint, npm run build
rem   backend:  pytest (in backend\.venv, created on first run)
rem   ai:       pytest for the dataset/annotation pipeline (uses the backend venv)
rem Results are written to checks-report.txt next to this file.
rem Tip: close the running viewer window first (npm run build and the dev server share .next).
cd /d "%~dp0"
set "REPORT=%~dp0checks-report.txt"
set NO_COLOR=1
set FORCE_COLOR=0
set CI=1
set NEXT_TELEMETRY_DISABLED=1

echo Guyana House 3D checks > "%REPORT%"
echo Started %date% %time% >> "%REPORT%"
for /f "delims=" %%v in ('node --version 2^>^&1') do echo node %%v >> "%REPORT%"

cd /d "%~dp0frontend"
call :step "npm install" npm.cmd install --no-audit --no-fund
call :step "npm test" npm.cmd test
call :step "npm run typecheck" npm.cmd run typecheck
call :step "npm run lint" npm.cmd run lint
call :step "npm run build" npm.cmd run build

cd /d "%~dp0backend"
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
  echo. >> "%REPORT%"
  echo ===== backend pytest: SKIPPED - Python is not installed or not on PATH ===== >> "%REPORT%"
  goto :done
)
if not exist .venv\Scripts\python.exe call :step "create backend venv" %PY% -m venv .venv
call :step "pip install" .venv\Scripts\python.exe -m pip install --disable-pip-version-check -q -r requirements.txt
call :step "contract schema check" .venv\Scripts\python.exe -m app.schema
call :step "backend pytest" .venv\Scripts\python.exe -m pytest -q

rem AI dataset pipeline (ai/ghai). Core tests need only pydantic + pytest (already in the backend venv);
rem image/model tests are skipped unless ai\requirements-cv.txt is installed.
cd /d "%~dp0ai"
call :step "ai pytest" ..\backend\.venv\Scripts\python.exe -m pytest -q

:done
echo. >> "%REPORT%"
echo Finished %date% %time% >> "%REPORT%"
echo.
echo All checks finished. Results: checks-report.txt
echo Summary:
findstr /b /c:"===== " "%REPORT%"
echo.
echo Press any key to close.
pause >nul
exit /b 0

:step
echo Running %~1 ...
echo. >> "%REPORT%"
echo ----- %~1 ----- >> "%REPORT%"
set "LABEL=%~1"
shift
call %1 %2 %3 %4 %5 %6 %7 %8 %9 >> "%REPORT%" 2>&1
set "RC=%errorlevel%"
if "%RC%"=="0" (echo ===== %LABEL%: PASSED ===== >> "%REPORT%") else (echo ===== %LABEL%: FAILED exit code %RC% ===== >> "%REPORT%")
exit /b 0
