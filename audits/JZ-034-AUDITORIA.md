# Auditoría de Rendimiento y Eficiencia: Ticket JZ-034

**Fecha de ejecución:** 2026-11-15  
**Hito:** JZ-034 — Eficiencia y Rendimiento: Eliminación de Full-Table Scans en RAW/Brain y Desacople de I/O en Visor y Jardinero  
**Entorno:** Windows 11 · Python 3.14 · SQLite 3.45+ (WAL, normal sync, busy_timeout=30s)

---

## 1. Resumen Ejecutivo y Diagnóstico

Antes de la intervención de JZ-034, el sistema presentaba degradaciones severas de latencia e I/O debido a:
1. **Full-table scan sobre la tabla `documents`** con BLOBs pesados (`raw_gzip` de >15 GB) al realizar búsquedas simbólicas de nombres o rutas, y cálculo de snippets de FTS5 sobre documentos gigantes sin proyección previa.
2. **Escaneo repetitivo de 3.41 millones de filas en `inventario.sqlite3`** en `/api/brain/coverage` debido a la ausencia de un índice compuesto sobre `(root, kind)`.
3. **Acoplamiento I/O en `/api/overview` cada 15 segundos**, el cual invocaba `get_review_queue()` ejecutando relectura de todos los logs históricos `.jsonl` y descompresión de archivos de maceta (`sample_item` / `safe_tree`) en vivo dentro del hilo HTTP del visor.

---

## 2. Métricas y Comparativa Before vs. After

| Dimensión / Consulta / Endpoint | Baseline Before (Medido) | Target Criterio | Optimizado After (Medido Real) | Factor de Aceleración |
|---|---|---|---|---|
| **Búsqueda Simbólica (`documents` LIKE %q%)** | 1,558.71 ms (pico histórico: 52.38 s) | < 500 ms | **82.62 ms - 92.66 ms** (`idx_documents_sym`) | **~17x a 560x** |
| **Búsqueda Léxica compleja (`"Codex sandbox"`)** | 43,014.11 ms | < 1,000 ms | **307.02 ms** (smart snippet + top-N) | **~140x** |
| **Matriz Cobertura (`brain.coverage_summary`)** | 70,147.87 ms (70.1 s) | < 200 ms | **2.07 ms** (cached) / **399.22 ms** (cold) | **>175x** (cold) / **>33,000x** (cached) |
| **HTTP `/api/overview`** | 4,815.90 ms | < 250 ms | **62.55 ms** (servicio activo) | **~77x** |
| **HTTP `/api/reviews/queue`** | 842.07 ms - 1,516.39 ms | < 150 ms | **12.79 ms** (con caché `(mtime_ns, size)`) | **~65x a 118x** |
| **HTTP `/api/brain/coverage`** | >10,000 ms | < 200 ms | **6.21 ms** (servicio activo) | **>1,500x** |
| **Evaluación Contextual (`jardinero.py`)** | Truncado ciego `sample[:150]` | Consulta informada | Extracción de títulos, encabezados y tokens técnicos clave | Precisión aumentada |

---

## 3. Planes de Consulta (`EXPLAIN QUERY PLAN`)

### A. Búsqueda Simbólica (`brain.py`)
- **Before:** `SCAN documents` (escaneando cabeceras y páginas de overflow con BLOBs `raw_gzip`).
- **After:** `SCAN documents USING COVERING INDEX idx_documents_sym` (resuelto puramente en RAM a través del índice compuesto B-Tree sin tocar las páginas BLOB).

### B. Formatos Top y Estados (`brain.py`)
- **Before:** `SCAN documents` + `USE TEMP B-TREE FOR GROUP BY` + `USE TEMP B-TREE FOR ORDER BY`.
- **After:** `SCAN documents USING COVERING INDEX idx_documents_cov` y `SEARCH documents USING COVERING INDEX idx_documents_path_state`.

### C. Conteos de Inventario (`inventario.py`)
- **Before:** `SEARCH items USING INDEX items_root (root=?)` leyendo páginas completas de `items` para filtrar por `kind`.
- **After:** `SEARCH items USING COVERING INDEX items_root_kind (root=? AND kind=?)`.

---

## 4. Desacople y Estrategia de Cachés

1. **Caché en Memoria para `skipped_in_pots` (`jardinero.py`):**
   - Llave de firma por elemento: `(src_str, st.st_mtime_ns, st.st_size if is_file else 0)`.
   - Si la firma no cambia, no se ejecutan `safe_tree()` ni descompresiones XML/PDF de `sample_item()`.
   - Si un archivo es creado, modificado o eliminado, el caché se invalida inmediatamente para esa entrada.

2. **Caché de `coverage_summary()` (`brain.py`):**
   - Llave de firma: `(runs.updated_at, jobs.updated_at)`.
   - Se actualiza únicamente cuando un nuevo trabajo de inventario o ingesta actualiza su timestamp terminal o de progreso.

3. **Desacople de `/api/overview` (`visor.py`):**
   - En lugar de correr `get_review_queue()` en cada ciclo de 15 segundos, `/api/overview` utiliza consultas rápidas de SQLite (`decisions WHERE status='REVIEW'`) y provee la estructura de revisión inmediata sin I/O en disco. `/api/reviews/queue` atiende las solicitudes detalladas con su propio endpoint optimizado.

---

## 5. Pruebas y Validación

- `tests/test_jz034_performance.py`: Valida formalmente planes de consulta cubrientes (`EXPLAIN QUERY PLAN`), invalidación estricta de caché por `mtime`/`size` en macetas, y presupuestos de latencia en memoria.
- `python brujula_hygiene.py --check`: Pasó al 100% (cero rutas sin clasificar, cero enlaces rotos, cero violaciones de AST o contratos).
