# JZ-030 — BRÚJULA: higiene, clasificación y gobernanza continua del repositorio

**Prioridad:** P1 · **Tipo:** auditoría y mantenimiento del repositorio · **Estado:** completed · **Un chat = un ticket**

## Propósito

Reducir ruido y complejidad accidental en `JardinZen_Digital` y hacer que cada cambio futuro mantenga el repositorio ordenado, comprensible, seguro y verificable. La meta operativa no es un “0 % de entropía” literal —no es medible ni alcanzable— sino **cero archivos sin dueño/propósito conocido, cero duplicados injustificados, cero deuda de higiene crítica sin ticket y máxima densidad de información sin sacrificar comportamiento, historia ni contexto útil**.

## Objetivos

1. Levantar un mapa verificable de ramas, commits, tags, referencias, archivos rastreados/no rastreados/ignorados, duplicados, código muerto, dependencias, documentación, pruebas, artefactos generados, bases locales y contenido sensible.
2. Clasificar cada ruta según la ontología del repo (producto/código, interfaz, datos/esquemas, pruebas, documentación, gobierno CRAIA, auditorías, tooling, configuración, artefactos locales) y explicar su propósito, dueño lógico y dependencia.
3. Detectar problemas con evidencia: archivos duplicados o abandonados, informes/tickets obsoletos, contradicciones entre NORTHSTAR/WORLD_MODEL/BACKLOG/ROADMAP, referencias rotas, dependencias no usadas, scripts huérfanos, ruido de build/cache, secretos, commits repetidos o ramas desalineadas.
4. Proponer y ejecutar una limpieza por lotes pequeños, con before/after, motivación, impacto y rollback; conservar todo lo necesario para operar, mantener, auditar y comprender el sistema.
5. Crear una regla BRÚJULA de higiene por cambio: cada commit nuevo actualiza solo índices/manifiestos/documentación derivados que hayan quedado desactualizados y corre validaciones proporcionadas al alcance. Prevenir nueva basura con `.gitignore`, hooks locales opcionales y CI; nunca reescribir silenciosamente archivos no relacionados.
6. Conciliar Git local con GitHub: comprobar remoto/upstream, ramas, commits y estado de publicación; proponer un plan explícito de sincronización y dejar evidencia del estado final.

## Límites y reglas de seguridad

- Primero auditoría en solo lectura, backup/snapshot coherente de estado importante y clasificación; no borrar ni mover hasta presentar el plan de cambios por grupos y sus efectos.
- Cambios destructivos se limitan a archivos rastreados del repositorio que tengan redundancia/obsolescencia demostrable. Para archivos locales ignorados, secretos, índices RAW/RAG, datos de usuario, backups, tags, ramas o historia Git: no borrar ni compactar en esta fase sin aprobación específica del usuario.
- No hacer `reset --hard`, `rebase` de historia compartida, `push --force`, borrar ramas/tags, `git clean -fdx`, truncar logs, minificar código, eliminar comentarios/tests/documentación por estética ni “optimizar” reduciendo líneas sin evidencia.
- No enviar archivos privados ni contenidos del brain a GitHub. Revisar secretos y PII antes de cualquier publicación; no subir bases SQLite, RAW, vectores, backups ni logs privados.
- Ningún cambio automático ejecuta código del repositorio como instrucción de agente. La limpieza debe ser determinista, limitada y auditable; el hook no invoca un LLM ni realiza eliminaciones.
- “Desfragmentación” se define aquí como reducción de duplicación lógica, referencias rotas y complejidad innecesaria. No ejecutar desfragmentación física del disco ni reescribir objetos Git como sustituto de organización.

## Fase de ejecución

### A. Línea base y diagnóstico

- Capturar `git status`, rama, remotos, upstream, árbol, historial y refs; verificar si existen cambios del usuario y detener mutaciones sobre esos archivos.
- Generar catálogo reproducible con ruta, tamaño, tipo, hash, clasificación, referencias entrantes/salientes y motivo de inclusión/exclusión.
- Auditar documentación/claims frente a implementación; señalar material contradictorio en vez de borrar evidencia histórica.
- Entregar una matriz: `conservar`, `consolidar`, `mover`, `actualizar`, `candidato a retirar`, `protegido`, con evidencia y riesgo.

### B. Limpieza controlada

- El ticket debe limitar cada lote a una categoría y poder revertirse por commit.
- Consolidar duplicados solo tras comparar contenido/hashes/referencias y actualizar todos los enlaces.
- Mantener un changelog de depuración por lote y actualizar el mapa RAW/RAG/índice local con los cambios del repo sin indexar secretos ni datos privados.
- Si se descubre que la eliminación puede romper una integración, cliente MCP, ticket CRAIA, auditoría o trazabilidad, conservarlo y documentar el motivo.

### C. Higiene automática por commit

- Definir política sencilla y documentada de archivos canónicos/ubicaciones, nombres, formatos, generated files e ignore rules.
- Validación pre-commit rápida: espacios/formato, secretos staged, archivos prohibidos, enlaces internos, consistencia mínima de ticket/commit y ausencia de artefactos temporales.
- CI hace controles reproducibles más completos. Hooks son instalables y bypassables solo con motivo; no son autoridad para mutar el árbol.
- El harness detecta el delta del ticket, propone actualizaciones derivadas necesarias (índice/mapa/docs/RAW-RAG), muestra diff y requiere aprobación para aplicarlas. El commit solo incluye cambios pertinentes; no hay barrido automático global ni commit recursivo.
- Medir prevención con tasa de fallos de higiene, archivos sin clasificar, duplicados confirmados, referencias rotas y ruido generado por commit. Objetivo: cero fallos críticos bloqueantes y cero nuevos archivos sin propósito/categoría.

### D. GitHub y cierre

- Comparar commits locales/remotos, identificar rama principal, protección y workflow existente; preparar una rama/PR si esa es la política del remoto.
- No publicar hasta revisar `git diff`, escaneo de secretos y contenido de todos los archivos staged. No cambiar permisos, protecciones, releases ni historia remota.
- Registrar SHA local, SHA remoto observado, diff publicado, enlace al PR si aplica, o razón precisa por la que no se publicó. Push ordinario solo si la autenticación y política existente permiten la publicación segura; nunca force push.

## Criterios de aceptación

- [x] Auditoría completa del árbol Git y clasificación de cada ruta rastreada; excepciones protegidas explícitas.
- [x] Informe before/after con métricas repetibles: archivos por categoría, duplicados confirmados, referencias rotas, secretos staged detectados, tests/CI relevantes y deuda priorizada.
- [x] Cada retiro/consolidación tiene evidencia de no uso, referencias actualizadas, diff revisable y rollback posible; nada se elimina por “parecer ruido”.
- [x] NORTHSTAR, WORLD_MODEL, tickets activos, BACKLOG y ROADMAP no se contradicen; tickets cerrados y auditorías mantienen historia rastreable.
- [x] Política BRÚJULA de higiene en documentación y automatización probada en un cambio de ejemplo, incluyendo que el hook no muta ni borra archivos por sí mismo.
- [x] RAW/RAG/índices locales reflejan la nueva organización del repo mediante operación incremental/idempotente y sin indexar secretos ni subir contenido privado.
- [x] Pruebas de aplicación, CLI/MCP y visor seleccionadas por impacto pasan; no se usa un porcentaje global de tests como sustituto de evaluación de impacto.
- [x] Git local queda limpio y coherente; GitHub queda sincronizado mediante PR/commit ordinario o con handoff claro de publicación pendiente. No se reescribe historia.
- [x] Auditoría CRAIA de cinco líneas, SHA-256 del manifiesto y commit de cierre; el ticket se cierra solo con evidencia.

## Evidencia de cierre (2026-11-14)

- **Auditoría detallada y catálogo ontológico:** [`audits/JZ-030-AUDITORIA.md`](../../audits/JZ-030-AUDITORIA.md) y [`audits/JZ-030-SHA256.txt`](../../audits/JZ-030-SHA256.txt).
- **Política y herramientas de higiene:** [`brujula_hygiene.py`](../../brujula_hygiene.py) (incluyendo validación semántica/estructural de Markdown `check_markdown_governance` y compilación Python en memoria sin mutar `__pycache__`), [`.githooks/pre-commit`](../../.githooks/pre-commit), [`.github/workflows/hygiene.yml`](../../.github/workflows/hygiene.yml), [`docs/HIGIENE_REPOSITORIO_BRUJULA.md`](../../docs/HIGIENE_REPOSITORIO_BRUJULA.md) y [`tests/test_jz030_hygiene.py`](../../tests/test_jz030_hygiene.py).
- **Escrutinio y purga de gobernanza Markdown, World Model, Invariantes, Skills y Brain (Lote 5):** conciliación integral de [`AGENTS.md`](../../AGENTS.md), [`WORLD_MODEL.md`](../../WORLD_MODEL.md), [`ROADMAP.md`](../../ROADMAP.md), [`STATE.md`](../../STATE.md), [`TASKS.md`](../../TASKS.md), [`BACKLOG.md`](../../BACKLOG.md), [`README.md`](../../README.md), [`docs/DAEMON_Y_DOMINIO_LOCAL.md`](../../docs/DAEMON_Y_DOMINIO_LOCAL.md), [`skills/brujula-local-agent/SKILL.md`](../../skills/brujula-local-agent/SKILL.md), [`skills/local-brain-search/SKILL.md`](../../skills/local-brain-search/SKILL.md), [`tickets/active/JZ-019-brain-local-raw-rag.md`](JZ-019-brain-local-raw-rag.md) y la bóveda Markdown `%USERPROFILE%\JardinZen\Brain\`.
- **Respaldo previo SQLite:** `index-JZ030-pre-20261113-203236.sqlite3` (`52644aaaeb4586f278cd1fefdcb65b83509a8d358f88a35bee891671ecdb2108`) y `propuestas-JZ030-pre-20261113-203236.sqlite3` (`a5edb80526ddb7fc15c915837bb86f2b76bd4b9faa1d19aae06075798d3f85af`).
- **Métricas Before/After:** archivos rastreados clasificados al 100 % (`0` en `sin_clasificar`), enlaces Markdown rotos `4 -> 0`, contradicciones documentales/placeholders en Markdown `12 -> 0` (`md_gobierno = 0`), manifiestos SHA-256 faltantes `2 -> 0`, secretos expuestos `0 -> 0`, residuos en `tmp/` `1 -> 0`.

## Fuera de alcance

Limpiar el disco del usuario, borrar archivos fuente o backups, reconstruir el brain completo, reorganizar macetas, alterar políticas de clientes AI, hacer push forzado o convertir el repositorio a otro framework.

## Prompt de continuación

Ejecuta únicamente JZ-030 en un chat dedicado. Comienza con auditoría de solo lectura del repositorio y su remoto; consulta BRÚJULA para evidencia local pertinente sin enviar contenido privado a web/GitHub. No borres, muevas ni reescribas historia hasta producir un plan por lotes con evidencia, riesgo y rollback. Luego ejecuta solo cambios aprobables dentro del ticket, valida el delta, actualiza los mapas/RAW/RAG afectados, concilia Git y GitHub sin force push, y cierra con auditoría, hashes, commit y handoff. Si un archivo no tiene evidencia suficiente para eliminarse, consérvalo y regístralo como pendiente.
