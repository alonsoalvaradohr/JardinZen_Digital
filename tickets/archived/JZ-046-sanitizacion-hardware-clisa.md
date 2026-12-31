# JZ-046 — Sanitización de hardware UUIDs/MACs en CLISA_Deployment
Fecha: 2026-11-25
Prioridad: P0 · Tipo: Infra · Estado: completed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\CLISA_Deployment
- Rama Git: main · Commit base: HEAD (post-purga `e884a48`)
- Conexiones / Hardware: no aplica
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: CLISA Suite

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
Auditorías de hardware (`02_Hardware_Intelligence.md`, `IOMMU_GROUP_AUDIT.md`), README, configs y scripts shell contenían UUIDs de discos (`3e32894d...`), referencias de usuario privado (`/home/alonso/...`, `alonso`) en árbol e historial Git. Conteo inicial: 27 hallazgos en HEAD (`private_path_unix: 25`, `uuid: 2`) y 35 en historial (`private_path_unix: 33`, `uuid: 2`).

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
0 UUIDs reales, direcciones MAC o rutas de usuario hardcodeadas; reemplazo por `$USER`, `<DISK_UUID>`, `${CLISA_ROOT:-/opt/clisa}`, `${RND_WORKSPACE:-/opt/rnd_workspace}`, `${USER_LOCAL:-~/.local}`, `$HOME`; blindaje de `.gitignore` para Linux/Bash y sintaxis validada con `bash -n`.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: Scripts `.sh`, archivos `.md` de auditoría hardware, configuraciones y `.gitignore` en staging.
- NO TOCAR: Lógica de aislamiento IOMMU ni configuración Btrfs funcional.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: Escaneo regex de MACs/UUIDs/home_alonso devuelve 0 hallazgos sensibles; `bash -n` válido en todos los scripts `.sh`.
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 40 %     al cerrar: 55 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 8

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Purga total de 35 hallazgos sensibles (33 rutas privadas y 2 UUIDs) del árbol e historial de CLISA_Deployment, parametrización de usuario/hardware y blindaje de .gitignore.
- PUNTO:     main @ e884a48; 0 secretos en HEAD e historial; árbol limpio.
- VISTO:     Re-escaneo forense: HEAD=0, HIST=0; validación sintáctica bash -n exitosa en los 7 scripts shell; audit_report.json actualizado.
- CAUSA:     Rutas privadas /home/alonso/ y UUIDs de disco en configs, auditorías y scripts sustituidos por placeholders canónicos vía git-filter-repo y .gitignore blindado.
- SIGUIENTE: Ticket JZ-047: Auditoría de rutas TeX/MATLAB y .gitignore en Tatto.
