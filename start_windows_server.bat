@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\start_windows_server.ps1" %*
set "serverExit=%errorlevel%"
if not "%serverExit%"=="0" if "%~1"=="" pause
endlocal & exit /b %serverExit%
