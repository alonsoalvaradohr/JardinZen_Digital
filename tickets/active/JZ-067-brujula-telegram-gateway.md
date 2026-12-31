# JZ-067: BRÚJULA Telegram Gateway (Multimodal + TTS + Ejecución Gobernada)

- **Estado:** `IN_PROGRESS` (Soft Harness; JZ-062 suspendido)
- **Prioridad:** `P0`
- **Propietario:** Alonso Alvarado Hernández
- **Rama:** `feat/jz-067-telegram-gateway`
- **Dependencias:** `JZ-040` (`brujula_telegram.py`), `JZ-062` (`brujula_factory.py`, `brujula_state.py`, `multimodal_bus`)

## Objetivo
Delegar una tarea real desde Telegram y entregar resultados auditados con PDF, voz contextual y enlaces. Distinguir aceptaci?n API de recepci?n humana; un diagn?stico no sustituye el resumen del trabajo.
- Ejecutar bajo Soft Harness mientras JZ-062 siga suspendido; Hard permanece no disponible.
Primer ticket productivo de aceptación de la AI Factory personal BRÚJULA v4.0:
2. **Gateway multimodal bidireccional:** Recibir texto, audio, fotografías y documentos; tratarlos como datos no confiables hasta su validación; construir un prompt conciso; generar una tarea ejecutable bajo BRÚJULA; y devolver el resultado mediante audio y artefactos (PDF, imágenes).

## Invariantes
- Autenticación exclusiva del propietario (`allowed_user_ids`), mínimo privilegio y aislamiento por proyecto.
- Telegram no constituye acceso directo a shell ni autoridad para modificar el kernel.
- Persistencia durable (`multimodal_bus` en `factory_state.sqlite3`), checkpoints, idempotencia, watchdog y recuperación.
- Failover y reintentos exponenciales acotados ante fallos transitorios.
- Fail-safe y fail-closed ante incertidumbre, permisos inválidos o integridad comprometida.
- Credenciales protegidas en `%LOCALAPPDATA%\JardinZen\telegram_config.json` (nunca en Git, prompts o logs).

## Avance R16 (2026-12-18)
- `Brujula-AI-Orchestrator` reforzado con `win_process.py` (`CREATE_NO_WINDOW`, Win32 64-bit `HANDLE`), candado kernel `msvcrt.locking` en `supervisor_watchdog.py`, Codex CLI por STDIN (`-`), ruta PDF alineada con TERRENO, UTF-8 extremo a extremo y `recovery_engine.py` L0–L4 (`42/42 PASS`).
- Invitación SAT-001-R3 enviada al chat privado autorizado (`text_message_id=24`, `voice_message_id=25`); recepción humana y `/audit <nonce>` en estado `HIL_PENDING`. Certificación 8h `DUR-b6c49228816a` preservada en `RUNNING`.
