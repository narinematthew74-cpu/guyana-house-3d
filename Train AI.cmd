@echo off
setlocal EnableExtensions
title Guyana House 3D - Train AI
rem Double-click to train the floor-plan AI on public datasets (ai\README.md, docs\AI_TRAINING.md).
rem Uses the Python set up by "Run Checks.cmd" (backend\.venv). Data and runs stay out of Git.
cd /d "%~dp0ai"
set "PY=%~dp0backend\.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo The Python environment is missing. Run "Run Checks.cmd" once first, then try again.
  pause
  exit /b 1
)

:menu
cls
echo ============================================================
echo   Guyana House 3D - Train AI
echo ============================================================
echo   Available datasets:
echo     - ResPlan                      [commercial licence, review flag]
echo     - FloorplanQA                  [synthetic rooms; HSSD part research only]
echo     - CubiCasa5K                   [Research Only]
echo     - FloorplanVLM                 [Derived from CubiCasa5K / licence review]
echo     - Synthetic                    [our generated plans]
echo   Training profile: [General Floor Plan Baseline]
echo ------------------------------------------------------------
echo   1  DO EVERYTHING: first training run (self-test, download, prepare, train, test, inference)
echo   2  Install / update training tools (PyTorch; GPU build if you have NVIDIA)
echo   3  Self-test (a few minutes, no downloads)
echo   4  Dataset status and licences
echo   5  Download + prepare ResPlan only
echo   6  Train General Floor Plan Baseline - quick (CPU friendly)
echo   7  Train General Floor Plan Baseline - standard (all data, for a GPU)
echo   8  Evaluate the latest run (validation split)
echo   9  Run the AI on a plan image
echo   A  Add a real plan to the evaluation set (never used for training)
echo   E  Evaluate the AI on ALL real plans in the set (stage-by-stage report)
echo   R  Re-report the latest run with real-world scale (after an update)
echo   O  Open the training runs folder
echo   X  Research-only datasets (never used for a product model)
echo   0  Exit
echo.
set "CH="
set /p "CH=Choose: "
if "%CH%"=="1" goto all
if "%CH%"=="2" goto install
if "%CH%"=="3" goto selftest
if "%CH%"=="4" goto list
if "%CH%"=="5" goto resplan
if "%CH%"=="6" goto quick
if "%CH%"=="7" goto standard
if "%CH%"=="8" goto evaluate
if "%CH%"=="9" goto infer
if /i "%CH%"=="A" goto addplan
if /i "%CH%"=="E" goto realeval
if /i "%CH%"=="R" goto rescale
if /i "%CH%"=="O" goto open
if /i "%CH%"=="X" goto research
if "%CH%"=="0" exit /b 0
goto menu

:all
"%PY%" -c "import torch" 2>nul || "%PY%" tools\install_train.py
"%PY%" -m ghai first-run
echo.
echo Log: ai\runs\first-run.log    Summary and pictures: the newest folder in ai\runs\
goto done

:install
"%PY%" tools\install_train.py
goto done

:selftest
"%PY%" -m ghai train-selftest
goto done

:list
"%PY%" -m ghai datasets list
goto done

:resplan
"%PY%" -m ghai datasets download resplan && "%PY%" -m ghai datasets prepare resplan && "%PY%" -m ghai datasets validate resplan
goto done

:quick
"%PY%" -m ghai train --dataset commercial_compatible --preset quick
goto done

:standard
"%PY%" -m ghai datasets prepare resplan && "%PY%" -m ghai train --dataset commercial_compatible --preset standard
goto done

:evaluate
"%PY%" -m ghai evaluate
goto done

:infer
set "IMG=" & set "W="
echo Drag a plan image (PNG/JPG) into this window, then press Enter.
set /p "IMG=Image: "
echo To get a 3D house the AI needs the size. Type the house's overall width, outside wall to outside wall,
echo as a number with a unit, e.g. 40ft or 12.2m. Press Enter to skip (you still get the overlay).
set /p "W=Overall width: "
if "%W%"=="" ("%PY%" -m ghai infer --input %IMG%) else ("%PY%" -m ghai infer --input %IMG% --width %W%)
echo Results are in the newest ai\runs\...\inference folder (overlay PNG, prediction, normalized plan, project file).
goto done

:addplan
"%PY%" -m ghai realplan add
"%PY%" -m ghai realplan list
goto done

:realeval
"%PY%" -m ghai realplan eval
echo.
echo Report: the newest folder in ai\runs\...\real-eval\  (history: ai\runs\real-eval-history.json)
goto done

:rescale
"%PY%" -m ghai rescale-report
echo.
echo Log: ai\runs\first-run.log
goto done

:open
if not exist runs mkdir runs
start "" "%~dp0ai\runs"
goto menu

:research
echo.
echo Research-only datasets are NON-COMMERCIAL. They are stored separately (ai\datasets\public\research_only),
echo and a model trained on them is marked research-only and can never ship in the app.
echo CubiCasa5K is a 5.5 GB download; FloorplanVLM needs about 280 MB plus "pip install pyarrow".
choice /m "Download and prepare FloorplanVLM (validation+test files) for research"
if errorlevel 2 goto menu
"%PY%" -m pip install --disable-pip-version-check pyarrow
"%PY%" -m ghai datasets download floorplan-vlm --accept-research-only && "%PY%" -m ghai datasets prepare floorplan-vlm --accept-research-only
goto done

:done
echo.
pause
goto menu
