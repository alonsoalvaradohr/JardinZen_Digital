# Auditoría JZ-022 — Cierre verificable de RAW/RAG

**Fecha:** 2026-11-13 (hora local del equipo, UTC−06:00)  
**Repositorio:** `E:\alons\Downloads\JardinZen_Digital`  
**Servicio:** `http://127.0.0.1:8765`  
**Estado:** Job 1 conciliado y cerrado terminalmente como `complete`/`complete`.

## Estado anterior vs. Estado final

### Estado anterior (observado en JZ-021 / inicio JZ-022)
- Job 1: `status=running`, `phase=embedding` (o `embed_drain`).
- Filas recorridas: `2,918,993 / 2,918,993` (100% del inventario fijado de C:, D:, E:).
- Chunks en base: `1,158,386`, todos con `embedding` no nulo (1024 float32 / 4096 bytes).
- Chunks en virtual table `vec_chunks`: `1,158,386`.
- Chunks pendientes: `0`.
- Contador `embedded` en fila del Job 1: `1,157,954` (desfase de 432 respecto al total de chunks en DB).
- Ollama: `idle` (backend CPU/RAM sin modelos cargados en VRAM al completarse el drenado).
- Retries acumulados en Job 1: `100` (provenientes de timeouts de batch en Ollama CPU documentados en `job_events`).

### Estado final (cerrado y verificado)
- Job 1: `status=complete`, `phase=complete`, `finished_at=2026-11-13T16:22:26+00:00`, `error=NULL`.
- Filas recorridas: `2,918,993 / 2,918,993`.
- Chunks embebidos en Job 1: `1,158,386 / 1,158,386` (reconciliado exactamente).
- Chunks pendientes: `0`.
- Cursor conservado: `E:\texput.log` (último archivo físico en orden lexicográfico indexado).
- Job 2: permanece intacto como `superseded` (`superseded_by=1`), sin job 3 ni duplicados.

## Backup SQLite previo a la modificación

Antes de realizar cualquier reconciliación o modificación sobre la base viva, se generó un backup online coherente utilizando la API `sqlite3.Connection.backup()`:
- **Ruta:** `%LOCALAPPDATA%\JardinZen\backups\brain-JZ022-pre-close-20261113-100956.sqlite3`
- **Tamaño:** 15,206,346,752 bytes (~14.16 GiB).
- **PRAGMA integrity_check:** `ok`.
- **SHA-256:** `5FF86F8E7A41DDB4692D228FEEC0A0A42FCC717FC549B64F6C76A7142018DF7F`.

## Análisis del desfase de contadores (Los 432 vectores)

- En la tabla `jobs`:
  - Job 1 registraba `embedded = 1,157,954`.
  - Job 2 (barrido duplicado previo que fue detenido y marcado `superseded`) registraba `embedded = 432`.
  - Suma: `1,157,954 + 432 = 1,158,386`.
- Causa raíz: Job 2 procesó e insertó los primeros 432 chunks (doc_ids 1 al 185) en la tabla compartida `chunks` antes de ser marcado como `superseded`. Cuando Job 1 se reanudó desde su cursor avanzado, el worker de embeddings drenó la cola global `state='pending'`. Dado que Job 1 sólo incrementaba su contador local `embedded = embedded + batch` por los lotes procesados durante su ejecución activa, los 432 chunks generados por Job 2 no estaban sumados en la columna `jobs.embedded` de Job 1, aunque sí existían y estaban vectorizados en `chunks` y `vec_chunks`.
- Solución: la función `brain.reconcile()` sincroniza de forma idempotente `jobs.embedded = count(chunks WHERE state='embedded')` cuando se constata que `pending = 0` y `scanned >= total_items`.

## Clasificación y revisión de los 96 errores

El estado de los 160,302 documentos inventariados se divide en:
- `EXTRACTED`: 155,151
- `UNSUPPORTED_BINARY`: 3,680 (reclasificados en JZ-021)
- `EMPTY`: 804
- `SENSITIVE_REVIEW`: 571
- `ERROR`: 96

Los 96 errores en `documents` fueron auditados individualmente y clasificados por categoría:
1. `FileNotFoundError` (65 archivos): logs de crashes transitorios de Antigravity en `.gemini`, scripts temporales de codex en `.codex\tmp` y archivos volátiles en `Desktop\00_MACETA\061126` que desaparecieron del sistema de archivos entre el inventario y la extracción.
2. `PackageNotFoundError` (27 archivos): archivos temporales ocultos de Word tipo lockfile (`~$cumentacion_Tecnica.docx`) que no son contenedores zip/docx válidos.
3. `PdfStreamError` (2 archivos): streams de PDF corruptos o truncados inesperadamente en origen.
4. `PermissionError` (1 archivo): `D:\DumpStack.log`, archivo del sistema protegido bloqueado por el kernel de Windows.
5. `TypeError` (1 archivo): hoja Excel con atributo incompatible (`PatternFill.__init__() got an unexpected keyword argument 'extLst'`).

Ninguno de estos errores compromete la base ni requiere reprocesamiento. Se preservan fielmente como historial y evidencia.

## Reintentos de embeddings (100 retries)

Se auditaron los eventos de reintento (`retries=100`) en `job_events`:
- Ocurrieron el 2026-11-11 y 2026-11-12 cuando Ollama operaba en CPU/RAM y experimentó `TimeoutError: timed out` tras 240 segundos en lotes pesados.
- Cada fallo transitorio activó el mecanismo de reintento con backoff exponencial y registro en `job_events` (`RuntimeError: Cola de embeddings falló 3 veces...`).
- Al reanudarse, todos los lotes fueron completados exitosamente, alcanzando `pending = 0` sin pérdida de fragmentos ni chunks huérfanos.

## Cambios aplicados y verificación

1. `brain.py`:
   - Se actualizó `BUILD_ID = "jz022-closure-reconciliation-v1"`.
   - Se implementó la función `reconcile(job_id=None)` que verifica atómicamente si el escaneo llegó al 100%, todos los chunks están embebidos y no hay pendientes. Solo entonces actualiza `jobs.status='complete'`, `jobs.phase='complete'`, sincroniza `embedded` y escribe un evento durable `reconciled_complete`.
   - `resume_if_active()` invoca `reconcile()` y evita lanzar workers si el job de mayor avance ya está `complete`.
2. `visor.py` y `ABRIR_JARDIN.ps1`:
   - Builds sincronizados a `JZ-022-closure-api-v1` y `jz022-closure-reconciliation-v1`.
3. `visor.html`:
   - Muestra claramente “Recorrido y RAG completados” y desactiva el botón de inicio/reanudación una vez completado.
4. `tests/test_brain_recovery.py`:
   - Se añadieron pruebas unitarias para el cierre idempotente y para asegurar que no cierre prematuramente si quedan chunks pendientes. Todas las pruebas (8/8) pasaron exitosamente.
