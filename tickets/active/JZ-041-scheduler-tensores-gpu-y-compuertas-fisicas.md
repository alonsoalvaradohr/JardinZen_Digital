# JZ-041 — Scheduler de Tensores GPU (`RTX 4060 8GB`) y Compuertas Físicas (`n0` + `preflight` + Auditor SRAM Mega)

**Prioridad:** P1 · **Tipo:** Kernel AIOS (Tensor Scheduler) / Compuertas Físicas de Hardware (`KinetiX` / `LaBot`) · **Estado:** completed · **Regla BRÚJULA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md`)

Para cerrar el despliegue del **AI OS Factory autónomo, resiliente y escalable** en tu máquina (**AMD Ryzen 7 7840HS + 16 GB RAM + NVIDIA GeForce RTX 4060 Laptop GPU de 8 GB VRAM**), quedan dos fronteras críticas donde el mundo digital del agente choca con los límites físicos del hardware:
1. **La frontera de Tensores en tus 8 GB de VRAM (inspirado en el paper *AIOS: LLM Agent Operating System*, COLM 2024):** Cuando `JardinZen_Jardinero` o un job de fondo ejecuta inferencia/embeddings en Ollama al mismo tiempo que tú o un agente CLI lanzan una consulta interactiva (`search_local_brain`, `ask_local_brain`, comando de Telegram), ambos compiten por la cola de Ollama y por los 8 GB de VRAM. Además, sin `OLLAMA_FLASH_ATTENTION=1` ni `OLLAMA_KV_CACHE_TYPE=q8_0`, la caché KV en `fp16` desperdicia VRAM valiosa.
2. **La frontera Ciber-Física con el Robot (`KinetiX H-Gantry` / `CryoNode` — `Material-IA-CRAIA` H6 y `AGENTS-kinetix.md`):** Ir al robot es el paso más caro (20 min por carga no medida, 74 min perdidos ante una pantalla dañada, y **solo 30 bytes de SRAM libres** en el Arduino Mega sobre el tope de `4,423 B / 54.0%`). El arnés **BRÚJULA** debe proveer las compuertas deterministas (`n0`, `preflight` de puertos COM, auditor de SRAM `.elf` con `avr-nm` y cronómetro por placa `-Only`) como herramientas nativas y verificables.

---

## 2. Diagnóstico: Resultado Observado Hoy vs. Resultado Deseado y Esperado

| Dimensión | Qué veo hoy (Resultado actual / Riesgo físico) | Resultado Esperado (Métrica verificable) | Resultado Deseado (Valor en el AI OS BRÚJULA) |
|---|---|---|---|
| **1. Concurrencia y Presupuesto de Tensores en RTX 4060 (`brain.py`)** | `brain._ollama()` lanza peticiones HTTP sin coordinación de prioridad entre lotes de fondo (`P2`) y consultas interactivas (`P0`/`P1`), ni gestiona perfiles de VRAM en los 8 GB de la RTX 4060. | **Tensor Scheduler con Preempción Suave (`tensor_scheduler.py` / `brain.py`):**<br>• Prioridad `P0` (CLI/MCP interactivo) y `P1` (Telegram/Visor) marcan ventana de actividad interactiva que pausa automáticamente los workers `P2` (batch de macetas/embeddings) en $< 1$ lote.<br>• Perfilador de VRAM que monitorea `/api/ps` de Ollama y script idempotente `configurar_tensores_ollama.ps1` (`FLASH_ATTENTION=1`, `KV_CACHE_TYPE=q8_0`, `MAX_LOADED_MODELS=2`). | Cero contención de GPU cuando estás trabajando interactivamente y uso óptimo de tus 8 GB GDDR6 (`qwen3-embedding:0.6b` [0.6 GB] + `qwen2.5:3b` [1.8 GB] o `7b-q4_K_M` [4.7 GB] 100% en VRAM sin swap a RAM). |
| **2. Compuertas Pre-Hardware (`n0`, `preflight`, `SRAM`)** | Los pedidos #3, #5 y #6 de `Material-IA-CRAIA` (`n0.ps1`, `preflight.ps1`, auditoría `avr-nm --size-sort` para los 30 B libres de SRAM del Mega y cronómetro `-Only`) están descritos en texto pero no existen como herramientas ejecutables del arnés BRÚJULA. | Kit de compuertas físicas en `hardware_gates.py` y scripts PowerShell en `docs/plantillas_brujula/hardware_gates/` (`n0.ps1`, `preflight.ps1`, `audit_mega_sram.ps1`), más la herramienta MCP `run_hardware_preflight` en `mcp_server.py`. | Antes de tocar el robot, el agente o tú ejecutan en 1 comando la prueba en PC (`n0`), la inspección pasiva de puertos USB/COM (`preflight` sin abrir serie ni mover motores) y el conteo exacto de bytes de SRAM del Mega (`<= 4,423 B`). |
| **3. Monitoreo en Visor y Telegram** | `/api/health` no informa el estado del Tensor Scheduler ni el presupuesto de VRAM libre/usado ni los puertos COM detectados en la mesa. | `/api/health` y `/api/overview` exponen métricas de VRAM/tensores y estado de compuertas de hardware, visibles en `visor.html` y en `/status` de Telegram. | Conciencia situacional completa ("Qué hay en la mesa" de la Hoja H2 de CRAIA) integrada en tiempo real en el AI OS. |

---

## 3. Diseño Técnico Basado en Evidencia (AIOS Tensor Scheduler + Compuertas Físicas)

1. **Scheduler de Prioridad de Inferencia (`brain.py`):**
   - Toda llamada `_ollama(..., priority="P0"|"P1"|"P2")`:
     * Si es `P0` (MCP/CLI) o `P1` (Visor/Telegram), actualiza `_last_interactive_ts = time.monotonic()` y adquiere el semáforo de inferencia prioritaria.
     * Los bucles de lote (`P2` en `brain._worker` y `jardinero.run`) comprueban antes de cada petición a Ollama si `time.monotonic() - _last_interactive_ts < 15.0`; de ser así, ceden el paso inmediatamente (`yield`) para que la RTX 4060 atienda al usuario con latencia mínima.
2. **Compuertas Físicas Deterministas y Seguras (Zero-Movement Guarantee):**
   - **Inspección Pasiva de Puertos COM (`preflight_com_ports`):** Consulta `Win32_SerialPort` / `Get-CimInstance Win32_PnPEntity` vía WMI/CIM sin abrir jamás el descriptor `COMx` en modo lectura/escritura (lo cual en placas Arduino Mega provoca un auto-reset por pulso DTR). Informa qué puerto corresponde al Mega y cuál al ESP32-C5 en $\le 5$ líneas.
   - **Auditor Determinista de SRAM del Mega (`audit_avr_elf_sram`):** Parsea la salida de `avr-nm --size-sort -S <firmware.elf>` (o secciones `.data` + `.bss` con `avr-size`), calcula los bytes exactos usados frente al límite duro de `4,423 bytes` (`54.0%` de `8,192 B`), lista las 10 variables que más RAM consumen (`B`, `b`, `D`, `d`) e impide aprobar el preflight si el cambio supera los `4,423 B`.
   - **Runner Compacto `n0` (`run_n0_suite`):** Ejecuta la suite de pruebas en PC midiendo con cronómetro cada grupo, guarda el log completo en `scratch/n0-latest.log` y devuelve al agente máximo 5 líneas (`PASS/FAIL` + segundos totales).

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md` y `AGENTS-kinetix.md`)

- **Seguridad Física Innegociable:** Ninguna herramienta o script creado en este ticket puede abrir un puerto serie para enviar bytes, ni ejecutar `esptool`/`avrdude`/`pio run -t upload`, ni enviar comandos de movimiento/homing/jog al robot.
- **No modificar repositorios externos sin autorización:** Los scripts para `KinetiX` se entregan validados y listos en `docs/plantillas_brujula/hardware_gates/` y las primitivas de inspección pasiva se integran en `hardware_gates.py` y `mcp_server.py`.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Tensor Scheduler con Preempción P0/P1 sobre P2):** `brain._ollama()` y los workers respetan la jerarquía de prioridades `P0 > P1 > P2`, cediendo la GPU inmediatamente ante consultas interactivas, y reportan el presupuesto real de VRAM en `/api/health`.
- [x] **CA-2 (Script de Optimización de Tensores RTX 4060):** `configurar_tensores_ollama.ps1` (en raíz, clasificado como `tooling/lanzadores`) permite configurar y verificar `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0` y `OLLAMA_MAX_LOADED_MODELS=2` con opción de rollback.
- [x] **CA-3 (Módulo `hardware_gates.py` y Herramienta MCP `run_hardware_preflight`):** Implementación de la inspección pasiva de puertos COM (sin pulso DTR), el parser determinista de SRAM para `.elf` (`<= 4,423 B` y top-10 símbolos en `.data`/`.bss`) y el runner compacto `n0` con salida de 5 líneas y log en `scratch/`.
- [x] **CA-4 (Kit de Scripts PowerShell y Suite de Pruebas):** Scripts `n0.ps1`, `preflight.ps1` y `audit_mega_sram.ps1` en `docs/plantillas_brujula/hardware_gates/` y suite `tests/test_jz041_tensor_scheduler_and_gates.py` pasando al 100% (incluyendo prueba de exceso de los 30 bytes libres del Mega y prueba de preempción del scheduler).
- [x] **CA-5 (Gobernanza BRÚJULA):** Mover ticket a `tickets/active/`, actualizar `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md`, `TASKS.md`, generar `audits/JZ-041-AUDITORIA.md` y `audits/JZ-041-SHA256.txt`, y pasar `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un chat nuevo)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-041` definido en `tickets/queued/JZ-041-scheduler-tensores-gpu-y-compuertas-fisicas.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `WORLD_MODEL.md` y `tickets/queued/JZ-041-scheduler-tensores-gpu-y-compuertas-fisicas.md`. Revisa también `E:\alons\Desktop\00_MACETA\Temp\Material-IA-CRAIA\AGENTS-kinetix.md` y `pedidos-listos.md` (pedidos #3, #5 y #6). Usa `open_code_window` para inspeccionar `_ollama` y `ollama_runtime` en `brain.py`.
2. [R] Razonamiento con evidencia:
   - Inspecciona el estado actual de Ollama (`http://127.0.0.1:11434/api/ps` y `/api/tags`) y verifica el presupuesto de VRAM en la RTX 4060 de 8 GB.
   - Diseña el semáforo de prioridades `P0/P1/P2` en `brain.py` y las 3 compuertas físicas sin contacto (`preflight_com_ports`, `audit_avr_elf_sram` con tope duro de 4,423 bytes, y `run_n0_suite` con log en `scratch/` y salida de 5 líneas).
3. [U/J] Implementación del Scheduler de Tensores y Compuertas Físicas:
   - En `brain.py`: incorpora el Tensor Scheduler (`P0 > P1 > P2`) para que las consultas interactivas pausen automáticamente cualquier lote `P2` de fondo, y enriquece `ollama_runtime()` con métricas de utilización y configuración de tensores.
   - Crea `configurar_tensores_ollama.ps1` para configurar/auditar `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0` y `OLLAMA_MAX_LOADED_MODELS=2` con soporte `-Check` y `-Rollback`.
   - Crea `hardware_gates.py` (y regístralo en `ROOT_CODE_FILES` de `brujula_hygiene.py`), expón la herramienta `run_hardware_preflight` en `mcp_server.py` y genera los scripts plantillas `n0.ps1`, `preflight.ps1` y `audit_mega_sram.ps1` en `docs/plantillas_brujula/hardware_gates/`.
   - Expón el estado del Tensor Scheduler y puertos detectados en `/api/health` (`visor.py`) y en `visor.html`.
4. [V/L] Validación y pruebas:
   - Crea y ejecuta `tests/test_jz041_tensor_scheduler_and_gates.py` probando: (a) preempción de tarea `P2` ante llamada `P0`; (b) cálculo exacto de SRAM `.data + .bss` y bloqueo cuando supera 4,423 bytes (54.0% de 8,192 B); (c) truncado a 5 líneas de `n0` con guardado en `scratch/`; (d) listado pasivo de puertos sin abrir comunicación serial.
   - Ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre BRÚJULA:
   - Mueve el ticket a `tickets/active/JZ-041-scheduler-tensores-gpu-y-compuertas-fisicas.md`, actualiza `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md` y `TASKS.md`.
   - Genera `audits/JZ-041-AUDITORIA.md` y `audits/JZ-041-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, registra el handoff en `brujula_handoffs`, haz commit local y entrega el resumen de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`). Prohibido hacer push o tocar hardware real.
```
