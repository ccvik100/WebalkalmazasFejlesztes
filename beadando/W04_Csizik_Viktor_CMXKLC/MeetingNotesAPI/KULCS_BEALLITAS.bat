@echo off
setlocal EnableExtensions DisableDelayedExpansion
chcp 65001 >nul 2>&1
set "SCRIPT=%~dp0scripts\KeySetup.ps1"
if not exist "%SCRIPT%" (
  echo [HIBA] Hianyzik: scripts\KeySetup.ps1
  echo Ellenorizd, hogy a scripts mappat is bemasoltad.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%SCRIPT%"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo [HIBA] Kulcs-beallitas sikertelen, kod: %RC%
pause
exit /b %RC%
