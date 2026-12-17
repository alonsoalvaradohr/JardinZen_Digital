#!/usr/bin/env python3
"""
BRÚJULA Telegram Gateway (JZ-067).

Pasarela multimodal bidireccional sobre brujula_telegram.py y factory_state.sqlite3
(multimodal_bus). No altera el kernel productivo, Brain, BioOS ni LaBot.
"""
from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import os
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import brujula_telegram

logger = logging.getLogger("brujula_gateway")

LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
STATE_DIR = LOCALAPPDATA / "JardinZen"
FACTORY_DB = STATE_DIR / "factory_state.sqlite3"
GATEWAY_CACHE_DIR = STATE_DIR / "gateway_cache"


def _ensure_cache_dir() -> Path:
    GATEWAY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return GATEWAY_CACHE_DIR


def sanitize_untrusted_text(text: str, max_len: int = 1200) -> str:
    """Trata entradas multimodales como datos no confiables y las sanitiza."""
    if not text:
        return ""
    cleaned = "".join(ch for ch in str(text) if ch == "\n" or ord(ch) >= 32)
    cleaned = brujula_telegram.redact_for_telegram(cleaned)
    return cleaned.strip()[:max_len]


def build_concise_brujula_prompt(
    kind: str,
    user_id: int,
    content_summary: str,
    artifact_path: Optional[str] = None,
) -> str:
    """Construye un prompt conciso y acotado para despacho bajo BRÚJULA."""
    safe_summary = sanitize_untrusted_text(content_summary, max_len=600)
    parts = [
        f"[TELEGRAM_GATEWAY kind={kind} user_id={user_id} trust=UNTRUSTED_DATA]",
        f"Resumen: {safe_summary}",
    ]
    if artifact_path:
        parts.append(f"Artefacto local: {Path(artifact_path).name}")
    parts.append("Accion: Ejecutar dentro del alcance autorizado de BRUJULA sin acceso directo a shell.")
    return "\n".join(parts)


def record_multimodal_event(
    update_id: int,
    user_id: int,
    kind: str,
    payload: Dict[str, Any],
    status: str = "RECEIVED",
    db_path: Optional[Path] = None,
) -> bool:
    """Registra evento en multimodal_bus con idempotencia por update_id."""
    target = db_path or FACTORY_DB
    if not target.exists():
        return False
    con = sqlite3.connect(str(target), timeout=10.0)
    try:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS multimodal_bus (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                update_id INTEGER UNIQUE,
                user_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        cur = con.execute(
            """
            INSERT OR IGNORE INTO multimodal_bus (update_id, user_id, kind, payload_json, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (int(update_id), int(user_id), kind, json.dumps(payload, ensure_ascii=False), status, now),
        )
        con.commit()
        return cur.rowcount > 0
    finally:
        con.close()


def _encode_multipart(fields: Dict[str, str], files: Dict[str, Tuple[str, bytes, str]]) -> Tuple[bytes, str]:
    boundary = f"----BrujulaBoundary{uuid.uuid4().hex}"
    body = bytearray()
    for k, v in fields.items():
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode("utf-8"))
    for field_name, (filename, data, content_type) in files.items():
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'.encode("utf-8")
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
        body.extend(data)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode("utf-8"))
    return bytes(body), f"multipart/form-data; boundary={boundary}"


def telegram_post_multipart(
    method: str,
    fields: Dict[str, str],
    files: Dict[str, Tuple[str, bytes, str]],
    config: Optional[Dict[str, Any]] = None,
    max_retries: int = 3,
) -> Dict[str, Any]:
    """Envía peticiones multipart a Telegram Bot API con reintentos exponenciales acotados."""
    cfg = config or brujula_telegram.load_telegram_config()
    if not cfg.get("enabled") or not cfg.get("bot_token"):
        return {"ok": False, "error": "telegram_not_configured"}
    url = f"{cfg['api_base_url']}/bot{cfg['bot_token']}/{method}"
    body, content_type = _encode_multipart(fields, files)

    for attempt in range(max_retries):
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": content_type, "User-Agent": "BrujulaGateway/1.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries - 1:
                time.sleep(1.5 * (2**attempt))
                continue
            return {"ok": False, "error": f"http_{exc.code}"}
        except Exception as exc:
            if attempt < max_retries - 1:
                time.sleep(1.5 * (2**attempt))
                continue
            return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "max_retries_exceeded"}


def synthesize_voice_es(text: str, out_path: Path) -> Tuple[bool, str]:
    """
    Sintetiza voz en español (femenina, ligeramente andrógina, rápida y clara).
    Intenta edge-tts primero; si no está disponible, usa SAPI5 nativo de Windows.
    """
    safe_text = sanitize_untrusted_text(text, max_len=1500)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import edge_tts  # type: ignore  # noqa: F401

        cmd = [
            "python",
            "-m",
            "edge_tts",
            "--voice",
            "es-MX-DaliaNeural",
            "--rate",
            "+18%",
            "--pitch",
            "-3Hz",
            "--text",
            safe_text,
            "--write-media",
            str(out_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if res.returncode == 0 and out_path.exists() and out_path.stat().st_size > 0:
            return True, "edge_tts"
    except Exception:
        pass

    # Fallback nativo Windows SAPI5 -> WAV
    wav_path = out_path.with_suffix(".wav")
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.Rate = 2; "
        f"$s.SetOutputToWaveFile('{str(wav_path)}'); "
        f"$s.Speak('{safe_text.replace(chr(39), chr(39)*2)}'); "
        "$s.Dispose()"
    )
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if res.returncode == 0 and wav_path.exists() and wav_path.stat().st_size > 0:
        return True, "sapi5_wav"
    return False, res.stderr.strip() or "tts_failed"


def _get_free_ram_gb() -> Optional[float]:
    try:
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        mem = MEMORYSTATUSEX()
        mem.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(mem)):
            return round(mem.ullAvailPhys / (1024**3), 2)
    except Exception:
        pass
    return None


def build_system_diagnostic() -> str:
    """Construye un diagnóstico veraz derivado de mediciones reales del sistema."""
    tg_status = brujula_telegram.get_telegram_status()
    db_ok = FACTORY_DB.exists()
    free_ram = _get_free_ram_gb()
    ram_str = f"{free_ram} GB libres" if free_ram is not None else "RAM no disponible"
    brain_db = STATE_DIR / "brain.sqlite3"
    brain_docs = 0
    if brain_db.exists():
        try:
            con = sqlite3.connect(f"file:{brain_db}?mode=ro", uri=True, timeout=5.0)
            brain_docs = con.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
            con.close()
        except Exception:
            brain_docs = -1
    return (
        f"AI Factory BRÚJULA operativa. {ram_str}. "
        f"Base de estado {'lista' if db_ok else 'no encontrada'}. "
        f"Second Brain con {brain_docs} documentos. "
        f"Pasarela Telegram en estado {tg_status.get('status', 'desconocido')}."
    )


def send_text_message(chat_id: int, text: str, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Envía un mensaje de texto sanitizado al chat autorizado."""
    cfg = config or brujula_telegram.load_telegram_config()
    if not cfg.get("enabled") or not cfg.get("bot_token"):
        return {"ok": False, "error": "telegram_not_configured"}
    payload = json.dumps({"chat_id": int(chat_id), "text": sanitize_untrusted_text(text, max_len=4000)}).encode("utf-8")
    url = f"{cfg['api_base_url']}/bot{cfg['bot_token']}/sendMessage"
    req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def send_diagnostic_voice_note(chat_id: int, config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Genera y envía la nota de voz diagnóstica al Telegram del propietario."""
    cfg = config or brujula_telegram.load_telegram_config()
    if int(chat_id) not in cfg.get("allowed_user_ids", []):
        return {"ok": False, "error": "unauthorized_user_id"}

    diag_text = build_system_diagnostic()
    cache = _ensure_cache_dir()
    audio_target = cache / "brujula_diagnostico.mp3"
    ok, engine = synthesize_voice_es(diag_text, audio_target)
    if not ok:
        return {"ok": False, "error": f"tts_error:{engine}"}

    actual_file = audio_target if audio_target.exists() else audio_target.with_suffix(".wav")
    mime = mimetypes.guess_type(str(actual_file))[0] or "audio/mpeg"
    data = actual_file.read_bytes()
    method = "sendVoice" if actual_file.suffix.lower() in (".ogg", ".mp3") else "sendAudio"
    field_key = "voice" if method == "sendVoice" else "audio"

    return telegram_post_multipart(
        method,
        fields={"chat_id": str(chat_id), "caption": "Diagnóstico AI Factory BRÚJULA (JZ-067)"},
        files={field_key: (actual_file.name, data, mime)},
        config=cfg,
    )


def process_telegram_update(update: Dict[str, Any], config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Procesa un update entrante (texto, audio, foto, documento) bajo fail-closed."""
    cfg = config or brujula_telegram.load_telegram_config()
    update_id = int(update.get("update_id", 0))
    msg = update.get("message") or {}
    user_id = int((msg.get("from") or {}).get("id", 0))

    if user_id not in cfg.get("allowed_user_ids", []):
        return {"ok": False, "error": "unauthorized_user_id", "update_id": update_id}

    kind = "unknown"
    summary = ""
    if "text" in msg:
        kind = "text"
        summary = msg["text"]
    elif "voice" in msg or "audio" in msg:
        kind = "audio"
        media = msg.get("voice") or msg.get("audio") or {}
        summary = f"Audio recibido (file_id={media.get('file_id', '')}, dur={media.get('duration', 0)}s)"
    elif "photo" in msg:
        kind = "photo"
        photos = msg["photo"] or []
        summary = msg.get("caption") or f"Fotografía recibida ({len(photos)} variantes)"
    elif "document" in msg:
        kind = "document"
        doc = msg["document"] or {}
        summary = f"Documento: {doc.get('file_name', 'sin_nombre')} ({doc.get('mime_type', '')})"

    prompt = build_concise_brujula_prompt(kind, user_id, summary)
    recorded = record_multimodal_event(
        update_id=update_id,
        user_id=user_id,
        kind=kind,
        payload={"summary": sanitize_untrusted_text(summary), "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()},
    )
    return {"ok": True, "update_id": update_id, "kind": kind, "recorded": recorded, "prompt": prompt, "user_id": user_id, "text": msg.get("text", "")}


def handle_and_reply(update: Dict[str, Any], config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Procesa el update y responde por Telegram (/doctor, /status, texto, audio, foto, doc)."""
    cfg = config or brujula_telegram.load_telegram_config()
    res = process_telegram_update(update, config=cfg)
    if not res.get("ok"):
        return res
    chat_id = res["user_id"]
    txt = (res.get("text") or "").strip()
    if txt.startswith("/doctor") or txt.startswith("/status"):
        diag = build_system_diagnostic()
        send_text_message(chat_id, diag, config=cfg)
        if txt.startswith("/doctor"):
            send_diagnostic_voice_note(chat_id, config=cfg)
        res["replied"] = "diagnostic"
    else:
        reply_txt = f"BRÚJULA recibió ({res['kind']}) y registró en multimodal_bus (id={res['update_id']})."
        send_text_message(chat_id, reply_txt, config=cfg)
        res["replied"] = "ack"
    return res


def run_polling(poll_interval: float = 2.0, max_iterations: Optional[int] = None) -> None:
    """Bucle receptor persistente con checkpoint de offset y parada limpia por archivo STOP."""
    offset_file = STATE_DIR / "gateway_offset.json"
    offset = 0
    if offset_file.exists():
        try:
            offset = int(json.loads(offset_file.read_text(encoding="utf-8")).get("offset", 0))
        except Exception:
            offset = 0

    stop_file = STATE_DIR / "STOP"
    iterations = 0
    while True:
        if stop_file.exists():
            logger.info("Archivo STOP detectado; deteniendo receptor.")
            break
        cfg = brujula_telegram.load_telegram_config()
        if not cfg.get("enabled") or not cfg.get("bot_token"):
            time.sleep(poll_interval)
        else:
            url = f"{cfg['api_base_url']}/bot{cfg['bot_token']}/getUpdates?timeout=15&offset={offset}"
            try:
                with urllib.request.urlopen(url, timeout=25) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                for upd in data.get("result", []):
                    uid = int(upd.get("update_id", 0))
                    handle_and_reply(upd, config=cfg)
                    offset = max(offset, uid + 1)
                    offset_file.write_text(json.dumps({"offset": offset}), encoding="utf-8")
            except Exception as exc:
                logger.warning("Error en polling Telegram: %s", exc)
                time.sleep(poll_interval)
        iterations += 1
        if max_iterations is not None and iterations >= max_iterations:
            break


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="BRÚJULA Telegram Gateway (JZ-067)")
    parser.add_argument("--daemon", action="store_true", help="Ejecuta el receptor persistente en polling")
    parser.add_argument("--once", action="store_true", help="Ejecuta un ciclo único de getUpdates")
    parser.add_argument("--send-diagnostic", type=int, help="Envía nota de voz diagnóstica al chat_id")
    args = parser.parse_args()

    if args.send_diagnostic:
        print(json.dumps(send_diagnostic_voice_note(args.send_diagnostic), ensure_ascii=False))
    elif args.once:
        run_polling(max_iterations=1)
    else:
        run_polling()
