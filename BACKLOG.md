# BACKLOG — Sólo elementos no críticos para el primer jardín

- [x] **JZ-022 / P0 — Cierre verificable RAW/RAG:** reconciliar job 1 con los 1,158,386 chunks ya embebidos y cero pendientes; resolver el estado persistido `running/embedding`, revisar errores/omisiones, sin crear otro barrido. [Ticket activo](tickets/active/JZ-022-cierre-reconciliacion-raw-rag.md) · [Auditoría](audits/JZ-022-AUDITORIA.md).
- [x] **JZ-023 / P0 — Macetero gobernable:** hacer visible y resoluble la cola REVIEW; explicar evidencia y motivo, permitir corregir/reintentar/descartar de forma trazable, y demostrar movimientos correctos dentro de `00_MACETA`. [Ticket activo](tickets/active/JZ-023-macetero-revision-y-gobernanza.md) · [Auditoría](audits/JZ-023-AUDITORIA.md).
- [ ] **JZ-024 / P0 — Búsqueda local semántica/simbólica nativa:** investigar e implementar búsqueda híbrida explicable sobre RAW/FTS/vectores/grafo, con interfaz reutilizable por CLI/MCP y una skill local-first para Codex; evaluar contra consultas con respuestas conocidas. [Ticket en cola](tickets/queued/JZ-024-busqueda-local-y-herramienta-nativa.md).
- [ ] **JZ-025 / P1 — Arranque automático y dominio local:** añadir un arranque de visor separado del organizador de macetas, de una sola instancia y loopback; asignar un nombre corto probado en Windows. [Ticket en cola](tickets/queued/JZ-025-daemon-y-dominio-local.md).
- [x] **JZ-021 / P0 — Recuperación y rendimiento RAW/RAG:** backup íntegro creado; job 1 reanudado y finalizado; 2,918,993 filas recorridas, 1,158,386 chunks embebidos, cero pendientes; cierre verificado en JZ-022. [Ticket](tickets/active/JZ-021-recuperacion-y-rendimiento-raw-rag.md) · [Auditoría](audits/JZ-021-AUDITORIA.md).
- [x] **JZ-020 / P1 — README de producto:** portada completa, diferenciación de operaciones, quick start, privacidad, arquitectura y límites; sincroniza World Model/Roadmap. [Ticket](tickets/active/JZ-020-readme-presentacion-y-alcance.md).
- [x] **JZ-018 / P0 — Visor y World Model:** corregir el servicio obsoleto, validar controles, establecer Northstar/World Model y dejar commits/trazabilidad. [Ticket](tickets/active/JZ-018-visor-trazabilidad-y-world-model.md) · [Auditoría](audits/JZ-018-AUDITORIA.md).
- [x] **JZ-019 / P0 — Cerebro RAW/RAG local y ontología:** implementación y job reanudable activos; 13 árboles canónicos, 61 módulos y 36 arbustos de revisión. La ingesta total sigue en segundo plano; no asigna semánticamente ni trasplanta archivos. [Ticket](tickets/active/JZ-019-brain-local-raw-rag.md) · [Auditoría](audits/JZ-019-AUDITORIA.md).
- [ ] **JZ-017 / P0 — Clasificación semántica por ontología:** continuar extracción local por archivo, vinculación con árboles/arbustos/parcelas y evidencias. La entrega actual solo compara tokens de nombres contra proyectos y bloquea destinos; no cumple el objetivo de clasificación semántica. [Ticket](tickets/JZ-017-tuberia-clasificacion-contextual.md).

- [ ] **JZ-017 / F7 — Tubería clasificadora contextual:** inventario por archivo, cerebro Markdown + SQLite/FTS/vectores, vinculación jerárquica con árboles/proyectos conocidos, propuestas explicables y revisión en visor. Modo propuesta solamente; el ticket no autoriza raíces nuevas ni trasplantes. [Especificación](tickets/JZ-017-tuberia-clasificacion-contextual.md).

- [ ] F2: inventario/migración multi-TB con snapshot por conjunto, topología real de unidades y ACL por raíz.
- [ ] Extraer más contenido no textual (PDF escaneado/OCR, imágenes, CAD específicos); clasificaciones ambiguas permanecen intactas.
- [ ] F4: benchmarking `Recall@5` con 50 consultas acordadas y control de calidad de clasificación.
- [ ] Integración nube (OneDrive/Drive) con políticas de archivos virtuales y autorización separada.
- [ ] Re-evaluación ontológica y ajustes reversibles de colecciones ya migradas.
- [ ] Cifrado del índice en unidades sin BitLocker; controles de acceso avanzados y backup 3-2-1 global multi-TB.
