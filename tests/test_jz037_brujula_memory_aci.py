#!/usr/bin/env python3
"""
Pruebas de validación automatizada para JZ-037:
Memoria Paginada (brujula_handoffs), Resumen de 5 Líneas y Primitivas ACI (open_code_window, inspect_scratch_log).
Usa bases SQLite temporales completamente aisladas para evitar contaminación de brain.sqlite3.
"""
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import brain
import mcp_server
import visor


class TestJZ037BrujulaMemoryACI(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="jz037_test_")
        self.fake_state_dir = Path(self.temp_dir) / "state"
        self.fake_state_dir.mkdir(parents=True, exist_ok=True)
        self.fake_brain_db = self.fake_state_dir / "brain.sqlite3"

        # Inicializar esquema en base temporal
        con = sqlite3.connect(self.fake_brain_db)
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS agent_mutations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                client_name TEXT NOT NULL,
                model TEXT,
                operation TEXT NOT NULL,
                target_path TEXT NOT NULL,
                before_sha256 TEXT,
                after_sha256 TEXT,
                evidence TEXT,
                status TEXT NOT NULL,
                recorded_at TEXT NOT NULL,
                details TEXT
            );
            CREATE TABLE IF NOT EXISTS project_entities (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                canonical_path TEXT,
                identity_key TEXT,
                status TEXT NOT NULL,
                evidence TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS brujula_handoffs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket TEXT NOT NULL,
                project TEXT NOT NULL DEFAULT 'JardinZen_Digital',
                objetivo TEXT NOT NULL,
                punto TEXT NOT NULL,
                visto TEXT NOT NULL,
                causa TEXT NOT NULL,
                siguiente TEXT NOT NULL,
                quota_open_pct REAL,
                quota_close_pct REAL,
                hardware_trips INTEGER DEFAULT 0,
                load_minutes REAL,
                commit_sha TEXT,
                agent_id TEXT,
                model TEXT,
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_brujula_handoffs_ticket ON brujula_handoffs(ticket, id DESC);
            """
        )
        con.commit()
        con.close()

        # Monkeypatch de bases en mcp_server y visor
        self._orig_brain_db = brain.DB_FILE
        self._orig_visor_state_dir = visor.STATE_DIR
        brain.DB_FILE = self.fake_brain_db
        visor.STATE_DIR = self.fake_state_dir

    def tearDown(self):
        brain.DB_FILE = self._orig_brain_db
        visor.STATE_DIR = self._orig_visor_state_dir
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_save_and_get_ticket_handoff_lifecycle(self):
        """Verifica el ciclo completo de almacenamiento y recuperación de un handoff de 5 líneas."""
        payload = {
            "ticket": "JZ-037",
            "project": "JardinZen_Digital",
            "objetivo": "Implementar kernel de memoria paginada y ACI en MCP v3.0.",
            "punto": "main @ 24e52c8; repositorio limpio y esquemas SQLite sincronizados.",
            "visto": "Pruebas unitarias ejecutadas al 100% en base aislada temporal.",
            "causa": "Confirmada: falta de primitivas ACI obligaba a lecturas de archivos gigantes.",
            "siguiente": "Ticket JZ-038: Automatización de ingestion y progressive skill loading.",
            "quota_open_pct": 15.0,
            "quota_close_pct": 22.5,
            "hardware_trips": 0,
            "load_minutes": 12.0,
            "commit_sha": "abc1234",
            "agent_id": "test-agent",
            "model": "test-model"
        }
        res_save = mcp_server.handle_save_ticket_handoff(payload)
        self.assertEqual(res_save.get("status"), "ok")
        self.assertIn("handoff_id", res_save)
        self.assertIn("OBJETIVO:  Implementar", res_save.get("summary_5_lines", ""))

        # Recuperar vía get_ticket_handoff
        res_get = mcp_server.handle_get_ticket_handoff({"ticket": "JZ-037"})
        self.assertEqual(res_get.get("status"), "ok")
        self.assertEqual(res_get.get("count"), 1)
        latest = res_get.get("latest")
        self.assertIsNotNone(latest)
        self.assertEqual(latest.get("ticket"), "JZ-037")
        self.assertEqual(latest.get("punto"), payload["punto"])
        self.assertIn("SIGUIENTE: Ticket JZ-038", latest.get("summary_5_lines", ""))

    def test_save_ticket_handoff_validation_rejections(self):
        """Verifica el rechazo estricto de resúmenes incompletos, excesivos o con placeholders."""
        # 1. Campo faltante
        res_missing = mcp_server.handle_save_ticket_handoff({
            "ticket": "JZ-037",
            "objetivo": "Solo objetivo"
        })
        self.assertEqual(res_missing.get("status"), "error")
        self.assertIn("faltantes", res_missing.get("error", "").lower())

        # 2. Campo mayor a 280 caracteres
        res_toolong = mcp_server.handle_save_ticket_handoff({
            "ticket": "JZ-037",
            "objetivo": "X" * 300,
            "punto": "punto válido",
            "visto": "visto válido",
            "causa": "causa válida",
            "siguiente": "siguiente válido"
        })
        self.assertEqual(res_toolong.get("status"), "error")
        self.assertIn("280", res_toolong.get("error", ""))

        # 3. Placeholder inválido (TODO / pendiente)
        res_placeholder = mcp_server.handle_save_ticket_handoff({
            "ticket": "JZ-037",
            "objetivo": "TODO",
            "punto": "punto válido",
            "visto": "visto válido",
            "causa": "causa válida",
            "siguiente": "siguiente válido"
        })
        self.assertEqual(res_placeholder.get("status"), "error")
        self.assertIn("placeholders", res_placeholder.get("error", "").lower())

    def test_open_code_window_bounded_and_secret_redaction(self):
        """Verifica que open_code_window limite el tramo a <= 80 líneas y censure secretos."""
        test_file = Path(self.temp_dir) / "test_module.py"
        lines = []
        for i in range(1, 120):
            if i == 50:
                lines.append("def target_function(x, y):\n")
            elif i == 55:
                lines.append("    api_key = 'abcdef1234567890abcdef1234567890'  # private token\n")
            else:
                lines.append(f"    # line number {i} with code\n")
        test_file.write_text("".join(lines), encoding="utf-8")

        # Configurar fake project entity para autorizar la ruta
        con = sqlite3.connect(self.fake_brain_db)
        con.execute(
            "INSERT INTO project_entities VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("tree:test", "test", "git", str(self.temp_dir), "test", "CONFIRMED", "test")
        )
        con.commit()
        con.close()

        # Inspeccionar función específica
        res = mcp_server.handle_open_code_window({
            "path": str(test_file),
            "symbol_or_line": "target_function",
            "context_lines": 35
        })
        self.assertEqual(res.get("status"), "ok")
        self.assertEqual(res.get("target_line"), 50)
        self.assertLessEqual(res.get("returned_lines"), 80)
        self.assertTrue(res.get("has_redactions"))
        self.assertIn("[REDACTED_SECRET]", res.get("snippet"))
        self.assertNotIn("abcdef1234567890", res.get("snippet"))

    def test_open_code_window_security_denials(self):
        """Verifica rechazo de path traversal y archivos sensibles (.env / secretos)."""
        # Configurar fake project entity para autorizar self.temp_dir
        con = sqlite3.connect(self.fake_brain_db)
        con.execute(
            "INSERT INTO project_entities VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("tree:test_sec", "test_sec", "git", str(self.temp_dir), "test_sec", "CONFIRMED", "test_sec")
        )
        con.commit()
        con.close()

        # 1. Archivo sensible (.env) dentro de la raíz autorizada
        env_file = Path(self.temp_dir) / ".env"
        env_file.write_text("SECRET=12345678901234567890", encoding="utf-8")
        res_env = mcp_server.handle_open_code_window({
            "path": str(env_file),
            "symbol_or_line": 1
        })
        self.assertEqual(res_env.get("status"), "error")
        self.assertIn("sensible", res_env.get("error", "").lower())

        # 2. Path fuera de raíces autorizadas
        res_traversal = mcp_server.handle_open_code_window({
            "path": "C:\\Windows\\System32\\drivers\\etc\\hosts",
            "symbol_or_line": 1
        })
        self.assertEqual(res_traversal.get("status"), "error")
        self.assertIn("seguridad", res_traversal.get("error", "").lower())

    def test_inspect_scratch_log(self):
        """Verifica que inspect_scratch_log devuelva la cola acotada y filtre líneas de error."""
        scratch_dir = Path(self.temp_dir) / "scratch"
        scratch_dir.mkdir(parents=True, exist_ok=True)
        log_file = scratch_dir / "build_test.log"

        lines = []
        for i in range(1, 100):
            if i == 20:
                lines.append(f"L{i}: ERROR: syntax error in compiler\n")
            elif i == 80:
                lines.append(f"L{i}: FATAL: out of bounds memory access\n")
            else:
                lines.append(f"L{i}: info status code {i}\n")
        log_file.write_text("".join(lines), encoding="utf-8")

        # Autorizar scratch_dir vía project_entities
        con = sqlite3.connect(self.fake_brain_db)
        con.execute(
            "INSERT INTO project_entities VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("tree:scratch", "scratch", "git", str(self.temp_dir), "scratch", "CONFIRMED", "scratch")
        )
        con.commit()
        con.close()

        res = mcp_server.handle_inspect_scratch_log({
            "log_path": str(log_file),
            "tail_lines": 5
        })
        self.assertEqual(res.get("status"), "ok")
        self.assertEqual(res.get("tail_lines_count"), 5)
        self.assertEqual(res.get("error_lines_count"), 2)
        self.assertTrue(any("syntax error" in e for e in res.get("errors", [])))
        self.assertTrue(any("out of bounds" in e for e in res.get("errors", [])))

    def test_visor_brujula_handoffs_endpoint(self):
        """Verifica la función del visor brujula_handoffs_history."""
        # Insertar handoff real y handoff de prueba
        con = sqlite3.connect(self.fake_brain_db)
        con.execute(
            """
            INSERT INTO brujula_handoffs
            (ticket, project, objetivo, punto, visto, causa, siguiente,
             quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
             commit_sha, agent_id, model, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "JZ-037", "JardinZen_Digital", "Obj real", "Punto real", "Visto real", "Causa real", "Sig real",
                10.0, 20.0, 0, 5.0, "c0ffee", "real-agent", "real-model", "2026-11-15T12:00:00Z"
            )
        )
        con.execute(
            """
            INSERT INTO brujula_handoffs
            (ticket, project, objetivo, punto, visto, causa, siguiente,
             quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
             commit_sha, agent_id, model, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "test-ticket", "JardinZen_Digital", "Obj test", "Punto test", "Visto test", "Causa test", "Sig test",
                10.0, 20.0, 0, 5.0, "deadbeef", "test-agent", "test-model", "2026-11-15T12:00:00Z"
            )
        )
        con.commit()
        con.close()

        res = visor.brujula_handoffs_history(limit=50)
        self.assertTrue(res.get("ok"))
        self.assertEqual(res.get("total_handoffs"), 1)
        self.assertEqual(res.get("excluded_test_fixtures"), 1)
        self.assertEqual(res.get("handoffs")[0]["ticket"], "JZ-037")


if __name__ == "__main__":
    unittest.main()
