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
    Write-Host "Ilk kurulum yapiliyor, bir iki dakika surebilir..."
    $created = $false
    foreach ($candidate in @(@('py', '-3'), @('python'))) {
        if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
        $extra = @($candidate | Select-Object -Skip 1) + @('-m', 'venv', '.venv')
        & $candidate[0] @extra
        if ($LASTEXITCODE -eq 0 -and (Test-Path $py)) { $created = $true; break }
    }
    if (-not $created) {
        Write-Host "Python bulunamadi. https://www.python.org/downloads/ adresinden kurup yeniden deneyin."
        exit 1
    }
}
# Gereksinimler degistiyse kurar; ayni ise hemen gecer.
$stamp = Join-Path $PSScriptRoot ".venv\lpa-kurulum.txt"
$wanted = (Get-FileHash (Join-Path $PSScriptRoot "requirements.txt")).Hash
if (-not (Test-Path $stamp) -or (Get-Content $stamp -Raw).Trim() -ne $wanted) {
    & $py -m pip install --disable-pip-version-check -q -r (Join-Path $PSScriptRoot "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Gerekli parcalar indirilemedi. Internet baglantinizi kontrol edin."
        exit 1
    }
    Set-Content -Path $stamp -Value $wanted -Encoding ascii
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
