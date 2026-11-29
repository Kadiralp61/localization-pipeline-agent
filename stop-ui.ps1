$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$pidFile = Join-Path $PSScriptRoot "work\ui\server.pid"
if (-not (Test-Path $pidFile)) {
    Write-Host "Calisan LPA sunucu kaydi yok."
    exit 0
}

$target = [int]((Get-Content $pidFile -Raw).Trim())
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$target" -ErrorAction SilentlyContinue
if (-not $proc) {
    Remove-Item $pidFile -Force
    Write-Host "Sunucu zaten kapali."
    exit 0
}
if ($proc.CommandLine -notlike '*lpa.ui.server:app*') {
    Write-Error "PID $target LPA sunucusu degil; durdurulmadi."
    exit 1
}

Stop-Process -Id $target -Force
Remove-Item $pidFile -Force
Write-Host "LPA sunucusu durduruldu (PID $target)."
