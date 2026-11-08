@echo off
setlocal EnableExtensions
title Guyana House 3D - AI dataset tools
rem Double-click to manage the real-plan dataset (ai\README.md explains every step).
rem Uses the Python set up by "Run Checks.cmd" (backend\.venv).
set "DATASET_TOOLS_ROOT=%~dp0"
set "PY=%DATASET_TOOLS_ROOT%backend\.venv\Scripts\python.exe"
cd /d "%DATASET_TOOLS_ROOT%ai"
if not exist "%PY%" (
  echo The Python environment is missing. Run "Run Checks.cmd" once first, then try again.
  pause
  exit /b 1
)

:menu
cls
echo ============================================================
echo   Guyana House 3D - AI dataset tools
echo ============================================================
echo   1  Install / update the image tools (needed once before intake)
echo   2  Register a source (who provides plans + the agreement)
echo   3  Add a house (intake: documents, rights, checks)
echo   4  List houses
echo   5  Personal data: redact a document, or mark it as having none
echo   6  Set a document's scale
echo   7  Quality check (all houses)
echo   8  Annotation status (annotating / self_reviewed / expert_reviewed / accepted / rejected)
echo   9  Assign train / validation / test splits
echo   V  Verify the registry (rights, duplicates, leakage, file checksums)
echo   R  Dataset report (progress towards 1,000 houses)
echo   B  Recognition benchmark (compare local models; no training)
echo   E  Verify frozen benchmark data and training separation
echo   P  Check local AI environment (no training or installs)
echo   G  Stage 4A preparation commands and report
echo   T  Train the AI (opens "Train AI.cmd")
echo   H  All commands (help)
echo   0  Exit
echo.
set "CH="
set /p "CH=Choose: "
if "%CH%"=="1" goto install
if "%CH%"=="2" goto source
if "%CH%"=="3" goto intake
if "%CH%"=="4" goto list
if "%CH%"=="5" goto redact
if "%CH%"=="6" goto scale
if "%CH%"=="7" goto quality
if "%CH%"=="8" goto status
if "%CH%"=="9" goto split
if /i "%CH%"=="V" goto verify
if /i "%CH%"=="R" goto report
if /i "%CH%"=="B" goto benchmark
if /i "%CH%"=="E" goto benchmarkverify
if /i "%CH%"=="P" goto environmentcheck
if /i "%CH%"=="G" goto preparation
if /i "%CH%"=="T" goto train
if /i "%CH%"=="H" goto help
if "%CH%"=="0" exit /b 0
goto menu

:install
"%PY%" -m pip install --disable-pip-version-check -r requirements-cv.txt
goto done

:source
"%PY%" -m ghai source-add
goto done

:intake
echo Answer the questions. File paths can be dragged into this window.
"%PY%" -m ghai intake
goto done

:list
"%PY%" -m ghai list
goto done

:redact
set "H=" & set "D=" & set "BY=" & set "BOX="
set /p "H=House id (e.g. HP-000001): "
set /p "D=Document id (e.g. HP-000001-D01): "
set /p "BY=Your initials: "
echo Leave the box empty if the document has NO personal data.
set /p "BOX=Box to black out x0,y0,x1,y1 in pixels: "
if "%BOX%"=="" (
  "%PY%" -m ghai redact %H% --doc %D% --none-found --by %BY%
) else (
  choice /m "Is this the last personal detail on this document"
  if errorlevel 2 ("%PY%" -m ghai redact %H% --doc %D% --box %BOX% --by %BY%) else ("%PY%" -m ghai redact %H% --doc %D% --box %BOX% --all-removed --by %BY%)
)
goto done

:scale
set "H=" & set "D=" & set "ST=" & set "DPI="
set /p "H=House id: "
set /p "D=Document id: "
set /p "ST=Scale printed on the drawing (e.g. 1:100): "
set /p "DPI=Scan resolution in DPI (e.g. 300): "
"%PY%" -m ghai set-scale %H% --doc %D% --stated "%ST%" --dpi %DPI%
goto done

:quality
"%PY%" -m ghai quality-check
goto done

:status
set "H=" & set "S=" & set "BY=" & set "NOTE="
set /p "H=House id: "
set /p "S=New status (annotating, self_reviewed, expert_reviewed, accepted, rejected): "
set /p "BY=Your initials: "
set /p "NOTE=Note (required for rejected, optional otherwise): "
if "%NOTE%"=="" ("%PY%" -m ghai status %H% %S% --by %BY%) else ("%PY%" -m ghai status %H% %S% --by %BY% --note "%NOTE%")
goto done

:split
"%PY%" -m ghai split
goto done

:verify
"%PY%" -m ghai verify --check-files
goto done

:report
"%PY%" -m ghai dataset-report
echo.
echo (Saved as ai\datasets\reports\dataset-report.md)
goto done

:benchmark
"%PY%" -m ghai.benchmark --run
goto done

:benchmarkverify
"%PY%" -m ghai.benchmark --verify
goto done

:train
call "%DATASET_TOOLS_ROOT%Train AI.cmd"
goto menu

:environmentcheck
"%PY%" "%DATASET_TOOLS_ROOT%tools\ai-environment-doctor.py" --output "%DATASET_TOOLS_ROOT%.verification\stage4a\menu-doctor.json"
goto done

:preparation
"%PY%" -m ghai.preparation --help
echo.
echo Setup: "%DATASET_TOOLS_ROOT%docs\AI_STAGE4A_SETUP.md"
echo Report: "%DATASET_TOOLS_ROOT%docs\AI_STAGE4A_PREPARATION_REPORT.md"
echo Stage 4B training and model replacement still require explicit approval.
goto done

:help
"%PY%" -m ghai --help
goto done

:done
echo.
pause
goto menu
