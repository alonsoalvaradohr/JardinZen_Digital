# Auditoría JZ-024 — Búsqueda local híbrida y herramienta nativa

**Fecha:** 2026-11-13  
**Ticket:** JZ-024 (P0)  
**Alcance:** Diseñar e implementar búsqueda local híbrida y explicable sobre el cerebro del jardín (%LOCALAPPDATA%\JardinZen\brain.sqlite3 e index.sqlite3), combinando recuperación léxica FTS5 (BM25), semántica vectorial (sqlite-vec + Ollama) y simbólica (rutas/nombres), fusionadas por Reciprocal Rank Fusion (RRF k=60); construir CLI nativo con salida JSON y texto, endpoint de búsqueda en visor con snippets y explicaciones, servidor MCP stdio y skill local-first para agentes; evaluar con una batería ground truth de 50 consultas.

## 1. Diagnóstico de la causa raíz de consultas previas con cero resultados

La auditoría del código base previo en `brain.py` y `jardinero.py` identificó las siguientes fallas críticas:
1. **Tokenización léxica y términos exactos:** `brain.search` anterior generaba consultas FTS5 únicamente como términos disyuntivos exactos sin comodines de prefijo (`"termino"` en vez de `"termino"*`). Esto causaba cero resultados en búsquedas de nombres de archivo compuestos (ej. `jardinzen_root`, `DM556`, `INICIAR.ps1`) y variaciones morfológicas.
2. **Filtrado agresivo e indiscriminado de stop words en español:** Preguntas naturales como `¿Qué es JardinZen?` o `calibracion de motor` sufrían descarte de tokens con acentos/puntuación o sobre-filtrado.
3. **Umbral restrictivo de distancia vectorial:** La distancia euclidiana L2 devuelta por `vec_chunks` oscila comúnmente entre `0.70` y `1.10`. El código previo descartaba cualquier distancia `> 0.65`, lo que apagaba silenciosamente la recuperación semántica en casi todas las consultas reales.
4. **Falta de canal simbólico directo:** Búsquedas por rutas completas de Windows con barras invertidas (`\`) fallaban o no ponderaban adecuadamente los nombres de archivo.

## 2. Cambios implementados

1. **Motor de búsqueda híbrido (`brain.py`):**
   - Función `_normalize_terms(query)`: preserva frases exactas entre comillas, limpia puntuación interrogativa y filtra stop words en español preservando raíces semánticas.
   - Búsqueda simbólica directa sobre la tabla `documents` para coincidencia inmediata de nombres de archivo y rutas.
   - Búsqueda léxica FTS5 BM25 con soporte de prefijos (`*`) y frases exactas.
   - Búsqueda semántica vectorial local mediante `sqlite-vec` sobre `vec_chunks` con soporte de parámetro `k` y umbral calibrado L2 <= 1.15.
   - Algoritmo de **Fusión Recíproca de Rangos (RRF, k=60)** con factores de ponderación calibrados:
     - Léxico FTS5: factor x1.2
     - Simbólico de nombre/ruta: factor x1.5
     - Semántico vectorial: factor proporcional a la similitud `(1.0 + sim_factor)`
   - Boosting ontológico transparente:
     - Ruta canónica `JardinZen`: x1.25
     - Árbol temático formal (`Referencias`, `Ingenieria`, etc.): x1.15
     - Formato documental estructurado (`.md`, `.docx`, `.pdf`, `.txt`, `.json`, etc.): x1.10
     - Penalización para logs o artefactos efímeros (`.system_generated`, `task-`): x0.70
   - Explicabilidad transparente: cada resultado incluye su desglose exacto de aportes y confianza normalizada (0..1).

2. **CLI Unificado (`jardinero.py` y `BUSCAR.cmd`):**
   - Subcomando `search` extendido con argumentos `--limit`, `--mode (hybrid|lexical|semantic)` y `--format (text|json)`.
   - Soporte dual: consume `brain.py` prioritariamente y fallback automático sobre `index.sqlite3` para documentos ya trasladados en el jardín físico.
   - `BUSCAR.cmd` adaptado para invocar la nueva salida estructurada y legible.

3. **Visor Web Local (`visor.py` y `visor.html`):**
   - Endpoint `/api/brain/search` habilitado para recibir parámetros de consulta `q`, `mode` y `limit`.
   - Interfaz interactiva de búsqueda rápida en `visor.html` con selector de modo (Híbrida / Léxica / Semántica), botón de búsqueda directa, tarjetas de resultados enriquecidas con snippets, rutas verificables, badges de método y explicaciones de ranking.

4. **Infraestructura MCP y Skill de Agentes:**
   - Creación de `mcp_server.py`: servidor Model Context Protocol sobre stdio (JSON-RPC 2.0) que expone las herramientas `search_local_brain` y `ask_local_brain` para agentes (Claude Desktop, Codex, Antigravity).
   - Creación de la skill `local-brain-search` (`skills/local-brain-search/SKILL.md` y sincronizada en `.codex/skills/`): define el flujo operativo local-first (Local → Web opcional → Refinamiento local) y políticas de privacidad estricta.

## 3. Evaluación ground truth (50 consultas)

- Script reproducible: `tests/eval_search_battery.py`
- Registro detallado de evaluación: `tests/search_eval_results.json`
- **Resultados obtenidos:**
  - Total de consultas evaluadas: 50
  - Consultas con evidencia esperada: 45
  - **Recall@5:** 40/45 (**88.9%**)
  - **Abstención correcta (sin alucinación de coincidencia exacta):** 5/5 (**100.0%**)
  - **Latencia promedio:** 2.03s por consulta sobre el índice completo.
- **Suite de pruebas unitarias (`tests/`):**
  - 23 pruebas pasando exitosamente (5 específicas de búsqueda en `test_search.py` + 18 de gobernanza, movimientos y seguridad en `test_governance.py`).

## 4. Límites de seguridad AGENTS.md respetados

- Todas las operaciones sobre el corpus y los índices son exclusivamente de **solo lectura**.
- 100% offline y local en `127.0.0.1`; sin telemetría remota.
- No se iniciaron tareas de JZ-025. Handoff preparado para la siguiente iteración.
