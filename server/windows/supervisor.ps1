# Clip Farmer server supervisor: keeps the API server and the Cloudflare quick tunnel running,
# registers the tunnel address with the website relay, restarts anything that crashes.
# Started hidden by launcher.vbs (Scheduled Task at logon, or start.bat). Logs go to .\logs\
$ErrorActionPreference = "Continue"
$Root = $PSScriptRoot
Set-Location $Root
$Logs = Join-Path $Root "logs"
$Data = Join-Path $Root "data"
New-Item -ItemType Directory -Force $Logs, $Data | Out-Null

function Log($m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Add-Content -Encoding UTF8 (Join-Path $Logs "supervisor.log") }

if (Test-Path (Join-Path $Data "stopped")) { exit 0 }      # stop.bat was used; start.bat clears this
$lock = Join-Path $Data "supervisor.pid"
if (Test-Path $lock) {
  $old = Get-Content $lock -ErrorAction SilentlyContinue
  if ($old -and (Get-Process -Id $old -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like "powershell*" })) { exit 0 }
}
$PID | Set-Content $lock

# ---- settings from .env (the relay secret stays in this process only, never logged) ----
$cfg = @{}
Get-Content (Join-Path $Root ".env") -ErrorAction SilentlyContinue | ForEach-Object {
  if ($_ -match '^\s*([A-Z0-9_]+)\s*=\s*(.*)$') { $cfg[$matches[1]] = $matches[2].Trim() }
}
foreach ($k in $cfg.Keys) { if ($k -ne "CF_RELAY_SECRET") { [Environment]::SetEnvironmentVariable($k, $cfg[$k], "Process") } }
$env:PATH = "$Root\bin;$Root\.venv\Scripts;" + $env:PATH
$env:CF_DATA_DIR = $Data
$env:CF_REQUIRE_RELAY = "1"
$env:CF_TRUST_PROXY = "0"
$env:PYTHONUTF8 = "1"
$env:PYTHONUNBUFFERED = "1"
$env:HF_HOME = Join-Path $Data "hf"
$Relay = $cfg["CF_RELAY_URL"]
$Secret = $cfg["CF_RELAY_SECRET"]
$Port = if ($cfg["CF_PORT"]) { $cfg["CF_PORT"] } else { "7860" }
$TokenFile = Join-Path $Data "relay_token"

function New-Token {
  $b = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  return ([Convert]::ToBase64String($b)).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}
function Rotate($name) {
  $p = Join-Path $Logs $name
  if ((Test-Path $p) -and ((Get-Item $p).Length -gt 0)) { Move-Item -Force $p "$p.1" }
  return $p
}
function Start-Server {
  $o = Rotate "server.log"; $e = Rotate "server.err.log"
  $a = @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port")
  $p = Start-Process -FilePath "$Root\.venv\Scripts\python.exe" -ArgumentList $a -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $o -RedirectStandardError $e -PassThru
  $p.Id | Set-Content (Join-Path $Data "server.pid")
  return $p
}
function Start-Tunnel {
  $o = Rotate "tunnel.out.log"; $e = Rotate "tunnel.log"
  $a = @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:$Port")
  $p = Start-Process -FilePath "$Root\bin\cloudflared.exe" -ArgumentList $a -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $o -RedirectStandardError $e -PassThru
  $p.Id | Set-Content (Join-Path $Data "tunnel.pid")
  return $p
}
function Find-TunnelUrl {
  for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep 1
    $t = Get-Content (Join-Path $Logs "tunnel.log") -Raw -ErrorAction SilentlyContinue
    if ($t -match 'https://[a-z0-9-]+\.trycloudflare\.com') { return $matches[0] }
  }
  return $null
}
function Test-Local { try { (Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$Port/health" -TimeoutSec 10).StatusCode -eq 200 } catch { $false } }
function Test-Public($u) { try { (Invoke-WebRequest -UseBasicParsing "$u/health" -TimeoutSec 20).StatusCode -eq 200 } catch { $false } }
function Register($u) {
  $body = @{ url = $u; token = $script:token } | ConvertTo-Json -Compress
  $h = @{ Authorization = "Bearer $Secret" }
  Invoke-RestMethod -Method Post -Uri "$Relay/_register" -Headers $h -ContentType "application/json" -Body $body -TimeoutSec 20 | Out-Null
}
function Stop-All {
  foreach ($p in @($script:server, $script:tunnel)) {
    if ($p -and -not $p.HasExited) { & taskkill.exe /T /F /PID $p.Id 2>&1 | Out-Null }
  }
  try { Invoke-RestMethod -Method Delete -Uri "$Relay/_register" -Headers @{ Authorization = "Bearer $Secret" } -TimeoutSec 10 | Out-Null } catch {}
  Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Data "server.pid"), (Join-Path $Data "tunnel.pid"), $lock
}

Log "supervisor started (pid $PID)"
$server = $null; $tunnel = $null; $url = $null; $token = $null
$lastReg = [datetime]::MinValue; $lastPublic = Get-Date; $localFails = 0; $publicFails = 0
try {
  while ($true) {
    if (Test-Path (Join-Path $Data "stop.request")) { Log "stop requested"; break }

    if (-not $server -or $server.HasExited) {
      if ($server) { Log "server exited (code $($server.ExitCode)), restarting" }
      $server = Start-Server; $localFails = 0
      for ($i = 0; $i -lt 90 -and -not (Test-Local); $i++) { Start-Sleep 1 }
      Log "server running (pid $($server.Id))"
    } elseif (-not (Test-Local)) {
      $localFails++
      if ($localFails -ge 4) { Log "server not answering, restarting"; & taskkill.exe /T /F /PID $server.Id 2>&1 | Out-Null; $server = $null; continue }
    } else { $localFails = 0 }

    if (-not $tunnel -or $tunnel.HasExited) {
      if ($tunnel) { Log "tunnel exited, restarting" }
      $token = New-Token
      Set-Content -NoNewline -Encoding ASCII -Path $TokenFile -Value $token
      $tunnel = Start-Tunnel
      $url = Find-TunnelUrl
      if (-not $url) { Log "tunnel gave no address, retrying"; & taskkill.exe /T /F /PID $tunnel.Id 2>&1 | Out-Null; $tunnel = $null; Start-Sleep 10; continue }
      for ($i = 0; $i -lt 30 -and -not (Test-Public $url); $i++) { Start-Sleep 2 }
      Log "tunnel up: $url"
      $lastReg = [datetime]::MinValue; $publicFails = 0
    }

    if ($url -and ((Get-Date) - $lastReg).TotalMinutes -ge 10) {
      try { Register $url; $lastReg = Get-Date; Log "registered with relay" }
      catch { Log "register failed: $($_.Exception.Message)"; $lastReg = (Get-Date).AddMinutes(-9) }
    }

    if (((Get-Date) - $lastPublic).TotalMinutes -ge 5 -and $url) {
      $lastPublic = Get-Date
      if (Test-Public $url) { $publicFails = 0 } else {
        $publicFails++
        if ($publicFails -ge 3) { Log "tunnel unreachable, restarting it"; & taskkill.exe /T /F /PID $tunnel.Id 2>&1 | Out-Null; $tunnel = $null }
      }
    }
    Start-Sleep 15
  }
} finally {
  Stop-All
  Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $Data "stop.request")
  Log "supervisor stopped"
}
