@echo off
setlocal
if not defined LOCALAPPDATA exit /b 1
set "FEED=%LOCALAPPDATA%\CyberInvestors\NSE"
if not exist "%FEED%\" mkdir "%FEED%"
if not exist "%FEED%\" (
  echo Cannot create the local feed directory.
  pause
  exit /b 1
)
if not exist "%FEED%\NSE-template.csv" copy /-Y "%~dp0docs\NSE-template.csv" "%FEED%\NSE-template.csv" >nul
start "" "%SystemRoot%\explorer.exe" "%FEED%"
exit /b 0
