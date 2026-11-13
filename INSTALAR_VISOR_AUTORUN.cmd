@echo off
setlocal
echo Instalando tarea de auto-arranque del Visor JardinZen al iniciar sesion...
python "%~dp0visor_daemon.py" install
if errorlevel 1 (
    echo.
    echo Error al instalar la tarea programada.
) else (
    echo.
    echo Tarea programada JardinZen_Visor instalada correctamente.
)
pause
