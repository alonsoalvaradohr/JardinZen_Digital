# TASKS — Secuencia CRAIA ejecutable

Un chat y un commit de implementación por ticket. No ejecutar el siguiente ticket dentro de la conversación anterior.

- [ ] **JZ-022** Cerrar/reconciliar RAW/RAG sin escanear desde cero. [Ticket](tickets/queued/JZ-022-cierre-reconciliacion-raw-rag.md)
- [ ] **JZ-023** Resolver bandeja y decisiones del macetero. [Ticket](tickets/queued/JZ-023-macetero-revision-y-gobernanza.md)
- [ ] **JZ-024** Investigar/implementar búsqueda local híbrida y herramienta CLI/MCP + skill. [Ticket](tickets/queued/JZ-024-busqueda-local-y-herramienta-nativa.md)
- [ ] **JZ-025** Arranque automático separado del macetero y dominio local probado. [Ticket](tickets/queued/JZ-025-daemon-y-dominio-local.md)
- [ ] Tras JZ-025, entregar los cuatro commits e informes CRAIA y esperar del usuario el alcance del ticket 5.

Las tareas F0–F6 de abajo son hitos de producto, no instrucciones para saltarse la secuencia JZ anterior.

- [ ] **F0** Iniciar `INICIAR.cmd`: resolver rutas oficiales Windows; crear macetas y jardín físicos, SQLite y `STATE.md`.
- [ ] **F0.1** Comprobar que el estado se persiste en `%LOCALAPPDATA%\JardinZen`.
- [ ] **F1** Detectar Ollama/instalar vía winget si falta; descargar `qwen2.5:3b` y `qwen3-embedding:0.6b` al equipo.
- [ ] **F1.1** Procesar primer lote de hasta 30 elementos de las macetas, sólo si el modelo existe; sin migración con clasificación incierta.
- [ ] **F1.2** Verificar SHA256 de cada movimiento y archivar respaldo e índice local.
- [ ] **F3** Instalar tarea Windows `JardinZen_Jardinero` cada 15 min, sin crear duplicados.
- [ ] **F2, diferida** Autorizar explícitamente otros orígenes y estrategia de respaldo por volumen antes de migrar legado multi-TB.
- [ ] **F4, diferida** Evaluación de 50 consultas y recuperación semántica `Recall@5`.

El sistema no presupone que exista `E:` ni modifica dispositivos ajenos al scope.
