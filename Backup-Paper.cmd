@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo Close both paper simulators first. This backs up synthetic accounts only.
if not exist "runtime\python.exe" (
  echo Extract the entire Windows package first.
  pause
  exit /b 1
)
"runtime\python.exe" -m deploy.paper_backup
if errorlevel 1 (
  echo Backup failed. Check the account, disk space and Windows profile.
  pause
  exit /b 1
)
pause
