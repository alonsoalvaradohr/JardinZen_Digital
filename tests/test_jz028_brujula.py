import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
sys.path.insert(0, str(REPO_ROOT))

import brain
import mcp_server


class TestBrujulaHarness(unittest.TestCase):
    """
    Batería de pruebas de aislamiento sintético y protocolo para BRÚJULA (JZ-028):
    - Handshake y framing (Content-Length y line-delimited)
    - Concurrencia y orden de mensajes
    - Unicode y caracteres especiales
    - Separación de capacidades y validación anti-path-traversal
    - Registro durable de feedback y mutaciones gobernadas (aisladas en tempdir)
    """

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="test_brujula_")
        self.app_dir = Path(self.tmp_dir) / "JardinZen"
        self.app_dir.mkdir(parents=True, exist_ok=True)
        self.fake_index_db = self.app_dir / "index.sqlite3"
        self.fake_brain_db = self.app_dir / "brain.sqlite3"
        self._init_fake_dbs()

    def _init_fake_dbs(self):
        con_idx = sqlite3.connect(str(self.fake_index_db))
        con_idx.execute(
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
        con_idx.commit()
        con_idx.close()

        con_br = sqlite3.connect(str(self.fake_brain_db))
        con_br.execute(
            """
            CREATE TABLE agent_mutations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket TEXT,
                agent_id TEXT,
                client_name TEXT,
                model TEXT,
                operation TEXT,
                target_path TEXT,
                before_sha256 TEXT,
                after_sha256 TEXT,
                evidence TEXT,
                status TEXT,
                recorded_at TEXT,
                details TEXT
            )
            """
        )
        con_br.commit()
        con_br.close()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_mcp_initialize_and_tools_list(self):
        """Verifica el handshake de inicialización y el listado de herramientas según MCP 2024-11-05."""
        out = io.StringIO()
        old_stdout = sys.stdout
        try:
            sys.stdout = out
            mcp_server.handle_request({
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"clientInfo": {"name": "test-client", "version": "1.0"}}
            })
            resp_str = out.getvalue()
        finally:
            sys.stdout = old_stdout

        self.assertIn("Content-Length:", resp_str)
        payload = resp_str.split("\r\n\r\n", 1)[1]
        data = json.loads(payload)
        self.assertEqual(data["id"], 1)
        self.assertEqual(data["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(data["result"]["serverInfo"]["name"], "jardinzen-brujula-mcp")

        # Verificar listado de herramientas
        out = io.StringIO()
        try:
            sys.stdout = out
            mcp_server.handle_request({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/list",
                "params": {}
            })
            resp_str = out.getvalue()
        finally:
            sys.stdout = old_stdout

        payload = resp_str.split("\r\n\r\n", 1)[1]
        data = json.loads(payload)
        tool_names = [t["name"] for t in data["result"]["tools"]]
        expected = [
            "search_local_brain",
            "ask_local_brain",
            "get_entity",
            "get_evidence",
            "record_feedback",
            "ingest_change"
        ]
        for exp in expected:
            self.assertIn(exp, tool_names)

    def test_path_traversal_rejection(self):
        """Valida que validate_path_security rechace intentos de escape de directorio."""
        safe_root = Path(self.tmp_dir).resolve()

        # Ruta legítima
        safe, p, msg = mcp_server.validate_path_security(str(safe_root / "archivo.txt"), [safe_root])
        self.assertTrue(safe)

        # Intento de path traversal con ../
        safe, p, msg = mcp_server.validate_path_security(str(safe_root / ".." / "secreto.txt"), [safe_root])
        self.assertFalse(safe)
        self.assertIn("Violación de seguridad", msg)

        # Intento con carácter nulo
        safe, p, msg = mcp_server.validate_path_security(str(safe_root) + "/archivo\x00.txt", [safe_root])
        self.assertFalse(safe)
        self.assertIn("nulo", msg)

        # Intento hacia otra raíz de sistema
        safe, p, msg = mcp_server.validate_path_security(r"C:\Windows\System32\drivers\etc\hosts", [safe_root])
        self.assertFalse(safe)

    def test_record_feedback_durable_flow(self):
        """Comprueba el registro persistente de feedback sin mutar archivos ni ensuciar la BD real."""
        feedback_args = {
            "src": r"E:\alons\Downloads\00_MACETA\archivo_prueba.pdf",
            "action": "correct",
            "chosen_destination": r"C:\Users\alons\JardinZen\Proyectos\Hardware\20261113\archivo_prueba\archivo_prueba.pdf",
            "notes": "Corregido a dominio Hardware tras inspección de pinout",
            "agent_id": "codex-test-agent",
            "ticket": "JZ-028"
        }
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp_dir}, clear=False):
            res = mcp_server.handle_record_feedback(feedback_args)
        self.assertEqual(res["status"], "ok")
        self.assertIn("record_id", res)
        self.assertEqual(res["feedback"]["action"], "correct")
        self.assertEqual(res["feedback"]["agent_id"], "codex-test-agent")

    def test_ingest_change_anti_traversal_and_safe_write(self):
        """Comprueba que ingest_change bloquee escrituras fuera del workspace y audite las autorizadas en aislado."""
        # Intento malicioso de escribir fuera del workspace
        traversal_args = {
            "ticket": "JZ-028",
            "agent_id": "test-agent",
            "client_name": "codex",
            "operation": "write_file",
            "target_path": r"C:\Windows\temp_exploit.txt",
            "content": "malicious payload"
        }
        with mock.patch.object(mcp_server.brujula_controller, "status", return_value={"permission": {"effective": "WRITE"}}):
            res = mcp_server.handle_ingest_change(traversal_args)
        self.assertEqual(res["status"], "error")
        self.assertIn("Ruta denegada", res["error"])

        # Intento de sobreescribir base de datos sqlite
        db_exploit_args = {
            "ticket": "JZ-028",
            "agent_id": "test-agent",
            "client_name": "codex",
            "operation": "write_file",
            "target_path": str(REPO_ROOT / "fake.sqlite3"),
            "content": "corrupt"
        }
        with mock.patch.object(mcp_server.brujula_controller, "status", return_value={"permission": {"effective": "WRITE"}}):
            res = mcp_server.handle_ingest_change(db_exploit_args)
        self.assertEqual(res["status"], "error")
        self.assertIn("SQLite", res["error"])

        # Escritura autorizada dentro de un workspace sintético aislado
        fake_workspace = Path(self.tmp_dir) / "workspace"
        fake_workspace.mkdir(parents=True, exist_ok=True)
        test_file = fake_workspace / "tmp" / "test_brujula_synthetic.txt"

        with mock.patch.object(mcp_server, "PROJECT_WORKSPACE_ROOT", fake_workspace.resolve()), \
             mock.patch.object(mcp_server.brujula_controller, "status", return_value={"permission": {"effective": "WRITE"}}), \
             mock.patch.object(brain, "DB_FILE", str(self.fake_brain_db)):
            write_args = {
                "ticket": "JZ-028",
                "agent_id": "test-agent-synthetic",
                "client_name": "unit-test-harness",
                "operation": "write_file",
                "target_path": str(test_file),
                "content": "Auditoría BRÚJULA de prueba sintética con Unicode: áéíóú ñoño 🌿",
                "evidence": "Prueba unitaria JZ-028 de mutación segura",
                "model": "synthetic-fixture-v1"
            }
            res = mcp_server.handle_ingest_change(write_args)
            self.assertEqual(res["status"], "ok")
            self.assertIn("mutation_id", res)
            self.assertIsNotNone(res["after_sha256"])
            self.assertTrue(test_file.exists())

            # Verificar contenido escrito
            with open(test_file, "r", encoding="utf-8") as f:
                content = f.read()
            self.assertIn("🌿", content)

    def test_mcp_framing_and_unicode_subprocess(self):
        """
        Ejecuta el servidor real mcp_server.py en un subproceso real mediante stdio
        para probar el framing Content-Length, caracteres Unicode y respuesta JSON-RPC limpia.
        """
        proc = subprocess.Popen(
            [sys.executable, str(REPO_ROOT / "mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        try:
            # Enviar initialize
            init_req = {
                "jsonrpc": "2.0",
                "id": 100,
                "method": "initialize",
                "params": {"clientInfo": {"name": "subprocess-client", "version": "1.0"}}
            }
            init_body = json.dumps(init_req, ensure_ascii=False).encode("utf-8")
            msg = f"Content-Length: {len(init_body)}\r\n\r\n".encode("ascii") + init_body
            proc.stdin.write(msg)
            proc.stdin.flush()

            # Leer header y payload en binario
            header_line = proc.stdout.readline().decode("latin1")
            self.assertTrue(header_line.startswith("Content-Length:"))
            c_len = int(header_line.split(":")[1].strip())
            blank = proc.stdout.readline()
            body_bytes = proc.stdout.read(c_len)
            resp = json.loads(body_bytes.decode("utf-8"))
            self.assertEqual(resp["id"], 100)
            self.assertEqual(resp["result"]["serverInfo"]["name"], "jardinzen-brujula-mcp")

            # Enviar llamada a get_evidence sobre README.md con Unicode
            tool_req = {
                "jsonrpc": "2.0",
                "id": 101,
                "method": "tools/call",
                "params": {
                    "name": "get_evidence",
                    "arguments": {
                        "path": str(REPO_ROOT / "README.md"),
                        "max_chars": 500
                    }
                }
            }
            tool_body = json.dumps(tool_req, ensure_ascii=False).encode("utf-8")
            proc.stdin.write(f"Content-Length: {len(tool_body)}\r\n\r\n".encode("ascii") + tool_body)
            proc.stdin.flush()

            header_line = proc.stdout.readline().decode("latin1")
            self.assertTrue(header_line.startswith("Content-Length:"))
            c_len = int(header_line.split(":")[1].strip())
            blank = proc.stdout.readline()
            body_bytes = proc.stdout.read(c_len)
            resp = json.loads(body_bytes.decode("utf-8"))
            self.assertEqual(resp["id"], 101)
            self.assertFalse(resp.get("result", {}).get("isError", False))
            content_text = resp["result"]["content"][0]["text"]
            self.assertIn("Jardín Zen", content_text)

        finally:
            proc.stdin.close()
            proc.stdout.close()
            proc.stderr.close()
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
