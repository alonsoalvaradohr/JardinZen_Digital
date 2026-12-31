# JZ-049 — Licencia AGPLv3, CITATION.cff, SPDX y Gobernanza en JardinZen_Digital
Fecha: 2026-11-25
Prioridad: P0 · Tipo: Infra · Estado: completed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\JardinZen_Digital
- Rama Git: main · Commit base: `5131dab` (post JZ-045) -> Final: `626f4f2`
- Conexiones / Hardware: Python 3.x
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: BRÚJULA v3.0.0

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
Al inicio: License: None; 0 archivos CITATION.cff, 0 plantillas de comunidad ni cabeceras SPDX.
Al cierre: 7 artefactos de gobernanza creados (`LICENSE`, `CITATION.cff`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/ISSUE_TEMPLATE/bug_report.yml`, `.github/ISSUE_TEMPLATE/feature_request.yml`), 7 archivos `.py` con cabecera SPDX incorporada.

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
LICENSE (GNU AGPLv3), CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, .github/*, SPDX en .py principales, y `python brujula_hygiene.py --check` en PASS (0 errores).

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: LICENSE, CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, .github/*, cabecera SPDX en .py, mapa/clasificación si brujula_hygiene lo exige.
- NO TOCAR: Lógica de mcp_server.py o scripts SQLite.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: `python brujula_hygiene.py --check` pasa al 100% sin archivos sin clasificar ni enlaces rotos. Validación YAML de CITATION.cff y py_compile exitosos.
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 12 %     al cerrar: 26 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 4

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Blindaje de autoría moral/legal y gobernanza comunitaria en JardinZen_Digital incorporando LICENSE (AGPL-3.0), CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, plantillas GitHub y cabeceras SPDX.
- PUNTO:     main @ 626f4f2; árbol limpio, 7 artefactos de gobernanza creados y 7 archivos .py con cabeceras SPDX.
- VISTO:     Conteo: 7 artefactos de gobernanza incorporados; 7 archivos .py con SPDX verificados con py_compile; CITATION.cff validado vía yaml.safe_load; brujula_hygiene.py --check OK (155 archivos, 0 errores).
- CAUSA:     Ausencia previa de licencia oficial AGPL-3.0, metadatos de citación académica, plantillas comunitarias y encabezados SPDX.
- SIGUIENTE: Ticket JZ-050: Licencia GPLv3, CITATION.cff, SPDX y Gobernanza en hil-rtos-digital-twin.
