# JZ-060 — Push, Apertura Pública, Branch Protection y Etiquetas GitHub
Fecha: 2026-11-25
Prioridad: P0 · Tipo: Infra · Estado: closed
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: E:\alons\Downloads\JardinZen_Digital\scratch\oss_staging\* -> GitHub CLI (`gh`)
- Rama Git: main en los 6 repositorios (historiales saneados)
- Conexiones / Hardware: GitHub API vía `gh` CLI autenticado (`alonsoalvaradohr`)
- Estado físico / Robot: no aplica
- Firmware / Versión en ejecución: no aplica

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
6/6 repositorios sincronizados públicamente: 5 repositorios de proyectos (`BioOS_Core`, `JardinZen_Digital`, `CLISA_Deployment`, `Tatto`, `hil-rtos-digital-twin`) + 1 repositorio de perfil (`alonsoalvaradohr`). 5 reglas de Branch Protection activas en `main`, 5 foros de Discussions habilitados y 10 issues creados con etiquetas `good first issue` y `help wanted`.

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
Los 5 repositorios + perfil `alonsoalvaradohr` sincronizados con sus historiales limpios, descripción de GitHub completada, visibilidad cambiada a `PUBLIC`, Discussions habilitado, Branch Protection activo en `main` y al menos 2 issues iniciales etiquetados con `good first issue` / `help wanted` por repo. Cero modificaciones a repositorios privados ajenos.

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR: Remotos GitHub de `alonsoalvaradohr` vía `gh` (solo tras verificar veredicto GO de JZ-059 y confirmación del usuario).
- NO TOCAR: Otros repositorios privados fuera de la lista (ej. `Labot-Venue-System`, `PhD_Application_UdeC_CI2MA`, `LaBot-Legacy`, `alonso-portfolio-vivo`, `labot-rd-reporter`). Cumplido estrictamente.
- Si toca hardware / microcontroladores: no aplica

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: `gh repo list alonsoalvaradohr --visibility public --json name,visibility,isPrivate` lista exactamente los 6 repositorios esperados. (Cumplido: 6/6).
- Resumen de 5 líneas (`save_ticket_handoff` en `brain.sqlite3`).
- Cortacircuitos: Operación concluida en ~5 minutos sin consumo excesivo de contexto.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: 25 %     al cerrar: 32 %
- Idas al hardware / robot: 0
- Minutos de carga / ejecución: 5 min

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  Sincronizar y publicar de forma segura los 5 repositorios del ecosistema y el perfil GitHub, activando Branch Protection, Discussions y etiquetado comunitario.
- PUNTO:     https://github.com/alonsoalvaradohr/{alonsoalvaradohr,BioOS_Core,CLISA_Deployment,hil-rtos-digital-twin,JardinZen_Digital,Tatto}
- VISTO:     6/6 repositorios públicos en GitHub CLI; 5/5 con Branch Protection (PR requeridos, no force push) y Discussions; 10 issues comunitarios creados; repositorios privados no modificados.
- CAUSA:     Historiales limpios empujados con git push --force desde scratch/oss_staging tras veredicto GO de JZ-059; perfil creado desde source=.
- SIGUIENTE: Ticket JZ-061: Releases Semánticos Iniciales y Registro DOI (Zenodo).
