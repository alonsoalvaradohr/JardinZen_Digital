# JZ-047 — Auditoría de rutas TeX/MATLAB y .gitignore en Tatto
Fecha: 2026-11-25
Prioridad: P1 · Tipo: Infra · Estado: completed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\Tatto
- Rama Git: main · Commit base: HEAD (`7428001`)
- Conexiones / Hardware: no aplica
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: LaTeX / CircuiTikZ + MATLAB

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
84 archivos en repo auditados. Línea base inicial mostraba 19 hallazgos en HEAD y 27 en historial (`private_path_win: 19` en HEAD, `27` en historial) correspondientes a rutas de desarrollo local (`E:\OneDrive\Proyectos\Tatto` y referencias a TeX Live local `C:\texlive\...`).

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
0 rutas absolutas locales (`C:\`, `E:\`) en archivos `.tex`/`.m`/docs y `.gitignore` blindado cubriendo `.aux`, `.log`, `.synctex.gz`, `.fdb_latexmk`, `.fls`, `.toc`, `.lof`, `.lot`, `.out`, `.bbl`, `.asv`, `.mat`.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: `.gitignore` y rutas relativas en scripts `.m` o headers `.tex` y docs en staging (`scratch\oss_staging\Tatto`).
- NO TOCAR: Coordenadas CircuiTikZ, lógica de osciloscopios ni estándares IEEE del circuito.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: `git grep -n "C:\\\\"` y `git grep -n "E:\\\\"` devuelven 0 coincidencias en HEAD; escaneo forense de adiciones de historial devuelve 0 coincidencias en código/docs.
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 45 %     al cerrar: 58 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 9

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Purga total de rutas absolutas Windows (HEAD=0, HIST=0) en árbol e historial de Tatto, sustitución por rutas relativas y blindaje de .gitignore para LaTeX/MATLAB.
- PUNTO:     main @ 7428001; 0 rutas privadas en HEAD e historial; árbol limpio.
- VISTO:     git grep -n "C:\\" / "E:\\" devuelve 0 coincidencias; escáner forense confirma HEAD=0 e HIST=0; audit_report.json actualizado (los 5 repos en 0).
- CAUSA:     Rutas E:\OneDrive\Proyectos\Tatto\ y C:\texlive\ en AGENTS.md, GOAL.md, PLAN.md, simscape_integrated_system.m y KnowledgeBase saneadas con git-filter-repo; .gitignore blindado.
- SIGUIENTE: Ticket JZ-048: Licencia AGPLv3, CITATION.cff, SPDX y Gobernanza en BioOS_Core.
