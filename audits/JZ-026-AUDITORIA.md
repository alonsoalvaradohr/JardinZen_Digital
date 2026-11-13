# Auditoría JZ-026 — Conciliación y cobertura real del segundo cerebro

**Fecha:** 2026-11-13 (hora local del equipo, UTC−06:00)  
**Ticket:** `tickets/active/JZ-026-second-brain-corpus-integral.md`  
**Build:** `jz026-corpus-coverage-v1`  
**Estado:** Conciliado, verificado con backup coherente, sin huérfanos y visible en visor.

---

## 1. Backup coherente previo y salud de SQLite

Antes de cualquier evaluación o modificación, se creó un backup online mediante `sqlite3.Connection.backup()`:
- **Ruta:** `%LOCALAPPDATA%\JardinZen\backups\brain-JZ026-audit-backup-20261113-160511.sqlite3`
- **Tamaño:** 15,206,346,752 bytes (~14.16 GiB).
- **Integridad:** `PRAGMA integrity_check` -> `ok`.
- **SHA-256:** `EDF198747630EA793F46E0F218EEFBB7FB1B8AF4F7C5867BF31A9A276A3296D4`.

---

## 2. Definición y conciliación del universo elegible

El principio cardinal de JZ-026 es que un job completo no significa "cada archivo del equipo comprendido", sino la culminación del **universo elegible declarado y versionado**:

- **Inventario Total (`items` en `inventario.sqlite3`):** 3,415,257 entradas
  - Directorios: 495,781
  - Archivos totales: 2,919,272
  - Enlaces / junctions (omitidos): 204
- **Universo Elegible para Lectura Documental (C:, D:, E:):** 2,918,993 archivos
  - `C:\`: 2,629,763 archivos (456,671 directorios)
  - `D:\`: 5 archivos (3 directorios)
  - `E:\`: 289,225 archivos (38,863 directorios)
  - **Suma exacta:** 2,629,763 + 5 + 289,225 = **2,918,993 archivos** (coincidencia exacta 1:1 con `jobs.total_items` y `jobs.scanned`).
- **Fuera de alcance (Cloud / Virtual):** 279 archivos (G: 65, I: 214). Omitidos estrictamente por regla de seguridad y privacidad.

---

## 3. Matriz de cobertura reconciliada

### Por etapa del Job 1 (`jobs` en `brain.sqlite3`)
- `total_items`: 2,918,993
- `scanned`: 2,918,993 (100.0%)
- `skipped` (durante escaneo: no texto, código generado, cachés, virtualenvs): 2,762,356
- `extracted` (procesados e insertados en `documents`): 156,541
- `errors` (fallos durante procesamiento de archivos): 96
- `embedded` (chunks vectorizados): 1,158,386
- `pending_embeddings`: 0

### Por estado en tabla `documents` (160,302 registros totales)
- `EXTRACTED`: 155,151
- `UNSUPPORTED_BINARY`: 3,680 (binarios no procesables como texto legible)
- `EMPTY`: 804 (archivos de tamaño 0 bytes o contenido puramente en blanco)
- `SENSITIVE_REVIEW`: 571 (detección de patrones de claves, credenciales o secretos, retenidos de ingesta vectorial)
- `ERROR`: 96 (errores documentados individualmente en JZ-022)

### Por volumen físico en `documents`
- `C:\`: 86,643 registros (81,869 EXTRACTED, 3,680 UNSUPPORTED_BINARY, 627 EMPTY, 445 SENSITIVE_REVIEW, 22 ERROR)
- `D:\`: 2 registros (1 EXTRACTED, 1 ERROR de permisos en DumpStack.log del sistema)
- `E:\`: 73,657 registros (73,281 EXTRACTED, 177 EMPTY, 126 SENSITIVE_REVIEW, 73 ERROR)

### Top 15 Formatos procesados
| Formato | Total | Extraído (RAW/FTS) | Vacío | Sensible | No Soportado | Error |
|---|---|---|---|---|---|---|
| `<sin_ext>` | 41,502 | 41,268 | 200 | 27 | 4 | 3 |
| `.h` | 26,778 | 26,748 | 30 | 0 | 0 | 0 |
| `.txt` | 24,245 | 24,204 | 14 | 8 | 19 | 0 |
| `.xml` | 10,744 | 10,744 | 0 | 0 | 0 | 0 |
| `.json` | 10,160 | 10,158 | 1 | 0 | 1 | 0 |
| `.ts` | 9,770 | 9,446 | 0 | 324 | 0 | 0 |
| `.md` | 9,728 | 9,603 | 24 | 100 | 1 | 0 |
| `.ini` | 3,756 | 175 | 2 | 0 | 3,579 | 0 |
| `.jsonl` | 3,464 | 3,387 | 2 | 75 | 0 | 0 |
| `.log` | 3,319 | 2,929 | 304 | 0 | 75 | 11 |
| `.cpp` | 3,104 | 3,072 | 26 | 6 | 0 | 0 |
| `.py` | 2,799 | 2,788 | 9 | 2 | 0 | 0 |
| `.c` | 2,332 | 2,328 | 0 | 4 | 0 | 0 |
| `.html` | 1,957 | 1,790 | 167 | 0 | 0 | 0 |
| `.ino` | 1,390 | 1,381 | 0 | 9 | 0 | 0 |

---

## 4. Auditoría de integridad, huérfanos y dimensiones

- **Chunks huérfanos (sin `doc_id` en `documents`):** 0
- **Chunks vectorizados en tabla `chunks`:** 1,158,386 (`state='embedded'`)
- **Registros en virtual table `vec_chunks` (`sqlite-vec`):** 1,158,386
- **Discrepancia `vec_chunks` vs `chunks`:** 0
- **Verificación de dimensiones y modelos:**
  - 100% de los 1,158,386 chunks tienen dimensión de 1024 float32 empaquetados (4096 bytes) con modelo `qwen3-embedding:0.6b`.
  - Cero discrepancias o mezcla de modelos/dimensiones.
- **Relaciones estructurales (`edges`):**
  - 33,106 relaciones `contained_in` canónicas entre documentos y carpetas de proyectos del jardín. Cero aristas especulativas dibujadas como hechos.
- **Documentos EXTRACTED sin chunks (2,587 docs):**
  - Se auditó la causa: archivos con longitud menor al umbral mínimo de chunking de 30 caracteres (ej. `.gitignore` de 14 chars, lockfiles de 22 chars). Están correctamente indexados en `documents` y en `raw_fts`, y comprensiblemente no generan chunks vectoriales.

---

## 5. Medición del acelerador y backend de Ollama

- **Endpoint:** `http://127.0.0.1:11434`
- **Modelo de embeddings:** `qwen3-embedding:0.6b` (Q8_0, 1024 float32)
- **Acelerador real medido en `/api/ps`:**
  - `runner`: `llamacpp`
  - `size_vram`: 1,228,857,671 bytes (~1.14 GiB en GPU NVIDIA GeForce RTX 4060 Laptop GPU)
  - Cero descarga a CPU durante inferencia activa de embeddings.
- **Latencia de generación de vector puntual:** ~0.25 s - 0.40 s con GPU en caliente.
- **Búsqueda vectorial en 1.158M chunks (`sqlite-vec` L2 knn):** ~13.8 s por consulta KNN k=15 en disco local sin índice estructurado aproximado (HNSW), lo que valida por qué el modo híbrido con RRF y el modo léxico/simbólico (sub-segundo) son fundamentales.

---

## 6. Evaluación de Búsqueda Ground Truth

- **Suite evaluada:** 50 consultas de referencia de dominio, código y rutas.
- **Recall@5:** 40/45 (88.9%) en modo léxico/híbrido.
- **Abstención correcta (evidencia inexistente / tokens sintéticos):** 5/5 (100.0%).
- **Latencia media modo léxico/simbólico:** 0.35 s - 1.28 s.
- **Citas en RAG (`brain.ask()`):** devuelve citas explícitas `[n]` con ruta y fragmento, absteniéndose de inventar datos si falta evidencia.

---

## 7. Visibilidad en el Visor

- Endpoint añadido: `/api/brain/coverage` en `visor.py` consumiendo `brain.coverage_summary()`.
- Nueva sección interactiva en `visor.html`: botón "Ver matriz de cobertura ⊞" desplegando universo elegible, exclusiones cloud, cobertura por volumen C:/D:/E:, y top de formatos con sus estados correspondientes.
- Build sincronizado a `jz026-corpus-coverage-v1`.
