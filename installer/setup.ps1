# Clip Farmer fast setup for Windows (started by setup.bat). Needs no Python and no admin rights.
# 1) get uv (a small, fast installer) into .cf\   2) let uv make a private Python 3.12 in .venv\   3) run setup_fast.py
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'      # the default progress bar makes downloads many times slower
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch {}
$app = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $app
$cf = Join-Path $app '.cf'
New-Item -ItemType Directory -Force -Path $cf | Out-Null
$t0 = Get-Date
function Say($m) { Write-Host $m }
Say '=== Clip Farmer setup (fast) ==='

$uv = Join-Path $cf 'uv.exe'
if (-not (Test-Path $uv)) {
    Say '[prep] Getting the fast installer (uv, about 20 MB)...'
    $url = 'https://github.com/astral-sh/uv/releases/latest/download/uv-x86_64-pc-windows-msvc.zip'
    $zip = Join-Path $cf 'uv.zip'
    try {
        & curl.exe -L --fail --retry 3 --silent --show-error -o $zip $url
        if ($LASTEXITCODE -ne 0) { throw 'download failed' }
        $want = ((& curl.exe -L --fail --silent ($url + '.sha256')) -join ' ').Trim().Split(' ')[0].ToLower()
        $got = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower()
        if ($want -ne $got) { throw 'checksum mismatch' }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        $tmp = Join-Path $cf 'uv_tmp'
        if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, $tmp)
        Move-Item -Force (Join-Path $tmp 'uv.exe') $uv
        Remove-Item -Recurse -Force $tmp, $zip
    } catch {
        Say ('      could not get uv (' + $_.Exception.Message + '); using plain Python instead if it is installed.')
        Remove-Item -Force -ErrorAction SilentlyContinue $zip
    }
}

$venv = Join-Path $app '.venv'
$py = Join-Path $venv 'Scripts\python.exe'
$pyOk = $false
if (Test-Path $py) { & $py -c 'import sys' 2>$null; $pyOk = ($LASTEXITCODE -eq 0) }
if (-not $pyOk) {
    Say '[prep] Setting up a private Python 3.12 inside this folder (nothing is installed system-wide)...'
    $env:UV_HTTP_TIMEOUT = '120'
    if (Test-Path $uv) {
        & $uv venv --seed --python 3.12 --allow-existing $venv
    } else {
        $LASTEXITCODE = 1
    }
    if ($LASTEXITCODE -ne 0) {
        foreach ($c in @('py -3.12', 'py -3', 'python')) {
            $parts = $c.Split(' ')
            try {
                & $parts[0] @($parts[1..9] | Where-Object { $_ }) -m venv $venv 2>$null
                if ($LASTEXITCODE -eq 0 -and (Test-Path $py)) { break }
            } catch {}
        }
    }
    if (-not (Test-Path $py)) {
        Say ''
        Say '[!] Could not set up Python automatically. Check your internet connection and run setup.bat again.'
        Say '    Or install Python 3.12 from https://www.python.org/downloads/ (tick "Add python.exe to PATH") and run setup.bat again.'
        exit 1
    }
}
$env:CF_UV = $uv
& $py (Join-Path $app 'setup_fast.py') @args
exit $LASTEXITCODE
