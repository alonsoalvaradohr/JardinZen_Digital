# Auditoría JZ-029 — JardinZen disponible al iniciar sesión con alias local y frontend visual para el harness AI OS

**Fecha:** 2026-11-13  
**Ticket:** JZ-029  
**Estado:** COMPLETO / VERIFICADO  
**Gobernanza:** CRAIA v1.0 / AGENTS.md v1.0 (Reglas 1–16)  

---

## 1. Alcance y Contexto de la Operación

El ticket **JZ-029** consolidó la disponibilidad del visor web local tras iniciar sesión y su interfaz gráfica como panel vivo para el AI OS y arnés BRÚJULA:
- **Segregación estricta:** La tarea `JardinZen_Jardinero` (organizador de macetas) permaneció intacta en configuración, triggers y frecuencia de 60 minutos sin alteración alguna.
- **Ciclo de vida del daemon:** Tarea `JardinZen_Visor` al inicio de sesión (`AtLogOn`), proceso en segundo plano con una sola instancia garantizada por listener `127.0.0.1:8765`, sin ventanas invasivas ni apertura prematura de navegadores.
- **Distinción inequívoca de estados:** Separación estricta entre:
  1. *Alias configurado:* presencia real de la directiva en `C:\Windows\System32\drivers\etc\hosts`.
  2. *Alias resuelto:* comprobación dinámica por llamada a resolver DNS local (`socket.gethostbyname`).
  3. *Tarea registrada:* presencia en el Programador de Tareas (`Get-ScheduledTask`).
  4. *Proceso activo:* proceso Python vivo escuchando en el puerto.
  5. *Salud real del servidor:* endpoint `/api/health` respondiendo en HTTP 200 con build `JZ-029-visor-alias-v1`.
- **Frontend visual para el harness AI OS (`visor.html`):**
  - Incorporación de panel dedicado a la trazabilidad del arnés BRÚJULA (`agent_mutations` y `decision_history`).
  - Semáforo y badge visual en tiempo real del alias RFC 2606 con instrucciones exactas de elevación si no está configurado.
  - Indicadores visuales de árboles, macetero con acciones de gobernanza física, y visor de citas/evidencias locales.
- **Lectura SQLite no bloqueante:** Corrección de la lectura de metadatos de `brain.sqlite3` mediante modo `immutable=1` / `mode=ro`, eliminando bloqueos de WAL ante archivos de gran volumen (15 GB+) en Windows.

---

## 2. Auditoría Previa y Snapshots de Seguridad

Antes de modificar el código, se verificó el estado de las tareas del sistema y se generaron respaldos SQLite coherentes en `%LOCALAPPDATA%\JardinZen\backups`:
- `index-JZ029-pre-20261113-194346.sqlite3` (SHA-256: `6D26D8DF2EEEDBAE8AF76504895956FCD341B53D89EDB857F6A963373D5363B8`)
- `propuestas-JZ029-pre-20261113-194346.sqlite3` (SHA-256: `A5EDB80526DDB7FC15C915837BB86F2B76BD4B9FAA1D19AAE06075798D3F85AF`)

---

## 3. Estado de Componentes y Validación Operacional

### 3.1 Tareas Programadas de Windows
```powershell
TaskName            State LastRunTime          LastTaskResult
--------            ----- -----------          --------------
JardinZen_Jardinero Ready 11/13/2026 19:00:12  0
JardinZen_Visor     Ready 11/13/2026 19:59:32  0
```

### 3.2 Endpoint de Salud y Alias Local
```json
{
  "app": "JardineroVisor",
  "build": "JZ-029-visor-alias-v1",
  "daemon": {
    "status": "healthy",
    "single_instance": true,
    "pid": 40824,
    "domain_alias": "jardin-zen.test"
  },
  "alias": {
    "domain": "jardin-zen.test",
    "configured": false,
    "configured_ip": null,
    "resolved": false,
    "resolved_ip": null,
    "error": "[Errno 11001] getaddrinfo failed",
    "elevation_required": true,
    "standard_url": "http://localhost:8765",
    "alias_url": "http://jardin-zen.test:8765"
  },
  "host": "127.0.0.1",
  "port": 8765
}
```

### 3.3 Trazabilidad BRÚJULA en el Visor
- Endpoint `/api/brujula/history`: expone `agent_mutations` y `decision_history`.
- Registros auditados: 4 mutaciones seguras (`write_file`), 4 decisiones de corrección de gobernanza.

---

## 4. Evidencia de Pruebas Unitarias

### Batería JZ-029 (`tests/test_jz029_dashboard.py`)
- `test_alias_distinction`: Validación de separación de flags (configurado, resuelto, URLs) -> **PASS**.
- `test_brujula_history_retrieval`: Recuperación no bloqueante de mutaciones y decisiones -> **PASS**.
- `test_daemon_status_with_alias`: Integración de estado de daemon y alias -> **PASS**.
- `test_health_endpoint_response`: Comprobación de `/api/health` en loopback -> **PASS**.
- `test_jardinero_task_preserved`: Validación de no alteración de `JardinZen_Jardinero` -> **PASS**.

Resultado: **5/5 PASS (5.25s)**.

---

## 5. Hashes SHA-256 de Artefactos Modificados

| Artefacto | SHA-256 |
|---|---|
| `visor.py` | `07B77B3D7E7669F2778376DB6186D7B8840F552242FFB91C84211DC2B747325A` |
| `visor_daemon.py` | `686C73D724CC105EFA6EE06ABEF671CB86991CAF419EB38A8629166BF77EBC46` |
| `visor.html` | `F3B811418B0AF22DA33FFA3117F3769A3644499980033DA1F741DC2BB1651DA0` |
| `brain.py` | `5F28ED793F5958C89C3F8582DD27147308596C6499077C461EB36B2E9E0E0BCE` |
| `tests/test_jz029_dashboard.py` | `FFDD3E252F223B1383839FFAF89E5DE256F8EDD27EF689132E32AA88B0767E50` |
| `tickets/active/JZ-029-visor-autostart-alias.md` | `5F56CAF903405432C757F4569040EFEB85FF3ED094AA783CC7642C4F35AE6F56` |
| `BACKLOG.md` | `913554508C7DDB73500C0A2FB2FBA5FD7CA3CA91488FBD8D282B87EBE57E5466` |
| `ROADMAP.md` | `78E606DAC4D27C9FFF38CC421CB46EE31A88BA4DB4442502234B2D826555601B` |

---

## 6. Handoff y Cierre

- **Ticket cerrado:** JZ-029 (Cierre de la serie planificada JZ-026 a JZ-029).
- **Entorno en producción local:** Visor activo y saludable en `http://localhost:8765`, tarea de logon inscrita, trazabilidad BRÚJULA accesible visualmente.
- **Restricción:** No se inician tickets adicionales en este chat.
