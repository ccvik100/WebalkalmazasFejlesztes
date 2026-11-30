@echo off
REM GDE_Meeting_Notes: teljes .NET 10 API publikalasa (nincs weboldal a projektben).
REM A celmappa: publish\MeetingNotesAPI, ezt masold fel a Rackforest IIS-re.
REM A private JSON kulcsok szandekosan nem kerulnek a publish konyvtarba.
setlocal
cd /d "%~dp0"
echo [1/2] .NET 10 ellenorzes
where dotnet >nul 2>nul
if errorlevel 1 (
  echo [HIBA] Hianyzik a dotnet SDK. Telepitsd a .NET 10 SDK-t.
  pause
  exit /b 1
)
echo [2/2] Release publikacio
REM NEM torli a szerveren levo korabbi private/ kulcsokat es SQLite-adatokat es a regi MS SQL mentest.
dotnet publish "MeetingNotesAPI.csproj" -c Release -o "%~dp0publish\MeetingNotesAPI" --nologo
if errorlevel 1 (
  echo [HIBA] A dotnet publish nem sikerult; a szerverre NE masold fel.
  pause
  exit /b 1
)
echo [OK] A leforditott API itt: %~dp0publish\MeetingNotesAPI
echo [FONTOS] A Rackforest E:\Projects\MeetingNotesAPI\private mappat TARTSD MEG.
echo [FONTOS] IIS Application Pool ujrainditas, utana /api/health/live.
pause
exit /b 0
