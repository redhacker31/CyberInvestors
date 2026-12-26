@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo CYBERINVESTORS v2 - running the synthetic market replay
if exist "runtime\python.exe" (
  "runtime\python.exe" -m nifds.research.demo --open
  if errorlevel 1 (
    pause
    exit /b 1
  )
  exit /b 0
)
py -3.12 -c "import sys" >nul 2>&1
if not errorlevel 1 (
  py -3.12 -m nifds.research.demo --open
) else (
  python -c "import sys; assert sys.version_info >= (3, 12)" >nul 2>&1
  if errorlevel 1 (
    echo Install Python 3.12 or later with the Python launcher, then try again.
    pause
    exit /b 1
  )
  python -m nifds.research.demo --open
)
if errorlevel 1 (
  echo Replay failed. Review the message above.
  pause
  exit /b 1
)
endlocal
