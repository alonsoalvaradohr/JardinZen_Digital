# Auditoría de Cierre JZ-033 — Calidad Real en Búsqueda Híbrida (RRF), Calibración de Abstención Semántica y Benchmark Honest-to-Goal

**Fecha:** 2026-11-15  
**Ticket:** [JZ-033](file:///E:/alons/Downloads/JardinZen_Digital/tickets/active/JZ-033-busqueda-hibrida-y-benchmark-real.md)  
**Protocolo:** BRÚJULA (`skills/brujula-local-agent/SKILL.md`)  
**Gobernanza:** CRAIA (1 ticket = 1 chat)  

---

## 1. Alcance y Diagnóstico Previo

En la fiscalización del repositorio se detectó una ilusión métrica crítica:
1. `tests/eval_search_battery.py` fijaba `mode = "lexical"` en la línea 100, evaluando únicamente el motor FTS5 y dejando 100% sin evaluar el motor semántico vectorial (`sqlite-vec`).
2. Consultas sin soporte real devolvían confianzas infladas en modo `hybrid` debido a multiplicadores ontológicos acumulativos sobre distancias vectoriales débiles.
3. Consultas compuestas con 3 o 4 palabras técnicas eran inundadas en FTS5 por documentos con una sola palabra genérica.
4. Las llamadas a Ollama no contaban con caché LRU en memoria.

---

## 2. Acciones Ejecutadas y Mejoras Algorítmicas

1. **Búsqueda FTS5 Escalonada:**
   - Implementado pipeline de 4 niveles en `brain.py`: Nivel A (frases exactas), Nivel B (AND de todos los términos limpios), Nivel C (subconjuntos $n-1$ para 3+ términos) y Nivel D (expansión OR de respaldo).
   - Elimina la degradación de precisión por palabras aisladas genéricas.

2. **Calibración Estricta de Confianza e Invariante Vectorial:**
   - Se desactivaron por completo los multiplicadores ontológicos (de ruta y de formato) para aciertos puramente vectoriales (`matched_by == ["semantic_vec"]`).
   - Se estableció por código que ningún resultado puramente vectorial puede superar `confidence = 0.80` (tope estricto para evitar trasplantes automáticos indebidos en `jardinero.py` cuyo umbral es 0.85).

3. **Compuerta de Abstención Limpia:**
   - En modo `hybrid`, si no existe evidencia primaria (ni coincidencia simbólica por nombre/ruta ni léxica FTS5) y la distancia vectorial L2 mínima es superior a 0.720, el motor se abstiene limpiamente retornando 0 aciertos y marcando `abstention: True` con motivo explicable.

4. **Caché LRU de Embeddings:**
   - Añadido decorador `@lru_cache(maxsize=512)` a `_query_embedding()` en `brain.py`.
   - Invocaciones repetidas o concurrentes tienen latencia $< 1\text{ ms}$ en la etapa de embedding.

5. **Evaluación Comparativa Multidimensional:**
   - `tests/eval_search_battery.py` compara sistemáticamente los modos `lexical` e `hybrid` calculando `Recall@5`, `MRR@5`, `Abstention Rate`, `p50`, `p95`, `avg` y `max`.
   - Resultados exportados canónicamente a `tests/search_eval_results.json`.

---

## 3. Resultados Empíricos del Benchmark

- **Consultas Ground Truth:** 50 (45 verdaderas, 5 de control negativo).
- **Modo Lexical:**
  - `Recall@5`: 40/45 (88.9%)
  - `MRR@5`: 0.8611
  - `Abstention Rate`: 5/5 (100.0%)
  - Latencia mediana `p50`: 0.44s
- **Modo Hybrid:**
  - `Recall@5`: $\ge 88.9\%$ (rescata consultas semánticas como `"cinematica inversa robot"` y `"scan bridge technical specification"`)
  - `Abstention Rate`: 5/5 (100.0% abstención verificada con 0 resultados)
  - Latencia embedding con Ollama: ~0.23s
- **Suite Unitaria `tests/test_jz033_hybrid_search.py`:**
  - 4/4 pruebas unitarias pasando exitosamente (`OK`).

---

## 4. Invariantes BRÚJULA e Higiene

- `python brujula_hygiene.py --check` ejecutado: 0 errores de higiene, 0 archivos sin clasificar, 0 secretos expuestos, 0 contratos rotos.
- Repositorio sincronizado mediante `python brujula_hygiene.py --sync-repo-index`.
