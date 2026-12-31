# JZ-051 — Licencia CERN-OHL-S v2, CITATION.cff, SPDX y Gobernanza en Tatto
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
Estado previo: License: None; 0 archivos de atribución técnica o normas de contribución de esquemáticos IEEE. 0 cabeceras SPDX.

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
LICENSE (CERN-OHL-S-2.0), CITATION.cff, CONTRIBUTING.md (incluyendo reglas de ortogonalidad 90°, aislamiento de símbolos, capas `\begin{pgfonlayer}{background}` e IEEE), CODE_OF_CONDUCT.md, .github/* y SPDX en .tex/.m principales.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: LICENSE, CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, .github/*, comentario SPDX `% SPDX-License-Identifier: CERN-OHL-S-2.0` en `.tex`/`.m`.
- NO TOCAR: Geometría del circuito ni macros de `circuitikz`. Lógica matemática de scripts `.m`. Sin push a remoto.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: Validación YAML de CITATION.cff y plantillas issue con `yaml.safe_load`. Verificación de diff estricto SPDX y ausencia de rutas absolutas (`C:\`, `E:\`).
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`.
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 10 %     al cerrar: 35 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 6

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Blindaje de autoría moral/legal y gobernanza comunitaria en Tatto incorporando LICENSE (CERN-OHL-S-2.0), CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, plantillas GitHub y cabeceras SPDX en módulos TeX y MATLAB.
- PUNTO:     main @ 24afbe6; arbol limpio, 7 artefactos de gobernanza creados y 16 modulos (.tex, .m) con cabecera SPDX.
- VISTO:     Conteo: 7 artefactos de gobernanza (.github, LICENSE, CITATION.cff, CONTRIBUTING, CoC); 16 fuentes con SPDX; validacion YAML ok (safe_load); diff verificado exclusivamente para SPDX; 0 rutas privadas.
- CAUSA:     Ausencia previa de licencia oficial CERN-OHL-S v2, metadatos academicos CITATION.cff, pautas comunitarias IEEE y cabeceras SPDX.
- SIGUIENTE: Ticket JZ-052: Licencia Apache 2.0, CITATION.cff, SPDX y Gobernanza en CLISA_Deployment.
