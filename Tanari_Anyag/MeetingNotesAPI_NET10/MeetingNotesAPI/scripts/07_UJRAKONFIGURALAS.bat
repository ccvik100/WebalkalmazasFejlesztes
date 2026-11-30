@echo off
setlocal
echo Egykulcsos ujrabeallitas: csak a fokolcsot kezeljuk.
call "%~dp0..\KULCS_BEALLITAS.bat"
exit /b %errorlevel%
