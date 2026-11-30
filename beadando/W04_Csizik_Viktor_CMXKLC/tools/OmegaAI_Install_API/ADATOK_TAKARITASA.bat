@echo off
setlocal EnableExtensions
chcp 65001 >nul 2>&1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\CleanupData.ps1"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [HIBA] Takaritas sikertelen vagy megszakitva. Hibakod: %RC%
pause
exit /b %RC%
