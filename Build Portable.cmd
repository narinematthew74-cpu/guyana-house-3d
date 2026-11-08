@echo off
setlocal
cd /d "%~dp0frontend"
set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"
call npm run desktop:portable
if errorlevel 1 pause
