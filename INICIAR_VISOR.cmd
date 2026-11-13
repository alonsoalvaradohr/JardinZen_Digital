@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0INICIAR_VISOR.ps1"
exit /b %ERRORLEVEL%
