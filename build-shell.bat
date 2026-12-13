@echo off
setlocal
cd /d "%~dp0"
rem Legacy prototype only. The native browser is built by build.bat.
cargo build --locked --release -p browser-ui
exit /b %errorlevel%
