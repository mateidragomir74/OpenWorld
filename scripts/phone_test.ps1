# Phone test: real phones, mobile data, a public address. Starts the tunnel and the server, then prints the report when you stop it.
#   powershell -File scripts\phone_test.ps1        (press Ctrl+C when the phones are done)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$port = 8765
$cf = Join-Path $root 'tools\cloudflared.exe'
$py = Join-Path $root '.venv\Scripts\python.exe'
$logDir = Join-Path $root 'data\phone_test'

if (-not (Test-Path $cf)) {
    Write-Host "tools\cloudflared.exe is missing."
    Write-Host "Download cloudflared-windows-amd64.exe from https://github.com/cloudflare/cloudflared/releases/latest"
    Write-Host "and save it as $cf , then run this script again."
    exit 1
}
if (-not (Test-Path $py)) { Write-Host "Python environment missing: $py"; exit 1 }
if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) {
    Write-Host "Port $port is already in use. Stop whatever is using it and run this again."
    exit 1
}
New-Item -ItemType Directory -Force $logDir | Out-Null

function New-Token([int]$bytes) {
    $b = New-Object byte[] $bytes
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b)
    return ([System.BitConverter]::ToString($b) -replace '-', '').ToLower()
}
# fixed here so the links can be printed without parsing the server output (the server reads these two variables)
$env:ORG_TOKEN = New-Token 12
$env:JOIN_TOKEN = New-Token 9

$tunnel = $null; $server = $null
function Stop-Tree($p) {
    if ($p -and -not $p.HasExited) { & taskkill.exe /PID $p.Id /T /F 2>&1 | Out-Null }   # by the PID we hold, with its children
}

try {
    # 1. the tunnel
    $cfOut = Join-Path $logDir 'cloudflared.out.log'; $cfErr = Join-Path $logDir 'cloudflared.err.log'
    Remove-Item $cfOut, $cfErr -ErrorAction SilentlyContinue
    $tunnel = Start-Process -FilePath $cf -ArgumentList @('tunnel', '--no-autoupdate', '--url', "http://127.0.0.1:$port") `
        -RedirectStandardOutput $cfOut -RedirectStandardError $cfErr -WindowStyle Hidden -PassThru
    Write-Host "Waiting for the public address..."
    $url = $null
    for ($i = 0; $i -lt 90 -and -not $url; $i++) {
        Start-Sleep -Seconds 1
        if ($tunnel.HasExited) { throw "cloudflared stopped. See $cfErr" }
        foreach ($f in @($cfOut, $cfErr)) {
            if (Test-Path $f) {
                $m = [regex]::Match((Get-Content -Raw $f -ErrorAction SilentlyContinue), 'https://[a-z0-9-]+\.trycloudflare\.com')
                if ($m.Success) { $url = $m.Value; break }
            }
        }
    }
    if (-not $url) { throw "No trycloudflare.com address after 90 seconds. See $cfErr" }

    # 2. the server (speed 3: a quest stays open for 5 minutes)
    $srvOut = Join-Path $logDir 'server.out.log'; $srvErr = Join-Path $logDir 'server.err.log'
    $server = Start-Process -FilePath $py -WorkingDirectory $root -WindowStyle Hidden -PassThru `
        -ArgumentList @('-m', 'app.server', '--port', "$port", '--speed', '3', '--llm', '--site', 'default', '--phone-test', '--public-url', $url) `
        -RedirectStandardOutput $srvOut -RedirectStandardError $srvErr
    $up = $false
    for ($i = 0; $i -lt 60 -and -not $up; $i++) {
        Start-Sleep -Seconds 1
        if ($server.HasExited) { throw "The server stopped. See $srvErr" }
        try { $null = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:$port/api/fan/config?j=$($env:JOIN_TOKEN)"; $up = $true } catch { }
    }
    if (-not $up) { throw "The server did not start in 60 seconds. See $srvErr" }

    Write-Host ""
    Write-Host "Organizer (open on this laptop):  http://127.0.0.1:$port/?k=$($env:ORG_TOKEN)"
    Write-Host "Fan link (this is what the QR code holds):  $url/fan?j=$($env:JOIN_TOKEN)"
    Write-Host ""
    Write-Host "  1. Turn Wi-Fi off on each phone (mobile data). Scan the QR code on the organizer screen with 5 phones, at least one iPhone and one Android."
    Write-Host "  2. On the organizer screen approve the quests. Each phone: accept the film quest."
    Write-Host "  3. Open `"Sound check`" from Demo controls and play a track loud. Each phone films 15 seconds of it and uploads."
    Write-Host "  4. While waiting, lock each phone's screen for 10 seconds and unlock it."
    Write-Host "  5. When `"Your edit is ready`" appears, play it on each phone."
    Write-Host "     Then each phone accepts a second film quest and repeats step 3 with a different track (the track check needs 10 clips)."
    Write-Host "  6. Press Ctrl+C here to stop and see the report."
    Write-Host ""
    while ($true) {
        Start-Sleep -Seconds 1
        if ($server.HasExited) { Write-Host "The server stopped."; break }
        if ($tunnel.HasExited) { Write-Host "The tunnel stopped."; break }
    }
}
catch {
    Write-Host "Error: $($_.Exception.Message)"
}
finally {
    Write-Host ""
    Write-Host "Stopping the server and the tunnel..."
    Stop-Tree $server
    Stop-Tree $tunnel
    Write-Host ""
    & $py (Join-Path $root 'scripts\phone_report.py')
    exit $LASTEXITCODE
}
