# JZ-039 — Cierre Definitivo de `JZ-017`: Unificación de `propuestas.py` con la Cascada Multi-Señal de 5 Niveles y Consenso por Carpeta

**Prioridad:** P0 · **Tipo:** Cierre arquitectónico JZ-017 / Tubería clasificadora / Gobernanza · **Estado:** completed (2026-11-15) · **Regla BRÚJULA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md` / `JZ-017`)

Aunque `JZ-035` enriqueció la extracción estructural y el consenso de carpetas dentro de `jardinero.py` (`index.sqlite3`), en `BACKLOG.md` (líneas 29–31) el ticket fundacional **[JZ-017 — Tubería clasificadora contextual](file:///E:/alons/Downloads/JardinZen_Digital/tickets/JZ-017-tuberia-clasificacion-contextual.md) sigue abierto como P0 pendiente**.

Al inspeccionar [propuestas.py](file:///E:/alons/Downloads/JardinZen_Digital/propuestas.py#L117-L185) (líneas 117–185), se comprueba por qué: `propuestas.py` todavía ejecuta únicamente `_match(name, projects)` (intersección ingenua de palabras sueltas del nombre del archivo contra nombres de proyectos) e inserta literalmente `"note": "No se leyó contenido ni se calculó hash."` en `propuestas.sqlite3`. No usa el contenido extraído, ni calcula `SHA-256`, ni consulta el grafo simbólico (`JZ-038`), ni la búsqueda híbrida acelerada (`JZ-036`), ni el historial de decisiones humanas (`decision_history`), ni construye consenso por carpeta.

Este ticket **unifica definitivamente `propuestas.py` con las 5 estaciones y la cascada de 5 señales de `JZ-017`**, permitiendo cerrar `JZ-017` con el 100% de sus 8 criterios de aceptación verificados.

---

## 2. Diagnóstico: Resultado Observado Hoy vs. Resultado Deseado y Esperado

| Dimensión | Qué veo hoy en `propuestas.py` (Brecha JZ-017) | Resultado Esperado (Métrica verificable) | Resultado Deseado (Valor en el AI OS BRÚJULA) |
|---|---|---|---|
| **1. Señales de Clasificación (`propuestas.py:117-139`)** | Solo usa `_match(name, projects)` sobre tokens del nombre del archivo, con `"note": "No se leyó contenido ni se calculó hash"`. | Implementación de la **Cascada de 5 Señales con Procedencia** exigida en `JZ-017`:<br>1. Regla/raíz confirmada o `decision_history` humano.<br>2. Identidad estructural `.git`/manifiesto/ancestro.<br>3. Aristas explícitas del Grafo Simbólico (`JZ-038`: `links_to`, `imports`, `includes`).<br>4. Evidencia híbrida del Second Brain (`JZ-036`: `same_content_as` SHA-256, FTS5 BM25 y vectorial cuantizada).<br>5. Fallback descriptivo local (sin autoridad para inventar raíces). | Cada propuesta en `propuestas.sqlite3` explica exactamente qué señal de las 5 sustentó el proyecto, fecha, nombre sugerido (`AAAAMMDD/Nombre_descriptivo.ext`) y destino, separando hecho (`FACT`) de inferencia (`CANDIDATE`). |
| **2. Consenso de Carpeta y Caso Real `Labot` (`061126`/`071126`)** | `propuestas.py` evalúa filas sueltas de `inventario.items` sin agrupar por carpeta contenedora en la maceta ni detectar conflictos entre archivos hermanos. | Agrupación por contenedor en la maceta (`group_id`, `group_consensus_state`): calcula el consenso sobre el 100% de los archivos de cada carpeta, vincula el corpus de mediciones térmicas al árbol `Labot` y marca `REVIEW_CONFLICT` cuando los archivos internos apuntan a proyectos distintos. | Eliminación definitiva del fallo que originó `JZ-017` (carpetas clasificadas por muestra parcial de 8 archivos a categorías genéricas). |
| **3. Raíces Externas / Cloud Bloqueadas (`I:\My Drive\...`)** | Marca genéricamente `REVIEW_BLOCKED` sin distinguir entre destino canónico local bajo `garden_root` y raíz externa no autorizada (`REVIEW_BLOCKED_EXTERNAL_ROOT`). | Clasificación precisa del estado de la propuesta: `PROPOSED_READY` (destino bajo `garden_root` con evidencia sólida), `REVIEW_CONFLICT` (señales en desacuerdo), `REVIEW_LOW_EVIDENCE` (sin soporte suficiente), `REVIEW_SENSITIVE` (secreto/credencial) y `REVIEW_BLOCKED_EXTERNAL_ROOT` (cuando el árbol canónico reside fuera de `garden_root` o en unidad cloud). | Visibilidad total en el Visor antes de cualquier acción física, respetando al 100% los límites de Fase 2 de `AGENTS.md`. |
| **4. Estado del Ticket `JZ-017` en `BACKLOG.md`** | Abierto como `- [ ] JZ-017 / P0` y `- [ ] JZ-017 / F7` desde el 2026-11-09. | Los 8 criterios de aceptación de `tickets/JZ-017-tuberia-clasificacion-contextual.md` pasan en una batería automatizada y `JZ-017` se mueve a `tickets/active/` como **completado**. | Cero deuda arquitectónica P0 pendiente en el backlog del Segundo Cerebro. |

---

## 3. Diseño Técnico Basado en Evidencia (Las 5 Estaciones de `JZ-017`)

1. **Evolución Migrable de `propuestas.sqlite3`:**
   - Añadir columnas compatibles en `proposals` (`sha256`, `extractor_state`, `signal_tier`, `confidence`, `group_container`, `group_state`, `conflict_detail`) sin romper lecturas existentes del Visor.
2. **Motor de Resolución Multi-Señal (`resolve_item_signals()`):**
   - Reutiliza de forma limpia los extractores seguros de `jardinero.py` (`extract` / `extract_structural_metadata`), el buscador híbrido de `brain.py` (`search`) y las aristas `FACT` de `grafo_simbolico.py`, operando en **modo 100% propuesta (`proposal_only`: cero movimiento o renombrado físico en disco)**.
3. **Evaluador de Consenso por Contenedor (`evaluate_container_consensus()`):**
   - Cuando los elementos de una subcarpeta de `00_MACETA` son procesados, agrega las señales de todos sus miembros legibles. Si $\ge 80\%$ de la evidencia ponderada converge a un mismo árbol (ej. `LaBot-Venue-System_canonical_workspace`) y no hay señales `FACT` contradictorias, asigna ese proyecto al conjunto; si hay señales fuertes hacia dos árboles distintos, marca `REVIEW_CONFLICT` detallando qué archivos votaron por cada árbol.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Modo Propuesta Estricto (`proposal_only`):** Este ticket no mueve, no renombra ni borra ningún archivo en `00_MACETA`, ni autoriza escritura en `I:\My Drive` ni en otras raíces externas.
- **Respaldo previo obligatorio:** Crear backup con hash SHA-256 de `propuestas.sqlite3` antes de ejecutar la actualización del lote real.

---

## 5. Criterios de Aceptación y Cierre

- [ ] **CA-1 (Cascada de 5 Señales con Procedencia):** Cada fila generada en `propuestas.sqlite3` registra `sha256`, `extractor_state`, `signal_tier` (`1_CONFIRMED_RULE_OR_HISTORY`, `2_STRUCTURAL_GIT_MANIFEST`, `3_SYMBOLIC_GRAPH_LINK`, `4_BRAIN_HYBRID_EVIDENCE`, `5_LOCAL_FALLBACK`), `confidence` calibrada y distinción explícita entre `FACT` y `CANDIDATE`.
- [ ] **CA-2 (Consenso Completo y Detección de Conflictos):** El procesamiento de carpetas en `propuestas.py` inventaría el 100% de sus archivos (no una muestra de 8) y detecta conflictos entre miembros (`REVIEW_CONFLICT`).
- [ ] **CA-3 (Cobertura de los 8 Criterios de `JZ-017`):** La suite `tests/test_jz039_close_jz017_pipeline.py` valida explícitamente los 10 casos exigidos en el Criterio 7 de `JZ-017`: (1) mediciones térmicas vinculadas a `Labot` con ruta externa marcada `REVIEW_BLOCKED_EXTERNAL_ROOT`; (2) duplicados por SHA-256 (`same_content_as`); (3) extensión engañosa; (4) PDF sin texto; (5) archivo sensible (`REVIEW_SENSITIVE`); (6) archivo `.git`/worktree; (7) parser fallido; (8) conflicto entre miembros de carpeta; (9) colisión de nombre propuesto; (10) reanudación tras interrupción en cada estación.
- [ ] **CA-4 (Visor Actualizado):** `visor.py` y `visor.html` muestran el nivel de señal (`signal_tier`), estado de consenso de grupo y razón de bloqueo/revisión en la tarjeta de propuestas.
- [ ] **CA-5 (Cierre Formal de `JZ-017` y `JZ-039`):** Mover `tickets/JZ-017-tuberia-clasificacion-contextual.md` y `JZ-039` a `tickets/active/`, marcar `JZ-017` y `JZ-039` como `[x]` en `BACKLOG.md` y `TASKS.md`, actualizar `WORLD_MODEL.md`, `ROADMAP.md` y `STATE.md`, generar `audits/JZ-039-AUDITORIA.md` y `audits/JZ-039-SHA256.txt`, y pasar `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un chat nuevo)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-039` (y con él cerrar formalmente `JZ-017`) definido en `tickets/queued/JZ-039-cierre-real-tuberia-clasificadora-jz017.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `WORLD_MODEL.md`, `tickets/JZ-017-tuberia-clasificacion-contextual.md` y `tickets/queued/JZ-039-cierre-real-tuberia-clasificadora-jz017.md`. Inspecciona `propuestas.py` completo (210 líneas) y usa `open_code_window` para revisar `get_contextual_proposal` y `analyze_folder_consensus` en `jardinero.py`.
2. [R] Razonamiento con evidencia:
   - Verifica el estado actual de `%LOCALAPPDATA%\JardinZen\propuestas.sqlite3` y crea un backup previo verificado con SHA-256 en `%LOCALAPPDATA%\JardinZen\backups\`.
   - Traza cómo integrar las 5 señales en orden de precedencia (1: historial/regla confirmada; 2: identidad `.git`/manifiesto; 3: grafo simbólico `edges` de `JZ-038`; 4: coincidencia SHA-256 / híbrida en `brain.sqlite3` de `JZ-036`; 5: fallback descriptivo) dentro de `propuestas.py` manteniendo el modo `proposal_only` (cero mutación de archivos fuente).
3. [U/J] Implementación de las Estaciones A–E en `propuestas.py`:
   - Migra de forma compatible el esquema de `propuestas.sqlite3` añadiendo `sha256`, `extractor_state`, `signal_tier`, `confidence`, `group_container`, `group_state` y `conflict_detail`.
   - Implementa la extracción por archivo, cálculo de SHA-256, resolución de las 5 señales con procedencia explícita (`FACT` vs `CANDIDATE`), generación de nombre no destructivo (`AAAAMMDD/Nombre_descriptivo.ext` sin colisiones) y evaluación de consenso sobre el 100% de los miembros de cada carpeta.
   - Asegura que las propuestas hacia raíces fuera del allowlist (como `I:\My Drive\...` o árboles fuera de `garden_root`) queden marcadas explícitamente como `REVIEW_BLOCKED_EXTERNAL_ROOT`.
   - Actualiza la vista de propuestas en `visor.py` / `visor.html` para exponer el tier de señal y estado de consenso.
4. [V/L] Validación exhaustiva y cierre de JZ-017:
   - Crea y ejecuta `tests/test_jz039_close_jz017_pipeline.py` cubriendo los 10 escenarios de aceptación de `JZ-017` en bases temporales aisladas.
   - Ejecuta un lote real en modo `proposal_only` sobre `propuestas.sqlite3` y verifica que las propuestas contengan hashes, contenido extraído y señales trazables.
   - Ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre BRÚJULA:
   - Mueve tanto `tickets/JZ-017-tuberia-clasificacion-contextual.md` (documentando su cierre definitivo por `JZ-039`) como `JZ-039` a `tickets/active/`.
   - Actualiza `BACKLOG.md`, `ROADMAP.md`, `WORLD_MODEL.md`, `STATE.md` y `TASKS.md`.
   - Genera `audits/JZ-039-AUDITORIA.md` y `audits/JZ-039-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, registra el handoff en `brujula_handoffs`, haz commit local y entrega el resumen de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`). Prohibido hacer push o iniciar otro ticket.
```
