# Auditoría JZ-027 — Macetero contextual, propuestas y aprendizaje gobernado

**Fecha:** 2026-11-13  
**Ticket:** JZ-027  
**Estado:** COMPLETO / VERIFICADO  
**Gobernanza:** CRAIA v1.0 / AGENTS.md v1.0 (Reglas 1–12, 13, 14, 15, 16)  

---

## 1. Alcance y Contexto de la Operación

El ticket **JZ-027** implementó la propuesta contextual de clasificación y trasplante gobernado sobre el macetero (`00_MACETA`), apoyándose en el contrato del Segundo Cerebro (`brain.search` de JZ-024 / JZ-026), árboles confirmados en el jardín y feedback humano histórico persistido.

### Límites estrictos respetados:
- **Entradas autorizadas:** Únicamente `E:\alons\Downloads\00_MACETA` y `E:\alons\Desktop\00_MACETA`.
- **Destino canónico:** Estrictamente bajo `%USERPROFILE%\JardinZen` (`garden_root`). Se bloqueó y prohibió cualquier destino fuera de la raíz del jardín.
- **Incertidumbre (< 0.85):** Retención obligatoria en la maceta física y registro en `decisions` con estado `REVIEW`, propuesta estructurada y evidencia legible.
- **No conjetura del LLM:** La confianza del modelo Ollama local no es criterio suficiente; se calibra con coincidencias en árboles del jardín, búsqueda en el Second Brain y feedback humano previo.
- **Seguridad física:** Transacciones atómicas con copia de respaldo verificada (`moves(backup)`), SHA-256 pre/post movimiento y rollback (`undo`) probado que restaura el origen intacto sin borrar el destino.
- **Aprendizaje:** Decisiones humanas (`approve`, `correct`, `keep`, `dismiss`, `retry`) guardadas con payload durable en `decision_history(feedback_payload, chosen_destination)`.

---

## 2. Auditoría Previa de Estado y Bases de Datos

Antes de realizar modificaciones al código y esquemas, se realizó un snapshot íntegro verificado:
1. **Backups SQLite de seguridad:**
   - `C:\Users\alons\AppData\Local\JardinZen\backups\index-JZ027-pre-20261113-163655.sqlite3` (`PRAGMA integrity_check` -> `ok`).
   - `C:\Users\alons\AppData\Local\JardinZen\backups\propuestas-JZ027-pre-20261113-163659.sqlite3` (`PRAGMA integrity_check` -> `ok`).
2. **Estado de macetas reales:**
   - `Downloads\00_MACETA`: 46 elementos (PDFs, ZIPs, 3MF, gcode, JPG/PNG, `_ARCHIVE`).
   - `Desktop\00_MACETA`: 8 elementos (ZIPs, PNG, Temp, MP4, JPEG).
   - Ninguna maceta física real fue movida ni alterada en este pase sin revisión previa.
3. **Árboles confirmados en el jardín:**
   - 22 combinaciones distintas `domain/project` en la tabla `docs` de `index.sqlite3`.

---

## 3. Modificaciones de Esquema y Componentes

### 3.1 Esquema SQLite (`index.sqlite3` y `propuestas.sqlite3`)
- `decisions`: incorporadas columnas `proposed_name`, `feedback_data`, `context_evidence`.
- `decision_history`: incorporadas columnas `feedback_payload`, `chosen_destination`.
- `proposals` (`propuestas.sqlite3`): actualizadas 144 filas históricas con extensiones a `REVIEW_BLOCKED_EXTERNAL_ROOT`, garantizando que ninguna apunte fuera de `garden_root`.

### 3.2 Tubería de Clasificación (`jardinero.py`)
- Implementada la función `get_contextual_proposal(src, sample, rt, cfg, db)`:
  1. Extrae tokens de nombre y consulta árboles confirmados en el jardín (`docs`).
  2. Consulta historial de feedback humano previo (`decision_history`) por similitud de tokens.
  3. Ejecuta búsqueda híbrida en el Segundo Cerebro (`brain.search(query, limit=4, mode='hybrid')`).
  4. Consulta modelo local Ollama (`qwen2.5:3b`) inyectando evidencia del Segundo Cerebro.
  5. Calibra la confianza evitando conjeturas aisladas del modelo.
  6. Construye ruta canónica estricta: `%USERPROFILE%\JardinZen\<domain>\<project>\<date_key>\<stem>\<proposed_name>`.
- Actualizado el flujo de ejecución `run()`:
  - Integra `get_contextual_proposal`.
  - Retiene en maceta y registra en `decisions` (`REVIEW`) ante confianza < 0.85 o formatos sin texto.
  - Añadidos comandos CLI `--command review-queue` y `--command feedback-history`.
- Enriquecido `update_decision_action()` y `visor.py`:
  - Recibe y persiste `feedback_payload` estructurado (procedencia, acción, notas, destino elegido).

---

## 4. Evidencia de Pruebas y Verificación

### 4.1 Pruebas Unitarias Nuevas (`tests/test_jz027_macetero.py`)
Cinco pruebas ejecutadas en entorno aislado (temporales sintéticos):
1. `test_schema_migration_columns_exist`: Verifica columnas en `decisions` y `decision_history` -> **PASS**.
2. `test_contextual_proposal_canonical_path_under_garden`: Valida ruta canónica normalizada estrictamente bajo `garden_root` -> **PASS**.
3. `test_low_confidence_retained_in_pot`: Elemento ambiguo retenido en maceta física con status `REVIEW` -> **PASS**.
4. `test_atomic_approval_and_undo_restores_origin`: Trasplante con backup, hashes verificados y `undo` que restaura el origen íntegro -> **PASS**.
5. `test_durable_human_feedback_influences_future_proposals`: Feedback guardado influye en propuestas subsecuentes -> **PASS**.

Resultado: **5/5 PASS (69.9s)**.

### 4.2 Suite Completa de Regresión
- Ejecutada con `python -m unittest discover tests`.
- Total: **19 pruebas ejecutadas, 0 errores, 0 fallos** (`OK`).

---

## 5. Hashes SHA-256 de Artefactos Modificados

| Artefacto | SHA-256 |
|---|---|
| `jardinero.py` | `b543063d75075a28550516b8c6cde0acedde9d39f764ae34c98e2e685ab65e44` |
| `propuestas.py` | `e45d169201b7ed76347259dbebac4b88f8eae5434ae08220a62bbfb7122c9d7b` |
| `visor.py` | `c18f9803295c7733b26be9735045e908779df9158d1454a6c8d6a2d4875f8a17` |
| `tests/test_jz027_macetero.py` | `6bdca5e450d7e8357788b31499ee0256f1b805989c49702b8f9622b5bfa0589f` |
| `tickets/active/JZ-027-macetero-clasificacion-aprendizaje.md` | `242389db440b015ac935297458080aba37998c4e03ec2f198214ac44bfcc4220` |
| `BACKLOG.md` | `58bf602e5c18a95536e79492b58fb4785b0dfcfcce4eeb101c57de395543b63e` |

---

## 6. Handoff

- **Ticket cerrado:** JZ-027.
- **Siguiente ticket en cola:** **JZ-028 — Harness BRÚJULA para agentes** (protocolo MCP/skill e iteración local → web opcional → local, cambios atómicos, verificación, trazabilidad y commit).
- **Restricción:** No se ha iniciado JZ-028 ni JZ-029 en este chat.
