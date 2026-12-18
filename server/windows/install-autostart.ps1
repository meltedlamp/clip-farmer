# Per-user autostart at logon, no admin. Re-runs the launcher every 10 minutes too, so a crashed
# supervisor comes back (a running one just exits immediately).
$Root = $PSScriptRoot
$launcher = Join-Path $Root "launcher.vbs"
$user = "$env:USERDOMAIN\$env:USERNAME"
try {
  $action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument ('"' + $launcher + '"') -WorkingDirectory $Root
  $trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
  $trigger.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 10)).Repetition
  $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable
  $principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
  Register-ScheduledTask -TaskName "ClipFarmerServer" -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description "Clip Farmer cloud clipper (server + Cloudflare tunnel)" -Force -ErrorAction Stop | Out-Null
  Write-Output "OK: Scheduled Task 'ClipFarmerServer' (at logon + every 10 min)"
} catch {
  Write-Output "Scheduled Task failed ($($_.Exception.Message)); using a Startup-folder shortcut instead"
  $lnk = Join-Path ([Environment]::GetFolderPath("Startup")) "Clip Farmer Server.lnk"
  $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
  $s.TargetPath = "wscript.exe"; $s.Arguments = '"' + $launcher + '"'; $s.WorkingDirectory = $Root; $s.WindowStyle = 7
  $s.Save()
  Write-Output "OK: Startup shortcut $lnk"
}
