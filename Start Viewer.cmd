@echo off
title Guyana House 3D viewer
rem Double-click this file to start the 3D viewer and open it in your browser.
rem Close this window to stop the viewer.
cd /d "%~dp0frontend"

rem Already running? Just open the browser.
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://localhost:3000 | Out-Null; exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel%==0 (
  start "" http://localhost:3000
  exit /b 0
)

rem Install dependencies on the first run, and again whenever package.json changes.
powershell -NoProfile -Command "$m = 'node_modules\.package-lock.json'; if (-not (Test-Path $m)) { exit 1 }; if ((Get-Item package.json).LastWriteTime -gt (Get-Item $m).LastWriteTime) { exit 1 }; exit 0" >nul 2>&1
if errorlevel 1 (
  echo Installing dependencies - this can take a few minutes...
  call npm.cmd install --no-audit --no-fund
  if errorlevel 1 goto :error
)

rem Open the browser as soon as the dev server answers.
start "" /min powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 120; $i++) { try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://localhost:3000 | Out-Null; Start-Process http://localhost:3000; break } catch { Start-Sleep -Seconds 1 } }"

echo Starting the Guyana House 3D viewer...
echo Your browser will open automatically. Keep this window open while you use it.
echo.
call npm.cmd run dev
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo Something went wrong - see the messages above. Press any key to close.
pause >nul
exit /b 1
