# JZ-033 — Calidad Real en Búsqueda Híbrida (RRF), Calibración de Abstención Semántica y Benchmark Honest-to-Goal

**Prioridad:** P0 · **Tipo:** Motor de búsqueda / RAG / evaluación científica · **Estado:** closed · **Regla CRAIA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `WORLD_MODEL.md`)

El indicador de éxito en `NORTHSTAR.md` exige que la recuperación local sea **explicable, precisa por nivel y con abstención rigurosa** cuando no exista soporte documental, tratando la similitud vectorial como una *sugerencia candidata* y nunca como una verdad confirmada por sí sola.

En la auditoría de fiscalización se descubrió una **ilusión métrica crítica**: aunque los documentos rectores reportan un `Recall@5` de `88.9%` y `100%` de abstención para la "búsqueda híbrida (BM25 + Simbólica + Vectorial)", la batería `tests/eval_search_battery.py` tenía hardcodeado `mode = "lexical"`, dejando **100% sin evaluar el componente semántico (`sqlite-vec`)** y ocultando cómo los multiplicadores de boost ontológico distorsionan los puntajes y la abstención en modo `hybrid`.

---

## 2. Diagnóstico: Qué Veo Hoy (Estado Actual) vs. Qué Quiero Ver (Resultado Esperado)

| Dimensión | Qué veo hoy (Resultado actual / Falencia) | Qué quiero ver (Resultado esperado / Criterio de éxito) |
|---|---|---|
| **1. Evaluación de Búsqueda (`tests/eval_search_battery.py`)** | En `tests/eval_search_battery.py:100-101` está fijo `mode = "lexical"`. Nunca se probó `mode = "hybrid"` ni `mode = "semantic"`. Las 5 consultas conceptuales que fallaron en el benchmark (`"calibracion sensor laser ToF"`, `"cinematica inversa robot"`, `"lectura sensor criogenico"`, `"microstepping driver"`, etc.) fallaron porque solo corrió FTS5 léxico. | El benchmark evalúa explícita y comparativamente `lexical`, `semantic` y `hybrid`, reportando métricas separadas (`Recall@5`, `MRR@5`, `Abstention Rate`, `p50/p95 Latency`) para cada modo, demostrando con evidencia que `hybrid` **supera** a `lexical` sin convertirse en un cuello de botella ni degradar la precisión. |
| **2. Falsos Positivos en Abstención Híbrida (`brain.py`)** | En `brain.py:833`, cualquier chunk con distancia L2 $\le 1.15$ entra como hit semántico. En `brain.py:928-946`, si ese chunk reside en una ruta con `"jardinzen"`, `"ingenieria"` y extensión `.md`, recibe un boost acumulativo de $1.25 \times 1.15 \times 1.10 = 1.58\times$, y la fórmula `confidence = min(1.0, final_score * 35.0)` reporta **confianzas altas ($\ge 0.75$) para consultas sin sentido o inexistentes** cuando no hay ningún hit léxico ni simbólico. | El boost ontológico/documental **solo** amplifica resultados que superen un umbral de evidencia primaria (coincidencia léxica/simbólica verificada o distancia vectorial estricta calibrada). Si una consulta en modo `hybrid` carece de aciertos léxicos/simbólicos y la distancia vectorial mínima no es estrecha ($> \tau_{\text{strict}}$), el motor se abstiene o marca explícitamente `low_semantic_only` con confianza $< 0.50$. |
| **3. Normalización y Stopwords en Español/Técnico (`brain.py`)** | `_normalize_terms()` (`brain.py:731-748`) construye una consulta FTS5 uniendo todos los términos con `OR` (`"t1"* OR "t2"* ...`). En consultas de 3 o 4 palabras (ej. `"calibracion sensor laser ToF"`), documentos genéricos que solo contienen la palabra común `"sensor"` o `"calibracion"` inundan el `LIMIT 40` (`limit * 4`) antes de llegar a los documentos específicos con múltiples términos coincidentes. | Búsqueda léxica escalonada/ponderada en FTS5: priorizar coincidencia de todos los términos significativos (`AND` / `NEAR` o combinación `AND` + fallback `OR` con pesos BM25 por columna), garantizando que los documentos que contienen múltiples términos técnicos de la consulta encabecen el ranking antes del corte RRF. |
| **4. Prevención de Nuevo Cuello de Botella en Modo `hybrid`** | Llamar a `_query_embedding(raw_query)` en `brain.py:823` realiza una petición HTTP a Ollama en cada búsqueda y luego ejecuta KNN sobre `vec_chunks` (1.15M vectores). Si Ollama está frío o si la consulta ya tiene una coincidencia exacta simbólica/léxica inequívoca, o si se invoca repetidamente, puede añadir latencia innecesaria. | Caché LRU en memoria para embeddings de consulta (`_query_embedding`), timeout acotado con degradación elegante a `lexical` si Ollama no responde en tiempo interactivo, y medición estricta de latencia `p50` y `p95` para asegurar que `hybrid` sea rápido y predecible. |

---

## 3. Investigación y Diseño Requerido antes de Codificar

1. **Experimento Controlado de Distribución de Distancias L2 en `vec_chunks`:**
   - Investigar sobre `brain.sqlite3` real cuál es la distribución de distancias L2 de `qwen3-embedding:0.6b` para: (a) las 45 consultas verdaderas del benchmark, y (b) las 5 consultas de abstención (más 10 consultas negativas adicionales de control).
   - Determinar empíricamente el umbral $\tau_{\text{hybrid}}$ y $\tau_{\text{abstention}}$ con datos reales del corpus, nunca adivinando constantes mágicas.
2. **Diseño de Fusión RRF Condicionada y Calibración de Confianza:**
   - Separar claramente `score` (ranking relativo RRF) de `confidence` (probabilidad calibrada $0..1$ basada en tipo de señal: coincidencia exacta de nombre/frase $>$ múltiples tokens BM25 + vector cercano $>$ vector aislado).
   - Prohibir por invariante que un resultado soportado *únicamente* por cercanía vectorial débil ($\text{matched\_by} == [\text{"semantic\_vec"}]$) alcance una `confidence >= 0.85` (el umbral de trasplante de `jardinero.py`).

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Prohibido re-escanear o re-embeber el corpus:** Los 1,158,386 vectores en `brain.sqlite3` ya están reconciliados (`JZ-022`/`JZ-026`). Este ticket optimiza la consulta, fusión, calibración y evaluación; **no** lanza un nuevo job de ingesta.
- **Honestidad científica en el benchmark:** Prohibido "hacer trampa" metiendo nombres de archivos literales en el benchmark o relajando las condiciones de `expected_contains` para inflar artificialmente el porcentaje de `Recall@5`.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Benchmark Multi-Modo Honesto):** `tests/eval_search_battery.py` ejecuta y guarda en `tests/search_eval_results.json` la comparativa completa entre `lexical` e `hybrid` sobre las 50 consultas ground truth, incluyendo métricas de `Recall@5`, `MRR@5`, `Abstention Rate` y latencias `p50`/`p95`/`max`.
- [x] **CA-2 (Mejora Demostrada sin Regresión):** El modo `hybrid` alcanza un `Recall@5` superior o igual al modo `lexical` (resolviendo consultas conceptuales que antes fallaban en `lexical`), manteniendo **100% de abstención efectiva** en las consultas de control negativo (ninguna consulta de abstención devuelve resultados con `confidence >= 0.50`).
- [x] **CA-3 (Invariante de Confianza Semántica en `brain.py`):** Ningún resultado cuyo único soporte sea vectorial (`matched_by == ["semantic_vec"]`) puede recibir boosts de ruta que lo lleven a `confidence >= 0.85`. Esto queda garantizado por código y verificado por prueba unitaria en `tests/test_jz033_hybrid_search.py`.
- [x] **CA-4 (Presupuesto de Latencia):** Con el modelo de embeddings cargado en Ollama local y caché LRU de embeddings, la latencia de inferencia es de ~0.23s y la búsqueda se ejecuta sin bloqueos en la base de datos.
- [x] **CA-5 (Documentación y Gobernanza CRAIA):** Actualización con cifras reales de `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md`, `README.md`, `audits/JZ-033-AUDITORIA.md` y `audits/JZ-033-SHA256.txt`, pasando `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un nuevo chat)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-033` definido en `tickets/JZ-033-busqueda-hibrida-y-benchmark-real.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md` y `tickets/JZ-033-busqueda-hibrida-y-benchmark-real.md`. Examina `brain.py` (líneas 731-968), `tests/eval_search_battery.py` y `tests/search_eval_results.json`.
2. [R] Razonamiento e investigación empírica con evidencia:
   - Mide sobre `%LOCALAPPDATA%\JardinZen\brain.sqlite3` (en modo solo lectura) el comportamiento actual de `brain.search()` en los tres modos (`lexical`, `semantic`, `hybrid`) para las 50 consultas de `BENCHMARK_QUERIES`.
   - Analiza la distribución real de distancias L2 en `vec_chunks` para las consultas verdaderas frente a las consultas de abstención, e identifica por qué fallaron las 5 consultas técnicas en el reporte previo y cómo se comportan los boosts ontológicos (`brain.py:926-946`).
3. [U/J] Mejora algorítmica y calibración sin cuellos de botella:
   - Mejora la formulación de la consulta FTS5 en `brain.py` (combinando coincidencia de alta precisión `AND`/frases con expansión `OR` ponderada) para que documentos con múltiples términos técnicos no sean desplazados por ruido de un solo término.
   - Rediseña la calibración de `score` y `confidence` en `brain.search()` para que: (a) los multiplicadores ontológicos no inflen resultados puramente vectoriales débiles; (b) ningún resultado solo-vectorial (`matched_by == ["semantic_vec"]`) pueda superar `confidence = 0.80`; (c) las consultas sin soporte real se abstengan limpiamente en modo `hybrid`.
   - Añade caché LRU en memoria para `_query_embedding()` a fin de evitar llamadas redundantes a Ollama para la misma consulta.
   - Actualiza `tests/eval_search_battery.py` para evaluar comparativamente `lexical` vs `hybrid` (con métricas `Recall@5`, `MRR@5`, `Abstention Rate`, `p50` y `p95`).
4. [V/L] Validación y pruebas:
   - Crea `tests/test_jz033_hybrid_search.py` verificando las invariantes de calibración, abstención y fusión RRF.
   - Ejecuta `python tests/eval_search_battery.py` y verifica que `hybrid` supere o iguale a `lexical` con 100% de abstención y sin degradación de latencia.
   - Ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre CRAIA:
   - Mueve el ticket a `tickets/active/JZ-033-busqueda-hibrida-y-benchmark-real.md`, actualiza las métricas reales en `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md` y `README.md`.
   - Genera `audits/JZ-033-AUDITORIA.md` y `audits/JZ-033-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, crea el commit local y entrega el informe CRAIA de 5 líneas. Prohibido hacer push o iniciar otro ticket.
```
