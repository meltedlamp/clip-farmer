@echo off
setlocal
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\ffmpeg\bin;%LOCALAPPDATA%\Android\Sdk\platform-tools;%LOCALAPPDATA%\Programs\Ollama;%PATH%"
if exist "%LOCALAPPDATA%\Android\Sdk" (
  set "ANDROID_HOME=%LOCALAPPDATA%\Android\Sdk"
  set "ANDROID_SDK_ROOT=%LOCALAPPDATA%\Android\Sdk"
)
if exist "C:\Program Files\Android\Android Studio\jbr" set "JAVA_HOME=C:\Program Files\Android\Android Studio\jbr"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
if not defined OLLAMA_CONTEXT_LENGTH set "OLLAMA_CONTEXT_LENGTH=8192"
rem Clip Farmer - Aman's own clip agent.
rem   clipfarmer.bat                       chat mode
rem   clipfarmer.bat "make 3 NickEh30 GTA 6 villain-arc Shorts and post them on Melted"
rem   options: --provider NAME  --channel NAME  --no-post  --yes  --providers
rem   profiles:  --signup  --login  --logout  --whoami  --user NAME   (everyone gets their own private folder)
title Clip Farmer
curl.exe -s http://127.0.0.1:11434/api/tags >nul 2>&1
if not errorlevel 1 goto run
if not exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" goto run
echo Starting Ollama (local AI)...
start "Ollama" /min "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" serve
timeout /t 5 /nobreak >nul
:run
"%PY%" clipfarmer.py %*
endlocal
