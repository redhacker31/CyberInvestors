@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist runtime\python.exe (
  echo Use the complete extracted Windows x64 package.
  pause
  exit /b 1
)
runtime\python.exe -m deploy.install_windows
if errorlevel 1 (
  echo Installation failed. See the message above.
  pause
  exit /b 1
)
pause
