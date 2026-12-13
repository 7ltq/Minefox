@echo off
setlocal
cd /d "%~dp0"
powershell -NoProfile -File "scripts\build-gecko.ps1"
if errorlevel 1 goto fail
"dist\Minefox\Minefox.exe"
exit /b %errorlevel%
:fail
echo Build failed. Review the compiler output above.
pause
exit /b 1
