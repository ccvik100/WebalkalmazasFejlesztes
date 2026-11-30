@echo off
setlocal
cd /d "%~dp0"
echo [GDE MeetingNotes] SQLite felhasznaloi belepes ellenorzese
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\10_LOGIN_TESZT.ps1"
set "RET=%ERRORLEVEL%"
if not "%RET%"=="0" echo [HIBA] Bejelentkezes ellenorzese sikertelen.
if "%RET%"=="0" echo [OK] API login es session ellenorzes sikeres.
pause
exit /b %RET%
