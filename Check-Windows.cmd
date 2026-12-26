@echo off
setlocal
cd /d "%~dp0" || exit /b 1
echo Checking the Windows package and a temporary paper account...
if not exist "runtime\python.exe" (
  echo Extract the entire Windows x64 build into a local folder.
  pause
  exit /b 1
)
"runtime\python.exe" -m deploy.check_desktop --report
if errorlevel 1 (
  echo Desktop check failed. Review the details above.
  pause
  exit /b 1
)
pause
exit /b 0
