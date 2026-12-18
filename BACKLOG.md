# BACKLOG — Cola Activa BRÚJULA AI OS Factory (v4.0)

> Los **46 tickets históricos completados (`JZ-017` a `JZ-061`)** están archivados con sus auditorías SHA-256 en `tickets/archived/` y `audits/`. Este archivo conserva únicamente trabajo abierto o en validación HIL (`<= 65` líneas).

## Trabajo Abierto: Hard-Harness suspendido y continuidad operativa (Propiedad de Alonso Alvarado)

- [~] **JZ-062 / P0 - SUSPENDIDO, NO CERRADO:** implementacion preservada y activacion experimental suspendida por autorizacion del propietario; `RUN-20261212-c12c3c57` permanece en S4 sin aprobacion. Validacion operativa residual y roadmap en la [ficha](tickets/active/JZ-062-hard-harness-ai-factory-v4.md).
- [ ] **JZ-063 / P1 — Compactación física en frío (`VACUUM INTO`) de `brain.sqlite3`:** reclamar en disco los ~4 GB de páginas SQLite liberadas por la purga de `JZ-062` cuando el escritorio esté libre de cargas CAD.
- [ ] **JZ-064 / P1 — Reranker Cross-Encoder en CPU (`int8`, `0 MB VRAM`) + Expansión 1-salto PageRank + Golden Set (`evals/`):** elevar `Recall@5` a `>= 95%` sin consumir VRAM de la RTX 4060.
- [ ] **JZ-065 / P2 — Chatbot-Terminal Multimodal en Telegram sobre `multimodal_bus`:** conectar notas de voz (STT), fotos, ejecución remota `bf` y respuestas de audio (TTS) sobre la tabla `multimodal_bus` ya cimentada en `factory_state.sqlite3`.
- [~] **JZ-066 / P2 — TERRENO GardenSE:** Cytoscape.js enredadera orgánica 7 capas, inspector lateral, workflows (`Validar`/`Simular`/`Aplicar`/`Rollback`), `resource_manager.py`, protección CSRF y Edge E2E `PASS` (`scratch/terreno-r16-*.png`). Reboot pendiente. [Ficha](tickets/active/JZ-066-terreno-gardense.md).
- [~] **JZ-067 / P0 — Telegram Gateway:** supervisor R16 `RUNNING`, UTF-8/PDF/voz alineados, Codex STDIN, `recovery_engine.py` L0–L4, `42/42` pruebas `PASS`. Invitación SAT-001-R3 enviada (`msg=24/25`); falta nonce entrante y confirmación humana (`HIL_PENDING`). [Ficha](tickets/active/JZ-067-brujula-telegram-gateway.md).
- [~] **JZ-068 / P1 ? Windows provider launch y recuperaci?n S4:** 17/17 regresiones PASS; continuar S4 productivo difiere mientras JZ-062 siga suspendido. [Ficha](tickets/active/JZ-068-windows-provider-launch-and-s4-resume.md).
- [~] **JZ-069 / P1 ? Controlador Soft/Hard:** pruebas 7/7; Soft permitido. Hard sigue bloqueado por suspensi?n JZ-062. [Ficha](tickets/active/JZ-069-controlador-persistente-soft-hard.md).
- [~] **JZ-070 / P1 ? Second Brain:** exclusi?n futura de sesiones a?adida; ?ndice operativo intacto. Reparaci?n sobre copia y recuperaci?n a?n pendientes. [Ficha](tickets/active/JZ-070-brain-session-exclusion-recovery.md).

## Hitos Diferidos del Jardín Digital

- [ ] **F2 (Migración física multi-TB):** snapshot por unidad y ACL explícita por raíz antes de autorizar orígenes fuera de `00_MACETA`.
- [ ] **OCR / CAD extendido:** extracción local opcional para PDFs escaneados y planos manteniendo retención conservadora en `REVIEW`.
- [ ] **Integración cloud gobernada:** políticas explícitas para archivos virtuales (`OneDrive` / `Google Drive`) bajo autorización separada.
- [ ] **Seguridad de almacenamiento:** cifrado de índices en volúmenes sin BitLocker y respaldo 3-2-1 automatizado.
