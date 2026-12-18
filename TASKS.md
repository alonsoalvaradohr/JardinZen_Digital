# TASKS — Cola Ejecutable BRÚJULA

Un ticket activo por corrida (`S0 -> S8`). El historial cerrado (`JZ-017`..`JZ-061`) reside en `tickets/archived/`.

## Secuencia Actual (v4.0)

- [~] **JZ-062 - SUSPENDIDO POR EL PROPIETARIO, ABIERTO:** implementacion preservada; activacion experimental suspendida en el alcance autorizado. Validacion residual (Herdr, cuota AGY, disponibilidad Claude) y roadmap en la [ficha](tickets/active/JZ-062-hard-harness-ai-factory-v4.md).
- [ ] **JZ-063** Compactación física offline (`VACUUM INTO` en `E:\`) para recuperar espacio en disco de `brain.sqlite3`.
- [ ] **JZ-064** Reranker local en CPU (`0 MB VRAM`) + expansión PageRank + batería `golden.jsonl`.
- [ ] **JZ-065** Adaptador multimodal Telegram (audio/voz/fotos/terminal remota) sobre `multimodal_bus`.
- [~] **JZ-066** TERRENO Visual (Cytoscape.js 7 capas, workflows, `resource_manager.py`, CSRF) Edge E2E `PASS`, 0 ventanas emergentes; reboot pendiente. [Ficha](tickets/active/JZ-066-terreno-gardense.md).
- [~] **JZ-067** Orchestrator R16 (`42/42` PASS, L0–L4, Codex STDIN, UTF-8/PDF/voz); invitación SAT-001-R3 enviada (`msg=24/25`), nonce y confirmación humana `HIL_PENDING`. [Ficha](tickets/active/JZ-067-brujula-telegram-gateway.md).
- [~] **JZ-068** Wrappers Windows y S4: regresi?n 17/17; corrida productiva difiere por suspensi?n JZ-062. [Ficha](tickets/active/JZ-068-windows-provider-launch-and-s4-resume.md).
- [~] **JZ-069** Controlador probado 7/7; Soft disponible y Hard bloqueado por JZ-062. [Ficha](tickets/active/JZ-069-controlador-persistente-soft-hard.md).
- [~] **JZ-070** Exclusi?n futura a?adida y 9/9 pruebas; ?ndice operativo no modificado. [Ficha](tickets/active/JZ-070-brain-session-exclusion-recovery.md).

## Hitos Base del Producto (Verificados)

- [x] **F0 / F0.1** Macetas `00_MACETA`, jardín `%USERPROFILE%\JardinZen` y estado vivo en `%LOCALAPPDATA%\JardinZen`.
- [x] **F1 / F1.1 / F1.2** Ollama local (`qwen2.5:3b`, `qwen3-embedding:0.6b`), lotes `<= 30`, respaldo y verificación SHA-256.
- [x] **F2 (Simbólica)** Grafo AST multi-lenguaje y PageRank (`JZ-038`); migración física multi-TB diferida hasta autorización.
- [x] **F3** Tareas programadas `JardinZen_Jardinero` (`60m`) y `JardinZen_Visor` (`AtLogOn`) activas sin duplicidad.
- [x] **F4** Búsqueda híbrida RRF + aceleración binaria `bit[1024]` (`Recall@5 = 91.1%`, abstención `100%`).
