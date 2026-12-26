@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if "%~1"=="" (
  echo Drag your own .cipaper backup onto Review-Backup.cmd to inspect a separate copy.
  pause
  exit /b 1
)
echo This creates an unencrypted review copy without changing either active account.
choice /m "Recover a separate review copy"
if not "%errorlevel%"=="1" exit /b 1
if not exist "runtime\python.exe" (
  echo Extract the entire Windows package first.
  pause
  exit /b 1
)
"runtime\python.exe" -m deploy.paper_backup --review "%~f1"
if errorlevel 1 (
  echo Recovery failed. Check the file and Windows profile.
  pause
  exit /b 1
)
pause
