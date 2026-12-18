@echo off
setlocal
cd /d "%~dp0"
rem Clip Farmer v2 dashboard (desktop shortcut "Clip Farmer"). Opens http://127.0.0.1:8765 in your browser.
set "PATH=%LOCALAPPDATA%\ffmpeg\bin;%LOCALAPPDATA%\Programs\Ollama;%PATH%"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
if not defined OLLAMA_CONTEXT_LENGTH set "OLLAMA_CONTEXT_LENGTH=8192"
set "PYTHONIOENCODING=utf-8"
rem already running? just open the browser
curl.exe -s -o nul http://127.0.0.1:8765/ >nul 2>&1
if not errorlevel 1 (
  start "" http://127.0.0.1:8765/
  goto end
)
rem start the local AI if it is installed and not running
curl.exe -s http://127.0.0.1:11434/api/tags >nul 2>&1
if errorlevel 1 if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" start "Ollama" /min "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" serve
rem the server runs in a small minimized window: close that window to stop Clip Farmer
start "Clip Farmer (close to stop)" /min "%PY%" webapp.py
:end
endlocal
