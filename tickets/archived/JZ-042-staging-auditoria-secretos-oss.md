# JZ-042 — Staging aislado y auditoría de secretos en los 5 repositorios
Fecha: 2026-11-25
Prioridad: P0 · Tipo: Infra · Estado: pending
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital (staging en scratch\oss_staging\)
- Rama Git: main · Commit base: HEAD
- Conexiones / Hardware: GitHub CLI (gh) autenticado; gitleaks/trufflehog o escáner local
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: no aplica

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
0 repositorios auditados con escáner forense completo sobre historial Git; 5 repositorios privados pendientes de apertura pública.

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
Reporte consolidado en scratch/oss_staging/audit_report.json con el conteo exacto de secretos, rutas privadas y archivos sensibles en el historial completo de los 5 repositorios.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\ (clones espejo para inspección).
- NO TOCAR: Repositorios originales en producción, ramas remotas en GitHub, bases brain.sqlite3 / inventario.sqlite3.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: Test-Path scratch/oss_staging/audit_report.json y conteo impreso por repositorio.
- Commit local (si aplica en staging) + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: ___ %     al cerrar: ___ %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: ___

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  <qué se logró y cómo se verifica>
- PUNTO:     <rama @ commit_sha; estado final>
- VISTO:     <resultado numérico de auditoría por repo>
- CAUSA:     <hallazgos críticos archivo:línea>
- SIGUIENTE: Ticket JZ-043: Purga de túneles, SSH y rutas privadas en hil-rtos-digital-twin.
