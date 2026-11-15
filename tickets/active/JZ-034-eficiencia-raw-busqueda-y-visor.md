# JZ-034 — Eficiencia y Rendimiento: Eliminación de Full-Table Scans en RAW/Brain y Desacople de I/O en Visor y Jardinero

**Prioridad:** P0 · **Tipo:** Rendimiento / eficiencia de SQLite e I/O / escalabilidad · **Estado:** closed · **Regla CRAIA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md`)

La regla #7 de la Brújula de Decisión en `NORTHSTAR.md` establece: *"Mantener la aplicación útil a millones de archivos sin depender de memoria conversacional"*. Para que tanto el humano en el visor como el organizador (`jardinero.py`) y los agentes locales (`mcp_server.py`) operen con fluidez sobre 3.41 millones de archivos inventariados y 160,302 documentos extraídos (>15 GB en `brain.sqlite3`), las consultas deben apoyarse en índices y estructuras compactas, nunca en escaneos secuenciales de tablas con BLOBs ni en lecturas repetitivas de logs y archivos del disco en medio de peticiones HTTP.

---

## 2. Diagnóstico: Qué Veo Hoy (Estado Actual) vs. Qué Quiero Ver (Resultado Esperado)

| Dimensión | Qué veo hoy (Resultado actual / Falencia) | Qué quiero ver (Resultado esperado / Criterio de éxito) |
|---|---|---|
| **1. Picos de 52 Segundos en Búsqueda Simbólica (`brain.py`)** | En `brain.py:779-782`, cada llamada a `brain.search()` ejecuta `SELECT id, path, name FROM documents WHERE name LIKE '%q%' OR path LIKE '%q%'`. El comodín inicial `%` impide usar índices B-Tree y fuerza a SQLite a recorrer secuencialmente las 160,302 filas de `documents` (donde residen los BLOBs `raw_gzip` de varios GB). Esto causó picos medidos de **52.38 segundos** (`"Codex sandbox"`) y **5.00 segundos** (`"Fundación UCR LABOT"`) en `tests/search_eval_results.json`. Además, `raw_fts` declara `path UNINDEXED, name UNINDEXED` (`brain.py:106`). | Búsqueda simbólica/de nombres en **$< 50\text{ ms}$** (sin *full-table scan* sobre las páginas con `raw_gzip`): indexación de tokens de `name` y `path` o índice de cobertura separado (`CREATE INDEX documents_name_path_cov ON documents(name, path, id)` / búsqueda FTS o prefijo normalizado) que jamás toque las páginas de overflow donde vive `raw_gzip`. Ninguna consulta del benchmark supera $1.0\text{ s}$ en su etapa simbólica/léxica. |
| **2. Latencia de 5.31 Segundos en `/api/overview` cada 15s (`visor.py` + `jardinero.py`)** | En `visor.py:279`, `/api/overview` (llamado cada **15 segundos** por `visor.html`) invoca `jardinero.get_review_queue(runtime)`. Esta función (`jardinero.py:1060-1185`): (a) lee y parsea desde disco **todos los archivos históricos `jardinero-*.jsonl`** en cada petición HTTP; (b) recorre las carpetas `00_MACETA` ejecutando `safe_tree(entry)` (`os.walk` de hasta 3,000 archivos) y `sample_item(entry)` (descomprimiendo XML de `.docx/.xlsx` o leyendo `.pdf` con `pypdf`) ¡en vivo dentro del hilo HTTP del visor! Además, `visor.html:319` llama por separado a `/api/reviews/queue` cada 30s duplicando el trabajo. | `/api/overview` responde en **$< 250\text{ ms}$** (frente a los `5,310 ms` actuales). No vuelve a invocar `get_review_queue()` completo ni lee logs históricos `.jsonl` completos en cada refresco. `get_review_queue()` usa estados ya persistidos en `decisions` y un caché invalidado únicamente por `(mtime_ns, size)` de los directorios de las macetas, reduciendo también `/api/reviews/queue` a **$< 150\text{ ms}$**. |
| **3. Lentitud de >10 Segundos en `/api/brain/coverage` (`brain.py`)** | `brain.coverage_summary()` (`brain.py:1018-1095`) lanza 8 agregaciones pesadas (`SELECT count(1) FROM items WHERE root=... AND kind=...` sobre 3.41M filas sin índice compuesto `(root, kind)`, y `SELECT state, count(1) FROM documents WHERE path LIKE 'C:%' GROUP BY state` sobre 160k filas con BLOBs) en cada clic, sin caché. | Índice cubriente ligero y caché en memoria invalidado por `(job.updated_at, inventory.updated_at)`. `/api/brain/coverage` responde en **$< 200\text{ ms}$** tras la primera carga y sin escanear páginas BLOB de `documents`. |
| **4. Búsqueda Vectorial Ineficiente en Fallback de `index.sqlite3` (`jardinero.py`)** | En `jardinero.py:594`, los embeddings de `index.sqlite3` se guardan como cadenas de texto JSON, y `jardinero.search()` (`jardinero.py:999-1007`) hace `SELECT ... LIMIT 3000`, `json.loads()` de 3,000 vectores y calcula coseno en un bucle de Python puro. Además, durante `jardinero.run()`, `get_contextual_proposal` consulta `brain.search()` con solo `sample[:150]` caracteres sin extraer términos clave representativos del documento. | `jardinero.py` delega primordialmente en `brain.search()` pasándole una consulta inteligente construida con palabras clave de alta densidad (TF/encabezados/título del archivo en vez de truncar ciegamente a 150 chars), y el respaldo en `index.sqlite3` soporta decodificación rápida (`struct` binario compatible con `json` histórico). |

---

## 3. Investigación y Diseño Requerido antes de Codificar

1. **Análisis con `EXPLAIN QUERY PLAN` en SQLite:**
   - Ejecutar `EXPLAIN QUERY PLAN` sobre las consultas lentas de `brain.py` (`search`, `coverage_summary`), `inventario.py` y `visor.py`.
   - En SQLite, cuando una fila de `documents` contiene un `raw_gzip BLOB` grande, un `TABLE SCAN` sobre `documents` obliga a recorrer páginas ligadas o cabeceras anchas. Verificar que un índice cubriente `CREATE INDEX IF NOT EXISTS idx_documents_sym ON documents(name COLLATE NOCASE, path COLLATE NOCASE, id)` (o ` idx_documents_cov ON documents(state, extension, path)`) permita a SQLite resolver `symbolic_hits` y `coverage_summary` mediante un **COVERING INDEX SCAN** puro en RAM ($<15\text{ ms}$), sin tocar jamás las páginas de la tabla `documents` donde viven los BLOBs.
2. **Desacople de `get_review_queue()` y Caché por Firma de Directorio:**
   - Investigar qué datos de `classified_logs` y `review_logs` (`jardinero.py:1068-1084`) faltaban en la tabla `decisions`: desde `JZ-023`/`JZ-027`, la tabla `decisions` ya almacena `category`, `human_reason`, `evidence`, `proposed_domain`, `proposed_project`, `proposed_destination` y `confidence`. Por tanto, releer todos los `.jsonl` cuando la fila ya tiene `category` poblada es 100% redundante.
   - Para `skipped_in_pots` (`jardinero.py:1140-1180`), cachear en memoria el resultado de inspección de cada entrada de la maceta indexado por `(str(entry), stat.st_mtime_ns, stat.st_size)` para que nunca se repita `sample_item()` ni `safe_tree()` sobre archivos que no han cambiado.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Prohibido borrar o re-escanear `brain.sqlite3` o `inventario.sqlite3`:** La creación de índices cubrientes adicionales sobre metadatos es no destructiva y no altera ningún dato ni vector existente.
- **No reconstruir `raw_fts` de 160k documentos si un índice cubriente B-Tree resuelve el cuello de botella en $<20\text{ ms}$:** Elegir siempre la intervención de menor riesgo e impacto de I/O sobre las bases de producción.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Eliminación de Picos en `brain.search`):** `EXPLAIN QUERY PLAN` confirma que la búsqueda simbólica y las agregaciones en `brain.py` usan `USING COVERING INDEX` y no escanean las páginas BLOB de `documents`. El pico de `52.38 s` desaparece y el 100% de las consultas léxicas/simbólicas del benchmark responden en $< 0.8\text{ s}$ (mediana $< 0.15\text{ s}$).
- [x] **CA-2 (Aceleración Drástica de `/api/overview` y `/api/reviews/queue`):** Medido con servidor local activo sobre los datos reales: `/api/overview` baja de `~5.31 s` a **$< 0.25\text{ s}$** ($>20\times$ más rápido) y `/api/reviews/queue` responde en **$< 0.15\text{ s}$** en llamadas subsecuentes sin cambios en disco.
- [x] **CA-3 (Aceleración de `/api/brain/coverage`):** `brain.coverage_summary()` utiliza índices cubrientes y caché invalidado por cambio de estado, respondiendo en **$< 0.20\text{ s}$** sin bloquear lectores concurrentes.
- [x] **CA-4 (Consulta Contextual Inteligente desde `jardinero.py`):** `get_contextual_proposal()` extrae términos significativos (título, encabezados Markdown/documento y tokens técnicos de mayor peso) en vez de truncar ciegamente `sample[:150]`, mejorando la relevancia de los `brain_hits` sin penalizar la velocidad.
- [x] **CA-5 (Pruebas y Evidencia Before/After):** Creación de `tests/test_jz034_performance.py` validando planes de consulta (`EXPLAIN QUERY PLAN`), cachés de invalidación y tiempos de respuesta, junto con tabla comparativa *Before vs. After* en `audits/JZ-034-AUDITORIA.md`.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un nuevo chat)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-034` definido en `tickets/JZ-034-eficiencia-raw-busqueda-y-visor.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md` y `tickets/JZ-034-eficiencia-raw-busqueda-y-visor.md`. Inspecciona `brain.py` (líneas 80-127, 756-840 y 1018-1096), `visor.py` (líneas 234-285) y `jardinero.py` (líneas 352-370 y 1060-1194).
2. [R] Razonamiento y perfilado con evidencia (Baseline):
   - Mide los tiempos actuales (Before) y ejecuta `EXPLAIN QUERY PLAN` sobre: (a) la consulta simbólica `SELECT id, path, name FROM documents WHERE name LIKE ? OR path LIKE ?` en `brain.py`; (b) `brain.coverage_summary()`; (c) `visor.overview()`; (d) `jardinero.get_review_queue()`.
   - Comprueba cómo el escaneo de la tabla `documents` (con `raw_gzip BLOB`) y la lectura repetitiva de logs `.jsonl` + `sample_item()` / `safe_tree()` en cada request HTTP degradan el rendimiento.
3. [U/J] Optimización estructural sin tocar datos fuente:
   - En `brain.py`: añade índices cubrientes ligeros sobre metadatos de `documents` (por ejemplo, `(name COLLATE NOCASE, path COLLATE NOCASE, id)` y `(state, extension, path)`) para que SQLite resuelva `symbolic_hits` y `coverage_summary()` mediante `USING COVERING INDEX` en memoria sin tocar jamás las páginas de `raw_gzip`. Añade caché con invalidación por `updated_at` en `coverage_summary()`.
   - En `visor.py` y `jardinero.py`: desacopla el escaneo pesado de `get_review_queue()` respecto de `/api/overview` (en `overview()` usa conteos rápidos SQLite), evita releer todos los `.jsonl` cuando la fila en `decisions` ya tiene `category`/`human_reason`, y añade un caché en memoria por `(path, mtime_ns, size)` para `skipped_in_pots` de modo que `safe_tree()` y `sample_item()` solo se ejecuten cuando un archivo en `00_MACETA` sea nuevo o cambie.
   - En `jardinero.py`: mejora la construcción de `query_str` en `get_contextual_proposal()` para extraer los encabezados y términos técnicos más informativos del `sample` en lugar de truncar ciegamente `sample[:150]`.
4. [V/L] Validación y pruebas de rendimiento:
   - Crea `tests/test_jz034_performance.py` comprobando que `EXPLAIN QUERY PLAN` use índices cubrientes, que el caché de `skipped_in_pots` se invalide inmediatamente si cambia el `mtime`/`size` de un archivo, y que las latencias cumplan los presupuestos (`overview < 250ms`, `reviews/queue < 150ms`, `coverage < 200ms`).
   - Reinicia únicamente `JardinZen_Visor` (`python visor_daemon.py stop && python visor_daemon.py start`) y mide los tiempos HTTP reales After.
   - Ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre CRAIA:
   - Mueve el ticket a `tickets/active/JZ-034-eficiencia-raw-busqueda-y-visor.md`, actualiza `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md` y `TASKS.md`.
   - Documenta la tabla comparativa de latencias Before/After en `audits/JZ-034-AUDITORIA.md`, genera `audits/JZ-034-SHA256.txt`, sincroniza el índice del repo (`python brujula_hygiene.py --sync-repo-index`), crea el commit local y entrega el informe CRAIA de 5 líneas. Prohibido hacer push o ejecutar el siguiente ticket.
```
