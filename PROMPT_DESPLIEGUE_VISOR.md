# Guía rápida: desplegar y abrir el visor Jardín

## Arranque normal

1. El visor necesita que ya existan `%LOCALAPPDATA%\JardinZen\runtime.json` y `index.sqlite3`. No ejecutes `INICIAR.cmd` solo para abrir el visor: la instalación también puede lanzar un lote que mueve archivos.
2. Abre `ABRIR_JARDIN.cmd` desde `E:\alons\Downloads\JardinZen_Digital`.
3. El lanzador inicia el visor en segundo plano y abre `http://127.0.0.1:8765` en el navegador.
4. Déjalo abierto mientras quieras consultar el jardín. Se actualiza automáticamente cada 15 segundos.
5. Para cerrarlo, ejecuta `DETENER_JARDIN.cmd`.

El visor lee `runtime.json`, `STATE.json`, las dos carpetas `00_MACETA`, `index.sqlite3` y `brain.sqlite3` (en modo SQLite de solo lectura / `immutable=1`). Desde **Primer mapa del disco** permite iniciar, pausar, reanudar o detener el inventario de metadatos; sus datos y checkpoints van a `%LOCALAPPDATA%\JardinZen\inventario.sqlite3`, separado del índice principal. Con el mapa completo, **Descubrir árboles** procesa los marcadores locales y presenta árboles, parcelas y módulos. El panel expone también la búsqueda híbrida sobre `brain.sqlite3`, la matriz de cobertura, la bandeja de gobernanza del macetero y el historial BRÚJULA. El visor no arranca lotes automáticos de organización por sí solo ni cambia la tarea `JardinZen_Jardinero`. Solo escucha en `127.0.0.1` (esta computadora); no está publicado para la red local ni Internet.

La dirección universal sin permisos de administrador es `http://127.0.0.1:8765` (o `http://localhost:8765`). Opcionalmente, `configurar_dominio.ps1 -Install` configura con elevación UAC el alias reservado `http://jardin-zen.test:8765` (RFC 2606) en `hosts` con rollback completo (`-Uninstall`); nunca se usa `.local` (reservado a mDNS).

## Diagnóstico

- Si falta el índice o `runtime.json`, el visor no puede representar el jardín instalado. Inspecciona el despliegue antes de ejecutar `INICIAR.cmd`, porque puede iniciar el clasificador y mover elementos de las macetas.
- Si el puerto 8765 está ocupado, cierra el proceso que lo usa o cambia `JARDINERO_VIEWER_PORT` antes de arrancar el script.
- Si Ollama aparece sin conexión, el visor sigue mostrando el índice, cobertura léxica y movimientos existentes; la clasificación local y los embeddings requieren que Ollama esté activo.
- Si la aplicación falla, ejecuta `python visor.py` o `python visor_daemon.py status` en una terminal para inspeccionar el estado.

## Prompt de despliegue/arranque para retomar el trabajo con un asistente

> Despliega y verifica el visor local de Jardinero en `E:\alons\Downloads\JardinZen_Digital`. Lee `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md` y esta guía; abre `ABRIR_JARDIN.cmd` o verifica `http://127.0.0.1:8765/api/health`. No ejecutes `INICIAR.cmd` ni `EJECUTAR.cmd` solo para abrir el visor. `index.sqlite3`, `inventario.sqlite3` y `brain.sqlite3` se consultan desde el visor sin exponer datos fuera de loopback. Comprueba estado y cobertura desde `/api/inventory/status`, `/api/brain/status`, `/api/brain/coverage` y `/api/overview`. No arranques lotes destructivos, no muevas archivos fuera de gobernanza y no modifiques la tarea programada `JardinZen_Jardinero`.
