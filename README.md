<div align="center">

<h1>🌱 Jardín Zen Digital</h1>

<h3>Un mapa vivo de los proyectos y documentos de tu computadora.</h3>

<p>Un organizador local que convierte repositorios, carpetas y archivos en un jardín navegable. Explora el mapa, consulta documentos con IA local y revisa la evidencia antes de decidir cómo organizar.</p>

<p><strong>Windows 11 · Python · SQLite · Ollama · interfaz local</strong></p>

</div>

> [!IMPORTANT]
> **Hay dos operaciones independientes.** El visor puede recorrer metadatos y crear un índice RAW/RAG local. El organizador automático trabaja solo con archivos que coloques expresamente en `00_MACETA`; al ejecutar `INICIAR.cmd`, el primer lote puede mover archivos de esas macetas. La exploración de discos C:, D: y E: no mueve ni renombra los archivos que encuentra.

## ¿Qué hace?

Jardín Zen Digital combina un organizador físico de macetas con un mapa consultable del equipo. La interfaz local muestra parcelas, árboles, módulos, arbustos y documentos; el motor guarda sus índices y el avance de trabajos largos en SQLite.

| Parte | Función | Estado del proyecto |
|---|---|---|
| **Visor local y daemon** | Explorar la arboleda, consultar trabajos, revisar el macetero y monitorear la trazabilidad BRÚJULA. | Disponible en `127.0.0.1:8765` (`localhost:8765`, alias opcional `jardin-zen.test:8765`) con tarea de logon `JardinZen_Visor`. |
| **Mapa de metadatos** | Registrar rutas, nombres, formatos, tamaños, fechas y errores de acceso. | Línea base creada en C:, D: y E: (3,415,257 entradas). No lee el contenido. |
| **Catálogo del jardín** | Reconocer raíces Git, módulos y grupos de manifiestos sin llamar “proyecto” a cada `package.json`. | Mapa recatalogado: raíces Git confirmadas, módulos y arbustos candidatos en revisión. |
| **Cerebro RAW/RAG y búsqueda híbrida** | Extraer formatos compatibles, buscar con FTS5 BM25 escalonado + coincidencia simbólica + embeddings locales (`sqlite-vec` + RRF k=60), calibración estricta de abstención y confianza. | Job 1 completado y reconciliado sobre el universo elegible de C:/D:/E:; evaluado con 50 consultas ground truth (`Recall@5` = 88.9%, abstención = 100%, MRR@5 = 0.8611). |
| **Organizador de macetas y gobernanza** | Proponer nombre/destino contextual con evidencia del Second Brain y feedback humano (`decision_history`) para elementos en `00_MACETA`. | Operación separada con cola `REVIEW` gobernable, transacciones SHA-256 y `undo`. |
| **Harness BRÚJULA (MCP + Higiene)** | Servidor MCP stdio (`mcp_server.py`), skills para agentes locales y validador de higiene por commit (`brujula_hygiene.py`). | Activo en modo local-first, anti-traversal y sin llamadas remotas con datos privados. |

Los conteos del catálogo son una instantánea del mapa más reciente, no estadísticas sincronizadas con GitHub. El índice personal y sus documentos nunca se suben con este repositorio.

## La metáfora también define la estructura

| Jardín | En el sistema | Evidencia que lo respalda |
|---|---|---|
| **Parcela / oasis** | Volumen o espacio organizativo | Raíz y ubicación registradas |
| **Árbol** | Repositorio con raíz Git identificada | Marcador Git y metadatos del repositorio |
| **Rama** | Módulo o subdirectorio estructural | Jerarquía y manifiestos observados |
| **Arbusto** | Grupo documental o manifiestos sin raíz Git | Candidato pendiente de revisión |
| **Hoja** | Archivo | Ruta, metadatos y, si aplica, texto extraído |
| **Raíz / vínculo** | Relación entre entidades | Se etiqueta como hecho, referencia o sugerencia |
| **Flor / fruto / hongo** | Artefacto, resultado o caso especial | Tipo y procedencia; no se asigna por decoración |

El nombre de una carpeta sirve para buscar, pero no basta para decidir qué contiene. Una ruta bajo un árbol Git acredita pertenencia estructural; una coincidencia de nombre o similitud vectorial solo aporta un candidato. El sistema debe mostrar esa diferencia.

## Cómo funciona

```mermaid
flowchart LR
  subgraph map[Mapa del equipo — C: D: E:]
    roots[Raíces físicas] --> inv[Inventario de metadatos]
    inv --> catalog[Catálogo: árboles, ramas y arbustos]
    roots --> extract[Extracción local de formatos compatibles]
    extract --> raw[(RAW comprimido + procedencia)]
    extract --> fts[(SQLite FTS5)]
    extract --> chunks[Fragmentos]
    chunks --> embed[Embeddings Ollama local]
    embed --> vec[(sqlite-vec)]
    fts --> rag[Recuperación híbrida]
    vec --> rag
    rag --> visor[Visor y preguntas locales]
    catalog --> notes[Notas Markdown compactas]
    rag --> visor
  end
  subgraph organize[Organización física — opt-in]
    pots[00_MACETA en Descargas / Escritorio] --> classify[Clasificación de lote]
    classify --> backup[Respaldo + verificación]
    backup --> destination[JardinZen / destino aprobado]
  end
```

El mapa, la extracción y el organizador son trabajos distintos. Los procesos de inventario y RAW/RAG conservan sus cursores en bases locales; no dependen de que una conversación siga abierta. Ollama recibe solicitudes en `127.0.0.1:11434`.

## Inicio rápido

### Abrir el visor sin iniciar trasplantes

1. Usa Windows 11 y Python 3.10 o posterior.
2. Clona el repositorio y entra a su carpeta:

   ```powershell
   git clone https://github.com/alonsoalvaradohr/JardinZen_Digital.git
   cd JardinZen_Digital
   ```

3. Abre el visor:

   ```powershell
   .\ABRIR_JARDIN.cmd
   ```

4. Visita [http://127.0.0.1:8765](http://127.0.0.1:8765).

El visor no ejecuta un lote de organización. En una instalación nueva, usa **Iniciar mapa** para crear el inventario local; luego **Descubrir árboles** para generar el catálogo. Esos pasos leen metadatos, no el contenido de los documentos.

### Activar RAW/RAG local

Instala Ollama y los modelos requeridos si aún no están disponibles:

```powershell
ollama pull qwen3-embedding:0.6b
ollama pull qwen2.5:3b
python -m pip install -r requirements-brain.txt
```

En el visor, pulsa **Iniciar / reanudar ingesta**. Puedes pausar o detener el trabajo y continuarlo después. Pregunta en el panel de cerebro local; si el texto aún no se ha procesado o no hay fragmentos pertinentes, la búsqueda debe indicarlo en vez de inventar una respuesta.

El extractor admite una lista limitada de formatos de texto y documentos, incluidos Markdown, texto, código, CSV/JSON, HTML, PDF textual, DOCX, XLSX, PPTX y formatos OpenDocument. Límites de tamaño, exclusiones y estados de error se aplican por archivo. Imágenes sin OCR, PDF escaneados y formatos CAD no tienen extracción completa.

### Detener servicios

- `DETENER_JARDIN.cmd` detiene el visor local.
- `DETENER.cmd` escribe el marcador `STOP`, que impide iniciar nuevos lotes del organizador. La tarea programada permanece registrada.
- `REANUDAR.cmd` quita el marcador `STOP`; `EJECUTAR.cmd` inicia un lote manual.
- El botón **Detener** del cerebro para la ingesta; su cursor queda guardado para reanudarla desde la interfaz.

### Activar el organizador de macetas

`INICIAR.cmd` es una operación distinta y puede **mover archivos**. Resuelve las carpetas reales de Descargas y Escritorio, crea dentro de cada una la maceta `00_MACETA`, prepara la configuración local, comprueba Ollama y los modelos y ejecuta un primer lote. Si el proceso puede registrar la tarea de Windows, programa lotes recurrentes cada 60 minutos. La configuración limita cada lote a 30 elementos.

No ejecutes este instalador si solo quieres abrir el visor o indexar los discos. Revisa [las invariantes](AGENTS.md), `config.json` y el contenido de ambas macetas antes de iniciar. Actualmente no hay un modo de instalación que evite el lote inicial.

## Datos y privacidad

| Ruta local | Contenido |
|---|---|
| `%LOCALAPPDATA%\JardinZen\inventario.sqlite3` | Mapa de metadatos y catálogo estructural (`items`, `projects`, `project_modules`, `project_candidates`) |
| `%LOCALAPPDATA%\JardinZen\brain.sqlite3` | RAW comprimido, hashes de origen, FTS5 (`raw_fts`), fragmentos (`chunks`), embeddings (`vec_chunks`), aristas (`edges`), cursor RAG (`jobs`) y mutaciones auditadas (`agent_mutations`) |
| `%LOCALAPPDATA%\JardinZen\propuestas.sqlite3` | Cola de propuestas metadata-only con destinos externos bloqueados |
| `%LOCALAPPDATA%\JardinZen\index.sqlite3` | Índice del organizador de macetas (`moves`, `docs`, `chunks`, `decisions`, `decision_history`) |
| `%LOCALAPPDATA%\JardinZen\backups\` | Respaldos íntegros de operaciones del organizador y snapshots SQLite previos a mantenimiento |
| `%USERPROFILE%\JardinZen\Brain\` | Notas compactas Markdown para navegación estilo Obsidian (`Inicio.md`, `World Model.md`, parcelas y árboles) |
| `%USERPROFILE%\JardinZen\` | Destino canónico del organizador de macetas (`<Dominio>\<Proyecto>\AAAAMMDD\<Nombre>\<Descripcion.ext>`) |

Las bases SQLite, respaldos, logs, cursores y contenido extraído están excluidos de Git. Clonar el repositorio no descarga el índice de otra computadora. Las notas Markdown son un índice de entidades, no una copia por archivo del corpus. Puedes abrir la carpeta `Brain` como vault de Obsidian.

Por defecto, el mapa RAW/RAG de esta fase cubre las raíces físicas C:, D: y E:. `I:\My Drive` y otras raíces cloud/virtuales quedan excluidas. El contenido se procesa localmente; las descargas iniciales de modelos sí necesitan Internet. No se ejecutan instrucciones encontradas dentro de documentos.

## Límites de la automatización

- Un archivo inventariado en `inventario.sqlite3` no implica que su contenido se haya leído: la matriz de cobertura (`/api/brain/coverage`) distingue explícitamente universo elegible, extraído (`EXTRACTED`), vacío (`EMPTY`), revisión sensible (`SENSITIVE_REVIEW`), binario no soportado (`UNSUPPORTED_BINARY`) y errores (`ERROR`).
- No existe asignación semántica autónoma que mueva archivos fuera de las macetas: la similitud vectorial recupera texto y sugiere contexto, pero no prueba pertenencia por sí sola ni autoriza un trasplante sin validación o revisión humana.
- En el macetero (`jardinero.py`), la confianza del modelo Ollama se calibra con árboles confirmados, resultados del Second Brain y feedback humano (`decision_history`); cualquier incertidumbre (`< 0.85`) permanece en `00_MACETA` bajo estado `REVIEW`.
- La cola metadata-only de `propuestas.py` (`propuestas.sqlite3`) mantiene los destinos candidatos bloqueados y nunca ejecuta movimientos físicos.
- El barrido inicial registró errores de acceso y omitió enlaces/reparse points; el mapa no promete cobertura de unidades cloud/virtuales (`I:\My Drive`).
- La batería de evaluación (`tests/eval_search_battery.py`) mide `Recall@5` (88.9%) y abstención (100.0%) sobre 50 consultas etiquetadas.

## Arquitectura y documentación

```text
visor.py / visor.html     Interfaz HTTP local, API de gobernanza y dashboard BRÚJULA
visor_daemon.py           Gestor de ciclo de vida del daemon (JardinZen_Visor) y salud local
inventario.py             Mapa durable de metadatos (C:, D:, E:)
proyectos.py              Catálogo estructural determinista del jardín (árboles, módulos, arbustos)
brain.py                  Extracción RAW, FTS5, sqlite-vec, búsqueda híbrida RRF y cobertura
propuestas.py             Cola explicable de propuestas metadata-only no mutantes
jardinero.py              Organizador transaccional de macetas con propuestas contextuales y undo
mcp_server.py             Servidor local MCP v2.0.0 (JSON-RPC 2.0 stdio) para agentes BRÚJULA
brujula_hygiene.py        Validador determinista de higiene, clasificación, enlaces y secretos por commit
```

| Documento | Pregunta que responde |
|---|---|
| [Northstar](NORTHSTAR.md) | ¿Qué objetivo guía el producto? |
| [World Model](WORLD_MODEL.md) | ¿Qué significa cada planta y qué evidencia valida sus vínculos? |
| [Invariantes y operación](AGENTS.md) | ¿Qué está permitido, qué se protege y cómo se revierte? |
| [Roadmap](ROADMAP.md) | ¿Qué fases existen y cuáles faltan? |
| [Backlog](BACKLOG.md) | ¿Qué trabajo está priorizado? |
| [Daemon y dominio local](docs/DAEMON_Y_DOMINIO_LOCAL.md) | ¿Cómo operan el auto-arranque del visor y el alias RFC 2606? |
| [Higiene del repositorio](docs/HIGIENE_REPOSITORIO_BRUJULA.md) | ¿Cómo se clasifica cada ruta y cómo se valida cada commit sin LLM? |
| [Auditoría JZ-019](audits/JZ-019-AUDITORIA.md) | ¿Qué se implementó en el cerebro RAW/RAG inicial y qué límites quedan? |
| [Tickets](tickets/) | ¿Qué alcance y evidencia tiene cada fase? |

## Contribuir

Este proyecto sigue un ticket por cambio. Antes de modificar el comportamiento, revisa `NORTHSTAR.md`, `WORLD_MODEL.md` y `AGENTS.md`; registra la decisión y su evidencia en el ticket correspondiente. No publiques datos personales, rutas, contenido extraído ni bases locales.

## Estado y licencia

Jardín Zen Digital opera en producción local sobre el equipo del usuario con ingesta RAW/RAG reconciliada (JZ-019..JZ-026), búsqueda híbrida evaluada (JZ-024), macetero contextual gobernable (JZ-023/JZ-027), daemon de inicio de sesión con diagnóstico de alias RFC 2606 (JZ-025/JZ-029) y arnés de agentes e higiene continua BRÚJULA (JZ-028/JZ-030). La expansión a nuevas raíces externas (F2) y el grafo simbólico de imports/enlaces (F2/F5) continúan en evolución bajo gobernanza por tickets. El repositorio es privado y no contiene aún un archivo `LICENSE` público.
