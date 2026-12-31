# JZ-038 — Grafo Simbólico Multi-Lenguaje (`AST` / `#include` / `imports` / `links`) y Localizador PageRank (`Fase F2`)

**Prioridad:** P1 · **Tipo:** Fase F2 Roadmap / Grafo de Código (RepoGraph & LocAgent) / Ontología Simbólica · **Estado:** completed · **Regla BRÚJULA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md` / `ROADMAP.md` F2)

En `ROADMAP.md` (línea 81) y `WORLD_MODEL.md` (línea 33), la **Fase F2 — Estructura simbólica** está marcada como el siguiente hito estructural del Jardín: extraer *enlaces Markdown, imports/dependencias soportadas y definiciones de código* con aristas tipadas por procedencia (`FACT`), sin confundir jamás similitud vectorial con dependencia real.

Hoy `brain.sqlite3` tiene `33,106` aristas `contained_in` (mera contención de carpeta física), pero **cero (`0`) aristas de relaciones entre archivos o símbolos (`links_to`, `imports`, `includes`, `defines_symbol`)**. Inspirado en los papers **RepoGraph (`arXiv:2410.14684`)**, **LocAgent (`arXiv:2503.09089`)** y el algoritmo **Personalized PageRank de Aider RepoMap**, este ticket construye el motor simbólico determinista para tus tres dominios de ingeniería: **Python** (`JardinZen_Digital`), **C/C++/Arduino `.h`/`.cpp`/`.ino`** (`kinetix-repo` / `CryoNode`) y **TypeScript/JavaScript/Markdown** (`LaBot-Venue-System` y bóveda `Brain`).

---

## 2. Diagnóstico: Resultado Observado Hoy vs. Resultado Deseado y Esperado

| Dimensión | Qué veo hoy (Resultado actual / Vacío en F2) | Resultado Esperado (Métrica verificable) | Resultado Deseado (Valor en el AI OS BRÚJULA) |
|---|---|---|---|
| **1. Relaciones en `brain.edges`** | `SELECT relation, count(*) FROM edges GROUP BY relation` devuelve únicamente `('contained_in', 33106)`. No existe ninguna arista `links_to`, `imports` ni `includes`. | Extracción estática determinista (100% libre de LLM) poblando `edges` con relaciones `imports`, `includes` y `links_to` verificables (`state='FACT'`, `score=1.0`, `method='static_symbol_parser'`). | El World Model sabe qué archivo `.cpp`/`.ino` incluye a `shared_protocol.h`, qué módulo Python importa a `brain.py` y qué documento Markdown enlaza a cada ticket o evidencia. |
| **2. Índice de Símbolos de Código (`code_symbols`)** | Cuando un agente necesita cumplir la regla BRÚJULA *"Leer funciones, no archivos"*, tiene que adivinar con `rg -n` dónde está definida una función o struct. | Nueva tabla indexada `code_symbols` en `brain.sqlite3` (`doc_id`, `project_path`, `symbol_name`, `kind` [`function`, `class`, `struct`, `enum`, `macro_const`], `line_start`, `line_end`, `signature`). | Localización instantánea ($< 15\text{ ms}$) de cualquier función, clase o `struct` de protocolo UART entre millones de líneas sin abrir archivos completos. |
| **3. Mapa de Repositorio por Centralidad (`PageRank`)** | No existe forma de pedirle a BRÚJULA: *"Dame las 10 funciones y archivos estructuralmente más importantes para `calibracion Z` en `kinetix-repo`"*. | Algoritmo `compute_repo_map(project_path, query_terms, top_k=10)` basado en **Personalized PageRank (PPR)** sobre el grafo de dependencias y símbolos, expuesto en `mcp_server.py` (`get_repo_map`) y en `visor.py` (`/api/brain/repomap`). | El carril de **Diagnóstico en 10 minutos** recibe en una sola llamada MCP el mapa topológico exacto de las funciones e includes relevantes en $< 200\text{ ms}$. |

---

## 3. Diseño Técnico Basado en Evidencia (Parsers Deterministas + Personalized PageRank)

1. **Módulo `grafo_simbolico.py` (Zero-LLM, Determinista y Seguro):**
   - Opera leyendo el contenido ya extraído en `brain.documents` (`raw_gzip`) o los archivos de los 14 árboles Git confirmados en `inventario.projects`, sin ejecutar código jamás:
     * **Python (`.py`):** `ast.parse()` extrae `FunctionDef`, `AsyncFunctionDef`, `ClassDef` (con `lineno`, `end_lineno`, firma de argumentos) y sentencias `Import` / `ImportFrom` resueltas contra los módulos del mismo árbol.
     * **C/C++/Arduino (`.h`, `.hpp`, `.c`, `.cpp`, `.ino`):** Parser léxico de expresiones regulares seguras con conteo de llaves que extrae directivas `#include "..."`, definiciones `struct` / `class` / `enum`, constantes críticas (`#define` / `constexpr`) y firmas de funciones con sus rangos de líneas.
     * **TypeScript/JavaScript (`.ts`, `.tsx`, `.js`, `.jsx`):** Extrae `import ... from '...'`, `export function/class/interface/const` y sus líneas.
     * **Markdown (`.md`):** Extrae enlaces relativos `[<label>](<target>)` y wikilinks `[[<target>]]`, resolviéndolos hacia el `doc_id` o ruta canónica en `brain.documents`.
2. **Personalized PageRank (PPR) sin Dependencias Externas Pesadas:**
   - Implementado en Python puro con diccionarios de adyacencia (factor de amortiguamiento $\alpha = 0.85$, 15 iteraciones de potencia convergen en $< 25\text{ ms}$ para grafos de 10,000 nodos).
   - El vector de personalización (teleportación) asigna peso mayor a los archivos y símbolos cuyos nombres coincidan con los `query_terms` del ticket, propagando relevancia hacia los encabezados (`.h`) y módulos centrales de los que dependen.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Cero ejecución de código analizado y cero modificación de repositorios externos:** `grafo_simbolico.py` solo lee texto y escribe en `%LOCALAPPDATA%\JardinZen\brain.sqlite3` (`code_symbols` y `edges`).
- **Clasificación ontológica en `brujula_hygiene.py`:** Registrar `grafo_simbolico.py` en `ROOT_CODE_FILES` (`producto/codigo`) para mantener `0` archivos en `sin_clasificar`.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Extracción Multi-Lenguaje Verificada):** `grafo_simbolico.py` indexa los símbolos y aristas de los árboles Git confirmados (incluyendo `JardinZen_Digital`, `kinetix-repo` y `LaBot-Venue-System_canonical_workspace`), registrando miles de símbolos en `code_symbols` (38,433 símbolos reales) y aristas `imports`, `includes` y `links_to` en `edges` con `state='FACT'` (13,185 nuevas aristas FACT).
- [x] **CA-2 (Localizador PageRank en `< 200 ms`):** `compute_repo_map()` devuelve los archivos y símbolos más relevantes con su ruta, firma y rango `line_start..line_end` de manera ultra-rápida y convergente.
- [x] **CA-3 (Integración MCP y Visor):** Nueva herramienta MCP `get_repo_map` en `mcp_server.py` (e integración con `open_code_window` de `JZ-037` para usar `code_symbols` directamente) y endpoint `/api/brain/repomap` visible en `visor.py` / `visor.html`.
- [x] **CA-4 (Suite de Pruebas Completa):** `tests/test_jz038_symbolic_graph.py` prueba la extracción exacta sobre fixtures de Python, C/C++ (`shared_protocol.h` + `.ino`), TypeScript y Markdown, así como la convergencia y ordenamiento de PageRank.
- [x] **CA-5 (Gobernanza BRÚJULA):** Mover ticket a `tickets/active/`, actualizar `ROADMAP.md` (Fase F2 $\rightarrow$ **Ejecutada**), `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `TASKS.md`, generar `audits/JZ-038-AUDITORIA.md` y `audits/JZ-038-SHA256.txt`, y pasar `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un chat nuevo)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-038` definido en `tickets/queued/JZ-038-grafo-simbolico-multilenguaje-f2.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `WORLD_MODEL.md`, `ROADMAP.md` y `tickets/queued/JZ-038-grafo-simbolico-multilenguaje-f2.md`. Usa las herramientas BRÚJULA para inspeccionar cómo se define la tabla `edges` en `brain.py` y cómo se listan los árboles Git en `inventario.sqlite3` (`projects`).
2. [R] Razonamiento con evidencia:
   - Comprueba las filas actuales de `edges` en `brain.sqlite3` y los árboles Git disponibles en `inventario.sqlite3`.
   - Diseña el esquema de `code_symbols` y las reglas de resolución de rutas relativas para `imports` (Python/TS), `#include` (C/C++/INO) y enlaces Markdown (`links_to`).
3. [U/J] Implementación del Grafo Simbólico y Personalized PageRank:
   - Crea `grafo_simbolico.py` (y regístralo en `ROOT_CODE_FILES` de `brujula_hygiene.py`) con parsers estáticos 100% deterministas (sin LLM) para Python (`ast`), C/C++/Arduino, TS/JS y Markdown.
   - Implementa la indexación incremental en `brain.sqlite3` (`code_symbols` y aristas `imports`, `includes`, `links_to`, `defines_symbol` en `edges`).
   - Implementa `compute_repo_map(project_path, query_terms, top_k=10)` mediante Personalized PageRank ($\alpha=0.85$) sobre el grafo del proyecto.
   - Expón `get_repo_map` en `mcp_server.py` (y conecta `open_code_window` con `code_symbols`) y añade el endpoint `/api/brain/repomap` en `visor.py` / `visor.html`.
4. [V/L] Ejecución e indexación sobre los árboles reales y validación:
   - Ejecuta la indexación simbólica sobre los árboles Git confirmados en `brain.sqlite3` y mide el conteo de símbolos y nuevas aristas `FACT`.
   - Crea y ejecuta `tests/test_jz038_symbolic_graph.py`.
   - Ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre BRÚJULA:
   - Mueve el ticket a `tickets/active/JZ-038-grafo-simbolico-multilenguaje-f2.md`, actualiza `ROADMAP.md` (marcando F2 como Ejecutada), `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md` y `TASKS.md`.
   - Genera `audits/JZ-038-AUDITORIA.md` y `audits/JZ-038-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, guarda el handoff en `brujula_handoffs`, haz commit local y entrega el resumen de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`). Prohibido hacer push o iniciar otro ticket.
```
