@echo off
setlocal
cd /d "%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-ui.ps1"
set "RC=%ERRORLEVEL%"

if "%RC%"=="0" (
  echo.
  echo Sunucu arka planda calisiyor. Bu pencereyi kapatabilirsiniz.
  timeout /t 4 >nul
) else (
  echo.
  echo Panel baslatilamadi. Yukaridaki hatayi kontrol edin.
  pause
)
