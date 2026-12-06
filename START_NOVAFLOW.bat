@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set STUDYFORGE_LOCAL_DEMO_STUDENT_ID=admin123
set STUDYFORGE_LOCAL_DEMO_PASSWORD=88888888
set STUDYFORGE_LOCAL_DEMO_DISPLAY_NAME=林晓舟
set STUDYFORGE_LIBRETV_ENABLED=1
cd /d "%~dp0"
if exist "%~dp0desktop\src-tauri\resources\runtime\node.exe" set "PATH=%~dp0desktop\src-tauri\resources\runtime;%PATH%"
title NovaFlow v0.3.0 - 8100

rem Keep the stale-source supervisor alive even when the web server is already running.
start "" /b python -m app.internships.worker --loop --if-stale-hours 12 --interval-minutes 30 >nul 2>&1

rem Already running? Just open the browser, do not start a second server.
netstat -ano | findstr /r /c:"127.0.0.1:8100 .*LISTENING" >nul 2>&1
if not errorlevel 1 (
  start "" "http://127.0.0.1:8100"
  exit /b 0
)

echo Starting NovaFlow at http://127.0.0.1:8100
rem Open the browser only after the port is ready.
start "" /b powershell -NoProfile -ExecutionPolicy Bypass -Command "for ($i=0; $i -lt 120; $i++) { try { $c = New-Object Net.Sockets.TcpClient('127.0.0.1', 8100); $c.Close(); Start-Process 'http://127.0.0.1:8100'; exit } catch { Start-Sleep -Milliseconds 500 } }"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8100

