@echo off
setlocal
cd /d "%~dp0"
set "PATH=%LOCALAPPDATA%\ffmpeg\bin;%LOCALAPPDATA%\Programs\Ollama;%PATH%"
set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
if not exist "%PY%" set "PY=python"
if not defined OLLAMA_CONTEXT_LENGTH set "OLLAMA_CONTEXT_LENGTH=8192"
rem One-time setup for Clip Farmer: Python packages + Ollama + Qwen models (about 6.6 GB download).
title Clip Farmer setup
"%PY%" setup_clipfarmer.py
echo.
echo Finished. Press any key to close.
if "%1"=="" pause >nul
endlocal
