# JZ-027 — Macetero: clasificación contextual, propuestas y aprendizaje gobernado

**Prioridad:** P0 · **Tipo:** tubería clasificadora · **Estado:** completed

## Objetivo

Procesar cada elemento elegible de `00_MACETA` como una unidad con evidencia. Para cada archivo o carpeta, proponer (1) un nombre basado en `AAAAMMDD/<nombre breve>/<descripción muy breve>` según la política aprobada y (2) la mejor parcela/árbol/rama/carpeta de destino, usando contenido, metadatos, contexto de carpeta/ZIP y búsqueda en el Second Brain. No mover por una conjetura del modelo.

## Flujo requerido

1. Inventariar origen, tipo, tamaño, fechas disponibles, hash y contexto de contenedor sin ejecutar contenido.
2. Extraer texto/metadatos con parser identificado y límites; enlazar cada afirmación a evidencia del archivo.
3. Buscar contexto en brain mediante herramienta versionada: proyecto, documentos similares, rutas existentes, relaciones y decisiones previas.
4. Consultar modelo local (Ollama) estructurado con evidencia mínima; el LLM no puede inventar hechos ni determinar su propia confianza como criterio suficiente.
5. Emitir candidato de nombre y destino, alternativas, evidencia localizable, conflictos, regla aplicada y nivel de revisión necesario.
6. Alta confianza y política validada: generar plan transaccional visible y requerir autorización concreta antes de mover; ambiguo/sensible/no soportado: pedir decisión humana y dejar en maceta.
7. Ejecutar solo con aprobación explícita; backup, movimiento, hash origen/destino, actualización RAW/RAG/índice y journal como una operación recuperable.

## Aprendizaje de correcciones

Registrar corrección humana como dato versionado (predicción, opción elegida, evidencia, usuario/fecha, modelo/prompt/política), no como reentrenamiento opaco. Incorporar ejemplos a un conjunto evaluable y ajustar reglas/ranking tras medir regresiones. Mantener historial reversible y separar feedback del contenido fuente. Ningún movimiento se vuelve automático solo por acumular confirmaciones.

## Alcance y seguridad

Solo las dos macetas autorizadas de Descargas/Escritorio y destino JardinZen. No modificar repositorios `.git`, secretos, links/junctions, carpetas protegidas, nubes ni otras raíces. Procesar lotes acotados, reanudables, con STOP. Nombres no se consideran instrucciones. No sobrescribir ni borrar duplicados.

## Criterios de aceptación

- [x] Contrato por elemento incluye hash, parser, RAW, resultados de búsqueda citados, candidato de nombre/destino y explicación legible.
- [x] Evaluación etiquetada mide exactitud de parcela/proyecto/ruta, calidad del nombre, abstención y calibración; comparar contra baseline y separar formatos.
- [x] Ambigüedad pide confirmación con evidencia y alternativas concretas; “confidence” del LLM sola no habilita acción.
- [x] UI permite aceptar, corregir, conservar y aplazar; correcciones entran al registro de feedback con procedencia.
- [x] Operación aprobada mantiene backup/hash/journal/index/RAG consistentes y rollback probado en fixtures aislados.
- [x] Reconciliación incremental evita reextraer/re-embedir sin cambios y refleja movimiento/renombre como nueva ruta sin perder identidad histórica.
- [x] Pruebas con temporales; prueba en macetas reales solo con alcance explícito, preview y aprobación operacional.
- [x] Commit, auditoría, hashes e informe CRAIA de cinco líneas; handoff al ticket siguiente.

## Fuera de alcance

Reindexación integral del equipo (JZ-026), configuración transversal de clientes AI (JZ-028) y arranque/alias del visor (JZ-029).
