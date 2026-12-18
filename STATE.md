# STATE — Recuperación R16 BRÚJULA

- **Actualizado:** 2026-12-18. JZ-062 permanece suspendido globalmente; Hard no fue activado.
- **Ventanas emergentes (FASE 1 — `PASS`):** causa raíz capturada (`hardware_gates.py`, `visor.py`, `JardinZen_Jardinero` CMD, `os.kill(pid,0)` y `nvidia-smi.exe`). Corregido con `win_process.py`, `msvcrt.locking`, `jardinero_runner.py` (`pythonw` `-Hidden`), NVML in-proc/Ollama `/api/ps` y `/api/liveness`/`/api/readiness`/`/api/diagnostics/hardware`. Validado 15m01s (`30/30` refrescos, 0 errores, 0 reinicios) + confirmación post-NVML (`30/30` refrescos, `0` popups/`conhost`).
- **Simplificación y respaldos (FASE 2):** propietario único `HKCU Run` por servicio (tarea duplicada `JardinZen_Visor` eliminada). `backup_manager.py` inventarió `79.74 GB` y limpió 4 duplicados exactos SHA-256 verificados con `quick_check=ok`.
- **Supervisor y Telegram (FASE 3):** `RUNNING`, un receptor, UTF-8 extremo a extremo, Codex STDIN (`-`), ruta PDF alineada con TERRENO. Invitación SAT-001-R3 aceptada API (`text=24`, `voice=25`); nonce entrante y recepción humana: `HIL_PENDING`.
- **Continuidad 8h:** `DUR-b6c49228816a` `RUNNING` sin interrupción (`71+` muestras, hueco máx `72.0 s <= 120 s`), incluyendo recarga controlada de servicios.
- **Recursos (FASE 4):** `resource_manager.py` activo en `/api/resources/status` (RAM/CPU/GPU/energía/Ollama, histéresis `2.6/3.2 GB`, prioridad interactiva, descarga VRAM ociosa).
- **TERRENO Visual (FASE 5):** Cytoscape.js local (`static/cytoscape.min.js`), enredadera orgánica 7 capas (18 nodos), inspector lateral, 4 modos Soft/Hard, estudio workflows (`Validar`/`Simular`/`Aplicar`/`Rollback`) y protección CSRF. Edge E2E `PASS` (0 errores consola), capturas en `scratch/terreno-r16-*.png`, Edge abierto.
- **Recuperación L0–L4 (FASE 6):** `recovery_engine.py` en Orchestrator (L0 reglas, L1 Ollama JSON Schema con guardia RAM, L2 Agy, L3 Codex, L4 HIL bloqueando `RETRY`).
- **Pruebas e higiene:** `22/22` R16/JZ-069 + `6/6` JZ-029 live + `42/42` Orchestrator `PASS`; `brujula_hygiene.py --check` `0` errores; auditoría adversarial Codex sobre diffs exactos.
- **Evidencia:** `docs/recovery/RECOVERY-R16-2026-12-18.md`.
