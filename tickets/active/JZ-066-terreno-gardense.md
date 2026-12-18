# JZ-066: TERRENO — Observabilidad operativa de GardenSE

- **Estado:** `IN_PROGRESS`
- **Prioridad:** `P2`
- **Alcance:** visor local, lectura de colas/corridas, recursos locales y enlace con JZ-069.

## Criterios de aceptación
- Navegación en español y diseño compacto; estado observado y errores identificables.
- Mostrar toggles reales persistidos, proveedores instalados, CPU/RAM/GPU, colas, tickets y corridas S0–S8; vincular el selector de proyectos al catálogo real.
- Operaciones mutantes separadas de la lectura; no inventar telemetría, cuotas ni aprobaciones HIL.
- Recuperación y corridas consultadas en modo solo lectura; no iniciar trabajos de embeddings automáticamente desde esta vista.
- Prueba E2E real del navegador con captura y prueba HTTP de los endpoints.

## Estado observado (2026-12-16)
- Implementado en `visor.html` y `visor.py`; `127.0.0.1:8765` operativo mediante el punto de entrada oficial.
- E2E real en Edge: navegación, 14 proyectos del catálogo, toggle Hard y bloqueo JZ-062, restauración Soft; captura `scratch/terreno-e2e.png`.
- El estado de corridas se lee en modo `ro`. GPU/VRAM proviene del endpoint local de Ollama; proveedores muestran solo presencia del ejecutable.
- Selector vinculado al catálogo de proyectos real, eventos de log y panel de recuperación bloqueado por política; faltan acciones de recuperación autorizadas y estado vivo de sesiones de agentes.
- Pendiente auditoría independiente de Codex A. JZ-062 permanece suspendido. No se cierra hasta completar revisión adversarial y criterios restantes.

## Avance R16 (2026-12-18)
- Lienzo interactivo **Cytoscape.js 3.30.4** local (`/static/cytoscape.min.js`) representando la arquitectura como enredadera orgánica de 7 capas (18 nodos, 18 aristas), arrastrar/conectar/desconectar/zoom, inspector lateral, 4 combinaciones Soft/Hard separando solicitado/disponible/efectivo y estudio de workflows (`Validar`/`Simular`/`Aplicar`/`Rollback`).
- Protección CSRF en todos los `POST`, separación `/api/liveness`, `/api/readiness` y `/api/diagnostics/hardware`, cero ventanas PowerShell y `resource_manager.py` en `/api/resources/status`.
- E2E real en Microsoft Edge (`PASS`, 0 errores consola) con capturas `scratch/terreno-r16-canvas.png` y `scratch/terreno-r16-workflow.png`. Auditoría adversarial independiente Codex CLI sobre diff exacto ejecutada y hallazgos remediados. Pendiente verificación post-reboot.
