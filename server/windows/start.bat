@echo off
rem Start the Clip Farmer cloud clipper (server + tunnel), hidden. Safe to run twice.
del /q "%~dp0data\stopped" 2>nul
wscript.exe "%~dp0launcher.vbs"
echo Clip Farmer server is starting in the background. Logs: %~dp0logs
timeout /t 3 >nul
