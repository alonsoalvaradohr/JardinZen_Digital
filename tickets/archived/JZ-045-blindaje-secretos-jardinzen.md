# JZ-045 — Blindaje de config.json, DBs y rutas en JardinZen_Digital
Fecha: 2026-11-25
Prioridad: P0 · Tipo: Infra · Estado: completed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\JardinZen_Digital
- Rama Git: main · Commit base: HEAD (post-purga `5131dab`)
- Conexiones / Hardware: Python 3.x local
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: BRÚJULA v3.0.0

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
`config.json` versionado directamente y referencias a rutas locales de usuario (`E:\alons\...`, `I:\My Drive`) en documentación. Conteo inicial: 22 hallazgos en HEAD y 22 en historial (`private_path_win: 19`, `uuid: 3`).

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
`config.example.json` genérico, `.gitignore` bloqueando `*.sqlite3`, `*.db`, `.env`, `config.json` local, y `python brujula_hygiene.py --check` pasando con 0 errores.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: config.json -> config.example.json, .gitignore, docs con rutas de usuario en staging.
- NO TOCAR: Lógica core de `mcp_server.py` ni bases de datos en `%LOCALAPPDATA%\JardinZen\`.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: `python brujula_hygiene.py --check` retorna código 0 y `git ls-files *.sqlite3` vacío.
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 35 %     al cerrar: 50 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 10

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Purga de 22 hallazgos (19 rutas privadas y 3 UUIDs) en árbol e historial de JardinZen_Digital, conversión de config.json a config.example.json y blindaje de .gitignore.
- PUNTO:     main @ 5131dab; 0 secretos en HEAD e historial; árbol limpio.
- VISTO:     Conteo post-purga: HEAD=0, HIST=0; brujula_hygiene.py --check con código 0 y estado OK (155 archivos auditados); git ls-files *.sqlite3 vacío.
- CAUSA:     config.json versionado y rutas absolutas privadas (E:\alons, I:\My Drive) y UUIDs en documentación/scripts sustituidos por placeholders genéricos con git-filter-repo.
- SIGUIENTE: Ticket JZ-046: Sanitización de hardware UUIDs/MACs en CLISA_Deployment.
