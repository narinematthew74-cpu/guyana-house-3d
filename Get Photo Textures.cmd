@echo off
title Get photo textures
rem Downloads free (CC0) photo textures from Poly Haven into frontend\public\textures.
rem Optional: without them the viewer uses its built-in procedural textures.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "tools\get-photo-textures.ps1"
echo.
if errorlevel 1 (
  echo Something went wrong - see the messages above.
) else (
  echo Finished. Refresh the viewer in your browser to use the photo textures.
)
echo Press any key to close.
pause >nul
