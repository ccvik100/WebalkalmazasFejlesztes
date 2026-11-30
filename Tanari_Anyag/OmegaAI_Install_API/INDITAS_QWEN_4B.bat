@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8:backslashreplace"
set "PYTHONUNBUFFERED=1"
echo.
echo =============================================================
echo    GDE Meeting Notes - OmegaAI / Qwen3 4B
echo =============================================================
echo API: http://127.0.0.1:8768/docs
echo A modell csak az inditott folyamatra vonatkozik.
echo.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\Start.ps1" -Profile "4b"
set "ERR=%ERRORLEVEL%"
echo.
if not "%ERR%"=="0" echo [HIBA] Inditas/folyamat leallt. Kod: %ERR%
if "%ERR%"=="0" echo [INFO] OmegaAI bezarva.
pause
exit /b %ERR%
