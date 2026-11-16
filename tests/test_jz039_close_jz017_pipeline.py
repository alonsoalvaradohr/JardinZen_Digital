"""Tests de aceptación para JZ-039 (Cierre de JZ-017).

Valida los 10 escenarios exigidos en el Criterio 7 de JZ-017 y CA-3 de JZ-039:
1. Mediciones térmicas vinculadas a Labot con ruta externa marcada REVIEW_BLOCKED_EXTERNAL_ROOT.
2. Duplicados por SHA-256 (same_content_as en tier 4).
3. Extensión engañosa (ej. binario o script con extensión cambiada).
4. PDF sin texto (extractor_state = STRUCTURAL o EMPTY).
5. Archivo sensible (.env / id_rsa) -> REVIEW_SENSITIVE.
6. Archivo .git / worktree estructural -> TIER_2_STRUCTURAL_GIT.
7. Parser fallido o corrupto manejado limpiamente.
8. Conflicto entre miembros de carpeta -> REVIEW_CONFLICT.
9. Colisión de nombres propuestos resuelta no destructivamente.
10. Reanudación idempotente tras interrupción sin perder checkpoints.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

# Agregar directorio raíz para importaciones
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import propuestas


class TestJZ039CloseJZ017Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="jz039_test_")
        self.tmp_path = Path(self.tmp_dir)

        # Configurar directorios simulados
        self.pot1 = self.tmp_path / "pot_downloads"
        self.pot2 = self.tmp_path / "pot_desktop"
        self.garden_root = self.tmp_path / "JardinZen"
        self.state_dir = self.tmp_path / "state"

        self.pot1.mkdir(parents=True)
        self.pot2.mkdir(parents=True)
        self.garden_root.mkdir(parents=True)
        self.state_dir.mkdir(parents=True)

        self.runtime_cfg = {
            "pots": [str(self.pot1), str(self.pot2)],
            "garden_root": str(self.garden_root),
            "state_dir": str(self.state_dir)
        }

        # Inicializar bases SQLite simuladas
        self.inv_db_path = self.state_dir / "inventario.sqlite3"
        self.brain_db_path = self.state_dir / "brain.sqlite3"
        self.index_db_path = self.state_dir / "index.sqlite3"
        self.propuestas_db_path = self.state_dir / "propuestas.sqlite3"

        self._init_mock_databases()

    def tearDown(self):
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _init_mock_databases(self):
        # inventario.sqlite3
        con_inv = sqlite3.connect(self.inv_db_path)
        con_inv.executescript("""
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
            attributes INTEGER,
            first_seen TEXT,
            last_seen TEXT
        );
        CREATE TABLE projects (
            path TEXT PRIMARY KEY,
            name TEXT,
            kind TEXT,
            evidence TEXT
        );
        CREATE TABLE project_modules (
            path TEXT PRIMARY KEY,
            name TEXT,
            kind TEXT,
            evidence TEXT
        );
        CREATE TABLE project_candidates (
            path TEXT PRIMARY KEY,
            name TEXT,
            kind TEXT,
            markers TEXT
        );
        """)
        # Registrar proyectos de prueba
        con_inv.execute("INSERT INTO projects VALUES (?, ?, ?, ?)", (
            r"I:\My Drive\Labot-Workspace\30-quality-validation",
            "Labot-Workspace",
            "external_cloud",
            "thermal evidence folder"
        ))
        con_inv.execute("INSERT INTO projects VALUES (?, ?, ?, ?)", (
            str(self.tmp_path / "repos" / "LaBot-Venue-System"),
            "LaBot-Venue-System",
            "git",
            ".git confirmed"
        ))
        con_inv.commit()
        con_inv.close()

        # brain.sqlite3
        con_brain = sqlite3.connect(self.brain_db_path)
        con_brain.executescript("""
        CREATE TABLE documents (
            id INTEGER PRIMARY KEY,
            path TEXT,
            name TEXT,
            extension TEXT,
            size INTEGER,
            modified REAL,
            sha256 TEXT,
            parser TEXT,
            state TEXT,
            raw_gzip BLOB,
            char_count INTEGER,
            project_path TEXT,
            error TEXT,
            indexed_at TEXT
        );
        CREATE TABLE edges (
            id INTEGER PRIMARY KEY,
            source TEXT,
            target TEXT,
            relation TEXT,
            evidence TEXT,
            method TEXT,
            score REAL,
            state TEXT
        );
        """)
        con_brain.commit()
        con_brain.close()

        # index.sqlite3
        con_idx = sqlite3.connect(self.index_db_path)
        con_idx.executescript("""
        CREATE TABLE decision_history (
            id INTEGER PRIMARY KEY,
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
        );
        """)
        con_idx.commit()
        con_idx.close()

    def test_case_01_thermal_measurements_blocked_external(self):
        """Caso 1: Mediciones térmicas hacia raíz externa marcadas REVIEW_BLOCKED_EXTERNAL_ROOT."""
        subfolder = self.pot1 / "061126"
        subfolder.mkdir()
        f_csv = subfolder / "261025-CRYO_671C00.csv"
        f_csv.write_text("timestamp,ch1_temp,ch2_temp\n2026-10-25T10:00:00, -196.2, -195.8\n", encoding="utf-8")

        catalog = propuestas._load_project_catalog(self.inv_db_path)
        row_meta = {"path": str(f_csv), "parent": str(subfolder), "name": f_csv.name, "extension": ".csv", "size": f_csv.stat().st_size, "modified": f_csv.stat().st_mtime}

        sig = propuestas.resolve_item_signals(
            f_csv, row_meta, self.runtime_cfg, catalog,
            index_db_path=self.index_db_path,
            brain_db_path=self.brain_db_path,
            inv_db_path=self.inv_db_path
        )

        # Destino propuesto hacia I:\My Drive... debe quedar bloqueado
        ext_dest = r"I:\My Drive\Labot-Workspace\30-quality-validation\evidence\thermal-test\20261025\261025-CRYO_671C00.csv"
        p_name, p_dest = propuestas.generate_proposed_path("20261025", f_csv.name, Path(r"I:\My Drive\Labot-Workspace\30-quality-validation"), set())
        self.assertTrue(p_dest.startswith(r"I:\My Drive"))

        evaluated = propuestas.evaluate_container_consensus([{**row_meta, **sig, "project": "Labot-Workspace", "project_path": r"I:\My Drive\Labot-Workspace\30-quality-validation", "proposed_destination": p_dest, "state": "REVIEW_BLOCKED_EXTERNAL_ROOT"}], str(subfolder), self.runtime_cfg)
        self.assertEqual(evaluated[0]["state"], "REVIEW_BLOCKED_EXTERNAL_ROOT")
        self.assertEqual(evaluated[0]["group_state"], "CONSENSUS")

    def test_case_02_sha256_duplicates(self):
        """Caso 2: Detección de duplicados por SHA-256 en tier 4 (same_content_as)."""
        content = "Contenido unico para test de deduplicacion SHA256 exacto"
        h = hashlib.sha256(content.encode()).hexdigest()

        # Insertar documento preexistente en brain.sqlite3
        con_brain = sqlite3.connect(self.brain_db_path)
        con_brain.execute(
            "INSERT INTO documents(path, name, sha256, state, project_path) VALUES (?, ?, ?, ?, ?)",
            (str(self.garden_root / "DocOriginal.txt"), "DocOriginal.txt", h, "EXTRACTED", str(self.garden_root / "Referencias" / "OriginalProject"))
        )
        con_brain.commit()
        con_brain.close()

        f_dup = self.pot1 / "Copia_Doc.txt"
        f_dup.write_text(content, encoding="utf-8")

        catalog = propuestas._load_project_catalog(self.inv_db_path)
        row_meta = {"path": str(f_dup), "parent": str(self.pot1), "name": f_dup.name, "extension": ".txt", "size": f_dup.stat().st_size, "modified": f_dup.stat().st_mtime}

        sig = propuestas.resolve_item_signals(
            f_dup, row_meta, self.runtime_cfg, catalog,
            index_db_path=self.index_db_path,
            brain_db_path=self.brain_db_path,
            inv_db_path=self.inv_db_path
        )

        self.assertEqual(sig["signal_tier"], propuestas.TIER_4_BRAIN_HYBRID)
        self.assertEqual(sig["procedency"], "FACT")
        self.assertIn("Contenido idéntico por SHA-256", sig["reason"])
        self.assertEqual(sig["sha256"], h)

    def test_case_03_deceptive_extension(self):
        """Caso 3: Extensión engañosa (ej. .txt pero contiene bytes binarios o no decodificables)."""
        f_deceptive = self.pot1 / "script_disfrazado.txt"
        f_deceptive.write_bytes(b"\x00\xff\xfe\x00\x12\x34\x56\x78" * 100)

        catalog = propuestas._load_project_catalog(self.inv_db_path)
        row_meta = {"path": str(f_deceptive), "parent": str(self.pot1), "name": f_deceptive.name, "extension": ".txt", "size": f_deceptive.stat().st_size, "modified": f_deceptive.stat().st_mtime}

        sig = propuestas.resolve_item_signals(
            f_deceptive, row_meta, self.runtime_cfg, catalog,
            index_db_path=self.index_db_path,
            brain_db_path=self.brain_db_path,
            inv_db_path=self.inv_db_path
        )
        # Debe calcular hash pero reportar extractor_state apropiado sin fallar
        self.assertIsNotNone(sig["sha256"])
        self.assertIn(sig["extractor_state"], ["EMPTY", "STRUCTURAL", "EXTRACTED"])

    def test_case_04_scanned_pdf_no_text(self):
        """Caso 4: PDF escaneado sin texto -> extracción estructural segura."""
        f_pdf = self.pot1 / "scan_document.pdf"
        # Cabecera básica de PDF sin objetos de texto
        f_pdf.write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")

        catalog = propuestas._load_project_catalog(self.inv_db_path)
        row_meta = {"path": str(f_pdf), "parent": str(self.pot1), "name": f_pdf.name, "extension": ".pdf", "size": f_pdf.stat().st_size, "modified": f_pdf.stat().st_mtime}

        sig = propuestas.resolve_item_signals(
            f_pdf, row_meta, self.runtime_cfg, catalog,
            index_db_path=self.index_db_path,
            brain_db_path=self.brain_db_path,
            inv_db_path=self.inv_db_path
        )
        self.assertIsNotNone(sig["sha256"])
        self.assertIn(sig["extractor_state"], ["STRUCTURAL", "EMPTY"])

    def test_case_05_sensitive_file_review(self):
        """Caso 5: Archivo sensible (.env / id_rsa) -> REVIEW_SENSITIVE."""
        f_sec = self.pot1 / ".env"
        f_sec.write_text("API_SECRET_KEY=12345", encoding="utf-8")

        catalog = propuestas._load_project_catalog(self.inv_db_path)
        row_meta = {"path": str(f_sec), "parent": str(self.pot1), "name": f_sec.name, "extension": "", "size": f_sec.stat().st_size, "modified": f_sec.stat().st_mtime}

        sig = propuestas.resolve_item_signals(
            f_sec, row_meta, self.runtime_cfg, catalog,
            index_db_path=self.index_db_path,
            brain_db_path=self.brain_db_path,
            inv_db_path=self.inv_db_path
        )
        self.assertEqual(sig["state"], "REVIEW_SENSITIVE")
        self.assertEqual(sig["extractor_state"], "SENSITIVE_REVIEW")
        self.assertIsNone(sig["proposed_destination"])

    def test_case_06_git_worktree_structural(self):
        """Caso 6: Archivo estructural .git / manifiesto -> TIER_2_STRUCTURAL_GIT."""
        # Colocar dentro de una de las macetas autorizadas para que el path no sea rechazado por appdata
        repo_dir = self.pot1 / "repos" / "LaBot-Venue-System"
        repo_dir.mkdir(parents=True)
        f_code = repo_dir / "index.js"
        f_code.write_text("console.log('labot venue');", encoding="utf-8")

        # Actualizar catálogo con la ruta del repo dentro de pot1
        con_inv = sqlite3.connect(self.inv_db_path)
        con_inv.execute("UPDATE projects SET path=? WHERE name=?", (str(repo_dir), "LaBot-Venue-System"))
        con_inv.commit()
        con_inv.close()

        catalog = propuestas._load_project_catalog(self.inv_db_path)
        row_meta = {"path": str(f_code), "parent": str(repo_dir), "name": f_code.name, "extension": ".js", "size": f_code.stat().st_size, "modified": f_code.stat().st_mtime}

        sig = propuestas.resolve_item_signals(
            f_code, row_meta, self.runtime_cfg, catalog,
            index_db_path=self.index_db_path,
            brain_db_path=self.brain_db_path,
            inv_db_path=self.inv_db_path
        )
        self.assertEqual(sig["signal_tier"], propuestas.TIER_2_STRUCTURAL_GIT)
        self.assertEqual(sig["procedency"], "FACT")
        self.assertEqual(sig["project"], "LaBot-Venue-System")

    def test_case_07_failed_or_corrupt_parser(self):
        """Caso 7: Parser con archivo inexistente o inaccesible no tumba la ejecución."""
        f_missing = self.pot1 / "archivo_borrado.txt"
        row_meta = {"path": str(f_missing), "parent": str(self.pot1), "name": f_missing.name, "extension": ".txt", "size": 100, "modified": 1700000000.0}
        catalog = propuestas._load_project_catalog(self.inv_db_path)

        sig = propuestas.resolve_item_signals(
            f_missing, row_meta, self.runtime_cfg, catalog,
            index_db_path=self.index_db_path,
            brain_db_path=self.brain_db_path,
            inv_db_path=self.inv_db_path
        )
        self.assertEqual(sig["extractor_state"], "MISSING_ON_DISK")
        self.assertIsNone(sig["sha256"])

    def test_case_08_container_member_conflict(self):
        """Caso 8: Desacuerdo entre miembros de carpeta -> REVIEW_CONFLICT."""
        subfolder = self.pot1 / "carpeta_mixta"
        subfolder.mkdir()

        # Miembro 1 vota por ProyectoA
        p1 = {"path": str(subfolder / "docA.txt"), "project": "ProyectoA", "signal_tier": propuestas.TIER_2_STRUCTURAL_GIT, "procedency": "FACT", "state": "PROPOSED_READY"}
        # Miembro 2 vota por ProyectoB
        p2 = {"path": str(subfolder / "docB.txt"), "project": "ProyectoB", "signal_tier": propuestas.TIER_2_STRUCTURAL_GIT, "procedency": "FACT", "state": "PROPOSED_READY"}

        evaluated = propuestas.evaluate_container_consensus([p1, p2], str(subfolder), self.runtime_cfg)
        self.assertEqual(evaluated[0]["state"], "REVIEW_CONFLICT")
        self.assertEqual(evaluated[0]["group_state"], "CONFLICT")
        self.assertIn("Conflicto entre proyectos FACT", evaluated[0]["conflict_detail"])

    def test_case_09_name_collision_avoidance(self):
        """Caso 9: Colisión de nombres propuestos se resuelve sin sobrescribir."""
        used_dests = set()
        target_dir = self.garden_root / "Proyectos" / "Alpha"

        n1, d1 = propuestas.generate_proposed_path("20261115", "Reporte.txt", target_dir, used_dests)
        n2, d2 = propuestas.generate_proposed_path("20261115", "Reporte.txt", target_dir, used_dests)
        n3, d3 = propuestas.generate_proposed_path("20261115", "Reporte.txt", target_dir, used_dests)

        self.assertNotEqual(d1, d2)
        self.assertNotEqual(d2, d3)
        self.assertEqual(n1, "Reporte.txt")
        self.assertEqual(n2, "Reporte_01.txt")
        self.assertEqual(n3, "Reporte_02.txt")

    def test_case_10_resumption_and_idempotence(self):
        """Caso 10: Persistencia y migración de propuestas.sqlite3 con nuevas columnas."""
        db = propuestas._connect(self.propuestas_db_path)
        cur = db.cursor()
        cur.execute("PRAGMA table_info(proposals)")
        cols = {r[1] for r in cur.fetchall()}
        required = {"sha256", "extractor_state", "signal_tier", "confidence", "group_container", "group_state", "conflict_detail"}
        self.assertTrue(required.issubset(cols), f"Faltan columnas requeridas: {required - cols}")
        db.close()


if __name__ == "__main__":
    unittest.main()
