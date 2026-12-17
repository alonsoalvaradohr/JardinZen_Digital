# BACKLOG — Cola Activa BRÚJULA AI OS Factory (v4.0)

> Los **46 tickets históricos completados (`JZ-017` a `JZ-061`)** están archivados con sus auditorías SHA-256 en `tickets/archived/` y `audits/`. Este archivo conserva únicamente trabajo abierto o en validación HIL (`<= 65` líneas).

## Trabajo Abierto: Hard-Harness suspendido y continuidad operativa (Propiedad de Alonso Alvarado)

- [~] **JZ-062 / P0 - SUSPENDIDO, NO CERRADO:** implementacion preservada y activacion experimental suspendida por autorizacion del propietario; `RUN-20261212-c12c3c57` permanece en S4 sin aprobacion. Validacion operativa residual y roadmap en la [ficha](tickets/active/JZ-062-hard-harness-ai-factory-v4.md).
- [ ] **JZ-063 / P1 — Compactación física en frío (`VACUUM INTO`) de `brain.sqlite3`:** reclamar en disco los ~4 GB de páginas SQLite liberadas por la purga de `JZ-062` cuando el escritorio esté libre de cargas CAD.
- [ ] **JZ-064 / P1 — Reranker Cross-Encoder en CPU (`int8`, `0 MB VRAM`) + Expansión 1-salto PageRank + Golden Set (`evals/`):** elevar `Recall@5` a `>= 95%` sin consumir VRAM de la RTX 4060.
- [ ] **JZ-065 / P2 — Chatbot-Terminal Multimodal en Telegram sobre `multimodal_bus`:** conectar notas de voz (STT), fotos, ejecución remota `bf` y respuestas de audio (TTS) sobre la tabla `multimodal_bus` ya cimentada en `factory_state.sqlite3`.
- [ ] **JZ-066 / P2 — Pestaña «Terreno» en Jardín Zen (`visor.html`):** observabilidad del kernel BRÚJULA (estados `S0..S8`, cuotas, RAM, corridas activas) y gestión autorizada de activación, suspensión y recuperación.
- [~] **JZ-067 / P0 — BRÚJULA Telegram Gateway (Multimodal + TTS + Ejecución Gobernada):** primer ticket productivo de aceptación de la AI Factory; extraído a `Brujula-AI-Orchestrator` bajo contrato v1.0. Ver [ficha](tickets/active/JZ-067-brujula-telegram-gateway.md).
- [ ] **JZ-069 / P1 — Controlador Persistente Soft/Hard:** activación independiente, 4 modos (`READ_ONLY`, `SOFT`, `HARD_LOCAL`, `HARD_FACTORY`), composición encadenada y toggles en GardenSE. Ver [ficha](tickets/active/JZ-069-controlador-persistente-soft-hard.md).

## Hitos Diferidos del Jardín Digital

- [ ] **F2 (Migración física multi-TB):** snapshot por unidad y ACL explícita por raíz antes de autorizar orígenes fuera de `00_MACETA`.
- [ ] **OCR / CAD extendido:** extracción local opcional para PDFs escaneados y planos manteniendo retención conservadora en `REVIEW`.
- [ ] **Integración cloud gobernada:** políticas explícitas para archivos virtuales (`OneDrive` / `Google Drive`) bajo autorización separada.
- [ ] **Seguridad de almacenamiento:** cifrado de índices en volúmenes sin BitLocker y respaldo 3-2-1 automatizado.
