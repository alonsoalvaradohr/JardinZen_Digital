#!/usr/bin/env python3
"""
BRÚJULA — Pasarela Remota Telegram HITL y Despacho Móvil (JZ-040).

Protocolo local-first gobernado por las Reglas 4, 9 y 13 de AGENTS.md:
- Opt-in estricto: configuración única en %LOCALAPPDATA%\\JardinZen\\telegram_config.json
- Cero puertos abiertos en el firewall (HTTPS long-polling saliente a api.telegram.org)
- Whitelist obligatoria por user_id numérico de Telegram (allowed_user_ids)
- Sanitización determinista redact_for_telegram() para no filtrar rutas privadas ni texto RAW
- Comandos cerrados tipados (/status, /review, /handoff, /ficha, /stop, /resume)
- Botones inline HITL firmados con HMAC-SHA256 (un solo uso, anti-tampering)
- Registro auditable en agent_mutations / decision_history con client_name='telegram-hitl'
- Sin dependencias de terceros: solo librería estándar de Python.
"""
from __future__ import annotations

import datetime
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

logger = logging.getLogger("brujula_telegram")

LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
STATE_DIR = LOCALAPPDATA / "JardinZen"
CONFIG_FILE = STATE_DIR / "telegram_config.json"
STOP_FILE = STATE_DIR / "STOP"
BRAIN_DB = STATE_DIR / "brain.sqlite3"
INDEX_DB = STATE_DIR / "index.sqlite3"
INVENTARIO_DB = STATE_DIR / "inventario.sqlite3"
REPO_ROOT = Path(__file__).resolve().parent

# Redacción de rutas privadas y datos sensibles (Regla 4 AGENTS.md)
PATH_USER_RE = re.compile(r"[A-Za-z]:\\[Uu]sers\\[^\\]+", re.IGNORECASE)
PATH_DRIVE_RE = re.compile(r"\b[A-Za-z]:\\(?:[^\s\"\'\<\>]+)")
TOKEN_SECRET_RE = re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")


def redact_for_telegram(text: Any) -> str:
    """Sanitiza deterministamente cadenas para cumplir la Regla 4 de AGENTS.md."""
    if text is None:
        return ""
    s = str(text)
    # 1. Enmascarar tokens de Telegram o credenciales
    s = TOKEN_SECRET_RE.sub("[REDACTED_TOKEN]", s)
    # 2. Enmascarar carpetas de usuario (ej. C:\Users\alons -> <HOME>)
    s = PATH_USER_RE.sub("<HOME>", s)
    # 3. Enmascarar rutas absolutas de disco: dejar solo el basename o término relativo
    def _mask_drive(m: re.Match[str]) -> str:
        full = m.group(0)
        parts = [p for p in re.split(r"[\\/]", full) if p]
        if parts:
            return parts[-1]
        return "<PATH>"

    s = PATH_DRIVE_RE.sub(_mask_drive, s)
    return s


def load_telegram_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Carga y valida el archivo de configuración opt-in local."""
    target = config_path or CONFIG_FILE
    if not target.is_file():
        return {
            "enabled": False,
            "bot_token": "",
            "allowed_user_ids": [],
            "api_base_url": "https://api.telegram.org",
            "polling_interval_seconds": 2.0,
            "status": "config_missing",
            "path": str(target),
        }
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        enabled = bool(data.get("enabled", False))
        token = str(data.get("bot_token", "")).strip()
        allowed = [int(u) for u in data.get("allowed_user_ids", []) if str(u).isdigit() or isinstance(u, int)]
        api_base_url = str(data.get("api_base_url", "https://api.telegram.org")).rstrip("/")
        interval = float(data.get("polling_interval_seconds", 2.0))
        return {
            "enabled": enabled,
            "bot_token": token,
            "allowed_user_ids": allowed,
            "api_base_url": api_base_url,
            "polling_interval_seconds": interval,
            "status": "configured" if (enabled and token and allowed) else "disabled_or_incomplete",
            "path": str(target),
        }
    except Exception as exc:
        return {
            "enabled": False,
            "bot_token": "",
            "allowed_user_ids": [],
            "api_base_url": "https://api.telegram.org",
            "polling_interval_seconds": 2.0,
            "status": f"error_reading_config: {exc}",
            "path": str(target),
        }


def get_telegram_status(config_path: Optional[Path] = None) -> Dict[str, Any]:
    """Retorna un diccionario seguro para consultar desde /api/telegram/status en visor.py."""
    cfg = load_telegram_config(config_path)
    # Jamás exponer el token completo en la API del visor
    token = cfg.get("bot_token", "")
    token_masked = f"{token[:4]}...{token[-4:]}" if len(token) > 10 else ("configured" if token else "none")
    return {
        "ok": True,
        "enabled": cfg.get("enabled", False),
        "status": cfg.get("status", "unknown"),
        "allowed_users_count": len(cfg.get("allowed_user_ids", [])),
        "api_base_url": cfg.get("api_base_url", "https://api.telegram.org"),
        "polling_interval_seconds": cfg.get("polling_interval_seconds", 2.0),
        "bot_token_configured": bool(token),
        "bot_token_preview": token_masked,
        "config_path": cfg.get("path", str(CONFIG_FILE)),
        "stop_active": STOP_FILE.is_file(),
    }


def get_gpu_vram_info() -> Dict[str, Any]:
    """Consulta segura de VRAM y estado GPU vía nvidia-smi sin bloquear."""
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total,memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
            text=True,
            timeout=2.0,
        ).strip()
        lines = [line.strip() for line in out.splitlines() if line.strip()]
        if lines:
            parts = [p.strip() for p in lines[0].split(",")]
            if len(parts) >= 4:
                return {
                    "available": True,
                    "name": parts[0],
                    "total_mb": int(parts[1]),
                    "used_mb": int(parts[2]),
                    "utilization_pct": int(parts[3]),
                }
    except Exception:
        pass
    return {"available": False, "name": "N/A", "total_mb": 0, "used_mb": 0, "utilization_pct": 0}


class TelegramBridge:
    """Puente bidireccional HITL BRÚJULA <-> Telegram."""

    def __init__(self, config_path: Optional[Path] = None, secret_key: Optional[bytes] = None):
        self.config_path = config_path or CONFIG_FILE
        self.config = load_telegram_config(self.config_path)
        self.secret_key = secret_key or secrets.token_bytes(32)
        self.running = False
        self._thread: Optional[threading.Thread] = None
        self._last_update_id = 0
        # Cache de tokens HMAC firmados para callbacks inline de un solo uso
        # token -> (action, src, expires_at)
        self._callback_tokens: Dict[str, Tuple[str, str, float]] = {}
        self._tokens_lock = threading.Lock()

    def generate_callback_token(self, action: str, src: str, ttl_seconds: float = 3600.0) -> str:
        """Genera un token corto firmado con HMAC para botones inline HITL."""
        raw = f"{action}:{src}:{time.time()}:{secrets.token_hex(4)}"
        sig = hmac.new(self.secret_key, raw.encode("utf-8"), hashlib.sha256).hexdigest()[:12]
        token = f"{action[:3]}_{sig}"
        with self._tokens_lock:
            # Purgar expirados
            now = time.time()
            self._callback_tokens = {k: v for k, v in self._callback_tokens.items() if v[2] > now}
            self._callback_tokens[token] = (action, src, now + ttl_seconds)
        return token

    def resolve_callback_token(self, token: str) -> Optional[Tuple[str, str]]:
        """Valida y consume el token inline callback (un solo uso)."""
        with self._tokens_lock:
            entry = self._callback_tokens.pop(token, None)
            if not entry:
                return None
            action, src, expires_at = entry
            if time.time() > expires_at:
                return None
            return action, src

    def is_user_allowed(self, user_id: Union[int, str]) -> bool:
        """Verifica si el user_id está en la lista blanca estricta."""
        try:
            uid = int(user_id)
            return uid in self.config.get("allowed_user_ids", [])
        except (ValueError, TypeError):
            return False

    def api_request(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 10.0) -> Dict[str, Any]:
        """Ejecuta una petición a la API de Telegram con timeout y sin dependencias externas."""
        base_url = self.config.get("api_base_url", "https://api.telegram.org").rstrip("/")
        token = self.config.get("bot_token", "")
        if not token:
            return {"ok": False, "description": "bot_token no configurado"}

        url = f"{base_url}/bot{token}/{method}"
        data = None
        headers = {"User-Agent": "BrujulaTelegramBridge/1.0"}

        if params is not None:
            data = json.dumps(params).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as he:
            try:
                err_body = he.read().decode("utf-8")
                return json.loads(err_body)
            except Exception:
                return {"ok": False, "error_code": he.code, "description": str(he)}
        except Exception as exc:
            return {"ok": False, "description": f"Excepción en red: {type(exc).__name__}: {exc}"}

    def send_message(
        self,
        chat_id: Union[int, str],
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
        parse_mode: Optional[str] = "Markdown",
    ) -> Dict[str, Any]:
        """Envía un mensaje de texto sanitizado a un chat autorizado."""
        sanitized_text = redact_for_telegram(text)
        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "text": sanitized_text,
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        if parse_mode:
            payload["parse_mode"] = parse_mode

        res = self.api_request("sendMessage", payload)
        if not res.get("ok") and parse_mode:
            # Reintentar sin parse_mode si falla por formateo Markdown
            payload.pop("parse_mode", None)
            res = self.api_request("sendMessage", payload)
        return res

    def answer_callback_query(self, callback_query_id: str, text: Optional[str] = None, show_alert: bool = False) -> Dict[str, Any]:
        """Responde a un callback query inline de Telegram."""
        payload: Dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = redact_for_telegram(text)
        if show_alert:
            payload["show_alert"] = True
        return self.api_request("answerCallbackQuery", payload)

    def handle_command_status(self, chat_id: Union[int, str]) -> None:
        """Comando /status: salud del AI OS, VRAM RTX 4060, cola REVIEW y último handoff."""
        gpu = get_gpu_vram_info()
        gpu_str = (
            f"🎮 *GPU:* {gpu['name']} · VRAM: {gpu['used_mb']}/{gpu['total_mb']} MB ({gpu['utilization_pct']}% util)"
            if gpu["available"]
            else "🎮 *GPU:* N/A o inactiva"
        )

        stop_str = "🛑 *STOP ACTIVO:* Sí (bloquea nuevos lotes)" if STOP_FILE.is_file() else "🟢 *STOP:* Inactivo (operación normal)"

        # Revisión de cola
        review_count = 0
        try:
            if INDEX_DB.is_file():
                uri = INDEX_DB.resolve().as_uri() + "?mode=ro"
                with sqlite3.connect(uri, uri=True, timeout=2) as db:
                    review_count = db.execute("SELECT count(*) FROM decisions WHERE status='REVIEW'").fetchone()[0]
        except Exception:
            pass

        # Último handoff
        last_handoff_str = "Sin handoffs registrados"
        try:
            if BRAIN_DB.is_file():
                uri = f"file:{BRAIN_DB.resolve().as_posix()}?immutable=1"
                with sqlite3.connect(uri, uri=True, timeout=2) as db:
                    db.row_factory = sqlite3.Row
                    row = db.execute(
                        "SELECT ticket, project, objetivo, punto, visto, causa, siguiente, created_at "
                        "FROM brujula_handoffs WHERE COALESCE(agent_id,'') NOT LIKE 'test-%' "
                        "ORDER BY id DESC LIMIT 1"
                    ).fetchone()
                    if row:
                        last_handoff_str = (
                            f"*{row['ticket']}* ({row['project']})\n"
                            f"• {row['objetivo']}\n"
                            f"• {row['punto']}\n"
                            f"• {row['visto']}"
                        )
        except Exception:
            pass

        msg = (
            "🧭 *BRÚJULA AI OS — Estado General*\n"
            "─────────────────────────\n"
            f"{gpu_str}\n"
            f"{stop_str}\n"
            f"📦 *Cola REVIEW:* {review_count} elementos pendientes\n\n"
            "📋 *Último Handoff de 5 Líneas:*\n"
            f"{last_handoff_str}\n"
            "─────────────────────────\n"
            "Comandos: `/status`, `/review`, `/handoff`, `/ficha`, `/stop`, `/resume`"
        )
        self.send_message(chat_id, msg)

    def handle_command_review(self, chat_id: Union[int, str]) -> None:
        """Comando /review: muestra tarjetas con Inline Keyboards para HITL."""
        if not INDEX_DB.is_file():
            self.send_message(chat_id, "ℹ️ No se encontró la base `index.sqlite3`.")
            return

        items = []
        try:
            uri = INDEX_DB.resolve().as_uri() + "?mode=ro"
            with sqlite3.connect(uri, uri=True, timeout=2) as db:
                db.row_factory = sqlite3.Row
                rows = db.execute(
                    "SELECT src, reason, human_reason, proposed_domain, proposed_project, proposed_destination, confidence "
                    "FROM decisions WHERE status='REVIEW' ORDER BY seen_at DESC LIMIT 3"
                ).fetchall()
                items = [dict(r) for r in rows]
        except Exception as exc:
            self.send_message(chat_id, f"⚠️ Error al consultar cola REVIEW: {exc}")
            return

        if not items:
            self.send_message(chat_id, "✨ La bandeja de revisión `REVIEW` está vacía. ¡Todo organizado!")
            return

        for item in items:
            src = item.get("src", "")
            base_name = Path(src).name if src else "archivo"
            conf = f"{float(item.get('confidence', 0.0)):.2f}"
            domain = item.get("proposed_domain") or "General"
            proj = item.get("proposed_project") or "Sin resolver"
            dest = Path(item.get("proposed_destination", "")).name if item.get("proposed_destination") else "N/A"
            reason = item.get("human_reason") or item.get("reason") or "Sin motivo registrado"

            token_approve = self.generate_callback_token("approve", src)
            token_keep = self.generate_callback_token("keep", src)
            token_retry = self.generate_callback_token("retry", src)
            token_dismiss = self.generate_callback_token("dismiss", src)

            inline_keyboard = {
                "inline_keyboard": [
                    [
                        {"text": "✅ Aprobar", "callback_data": token_approve},
                        {"text": "📌 Mantener", "callback_data": token_keep},
                    ],
                    [
                        {"text": "🔄 Reintentar", "callback_data": token_retry},
                        {"text": "🗑️ Descartar", "callback_data": token_dismiss},
                    ],
                ]
            }

            text = (
                f"📄 *Propuesta de Maceta:* `{base_name}`\n"
                f"• *Dominio / Proyecto:* {domain} / {proj}\n"
                f"• *Destino sugerido:* `{dest}`\n"
                f"• *Confianza:* {conf}\n"
                f"• *Motivo:* _{reason}_\n"
            )
            self.send_message(chat_id, text, reply_markup=inline_keyboard)

    def handle_command_handoff(self, chat_id: Union[int, str], arg: str) -> None:
        """Comando /handoff [JZ-xxx]: devuelve el Resumen de 5 líneas del ticket."""
        ticket_target = arg.strip().upper() if arg.strip() else None
        if not BRAIN_DB.is_file():
            self.send_message(chat_id, "ℹ️ No se encontró la base `brain.sqlite3`.")
            return

        try:
            uri = f"file:{BRAIN_DB.resolve().as_posix()}?immutable=1"
            with sqlite3.connect(uri, uri=True, timeout=2) as db:
                db.row_factory = sqlite3.Row
                if ticket_target:
                    row = db.execute(
                        "SELECT ticket, project, objetivo, punto, visto, causa, siguiente, commit_sha, created_at "
                        "FROM brujula_handoffs WHERE UPPER(ticket)=? ORDER BY id DESC LIMIT 1",
                        (ticket_target,),
                    ).fetchone()
                else:
                    row = db.execute(
                        "SELECT ticket, project, objetivo, punto, visto, causa, siguiente, commit_sha, created_at "
                        "FROM brujula_handoffs WHERE COALESCE(agent_id,'') NOT LIKE 'test-%' "
                        "ORDER BY id DESC LIMIT 1"
                    ).fetchone()

                if not row:
                    msg = f"ℹ️ No se encontró handoff para el ticket `{ticket_target}`." if ticket_target else "ℹ️ No hay handoffs registrados."
                    self.send_message(chat_id, msg)
                    return

                sha_str = row["commit_sha"][:7] if row["commit_sha"] else "sin commit"
                text = (
                    f"🧭 *Handoff BRÚJULA — {row['ticket']}*\n"
                    f"Proyecto: `{row['project']}` · Commit: `{sha_str}`\n"
                    "─────────────────────────\n"
                    f"🎯 *OBJETIVO:* {row['objetivo']}\n"
                    f"📍 *PUNTO:* {row['punto']}\n"
                    f"👁️ *VISTO:* {row['visto']}\n"
                    f"🔍 *CAUSA:* {row['causa']}\n"
                    f"⏭️ *SIGUIENTE:* {row['siguiente']}\n"
                    "─────────────────────────\n"
                    f"Fecha: {row['created_at']}"
                )
                self.send_message(chat_id, text)
        except Exception as exc:
            self.send_message(chat_id, f"⚠️ Error consultando handoff: {exc}")

    def handle_command_ficha(self, chat_id: Union[int, str], raw_args: str) -> None:
        """Comando /ficha <proyecto> | <veo con número> | <debe pasar>: crea ticket en tickets/queued/."""
        parts = [p.strip() for p in raw_args.split("|")]
        if len(parts) < 3 or not parts[0] or not parts[1] or not parts[2]:
            self.send_message(
                chat_id,
                "⚠️ *Formato inválido.*\nUso correcto:\n`/ficha <proyecto> | <veo con número> | <debe pasar>`\n"
                "Ejemplo: `/ficha CryoNode | lee 10 de 88 viales en COM4 | debe leer 88 viales sin error`",
            )
            return

        proyecto, veo, debe_pasar = parts[0], parts[1], parts[2]
        today_str = datetime.date.today().isoformat()
        queued_dir = REPO_ROOT / "tickets" / "queued"
        queued_dir.mkdir(parents=True, exist_ok=True)

        # Determinar próximo ID de ticket
        all_tickets = list(queued_dir.glob("JZ-*.md")) + list((REPO_ROOT / "tickets" / "active").glob("JZ-*.md"))
        max_id = 40
        for p in all_tickets:
            m = re.match(r"JZ-(\d+)", p.name)
            if m:
                val = int(m.group(1))
                if val > max_id:
                    max_id = val
        next_id = max_id + 1
        ticket_id = f"JZ-{next_id:03d}"
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", f"{proyecto}-{veo[:25]}").strip("-").lower()
        filename = f"{ticket_id}-{slug}.md"
        ticket_file = queued_dir / filename

        content = f"""# {ticket_id} — {proyecto}: Hallazgo de Campo HITL
Fecha: {today_str}
Prioridad: P1 · Tipo: HITL / Campo · Estado: pending
Regla BRÚJULA: 1 tarea = 1 ticket = 1 chat (sin mutaciones fuera del alcance)

---

## 1. ENTORNO Y RECURSOS (EN LA MESA)
- Proyecto: {proyecto}
- Capturado vía: Telegram HITL Bridge (`brujula_telegram.py`)
- Fecha de reporte: {datetime.datetime.now().isoformat()}

---

## 2. OBSERVACIÓN FÍSICA Y CRITERIO (CON NÚMEROS)
- **Qué veo hoy (con número):** {veo}
- **Qué debe pasar:** {debe_pasar}

---

## 3. ESTADO
- Generado automáticamente desde pasarela móvil Telegram HITL.
"""
        try:
            ticket_file.write_text(content, encoding="utf-8")
            self.send_message(
                chat_id,
                f"✅ *Ficha creada exitosamente:*\n"
                f"• Ticket: `{ticket_id}`\n"
                f"• Archivo: `tickets/queued/{filename}`\n"
                f"• Proyecto: `{proyecto}`\n"
                f"• Listo para priorización o diagnóstico.",
            )
        except Exception as exc:
            self.send_message(chat_id, f"⚠️ Error al crear ficha: {exc}")

    def handle_command_stop(self, chat_id: Union[int, str]) -> None:
        """Comando /stop: crea el archivo STOP en %LOCALAPPDATA%\\JardinZen\\STOP."""
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            STOP_FILE.touch(exist_ok=True)
            self.send_message(
                chat_id,
                "🛑 *PARADA DE EMERGENCIA ACTIVADA*\n"
                f"Se creó `{STOP_FILE.name}` en el estado local.\n"
                "Los lotes en curso no se interrumpen bruscamente, pero se detendrán nuevos lotes.\n"
                "Para reanudar, usa `/resume`.",
            )
        except Exception as exc:
            self.send_message(chat_id, f"⚠️ Error al crear archivo STOP: {exc}")

    def handle_command_resume(self, chat_id: Union[int, str]) -> None:
        """Comando /resume: elimina el archivo STOP en %LOCALAPPDATA%\\JardinZen\\STOP."""
        try:
            if STOP_FILE.is_file():
                STOP_FILE.unlink()
                self.send_message(
                    chat_id,
                    "🟢 *SISTEMA REANUDADO*\n"
                    f"Se retiró `{STOP_FILE.name}`.\n"
                    "El jardín y el organizador pueden procesar nuevos lotes con normalidad.",
                )
            else:
                self.send_message(chat_id, "ℹ️ El archivo `STOP` no estaba activo. El sistema ya está en marcha.")
        except Exception as exc:
            self.send_message(chat_id, f"⚠️ Error al eliminar archivo STOP: {exc}")

    def handle_callback_query(self, callback_query: Dict[str, Any]) -> None:
        """Procesa una pulsación de botón inline HITL verificando token y whitelist."""
        cb_id = str(callback_query.get("id", ""))
        user = callback_query.get("from", {})
        user_id = user.get("id")

        if not self.is_user_allowed(user_id):
            self.answer_callback_query(cb_id, text="Acceso denegado: usuario no autorizado.", show_alert=True)
            return

        data = str(callback_query.get("data", ""))
        resolved = self.resolve_callback_token(data)
        if not resolved:
            self.answer_callback_query(cb_id, text="Botón expirado o ya utilizado.", show_alert=True)
            return

        action, src = resolved
        # Importar dinámicamente jardinero para ejecutar la acción
        try:
            import jardinero

            runtime_file = STATE_DIR / "runtime.json"
            runtime = {}
            if runtime_file.is_file():
                try:
                    runtime = json.loads(runtime_file.read_text(encoding="utf-8"))
                except Exception:
                    pass
            if not runtime:
                runtime = {"state_dir": str(STATE_DIR), "garden_dir": str(Path.home() / "JardinZen")}

            feedback_payload = {
                "source": "telegram-hitl",
                "client_name": "telegram-hitl",
                "user_id": user_id,
                "user_action": action,
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                "notes": f"[telegram-hitl] Acción HITL remota vía Telegram ({action})",
            }

            res = jardinero.update_decision_action(
                runtime,
                src,
                action,
                notes=feedback_payload["notes"],
                feedback_payload=feedback_payload,
            )

            # Notificar respuesta
            status = res.get("status", "ok") if isinstance(res, dict) else "ok"
            self.answer_callback_query(cb_id, text=f"Acción '{action}' ejecutada ({status}).")

            msg = callback_query.get("message", {})
            chat = msg.get("chat", {})
            chat_id = chat.get("id", user_id)
            base_name = Path(src).name
            self.send_message(
                chat_id,
                f"✅ *Decisión HITL confirmada:*\n"
                f"• Archivo: `{base_name}`\n"
                f"• Acción: `{action}`\n"
                f"• Estado: `{status}`\n"
                f"• Registrado en `decision_history` bajo cliente `telegram-hitl`.",
            )
        except Exception as exc:
            self.answer_callback_query(cb_id, text=f"Error ejecutando acción: {exc}", show_alert=True)

    def process_update(self, update: Dict[str, Any]) -> None:
        """Despacha un update de Telegram al handler correspondiente."""
        update_id = update.get("update_id", 0)
        if update_id > self._last_update_id:
            self._last_update_id = update_id

        # 1. Callback query (botones inline HITL)
        if "callback_query" in update:
            self.handle_callback_query(update["callback_query"])
            return

        # 2. Mensaje de texto
        msg = update.get("message") or update.get("edited_message")
        if not msg:
            return

        user = msg.get("from", {})
        user_id = user.get("id")
        chat = msg.get("chat", {})
        chat_id = chat.get("id", user_id)

        # Whitelist estricta
        if not self.is_user_allowed(user_id):
            # Rechazo silencioso o log local; nunca interactuar con atacantes
            logger.warning("Mensaje ignorado de user_id no autorizado: %s", user_id)
            return

        text = (msg.get("text") or "").strip()
        if not text:
            return

        # Despacho determinista de comandos
        cmd_parts = text.split(maxsplit=1)
        command = cmd_parts[0].lower()
        arg = cmd_parts[1].strip() if len(cmd_parts) > 1 else ""

        if "@" in command:
            command = command.split("@")[0]

        if command in ("/start", "/help"):
            help_msg = (
                "🧭 *BRÚJULA AI OS — Despacho Remoto Telegram HITL*\n"
                "─────────────────────────\n"
                "Comandos autorizados:\n"
                "• `/status`: Salud del sistema, VRAM y último handoff.\n"
                "• `/review`: Bandeja HITL con botones interactivos.\n"
                "• `/handoff [JZ-xxx]`: Resumen de 5 líneas del ticket.\n"
                "• `/ficha <proyecto> | <veo> | <debe pasar>`: Registra ficha en queued.\n"
                "• `/stop`: Activa parada de emergencia (`STOP`).\n"
                "• `/resume`: Retira el archivo `STOP`.\n"
                "─────────────────────────\n"
                "Cero RCE · Cero shell · Regla 4 AGENTS.md activa."
            )
            self.send_message(chat_id, help_msg)
        elif command == "/status":
            self.handle_command_status(chat_id)
        elif command == "/review":
            self.handle_command_review(chat_id)
        elif command == "/handoff":
            self.handle_command_handoff(chat_id, arg)
        elif command == "/ficha":
            self.handle_command_ficha(chat_id, arg)
        elif command == "/stop":
            self.handle_command_stop(chat_id)
        elif command == "/resume":
            self.handle_command_resume(chat_id)
        else:
            self.send_message(
                chat_id,
                f"❓ Comando desconocido `{command}`. Usa `/status`, `/review`, `/handoff`, `/ficha`, `/stop` o `/resume`.",
            )

    def poll_once(self, timeout_seconds: int = 2) -> None:
        """Realiza un ciclo de long-polling getUpdates."""
        params: Dict[str, Any] = {
            "offset": self._last_update_id + 1,
            "timeout": timeout_seconds,
            "allowed_updates": ["message", "callback_query"],
        }
        resp = self.api_request("getUpdates", params, timeout=float(timeout_seconds + 5))
        if resp.get("ok"):
            results = resp.get("result", [])
            for upd in results:
                try:
                    self.process_update(upd)
                except Exception as exc:
                    logger.error("Error procesando update %s: %s", upd.get("update_id"), exc)

    def start_polling_loop(self) -> None:
        """Bucle principal de ejecución para correr en un daemon thread."""
        self.running = True
        backoff = 1.0
        while self.running:
            try:
                self.poll_once(timeout_seconds=2)
                backoff = 1.0
            except Exception as exc:
                logger.warning("Error en polling loop: %s. Reintentando en %.1fs", exc, backoff)
                time.sleep(backoff)
                backoff = min(backoff * 2.0, 30.0)

            interval = float(self.config.get("polling_interval_seconds", 2.0))
            time.sleep(max(0.1, interval))

    def start_async(self) -> bool:
        """Inicia el bridge en un hilo separado si está configurado y habilitado."""
        if not self.config.get("enabled"):
            return False
        if not self.config.get("bot_token") or not self.config.get("allowed_user_ids"):
            return False
        if self._thread and self._thread.is_alive():
            return True

        self._thread = threading.Thread(target=self.start_polling_loop, daemon=True, name="brujula_telegram_loop")
        self._thread.start()
        return True

    def stop(self) -> None:
        """Detiene el hilo del bridge limpiamente."""
        self.running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)


def send_notification(event_type: str, summary_5_lines: str, config_path: Optional[Path] = None) -> bool:
    """Función proactiva para notificar a los chats de allowed_user_ids cuando un evento ocurre."""
    cfg = load_telegram_config(config_path)
    if not cfg.get("enabled") or not cfg.get("bot_token") or not cfg.get("allowed_user_ids"):
        return False

    bridge = TelegramBridge(config_path=config_path)
    msg = (
        f"🔔 *Notificación BRÚJULA — {event_type}*\n"
        "─────────────────────────\n"
        f"{summary_5_lines}\n"
    )
    sent_any = False
    for uid in cfg.get("allowed_user_ids", []):
        r = bridge.send_message(uid, msg)
        if r.get("ok"):
            sent_any = True
    return sent_any


if __name__ == "__main__":
    import sys

    print("=== BRÚJULA Telegram HITL Bridge ===")
    status = get_telegram_status()
    print(json.dumps(status, indent=2, ensure_ascii=False))
    if not status["enabled"]:
        print("\nEl bot está deshabilitado. Consulta docs/PASARELA_TELEGRAM_BRUJULA.md para activarlo.")
        sys.exit(0)

    bridge = TelegramBridge()
    print("Iniciando polling...")
    try:
        bridge.start_polling_loop()
    except KeyboardInterrupt:
        print("\nDeteniendo...")
        bridge.stop()
