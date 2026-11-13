@echo off
setlocal
echo Desinstalando tarea de auto-arranque del Visor JardinZen...
python "%~dp0visor_daemon.py" uninstall
if errorlevel 1 (
    echo.
    echo Error al desinstalar la tarea programada.
) else (
    echo.
    echo Tarea programada JardinZen_Visor desinstalada correctamente.
)
pause
