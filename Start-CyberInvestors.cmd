@echo off
setlocal
cd /d "%~dp0" || exit /b 1
title CyberInvestors 4.3 - Quant terminal
echo NSE Direct - delayed 1-3 minutes. For offline use run Start-Demo.cmd. Keep this window open. Ctrl+C stops the engine.
if exist "runtime\python.exe" (
  "runtime\python.exe" -m apps.terminal --nse-direct
) else (
  py -3.13 -c "import sys" >nul 2>&1
  if not errorlevel 1 (
    py -3.13 -m apps.terminal --nse-direct
  ) else (
    py -3.12 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
      py -3.12 -m apps.terminal --nse-direct
    ) else (
      python -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" >nul 2>&1
      if errorlevel 1 (
        echo Install Python 3.12 or 3.13, or extract the full Windows package.
        pause
        exit /b 1
      )
      python -m apps.terminal --nse-direct
    )
  )
)
if errorlevel 1 (
  echo Launch failed. Check that the full package was extracted to a writable folder.
  pause
  exit /b 1
)
exit /b 0
