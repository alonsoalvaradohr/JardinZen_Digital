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
2. **Catálogo estructural (`projects`, `project_modules`, `project_candidates`):** 13 árboles con raíz Git, 61 módulos/raíces relacionadas y 36 grupos de manifiestos en arbustos de revisión en el último mapa. Una raíz Git confirma un repositorio, no que sea un proyecto vigente; las raíces archivadas se ven como repositorios en el catálogo.
3. **Cerebro textual/vectorial (`brain.sqlite3`):** extracción RAW comprimida, procedencia/hash, chunks, FTS5 y embeddings del trabajo reanudable JZ-019. `index.sqlite3` es el índice heredado del organizador de macetas. Ninguna de estas bases equivale al mapa completo de metadatos.
4. **World Model:** entidades y aristas con clase de evidencia, fuente, fecha, versión de parser/modelo y estado (observado, derivado, candidato, confirmado, rechazado, desconocido).
5. **Brain Markdown:** notas por jardín/parcela/árbol/arbusto con propiedades estables y enlaces a evidencia. Los millones de hojas y estados permanecen en SQLite; no duplicar cada registro como archivo Markdown por defecto.
6. **Propuestas/gobernanza:** destino y nombre candidatos, alternativas, razones, evidencia, riesgos, decisión humana y eventual operación transaccional. Proponer no muta archivos.

## Tipos de arista

- `contains`: contención de ruta observada.
- `project_root_of`: raíz de proyecto respaldada por marcador/confirmación.
- `module_of`: módulo respaldado por manifiesto/dependencia.
- `links_to` / `imports`: referencia literal analizada por parser local.
- `same_content_as`: igualdad de hash, calculada explícitamente.
- `lexical_candidate` / `semantic_candidate`: similitud recuperada; siempre tentativa.
- `human_confirmed`: decisión de Alonso con fecha y alcance.

Cada arista guarda fuente, evidencia, fecha, regla/modelo y nivel de certeza. Similitud nunca se dibuja como conexión confirmada.

## Clasificación jerárquica

Primero se identifica la parcela y el proyecto conocido, luego rama/colección, finalmente nombre descriptivo del archivo. Ruta confirmada, raíz Git/manifiestos y referencias explícitas preceden a búsqueda FTS/vectorial; el LLM local resume o propone solo después de recibir evidencia acotada. Señales fuertes en conflicto, datos no extraíbles o raíz no autorizada terminan en `REVIEW`.

## Estado verificable a 2026-11-13

- `inventario.sqlite3` contiene el barrido metadata-only de 3,415,257 entradas en C:, D: y E:, con rutas inaccesibles/exclusiones registradas.
- `proyectos.py` recatalogó 13 raíces Git, 61 módulos y 36 arbustos candidatos desde 9,478 marcadores (más la sincronización incremental del repositorio propio en JZ-030). El estado previo de 226 árboles mezclaba 181 manifiestos y repositorios/copies; se reemplazó. Herramientas instaladas y carpetas generadas se excluyen de árboles/candidatos.
- `brain.sqlite3` conserva RAW comprimido, FTS5, chunks y embeddings Ollama con cursor durable. La ingesta de C:/D:/E: se ejecuta en el equipo local; su base no se publica en GitHub. Los únicos enlaces FACT de los documentos al jardín son por contención de ruta. La similitud no crea hechos ni destinos.
- JZ-021 y JZ-022 completaron y reconciliaron el job 1 sobre el universo elegible de 2,918,993 archivos: 155,151 documentos extraídos, 1,158,386 chunks embebidos con `qwen3-embedding:0.6b` y cero embeddings pendientes (`status='complete'`, `phase='complete'`). JZ-026 auditó la matriz de cobertura completa por volumen y formato sin llamar “leído” a lo omitido.
- JZ-024 implementó la búsqueda local híbrida explicable (FTS5 BM25 + simbólica + vectorial L2 con RRF k=60) evaluada sobre 50 consultas ground truth con Recall@5 de 88.9% y 100% de abstención.
- `index.sqlite3` es el índice del organizador de macetas; JZ-023 y JZ-027 añadieron bandeja gobernable, propuestas contextuales apoyadas en el Second Brain y registro durable de feedback en `decision_history`.
- JZ-028 y JZ-029 establecieron el protocolo MCP/skill BRÚJULA (`mcp_server.py`, tabla `agent_mutations` en `brain.sqlite3`), el arranque automático del visor (`JardinZen_Visor`) y el diagnóstico diferenciado del alias local `jardin-zen.test` (RFC 2606).
- JZ-017 añadió propuestas metadata-only por archivo en `propuestas.sqlite3` con destino candidato bloqueado; no autoriza escritura en `I:\My Drive\...` ni en otras raíces cloud/virtuales.
