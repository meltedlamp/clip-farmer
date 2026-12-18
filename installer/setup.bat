@echo off
rem Clip Farmer fast setup. Double-click this file. Safe to run again. Needs no Python and no admin rights.
cd /d "%~dp0"
title Clip Farmer setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" %*
set "RC=%ERRORLEVEL%"
echo.
echo %* | find /i "--no-pause" >nul
if errorlevel 1 (
  echo Press any key to close this window.
  pause >nul
)
exit /b %RC%
