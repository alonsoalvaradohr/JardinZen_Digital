# Auditoría JZ-023 — Macetero: revisión y gobernanza

**Fecha:** 2026-11-13  
**Ticket:** JZ-023 (P0)  
**Alcance:** Hacer visible y resoluble la cola REVIEW de `00_MACETA` en visor y backend, explicar evidencia/motivo, permitir acciones trazables (`approve`, `correct`, `keep`, `dismiss`, `retry`) y demostrar movimientos físicos seguros con SHA-256 verificado y rollback.

## 1. Evidencia inicial y reconciliación

- **Decisiones en base de datos (`index.sqlite3`):** Se encontraron 47 registros `REVIEW` persistidos en SQLite (46 presentes físicamente en disco y 1 archivo ausente `zenital_20261111_121948_0041.jpg`).
- **Desglose categorizado de la cola REVIEW (47 elementos):**
  - **42 elementos sin texto extraíble (`no_extractable`):** 24 imágenes JPEG/JPG (`zenital_*.jpg`, `WhatsApp Image*.jpeg`), 10 archivos comprimidos ZIP (`061126.zip`, `202610_Compras amazon.zip`, etc.), 2 capturas de pantalla PNG, 2 modelos 3D (`.3mf`), 1 archivo GCODE de impresión 3D, 1 video MP4 (`Video resumen.mp4`) y 2 zips adicionales.
  - **3 carpetas en revisión (`review`):** `202610_Compras amazon`, `Video resumen`, `SCAN_061126`.
  - **1 elemento con confianza insuficiente (`low_confidence`):** `2026-11-10_informe-mensual_oct-nov.pdf` (confianza 0.03 < 0.85).
  - **1 elemento ausente del disco (`missing`):** `zenital_20261111_121948_0041.jpg`.
- **Elementos adicionales en macetas retenidos bajo políticas conservadoras (9 elementos):**
  - **5 sensibles (`sensitive`):** Detectados con `PRIVATE_PATTERN` (cédulas/identificaciones personales en contratos y pagarés LABOT/Fundación UCR y propuesta de servicios).
  - **4 árboles no seguros (`unsafe_tree`):** Carpetas que contienen `.git` (`_ARCHIVE`), archivos protegidos de firmware/bancos (`Temp`), o carpetas de sistema (`USB Drive`).

## 2. Cambios implementados

1. **Backend (`jardinero.py`):**
   - Corrección de evaluación de rutas bloqueadas en `denied()` y `safe_tree()`: se evalúa respecto a la raíz de la maceta autorizada para evitar falsos positivos con carpetas del sistema.
   - Extensión del esquema de base de datos `decisions`:
     - Campos agregados: `human_reason`, `category`, `evidence`, `proposed_domain`, `proposed_project`, `proposed_destination`, `confidence`, `sample_preview`, `user_action`, `action_notes`, `action_at`.
     - Nueva tabla de auditoría duradera: `decision_history` (rastrea cada acción ejecutada, motivo, destino y marca temporal).
   - Función `get_review_queue(rt, cfg)`: reconcilia la cola total sin depender del último lote y clasifica elementos en maceta.
   - Función `update_decision_action(rt, src, action, ...)`: ejecuta acciones de gobernanza auditadas (`approve`, `correct`, `keep`, `dismiss`, `retry`) garantizando integridad SHA-256 previa/posterior y backup de recuperación.

2. **Servicio y Visor Web (`visor.py` y `visor.html`):**
   - Endpoints incorporados: `GET /api/reviews/queue` y `POST /api/reviews/action`.
   - Reconciliación en `/api/overview` de la cola total de revisiones.
   - Panel de gobernanza en la interfaz web con filtrado por categorías, vista detallada de motivo/evidencia y controles interactivos para las 5 acciones de revisión.

3. **Pruebas de verificación (`tests/test_governance.py`):**
   - 4 pruebas unitarias que cubren:
     - Reconciliación de cola y categorías (`test_review_queue_reconciliation_and_categories`).
     - Acciones `keep` y `dismiss` con auditoría en historial (`test_governance_keep_and_dismiss`).
     - Acciones `correct` y `retry` con limpieza para reevaluación (`test_governance_correct_and_retry`).
     - Acción `approve` con trasplante físico real dentro de maceta, validación SHA-256 antes/después, journal en BD y demostración de rollback íntegro (`undo`).
   - Suite completa de 18 pruebas pasando exitosamente.

## 3. Límites respetados

- No se modificaron ni escanearon raíces fuera de las macetas autorizadas (`00_MACETA` en Descargas y Escritorio).
- No se modificaron repositorios Git ajenos ni archivos del sistema.
- Se mantuvieron intactos los respaldos y no se realizaron borrados irreversibles de datos.
- Handoff preparado para JZ-024 (Búsqueda local semántica/simbólica nativa).
