# JZ-050 — Licencia GPLv3, CITATION.cff, SPDX y Gobernanza en hil-rtos-digital-twin
Fecha: 2026-11-25
Prioridad: P0 · Tipo: Infra · Estado: completed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\hil-rtos-digital-twin
- Rama Git: main · Commit base: `f80f593` (post JZ-043) -> Final: `e416f3d`
- Conexiones / Hardware: no aplica
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: PREEMPT_RT

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
Al inicio: License: None; sin archivo CITATION.cff ni guía CONTRIBUTING.md para colaboradores de tiempo real/embebidos.
Al cierre: 7 artefactos de gobernanza creados (`LICENSE`, `CITATION.cff`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/ISSUE_TEMPLATE/bug_report.yml`, `.github/ISSUE_TEMPLATE/feature_request.yml`), 18 módulos principales (Python, C++, Shell) con cabecera SPDX incorporada.

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
LICENSE (GNU GPLv3), CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, .github/*, y cabeceras SPDX en módulos Python/C++/Shell principales.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: LICENSE, CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, .github/*, comentarios SPDX en línea 1-2 de fuentes.
- NO TOCAR: Lógica de control RTOS, `RULES.md` ni `COMMAND_EXECUTION_AUDIT.md`.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: Validación YAML de CITATION.cff + sintaxis de Python (`py_compile`) y Shell (`bash -n`) intacta; 0 secretos.
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 10 %     al cerrar: 25 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 5

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Blindaje de autoría moral/legal y gobernanza comunitaria en hil-rtos-digital-twin incorporando LICENSE (GPL-3.0), CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, plantillas GitHub y cabeceras SPDX en módulos principales.
- PUNTO:     main @ e416f3d; arbol limpio, 7 artefactos de gobernanza creados y 18 modulos (Python, C++, Shell) con cabecera SPDX.
- VISTO:     Conteo: 7 artefactos de gobernanza (.github, LICENSE, CITATION.cff, CONTRIBUTING, CoC); 18 fuentes con SPDX; validacion YAML ok; py_compile ok; bash -n ok; 0 secretos en arbol.
- CAUSA:     Ausencia previa de licencia oficial GPLv3, metadatos academicos CITATION.cff, pautas de desarrollo RTOS/PREEMPT_RT y cabeceras SPDX.
- SIGUIENTE: Ticket JZ-051: Licencia CERN-OHL-S v2, CITATION.cff, SPDX y Gobernanza en Tatto.
