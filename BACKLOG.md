# BACKLOG — Cola Activa BRÚJULA AI OS Factory (v4.0)

> Los **46 tickets históricos completados (`JZ-017` a `JZ-061`)** están archivados con sus auditorías SHA-256 en `tickets/archived/` y `audits/`. Este archivo conserva únicamente trabajo abierto o en validación HIL (`<= 65` líneas).

## Trabajo Abierto: Hard-Harness suspendido y continuidad operativa (Propiedad de Alonso Alvarado)

- [~] **JZ-062 / P0 - SUSPENDIDO, NO CERRADO:** implementacion preservada y activacion experimental suspendida por autorizacion del propietario; `RUN-20261212-c12c3c57` permanece en S4 sin aprobacion. Validacion operativa residual y roadmap en la [ficha](tickets/active/JZ-062-hard-harness-ai-factory-v4.md).
- [ ] **JZ-063 / P1 ? Compactaci?n f?sica en fr?o:** `VACUUM INTO` sigue sin ejecutarse; tama?os y `quick_check` se registraron, pero beneficio/espacio reclamable no se confirm?. Requiere copia aislada y margen de recursos.
- [ ] **JZ-064 / P1 ? Recall sem?ntico:** JZ-033 lexical 45/45; evaluaci?n ?hybrid? tambi?n 45/45 bajo fallback lexical. Smoke real `semantic_vec` 1 consulta; bater?a vectorial independiente y cambios reranker/PageRank pendientes.
- [ ] **JZ-065 / P2 ? Chat Handler multimodal:** pendiente; excluido de esta misi?n seg?n instrucci?n expresa del propietario.
- [~] **JZ-066 / P2 ? TERRENO GardenSE:** endpoints loopback respondieron; comprobaci?n visual actual NO VERIFICADA (Edge bloqueado por aprobaci?n). Persistencia visual, reboot y recuperaci?n no certificados. [Ficha](tickets/active/JZ-066-terreno-gardense.md).
- [~] **JZ-067 / P0 ? Telegram Gateway:** supervisor/receptor RUNNING; API hab?a aceptado msg 24/25, pero DB observada sin recibos/jobs y offset 0, sin respuesta SAT-001-R3 demostrada. E2E y consentimiento humano pendientes. [Ficha](tickets/active/JZ-067-brujula-telegram-gateway.md).
- [~] **JZ-068 / P1 ? Windows provider launch y S4:** 18/19 pruebas repetidas pasan; Codex real falla con `UnauthorizedAccessException`/127 bajo token sandbox. Productive S4 diferido por JZ-062.
- [~] **JZ-069 / P1 ? Controlador Soft/Hard:** 24/24 pruebas aisladas candidate/Hard/preprod/controller PASS; Hard productivo suspendido. CLI/canales reales y aislamiento efectivo no certificados.
- [~] **JZ-070 / P1 ? Second Brain:** exclusi?n futura presente; ?ndice activo intacto y Quick Check PASS. B?squeda devolvi? `.jsonl` de sesiones; reparaci?n/recuperaci?n independiente y clasificaci?n de seis registros siguen pendientes.

## Hitos Diferidos del Jardín Digital

- [ ] **F2 (Migración física multi-TB):** snapshot por unidad y ACL explícita por raíz antes de autorizar orígenes fuera de `00_MACETA`.
- [ ] **OCR / CAD extendido:** extracción local opcional para PDFs escaneados y planos manteniendo retención conservadora en `REVIEW`.
- [ ] **Integración cloud gobernada:** políticas explícitas para archivos virtuales (`OneDrive` / `Google Drive`) bajo autorización separada.
- [ ] **Seguridad de almacenamiento:** cifrado de índices en volúmenes sin BitLocker y respaldo 3-2-1 automatizado.
