# Auditoría JZ-025 — Arranque automático del visor y dominio local

**Fecha:** 2026-11-13  
**Ticket:** JZ-025 (P1)  
**Alcance:** Diseñar e implementar el arranque automático del visor web (`visor.py`) desacoplado de la tarea de organización de macetas (`JardinZen_Jardinero`), configurando una tarea programada de Windows al iniciar sesión (`AtLogOn`), de una sola instancia, con health checks, registro de logs segregado y evaluación de alias de dominio local seguro bajo RFC 2606 (`jardin-zen.test`) sobre loopback `127.0.0.1:8765`.

## 1. Desacoplamiento y Gobernanza de Procesos

1. **Separación estricta de tareas:**
   - `JardinZen_Jardinero` (organizador de macetas): Tarea programada existente, recurrente cada 60 minutos, ejecuta `EJECUTAR.cmd` para procesar y trasplantar archivos desde `00_MACETA` físicas con verificación SHA-256. Esta tarea **no fue modificada ni en frecuencia ni en política**.
   - `JardinZen_Visor` (daemon web local): Nueva tarea programada independiente registrada con desencadenador al iniciar sesión (`AtLogOn`), bajo la cuenta del usuario actual, con ejecución en segundo plano (`WindowStyle Hidden`), prioridad de una sola instancia (`MultipleInstances = IgnoreNew`). No abre ventanas de navegador ni ejecuta trasplantes.
2. **Garantía de instancia única:**
   - La reserva de puerto `8765` en `127.0.0.1` actúa como semáforo físico a nivel de socket.
   - `visor_daemon.py` y `INICIAR_VISOR.ps1` inspeccionan procesos existentes y verifican el endpoint `/api/health` antes de intentar nuevos lanzamientos, evitando procesos huérfanos o duplicados.
3. **Registro de logs segregado:**
   - Salida del visor: `%LOCALAPPDATA%\JardinZen\logs\visor.stdout.log` y `visor.stderr.log`.
   - Ciclo de vida y auditoría del daemon: `%LOCALAPPDATA%\JardinZen\logs\daemon.log`.

## 2. Dominio Local y Resolución de Nombres (RFC 2606 / RFC 6761 / RFC 6762)

1. **Evaluación de TLDs:**
   - `.local` (RFC 6762): Descartado formalmente por estar reservado exclusivamente para mDNS, lo que provoca retardos y fallos en resolutores de Windows estándar sin servicios multicast deliberados.
   - `.localhost` (RFC 6761): Comprobado en pruebas directas. `localhost` resuelve de forma nativa e inmediata a `127.0.0.1` y `::1`. Sin embargo, subdominios como `jardin-zen.localhost` no son resueltos de forma transparente por el resolver nativo de Windows (WinDNS) sin entradas explícitas.
   - `.test` (RFC 2606): Seleccionado como TLD reservado para pruebas y desarrollo. Se define el alias amigable `jardin-zen.test`.
2. **Configuración y rollback:**
   - Se implementó `configurar_dominio.ps1` con parámetros `-Install`, `-Uninstall` y `-Check`.
   - Permite vincular `127.0.0.1    jardin-zen.test` en `C:\Windows\System32\drivers\etc\hosts` con backup automático (`hosts.bak_jardinzen`), limpieza de caché DNS (`ipconfig /flushdns`) y rollback limpio e idempotente.
   - El visor escucha exclusivamente en loopback `127.0.0.1:8765`, sin apertura en LAN ni acceso externo.

## 3. Cambios Implementados

1. **Gestor de ciclo de vida (`visor_daemon.py`):**
   - Subcomandos `status`, `start`, `stop`, `install`, `uninstall`.
   - Registro de estado detallado en JSON: PIDs activos, estado de la tarea programada, endpoint de salud y bandera `single_instance`.
2. **Lanzadores desacoplados de Windows:**
   - `INICIAR_VISOR.ps1` y `INICIAR_VISOR.cmd`: Lanzador en segundo plano que redirige logs y verifica `/api/health`.
   - `INSTALAR_VISOR_AUTORUN.cmd`: Script para registrar la tarea de inicio de sesión.
   - `DESINSTALAR_VISOR_AUTORUN.cmd`: Script para remover la tarea de inicio de sesión.
3. **Mejoras al Visor Web (`visor.py` y `visor.html`):**
   - Actualización del build a `JZ-025-daemon-v1`.
   - Inclusión de metadatos del daemon en `/api/health` (`pid`, `single_instance`, `domain_alias`).
   - Monitoreo dual en la tira de estado del ecosistema en `visor.html`, mostrando el estado independiente de `JardinZen_Jardinero` y de `JardinZen_Visor`.
   - `ABRIR_JARDIN.ps1` actualizado para respetar y abrir `http://jardin-zen.test:8765` si el alias está configurado en hosts, o fallback automático a `http://127.0.0.1:8765`.
4. **Documentación de arquitectura:**
   - Creado `docs/DAEMON_Y_DOMINIO_LOCAL.md` con manual de instalación, seguridad, endpoints y procedimiento exacto de rollback.

## 4. Pruebas y Validación

1. **Suite de pruebas de integración (`tests/test_daemon.py`):**
   - Validación de la estructura y metadatos de salud en `/api/health`.
   - Validación de reporte de estado y propiedad `single_instance`.
   - Verificación de no interferencia con la tarea programada `JardinZen_Jardinero`.
   - Verificación del script de diagnóstico de dominio `configurar_dominio.ps1 -Check`.
   - Registro y verificación de la tarea programada `JardinZen_Visor`.
2. **Resultados de ejecución:**
   - `python -m unittest tests/test_governance.py tests/test_search.py tests/test_daemon.py`: **14 pruebas pasando exitosamente en 23.4s**.
   - Endpoint de salud respondiendo en `http://127.0.0.1:8765/api/health` y `http://localhost:8765/api/health`.
   - Proceso verificado de una sola instancia con PID estable.

## 5. Cumplimiento de Límites AGENTS.md

- 100% loopback offline (`127.0.0.1`), sin exposición a LAN ni telemetría remota.
- No se modificó la política de exclusión ni los directorios de macetas.
- No se inició el ticket 5; detención al cerrar JZ-025.
