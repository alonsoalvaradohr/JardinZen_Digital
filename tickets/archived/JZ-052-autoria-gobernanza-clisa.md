# JZ-052 — Licencia Apache 2.0, CITATION.cff, SPDX y Gobernanza en CLISA_Deployment
Fecha: 2026-11-25
Prioridad: P1 · Tipo: Infra · Estado: completed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\CLISA_Deployment
- Rama Git: main · Commit base: HEAD (`e884a48`)
- Conexiones / Hardware: no aplica
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: CLISA Suite

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
Estado previo: License: None; 0 archivos de atribución técnica o normas de gobernanza comunitaria/hardware. 0 cabeceras SPDX en scripts shell.

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
LICENSE (Apache-2.0), CITATION.cff, CONTRIBUTING.md (con directrices de adaptación de perfiles hardware, modularidad IOMMU, entorno Wayland/Sway sin UUIDs/rutas privadas y commits semánticos), CODE_OF_CONDUCT.md (Contributor Covenant v2.1), .github/* (.github/PULL_REQUEST_TEMPLATE.md y .github/ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml}) y cabeceras SPDX debajo del shebang en todos los scripts `.sh` (7 archivos).

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: LICENSE, CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, .github/*, comentario SPDX `# SPDX-License-Identifier: Apache-2.0` y `# Copyright (C) 2024-2026 Alonso Alvarado Hernández <alonsoalvaradohr>` en `.sh` respetando shebang.
- NO TOCAR: Lógica de scripts de despliegue ni configuraciones funcionales Btrfs/IOMMU/Sway. Sin push a remoto.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: Validación YAML de CITATION.cff y plantillas issue con `yaml.safe_load`. Verificación sintáctica `bash -n` en todos los scripts `.sh` (7/7 OK) y escaneo regex con 0 rutas privadas ni UUIDs reales.
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`.
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 12 %     al cerrar: 28 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 5

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Blindaje de autoría moral/legal y gobernanza comunitaria en CLISA_Deployment incorporando LICENSE (Apache-2.0), CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, plantillas GitHub y cabeceras SPDX en todos los scripts shell.
- PUNTO:     main @ 60a31be; arbol limpio, 7 artefactos de gobernanza creados y 7 scripts .sh con cabecera SPDX.
- VISTO:     Conteo: 7 artefactos de gobernanza (.github, LICENSE, CITATION.cff, CONTRIBUTING, CoC); 7 scripts con SPDX; validacion YAML ok (safe_load); bash -n 7/7 exitoso; 0 UUIDs o rutas privadas.
- CAUSA:     Ausencia previa de licencia oficial Apache 2.0, metadatos academicos CITATION.cff, pautas de contribucion hardware seguro y cabeceras SPDX.
- SIGUIENTE: Ticket JZ-053: Rediseño visual del README.md de BioOS_Core (Inicio de Fase 3: Transformacion Visual).
