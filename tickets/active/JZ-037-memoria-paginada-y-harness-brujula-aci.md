# JZ-037 — Migración del Harness a BRÚJULA: Memoria Paginada, Handoff de 5 Líneas y Primitivas ACI en MCP (`v3.0`)

**Prioridad:** P0 · **Tipo:** Kernel AI OS / Memoria Paginada (MemGPT) / Interfaz Agente-Computadora (ACI) · **Estado:** completed · **Regla BRÚJULA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md`)

Las mediciones empíricas de tus sesiones de ingeniería (`Material-IA-CRAIA`, láminas H0–H7) demostraron que el **97% de los tokens gastados por los agentes fue relectura de contexto viejo, archivos de más de 1,000 líneas y logs largos**, consumiendo el 64% de la cuota en 26 minutos cuando se usaron múltiples chats sin estructura, frente a 4 equipos validados en 72 minutos cuando se usó un flujo disciplinado.

Este ticket consolida y migra todas esas reglas y plantillas operativas dentro de **tu propio harness unificado: BRÚJULA** (`mcp_server.py` v3.0 + `skills/brujula-local-agent/SKILL.md` + `brain.sqlite3` + `visor.html`), implementando los principios de **Memoria Virtual Paginada (MemGPT/Letta)**, **Agent-Computer Interface (SWE-agent ACI)** y **Progressive Skill Loading (`rsc-harness`)**.

---

## 2. Diagnóstico: Resultado Observado Hoy vs. Resultado Deseado y Esperado

| Dimensión | Qué veo hoy (Resultado actual / Limitación) | Resultado Esperado (Métrica verificable) | Resultado Deseado (Valor en el AI OS BRÚJULA) |
|---|---|---|---|
| **1. Plantillas y Reglas Operativas (`Material-IA-CRAIA`)** | Las plantillas (`ficha-ticket.md`, `pedidos.md`, `resumen-5-lineas.md`, matriz de modelos H3 y cortacircuitos H4/H5) viven como archivos sueltos en `00_MACETA\Temp\Material-IA-CRAIA`, desconectados del repositorio y de `mcp_server.py`. | Las plantillas se integran, adaptan y versionan bajo la identidad **BRÚJULA** en `docs/plantillas_brujula/` (`ficha-ticket.md`, `carriles-pedidos.md`, `resumen-5-lineas.md`, `guia-operativa-brujula.md`) y se enlazan en `skills/brujula-local-agent/SKILL.md`. | Un estándar único **BRÚJULA** para todos tus proyectos (`JardinZen`, `KinetiX`, `LaBot`): *1 Ticket = 1 Chat*, corte a los 15 min o 60% de contexto, y ruteo óptimo de modelos. |
| **2. Memoria Entre Sesiones y Handoff (`brain.sqlite3`)** | Al cerrar un chat, el resumen de 5 líneas solo queda en texto libre o en el chat viejo. No existe una tabla estructurada en SQLite para consultar o inyectar automáticamente el último estado e indicadores de eficiencia del ticket. | Nueva tabla durable `brujula_handoffs` en `brain.sqlite3` que almacena los 5 campos obligatorios (`objetivo`, `punto`, `visto`, `causa`, `siguiente`) + métricas (`quota_open_pct`, `quota_close_pct`, `hardware_trips`, `load_minutes`, `commit_sha`, `ticket`, `project`). | Memoria paginada nivel L1/L2 (estilo *MemGPT*): cualquier nuevo chat de agente arranca leyendo $< 500\text{ bytes}$ (`get_ticket_handoff`) en $< 10\text{ ms}$, con 0% de amnesia y 0% de relectura de chats pasados. |
| **3. Lectura de Código y Logs por Agentes (`mcp_server.py`)** | `mcp_server.py` (v2.0.0) solo tiene `get_evidence` documental; cuando un agente investiga código o logs, suele abrir archivos completos de $>1,000$ líneas o volcar salidas de pruebas enteras al chat. | 3 nuevas primitivas ACI en `mcp_server.py` (v3.0.0):<br>1. `open_code_window(path, symbol_or_line, context_lines=35)`: devuelve solo la función/símbolo o tramo numerado ($\le 80$ líneas).<br>2. `save_ticket_handoff` / `get_ticket_handoff`: valida y persiste el resumen de 5 líneas en `brujula_handoffs`.<br>3. `inspect_scratch_log(log_path, tail_lines=5)`: guarda/inspecciona logs en `scratch/` devolviendo máximo 5 líneas más líneas `ERROR/FAIL` al contexto del agente. | Reducción de $>85\%$ en el consumo de tokens por turno al impedir estructuralmente que entren archivos gigantes o logs crudos a la ventana del LLM. |
| **4. Visibilidad en el Dashboard (`visor.py` / `visor.html`)** | El panel BRÚJULA del visor muestra `agent_mutations` y `decision_history`, pero no muestra los handoffs de 5 líneas ni las métricas de cuota/tiempo por ticket. | Endpoint `/api/brujula/handoffs` y sección visual en el panel BRÚJULA de `visor.html` mostrando el historial de resúmenes de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`) y métricas operativas. | Trazabilidad ejecutiva en una sola pantalla de todo lo que han hecho tus agentes en cada ticket. |

---

## 3. Diseño Técnico Basado en Evidencia (MemGPT + SWE-agent ACI + BRÚJULA)

1. **Esquema SQLite `brujula_handoffs` en `brain.sqlite3`:**
   ```sql
   CREATE TABLE IF NOT EXISTS brujula_handoffs (
       id INTEGER PRIMARY KEY AUTOINCREMENT,
       ticket TEXT NOT NULL,
       project TEXT NOT NULL DEFAULT 'JardinZen_Digital',
       objetivo TEXT NOT NULL,
       punto TEXT NOT NULL,
       visto TEXT NOT NULL,
       causa TEXT NOT NULL,
       siguiente TEXT NOT NULL,
       quota_open_pct REAL,
       quota_close_pct REAL,
       hardware_trips INTEGER DEFAULT 0,
       load_minutes REAL,
       commit_sha TEXT,
       agent_id TEXT,
       model TEXT,
       created_at TEXT NOT NULL
   );
   CREATE INDEX IF NOT EXISTS idx_brujula_handoffs_ticket ON brujula_handoffs(ticket, id DESC);
   ```
2. **Validación Estricta del Resumen de 5 Líneas:**
   - `save_ticket_handoff` rechaza cualquier payload que omita alguno de los 5 campos (`objetivo`, `punto`, `visto`, `causa`, `siguiente`), que contenga placeholders vacíos (`"pendiente"`, `"TODO"`) o cuyas líneas excedan 280 caracteres por campo, forzando concisión quirúrgica.
3. **Ventana ACI `open_code_window`:**
   - Acepta `path` (dentro de raíces autorizadas de proyectos confirmados en `inventario.sqlite3` o `JardinZen_Digital`), `query_or_symbol` (nombre de `def`/`class`/función C++ o número de línea) y devuelve el bloque exacto con números de línea `L120: ...` sin cargar jamás el archivo completo en el prompt.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Solo lectura fuera del workspace para `open_code_window`:** Puede leer tramos de código de árboles Git confirmados en `inventario.sqlite3` (`C:\work\kinetix-repo`, `LaBot-Venue-System`, `JardinZen_Digital`), aplicando el filtro de secretos y archivos sensibles de `brain.py` (`SENSITIVE_NAMES`, `SENSITIVE_EXTS`, `SECRET_RE`) y validación anti-traversal.
- **No mover ni borrar `E:\alons\Desktop\00_MACETA\Temp\Material-IA-CRAIA`:** Los archivos originales en la maceta permanecen intactos; las plantillas evolucionadas bajo el nombre **BRÚJULA** se crean limpias en `docs/plantillas_brujula/`.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Plantillas y Protocolo BRÚJULA Unificados):** Creación de `docs/plantillas_brujula/` con `ficha-ticket.md`, `carriles-pedidos.md` (Diagnóstico 10m Read-Only, Ejecutor 30m, 2ª Opinión 5m), `resumen-5-lineas.md` y `guia-operativa-brujula.md`, más actualización de `skills/brujula-local-agent/SKILL.md` (tanto en el repo como sincronizada en `C:\Users\alons\.gemini\config\skills\brujula-local-agent\SKILL.md`).
- [x] **CA-2 (Primitivas ACI en `mcp_server.py` v3.0.0):** Herramientas `open_code_window`, `save_ticket_handoff`, `get_ticket_handoff` e `inspect_scratch_log` operativas sobre JSON-RPC 2.0 `stdio`, con protección anti-traversal y redacción de secretos.
- [x] **CA-3 (Visualización de Handoffs en Visor):** `visor.py` (`/api/brujula/history` y `/api/brujula/handoffs`) y `visor.html` renderizan las tarjetas de Handoff de 5 líneas sin romper la validación `node --check` de los scripts inline.
- [x] **CA-4 (Pruebas Automatizadas):** `tests/test_jz037_brujula_memory_aci.py` verifica en bases temporales aisladas el ciclo completo de handoff de 5 líneas, el rechazo de resúmenes mal formados, la extracción acotada de funciones con `open_code_window` y el truncado de logs en `inspect_scratch_log`.
- [x] **CA-5 (Gobernanza BRÚJULA):** Mover ticket a `tickets/active/`, actualizar documentos rectores, generar `audits/JZ-037-AUDITORIA.md` y `audits/JZ-037-SHA256.txt`, y pasar `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un chat nuevo)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-037` definido en `tickets/queued/JZ-037-memoria-paginada-y-harness-brujula-aci.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md` y `tickets/queued/JZ-037-memoria-paginada-y-harness-brujula-aci.md`. Revisa las plantillas fuente en `E:\alons\Desktop\00_MACETA\Temp\Material-IA-CRAIA\` (`00-como-usar.md`, `ficha-ticket.md`, `pedidos.md`, `resumen-5-lineas.md`, `AGENTS-kinetix.md`) e inspecciona `mcp_server.py`, `visor.py`, `visor.html` y `skills/brujula-local-agent/SKILL.md`.
2. [R] Razonamiento con evidencia:
   - Diseña la migración de las prácticas empíricas de CRAIA (1 ticket = 1 chat, ficha de 5 piezas, 3 carriles de pedidos con ruteo de modelos, regla de corte de 15 min / 60% de contexto, logs a `scratch/`, resumen de 5 líneas) hacia el estándar unificado **BRÚJULA**.
3. [U/J] Implementación del Kernel de Memoria Paginada y ACI:
   - Crea en `docs/plantillas_brujula/` las plantillas canónicas adaptadas al arnés BRÚJULA (`ficha-ticket.md`, `carriles-pedidos.md`, `resumen-5-lineas.md`, `guia-operativa-brujula.md`).
   - En `brain.py` y `mcp_server.py`: añade la tabla `brujula_handoffs` e implementa las herramientas MCP `open_code_window`, `save_ticket_handoff`, `get_ticket_handoff` e `inspect_scratch_log` (actualizando `SERVER_VERSION = "3.0.0"`).
   - En `visor.py` y `visor.html`: expone y renderiza los handoffs de 5 líneas dentro del panel BRÚJULA.
   - Actualiza `skills/brujula-local-agent/SKILL.md` con las nuevas herramientas ACI, la jerarquía de memoria paginada y los 3 carriles de trabajo.
4. [V/L] Validación y pruebas aisladas:
   - Crea y ejecuta `tests/test_jz037_brujula_memory_aci.py` (usando bases temporales aisladas sin contaminar `brain.sqlite3` con fixtures).
   - Valida el JavaScript inline de `visor.html` y ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre BRÚJULA:
   - Registra el propio cierre de `JZ-037` en `brujula_handoffs` usando la nueva herramienta.
   - Mueve el ticket a `tickets/active/JZ-037-memoria-paginada-y-harness-brujula-aci.md`, actualiza `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md` y `TASKS.md`.
   - Genera `audits/JZ-037-AUDITORIA.md` y `audits/JZ-037-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, crea el commit local y entrega el resumen de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`). Prohibido hacer push o iniciar otro ticket.
```
