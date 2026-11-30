@echo off
setlocal
chcp 65001 >nul
set "MODE=%~1"
if not defined MODE set "MODE=CHECK"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\Install.ps1" -Mode "%MODE%"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [HIBA] Telepites/ellenorzes: %RC%
pause
exit /b %RC%
