@echo off
setlocal
cd /d "%~dp0"

set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=C:\Users\LENOVO\AppData\Local\Temp\opencode\lpa-tools\Scripts\python.exe"
if not exist "%PY%" (
  echo Python environment not found.
  echo Create it with: python -m venv .venv
  echo Then install: .venv\Scripts\python.exe -m pip install -r requirements.txt
  pause
  exit /b 1
)

echo Starting LPA local panel at http://127.0.0.1:8765
start "" /B "%PY%" -m uvicorn lpa.ui.server:app --host 127.0.0.1 --port 8765
timeout /t 3 >nul
start "" http://127.0.0.1:8765
echo Panel opened in your browser. Close the uvicorn process to stop the server.
pause
