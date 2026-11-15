# Ficha Canónica del Ticket BRÚJULA

Cópiala para cada trabajo en `tickets/queued/` o `tickets/active/` y llénala en 5 minutos.
Si alguna sección no aplica estrictamente, escribe "no aplica"; nunca borres la sección.

```markdown
# <TICKET_ID> — <Título corto y descriptivo>
Fecha: <AAAA-MM-DD>
Prioridad: <P0 / P1 / P2> · Tipo: <Kernel / Feature / Refactor / Fix / Infra> · Estado: pending
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Repositorio / Raíz: <Ruta absoluta local>
- Rama Git: <rama_de_trabajo> · Commit base: <sha_corto>
- Conexiones / Hardware: <Dispositivos, COM ports, IP local o 'no aplica'>
- Estado físico / Robot: <quieto / en movimiento / no aplica>
- Firmware / Versión en ejecución: <commit o versión actual>

## 2. OBSERVACIÓN ACTUAL (LO QUE VEO HOY, CON UN NÚMERO)
<Métrica actual, error exacto de consola, tiempo medido o evidencia numérica observable>

## 3. OBJETIVO OBSERVABLE (LO QUE TIENE QUE PASAR)
<Resultado físico o técnico concreto, verificable en pantalla o equipo, con número esperado>

## 4. FRONTERAS Y ALCANCE
- PUEDE TOCAR:  <Archivos o carpetas específicas autorizadas>
- NO TOCAR:     <Archivos protegidos, dependencias upstream, configuraciones bloqueadas>
- Si toca hardware / microcontroladores: <Límites de memoria RAM/Flash o tiempos críticos>

## 5. CRITERIOS DE TERMINACIÓN Y SALIDA
- Prueba en PC: <Comando exacto de prueba que falla antes y pasa después>
- Commit local + Resumen de 5 líneas (`save_ticket_handoff`) + `git status --short`
- Cortacircuitos: 15 minutos sin un cambio concreto o >60% de contexto consumido = parar y reportar qué dato falta.

---

## REGISTRO OPERATIVO
- Cuota LLM al abrir: ___ %     al cerrar: ___ %
- Idas al hardware / robot: ___
- Minutos de carga / ejecución: ___

---

## RESUMEN DE 5 LÍNEAS (al cerrar vía save_ticket_handoff)
- OBJETIVO:  <qué se logró y cómo se verifica>
- PUNTO:     <rama @ commit_sha; estado final de hardware/código>
- VISTO:     <resultado numérico de pruebas y observación real>
- CAUSA:     <causa raíz confirmada; archivo:línea>
- SIGUIENTE: <siguiente acción atómica en el backlog>
```

---

## Directrices de Eficiencia
1. **Un Ticket = Un Chat:** Nunca recicles un chat viejo para un problema nuevo. El historial acumulado degrada la atención del modelo y dispara el costo de tokens.
2. **Lo que el agente no ve:** El modelo no ve tu pantalla ni tu mesa física. Dale datos medidos, no inferencias abstractas.
3. **Terminado es evidencia:** Terminado es lo que tú ves en la prueba o en el robot, no lo que el agente afirma haber resuelto.
