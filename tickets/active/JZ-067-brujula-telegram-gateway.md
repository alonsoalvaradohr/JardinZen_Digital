# JZ-067: BRÚJULA Telegram Gateway (Multimodal + TTS + Ejecución Gobernada)

- **Estado:** `IN_PROGRESS` (Workflow S0–S8)
- **Prioridad:** `P0`
- **Propietario:** Alonso Alvarado Hernández
- **Rama:** `feat/jz-067-telegram-gateway`
- **Dependencias:** `JZ-040` (`brujula_telegram.py`), `JZ-062` (`brujula_factory.py`, `brujula_state.py`, `multimodal_bus`)

## Objetivo
Primer ticket productivo de aceptación de la AI Factory personal BRÚJULA v4.0:
1. **Resultado observable inicial:** Enviar una nota de voz real en español (femenina, ligeramente andrógina, rápida y clara) al Telegram del propietario con el diagnóstico efectivo del sistema.
2. **Gateway multimodal bidireccional:** Recibir texto, audio, fotografías y documentos; tratarlos como datos no confiables hasta su validación; construir un prompt conciso; generar una tarea ejecutable bajo BRÚJULA; y devolver el resultado mediante audio y artefactos (PDF, imágenes).

## Invariantes
- Autenticación exclusiva del propietario (`allowed_user_ids`), mínimo privilegio y aislamiento por proyecto.
- Telegram no constituye acceso directo a shell ni autoridad para modificar el kernel.
- Persistencia durable (`multimodal_bus` en `factory_state.sqlite3`), checkpoints, idempotencia, watchdog y recuperación.
- Failover y reintentos exponenciales acotados ante fallos transitorios.
- Fail-safe y fail-closed ante incertidumbre, permisos inválidos o integridad comprometida.
- Credenciales protegidas en `%LOCALAPPDATA%\JardinZen\telegram_config.json` (nunca en Git, prompts o logs).
