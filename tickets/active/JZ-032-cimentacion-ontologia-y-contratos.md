# JZ-032 — Cimentación P0: Unificación Ontológica de Árboles Reales, Contratos MCP BRÚJULA e Invariantes Inter-Base

**Prioridad:** P0 · **Tipo:** Cimentación arquitectónica / contratos / invariantes · **Estado:** completed · **Regla CRAIA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md`)

El objetivo del sistema es que cada elemento pueda vincularse con evidencia comprobable a un **Árbol (proyecto Git confirmado), Rama (módulo) o Arbusto (colección candidata)** del equipo, y que tanto el organizador de macetas (`jardinero.py`) como los agentes locales bajo el protocolo **BRÚJULA** (`mcp_server.py`) operen sobre una única verdad ontológica con contratos verificados.

Hoy la cimentación sufre **fractura de estado entre 4 silos SQLite** (`inventario.sqlite3`, `brain.sqlite3`, `index.sqlite3`, `propuestas.sqlite3`) y **roturas de contrato por funciones inexistentes**, lo que impide reconocer los árboles reales del usuario durante la clasificación y rompe las mutaciones gobernadas de agentes.

---

## 2. Diagnóstico: Qué Veo Hoy (Estado Actual) vs. Qué Quiero Ver (Resultado Esperado)

| Dimensión | Qué veo hoy (Resultado actual / Falencia) | Qué quiero ver (Resultado esperado / Criterio de éxito) |
|---|---|---|
| **1. Visibilidad de Árboles Reales en Clasificación (`jardinero.py`)** | `get_contextual_proposal()` (`jardinero.py:328`) ejecuta `SELECT DISTINCT domain, project FROM docs` solo sobre `index.sqlite3` (que únicamente contiene los 22 archivos ya movidos de macetas). Ignora por completo las tablas `projects` (13 árboles Git), `project_modules` (61 ramas) y `project_candidates` (36 arbustos) en `inventario.sqlite3`. Si entra un archivo de un repositorio Git real sin movimientos previos en `index.sqlite3`, `has_tree_match` es `False` y la calibración **penaliza su confianza a $\le 0.80$** (`jardinero.py:410-412`), enviándolo erróneamente a `REVIEW`. | `get_contextual_proposal()` consulta de forma unificada y en solo lectura (`mode=ro`) el catálogo ontológico de `inventario.sqlite3` (`projects`, `project_modules`, `project_candidates`) además de `index.sqlite3`. Los 13 árboles Git y 61 módulos reales actúan como evidencia primaria para resolver proyecto y calibrar confianza sin penalización artificial. |
| **2. Contrato MCP `ingest_change` (`transplant_maceta`)** | `handle_ingest_change()` en `mcp_server.py:580-583` invoca `jardinero.load_runtime()`, `jardinero.load_config()` y `jardinero.approve_decision()`. **Ninguna de esas 3 funciones existe en `jardinero.py`**. Cualquier intento de un agente de ejecutar `transplant_maceta` falla con `AttributeError`. | Contrato formalizado y verificado entre `mcp_server.py` y `jardinero.py`: funciones canónicas expuestas o delegación limpia a `update_decision_action(..., action='approve')`, respetando validación anti-traversal, backup previo, SHA-256 pre/post y auditoría en `agent_mutations` y `decision_history`. |
| **3. Contrato MCP `get_entity` y Tabla `project_entities`** | `handle_get_entity()` (`mcp_server.py:310-344`) solo busca rutas en `brain.documents` y `brain.edges`. No consulta `inventario.projects` ni `project_modules`, y la tabla `project_entities` creada en `brain.py:108` está permanentemente vacía (0 filas). Un agente que consulta `get_entity` por un árbol o ruta de repositorio no recibe sus metadatos, ramas ni módulos. | `get_entity` resuelve entidades `tree:`, `module:`, `shrub:` y `doc:` tanto por ID canónico como por ruta física, integrando `inventario.projects`/`project_modules` y sincronizando `project_entities` en `brain.sqlite3`. |
| **4. Integridad Post-Trasplante y Aprobación Manual (`approve`)** | En `update_decision_action(..., action='approve')` (`jardinero.py:1287-1290`), se pasa `embed_ready=False` y `embed_model='none'` hardcodeados, y se ignora `proposed_name`/`destination` personalizados. Además, al mover un archivo a `%USERPROFILE%\JardinZen`, ni `inventario.sqlite3` ni `brain.sqlite3` se enteran del nuevo archivo ni de que salió de `00_MACETA`. | Al aprobar o migrar un elemento: (a) se respeta el nombre/destino aprobado dentro de `garden_root`; (b) se indexan sus embeddings si Ollama está activo; (c) se actualiza incrementalmente su registro en `inventario.sqlite3` y `brain.sqlite3` manteniendo coherencia inter-base. |
| **5. Invariantes de Contrato en el Harness (`brujula_hygiene.py`)** | `brujula_hygiene.py` verifica sintaxis Python (`compile`), pero **no verifica contratos de interfaz inter-módulo** (llamadas a funciones inexistentes entre `mcp_server`, `visor`, `jardinero`, `brain`, `inventario`, `proyectos`). | `brujula_hygiene.py` y una suite de pruebas de contrato (`tests/test_jz032_contracts.py`) validan determinísticamente que todos los puntos de entrada entre módulos, firmas públicas y esquemas SQLite requeridos existan y cumplan las invariantes. |

---

## 3. Investigación y Diseño Requerido antes de Codificar

1. **Mapa de Contratos e Interfaces:** Auditar con AST (`ast` de Python) todas las llamadas cruzadas entre `visor.py`, `visor_daemon.py`, `mcp_server.py`, `jardinero.py`, `brain.py`, `proyectos.py`, `inventario.py` y `propuestas.py`.
2. **Puente Ontológico sin Bloqueos WAL:** Diseñar un lector canónico ligero (sin duplicar los 3.4M de `items`) que exponga árboles confirmados (`projects`), módulos (`project_modules`) y arbustos (`project_candidates`) desde `inventario.sqlite3` hacia `jardinero.py` y `mcp_server.py`, y que sincronice `project_entities` en `brain.sqlite3` cuando `proyectos.py` o `brain.sync_markdown()` se ejecuten.
3. **Sincronización Post-Mutación Atómica:** Definir el hook interno post-`migrate()` y post-`undo()` en `jardinero.py` para que cada trasplante completado (o revertido) actualice de forma idempotente la fila correspondiente en `inventario.sqlite3` (`items`) y `brain.sqlite3` (`documents`), sin requerir un barrido global.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Cero mutación fuera de alcance:** No mover ni borrar archivos reales de las macetas durante el desarrollo del ticket; todas las pruebas de `transplant_maceta`, `approve` y `undo` deben correr sobre directorios temporales aislados (`tempfile.mkdtemp()`), jamás ensuciando `index.sqlite3` o `brain.sqlite3` de producción con fixtures.
- **Privacidad absoluta:** Ninguna consulta ni prueba enviará rutas o contenidos reales fuera de `127.0.0.1`.
- **Determinismo en hooks:** Las validaciones añadidas a `brujula_hygiene.py` seguirán siendo 100% deterministas (AST/inspección estática), sin invocar LLMs.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Puente Ontológico en Clasificador):** `get_contextual_proposal()` en `jardinero.py` incluye en `context_evidence['confirmed_trees']` los árboles Git y módulos de `inventario.sqlite3` (`projects` / `project_modules`) junto con los de `index.sqlite3`, y `has_tree_match` reconoce coincidencias contra árboles Git reales sin penalizar artificialmente la confianza a $\le 0.80$.
- [x] **CA-2 (Reparación de Contrato MCP `transplant_maceta`):** `mcp_server.handle_ingest_change` con `operation="transplant_maceta"` ejecuta el flujo transaccional real de `jardinero.py` (backup verificado, SHA-256 pre/post, movimiento dentro de `garden_root`, registro en `moves`, `decision_history` y `agent_mutations`), probado de punta a punta en un entorno temporal aislado.
- [x] **CA-3 (Resolución Ontológica Completa en `get_entity`):** `mcp_server.handle_get_entity` resuelve entidades `tree:`, `module:`, `shrub:` y `doc:` por ID o por ruta, devolviendo sus metadatos estructurales de `inventario.sqlite3` (`projects`, `project_modules`, `project_candidates`) y sus aristas `contained_in` de `brain.sqlite3`, además de poblar `project_entities`.
- [x] **CA-4 (Coherencia en `approve` Manual e Indexación Incremental):** `update_decision_action(..., action='approve')` respeta el destino/nombre corregido (validado con `child_of(..., garden_root)`), genera embeddings cuando el modelo local está disponible y sincroniza el cambio de ruta en `inventario.sqlite3` y `brain.sqlite3` de forma idempotente.
- [x] **CA-5 (Invariante Estática de Contratos en `brujula_hygiene.py`):** Se incorpora en `brujula_hygiene.py` una verificación AST determinista de llamadas inter-módulo (detectando cualquier invocación `modulo.funcion()` inexistente entre módulos del repositorio) y la suite `tests/test_jz032_contracts.py` pasa al 100%.
- [x] **CA-6 (Documentación y Gobernanza CRAIA):** Actualización sincronizada de `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `TASKS.md`, `audits/JZ-032-AUDITORIA.md`, `audits/JZ-032-SHA256.txt`, `python brujula_hygiene.py --check` en `OK` (0 errores) y commit local con reporte CRAIA de 5 líneas.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un nuevo chat)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-032` definido en `tickets/JZ-032-cimentacion-ontologia-y-contratos.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md` y `tickets/JZ-032-cimentacion-ontologia-y-contratos.md`. Inspecciona `jardinero.py` (líneas 298-438 y 1196-1344), `mcp_server.py` (líneas 298-352 y 545-610), `proyectos.py`, `brain.py` y `brujula_hygiene.py`.
2. [R] Razonamiento con evidencia:
   - Traza con AST todas las llamadas cruzadas entre los módulos Python del repositorio y confirma las roturas de contrato (`jardinero.load_runtime`, `jardinero.load_config`, `jardinero.approve_decision` en `mcp_server.py`).
   - Verifica cómo `get_contextual_proposal` en `jardinero.py` ignora `inventario.sqlite3` (`projects` y `project_modules`) y cómo `handle_get_entity` en `mcp_server.py` ignora los árboles y módulos si no se buscan desde `edges`.
3. [U/J] Diseño atómico y gobernado:
   - Antes de tocar datos reales, crea un snapshot de respaldo de `index.sqlite3` y `propuestas.sqlite3` en `%LOCALAPPDATA%\JardinZen\backups\`.
   - Conecta `get_contextual_proposal` en `jardinero.py` con el catálogo de `inventario.sqlite3` (`projects`, `project_modules`, `project_candidates`) en modo de solo lectura.
   - Repara `mcp_server.py` (`handle_ingest_change` para `transplant_maceta` y `handle_get_entity` para `tree:`, `module:`, `shrub:`, `doc:`) y puebla `project_entities` en `brain.sqlite3` desde `brain.sync_markdown()` / `proyectos.py`.
   - Corrige `update_decision_action(..., action='approve')` en `jardinero.py` para respetar el destino canónico aprobado, activar embeddings si el modelo está disponible y sincronizar incrementalmente la ruta movida en `inventario.sqlite3` y `brain.sqlite3`.
   - Añade en `brujula_hygiene.py` una regla determinista basada en AST que detecte cualquier llamada a un atributo/función inexistente entre módulos del repositorio.
4. [V/L] Validación y pruebas aisladas:
   - Crea `tests/test_jz032_contracts.py` usando exclusivamente directorios y bases SQLite temporales (`tempfile.mkdtemp()`) para probar: (a) clasificación contextual con árboles Git de `inventario.sqlite3`; (b) `transplant_maceta` vía MCP de punta a punta con verificación SHA-256 y `undo`; (c) resolución de `get_entity` para árboles, módulos y documentos; (d) detector AST de contratos rotos en `brujula_hygiene.py`.
   - Ejecuta `python brujula_hygiene.py --check` y todas las suites de tests relevantes.
5. [A] Auditoría y cierre CRAIA:
   - Mueve el ticket a `tickets/active/JZ-032-cimentacion-ontologia-y-contratos.md`, actualiza `WORLD_MODEL.md`, `BACKLOG.md`, `ROADMAP.md`, `STATE.md` y `TASKS.md`.
   - Genera `audits/JZ-032-AUDITORIA.md` y `audits/JZ-032-SHA256.txt`, sincroniza el índice del repo (`python brujula_hygiene.py --sync-repo-index`), crea el commit local de cierre y entrega el informe CRAIA de 5 líneas. Prohibido hacer push sin autorización o ejecutar el siguiente ticket.
```
