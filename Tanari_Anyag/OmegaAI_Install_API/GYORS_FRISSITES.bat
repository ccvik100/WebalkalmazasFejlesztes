@echo off
setlocal
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\QuickUpgrade.ps1"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [HIBA] Frissites sikertelen. Kod: %RC%
pause
exit /b %RC%
