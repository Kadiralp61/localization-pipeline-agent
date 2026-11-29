Set-Location $PSScriptRoot

$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    $py = "C:\Users\LENOVO\AppData\Local\Temp\opencode\lpa-tools\Scripts\python.exe"
}
if (-not (Test-Path $py)) {
    Write-Error "Python environment not found. Run: python -m venv .venv; then .venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 1
}

$arguments = @('-m', 'uvicorn', 'lpa.ui.server:app', '--host', '127.0.0.1', '--port', '8765')
$proc = Start-Process -FilePath $py -ArgumentList $arguments -PassThru -NoNewWindow
Start-Sleep -Seconds 3
Start-Process "http://127.0.0.1:8765"

Write-Host "Panel opened at http://127.0.0.1:8765"
Write-Host "Server PID: $($proc.Id). Stop with: Stop-Process -Id $($proc.Id)"
