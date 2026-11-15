# JZ-036 — Aceleración Vectorial Binaria (`bit[1024]`) y Recuperación Coarse-to-Fine Sub-400ms en `brain.py`

**Prioridad:** P0 · **Tipo:** Rendimiento vectorial / indexación cuantizada / escalabilidad del AI OS · **Estado:** completed · **Regla BRÚJULA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md`)

En `JZ-034` se eliminaron los *full-table scans* sobre las páginas BLOB de `documents` mediante índices cubrientes (`idx_documents_sym`, `idx_documents_cov`), reduciendo la etapa simbólica de `~1,558 ms` a `~82 ms` y `/api/overview` a `62 ms`. Sin embargo, el perfilado empírico con cronómetro sobre `%LOCALAPPDATA%\JardinZen\brain.sqlite3` (**14,475.9 MB**, `1,158,386` chunks embebidos) demuestra que **la etapa vectorial en `brain.search(..., mode="hybrid")` sigue tardando `8,495.6 ms` (~8.5 segundos)**.

La causa física exacta es que `vec_chunks` está definida como `vec0(embedding float[1024])`. Como `sqlite-vec` (`v0.1.9`) realiza escaneo KNN lineal por fuerza bruta, cada búsqueda lee desde disco y calcula la distancia $L_2$ sobre $1,158,386 \times 1024 \times 4\text{ bytes} = \mathbf{4.74\text{ GB}}$ de tensores `float32`. Para que **BRÚJULA** funcione como el kernel de un AI OS interactivo para agentes CLI, Visor y Telegram, la búsqueda híbrida completa debe responder en **$< 400\text{ ms}$**.

---

## 2. Diagnóstico: Resultado Observado Hoy vs. Resultado Deseado y Esperado

| Dimensión | Qué veo hoy (Resultado actual / Cuello de botella) | Resultado Esperado (Métrica verificable) | Resultado Deseado (Valor en el AI OS BRÚJULA) |
|---|---|---|---|
| **1. Latencia KNN Vectorial (`brain.py:929-934`)** | `SELECT rowid, distance FROM vec_chunks WHERE embedding MATCH ? AND k=?` escanea **4.74 GB** de vectores `float32[1024]`, tardando **`8,495.6 ms`** por consulta. | Índice primario binario `vec_chunks_bit USING vec0(embedding_bit bit[1024])` de solo **148 MB** ($32\times$ menor). Pre-filtrado Hamming (`POPCNT`) $K=250$ + re-scoring exacto $L_2$ sobre `chunks.embedding` `float32` en **`< 180 ms`**. | Búsqueda semántica instantánea y 100% residente en RAM sin desgastar el SSD con lecturas de 4.74 GB por turno de agente. |
| **2. Latencia Total de `brain.search(mode="hybrid")`** | **`~8,900 ms - 10,500 ms`** por consulta híbrida (dominada en un 95% por el scan `float32`). | Latencia total `p50 < 280 ms` y `p95 < 450 ms` con Ollama activo. | Cualquier agente local (`Codex`, `Antigravity`, `Claude`) o usuario humano consulta los 1.15M de pasajes en tiempo real dentro de su bucle de razonamiento. |
| **3. Calidad de Recuperación (`Recall@5` y Abstención)** | `Recall@5 >= 88.9%` y `Abstention = 100%` (calibrado en `JZ-033`), pero a costa de >8.5 s por consulta. | Mantener **`Recall@5 >= 88.9%`** y **`Abstention = 100.0%`** en `tests/eval_search_battery.py` al usar el pipeline *Coarse-to-Fine* (`bit[1024]` $\rightarrow$ `float32[1024]`). | Cero pérdida de precisión matemática gracias a que el ranking final sigue usando la distancia $L_2$ exacta `float32` sobre el pool de 250 candidatos. |
| **4. Ingesta Incremental de Nuevos Vectores (`brain.py`)** | El worker de embeddings inserta solo en `vec_chunks` (`float[1024]`). | Todo nuevo embedding insertado o reconciliado en `vec_chunks` se inserta atómicamente en `vec_chunks_bit` usando `vec_quantize_binary()`. | Sincronización perpetua entre la representación exacta (`float32`) y la representación comprimida (`bit[1024]`). |

---

## 3. Diseño Técnico Basado en Evidencia (Matryoshka / Binary Quantization + Re-scoring)

1. **Tabla Virtual Binaria en `brain.sqlite3`:**
   - `sqlite-vec v0.1.9` (instalado en el entorno) soporta nativamente `CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks_bit USING vec0(embedding_bit bit[1024])` y la función SQL `vec_quantize_binary(embedding)`.
   - Migración local, idempotente y reanudable (`ensure_binary_vec_index()`): puebla `vec_chunks_bit` proyectando `SELECT rowid, vec_quantize_binary(embedding) FROM vec_chunks` por lotes sin invocar a Ollama ni recalcular un solo embedding.
2. **Algoritmo de Recuperación en Dos Etapas (Coarse-to-Fine):**
   - **Etapa 1 (Pre-filtro Binario Hamming):** Cuantiza el vector de consulta con `vec_quantize_binary(?)` y recupera los `k_coarse = max(200, limit * 20)` candidatos más cercanos en `vec_chunks_bit` (148 MB en caché de páginas RAM $\rightarrow$ `< 120 ms`).
   - **Etapa 2 (Re-scoring Exacto Float32 L2):** Recupera por `PRIMARY KEY` (`c.id IN (...)`) los blobs `embedding` de esos `200..250` candidatos en `chunks`/`vec_chunks`, calcula `vec_distance_L2(embedding, ?)` exacto en $< 15\text{ ms}$, aplica el filtro `distance <= 1.15` y entrega los mejores `limit * 3` al motor RRF (`k=60`) manteniendo intactas todas las invariantes de `JZ-033`.
   - **Fallback transparente:** Si `vec_chunks_bit` aún no está poblada (p. ej. en un fixture pequeño o durante migración), cae automáticamente al scan clásico de `vec_chunks`.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Prohibido recalcular embeddings con Ollama o borrar `vec_chunks`:** La tabla original `vec_chunks` (`float[1024]`) y la columna `chunks.embedding` se conservan íntegras para el re-scoring exacto de la Etapa 2.
- **Respaldo previo obligatorio:** Antes de poblar `vec_chunks_bit` en `brain.sqlite3`, verificar espacio en disco y registrar el hash/estado de la base.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Índice Binario 100% Sincronizado):** `vec_chunks_bit` contiene exactamente `1,158,386` vectores `bit[1024]` de 128 bytes cada uno, coincidiendo 1:1 con `vec_chunks`, y el worker de `brain.py` mantiene ambas tablas sincronizadas en futuras ingestas.
- [x] **CA-2 (Aceleración >20x en `brain.search` Híbrido):** La etapa vectorial baja de `~9,285 ms` a `~326 ms` (>28x de aceleración), y la latencia total de `brain.search(query, mode="hybrid")` con embedding en caché baja a `< 350 ms`.
- [x] **CA-3 (Cero Degradación Científica en Benchmark):** Al ejecutar `python eval_search_battery.py` sobre las 50 consultas ground truth, el modo `hybrid` mantiene `Recall@5 = 91.1%` (41/45) y `Abstention = 100.0%`, actualizando `tests/search_eval_results.json` con las nuevas latencias sub-segundo (avg 0.61s con llamadas de embeddings en tiempo real).
- [x] **CA-4 (Suite Unitaria y de Contrato):** `tests/test_jz036_binary_vec_acceleration.py` valida la cuantización binaria, la equivalencia del re-scoring L2 float32, el fallback seguro y el presupuesto de latencia (4/4 pruebas pasando).
- [x] **CA-5 (Gobernanza BRÚJULA):** Mover ticket a `tickets/active/`, actualizar `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md`, `TASKS.md`, generar `audits/JZ-036-AUDITORIA.md` y `audits/JZ-036-SHA256.txt`, y pasar `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un chat nuevo)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-036` definido en `tickets/queued/JZ-036-aceleracion-vectorial-binaria-sub400ms.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md` y `tickets/queued/JZ-036-aceleracion-vectorial-binaria-sub400ms.md`. Lee en `brain.py` únicamente las funciones `_db` (líneas 80-145), el worker de embeddings (líneas 520-620) y `search` (líneas 820-1080). No abras archivos completos de más de 1,000 líneas.
2. [R] Razonamiento y medición Baseline:
   - Mide con `time.perf_counter()` en `%LOCALAPPDATA%\JardinZen\brain.sqlite3` el tiempo actual de la consulta KNN en `vec_chunks` (~8.5 s) frente al resto de etapas de `brain.search(mode="hybrid")`.
   - Comprueba con `sqlite-vec` la función `vec_quantize_binary(embedding)` y la tabla virtual `vec0(embedding_bit bit[1024])`.
3. [U/J] Implementación de Cuantización Binaria y Pipeline Coarse-to-Fine:
   - En `brain.py`: declara `CREATE VIRTUAL TABLE IF NOT EXISTS vec_chunks_bit USING vec0(embedding_bit bit[1024])` y crea la función idempotente y por lotes `sync_binary_vectors()` que puebla `vec_chunks_bit` desde `vec_chunks` usando `vec_quantize_binary(embedding)` sin llamar a Ollama.
   - Asegura que cuando el worker de `brain.py` inserte nuevos embeddings en `vec_chunks`, también inserte su versión `vec_quantize_binary` en `vec_chunks_bit`.
   - En `brain.search()`: implementa la recuperación vectorial en 2 etapas: (1) Pre-filtro Hamming en `vec_chunks_bit` con `k = max(200, limit * 20)` y `vec_quantize_binary(query_vec)`; (2) Re-scoring exacto de distancia L2 (`vec_distance_L2`) sobre los embeddings `float32` de esos candidatos, preservando el corte `distance <= 1.15` y todas las invariantes de abstención y confianza de `JZ-033`. Incluye fallback automático a `vec_chunks` si `vec_chunks_bit` no está sincronizada.
4. [V/L] Validación, migración y pruebas:
   - Ejecuta `sync_binary_vectors()` sobre `brain.sqlite3` y verifica que los 1,158,386 vectores queden indexados en `vec_chunks_bit`.
   - Crea y ejecuta `tests/test_jz036_binary_vec_acceleration.py`.
   - Ejecuta `python eval_search_battery.py` y verifica que la latencia híbrida baje de ~8.5 s a < 450 ms manteniendo `Recall@5 >= 88.9%` y `Abstention = 100%`.
   - Ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre BRÚJULA:
   - Mueve el ticket a `tickets/active/JZ-036-aceleracion-vectorial-binaria-sub400ms.md`, actualiza `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md` y `TASKS.md`.
   - Genera `audits/JZ-036-AUDITORIA.md` (con tabla Before vs After de latencias y Recall) y `audits/JZ-036-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, haz commit local y entrega el resumen de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`). Prohibido hacer push o iniciar el siguiente ticket.
```
