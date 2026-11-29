param([switch]$NoBrowser)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$url = "http://127.0.0.1:8765"
$workDir = Join-Path $PSScriptRoot "work\ui"
New-Item -ItemType Directory -Force -Path $workDir | Out-Null
$pidFile = Join-Path $workDir "server.pid"
$outLog = Join-Path $workDir "server.out.log"
$errLog = Join-Path $workDir "server.err.log"

function Test-LpaServer {
    try {
        $response = Invoke-WebRequest -Uri "$url/api/config" -UseBasicParsing -TimeoutSec 2
        return ($response.StatusCode -eq 200)
    } catch {
        return $false
    }
}

if (Test-LpaServer) {
    Write-Host "LPA paneli zaten calisiyor: $url"
    if (-not $NoBrowser) { Start-Process $url }
    exit 0
}

$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    $py = "C:\Users\LENOVO\AppData\Local\Temp\opencode\lpa-tools\Scripts\python.exe"
}
if (-not (Test-Path $py)) {
    Write-Error "Python ortami bulunamadi. Once: python -m venv .venv ; .venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 1
}

$arguments = @('-m', 'uvicorn', 'lpa.ui.server:app', '--host', '127.0.0.1', '--port', '8765')
$proc = Start-Process -FilePath $py -ArgumentList $arguments -WorkingDirectory $PSScriptRoot `
    -WindowStyle Hidden -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
$proc.Id | Set-Content -Path $pidFile -Encoding ascii

$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    if (Test-LpaServer) { $ready = $true; break }
}
if (-not $ready) {
    Write-Error "Sunucu baslamadi. Log: $errLog"
    if (Test-Path $pidFile) { Remove-Item $pidFile -Force }
    exit 1
}

Write-Host "Panel: $url"
Write-Host "Sunucu PID: $($proc.Id) - ayri gizli surec; bu pencereyi kapatabilirsiniz."
Write-Host "Durdurmak icin: .\stop-ui.ps1  (veya stop-ui.bat)"
Write-Host "Log: $errLog"
if (-not $NoBrowser) { Start-Process $url }
