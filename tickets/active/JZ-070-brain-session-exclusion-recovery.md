# JZ-070 — Exclusión y recuperación del índice Second Brain

- **Estado:** `IN_PROGRESS`
- **Prioridad:** `P1`
- **Alcance:** impedir indexación de sesiones/logs de agentes; validar reparación sobre copia; preservar índice operativo.

## Diagnóstico

- El respaldo de `brain.sqlite3` pasó `PRAGMA quick_check` y tiene manifiesto SHA-256 en `%LOCALAPPDATA%\JardinZen\backups\R01R15-brain-index-20261218`.
- En metadatos del respaldo hay 21 documentos `.jsonl`; 15 rutas contienen el directorio `Codex_Sesiones`. Sus cuerpos no se abrieron ni imprimieron.
- Se agregaron `codex_sesiones`, `agent_sessions` y `session_logs` a `SKIP_PARTS`; pruebas `test_brain_recovery` pasan 9/9.
- No se borraron filas ni se modificó el índice operativo. Los seis JSONL restantes requieren clasificación por metadatos antes de cualquier remoción.

## Aceptación pendiente

- [x] Exclusión aplicada a corridas futuras y validada con rutas de prueba.
- [x] Respaldo recuperable verificado sin tocar la base activa.
- [ ] Crear copia de validación aislada y demostrar apertura/consulta tras reparación.
- [ ] Revisar los seis documentos restantes por metadatos, sin exponer contenido sensible.
- [ ] Ejecutar reparación gobernada del índice operativo, con manifiesto SHA-256 previo y posterior.
