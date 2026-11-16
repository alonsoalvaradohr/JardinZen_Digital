# JZ-040 — Auditoría de Cierre de Pasarela Remota Telegram HITL (`brujula_telegram.py`)

**Fecha:** 2026-11-15  
**Ticket:** [JZ-040](tickets/active/JZ-040-pasarela-telegram-hitl-y-despacho-remoto.md)  
**Estado:** completed · 100% verificado bajo arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`)  

---

## 1. Alcance y Objetivos Cumplidos

1. **Cumplimiento Estricto de Reglas 4, 9 y 13 de `AGENTS.md`:**
   - **Regla 4 (Privacidad y Cero Fuga):** Módulo `brujula_telegram.py` implementa `redact_for_telegram()` para enmascarar rutas de usuario (`C:\Users\...` $\rightarrow$ `<HOME>`), rutas absolutas de disco y credenciales/tokens. Cero transmisión de fragmentos RAW ni nombres privados a internet.
   - **Regla 9 (Parada de Emergencia):** Comandos remotos `/stop` y `/resume` crean y eliminan `%LOCALAPPDATA%\JardinZen\STOP` de forma determinista para frenar lotes nuevos sin interrumpir operaciones en curso.
   - **Regla 13 (Visor Local Seguro):** Endpoint `/api/telegram/status` y tarjeta de monitoreo en `visor.html` enlazados exclusivamente en `127.0.0.1`.

2. **Diseño de Seguridad y Cero RCE:**
   - **Opt-in Local:** Archivo de configuración fuera del repositorio en `%LOCALAPPDATA%\JardinZen\telegram_config.json`. Si no existe o tiene `"enabled": false`, el módulo no realiza llamadas de red ni abre conexiones salientes.
   - **Cero Puertos Abiertos:** Comunicación saliente HTTPS long-polling (`getUpdates`). Cero puertos abiertos en el firewall o NAT.
   - **Lista Blanca Numérica (`allowed_user_ids`):** Todo mensaje o callback de IDs no autorizados es descartado silenciosamente sin interactuar.
   - **Comandos Cerrados y Tipados:** Sin evaluación de shell ni comandos de sistema arbitrarios.
   - **Tokens HMAC-SHA256:** Teclados inline para la bandeja `REVIEW` (`Aprobar`, `Mantener`, `Reintentar`, `Descartar`) usan tokens HMAC firmados de un solo uso con expiración temporal.

3. **Higiene del Repositorio y Anti-Token:**
   - `brujula_telegram.py` añadido a `ROOT_CODE_FILES`.
   - `telegram_config.json` añadido a `FORBIDDEN_FILENAMES`.
   - Patrón regex de token de BotFather (`\b\d{8,10}:[A-Za-z0-9_-]{35}\b`) añadido a `SECRET_PATTERNS` en `brujula_hygiene.py`.

4. **Validación con Servidor Mock Local (Cero Llamadas a Internet en Pruebas):**
   - Suite `tests/test_jz040_telegram_hitl.py` levantando un `HTTPServer` en `127.0.0.1` que valida los 7 escenarios críticos: redacción de privacidad, rechazo de whitelist, comando `/status`, ciclo de vida de botones inline y feedback en `index.sqlite3` (`decision_history`), creación de fichas `/ficha` en `tickets/queued/`, parada `/stop` y `/resume`, y API de estado para el visor.
   - Resultado: 7/7 pruebas aprobadas (`OK`).

---

## 2. Evidencia de Ejecución de Pruebas

```text
Ran 7 tests in 1.429s

OK
```

Validación de sintaxis JavaScript en `visor.html`:
```text
JavaScript syntax is valid!
```

Chequeo determinista de higiene `brujula_hygiene.py --check`:
```text
[BRÚJULA Higiene JZ-030] modo=full estado=OK | archivos=142 | sin_clasificar=0 | duplicados=0 | links_rotos=0 | md_gobierno=0 | prohibidos=0 | secretos=0 | errores_sintaxis=0 | contratos_rotos=0
```

---

## 3. Resumen de 5 Líneas (Handoff BRÚJULA)

- **OBJETIVO:** Implementar pasarela remota Telegram HITL (`brujula_telegram.py`) gobernada por Reglas 4, 9 y 13 de `AGENTS.md` para telemetría, HITL en bandeja `REVIEW`, despacho móvil y parada de emergencia.
- **PUNTO:** Módulo `brujula_telegram.py`, endpoints `/api/telegram/status` en visor, tarjeta en `visor.html`, guía en `docs/PASARELA_TELEGRAM_BRUJULA.md`, reglas anti-token en higiene y suite mock 100% aprobada.
- **VISTO:** 7/7 pruebas unitarias pasando sin llamadas a internet, rechazo silencioso de IDs no autorizados verificado y redacción determinista de privacidad en tránsito.
- **CAUSA:** Cumplimiento de criterios de aceptación CA-1 a CA-5 de JZ-040 con cero puertos abiertos y cero riesgos de RCE.
- **SIGUIENTE:** Ejecutar `python brujula_hygiene.py --sync-repo-index`, registrar handoff en `brujula_handoffs`, realizar commit local atómico y proceder con JZ-041 (Scheduler de tensores GPU y compuertas físicas).
