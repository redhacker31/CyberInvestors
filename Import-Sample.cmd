@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if "%~1"=="" (
  echo Drag an authorized synthetic CSV onto Import-Sample.cmd.
  echo See sample-report\bars.csv for the expected layout.
  pause
  exit /b 1
)
echo Only use synthetic data you can store and analyze locally.
choice /m "Is this an authorized synthetic sample"
if not "%errorlevel%"=="1" exit /b 1
if exist "runtime\python.exe" (
  "runtime\python.exe" -m nifds.research.local_sample "%~f1" --synthetic --open
  if errorlevel 1 (
    pause
    exit /b 1
  )
  exit /b 0
)
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  py -3.12 -m nifds.research.local_sample "%~f1" --synthetic --open
) else (
  python -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" >nul 2>&1
  if errorlevel 1 exit /b 1
  python -m nifds.research.local_sample "%~f1" --synthetic --open
)
if errorlevel 1 (
  echo Import failed. Check the message above and your CSV.
  pause
  exit /b 1
)
pause
