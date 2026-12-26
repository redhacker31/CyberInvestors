@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title CYBERINVESTORS 4.3 - Direct NSE snapshots
echo Keep this window open. Press Ctrl+C to stop.
if exist "runtime\python.exe" (
  "runtime\python.exe" -m apps.outlook --nse-sftp
) else (
  py -3.13 -c "import sys" >nul 2>&1
  if not errorlevel 1 (
    py -3.13 -m apps.outlook --nse-sftp
  ) else (
    py -3.12 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
      py -3.12 -m apps.outlook --nse-sftp
    ) else (
      python -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" >nul 2>&1
      if errorlevel 1 (
        echo Install Python 3.12 or 3.13, or extract the full Windows package.
        pause
        exit /b 1
      )
      python -m apps.outlook --nse-sftp
    )
  )
)
if errorlevel 1 (
  echo Launch failed. Check that the full package was extracted to a writable folder.
  pause
  exit /b 1
)
exit /b 0
