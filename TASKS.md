# TASKS — Cola Ejecutable BRÚJULA

Un ticket activo por corrida (`S0 -> S8`). El historial cerrado (`JZ-017`..`JZ-061`) reside en `tickets/archived/`.

## Secuencia Actual (v4.0)

- [~] **JZ-062 - SUSPENDIDO POR EL PROPIETARIO, ABIERTO:** implementacion preservada; activacion experimental suspendida en el alcance autorizado. Validacion residual (Herdr, cuota AGY, disponibilidad Claude) y roadmap en la [ficha](tickets/active/JZ-062-hard-harness-ai-factory-v4.md).
- [ ] **JZ-063** Compactaci?n offline (`VACUUM INTO`): no ejecutada; falta beneficio/espacio demostrable y margen seguro.
- [ ] **JZ-064** Recall: 45/45 lexical; ?hybrid? 45/45 en fallback lexical; smoke vectorial real 1 consulta. Bater?a independiente vectorial, reranker y expansi?n PageRank pendientes.
- [ ] **JZ-065** Chat Handler multimodal: sin cambios; desarrollo excluido por instrucci?n del propietario.
- [~] **JZ-066** TERRENO: estado visual actual no verificado porque Edge requiere aprobaci?n; persistencia/reboot/recuperaci?n pendientes. [Ficha](tickets/active/JZ-066-terreno-gardense.md).
- [~] **JZ-067** Telegram: API acept? msg 24/25 hist?ricamente; sin recibo ni respuesta SAT-001-R3 en registros observados. Supervisor/receptor activos; E2E pendiente. [Ficha](tickets/active/JZ-067-brujula-telegram-gateway.md).
- [~] **JZ-068** Windows wrappers: 18/19 tests PASS; lanzamiento Codex denegado por ACL sandbox (127). S4 productivo difiere por JZ-062.
- [~] **JZ-069** Controlador: 24/24 fixtures aislados PASS; Hard productivo bloqueado por suspensi?n JZ-062.
- [~] **JZ-070** Exclusi?n futura instalada; ?ndice existente no reparado; quick_check PASS y `.jsonl` de agentes siguen recuperables desde b?squeda. [Ficha](tickets/active/JZ-070-brain-session-exclusion-recovery.md).

## Hitos Base del Producto (Verificados)

- [x] **F0 / F0.1** Macetas `00_MACETA`, jardín `%USERPROFILE%\JardinZen` y estado vivo en `%LOCALAPPDATA%\JardinZen`.
- [x] **F1 / F1.1 / F1.2** Ollama local (`qwen2.5:3b`, `qwen3-embedding:0.6b`), lotes `<= 30`, respaldo y verificación SHA-256.
- [x] **F2 (Simbólica)** Grafo AST multi-lenguaje y PageRank (`JZ-038`); migración física multi-TB diferida hasta autorización.
- [x] **F3** Tareas programadas `JardinZen_Jardinero` (`60m`) y `JardinZen_Visor` (`AtLogOn`) activas sin duplicidad.
- [~] **F4** JZ-033 Recall@5 lexical 45/45, abstenci?n 5/5; ?hybrid? eval ejecutada bajo fallback lexical. Vectorial solo smoke de una consulta; no certifica >=95% vector.
