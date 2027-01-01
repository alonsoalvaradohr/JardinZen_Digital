#!/usr/bin/env python3
"""
Pruebas de Contrato y Validación de la Pasarela Remota Telegram HITL (JZ-040).

Gobernanza de Seguridad:
- Cero llamadas a internet (Levanta un Mock HTTP Server local en 127.0.0.1).
- Valida bloqueo estricto de usuarios no autorizados (whitelist).
- Valida función de sanitización determinista redact_for_telegram() (Regla 4 AGENTS.md).
- Valida ciclo de vida HITL completo: botón inline con token HMAC -> update_decision_action -> decision_history.
- Valida creación de ficha estandarizada con /ficha en tickets/queued/.
- Valida activación y desactivación de la parada de emergencia (/stop y /resume).
"""
from __future__ import annotations

import datetime
import json
import os
import shutil
import sqlite3
from contextlib import closing
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Dict, List

import brujula_telegram


class MockTelegramHandler(BaseHTTPRequestHandler):
    """Servidor mock local en 127.0.0.1 que emula la API de Telegram."""

    # Almacenamiento en clase para inspección de peticiones durante tests
    requests_log: List[Dict[str, Any]] = []
    pending_updates: List[Dict[str, Any]] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length > 0 else b""
        payload = json.loads(body.decode("utf-8")) if body else {}

        endpoint = self.path.split("/")[-1]
        MockTelegramHandler.requests_log.append({"endpoint": endpoint, "payload": payload, "method": "POST"})

        if endpoint == "getUpdates":
            updates = list(MockTelegramHandler.pending_updates)
            MockTelegramHandler.pending_updates.clear()
            self._json({"ok": True, "result": updates})
        elif endpoint in ("sendMessage", "answerCallbackQuery"):
            self._json({"ok": True, "result": {"message_id": 1001, "chat": {"id": payload.get("chat_id")}}})
        else:
            self._json({"ok": True, "result": {}})

    def do_GET(self):
        endpoint = self.path.split("/")[-1]
        MockTelegramHandler.requests_log.append({"endpoint": endpoint, "method": "GET"})
        self._json({"ok": True, "result": {}})

    def _json(self, data: Dict[str, Any], code: int = 200):
        res = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(res)))
        self.end_headers()
        self.wfile.write(res)

    def log_message(self, format, *args):
        # Silenciar logs en terminal de pruebas
        pass


class TestJZ040TelegramHITL(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Iniciar servidor mock local en puerto efímero
        MockTelegramHandler.requests_log = []
        MockTelegramHandler.pending_updates = []
        cls.server = HTTPServer(("127.0.0.1", 0), MockTelegramHandler)
        cls.port = cls.server.server_address[1]
        cls.mock_url = f"http://127.0.0.1:{cls.port}"
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        MockTelegramHandler.requests_log.clear()
        MockTelegramHandler.pending_updates.clear()
        self.tmp_dir = tempfile.mkdtemp(prefix="test_jz040_tg_")
        self.state_dir = Path(self.tmp_dir) / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)

        # Configurar módulo brujula_telegram para apuntar al entorno de prueba temporal
        self.config_path = self.state_dir / "telegram_config.json"
        mock_token = f"123456789:{'A' * 35}"
        self.config_data = {
            "enabled": True,
            "bot_token": mock_token,
            "allowed_user_ids": [10001, 10002],
            "api_base_url": self.mock_url,
            "polling_interval_seconds": 0.1,
        }
        self.config_path.write_text(json.dumps(self.config_data), encoding="utf-8")

        # Monkey-patch paths de brujula_telegram
        self._orig_state_dir = brujula_telegram.STATE_DIR
        self._orig_stop_file = brujula_telegram.STOP_FILE
        self._orig_brain_db = brujula_telegram.BRAIN_DB
        self._orig_index_db = brujula_telegram.INDEX_DB

        brujula_telegram.STATE_DIR = self.state_dir
        brujula_telegram.STOP_FILE = self.state_dir / "STOP"
        brujula_telegram.BRAIN_DB = self.state_dir / "brain.sqlite3"
        brujula_telegram.INDEX_DB = self.state_dir / "index.sqlite3"

        # Inicializar index.sqlite3 con decisions y decision_history
        with closing(sqlite3.connect(brujula_telegram.INDEX_DB)) as db, db:
            db.execute(
                """
                CREATE TABLE decisions (
                    src TEXT PRIMARY KEY,
                    status TEXT,
                    reason TEXT,
                    seen_at TEXT,
                    human_reason TEXT,
                    category TEXT,
                    evidence TEXT,
                    proposed_domain TEXT,
                    proposed_project TEXT,
                    proposed_destination TEXT,
                    confidence REAL,
                    sample_preview TEXT,
                    user_action TEXT,
                    action_notes TEXT,
                    action_at TEXT
                )
                """
            )
            db.execute(
                """
                CREATE TABLE decision_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    src TEXT,
                    previous_status TEXT,
                    new_status TEXT,
                    action TEXT,
                    reason TEXT,
                    destination TEXT,
                    recorded_at TEXT,
                    notes TEXT,
                    feedback_payload TEXT,
                    chosen_destination TEXT
                )
                """
            )
            # Insertar registro de prueba en REVIEW
            db.execute(
                """
                INSERT INTO decisions (src, status, reason, proposed_domain, proposed_project, proposed_destination, confidence, seen_at)
                VALUES ('C:\\Users\\alons\\Downloads\\00_MACETA\\prueba_sensor.c', 'REVIEW', 'Baja confianza', 'Ingenieria', 'CryoNode', 'E:\\alons\\CryoNode\\prueba_sensor.c', 0.65, '2026-11-15T12:00:00Z')
                """
            )

        # Inicializar brain.sqlite3 con brujula_handoffs
        with closing(sqlite3.connect(brujula_telegram.BRAIN_DB)) as db, db:
            db.execute(
                """
                CREATE TABLE brujula_handoffs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket TEXT NOT NULL,
                    project TEXT NOT NULL,
                    objetivo TEXT NOT NULL,
                    punto TEXT NOT NULL,
                    visto TEXT NOT NULL,
                    causa TEXT NOT NULL,
                    siguiente TEXT NOT NULL,
                    quota_open_pct REAL,
                    quota_close_pct REAL,
                    hardware_trips INTEGER,
                    load_minutes REAL,
                    commit_sha TEXT,
                    agent_id TEXT,
                    model TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            db.execute(
                """
                INSERT INTO brujula_handoffs (ticket, project, objetivo, punto, visto, causa, siguiente, commit_sha, created_at)
                VALUES ('JZ-039', 'JardinZen_Digital', 'Cascada multi-señal', 'Cierre JZ-017', '47 clasificaciones', 'Consenso por carpeta', 'Desplegar JZ-040', '37bc167425', '2026-11-15T18:26:31Z')
                """
            )

        self.bridge = brujula_telegram.TelegramBridge(config_path=self.config_path)

    def tearDown(self):
        brujula_telegram.STATE_DIR = self._orig_state_dir
        brujula_telegram.STOP_FILE = self._orig_stop_file
        brujula_telegram.BRAIN_DB = self._orig_brain_db
        brujula_telegram.INDEX_DB = self._orig_index_db
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_01_privacy_redaction_rule_4(self):
        """Verifica que redact_for_telegram elimine rutas privadas y tokens según Regla 4."""
        sample_secret = f"123456789:{'X' * 35}"
        raw_text = (
            f"Archivo ubicado en C:\\Users\\alons\\Documents\\secreto.pdf "
            f"y token de bot {sample_secret} con ruta D:\\data\\test.txt"
        )
        redacted = brujula_telegram.redact_for_telegram(raw_text)

        self.assertNotIn("C:\\Users\\alons", redacted)
        self.assertIn("<HOME>", redacted)
        self.assertNotIn(sample_secret, redacted)
        self.assertIn("[REDACTED_TOKEN]", redacted)

    def test_02_whitelist_rejection(self):
        """Verifica que mensajes o callbacks de user_id no autorizado sean rechazados silenciosamente."""
        attacker_id = 99999  # No en whitelist [10001, 10002]
        update = {
            "update_id": 1,
            "message": {
                "message_id": 10,
                "from": {"id": attacker_id, "first_name": "Attacker"},
                "chat": {"id": attacker_id},
                "text": "/status",
            },
        }

        self.bridge.process_update(update)

        # No debe haber enviado ningún mensaje de respuesta al atacante
        sent_messages = [r for r in MockTelegramHandler.requests_log if r["endpoint"] == "sendMessage"]
        self.assertEqual(len(sent_messages), 0)

    def test_03_status_command_authorized(self):
        """Verifica comando /status para usuario autorizado devolviendo estado, VRAM y handoff."""
        update = {
            "update_id": 2,
            "message": {
                "message_id": 11,
                "from": {"id": 10001, "first_name": "Alonso"},
                "chat": {"id": 10001},
                "text": "/status",
            },
        }

        self.bridge.process_update(update)

        sent_messages = [r for r in MockTelegramHandler.requests_log if r["endpoint"] == "sendMessage"]
        self.assertEqual(len(sent_messages), 1)
        payload = sent_messages[0]["payload"]
        self.assertEqual(payload["chat_id"], 10001)
        self.assertIn("BRÚJULA AI OS", payload["text"])
        self.assertIn("Cola REVIEW", payload["text"])
        self.assertIn("JZ-039", payload["text"])

    def test_04_review_and_hitl_inline_button_lifecycle(self):
        """Verifica /review enviando botones inline y callback query descartando/manteniendo decisión en index.sqlite3."""
        # 1. Ejecutar /review
        update_review = {
            "update_id": 3,
            "message": {
                "message_id": 12,
                "from": {"id": 10001, "first_name": "Alonso"},
                "chat": {"id": 10001},
                "text": "/review",
            },
        }
        self.bridge.process_update(update_review)

        sent_messages = [r for r in MockTelegramHandler.requests_log if r["endpoint"] == "sendMessage"]
        self.assertEqual(len(sent_messages), 1)
        review_msg = sent_messages[0]["payload"]
        self.assertIn("reply_markup", review_msg)
        inline_kb = review_msg["reply_markup"]["inline_keyboard"]
        dismiss_button = inline_kb[1][1]  # [Descartar]
        self.assertIn("Descartar", dismiss_button["text"])
        callback_token = dismiss_button["callback_data"]

        # 2. Simular clic en el botón [Descartar] con el callback_token recibido
        update_cb = {
            "update_id": 4,
            "callback_query": {
                "id": "cb_query_999",
                "from": {"id": 10001, "first_name": "Alonso"},
                "data": callback_token,
                "message": {"chat": {"id": 10001}},
            },
        }
        self.bridge.process_update(update_cb)

        # Verificar respuesta answerCallbackQuery
        answered = [r for r in MockTelegramHandler.requests_log if r["endpoint"] == "answerCallbackQuery"]
        self.assertEqual(len(answered), 1)
        self.assertEqual(answered[0]["payload"]["callback_query_id"], "cb_query_999")

        # Verificar que en index.sqlite3 se registró la acción de feedback HITL
        with closing(sqlite3.connect(brujula_telegram.INDEX_DB)) as db, db:
            row = db.execute("SELECT action, notes, feedback_payload FROM decision_history ORDER BY id DESC LIMIT 1").fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row[0], "dismiss")
            self.assertIn("telegram-hitl", row[1])
            fb = json.loads(row[2])
            self.assertEqual(fb.get("source"), "telegram-hitl")

    def test_05_ficha_creation(self):
        """Verifica /ficha creando un ticket estandarizado en tickets/queued/."""
        queued_dir = brujula_telegram.REPO_ROOT / "tickets" / "queued"
        queued_files_before = set(queued_dir.glob("JZ-*.md"))

        cmd_text = "/ficha KinetiX | Motor eje Z vibra a 1200 RPM | Reducir aceleracion a 800 RPM"
        update = {
            "update_id": 5,
            "message": {
                "message_id": 13,
                "from": {"id": 10001, "first_name": "Alonso"},
                "chat": {"id": 10001},
                "text": cmd_text,
            },
        }
        self.bridge.process_update(update)

        queued_files_after = set(queued_dir.glob("JZ-*.md"))
        new_files = queued_files_after - queued_files_before
        self.assertEqual(len(new_files), 1)
        new_ticket = list(new_files)[0]

        try:
            content = new_ticket.read_text(encoding="utf-8")
            self.assertIn("KinetiX: Hallazgo de Campo HITL", content)
            self.assertIn("Motor eje Z vibra a 1200 RPM", content)
            self.assertIn("brujula_telegram.py", content)
        finally:
            # Limpiar archivo generado por el test
            new_ticket.unlink(missing_ok=True)

    def test_06_stop_and_resume_commands(self):
        """Verifica que /stop cree el archivo STOP y /resume lo elimine."""
        self.assertFalse(brujula_telegram.STOP_FILE.is_file())

        # Enviar /stop
        self.bridge.process_update({
            "update_id": 6,
            "message": {"message_id": 14, "from": {"id": 10001}, "chat": {"id": 10001}, "text": "/stop"},
        })
        self.assertTrue(brujula_telegram.STOP_FILE.is_file())

        # Enviar /resume
        self.bridge.process_update({
            "update_id": 7,
            "message": {"message_id": 15, "from": {"id": 10001}, "chat": {"id": 10001}, "text": "/resume"},
        })
        self.assertFalse(brujula_telegram.STOP_FILE.is_file())

    def test_07_visor_api_telegram_status(self):
        """Verifica la función get_telegram_status expuesta para visor.py."""
        status = brujula_telegram.get_telegram_status(config_path=self.config_path)
        self.assertTrue(status["ok"])
        self.assertTrue(status["enabled"])
        self.assertEqual(status["allowed_users_count"], 2)
        # La API expone solo presencia; ni siquiera devuelve un fragmento del token.
        self.assertTrue(status["bot_token_configured"])
        self.assertNotIn("bot_token_preview", status)


if __name__ == "__main__":
    unittest.main()
