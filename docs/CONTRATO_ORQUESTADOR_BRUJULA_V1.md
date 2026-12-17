# Contrato Versionado Orquestador ↔ BRÚJULA (`v1.0`)

- **Ámbito:** Conecta un orquestador externo (`Brujula-AI-Orchestrator`, evaluando OpenClaw/Hermes) con el kernel determinista **BRÚJULA Hard Harness v4.0** y el ecosistema **GardenSE**.
- **Invariante principal:** El orquestador externo **no** duplica el kernel, **no** escribe directamente en `factory_state.sqlite3` ni `brain.sqlite3`, y **no** elude compuertas `S0..S8` ni `brujula_gate.py`.

## 1. Superficie CLI autorizada (`bf.cmd`)
- `bf preflight` → Diagnóstico de RAM, herramientas, SQLite y recuperación.
- `bf quota` → Estado de cuotas y selección frugal de modelo.
- `bf start --ticket <ID> --observed <...> --desired <...> --allow <path> [--auto-audit]` → Inicia corrida `S0..S5`.
- `bf handoff-pack <TICKET>` → Paquete L1 `< 4 KB` verificado por SHA-256.
- `bf approve <TICKET> --note <...>` → Exclusivo de HIL humana (bloqueado para agentes/orquestador).

## 2. Superficie MCP (`mcp_server.py`)
- Handshake NDJSON / `Content-Length` sobre `stdio`.
- Lectura paginada (`search_local_brain`, `open_code_window <= 80L`) y mutaciones auditadas bajo `S6_FRUGAL_EXECUTION`.

## 3. Reglas de Seguridad del Canal Telegram
- Un único receptor activo por `bot_token` (prohibido polling simultáneo).
- Whitelist estricta (`allowed_user_ids`), entradas marcadas como `UNTRUSTED_DATA`, sin acceso directo a shell.
