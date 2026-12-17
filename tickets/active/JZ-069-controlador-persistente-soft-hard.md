# JZ-069: Controlador Persistente Soft/Hard con Activación Independiente

- **Estado:** `PROPOSED`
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
