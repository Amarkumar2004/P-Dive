@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" vision
if errorlevel 1 pause
