# Auditoría JZ-028 — Harness BRÚJULA para agentes locales

**Fecha:** 2026-11-13  
**Ticket:** JZ-028  
**Estado:** COMPLETO / VERIFICADO  
**Gobernanza:** CRAIA v1.0 / AGENTS.md v1.0 (Reglas 1–16)  

---

## 1. Alcance y Contexto de la Operación

El ticket **JZ-028** implementó el protocolo y harness **BRÚJULA** (Búsqueda local, Razonamiento con evidencia, Uso gobernado, Justificación, Validación, Localidad y Auditoría) para dotar a agentes locales (Codex, Antigravity/agy, Claude) de un mecanismo estandarizado de consulta y operación con procedencia estricta, anti-path-traversal y sin dependencia de memoria conversacional.

### Límites estrictos respetados:
- **Mínimo privilegio:** Por defecto, los agentes operan exclusivamente en modo de solo lectura.
- **Separación de capacidades:** Se desacopló la consulta (`search_local_brain`, `ask_local_brain`, `get_entity`, `get_evidence`), el registro de feedback (`record_feedback`) y la mutación atómica de archivos (`ingest_change`).
- **Seguridad y Anti-Traversal:** Se implementó `validate_path_security`, bloqueando accesos con `..`, caracteres nulos y rutas fuera de las raíces explícitamente autorizadas (`00_MACETA`, `%USERPROFILE%\JardinZen` y el workspace del repositorio).
- **Tratamiento de inyecciones:** La skill `BRÚJULA` instruye el tratamiento de archivos como **datos inertes**, prohibiendo la ejecución de comandos contenidos en textos del usuario.
- **Trazabilidad duradera:** Creación de la tabla `agent_mutations` en `%LOCALAPPDATA%\JardinZen\brain.sqlite3` para registrar ticket, agente, cliente, modelo, hashes pre/post, evidencia y estado.

---

## 2. Auditoría Previa de Estado y Bases de Datos

Antes de cualquier modificación de código o esquemas, se realizó un snapshot coherente e íntegro:
1. **Backups SQLite de seguridad:**
   - `C:\Users\alons\AppData\Local\JardinZen\backups\index-JZ028-pre-20261113-185245.sqlite3` (Integridad: `ok`, SHA-256: `ef7af59ac4e228f6313d2d941c4174a1475c99d53a4b89a9925e75f991fd310d`).
   - `C:\Users\alons\AppData\Local\JardinZen\backups\propuestas-JZ028-pre-20261113-185250.sqlite3` (Integridad: `ok`, SHA-256: `00b78ca1053134561a8e02f4674c04187c2f68af91f92e62a5b6dec28f145314`).
2. **Verificación de bases existentes:**
   - `brain.sqlite3`: `quick_check` y `integrity_check` pasaron en `ok`.
   - `inventario.sqlite3`: `quick_check` en `ok`.

---

## 3. Implementación del Protocolo y Componentes

### 3.1 Contrato y Servidor MCP (`mcp_server.py`)
- Versión de servidor actualizada a `2.0.0` bajo especificación JSON-RPC 2.0 / MCP 2024-11-05.
- Soporte robusto de transporte stdio con framing binario `Content-Length: ...\r\n\r\n` (manejando correctamente los saltos de línea `\r\n` en Windows) y fallback para framing por línea.
- **Herramientas expuestas (6 herramientas):**
  1. `search_local_brain`: Búsqueda híbrida RRF con citas y scores explicables.
  2. `ask_local_brain`: Síntesis local asistida por Ollama con citas documentales.
  3. `get_entity`: Inspección de entidades `doc:` y `tree:` en el World Model con aristas `contained_in`.
  4. `get_evidence`: Recuperación de evidencia y texto primario (descomprimiendo `raw_gzip` o chunks) con límite seguro de caracteres (`max_chars`, máx 100,000) y validación de seguridad.
  5. `record_feedback`: Registro directo de feedback en `decision_history` (`index.sqlite3`) para aprendizaje gobernado.
  6. `ingest_change`: Mutación gobernada y trasplante de maceta con transacciones seguras de `jardinero`, cálculo de SHA-256 pre/post y registro en `agent_mutations`.

### 3.2 Esquema SQLite Durable (`brain.sqlite3`)
- Creada tabla `agent_mutations`:
  - Columnas: `id`, `ticket`, `agent_id`, `client_name`, `model`, `operation`, `target_path`, `before_sha256`, `after_sha256`, `evidence`, `status`, `recorded_at`, `details`.
  - Índices sobre `ticket` y `target_path`.

### 3.3 Skill y Configuración en Clientes
- Creada skill [skills/brujula-local-agent/SKILL.md](file:///E:/alons/Downloads/JardinZen_Digital/skills/brujula-local-agent/SKILL.md).
- **Codex configurado y probado:**
  - Registrado `jardinzen_brujula` en `C:\Users\alons\.codex\config.toml`.
  - Desplegada la skill en `C:\Users\alons\.codex\skills\brujula-local-agent\SKILL.md`.
- **Antigravity configurado:**
  - Registrado `jardinzen_brujula` en `C:\Users\alons\.gemini\config\mcp_config.json`.
  - Desplegada la skill en `C:\Users\alons\.gemini\config\skills\brujula-local-agent\SKILL.md`.

---

## 4. Evidencia de Pruebas y Verificación

### 4.1 Batería Aislada de Pruebas Unitarias (`tests/test_jz028_brujula.py`)
Cinco pruebas ejecutadas sobre entorno sintético y subproceso real:
1. `test_mcp_initialize_and_tools_list`: Handshake JSON-RPC, versión 2024-11-05 y catálogo de 6 herramientas -> **PASS**.
2. `test_path_traversal_rejection`: Rechazo estricto de intentos de traversal (`..`), caracteres nulos y rutas fuera de lista blanca -> **PASS**.
3. `test_record_feedback_durable_flow`: Inserción duradera en `decision_history` sin mutar archivos -> **PASS**.
4. `test_ingest_change_anti_traversal_and_safe_write`: Bloqueo de escritura fuera de ruta, bloqueo de sobreescritura de SQLite y escritura segura auditada en `agent_mutations` con SHA-256 -> **PASS**.
5. `test_mcp_framing_and_unicode_subprocess`: Ejecución real del subproceso `mcp_server.py` por stdio con framing `Content-Length`, Unicode (`🌱 Jardín Zen`) y parsing limpio -> **PASS**.

Resultado: **5/5 PASS (0.35s)**.

### 4.2 Suite Completa del Sistema
- Ejecutada con `python -m unittest discover tests`.
- Total: **24 pruebas ejecutadas, 0 errores, 0 fallos** (`OK`).

---

## 5. Hashes SHA-256 de Artefactos Modificados

| Artefacto | SHA-256 |
|---|---|
| `mcp_server.py` | `e77f20ea89e80570ed7f2f3af74ad94c8d66cd01c67b2713a6eddf9ab8e6c6bd` |
| `skills/brujula-local-agent/SKILL.md` | `810362bc33e446ce6fa57cfc9e49072e492cf16dcd2cff2aa502df2817b48a41` |
| `tests/test_jz028_brujula.py` | `8854a008a59842337a994334e997b63c8c64a8c3b042977b9315a69bab85ca66` |
| `tickets/active/JZ-028-harness-brujula-agentes.md` | `a12a23ea063cb7bc69296c448fd697408c57a9d9441a3872cca59b3fbf41571e` |
| `BACKLOG.md` | `cbc824ec3ae0ae623ec8a65b7ff092029d8580187a136cc28328e06b754dcb16` |

---

## 6. Handoff

- **Ticket cerrado:** JZ-028.
- **Siguiente ticket en cola:** **JZ-029 — Visor al inicio y alias funcional** (confirmar/activar tarea y resolución real del dominio en Windows; separar alias configurado, tarea registrada, proceso activo y health).
- **Restricción:** No se ha iniciado JZ-029 en este chat.
