@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0CheckSingleKey.ps1"
set "RET=%ERRORLEVEL%"
echo.
if not "%RET%"=="0" echo [HIBA] A diagnosztika elterest talalt, reszletek fent.
if "%RET%"=="0" echo [OK] A fo kulcs es az alap API kapcsolat rendben.
pause
exit /b %RET%
