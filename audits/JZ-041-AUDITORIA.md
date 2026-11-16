# JZ-041 — Auditoría de Cierre de Scheduler de Tensores GPU y Compuertas Físicas

**Fecha:** 2026-11-15  
**Ticket:** [JZ-041](tickets/active/JZ-041-scheduler-tensores-gpu-y-compuertas-fisicas.md)  
**Estado:** completed · 100% verificado bajo arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`)  

---

## 1. Alcance y Objetivos Cumplidos

1. **Kernel AIOS Tensor Scheduler (`brain.py` y `jardinero.py`):**
   - Jerarquía de prioridades suave `P0 > P1 > P2`:
     * `P0`: Consultas interactivas CLI / herramientas MCP (`search_local_brain`, `ask_local_brain`).
     * `P1`: Visor web local y comandos directos de Telegram.
     * `P2`: Workers de fondo (embeddings continuos en `_embedding_worker` y clasificación en lotes en `jardinero.run`).
   - Preempción suave con cooldown de 15.0 segundos (`INTERACTIVE_COOLDOWN_SEC`): ante cualquier consulta interactiva, los bucles de fondo `P2` ceden de inmediato la GPU (`yield` / `sleep 0.5s`) en menos de 1 lote, garantizando latencia mínima para el usuario interactivo.
   - Perfilado y presupuesto real de VRAM en la NVIDIA GeForce RTX 4060 Laptop (8 GB GDDR6): `ollama_runtime()` y `tensor_scheduler_status()` reportan bytes en uso, bytes libres y porcentaje de utilización de VRAM.

2. **Script de Optimización de Tensores en Windows (`configurar_tensores_ollama.ps1`):**
   - Configura en el entorno de Usuario las variables de tensores de Ollama recomendadas:
     * `OLLAMA_FLASH_ATTENTION=1` (activa Flash Attention nativo en arquitectura Ada Lovelace).
     * `OLLAMA_KV_CACHE_TYPE=q8_0` (cuantización a 8-bit de la memoria de contexto KV, reduciendo ~50% de VRAM).
     * `OLLAMA_MAX_LOADED_MODELS=2` (mantiene simultáneamente en VRAM el embedding `qwen3-embedding:0.6b` y el LLM `qwen2.5:3b`).
   - Soporte para parámetros `-Check` (auditoría en modo solo lectura) y `-Rollback` (restauración/limpieza de variables).

3. **Compuertas Físicas Pre-Hardware Deterministas (`hardware_gates.py`):**
   - **Garantía Innegociable Zero-Movement:** Ninguna función abre descriptores de puerto serie (`COMx`), evitando pulsos DTR y auto-reset no deseado en placas Arduino Mega 2560.
   - `preflight_com_ports()`: Inspección pasiva vía `Win32_PnPEntity` WMI/CIM de puertos COM en Windows (identificando puertos de Mega y ESP32-C5).
   - `audit_avr_elf_sram()`: Auditor estricto de SRAM para binarios `.elf` de AVR (`.data` + `.bss`). Valida contra el tope duro de `4,423 bytes` (`54.0%` de los 8,192 B de ATmega2560) protegiendo el margen crítico de 30 bytes libres existentes en KinetiX H-Gantry; bloquea la compuerta ante excesos y lista el top-10 de símbolos en memoria RAM.
   - `run_n0_suite()`: Runner compacto para suites de pruebas en PC, persistiendo el log exhaustivo completo en `scratch/n0-latest.log` y devolviendo un resumen estructurado de máximo 5 líneas.

4. **Kit de Plantillas PowerShell y Herramienta MCP:**
   - Plantillas generadas en `docs/plantillas_brujula/hardware_gates/`:
     * `n0.ps1`: Ejecución de pruebas de PC con salida PASS/FAIL y cronómetro.
     * `preflight.ps1`: Comprobación pasiva de puertos USB/COM en <= 5 líneas.
     * `audit_mega_sram.ps1`: Inspección de SRAM frente al tope de 4,423 bytes.
   - Herramienta MCP `run_hardware_preflight` en `mcp_server.py` (`v3.0.0`) exponiendo las compuertas físicas a agentes locales.

5. **Monitoreo en Tiempo Real en Visor:**
   - `/api/health` (`visor.py`) y `overview()` enriquecidos con métricas de tensores y estado de puertos detectados en la mesa.
   - Barra de estado (`status-strip`) en `visor.html` visualizando en tiempo real la ventana de prioridad interactiva de tensores y la detección de hardware.

---

## 2. Evidencia de Pruebas Unitarias y Contratos

Batería ejecutada: `tests/test_jz041_tensor_scheduler_and_gates.py`
- `test_01_tensor_scheduler_preemption_p0_over_p2`: APROBADO (preempción suave verificada con timeout de 15s).
- `test_02_audit_avr_elf_sram_within_limit`: APROBADO (4,393 B procesados con margen de 30 B, estado APROBADO).
- `test_03_audit_avr_elf_sram_exceeding_hard_limit`: APROBADO (4,424 B bloqueados de inmediato por exceso de 1 B).
- `test_04_run_n0_suite_five_lines_and_scratch_log`: APROBADO (salida de <= 5 líneas y log exhaustivo guardado en `scratch/`).
- `test_05_preflight_com_ports_passive`: APROBADO (inspección pasiva sin apertura serie y garantía Zero DTR pulse).
- `test_06_mcp_hardware_preflight_tool`: APROBADO (herramienta MCP respondiendo con esquema estructurado).

Resultado: 6/6 tests completados exitosamente (1.061s).

---

## 3. Higiene Determinista del Repositorio (JZ-030)

- Registro de `hardware_gates.py` en `ROOT_CODE_FILES` de `brujula_hygiene.py`.
- Clasificación canónica de `configurar_tensores_ollama.ps1` como `tooling/lanzadores`.
- Clasificación de plantillas en `docs/plantillas_brujula/hardware_gates/` como `documentacion`.
- Ejecución de `python brujula_hygiene.py --check`:
  `[BRÚJULA Higiene JZ-030] modo=full estado=OK | archivos=147 | sin_clasificar=0 | duplicados=0 | links_rotos=0 | md_gobierno=0 | prohibidos=0 | secretos=0 | errores_sintaxis=0 | contratos_rotos=0`
