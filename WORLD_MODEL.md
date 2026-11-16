# World Model — Ontología y evidencia del Jardín

Este documento es el contrato conceptual entre inventario, cerebro local, clasificador y visor. SQLite conserva el estado operacional; Markdown ofrece una superficie navegable estilo Obsidian. Ninguna vista debe convertir inferencias en hechos.

## Entidades del jardín

| Entidad | Significado | Evidencia primaria |
|---|---|---|
| Jardín | Espacio conceptual local y catálogo de todas las raíces observadas | Configuración local y mapa de volúmenes |
| Parcela / oasis | Raíz organizacional o espacio de trabajo con identidad conocida | Ruta canónica confirmada, volumen y catálogo de proyectos |
| Árbol | Repositorio Git o proyecto confirmado como unidad coherente | Raíz Git, worktree, manifiestos y revisión/confirmación humana |
| Arbusto | Colección temática o grupo documental que no es un repositorio autónomo | Conjunto de archivos, contexto de carpeta y evidencia concordante |
| Rama | Módulo, subsistema o subcarpeta con rol explícito | Manifiesto, import, referencia documentada o jerarquía observada |
| Hoja | Archivo individual | Ruta y metadatos; contenido solo si un extractor local lo procesa |
| Raíz / conexión | Relación tipada entre entidades | Enlace explícito, import, pertenencia estructural, referencia Git o sugerencia semántica marcada |
| Fruto / flor / hongo | Artefacto producido, resultado, documento especial o elemento sin proyecto | Tipo de artefacto y procedencia; nunca clasificación decorativa arbitraria |

La metáfora no impone un único árbol a cada archivo. Un archivo puede tener una pertenencia primaria y varias relaciones tipadas. Las copias/worktrees conservan identidades propias hasta reconciliación.

## Capas de conocimiento

1. **Mapa de metadatos (`inventario.sqlite3`):** ruta, padre, nombre, formato, tamaño, fechas del sistema, atributos y estado de recorrido. No lee el contenido.
2. **Catálogo estructural (`projects`, `project_modules`, `project_candidates`):** 13 árboles con raíz Git (incluyendo el repositorio `JardinZen_Digital` sincronizado incrementalmente), 61 módulos/raíces relacionadas y 36 grupos de manifiestos en arbustos de revisión. Una raíz Git confirma un repositorio, no que sea un proyecto vigente; las raíces archivadas se ven como repositorios en el catálogo.
3. **Cerebro textual/vectorial (`brain.sqlite3`):** extracción RAW comprimida, procedencia/hash, chunks, FTS5, embeddings del trabajo reanudable JZ-019..JZ-026, registro de mutaciones gobernadas de agentes (`agent_mutations`) y memoria paginada de handoffs de 5 líneas (`brujula_handoffs`, JZ-037). `index.sqlite3` es el índice del organizador de macetas (movimientos `moves`, cola `decisions` e historial de feedback `decision_history`). Ninguna de estas bases equivale al mapa completo de metadatos.
4. **World Model:** entidades y aristas con clase de evidencia, fuente, fecha, versión de parser/modelo y estado (observado, derivado, candidato, confirmado, rechazado, desconocido).
5. **Brain Markdown (`%USERPROFILE%\JardinZen\Brain\`):** notas compactas por jardín/parcela/árbol/arbusto sincronizadas vía `brain.sync_markdown()` con propiedades estables y enlaces a evidencia. Los millones de hojas y estados permanecen en SQLite; no duplicar cada registro como archivo Markdown por defecto.
6. **Propuestas y gobernanza (`propuestas.sqlite3` e `index.sqlite3`):** destino y nombre candidatos, alternativas, razones, evidencia del Second Brain, riesgos, decisión humana (`decision_history`), mutaciones auditadas de agentes (`agent_mutations`), handoffs de 5 líneas (`brujula_handoffs`) y eventual operación transaccional con respaldo SHA-256. Proponer no muta archivos.

## Tipos de arista

- `contained_in` (o contención estructural `contains`): relación factual (`FACT`, `score=1.0`, método `filesystem_ancestry`) persistida en la tabla `edges` de `brain.sqlite3` (`doc:<id>` -> `tree:<sha256_16>`) cuando la ruta física del documento pertenece a la raíz confirmada de un árbol Git.
- `project_root_of`: raíz de proyecto respaldada por marcador `.git`/confirmación en `projects`.
- `module_of`: módulo respaldado por manifiesto/dependencia o identidad compartida (`same_repository_identity`) en `project_modules`.
- `links_to` / `imports` / `includes`: referencias directas analizadas por parsers estáticos deterministas multi-lenguaje (Python AST, C/C++/Arduino regex, TS/JS regex, Markdown links en `grafo_simbolico.py`, JZ-038 · F2), persistidas como aristas factuales (`state='FACT'`, `score=1.0`, `method='static_symbol_parser'`) conectando `doc:<id>` -> `doc:<id>`.
- `defines_symbol`: definición de clases, funciones, structs, enums y macros en `code_symbols` indexada con rango de líneas para acceso quirúrgico L1/L2.
- `same_content_as`: igualdad de hash SHA-256, calculada explícitamente.
- `lexical_candidate` / `semantic_candidate`: coincidencia recuperada por FTS5 BM25 o distancia vectorial L2 (`sqlite-vec`); siempre tentativa, nunca dibujada como arista `FACT`.
- `human_confirmed`: decisión humana persistida con fecha, acción (`approve`, `correct`, `keep`, `dismiss`, `retry`) y alcance en `decision_history`.

Cada arista guarda fuente, evidencia, fecha, regla/modelo y nivel de certeza. Similitud nunca se dibuja como conexión confirmada.

## Clasificación jerárquica

Primero se identifica la parcela y el proyecto conocido, luego rama/colección, finalmente nombre descriptivo del archivo. Ruta confirmada, raíz Git/manifiestos y referencias explícitas preceden a búsqueda FTS/vectorial; el LLM local resume o propone solo después de recibir evidencia acotada. Señales fuertes en conflicto, datos no extraíbles o raíz no autorizada terminan en `REVIEW`.

## Estado verificable a 2026-11-15

- `inventario.sqlite3` contiene el barrido metadata-only de 3,415,257 entradas iniciales en C:, D: y E:, más la actualización incremental e idempotente de las rutas del propio repositorio `JardinZen_Digital` (`python brujula_hygiene.py --sync-repo-index`), con rutas inaccesibles/exclusiones registradas.
- `proyectos.py` recatalogó 14 raíces Git (`kind='git'`, incluyendo el propio repo `JardinZen_Digital`), 61 módulos y 36 arbustos candidatos desde marcadores físicos. Las herramientas instaladas y carpetas generadas se excluyen de árboles/candidatos.
- `brain.sqlite3` conserva RAW comprimido, FTS5 (`raw_fts`), `chunks`, `vec_chunks` (1024 float32 con `qwen3-embedding:0.6b`), aristas `edges` (33,106 relaciones `contained_in`, 7,074 `imports`, 4,217 `includes`, 1,404 `links_to` de tipo `FACT`), tabla `code_symbols` (38,433 símbolos multi-lenguaje indexados), tabla `project_entities` sincronizada (111 entidades canónicas: 14 árboles, 61 módulos, 36 arbustos), auditoría de agentes (`agent_mutations`) y memoria paginada L1/L2 (`brujula_handoffs`). Su base nunca se publica en GitHub.
- JZ-021, JZ-022 y JZ-026 completaron, reconciliaron y auditaron el Job 1 sobre el universo elegible de 2,918,993 archivos en C:/D:/E:: 160,302 registros en `documents` (155,151 `EXTRACTED`, 3,680 `UNSUPPORTED_BINARY`, 804 `EMPTY`, 571 `SENSITIVE_REVIEW`, 96 `ERROR`), 1,158,386 chunks vectorizados sin huérfanos y cero embeddings pendientes (`status='complete'`, `phase='complete'`).
- JZ-037 completó la migración del harness BRÚJULA: memoria virtual paginada L1/L2 (`brujula_handoffs`), resumen de 5 líneas estructurado, panel BRÚJULA enriquecido en el visor y 4 primitivas ACI en `mcp_server.py` (`open_code_window`, `save_ticket_handoff`, `get_ticket_handoff`, `inspect_scratch_log`).
- JZ-024 y JZ-033 implementaron y calibraron rigurosamente la búsqueda local híbrida explicable (FTS5 BM25 escalonado + simbólica + vectorial L2 con RRF k=60) evaluada sobre 50 consultas ground truth: en modo `lexical` alcanza `Recall@5` de 88.9% (40/45, MRR@5: 0.8611) y 100% de abstención (5/5); en modo `hybrid` integra recuperación semántica con tope de confianza de 0.80 para vectores aislados, abstención estricta al 100% ante consultas sin evidencia primaria (distancia > 0.72) y eliminación de boosts descalibrados.
- `index.sqlite3` es el índice del organizador de macetas; JZ-023 y JZ-027 añadieron bandeja gobernable (`/api/reviews/queue`), propuestas contextuales (`get_contextual_proposal`) apoyadas en el Second Brain y registro durable de feedback en `decision_history`.
- JZ-028, JZ-029 y JZ-030 establecieron el protocolo MCP/skill BRÚJULA (`mcp_server.py`), el arranque automático del visor (`JardinZen_Visor`), el diagnóstico del alias local `jardin-zen.test` (RFC 2606) y el validador determinista de higiene por commit (`brujula_hygiene.py`, `.githooks/pre-commit`, `.github/workflows/hygiene.yml`).
- JZ-032 conectó ontológicamente el clasificador de `jardinero.py` con el catálogo real de árboles y módulos de `inventario.sqlite3` sin penalización artificial de confianza, formalizó el contrato de trasplante `transplant_maceta` (`jardinero.approve_decision`), amplió `get_entity` para resolver árboles, módulos y arbustos conectando `inventario` y `brain.project_entities`, garantizó sincronización incremental post-trasplante en `inventario.sqlite3` y `brain.sqlite3`, e incorporó la verificación estática de contratos inter-módulo por AST en `brujula_hygiene.py`.
- JZ-034 optimizó la eficiencia estructural de SQLite y el rendimiento I/O del visor: índices cubrientes en `brain.sqlite3` (`idx_documents_sym`, `idx_documents_cov`, `idx_documents_path_state`) e `inventario.sqlite3` (`items_root_kind`) eliminando full-table scans sobre páginas con BLOBs `raw_gzip`, generación inteligente de snippets en FTS5 (`<350ms`), desacople de `/api/overview` (`<100ms`), caché en memoria por `(path, mtime_ns, size)` para `skipped_in_pots` en `jardinero.get_review_queue()` (`<20ms`), y consultas contextuales informadas en `get_contextual_proposal()`.
- JZ-035 dotó al clasificador y bandeja de revisión de extracción estructural segura en memoria (con salvaguardas anti-zip-bomb: <2000 ficheros, <200 MB) para `.zip`, `.3mf`, `.gcode`, `.stl`, imágenes y PDFs sin texto vectorial; incorporó análisis de consenso y retención por conflicto de proyectos en carpetas (`folder_conflict`), calibró la confianza máxima de fichas estructurales a <= 0.82 para retención en `REVIEW` con propuesta concreta en lugar del cajón genérico `Otros/Pendiente_Revision`, y enriqueció las 47 decisiones existentes en `index.sqlite3`.
- JZ-036 implementó la aceleración vectorial binaria (`vec_chunks_bit USING vec0(embedding_bit bit[1024])`) en `brain.sqlite3`, sincronizando de forma idempotente y por lotes los 1,158,386 vectores cuantizados con `vec_quantize_binary()` sin invocar a Ollama; diseñó el pipeline de recuperación Coarse-to-Fine (pre-filtro Hamming rápido + re-scoring exacto $L_2$ sobre `float32`) reduciendo la latencia de búsqueda vectorial de ~9.2s a 326ms (>28x de aceleración), alcanzando `Recall@5` de 91.1% (41/45) y 100% de abstención en la batería ground truth, y sincronización dual atómica en la ingesta continua de embeddings.
- JZ-017 y JZ-039 consolidan la cola de propuestas multi-señal por archivo en `propuestas.sqlite3` (`sha256`, `extractor_state`, `signal_tier`, `confidence`, `group_container`, `group_state`, `conflict_detail`) con destinos externos bloqueados (`REVIEW_BLOCKED_EXTERNAL_ROOT`), consenso completo de carpetas y modo `proposal_only` estricto; no autoriza escritura en `I:\My Drive\...` ni en otras raíces cloud/virtuales.
- JZ-040 despliega la pasarela remota Telegram HITL (`brujula_telegram.py`) para control móvil gobernado por las Reglas 4, 9 y 13 de `AGENTS.md`: opt-in estricto en `%LOCALAPPDATA%\JardinZen\telegram_config.json` (cero llamadas de red salientes si no está activo), cero puertos de entrada en el firewall (HTTPS long-polling saliente `getUpdates`), whitelist numérica `allowed_user_ids`, sanitizador determinista `redact_for_telegram()`, botones inline con tokens HMAC para aprobar/mantener/reintentar/descartar propuestas de la bandeja `REVIEW`, comando `/ficha` para registro directo en `tickets/queued/`, `/handoff` para consulta de memoria paginada L1/L2, `/stop` y `/resume` para parada de emergencia sin interrumpir lotes en curso, y monitoreo integrado en `visor.py` y `visor.html`.
