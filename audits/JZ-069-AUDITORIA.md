# JZ-069 — Revisión técnica interna (2026-12-16)

**Estado:** en curso; esta nota no es una auditoría adversarial independiente ni una autorización HIL.

## Alcance verificado
- Control global y por clave de proyecto: toggles Soft/Hard independientes, cuatro combinaciones, permisos separados y revisión persistente en `controller_config.json` / `controller_audit.jsonl` bajo estado local.
- Fail-closed: configuración JSON malformada y tipos inválidos se rechazan; Hard conserva el estado solicitado, pero su activación y los permisos Hard efectivos quedan bloqueados por la suspensión JZ-062.
- MCP: `ingest_change` consulta permiso efectivo antes de mutar; `READ_ONLY` deniega operaciones.
- TERRENO: GET de estado consulta catálogo de proyectos, proveedores, RAM, GPU/VRAM local, COM, colas/scheduler, tickets y corridas `factory_state.sqlite3` mediante `mode=ro`; POST guarda la configuración.

## Evidencia ejecutada
- `tests.test_jz069_controller`: **7/7 PASS**, incluida restauración ante fallo de escritura de auditoría.
- `tests.test_jz068_windows_provider_resume`: **17/17 PASS** (incluye `codex --version` real en Windows; ejecutado con acceso aprobado a AppData).
- JZ-062 Hard Harness: **6/6 PASS**; candidate E2E: **2/2 PASS**; maintenance: **4/4 PASS**; preprod: **3/3 PASS**; providers: **2/2 PASS** (estos tests incluyen fixtures aislados; no equivalen a corrida productiva).
- JZ-067 gateway: **3/3 PASS**.
- API loopback `/api/health` y `/api/terreno/status`: **HTTP 200 / status ok**, 10 corridas persistidas leídas en modo solo lectura; proyecto y scheduler desde fuentes locales existentes.
- E2E real Edge: navegación a TERRENO, selección/restauración de scope con **14 proyectos** del catálogo, toggle Hard, bloqueo por suspensión y restauración Soft; captura `scratch/terreno-e2e.png`.
- Logs locales recientes se muestran con campos acotados; la recuperación se presenta como bloqueada y no ejecuta ninguna transición.
- `python brujula_hygiene.py --check`: **0** sin clasificar, duplicados, links rotos, secretos, errores de sintaxis o contratos rotos.

## Hallazgos y límites
- JZ-062 permanece suspendido; no se ejecutó `brujula_factory`, no se avanzó la corrida productiva S4, no se aprobó S5/S7 y no se hizo commit.
- La búsqueda real del Second Brain recuperó un `.jsonl` de sesión de agente con `encrypted_content`, contrario a la regla de exclusión de logs. No se reproduce ni se elimina contenido. M09 queda abierto hasta respaldo y remediación gobernada.
- Codex/Agy/Ollama se reportan por presencia de ejecutable; no se infieren cuotas ni sesiones. Claude figura `MISSING_BINARY` en esta consola.
- TERRENO todavía no muestra sesiones vivas de agentes ni ofrece acciones de recuperación de corridas; no hay telemetría de cuotas. El E2E visual real quedó ejecutado y capturado; falta auditoría independiente de Codex A y completar esos criterios para cerrar JZ-066/JZ-069.
- No se comprobó recuperación con Telegram detenido ni una solicitud real del orquestador. No se certifican M10/M11.
