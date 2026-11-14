# JZ-031 — Visor: reparar carga de datos, trazabilidad y estados visibles

**Prioridad:** P0 · **Estado:** completado · **Incidente:** dashboard vivo sin datos visibles

## Objetivo

Restaurar el renderizado y la carga de información real en el visor local, mostrando cada panel aunque otro endpoint falle o tarde. No tocar contenido fuente ni reiniciar/reindexar RAW/RAG para resolver un problema de presentación.

## Evidencia inicial

- El navegador muestra valores por defecto y “Cargando…” en revisión y trazabilidad.
- `/api/health`, `/api/reviews/queue`, `/api/brujula/history`, `/api/brain/status`, `/api/inventory/status` y `/api/proposals/status` responden.
- `/api/overview` tarda ~10 s; `/api/brain/coverage` excede 10 s.
- Node `--check` sobre el script inline de `visor.html` falla con `SyntaxError: Unexpected end of input`; revisión identifica un cierre faltante que hace inválido todo el bloque JS.
- La bitácora recibía registros de prueba etiquetados `test-*`/`unit-test*` como si fueran actividad real.

## Alcance

- Corregir la sintaxis y añadir una validación automatizada que compile todos los bloques JS inline del HTML.
- Evitar verificaciones completas de integridad SQLite en cada carga de la página. La pantalla puede probar conectividad de solo lectura; `quick_check`/`integrity_check` se ejecutan mediante auditoría explícita.
- Hacer que bandeja de macetas y BRÚJULA se carguen en solicitudes independientes del resumen general, con errores legibles/reintentables y sin estado infinito de carga.
- Excluir del panel de actividad real las filas explícitamente identificadas como fixtures de prueba, preservándolas en SQLite para auditoría.
- Reiniciar solo el proceso del visor para cargar el código actualizado; no tocar `JardinZen_Jardinero` ni sus tareas.

## Límites

No alterar, borrar, mover ni renombrar archivos fuente, decisiones, movimientos, logs ni datos del brain. No ejecutar barrido, clasificación, propuesta de macetero o actualización masiva del índice. Una fila sintética se oculta de la vista de actividad real, no se elimina de la base.

## Criterios de aceptación

- [x] Todos los `<script>` inline pasan `node --check`; prueba de regresión falla si falta un delimitador.
- [x] Con visor reiniciado, revisión y BRÚJULA renderizan datos y errores de forma independiente; no quedan indefinidamente en “Cargando…”.
- [x] `/api/overview` responde con resumen sin ejecutar comprobación completa de integridad por visita; informa que esa comprobación no se ejecutó.
- [x] La UI presenta cobertura, proyectos, macetas y job disponibles; cargadores del brain, propuestas, revisión y BRÚJULA no dependen del render general.
- [x] Fixtures identificables no se muestran como operaciones reales; se conservan en las bases.
- [x] `/api/health` y endpoints clave responden tras reinicio; `JardinZen_Jardinero` conserva configuración y estado.
- [x] Pruebas relevantes pasan; auditoría, hashes SHA-256 e informe CRAIA de cinco líneas preparados para el commit de cierre.

## Cierre

Corregido el `}` faltante tras `renderBrujula(d.brujula)`, que dejaba inválido el bloque `<script>` completo. Se añadieron cargadores independientes para macetero y BRÚJULA, estados visibles ante error y exclusión visual de fixtures identificados, sin borrarlos de SQLite. El resumen ya no ejecuta `PRAGMA quick_check` en cada visita y etiqueta SQLite como accesible, no como integridad certificada. Node validó el script inline; 6 pruebas del dashboard pasaron. La interfaz fue recargada y mostró mapa, árboles, macetas, 47 decisiones de revisión, 5 entradas de decisión excluidas de vista por fixture y el estado real del job RAW/RAG. El endpoint overview pasó de 10.36 s a 5.31 s en medición local. No se cambió `JardinZen_Jardinero` ni el corpus.
