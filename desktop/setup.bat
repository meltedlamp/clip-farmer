@echo off
setlocal
cd /d "%~dp0"
rem One-click setup for Clip Farmer v2: Python packages, ffmpeg check/install, meme assets, desktop shortcut.
set "PATH=%LOCALAPPDATA%\ffmpeg\bin;%PATH%"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
title Clip Farmer setup
"%PY%" setup_v2.py %*
echo.
echo Finished. Press any key to close.
if "%1"=="" pause >nul
endlocal
