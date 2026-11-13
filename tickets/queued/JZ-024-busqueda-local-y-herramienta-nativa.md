# JZ-024 — Búsqueda local híbrida como herramienta nativa

**Estado:** en cola; ejecutar en un chat propio. **Prioridad:** P0. **Depende de:** JZ-022; puede consumir el mapa/decisiones de JZ-023. **Siguiente:** JZ-025.

## Objetivo

Investigar y construir una búsqueda local rápida, eficaz y explicable sobre el cerebro del Jardín, utilizable de forma repetible desde CLI y una interfaz de herramienta local (por ejemplo, MCP), acompañada por una skill de Codex. Flujo objetivo: buscar primero en el equipo; usar web solo cuando se solicite o la evidencia local sea insuficiente; después volver a consultar el cerebro local con lo aprendido, manteniendo clara la procedencia.

## Alcance de investigación e implementación

- Auditar por qué las consultas actuales devuelven cero resultados: normalización, FTS/tokenización, idioma español, filtros/estados, ranking vectorial, similitud, dimensiones/modelo, base vec/FTS, errores y formato de respuesta.
- Comparar búsqueda simbólica (FTS/BM25, nombres/rutas/metadatos), semántica (vectores) y grafo (relaciones FACT/candidatas); diseñar recuperación híbrida y ranking/reranking solo con evidencia medible.
- Implementar interfaz de búsqueda con filtros, límites de latencia, extractos, rutas/IDs, estado de fuente y explicación de por qué cada resultado coincide. No devolver un “0” opaco si falla el índice: exponer estado/error/fallback.
- Exponer un CLI estable y una interfaz local reutilizable por Codex (MCP/tool contract); crear una skill local que instruya el flujo local→web opcional→refinamiento local. Documentar qué clientes pueden usarla realmente: no afirmar que todos los programas/APIs del equipo la invocan automáticamente.
- Privacidad estricta: el contenido local no se envía a web ni a APIs remotas; una consulta web contiene solo el contexto que el usuario haya decidido compartir.
- Preparar conjunto de evaluación etiquetado con al menos 50 preguntas realistas, incluyendo las consultas del usuario que antes dieron cero resultados; medir Recall@5, cobertura, latencia y abstención. No optimizar pesos sin resultados.

## Criterios de aceptación

- Explica con evidencia la causa de los ceros y la corrección.
- Las búsquedas híbridas encuentran resultados positivos en preguntas con evidencia conocida y muestran fuente/cita reproducible; consultas sin evidencia dicen que no encontraron.
- CLI y herramienta local devuelven el mismo esquema/versionado; la skill describe el orden local/web/local y limitaciones de integración.
- Evaluación reproducible con métricas antes/después y sin depender de memoria conversacional.
- Commit local JZ-024, auditoría SHA-256, informe CRAIA de cinco líneas.

Plantilla obligatoria al cerrar el ticket:

```text
Resultado: …
Evidencia: …
Cambios y límites: …
Pruebas y commit: …
Handoff: JZ-025 …
```

## Handoff

Al cerrar JZ-024, iniciar un chat nuevo solo para JZ-025: arranque automático y nombre local del visor.
