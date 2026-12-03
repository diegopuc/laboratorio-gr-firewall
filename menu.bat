@echo off
setlocal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0menu.ps1" %*
endlocal
