# TASKS — Secuencia CRAIA ejecutable

Un chat y un commit de implementación por ticket. No ejecutar el siguiente ticket dentro de la conversación anterior.

- [x] **JZ-022** Cerrar/reconciliar RAW/RAG sin escanear desde cero. [Ticket](tickets/active/JZ-022-cierre-reconciliacion-raw-rag.md)
- [x] **JZ-023** Resolver bandeja y decisiones del macetero. [Ticket](tickets/active/JZ-023-macetero-revision-y-gobernanza.md)
- [x] **JZ-024** Investigar/implementar búsqueda local híbrida y herramienta CLI/MCP + skill. [Ticket](tickets/active/JZ-024-busqueda-local-y-herramienta-nativa.md)
- [x] **JZ-025** Arranque automático separado del macetero y dominio local probado. [Ticket](tickets/active/JZ-025-daemon-y-dominio-local.md)
- [x] **JZ-026** Segundo cerebro: conciliación y cobertura real del equipo. [Ticket](tickets/active/JZ-026-second-brain-corpus-integral.md)
- [x] **JZ-027** Macetero: clasificación contextual, propuestas y aprendizaje gobernado. [Ticket](tickets/active/JZ-027-macetero-clasificacion-aprendizaje.md)
- [x] **JZ-028** Harness BRÚJULA para agentes locales. [Ticket](tickets/active/JZ-028-harness-brujula-agentes.md)
- [x] **JZ-029** JardinZen disponible al iniciar sesión con alias local y frontend visual. [Ticket](tickets/active/JZ-029-visor-autostart-alias.md)
- [x] **JZ-030** BRÚJULA: higiene, clasificación y gobernanza continua del repositorio. [Ticket](tickets/active/JZ-030-harness-higiene-repositorio.md)
- [x] **JZ-031** Visor: reparar carga de datos, trazabilidad y estados visibles. [Ticket](tickets/active/JZ-031-visor-datos-y-cargadores.md)
- [x] **JZ-032** Cimentación P0: unificación ontológica de árboles reales, contratos MCP BRÚJULA e invariantes inter-base. [Ticket](tickets/active/JZ-032-cimentacion-ontologia-y-contratos.md)
- [x] **JZ-033** Calidad real en búsqueda híbrida (RRF), calibración de abstención semántica y benchmark honest-to-goal. [Ticket](tickets/active/JZ-033-busqueda-hibrida-y-benchmark-real.md)
- [x] **JZ-034** Eficiencia y rendimiento: eliminación de full-table scans en RAW/Brain y desacople de I/O en visor y jardinero. [Ticket](tickets/active/JZ-034-eficiencia-raw-busqueda-y-visor.md)
- [x] **JZ-035** Resolución del cuello de botella en el macetero: extracción estructural no-textual, consenso de carpetas y consolidación JZ-017. [Ticket](tickets/active/JZ-035-macetero-extraccion-estructural-y-consenso.md) · [Auditoría](audits/JZ-035-AUDITORIA.md)
- [x] **JZ-036** Aceleración vectorial binaria (`bit[1024]`) y recuperación Coarse-to-Fine sub-400ms en `brain.py`. [Ticket](tickets/active/JZ-036-aceleracion-vectorial-binaria-sub400ms.md) · [Auditoría](audits/JZ-036-AUDITORIA.md)
- [x] **JZ-037** Migración del harness a BRÚJULA: memoria paginada, handoff de 5 líneas y primitivas ACI en MCP (`v3.0`). [Ticket](tickets/active/JZ-037-memoria-paginada-y-harness-brujula-aci.md) · [Auditoría](audits/JZ-037-AUDITORIA.md)
- [x] **JZ-038** Grafo simbólico multi-lenguaje (`AST` / `#include` / `imports` / `links`) y localizador PageRank (`Fase F2`). [Ticket](tickets/active/JZ-038-grafo-simbolico-multilenguaje-f2.md) · [Auditoría](audits/JZ-038-AUDITORIA.md)
- [x] **JZ-039** Cierre definitivo de `JZ-017`: unificación de `propuestas.py` con la cascada multi-señal de 5 niveles y consenso por carpeta. [Ticket](tickets/active/JZ-039-cierre-real-tuberia-clasificadora-jz017.md) · [Auditoría](audits/JZ-039-AUDITORIA.md)
- [x] **JZ-040** Pasarela remota Telegram HITL (`Human-in-the-Loop`) y despachador móvil BRÚJULA (`brujula_telegram.py`). [Ticket](tickets/active/JZ-040-pasarela-telegram-hitl-y-despacho-remoto.md) · [Auditoría](audits/JZ-040-AUDITORIA.md)
- [x] **JZ-041** Scheduler de tensores GPU (`RTX 4060 8GB`) y compuertas físicas (`n0` + `preflight` + auditor SRAM Mega). [Ticket](tickets/active/JZ-041-scheduler-tensores-gpu-y-compuertas-fisicas.md) · [Auditoría](audits/JZ-041-AUDITORIA.md)

Las tareas F0–F6 de abajo son hitos de producto, no instrucciones para saltarse la secuencia JZ anterior.

- [x] **F0** Iniciar `INICIAR.cmd`: resolver rutas oficiales Windows; crear macetas y jardín físicos, SQLite y `STATE.md`.
- [x] **F0.1** Comprobar que el estado se persiste en `%LOCALAPPDATA%\JardinZen`.
- [x] **F1** Detectar Ollama/instalar vía winget si falta; descargar `qwen2.5:3b` y `qwen3-embedding:0.6b` al equipo.
- [x] **F1.1** Procesar primer lote de hasta 30 elementos de las macetas, sólo si el modelo existe; sin migración con clasificación incierta.
- [x] **F1.2** Verificar SHA256 de cada movimiento y archivar respaldo e índice local.
- [x] **F3** Instalar tarea Windows `JardinZen_Jardinero` cada 60 min (y `JardinZen_Visor` al iniciar sesión), sin crear duplicados.
- [ ] **F2, diferida** Autorizar explícitamente otros orígenes y estrategia de respaldo por volumen antes de migrar legado multi-TB.
- [x] **F4, ejecutada en JZ-024/JZ-026** Evaluación de 50 consultas y recuperación semántica/híbrida (`Recall@5` = 88.9%, abstención = 100%).

El sistema no presupone que exista `E:` en una instalación nueva ni modifica dispositivos ajenos al scope autorizado.
