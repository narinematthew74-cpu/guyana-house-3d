@echo off
setlocal
title GuyanaHouse 3D - experimental comparison development desktop
cd /d "%~dp0"
set "NEXT_PUBLIC_GHAI_RESEARCH_COMPARISON=1"
set "GHAI_RESEARCH_COMPARISON=1"
set "GHAI_DESKTOP_DATA_OVERRIDE=%LOCALAPPDATA%\GuyanaHouse3D-Research"
echo Research previews are isolated. Stable application projects are not opened.
echo Close this application and use Start Desktop.cmd to return to stable operation.
call node tools/desktop.mjs cargo build --locked --offline
if errorlevel 1 (
  echo Development build failed. No release application was changed.
  pause
  exit /b 1
)
start "" "%~dp0frontend\src-tauri\target\debug\guyana-house-3d.exe"
endlocal
