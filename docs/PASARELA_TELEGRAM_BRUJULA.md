# Pasarela Remota Telegram HITL (`brujula_telegram.py`)

Guía operativa para activar el canal móvil y Human-in-the-Loop (HITL) de BRÚJULA conforme a las invariantes de `AGENTS.md` (Reglas 4, 9 y 13).

---

## 1. Principios de Seguridad y Límites

1. **Opt-in Estricto:** Si el archivo `%LOCALAPPDATA%\JardinZen\telegram_config.json` no existe o tiene `"enabled": false`, el módulo `brujula_telegram.py` no realiza llamadas de red ni abre conexiones salientes.
2. **Cero Puertos Abiertos:** Utiliza *long-polling* HTTPS saliente (`getUpdates`) hacia la API oficial de Telegram. No requiere abrir puertos en el router ni en el firewall de Windows.
3. **Whitelist de Mínimo Privilegio:** Solo los IDs numéricos especificados en `allowed_user_ids` pueden interactuar. Cualquier interacción de IDs no autorizados es descartada silenciosamente.
4. **Regla 4 de `AGENTS.md` (Privacidad):** La función determinista `redact_for_telegram()` enmascara rutas privadas del usuario (`C:\Users\...` $\rightarrow$ `<HOME>`), rutas absolutas de disco y fragmentos confidenciales.
5. **Cero Shell / Cero RCE:** No se expone ninguna terminal o subproceso arbitrario. Todos los comandos son cerrados y mapeados a funciones Python tipadas.
6. **Tokens Inline HITL Firmados:** Los botones de gobernanza (`Aprobar`, `Mantener`, `Reintentar`, `Descartar`) usan tokens HMAC-SHA256 de un solo uso con expiración para evitar ataques de repetición.

---

## 2. Creación del Bot en Telegram

1. Abre Telegram y busca al bot oficial [@BotFather](https://t.me/BotFather).
2. Envía el comando `/newbot`.
3. Sigue las instrucciones para asignar nombre y nombre de usuario al bot (debe terminar en `bot`, ej. `MiJardinZenBot`).
4. `@BotFather` te entregará el token de acceso HTTP API con el formato `<bot_id>:<token_alfanumerico>` (ejemplo esquemático: `123456789:TOKEN_SECRETO_DE_BOTFATHER`).
5. **IMPORTANTE:** Guarda ese token en un lugar seguro y **nunca** lo guardes dentro del repositorio Git ni en archivos compartidos.

---

## 3. Obtención de tu ID Numérico (`user_id`)

1. En Telegram, busca [@userinfobot](https://t.me/userinfobot) o envía cualquier mensaje a tu nuevo bot.
2. `@userinfobot` te responderá con tu `Id` numérico (ej. `987654321`).
3. Anota ese número para la lista blanca.

---

## 4. Activación de la Configuración Local

Crea o edita el archivo en la ruta local del sistema:
`%LOCALAPPDATA%\JardinZen\telegram_config.json`

Contenido JSON de ejemplo:

```json
{
  "enabled": true,
  "bot_token": "TU_TOKEN_DE_BOTFATHER_AQUI",
  "allowed_user_ids": [
    987654321
  ],
  "api_base_url": "https://api.telegram.org",
  "polling_interval_seconds": 2.0
}
```

> [!NOTE]
> `brujula_hygiene.py` vigila que `telegram_config.json` jamás se incluya en el repositorio Git y detecta cualquier patrón de token de Telegram como violación de secretos en pre-commit.

---

## 5. Comandos Disponibles

| Comando | Acción | Descripción |
|---|---|---|
| `/status` | Telemetría General | Estado del AI OS, memoria VRAM de GPU (RTX 4060), conteo de cola `REVIEW` y último handoff de 5 líneas. |
| `/review` | Gobernanza HITL | Muestra propuestas de la bandeja `REVIEW` con botones inline interactivos (`Aprobar`, `Mantener`, `Reintentar`, `Descartar`). |
| `/handoff [JZ-xxx]` | Memoria Paginada | Devuelve el Resumen de 5 líneas del ticket especificado o del último registrado en `brujula_handoffs`. |
| `/ficha <proyecto> \| <veo> \| <debe pasar>` | Despacho de Campo | Crea una ficha estandarizada en `tickets/queued/` lista para ser atendida en una sesión de trabajo. |
| `/stop` | Parada de Emergencia | Crea `%LOCALAPPDATA%\JardinZen\STOP` para impedir el arranque de nuevos lotes. |
| `/resume` | Reanudación | Retira el archivo `STOP` para reactivar el procesamiento de lotes. |

---

## 6. Monitoreo en el Visor Web

En `http://127.0.0.1:8765`, dentro del panel **ARNÉS BRÚJULA**, encontrarás la tarjeta de estado **Pasarela Remota Telegram HITL** donde se visualiza si el servicio está activo, la cantidad de usuarios en lista blanca y el estado de parada `STOP`.
