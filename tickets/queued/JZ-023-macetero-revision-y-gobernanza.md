# JZ-023 — Macetero: revisión y gobernanza

**Estado:** en cola; ejecutar en un chat propio. **Prioridad:** P0. **Depende de:** JZ-022. **Siguiente:** JZ-024.

## Objetivo

Hacer que el organizador de `00_MACETA` sea comprensible y corregible: que Alonso vea qué se clasificó, qué se movió, qué se omitió, por qué quedó en REVIEW y qué decisión falta. No cambiar el alcance autorizado de las macetas ni trasplantar casos dudosos.

## Evidencia inicial

- Hay 22 movimientos históricos `COMPLETE`, sin movimientos fallidos en la consulta previa.
- SQLite conserva 46 decisiones `REVIEW` y 45 fuentes seguían presentes. El panel/API mostraba una cola menor y confundía el contador del último lote con la cola total.
- La última corrida terminó con código 0, movió 0, examinó 5 elementos y omitió 9; el código omite de nuevo los REVIEW sin cambio.
- `decisions.reason` guarda una firma tamaño/mtime, no el motivo humano. Los registros encontrados mencionaban contenido no extraíble y confianza baja, pero no explicaban todas las decisiones persistidas.
- La tarea `JardinZen_Jardinero` ejecuta el organizador cada 60 minutos; no es el visor.

## Alcance y límites

- Auditar todas las razones actuales y distinguir `REVIEW`, omitido por política, sensible, no extraíble, inestable y fallo.
- Construir una bandeja con conteo acumulado, motivo legible, evidencia del contenido/metadatos, árbol/dominio candidato, destino/nombre propuestos y confianza calibrada.
- Añadir acciones explícitas y auditadas para corregir destino, aprobar/reintentar, mantener en revisión o descartar la propuesta. Recalcular cuando el usuario cambie una decisión; no ocultar la cola por ser “sin cambios”.
- Toda operación física conserva respaldo verificado, hash, journal y rollback. Repositorios y fuentes fuera de `00_MACETA` permanecen fuera del alcance.
- Probar con fixtures/copias controladas; no ejecutar una campaña de movimientos reales ni reescribir los 22 casos históricos como parte de pruebas.

## Criterios de aceptación

- Panel de maceta reconcilia las 46 decisiones con su origen, evidencia y estado actual; los contadores globales no dependen del último lote.
- Una decisión manual queda visible en el historial y no se vuelve a clasificar silenciosamente.
- Pruebas demuestran aprobar, corregir, mantener REVIEW, reintentar sin duplicar y rollback verificable.
- Ningún movimiento nuevo se hace sin una decisión válida y evidencia suficiente; todos los cambios son auditables.
- Commit local JZ-023, auditoría SHA-256 e informe CRAIA de cinco líneas.

Plantilla obligatoria al cerrar el ticket:

```text
Resultado: …
Evidencia: …
Cambios y límites: …
Pruebas y commit: …
Handoff: JZ-024 …
```

## Handoff

Al cerrar JZ-023, entregar el estado de la cola y continuar en chat nuevo con JZ-024, solo búsqueda local/herramienta nativa.
