# ROADMAP de despliegue ejecutable — Jardín Zen Digital

> Continuidad JZ-062: suspendido por el propietario y respaldado; estado de activación, restricciones residuales y secuencia diferida constan en `tickets/active/JZ-062-hard-harness-ai-factory-v4.md`. Las fases de producto de este roadmap no cambian.

| Hito | Acción real al ejecutar `INICIAR.cmd` | Criterio |
|---|---|---|
| F0 | Crear macetas permanentes Descargas y Escritorio; jardín y BD locales. | **EJECUTADA:** directorios existentes, `index.sqlite3` accesible y estado persistido en `%LOCALAPPDATA%\JardinZen`. |
| F1 | Clasificación local, copia de respaldo, traslado físico, SHA-256, FTS5 + embeddings. | **EJECUTADA / ACTIVA (`F1_F3_RUNNING`):** 22 trasplantes verificados en `moves.COMPLETE` y `docs`; 47 decisiones en bandeja `REVIEW` gobernable. |
| F3 | Instalar tarea repetitiva Windows de 60 minutos y ejecutar primer lote. | **EJECUTADA:** `JardinZen_Jardinero` (cada 60 min) y `JardinZen_Visor` (`AtLogOn`) inscritas, sin más de una instancia. |
| F2 | Recorrer y reestructurar otras raíces y unidades, previa autorización. | **BLOQUEADA:** sin rutas externas explícitas autorizadas para migración física. |
| F4 | Evaluación de consultas y mejora de ontología/modelo. | **EJECUTADA (JZ-024 / JZ-026):** 50 consultas ground truth evaluadas (`Recall@5` = 88.9%, abstención = 100.0%). |

## Infraestructura BR?JULA / GardenSE ? avance del 2026-12-16

- **M04/JZ-068:** regresi?n Windows completa; continuaci?n productiva S4 queda diferida por suspensi?n JZ-062.
- **M05/M06/JZ-062:** implementaci?n Hard preservada y globalmente suspendida; no se declara release v4.0.0-rc1 ni corrida real certificada.
- **M07/JZ-069:** controlador y guardia MCP `READ_ONLY` instalados; Soft/Hard independientes y permisos separados. Hard bloqueado por JZ-062.
- **M08/JZ-066:** TERRENO est? servido en loopback y probado en Edge; faltan sesiones de agentes, recuperaci?n y auditor?a independiente.
- **M09:** Second Brain sigue abierto tras hallazgo de log de agente fuera de exclusiones; no se migr? ni purg?.
- **M10/M11:** R16 implementó cero ventanas emergentes (`win_process.py`, `jardinero_runner.py`, `msvcrt.locking`), `backup_manager.py`, `resource_manager.py`, TERRENO Visual Cytoscape.js (Edge E2E `PASS`) y `recovery_engine.py` L0–L4; SAT-001-R3 (`HIL_PENDING` por nonce humano) y cierre de ventana 8h `DUR-b6c49228816a` siguen abiertos.

## Topología

```text
<Descargas real>\00_MACETA\     --> Jardinero local --> %USERPROFILE%\JardinZen\<Dominio>\<Proyecto>\AAAAMMDD\<Nombre>\<Descripcion.ext>
<Escritorio real>\00_MACETA\ ---^                         |
                                                        +--> %LOCALAPPDATA%\JardinZen\index.sqlite3
                                                        +--> %LOCALAPPDATA%\JardinZen\backups\
                                                        +--> %LOCALAPPDATA%\JardinZen\STATE.md
```

## Alcance cerrado (v1)

- Las macetas siempre permanecen en sus ubicaciones reales; no son enlaces.
- Nunca escanear íntegramente Descargas, Escritorio, E: u otros discos por defecto.
- Trasladar unidades documentales individuales o carpetas completas; nunca romper la estructura interna de un proyecto.
- Política conservadora de exclusión. Una clasificación incierta NO mueve el archivo.
- Sin procesamiento automático de recursos no extraíbles o archivos sensibles.
- Sin borrado automático de duplicados ni de respaldos.
- El repositorio versiona únicamente código fuente, interfaz, herramientas y documentación CRAIA; el estado operativo vivo reside siempre en `%LOCALAPPDATA%\JardinZen`.

## Evolución al Jardín navegable (2026-11-08 a 2026-11-14)

### Secuencia CRAIA acordada · 2026-11-13

Los siguientes cambios se ejecutan estrictamente **un ticket por conversación**, en este orden: JZ-022 cierre de RAW/RAG; JZ-023 revisión gobernable del macetero; JZ-024 búsqueda local híbrida y herramienta nativa; JZ-025 arranque automático del visor y dominio local; seguidos por la serie JZ-026..JZ-030. Cada ejecución deja un commit local, auditoría SHA-256, informe CRAIA de cinco líneas y handoff al siguiente ticket. JZ-022 no inicia otro escaneo: el criterio de reconciliación parte del corpus ya vectorizado.

### Hecho en esta iteración

- `inventario.py` implementa un primer recorrido recursivo de unidades locales fijas. Lee metadatos, no el contenido. No sigue reparse points, y registra errores y checkpoints en `%LOCALAPPDATA%\JardinZen\inventario.sqlite3`.
- `visor.py` expone estado y controles locales para inventario, propuestas y cerebro RAW/RAG.
- `visor.html` muestra avance, unidades, errores y exclusiones.
- El primer recorrido terminó en C:, D: y E:: 3,415,257 entradas, 495,330 carpetas, 303 errores de acceso, 203 enlaces/reparse points omitidos y 153 carpetas excluidas. Estado `complete_with_errors`; no equivale a cobertura perfecta.
- `proyectos.py` recatalogó 13 raíces Git, 61 módulos y 36 arbustos candidatos, a partir de 9,478 marcadores. El anterior 226 mezclaba manifiestos y repositorios. Carpetas de herramientas/paquetes se excluyen para reducir falsos candidatos.
- JZ-019 creó `brain.sqlite3` con extracción RAW, FTS5, chunks, embeddings Ollama y cursor durable sobre el universo elegible de 2,918,993 archivos en C:/D:/E:.
- JZ-021 corrigió la recuperación del job 1, evitó barridos duplicados, reintentó errores transitorios y completó el vaciado de embeddings. En JZ-022 se comprobó el alcance total de 2,918,993 archivos y 1,158,386 chunks embebidos con 0 pendientes, cerrando el job 1 de forma terminal e idempotente como `complete`.
- JZ-022 formaliza el cierre de RAW/RAG: backup coherente verificado (SHA-256 `5FF86F8E7A41DDB4692D228FEEC0A0A42FCC717FC549B64F6C76A7142018DF7F`), análisis de los 96 errores y desajuste de 432 vectores históricos del Job 2, cierre idempotente en `brain.py` y visualización de cobertura completa en el visor.
- JZ-023 completa la revisión y gobernanza del macetero: cola de 47 decisiones REVIEW explicada con motivos legibles, categorización automática y evidencia; panel interactivo de gobernanza en el visor con acciones trazables (`approve`, `correct`, `keep`, `dismiss`, `retry`); movimientos físicos con SHA-256 verificados y rollback seguro; 18 pruebas unitarias pasando.
- JZ-024 completa la búsqueda local híbrida y herramienta nativa: motor unificado en `brain.py` con FTS5 BM25, búsqueda de nombres/rutas simbólicas y búsqueda vectorial local L2 (sqlite-vec + Ollama) fusionados mediante Reciprocal Rank Fusion (RRF k=60), boosting ontológico y explicaciones transparentes; CLI extendido con salidas estructuradas JSON y legibles; interfaz de búsqueda en `visor.py` y `visor.html`; servidor local MCP (`mcp_server.py`) y skill de Codex/Antigravity (`local-brain-search`); suite completa de 23 pruebas unitarias y benchmark ground truth de 50 consultas con Recall@5 de 88.9% y 100% de abstención.
- JZ-025 completa el arranque automático del visor y dominio local: daemon desacoplado en segundo plano con tarea programada de Windows al iniciar sesión (`JardinZen_Visor`), estrictamente segregado de `JardinZen_Jardinero` (organizador de macetas cada 60 min); una sola instancia garantizada por reserva loopback `127.0.0.1:8765`; evaluación de TLDs y configuración de alias amigable reservado `jardin-zen.test` (RFC 2606) con procedimiento exacto de rollback en hosts; endpoints de salud enriquecidos (`/api/health`), logs segregados y visualización de monitoreo dual de tareas en el visor.
- JZ-026 completa la conciliación y cobertura real del segundo cerebro: matriz verificada sobre 2,918,993 archivos elegibles en C:/D:/E:, 155,151 documentos extraídos, 1,158,386 chunks vectorizados en 1024 dimensiones sin huérfanos, 279 archivos cloud excluidos y endpoint `/api/brain/coverage`.
- JZ-027 completa el macetero contextual y aprendizaje gobernado: propuestas con evidencia del Second Brain, árboles confirmados y feedback humano (`decision_history`), reteniendo en `REVIEW` cualquier elemento con confianza calibrada < 0.85 y manteniendo `undo` íntegro.
- JZ-028 completa el harness BRÚJULA para agentes locales: protocolo unificado MCP v2.0.0 (`mcp_server.py`), skill CRAIA de procedencia estricta y anti-traversal desplegada en Codex y Antigravity, separación estricta de capacidades, registro duradero de decisiones en `decision_history` y mutaciones en `agent_mutations` (`brain.sqlite3`).
- JZ-029 completa la disponibilidad del visor al iniciar sesión con alias local RFC 2606 (`jardin-zen.test`), distinción estricta de estados (tarea registrada vs proceso activo vs health vs resolución DNS), frontend visual enriquecido con dashboard de gobernanza, visor de evidencia/citas BRÚJULA y trazabilidad duradera inmutable de agentes locales sin bloqueos WAL.
- JZ-030 completa la higiene, clasificación ontológica y gobernanza continua del repositorio bajo BRÚJULA: catálogo completo de las rutas rastreadas (cero archivos sin clasificar, cero enlaces rotos, cero secretos expuestos), sincronización documental, validador determinista por commit (`brujula_hygiene.py`), hook `pre-commit` instalable, workflow CI y actualización incremental de `inventario.sqlite3` y de la bóveda Markdown `Brain` para el repositorio.
- JZ-032 formaliza la cimentación ontológica conectando clasificador y contratos MCP a los proyectos reales de `inventario.sqlite3`, repara contratos rotos y asegura verificación estática AST.
- JZ-033 calibra la búsqueda híbrida y abstención semántica con benchmark honesto sobre 50 consultas ground truth.
- JZ-034 optimiza la eficiencia RAW/RAG y rendimiento I/O en SQLite y visor con índices cubrientes y desacoplamiento de vistas.
- JZ-035 desatasca la cola del macetero mediante extracción estructural segura (`.zip`, `.3mf`, `.gcode`, `.stl`, imágenes y PDFs escaneados), detección de consenso/conflicto por carpeta y enriquecimiento gobernado de las 47 propuestas en `REVIEW` con confianza calibrada <= 0.82.
- JZ-036 implementa la aceleración vectorial binaria (`bit[1024]`) en `sqlite-vec` y recuperación Coarse-to-Fine en `brain.py`: `vec_chunks_bit` indexa los 1,158,386 vectores cuantizados sin llamadas a Ollama; pre-filtro Hamming rápido + re-scoring exacto $L_2$ reduce la etapa vectorial de ~9.2s a 326ms (>28x de aceleración), con `Recall@5` elevado a 91.1% (41/45) y abstención perfecta al 100%.
- JZ-037 completa la migración del arnés a BRÚJULA: memoria virtual paginada L1/L2 (`brujula_handoffs`), resumen estructurado de 5 líneas, visualización de handoffs y métricas en `visor.py` y `visor.html`, y 4 primitivas ACI en `mcp_server.py` (`open_code_window`, `save_ticket_handoff`, `get_ticket_handoff`, `inspect_scratch_log`).
- JZ-039 completa el cierre definitivo de JZ-017 unificando `propuestas.py` con cascada multi-señal de 5 niveles y consenso por carpeta.
- JZ-040 despliega la pasarela remota Telegram HITL (`brujula_telegram.py`) con cero puertos abiertos, opt-in estricto en `%LOCALAPPDATA%\JardinZen\telegram_config.json`, whitelist `allowed_user_ids`, sanitizador `redact_for_telegram` (Regla 4 AGENTS.md), botones inline firmados HMAC para la bandeja `REVIEW`, `/ficha`, `/handoff`, `/stop` y tarjeta de telemetría en el visor.
- JZ-041 implementa el Scheduler de Tensores GPU (`RTX 4060 8GB`) con preempción suave `P0 > P1 > P2` en `brain.py`/`jardinero.py`, script `configurar_tensores_ollama.ps1` (Flash Attention + KV Cache q8_0), compuertas físicas sin contacto `hardware_gates.py` (inspección pasiva de puertos COM, auditor SRAM Mega `<= 4,423 B` protegiendo los 30 bytes libres, y runner `n0` de 5 líneas con log en `scratch/`), herramienta MCP `run_hardware_preflight`, y monitoreo en `visor.py` y `visor.html`.
- `visor.html` ahora visualiza los árboles detectados agrupados por carpeta contenedora. La agrupación indica vecindad en el disco, no relación semántica. Tamaño = archivos del subárbol; ramas principales = carpetas inmediatas. El drag solo persiste coordenadas en el navegador.
- El inventario global de los discos C:, D: y E: es una línea base (mientras que el repositorio `JardinZen_Digital` sí se sincroniza incrementalmente mediante `brujula_hygiene.py --sync-repo-index`). La extracción simbólica de enlaces Markdown, imports y dependencias de código para todo el jardín corresponde a la Fase F2.

### Principios inspirados en Obsidian

Obsidian guarda notas en Markdown local, conserva una caché de metadatos para funciones como Graph y Outline, y mantiene esa caché sincronizada con cambios de archivos ([almacenamiento y caché](https://obsidian.md/help/data-storage)). El Graph core representa notas como nodos y enlaces internos como aristas; permite vista local por profundidad, tamaño por referencias, filtros, movimiento, zoom y animación ([Graph](https://obsidian.md/help/plugins/graph)). Bases ofrece vistas sobre archivos y propiedades ([Bases](https://obsidian.md/help/bases)); Canvas guarda un espacio de tarjetas, grupos y relaciones en JSON Canvas abierto ([Canvas](https://obsidian.md/help/plugins/canvas)). Estas ideas sirven como referencias de interacción y formatos exportables, no implican que el Jardín deba convertir millones de archivos en notas Markdown individuales.

La documentación oficial de [plugins core](https://obsidian.md/help/plugins) describe enlaces, Graph, Bases y Canvas, pero no generación de embeddings/vector search como función central. En el catálogo comunitario hay complementos que construyen embeddings con proveedores concretos, algunos locales como Ollama ([ejemplo de Vector Search](https://community.obsidian.md/plugins/vector-search)); esa es una extensión optativa. Por tanto el análisis semántico debe tratarse como una capa explícita del Jardín, con modelo y almacenamiento local auditables.

### Hitos completados recientemente (serie JZ-026 a JZ-030)

- **JZ-030 — Higiene gobernada del repositorio (completado):** auditoría de la estructura e historia Git, clasificación ontológica de cada ruta, corrección de enlaces/desfases documentales y validaciones deterministas por commit (`brujula_hygiene.py`, hook `.githooks/pre-commit`, CI `.github/workflows/hygiene.yml`). “Cero ruido” se mide como cero archivos sin propósito conocido y cero fallos críticos de higiene, no como eliminación indiscriminada.
- **JZ-031 — Visor sin datos y desacople de paneles (completado):** resolución del fallo de sintaxis en el frontend web local, separación de flujos entre organizador de macetas y trazabilidad BRÚJULA, optimización de tiempo de respuesta y trazabilidad sin fixtures contaminantes.
- **JZ-032 — Cimentación ontológica y contratos MCP BRÚJULA (completado):** unificación ontológica de árboles reales y módulos en clasificación de macetas (`jardinero.py`), formalización de contrato `transplant_maceta` (`jardinero.approve_decision`), resolución integral de `get_entity` en MCP para árboles, módulos y arbustos conectando `inventario.sqlite3` y `brain.project_entities`, sincronización post-trasplante atómica e invariantes estáticas por AST en `brujula_hygiene.py`.
- **JZ-033 — Calidad real en búsqueda híbrida (RRF) y benchmark honesto (completado):** formulación FTS5 de alta precisión (exacta/AND/subconjuntos/OR), tope estricto de confianza a 0.80 para resultados puramente vectoriales, compuerta de abstención limpia (100% en consultas negativas), caché LRU para embeddings de consulta y evaluación reproducible multidimensional en `tests/eval_search_battery.py`.
- **JZ-034 — Eficiencia y rendimiento en RAW/Brain, visor y jardinero (completado):** eliminación de full-table scans en SQLite con índices cubrientes en `brain.sqlite3` (`idx_documents_sym`, `idx_documents_cov`, `idx_documents_path_state`) e `inventario.sqlite3` (`items_root_kind`), generación inteligente de snippets en FTS5, desacople de `/api/overview` (<100ms) y caché `(path, mtime_ns, size)` para `skipped_in_pots` en `jardinero.get_review_queue()` (<20ms).
- **JZ-026 a JZ-029 (completados):** matriz de cobertura verificable del segundo cerebro (JZ-026), propuestas contextuales y aprendizaje humano en el macetero (JZ-027), protocolo MCP/skill BRÚJULA (JZ-028) y disponibilidad al iniciar sesión con diagnóstico de alias local RFC 2606 y dashboard BRÚJULA (JZ-029).

**JZ-018 completado:** [Visor de propuestas, trazabilidad y World Model](tickets/archived/JZ-018-visor-trazabilidad-y-world-model.md). Northstar y ontología durables se describen en `NORTHSTAR.md` y `WORLD_MODEL.md`.

**Estado semántico verificado:** JZ-019, JZ-021, JZ-022 y JZ-026 completaron la extracción e indexación de contenido con FTS5 + embeddings locales sobre el universo elegible de C:/D:/E: (`1,158,386` chunks embebidos, `0` pendientes), y JZ-024 evaluó la búsqueda híbrida sobre 50 consultas (`Recall@5` = 88.9%). La relación documento→árbol en el grafo sigue siendo contención de ruta (hecho); en el macetero (JZ-027) las propuestas usan evidencia híbrida y feedback humano manteniendo separación estricta respecto de inferencias.

**Ticket cerrado definitivamente por JZ-039:** [JZ-017 — Tubería clasificadora contextual basada en el cerebro del Jardín](tickets/archived/JZ-017-tuberia-clasificacion-contextual.md) y [JZ-039 — Unificación multi-señal de propuestas.py](tickets/archived/JZ-039-cierre-real-tuberia-clasificadora-jz017.md). Implementa la cascada multi-señal de 5 niveles, extracción, hashes SHA-256 y consenso completo de carpetas en `propuestas.sqlite3`, manteniendo `proposal_only` y bloqueando raíces externas (`REVIEW_BLOCKED_EXTERNAL_ROOT`).

**Estado por fase:**

| Fase | Resultado | Estado / siguiente criterio |
|---|---|---|
| F0 — Inventario confiable | Barrido durable de metadatos, estados y cobertura. | **Ejecutada como línea base.** Quedan 303 rutas inaccesibles, 203 enlaces omitidos y 153 exclusiones registradas; falta reconciliación incremental global de los discos (el repositorio propio se sincroniza incrementalmente en JZ-030). |
| F1 — Parcelas y árboles | Repositorios Git y candidatos por manifiestos, módulos y métricas de subárbol. | **Ejecutada, corregida.** Mapa recatalogado de raíces Git, módulos y arbustos candidatos; no se infiere proyecto por nombre genérico. |
| F2 — Estructura simbólica | Enlaces Markdown, imports/dependencias soportadas, referencias Git y jerarquía de carpetas. | **Ejecutada (JZ-038).** Grafo simbólico multi-lenguaje (Python AST, C/C++/Arduino, TS/JS, Markdown) con 38,433 símbolos en `code_symbols` y 13,185 aristas FACT (`imports`, `includes`, `links_to`), más Personalized PageRank (`compute_repo_map` en `<200ms`) en MCP y visor. |
| F3 — Catálogo / Bases | Vistas sobre propiedades sin convertir cada archivo en una nota: nombre, ruta, extensión, fechas, tamaño, hash/estado y descripción cuando exista evidencia. | **Parcial.** Catálogo estructural, matriz de cobertura (`/api/brain/coverage`) y notas Markdown de entidades; falta una vista tabular arbitraria tipo Bases para millones de hojas. |
| F4 — Semántica local / RAG | Cola durable por archivo/proyecto; extracción aprobada, FTS, chunks y embeddings locales/Ollama; estados, hashes y versión de modelo. | **Implementada, cerrada y evaluada (JZ-019..JZ-026).** Job 1 completo (`2,918,993` escaneados, `1,158,386` chunks embebidos, `0` pendientes); búsqueda híbrida RRF evaluada (`Recall@5` = 88.9%, abstención = 100%). |
| F5 — Jardín espacial / Canvas | Oasis, árboles, ramas, hojas, raíces tipadas, frutos y casos especiales; zoom/pan/drag y vistas locales. | **Prototipo parcial:** árboles, parcelas contenedoras y drag visual. Falta Canvas persistente/interactivo, navegación de ramas/hojas y relaciones verificables. |
| F6 — Gobernanza | Bandeja de propuestas de poda/trasplante/renombrado con comparación previa y revisión humana. | **Implementada para macetero y agentes (JZ-023, JZ-027, JZ-028, JZ-029):** bandeja `REVIEW` gobernable con acciones auditadas (`approve`, `correct`, `keep`, `dismiss`, `retry`), historial `decision_history` y `agent_mutations`. |

### Persistencia de análisis

No mantener una tarea de millones de elementos dentro de una conversación de IA. Guardar en SQLite: `jobs` (fase, lote, estado, cursor), `job_items` (ruta estable, hash/mtime, intentos, error), `evidence` (archivo y fragmento que respaldan cada conclusión), `entities` (volúmenes, proyectos, módulos), `edges` (origen/destino/tipo/confianza/procedencia/modelo) y `proposals` (cambios sugeridos y decisión). Cada trabajo tiene tamaño máximo, checkpoints, reintentos limitados y puede retomarse por lote; el prompt recibe solamente la parcela y su evidencia. Los datos y embeddings permanecen en local.

### Límites actuales del inventario

- La fecha de creación se obtiene de `st_birthtime` cuando Windows/Python la exponen; la fecha modificada es `st_mtime`. La resolución depende del sistema de archivos. El campo de propietario no equivale a quién creó el archivo y no se registra como tal.
- El primer mapa es un inventario de rutas accesibles; archivos protegidos o unidades desconectadas pueden producir errores. Las entradas cloud observadas antes de identificar G:/I: son un fragmento incompleto, no se contarán como cobertura de esas unidades.
- El inventario global de los discos C:, D: y E: es una línea base inicial; aún no ejecuta vigilancia continua de sistema de archivos para todo el equipo (salvo la sincronización incremental explícita del repositorio `JardinZen_Digital`).
