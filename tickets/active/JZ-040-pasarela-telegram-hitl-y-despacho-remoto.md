# JZ-040 — Pasarela Remota Telegram HITL (`Human-in-the-Loop`) y Despachador Móvil BRÚJULA (`brujula_telegram.py`)

**Prioridad:** P1 · **Tipo:** Plano de control remoto / Human-in-the-Loop (HITL) / Gobernanza móvil · **Estado:** completed · **Regla BRÚJULA:** 1 tarea = 1 ticket = 1 chat (sin ejecutar cambios fuera de este alcance)

---

## 1. Propósito y Alineación con el Goal (`NORTHSTAR.md` / `AGENTS.md`)

Para trabajar con tu AI OS cuando estás en el laboratorio frente al robot (`KinetiX` / `CryoNode`) o lejos del escritorio, necesitas poder **recibir actualizaciones de estado, aprobar o rechazar propuestas de la bandeja `REVIEW`, consultar tu Segundo Cerebro y registrar fichas de trabajo o activar la parada de emergencia (`/stop`) desde Telegram**.

Haciendo benchmark de `openclaw/openclaw` (gateway local por *long-polling*), `IncredibleAaron/telegram-agent-approver` (botones inline HITL) y `dm1tryG/netgram` (acceso de mínimo privilegio), este ticket diseña `brujula_telegram.py`: una pasarela **100% gobernada por las Reglas 4, 9 y 13 de `AGENTS.md`**, que **jamás expone una terminal shell arbitraria (cero RCE)** y que **jamás filtra contenidos ni nombres privados a internet** gracias a un filtro determinista de redacción de privacidad.

---

## 2. Diagnóstico: Resultado Observado Hoy vs. Resultado Deseado y Esperado

| Dimensión | Qué veo hoy (Resultado actual / Limitación) | Resultado Esperado (Métrica verificable) | Resultado Deseado (Valor en el AI OS BRÚJULA) |
|---|---|---|---|
| **1. Superficie de Control y Notificaciones** | Solo puedes ver el estado de los jobs, consultar los 5 renglones de handoff o aprobar las 47 decisiones en `REVIEW` sentándote frente a `http://127.0.0.1:8765`. | Daemon local opt-in `brujula_telegram.py` basado en HTTPS saliente (`getUpdates` *long-polling*, **0 puertos abiertos** en el firewall de Windows) integrado al ciclo de vida del Visor. | Control bidireccional seguro desde tu teléfono en el laboratorio sin necesidad de VPNs complejas ni túneles públicos expuestos. |
| **2. Autenticación y Superficie de Ataque** | Un bot de Telegram mal configurado o tipo shell abierta permitiría que terceros interactúen con tu agente o que un prompt injection ejecute comandos. | Lista blanca estricta por ID numérico (`allowed_user_ids` en `%LOCALAPPDATA%\JardinZen\telegram_config.json`, fuera de Git) + comandos cerrados tipados (sin evaluación de shell) + tokens HMAC/callback de un solo uso para botones inline. | Aunque alguien descubra el nombre del bot en Telegram, el 100% de sus mensajes son rechazados silenciosamente en `< 1 ms` y registrados en auditoría local. |
| **3. Privacidad de Datos en Tránsito (`Regla 4 AGENTS.md`)** | La Regla 4 prohíbe subir contenido o nombres reales sensibles a APIs externas. | Motor de sanitización `redact_for_telegram(payload)` activado por defecto: enmascara rutas de usuario (`C:\Users\alons\...` $\rightarrow$ `<HOME>\...`), bloquea el envío de fragmentos RAW de archivos y transmite únicamente IDs de ticket/decisión, métricas numéricas, nombres de árboles de proyecto y los resúmenes de 5 líneas validados. | Cumplimiento estricto del contrato de privacidad de `AGENTS.md` mientras recibes telemetría útil y accionable en el móvil. |
| **4. Flujo de Trabajo Móvil (Actualizaciones y Tareas)** | Si ves un fallo físico en el robot (ej. *"lee 10 de 88 viales en COM4"*), tienes que ir a la PC a llenar `ficha-ticket.md`. | Comandos nativos desde Telegram:<br>• `/status`: salud del AI OS, VRAM de RTX 4060, conteo `REVIEW` y último handoff.<br>• `/review`: muestra tarjetas con **Inline Keyboards** (`[✅ Aprobar]`, `[📌 Mantener]`, `[🔄 Reintentar]`, `[🗑️ Descartar]`) conectadas a `jardinero.update_decision_action()`.<br>• `/handoff [JZ-xxx]`: devuelve el Resumen de 5 líneas del ticket.<br>• `/ficha <proyecto> | <veo con número> | <debe pasar>`: genera la ficha BRÚJULA en `tickets/queued/` y la encola para diagnóstico.<br>• `/stop` y `/resume`: crea o elimina `%LOCALAPPDATA%\JardinZen\STOP`. | Puedes capturar evidencia física en caliente frente al robot, gobernar el macetero con un toque en el celular y frenar cualquier lote al instante. |

---

## 3. Diseño Técnico Basado en Evidencia (Zero-Port Long-Polling + HITL Protocol)

1. **Configuración Local Aislada de Git (`%LOCALAPPDATA%\JardinZen\telegram_config.json`):**
   - El token del bot (`bot_token`) y tu `allowed_user_id` **nunca** se escriben en el repositorio (además, `brujula_hygiene.py` añadirá el patrón de token de BotFather `\b\d{8,10}:[A-Za-z0-9_-]{35}\b` a `SECRET_PATTERNS` para impedir por pre-commit que un token de Telegram se filtre jamás a Git).
2. **Arquitectura sin Dependencias Externas Frágiles:**
   - Implementado con `urllib.request`, `json`, `threading` y `hmac` de la librería estándar de Python (igual que `visor.py` y `brain.py`), con *exponential backoff* ante cortes de red y registro de cada acción remota en `agent_mutations` / `decision_history` con `client_name="telegram-hitl"`.
3. **Notificaciones Proactivas (Push de Eventos):**
   - `send_notification(event_type, summary_5_lines)`: cuando un job largo termina, un ticket registra su handoff de 5 líneas o se detecta un conflicto en el macetero, el puente envía automáticamente la tarjeta resumida de 5 líneas a tu chat de Telegram.

---

## 4. Límites y Reglas de Seguridad (`AGENTS.md`)

- **Opt-in Estricto:** Si `%LOCALAPPDATA%\JardinZen\telegram_config.json` no existe o tiene `"enabled": false`, `brujula_telegram.py` permanece 100% inactivo y realiza **cero llamadas de red**.
- **Prohibido ejecutar comandos de consola (`subprocess` / `os.system`) desde mensajes de Telegram:** El bot solo invoca funciones Python tipadas de `mcp_server`, `jardinero` y `visor`.

---

## 5. Criterios de Aceptación y Cierre

- [x] **CA-1 (Módulo `brujula_telegram.py` y Regla Anti-Token en Higiene):** Implementación completa de `brujula_telegram.py` (registrado en `ROOT_CODE_FILES` de `brujula_hygiene.py`) y adición del patrón de token de Telegram (`telegram_bot_token`) en `SECRET_PATTERNS` de `brujula_hygiene.py`.
- [x] **CA-2 (Seguridad Whitelist y Redacción de Privacidad):** Cualquier mensaje de un `user_id` no autorizado es rechazado y auditado; `redact_for_telegram()` garantiza que ninguna ruta privada del usuario ni texto RAW de documentos salga por el canal.
- [x] **CA-3 (Comandos y Botones Inline HITL Operativos):** `/status`, `/review` (con callbacks de botones inline que ejecutan `update_decision_action` y registran en `decision_history`), `/handoff`, `/ficha` (creando archivo válido en `tickets/queued/`) y `/stop` funcionan de punta a punta.
- [x] **CA-4 (Integración con Visor y Suite de Pruebas Mock Sin Red):** Endpoints `/api/telegram/status` y `/api/telegram/test_card` en `visor.py`, indicador visual en `visor.html`, y suite `tests/test_jz040_telegram_hitl.py` que simula el servidor de Telegram en `127.0.0.1` probando todos los flujos sin salir a internet.
- [x] **CA-5 (Gobernanza BRÚJULA):** Mover ticket a `tickets/active/`, actualizar documentos rectores, generar `audits/JZ-040-AUDITORIA.md` y `audits/JZ-040-SHA256.txt`, y pasar `python brujula_hygiene.py --check` con 0 errores.

---

## 6. Prompt de Arranque / Inicialización para el Agente (Copiar y pegar en un chat nuevo)

```text
Actúa bajo el protocolo y arnés BRÚJULA (`skills/brujula-local-agent/SKILL.md`) y las invariantes de `AGENTS.md` (1 tarea = 1 ticket = 1 chat). Tu única misión en esta sesión es ejecutar y cerrar el ticket `JZ-040` definido en `tickets/queued/JZ-040-pasarela-telegram-hitl-y-despacho-remoto.md`.

Secuencia obligatoria de trabajo:
1. [B] Búsqueda y lectura local: Lee `AGENTS.md` (especialmente Reglas 4, 9 y 13), `WORLD_MODEL.md` y `tickets/queued/JZ-040-pasarela-telegram-hitl-y-despacho-remoto.md`. Usa `open_code_window` para revisar cómo `visor.py` maneja `/api/reviews/action` y `/api/brujula/history`, y cómo `brujula_hygiene.py` define `ROOT_CODE_FILES` y `SECRET_PATTERNS`.
2. [R] Razonamiento con evidencia:
   - Diseña el contrato de seguridad de `brujula_telegram.py`: configuración exclusiva en `%LOCALAPPDATA%\JardinZen\telegram_config.json` (opt-in), verificación de `allowed_user_ids`, sanitizador `redact_for_telegram()` para cumplir la Regla 4 de `AGENTS.md`, y mapeo determinista de comandos (`/status`, `/review`, `/handoff`, `/ficha`, `/stop`, `/resume`) y callbacks inline HITL.
3. [U/J] Implementación del Puente Telegram HITL:
   - Crea `brujula_telegram.py` usando la librería estándar de Python (`urllib.request`, `json`, `threading`, `hmac`).
   - En `brujula_hygiene.py`: añade `"brujula_telegram.py"` a `ROOT_CODE_FILES`, `"telegram_config.json"` a `FORBIDDEN_FILENAMES` y el patrón regex de BotFather (`\b\d{8,10}:[A-Za-z0-9_-]{35}\b`) a `SECRET_PATTERNS`.
   - En `visor.py` y `visor.html`: añade `/api/telegram/status` y una tarjeta de estado/configuración del puente Telegram dentro del panel BRÚJULA.
   - Crea la guía `docs/PASARELA_TELEGRAM_BRUJULA.md` explicando cómo crear el bot en `@BotFather`, obtener el `user_id` y activar `%LOCALAPPDATA%\JardinZen\telegram_config.json`.
4. [V/L] Validación con servidor Mock local (Cero llamadas a internet en tests):
   - Crea y ejecuta `tests/test_jz040_telegram_hitl.py` levantando un `HTTPServer` local en `127.0.0.1` que emule la API de Telegram (`getUpdates`, `sendMessage`, `answerCallbackQuery`) y verifica: bloqueo de usuarios no autorizados, redacción de rutas privadas, aprobación/descarte de una decisión en `REVIEW` vía botón inline, creación de ficha con `/ficha` y activación de `STOP` con `/stop`.
   - Valida el JS de `visor.html` y ejecuta `python brujula_hygiene.py --check`.
5. [A] Auditoría y cierre BRÚJULA:
   - Mueve el ticket a `tickets/active/JZ-040-pasarela-telegram-hitl-y-despacho-remoto.md`, actualiza `WORLD_MODEL.md`, `STATE.md`, `BACKLOG.md`, `ROADMAP.md` y `TASKS.md`.
   - Genera `audits/JZ-040-AUDITORIA.md` y `audits/JZ-040-SHA256.txt`, ejecuta `python brujula_hygiene.py --sync-repo-index`, registra el handoff en `brujula_handoffs`, haz commit local y entrega el resumen de 5 líneas (`OBJETIVO`, `PUNTO`, `VISTO`, `CAUSA`, `SIGUIENTE`). Prohibido hacer push o iniciar otro ticket.
```
