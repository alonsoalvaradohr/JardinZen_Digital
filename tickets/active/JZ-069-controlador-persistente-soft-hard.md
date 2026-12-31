# JZ-069: Controlador Persistente Soft/Hard con Activación Independiente

- **Estado:** `IN_PROGRESS`
- **Prioridad:** `P1`
- **Dependencias:** `JZ-062`, `JZ-066`, `JZ-068`

## Objetivo
Desacoplar la activación global del Hard Harness mediante un controlador persistente con cuatro modos operativos, composición encadenada y configuración global/por proyecto, integrable mediante toggles en GardenSE (`visor.html`).

## Modos Operativos
1. `READ_ONLY`: Solo consulta e inspección; bloqueo de mutaciones.
2. `SOFT`: Flujo ágil con higiene `JZ-030` y protecciones nativas.
3. `HARD_LOCAL`: Compuertas `brujula_gate.py` locales sin auditoría externa obligatoria.
4. `HARD_FACTORY`: Secuencia completa `S0..S8` con auditoría adversarial multi-proveedor y HIL.

## Invariantes
- Activación independiente por proyecto (`%LOCALAPPDATA%\JardinZen\controller_config.json`) con estado efectivo observable.
- Composición encadenada sin eludir interlocks fundamentales (`STOP`, `allowed_paths`, anti-auto-aprobación `S7`).

## Implementación en curso (2026-12-16)
- `brujula_controller.py` persiste composición global/por proyecto y política de permisos separada en `%LOCALAPPDATA%\JardinZen`; registra cambios en `controller_audit.jsonl`.
- JZ-062 sigue suspendido. La composición solicitada `HARD` o `SOFT_THEN_HARD` se conserva, pero Hard efectivo se bloquea y el permiso efectivo vuelve a `READ_ONLY`.
- TERRENO en `visor.html` consume `/api/terreno/status` y `/api/terreno/controller`; expone estado, recursos observados, proveedores instalados, colas, tickets y corridas solo lectura.
- Regresión local: `tests.test_jz069_controller` (**7/7 PASS**); API HTTP y E2E real Edge verificados con captura; revisión adversarial externa de Codex A pendiente.
- `mcp_server.handle_ingest_change` aplica el permiso efectivo antes de cualquier mutación; `READ_ONLY` deniega cambios.
- Los modos efectivos son composición declarada por el controlador; Hard sigue sin estar activable por suspensión JZ-062.
- No se cierra el ticket, no se activa globalmente Hard y no se modifica `factory_state.sqlite3`.
