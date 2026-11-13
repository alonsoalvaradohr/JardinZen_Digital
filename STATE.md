# STATE — Paquete distribuido

2026-11-13 | implemented/complete | JZ-024 búsqueda local híbrida y herramienta nativa: motor unificado en `brain.py` con FTS5 BM25 prefijado, matching simbólico y sqlite-vec L2 fusionados con RRF (k=60), boosting ontológico y explicabilidad; CLI con salidas estructuradas JSON/texto; endpoint `/api/brain/search` en `visor.py` con interfaz en `visor.html`; servidor local MCP stdio (`mcp_server.py`) y skill local-first (`local-brain-search`); 23 pruebas unitarias pasando; evaluación ground truth de 50 consultas con 88.9% Recall@5 y 100% de abstención verificada.
2026-11-13 | implemented/complete | JZ-023 gobernanza y revisión del macetero: cola de 47 decisiones REVIEW reconciliada y categorizada (42 sin texto extraíble, 3 en revisión, 1 baja confianza, 1 ausente en disco) y 9 elementos en macetas retenidos bajo políticas conservadoras; API y panel interactivo de gobernanza desplegados con acciones trazables (aprobar, corregir, mantener, descartar, reintentar); movimientos físicos seguros verificados con SHA-256 y rollback integral; 18 pruebas unitarias pasando.
2026-11-13 | implemented/complete | JZ-022 cierre verificable de RAW/RAG: Job 1 conciliado y cerrado como `complete`/`complete` tras confirmar 2,918,993/2,918,993 items escaneados, 1,158,386/1,158,386 chunks embebidos y 0 pendientes | Desajuste de 432 vectores explicado por ejecución previa de Job 2; 96 errores documentados y clasificados (65 FileNotFoundError, 27 PackageNotFoundError, 2 PdfStreamError, 1 PermissionError, 1 TypeError); backup SQLite online pre-cierre íntegro (SHA-256 `5FF86F8E7A41DDB4692D228FEEC0A0A42FCC717FC549B64F6C76A7142018DF7F`); visor actualizado y reconciliación idempotente implementada; Job 1 completado sin jobs nuevos ni recálculos.
2026-11-11 | implemented/running | JZ-021 recuperó el job 1 desde su cursor; snapshot: 2,225,947/2,918,993 escaneados, 424,927/589,801 chunks embebidos, 164,874 pendientes, 19 incidencias restantes; `qwen3-embedding:0.6b` en RTX 4060 VRAM | Backup SQLite coherente e íntegro; job 2 se conserva `superseded`; no hay job 3; la extracción/vectores siguen en segundo plano, aún no `complete`.
2026-11-09 | documented | JZ-020 README reconstruido para GitHub y documentación enlazada sincronizada con JZ-019 | Repo `JardinZen_Digital` sigue privado; sin base/corpus local versionados | arquitectura, quick start, privacidad, modos y límites descritos.

- Estado del visor JZ-019: **DESPLEGADO Y EJECUTANDO** en `http://127.0.0.1:8765`; RAW/RAG local con cursor durable.
- Fase 0 real: **PENDIENTE** (se ejecuta con `INICIAR.cmd`).
- Fase 1 real: **PENDIENTE** (requiere modelo local; si falta, no mueve archivos).
- Fase 2: **BLOQUEADA** (sin autorización de raíces de migración masiva).
- Fase 3: **PENDIENTE** (se instala vía Programador de tareas).
- Fase 4: **PENDIENTE DE EVALUACIÓN**.
- Estado vivo tras arranque: `%LOCALAPPDATA%\JardinZen\STATE.md`.
