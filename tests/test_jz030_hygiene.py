import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import brujula_hygiene

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent


class TestJZ030RepositoryHygiene(unittest.TestCase):
    """
    Pruebas deterministas del arnés de higiene y clasificación del repositorio (JZ-030):
    1. El repositorio real cumple 100 % las reglas de ontología, enlaces, sintaxis, duplicados y secretos.
    2. El validador detecta enlaces Markdown rotos, archivos sin clasificar, duplicados SHA-256,
       extensiones prohibidas (.sqlite3/.env) y patrones de secretos en un entorno sintético aislado.
    3. El validador es estrictamente de solo lectura: nunca borra ni modifica archivos.
    4. La sincronización incremental del índice del repositorio actualiza `items` y `projects` en aislado.
    """

    def setUp(self):
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="test_jz030_hygiene_"))

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_real_repository_passes_full_hygiene_audit(self):
        """El repositorio actual debe pasar la auditoría completa con 0 errores."""
        report = brujula_hygiene.run_hygiene_audit(REPO_ROOT, staged_only=False)
        self.assertEqual(
            report["status"],
            "ok",
            f"Se encontraron errores de higiene en el repositorio real: {report['errors']}",
        )
        metrics = report["metrics"]
        self.assertGreaterEqual(metrics["total_tracked_files"], 89)
        self.assertEqual(metrics["unclassified_count"], 0)
        self.assertEqual(metrics["forbidden_count"], 0)
        self.assertEqual(metrics["duplicate_groups_count"], 0)
        self.assertEqual(metrics["broken_links_count"], 0)
        self.assertEqual(metrics["markdown_governance_count"], 0)
        self.assertEqual(metrics["secrets_count"], 0)
        self.assertEqual(metrics["syntax_errors_count"], 0)

    def test_synthetic_violations_detected_without_mutating_files(self):
        """Comprueba que cada regla detecte infracciones sintéticas sin borrar ni alterar archivos."""
        # 1. Crear archivo legítimo y copia duplicada
        docs_dir = self.tmp_dir / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        doc_a = docs_dir / "GUIA_A.md"
        doc_b = docs_dir / "GUIA_B.md"
        same_content = "# Guía de prueba\n\nEnlace roto: [NoExiste](archivo_inexistente.md)\n"
        doc_a.write_text(same_content, encoding="utf-8")
        doc_b.write_text(same_content, encoding="utf-8")

        # 2. Crear archivo fuera de la ontología (sin_clasificar)
        mystery_file = self.tmp_dir / "archivo_suelto_desconocido.xyz"
        mystery_file.write_text("contenido incierto", encoding="utf-8")

        # 3. Crear archivo prohibido (.sqlite3)
        forbidden_db = self.tmp_dir / "estado_vivo.sqlite3"
        forbidden_db.write_bytes(b"SQLite format 3\x00")

        # 4. Crear archivo con clave secreta sintética (construida dinámicamente para no disparar escáneres estáticos)
        secret_doc = docs_dir / "CON_SECRETO.md"
        fake_token = "ghp_" + ("A1b2C3d4E5" * 3)
        secret_doc.write_text(f"Token filtrado: {fake_token}\n", encoding="utf-8")

        # 5. Crear documento rector con afirmación obsoleta y ticket con sección ## Cierre duplicada / pendiente
        state_doc = self.tmp_dir / "STATE.md"
        state_doc.write_text("# STATE\n- Fase 4: **PENDIENTE DE EVALUACIÓN**\n", encoding="utf-8")

        tickets_dir = self.tmp_dir / "tickets" / "active"
        tickets_dir.mkdir(parents=True, exist_ok=True)
        bad_ticket = tickets_dir / "JZ-999-prueba.md"
        bad_ticket.write_text(
            "# JZ-999\n\n## Cierre\n- OBJETIVO: ok\n\n## Cierre\n- OBJETIVO: pendiente\n",
            encoding="utf-8",
        )

        before_files = {p.relative_to(self.tmp_dir).as_posix(): p.read_bytes() for p in self.tmp_dir.rglob("*") if p.is_file()}

        report = brujula_hygiene.run_hygiene_audit(self.tmp_dir, staged_only=False)
        self.assertEqual(report["status"], "error")

        rules_triggered = {e["rule"] for e in report["errors"]}
        self.assertIn("unclassified_file", rules_triggered)
        self.assertIn("forbidden_extension", rules_triggered)
        self.assertIn("exact_duplicate_sha256", rules_triggered)
        self.assertIn("broken_markdown_link", rules_triggered)
        self.assertIn("secret_github_pat", rules_triggered)
        self.assertIn("stale_governance_claim", rules_triggered)
        self.assertIn("duplicate_ticket_cierre", rules_triggered)
        self.assertIn("stale_ticket_placeholder", rules_triggered)

        # Verificar que ningún archivo fue borrado ni modificado por el validador
        after_files = {p.relative_to(self.tmp_dir).as_posix(): p.read_bytes() for p in self.tmp_dir.rglob("*") if p.is_file()}
        self.assertEqual(before_files, after_files)

    def test_sync_repo_to_local_inventory_isolated(self):
        """Verifica que sync_repo_to_local_inventory actualice items y projects en una BD aislada."""
        fake_appdata = self.tmp_dir / "AppData"
        jz_dir = fake_appdata / "JardinZen"
        jz_dir.mkdir(parents=True, exist_ok=True)
        inv_db = jz_dir / "inventario.sqlite3"

        con = sqlite3.connect(str(inv_db))
        con.executescript(
            """
            CREATE TABLE items (
                path TEXT PRIMARY KEY,
                root TEXT,
                parent TEXT,
                name TEXT,
                kind TEXT,
                extension TEXT,
                size INTEGER,
                created REAL,
                modified REAL,
                attributes TEXT,
                first_seen REAL,
                last_seen REAL
            );
            CREATE TABLE projects (
                path TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                volume TEXT NOT NULL,
                plot_path TEXT,
                evidence TEXT,
                file_count INTEGER DEFAULT 0,
                dir_count INTEGER DEFAULT 0,
                bytes INTEGER DEFAULT 0,
                branch_count INTEGER DEFAULT 0,
                module_count INTEGER DEFAULT 0
            );
            """
        )
        con.commit()
        con.close()

        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(fake_appdata)}, clear=False):
            res = brujula_hygiene.sync_repo_to_local_inventory(REPO_ROOT)

        self.assertEqual(res["status"], "ok")
        self.assertGreaterEqual(res["upserted_files"], 89)

        con = sqlite3.connect(str(inv_db))
        cur = con.cursor()
        proj = cur.execute("SELECT name, kind, volume, file_count FROM projects WHERE path = ?", (str(REPO_ROOT.resolve()),)).fetchone()
        self.assertIsNotNone(proj)
        self.assertEqual(proj[0], "JardinZen_Digital")
        self.assertEqual(proj[1], "git")
        self.assertEqual(proj[2], "E:")
        self.assertGreaterEqual(proj[3], 89)
        dir_row = cur.execute("SELECT kind FROM items WHERE path = ?", (str(REPO_ROOT.resolve()),)).fetchone()
        self.assertIsNotNone(dir_row)
        self.assertEqual(dir_row[0], "directory")
        con.close()


if __name__ == "__main__":
    unittest.main()
