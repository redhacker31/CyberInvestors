@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title CYBERINVESTORS 4.3 - Check-NSE
echo NSE public access check - no account details required
if exist "runtime\python.exe" (
  "runtime\python.exe" -m deploy.check_nse_direct
) else (
  py -3.13 -c "import sys" >nul 2>&1
  if not errorlevel 1 (
    py -3.13 -m deploy.check_nse_direct
  ) else (
    py -3.12 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
      py -3.12 -m deploy.check_nse_direct
    ) else (
      python -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" >nul 2>&1
      if errorlevel 1 (
        echo Install Python 3.12 or 3.13, or extract the full Windows package.
        pause
        exit /b 1
      )
      python -m deploy.check_nse_direct
    )
  )
)
if errorlevel 1 (
  echo Launch failed. Check that the full package was extracted to a writable folder.
  pause
  exit /b 1
)
pause
exit /b 0
