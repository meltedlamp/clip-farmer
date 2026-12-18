# Creates .env with a random relay secret (only if it doesn't exist). Prints only the SHA-256 of the secret,
# which is what the website relay stores. The secret itself never leaves this PC.
param([string]$RelayUrl = "https://p4-preview.clipfarmer-epx.pages.dev/api/clipserver")
$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envFile)) {
  $b = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
  $secret = ([Convert]::ToBase64String($b)).TrimEnd('=').Replace('+', '-').Replace('/', '_')
  $lines = @("# Clip Farmer server settings. Keep this file private.", "CF_RELAY_URL=$RelayUrl", "CF_RELAY_SECRET=$secret", "CF_DAILY_JOBS_PER_IP=5", "# Optional free LLM keys: GROQ_API_KEY=, GEMINI_API_KEY=, CEREBRAS_API_KEY=, OPENROUTER_API_KEY=")
  $lines | Set-Content -Encoding ASCII $envFile
}
$line = (Get-Content $envFile | Where-Object { $_ -like "CF_RELAY_SECRET=*" } | Select-Object -First 1)
$s = $line.Substring("CF_RELAY_SECRET=".Length).Trim()
$h = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($s))
"SHA256=" + (($h | ForEach-Object { $_.ToString("x2") }) -join "")
