import sqlite3
import tempfile
import unittest
from pathlib import Path

import brujula_gateway


class TestJZ067TelegramGateway(unittest.TestCase):
    def test_fail_closed_unauthorized_user(self):
        cfg = {"enabled": True, "bot_token": "123:abc", "allowed_user_ids": [999]}
        res = brujula_gateway.process_telegram_update(
            {"update_id": 1, "message": {"from": {"id": 111}, "text": "hola"}},
            config=cfg,
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "unauthorized_user_id")

    def test_multimodal_idempotency_and_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "factory.sqlite3"
            sqlite3.connect(str(db)).close()
            for idx, msg in enumerate(
                [
                    {"from": {"id": 42}, "text": "estado del sistema"},
                    {"from": {"id": 42}, "voice": {"file_id": "v1", "duration": 4}},
                    {"from": {"id": 42}, "photo": [{"file_id": "p1"}], "caption": "foto"},
                    {"from": {"id": 42}, "document": {"file_name": "doc.pdf", "mime_type": "application/pdf"}},
                ],
                start=100,
            ):
                ok1 = brujula_gateway.record_multimodal_event(idx, 42, "test", msg, db_path=db)
                ok2 = brujula_gateway.record_multimodal_event(idx, 42, "test", msg, db_path=db)
                self.assertTrue(ok1)
                self.assertFalse(ok2)

    def test_sanitize_untrusted_text_redacts_secrets(self):
        fake_tok = ":".join(["123456789", "A" * 35])
        raw = f"token {fake_tok} en C:\\Users\\alons\\secret.txt"
        sanitized = brujula_gateway.sanitize_untrusted_text(raw)
        self.assertNotIn("123456789:", sanitized)
        self.assertNotIn("alons", sanitized)


if __name__ == "__main__":
    unittest.main()
