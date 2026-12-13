@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -File "scripts\build-gecko.ps1"
if errorlevel 1 (
  echo Build failed.
  pause
  exit /b 1
)
echo Gecko browser built: dist\Minefox\Minefox.exe
