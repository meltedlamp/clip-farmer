$Root = $PSScriptRoot; $d = Join-Path $Root "data"
foreach ($f in "supervisor", "server", "tunnel") {
  $p = Get-Content (Join-Path $d "$f.pid") -ErrorAction SilentlyContinue
  $alive = $false; if ($p) { $alive = [bool](Get-Process -Id $p -ErrorAction SilentlyContinue) }
  if ($alive) { $f + ": running (pid " + $p + ")" } else { $f + ": stopped" }
}
if (Test-Path (Join-Path $d "stopped")) { "(stopped with stop.bat - run start.bat to start again)" }
try { "local health: " + (Invoke-WebRequest -UseBasicParsing http://127.0.0.1:7860/health -TimeoutSec 5).Content } catch { "local server not answering" }
"--- last log lines ---"
Get-Content (Join-Path $Root "logs\supervisor.log") -Tail 8 -ErrorAction SilentlyContinue
