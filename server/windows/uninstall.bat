@echo off
rem Stops the server and removes autostart. Delete this folder afterwards to remove everything.
call "%~dp0stop.bat"
powershell.exe -NoProfile -Command "Unregister-ScheduledTask -TaskName ClipFarmerServer -Confirm:$false -EA SilentlyContinue; Remove-Item -Force -EA SilentlyContinue (Join-Path ([Environment]::GetFolderPath('Startup')) 'Clip Farmer Server.lnk')"
echo Autostart removed. You can now delete %~dp0
pause
