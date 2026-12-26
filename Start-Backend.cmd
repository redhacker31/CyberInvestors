@echo off
setlocal
cd /d "%~dp0" || exit /b 1
docker compose version >nul 2>&1
if errorlevel 1 (
  echo Install Docker Desktop with Compose v2 and start Docker Desktop.
  goto failed
)
if exist "runtime\python.exe" (
  "runtime\python.exe" -m deploy.bootstrap --pin
  if errorlevel 1 goto failed
) else (
  py -3.13 -c "import sys" >nul 2>&1
  if not errorlevel 1 (
    py -3.13 -m deploy.bootstrap --pin
  ) else (
    py -3.12 -c "import sys" >nul 2>&1
    if not errorlevel 1 (
      py -3.12 -m deploy.bootstrap --pin
    ) else (
      python -c "import sys; sys.exit(sys.version_info[:2] not in [(3,12),(3,13)])" >nul 2>&1
      if errorlevel 1 (
        echo Install Python 3.12 or 3.13, or extract the full Windows package.
        goto failed
      )
      python -m deploy.bootstrap --pin
    )
  )
  if errorlevel 1 goto failed
)
docker compose up -d --build
if errorlevel 1 goto failed
powershell.exe -NoProfile -Command "for ($i=0; $i -lt 60; $i++) { try { $q=[System.Net.WebRequest]::Create('http://127.0.0.1:8000/readyz'); $q.Proxy=$null; $q.Timeout=3000; $res=$q.GetResponse(); $res.Close(); if ($res.StatusCode -eq 200) { exit 0 } } catch {} Start-Sleep 2 }; exit 1"
if errorlevel 1 goto failed
echo Paste the following local token into the terminal. Do not share it.
docker compose run --rm --no-deps token
if errorlevel 1 goto failed
echo Use Connections in the main terminal to switch to the shared account.
echo To stop the local backend, run docker compose down in this folder.
echo The standalone shared terminal is also at http://127.0.0.1:8000/
if exist "runtime\python.exe" (
  "runtime\python.exe" -m apps.terminal --shared
) else (
  start "" "http://127.0.0.1:8000/"
)
pause
exit /b 0
:failed
echo Check Docker Desktop, Python and port 8000. See README.md for help.
pause
exit /b 1
