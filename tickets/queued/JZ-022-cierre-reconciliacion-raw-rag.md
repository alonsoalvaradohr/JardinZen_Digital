# JZ-022 — Cierre verificable de RAW/RAG

**Estado:** en cola; ejecutar en un chat propio después del prompt incluido en el handoff de esta planificación.  
**Prioridad:** P0. **Depende de:** JZ-021. **Siguiente:** JZ-023.

## Objetivo

Cerrar correctamente el job 1 ya recorrido: contrastar la tabla real de chunks con los contadores del job, corregir el estado terminal persistido como `running/embedding` aunque la cola esté vacía, y dejar un reporte final legible. No iniciar otro barrido ni recalcular embeddings ya existentes.

## Evidencia inicial que debe volver a comprobarse

- El último estado observado: 2,918,993/2,918,993 filas recorridas; 1,158,386/1,158,386 chunks embebidos; 0 pendientes.
- La tabla `jobs` seguía en `running/embedding`, con `embedded` rezagado 432 frente al conteo de chunks; Ollama estaba `idle`.
- Se registraron 96 errores, 571 documentos en revisión sensible, 804 vacíos, 3,680 binarios no compatibles y 2,762,356 omitidos. No asumir que “omitido” equivale a contenido indexado.
- En el historial hay reintentos/timeouts de embeddings. Auditar eventos y registros actuales; no inferir que se corrigieron solo porque `pending=0`.

## Alcance y seguridad

- Primero hacer backup SQLite online verificable y conservar el backup anterior.
- Leer `AGENTS.md`, `NORTHSTAR.md`, `WORLD_MODEL.md` y el estado vivo antes de tocar la base.
- Implementar compatibilidad idempotente para fases heredadas (`embedding`/`embed_drain`) y una reconciliación que solo marque `complete` si los chunks realmente están todos embebidos, el conteo de pendientes es cero y no queda worker activo.
- Cuadrar el contador acumulado del job con el estado real sin reinsertar ni borrar chunks/vectores. Revisar y clasificar los 96 errores individualmente por tipo; preservar sensibilidad y exclusiones.
- Verificar reinicio/cierre, visor, `PRAGMA integrity_check` en copia y contadores finales. Mantener archivos fuente intactos; no tocar I: ni otras raíces.

## Criterios de aceptación

- Job 1 queda terminal (`complete` o `complete_with_errors`, según errores explicados), con `pending=0`, totales reconciliados y explicación de toda diferencia.
- Ningún job 3, ninguna duplicación de documentos/chunks y cursor final conservado.
- El visor distingue “recorrido completo”, “RAG completo” y errores/omisiones.
- Backup e integridad comprobados; pruebas de la transición de fase heredada y del cierre idempotente pasan.
- Commit local único para JZ-022; sin push.

## Entregables CRAIA

1. `audits/JZ-022-AUDITORIA.md` con estado anterior/final, consultas y errores resueltos o pendientes.
2. `audits/JZ-022-SHA256.txt` con hashes de los archivos del ticket.
3. Un informe final de exactamente cinco líneas: resultado; evidencia/contadores; cambios y límites; pruebas+commit; handoff JZ-023.
4. Actualizar `STATE.md`, `BACKLOG.md`, `ROADMAP.md` y marcar JZ-021/JZ-022 según la evidencia real.

Plantilla obligatoria al cerrar el ticket:

```text
Resultado: …
Evidencia: …
Cambios y límites: …
Pruebas y commit: …
Handoff: JZ-023 …
```

## Handoff

Al cerrar JZ-022, iniciar un chat nuevo exclusivamente para JZ-023. No combinar la bandeja del macetero, la búsqueda ni el daemon con este ticket.
