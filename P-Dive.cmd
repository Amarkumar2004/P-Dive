@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" goto home
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" "%~1"
exit /b %errorlevel%
:home
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" doctor
if errorlevel 1 goto done
echo.
echo [1] Ask Gemini   [2] Test Gemini   [3] Local vision   [4] Plan (dry run)   [5] Assistant   [6] Exit
echo Options 1 and 2 send text to Google and may use paid quota. They read GEMINI_API_KEY or the saved Gemini key.
choice /c 123456 /n /m "Select: "
if errorlevel 6 exit /b 0
if errorlevel 5 goto app
if errorlevel 4 goto plan
if errorlevel 3 goto vision
if errorlevel 2 goto ping
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" ask
goto done
:vision
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" vision
exit /b %errorlevel%
:app
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" app
goto done
:plan
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" plan
goto done
:ping
powershell.exe -NoProfile -File "%~dp0tools\start-pdive.ps1" ping
:done
pause
