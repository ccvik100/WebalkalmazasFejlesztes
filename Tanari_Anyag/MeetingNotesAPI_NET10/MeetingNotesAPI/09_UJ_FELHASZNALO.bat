@echo off
setlocal
cd /d "%~dp0"
echo [GDE MeetingNotes] Uj felhasznalo letrehozasa - SQLite
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\09_UJ_FELHASZNALO.ps1"
set "RET=%ERRORLEVEL%"
if not "%RET%"=="0" echo [HIBA] A felhasznalo nem jott letre. Hibakod: %RET%
if "%RET%"=="0" echo [OK] Felhasznalo letrehozva. A HTML5 oldalon bejelentkezhet.
pause
exit /b %RET%
