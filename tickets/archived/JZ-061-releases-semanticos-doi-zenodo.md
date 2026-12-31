# JZ-061 — Releases Semánticos Iniciales y Registro DOI (Zenodo)
Fecha: 2026-11-25
Prioridad: P2 · Tipo: Feature · Estado: closed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: GitHub `alonsoalvaradohr` (5 repositorios públicos)
- Rama Git: main · Commit base: HEAD
- Conexiones / Hardware: GitHub API vía `gh`
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: no aplica

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
5/5 releases semánticos publicados en GitHub:
- `BioOS_Core`: `v8.5.0`
- `JardinZen_Digital`: `v3.0.0`
- `hil-rtos-digital-twin`: `v1.0.0`
- `Tatto`: `v1.0.0` (con asset descargable `master_integrated_v2_clean.pdf` adjunto)
- `CLISA_Deployment`: `v1.0.0`
Todos con notas arquitectónicas completas, licencia y bloque de citación `CITATION.cff`.

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
Tag y Release público oficial emitido en los 5 repositorios públicos con notas arquitectónicas y asset de esquema en Tatto; checklist instructivo de registro de DOI permanente en Zenodo documentado para el usuario.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: Git tags/releases en los 5 repositorios y checklist de activación DOI Zenodo.
- NO TOCAR: Código fuente ni repositorios privados ajenos. Cumplido estrictamente.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: `gh release list -R alonsoalvaradohr/<repo>` muestra el release publicado en cada uno de los 5 repositorios. Cumplido 5/5.
- Asset verificado: `gh release view v1.0.0 -R alonsoalvaradohr/Tatto` reporta `master_integrated_v2_clean.pdf` (68,632 bytes).
- Resumen de 5 líneas (`save_ticket_handoff`).
- Cortacircuitos: Concluido en < 5 minutos.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 32 %     al cerrar: 35 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 4 min

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Emitir releases semanticos publicos en 5 repositorios y registrar guia paso a paso DOI Zenodo.
- PUNTO:     Releases: BioOS_Core v8.5.0, JardinZen_Digital v3.0.0, hil-rtos v1.0.0, Tatto v1.0.0, CLISA v1.0.0.
- VISTO:     5/5 releases creados en GitHub con notas y CITATION.cff; Tatto incluye master_integrated_v2_clean.pdf.
- CAUSA:     Cierre exitoso del roadmap open-source y preservacion de prioridad intelectual (prior art).
- SIGUIENTE: Roadmap OSS finalizado (JZ-042 a JZ-061). Habilitar DOI Zenodo mediante OAuth web.
