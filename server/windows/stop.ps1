$Root = $PSScriptRoot
$Data = Join-Path $Root "data"
New-Item -ItemType Directory -Force $Data | Out-Null
New-Item -ItemType File -Force (Join-Path $Data "stopped") | Out-Null       # keeps autostart from restarting it
New-Item -ItemType File -Force (Join-Path $Data "stop.request") | Out-Null
$sup = Get-Content (Join-Path $Data "supervisor.pid") -ErrorAction SilentlyContinue
for ($i = 0; $i -lt 40 -and $sup -and (Get-Process -Id $sup -ErrorAction SilentlyContinue); $i++) { Start-Sleep 1 }
foreach ($f in "server.pid", "tunnel.pid", "supervisor.pid") {
  $p = Get-Content (Join-Path $Data $f) -ErrorAction SilentlyContinue
  if ($p -and (Get-Process -Id $p -ErrorAction SilentlyContinue)) { & taskkill.exe /T /F /PID $p 2>&1 | Out-Null }
  Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Data $f)
}
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Data "stop.request")
Write-Output "Clip Farmer server stopped. Run start.bat to start it again."
