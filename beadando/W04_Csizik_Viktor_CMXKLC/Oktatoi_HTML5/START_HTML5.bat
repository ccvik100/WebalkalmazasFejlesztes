@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================================
echo  MeetingNotes HTML5 - ONALLO webkiszolgalo: localhost:5500
echo  MeetingNotesAPI kulon fut: localhost:5200
echo ============================================================
echo Nyisd meg: http://localhost:5500
echo A mikrofon localhoston mukodik; eles hasznalathoz HTTPS kell.
echo Az ablakot hagyd nyitva. Leallitas: Ctrl+C
echo.
if exist "C:\OmegaAI\.venv\Scripts\python.exe" (
  "C:\OmegaAI\.venv\Scripts\python.exe" -m http.server 5500 --bind 127.0.0.1
  goto :end
)
where py >nul 2>nul
if not errorlevel 1 (
  py -3 -m http.server 5500 --bind 127.0.0.1
  goto :end
)
where python >nul 2>nul
if not errorlevel 1 (
  python -m http.server 5500 --bind 127.0.0.1
  goto :end
)
echo [HIBA] Python nem talalhato. A statikus HTML5 weblaphoz barmely HTTP szerver megfelel.
:end
pause
