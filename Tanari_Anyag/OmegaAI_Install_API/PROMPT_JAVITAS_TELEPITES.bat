@echo off
setlocal
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0PROMPT_JAVITAS_TELEPITES.ps1" %*
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [HIBA] Prompt javitas telepitese sikertelen. Kod: %RC%
pause
exit /b %RC%
