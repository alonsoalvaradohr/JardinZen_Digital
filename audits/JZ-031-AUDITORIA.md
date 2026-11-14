# Auditoría de cierre CRAIA — JZ-031 Visor sin datos

**Resultado:** reparada carga del dashboard local.  
**Fecha:** 2026-11-14 · **Repositorio:** `E:\alons\Downloads\JardinZen_Digital`

## Diagnóstico

El `<script>` inline de `visor.html` tenía un delimitador `}` faltante al cerrar `render(d)`. `node --check` devolvía `SyntaxError: Unexpected end of input`. El navegador no ejecutaba el script, así que no se inicializaban render, navegación ni solicitudes de carga; por eso quedaban los valores iniciales y paneles “Cargando…”. Además, `/api/overview` hacía `PRAGMA quick_check` en cada visita y tardaba 10.36 s.

## Cambios y verificación

- Añadido el cierre de `render()` y prueba `tests/test_jz031_dashboard.py`; Node compila los scripts inline.
- La bandeja de revisión y la bitácora BRÚJULA cargan directamente desde sus endpoints y muestran errores accionables separados del resumen general.
- Filas identificables como fixtures (`test-*`, `unit-test*`, `archivo_prueba`) se excluyen de la vista de actividad real; no se borran de SQLite. El endpoint reporta cuántas ocultó.
- El resumen usa un `SELECT 1` de solo lectura para conectividad y deja explícito que integridad completa no se ejecutó durante la visita.
- Reiniciado únicamente `JardinZen_Visor`; tarea `JardinZen_Jardinero` no modificada.
- UI verificada en Edge: 3,415,257 entradas de inventario, 13 proyectos en mapa, 47 revisiones, 9 elementos omitidos por política, cobertura del job (2,918,993 recorridos, 1,158,386 vectores), 5 decisiones de fixture ocultas y estado de alias explícito.
- `/api/overview`: HTTP 200, 5.31 s, 89,468 bytes; `/api/reviews/queue`: 47 registros; `/api/health`: healthy, loopback `127.0.0.1:8765`.
- Pruebas: `tests.test_jz031_dashboard` + `tests.test_jz029_dashboard`, 6/6 pasaron; `py_compile visor.py`; `git diff --check` sin errores.

## Informe CRAIA de cinco líneas

1. Resultado: cargadores y render del visor reparados; raíz era llave faltante en JavaScript, no pérdida de datos del brain.
2. Evidencia: vista Edge muestra mapa, arboleda, macetas, job RAW/RAG y 47 revisiones; overview HTTP 200 y 5.31 s.
3. Trazabilidad: fixtures de pruebas ocultos de actividad real pero conservados en SQLite; cinco elementos reportados como fixtures.
4. Seguridad: solo cambió visor/test/documentación; no se tocó corpus, tarea Jardinero, decisiones ni movimientos fuente.
5. Pruebas y handoff: 6/6 pruebas, Node syntax check, commit de cierre JZ-031 y manifiesto SHA-256; revisar cobertura semántica/bench en ticket propio.

**Limitación:** el endpoint `/api/brain/coverage` puede seguir tardando por agregaciones del corpus. No bloquea los paneles principales; optimizar esa consulta queda fuera de este arreglo.
