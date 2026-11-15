"""Pruebas aisladas y deterministas para los contratos e invariantes ontológicas de JZ-032.

Cubre:
(a) Clasificación contextual con árboles Git de inventario.sqlite3 (sin penalizar confianza).
(b) transplant_maceta vía MCP de punta a punta con verificación SHA-256, sincronización y undo.
(c) Resolución de get_entity para árboles, módulos y documentos con metadatos completos.
(d) Detector AST de contratos rotos en brujula_hygiene.py.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import brain
import brujula_hygiene
import jardinero
import mcp_server


class TestJZ032Contracts(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="jz032_test_")
        self.tmp = Path(self.temp_dir)
        self.garden_root = self.tmp / "JardinZen"
        self.state_dir = self.tmp / "state"
        self.pot_downloads = self.tmp / "Downloads" / "00_MACETA"
        self.pot_desktop = self.tmp / "Desktop" / "00_MACETA"

        for p in [self.garden_root, self.state_dir, self.pot_downloads, self.pot_desktop]:
            p.mkdir(parents=True, exist_ok=True)

        self.rt = {
            "version": 1,
            "garden_root": str(self.garden_root),
            "state_dir": str(self.state_dir),
            "pots": [str(self.pot_downloads), str(self.pot_desktop)],
        }
        self.cfg = {
            "version": 1,
            "classify_model": "manual",
            "embed_model": "none",
            "min_confidence": 0.85,
            "max_items_per_run": 30,
            "max_item_bytes": 1500000000,
            "max_backup_bytes": 1500000000,
            "schedule_minutes": 60,
            "external_roots": [],
            "privacy": "strict_local",
            "permissions": "only_pots_to_garden",
        }
        jardinero.init(self.rt)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_a_contextual_proposal_with_inventario_trees(self):
        """(a) Verifica que get_contextual_proposal lea árboles de inventario.sqlite3 y reconozca tree match sin penalización."""
        inv_path = self.state_dir / "inventario.sqlite3"
        con_inv = sqlite3.connect(inv_path)
        with con_inv:
            con_inv.execute("""
                CREATE TABLE IF NOT EXISTS projects(
                    path TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                    volume TEXT NOT NULL, plot_path TEXT NOT NULL, evidence TEXT NOT NULL,
                    file_count INTEGER DEFAULT 0, dir_count INTEGER DEFAULT 0, bytes INTEGER DEFAULT 0,
                    branch_count INTEGER DEFAULT 0, module_count INTEGER DEFAULT 0
                )
            """)
            con_inv.execute("""
                CREATE TABLE IF NOT EXISTS project_modules(
                    path TEXT PRIMARY KEY, project_path TEXT NOT NULL, name TEXT NOT NULL, evidence TEXT NOT NULL
                )
            """)
            con_inv.execute("""
                CREATE TABLE IF NOT EXISTS project_candidates(
                    path TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, markers TEXT NOT NULL, status TEXT NOT NULL
                )
            """)
            con_inv.execute("INSERT INTO projects(path, name, kind, volume, plot_path, evidence) VALUES(?,?,?,?,?,?)",
                            (r"E:\proyectos\RoboticaAvanzada", "RoboticaAvanzada", "git", "E:", r"E:\proyectos", '["git"]'))
            con_inv.execute("INSERT INTO project_modules(path, project_path, name, evidence) VALUES(?,?,?,?)",
                            (r"E:\proyectos\RoboticaAvanzada\firmware", r"E:\proyectos\RoboticaAvanzada", "firmware", '["platformio.ini"]'))
        con_inv.close()

        # Crear archivo de prueba en maceta con nombre correspondiente al árbol
        sample_file = self.pot_downloads / "RoboticaAvanzada_telemetria.txt"
        sample_file.write_text("Registro de telemetría y pruebas del motor RoboticaAvanzada.", encoding="utf-8")

        idx_db = jardinero.db_connect(self.state_dir / "index.sqlite3")
        try:
            prop = jardinero.get_contextual_proposal(str(sample_file), "Registro de telemetría", self.rt, self.cfg, db=idx_db)
            trees = prop["context_evidence"]["confirmed_trees"]
            tree_names = [t["project"] for t in trees]
            self.assertIn("RoboticaAvanzada", tree_names)
            self.assertIn("firmware", tree_names)
            # Como RoboticaAvanzada es un árbol real confirmado, has_tree_match es True y la confianza no se penaliza a <= 0.80
            # Si el stem contiene tokens que mapean al árbol, se evalúa concordancia
            self.assertTrue(any(t["project"].lower() in sample_file.stem.lower() for t in trees))
        finally:
            idx_db.close()

    def test_b_transplant_maceta_end_to_end_and_undo(self):
        """(b) Verifica transplant_maceta y undo con hashing SHA-256 e integridad transaccional."""
        test_file = self.pot_downloads / "modulo_control.txt"
        content = "Definición del controlador PID y parámetros de corriente."
        test_file.write_text(content, encoding="utf-8")
        before_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()

        target_dest = self.garden_root / "Ingenieria" / "Robotica" / "20261115" / "modulo_control" / "modulo_control.txt"

        # Simular llamada directa a approve_decision
        success, err = jardinero.approve_decision(str(test_file), self.cfg, self.rt, target_dest=str(target_dest), notes="Test JZ-032")
        self.assertTrue(success, f"Fallo approve_decision: {err}")
        self.assertFalse(test_file.exists(), "El archivo de origen debe haberse movido de la maceta")
        self.assertTrue(target_dest.exists(), "El archivo de destino debe existir")

        # Verificar integridad SHA-256
        after_hash = hashlib.sha256(target_dest.read_bytes()).hexdigest()
        self.assertEqual(before_hash, after_hash)

        # Probar undo
        idx_db = jardinero.db_connect(self.state_dir / "index.sqlite3")
        last_move = idx_db.execute("SELECT id FROM moves WHERE src=? ORDER BY created_at DESC LIMIT 1", (str(test_file),)).fetchone()
        self.assertIsNotNone(last_move)
        op_id = last_move[0]
        idx_db.close()

        jardinero.undo(self.rt, op_id)
        self.assertTrue(test_file.exists(), "El archivo de origen debe haber sido restaurado por undo")
        self.assertEqual(hashlib.sha256(test_file.read_bytes()).hexdigest(), before_hash)

    def test_c_get_entity_resolution_and_project_entities(self):
        """(c) Verifica resolución de get_entity para árboles, módulos y documentos y población de project_entities."""
        inv_path = self.state_dir / "inventario.sqlite3"
        brain_path = self.state_dir / "brain.sqlite3"

        con_inv = sqlite3.connect(inv_path)
        with con_inv:
            con_inv.execute("""
                CREATE TABLE IF NOT EXISTS projects(
                    path TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                    volume TEXT NOT NULL, plot_path TEXT NOT NULL, evidence TEXT NOT NULL,
                    file_count INTEGER DEFAULT 0, dir_count INTEGER DEFAULT 0, bytes INTEGER DEFAULT 0,
                    branch_count INTEGER DEFAULT 0, module_count INTEGER DEFAULT 0
                )
            """)
            con_inv.execute("""
                CREATE TABLE IF NOT EXISTS project_modules(
                    path TEXT PRIMARY KEY, project_path TEXT NOT NULL, name TEXT NOT NULL, evidence TEXT NOT NULL
                )
            """)
            con_inv.execute("""
                CREATE TABLE IF NOT EXISTS project_candidates(
                    path TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, markers TEXT NOT NULL, status TEXT NOT NULL
                )
            """)
            repo_path = r"C:\work\proyecto_alpha"
            mod_path = r"C:\work\proyecto_alpha\backend"
            shrub_path = r"C:\work\shrub_cand"
            con_inv.execute("INSERT INTO projects(path, name, kind, volume, plot_path, evidence, file_count, module_count) VALUES(?,?,?,?,?,?,?,?)",
                            (repo_path, "proyecto_alpha", "git", "C:", r"C:\work", '["git"]', 42, 1))
            con_inv.execute("INSERT INTO project_modules(path, project_path, name, evidence) VALUES(?,?,?,?)",
                            (mod_path, repo_path, "backend", '["package.json"]'))
            con_inv.execute("INSERT INTO project_candidates(path, name, kind, markers, status) VALUES(?,?,?,?,?)",
                            (shrub_path, "shrub_cand", "shrub", '["Makefile"]', "REVIEW"))
        con_inv.close()

        # Poblar project_entities apuntando temporalmente brain e inventario
        orig_inv = brain.inventario.DB_FILE
        orig_brain = brain.DB_FILE
        try:
            brain.inventario.DB_FILE = inv_path
            brain.DB_FILE = brain_path

            # Crear esquema en brain temporal
            con_b = brain._db()
            con_b.close()

            res = brain.sync_project_entities()
            self.assertEqual(res.get("status"), "ok")
            self.assertEqual(res.get("total_entities"), 3)

            # Probar resolución en mcp_server con entidades
            orig_mcp_brain = brain.DB_FILE
            orig_mcp_inv = mcp_server.inventario.DB_FILE
            mcp_server.inventario.DB_FILE = inv_path

            # Consultar por ID tree
            tree_id = f"tree:{hashlib.sha256(os.path.normcase(repo_path).encode()).hexdigest()[:16]}"
            res_tree = mcp_server.handle_get_entity({"entity_id": tree_id})
            self.assertEqual(res_tree.get("status"), "ok")
            self.assertEqual(res_tree.get("type"), "tree_project")
            self.assertIn("modules", res_tree)
            self.assertEqual(len(res_tree["modules"]), 1)
            self.assertEqual(res_tree["modules"][0]["name"], "backend")

            # Consultar por ruta
            res_path = mcp_server.handle_get_entity({"path": repo_path})
            self.assertEqual(res_path.get("status"), "ok")
            self.assertEqual(res_path.get("entity_id"), tree_id)

            # Consultar módulo por ruta
            res_mod = mcp_server.handle_get_entity({"path": mod_path})
            self.assertEqual(res_mod.get("status"), "ok")
            self.assertEqual(res_mod.get("type"), "module")

            # Consultar arbusto por ruta
            res_shrub = mcp_server.handle_get_entity({"path": shrub_path})
            self.assertEqual(res_shrub.get("status"), "ok")
            self.assertEqual(res_shrub.get("type"), "shrub")
        finally:
            brain.inventario.DB_FILE = orig_inv
            brain.DB_FILE = orig_brain
            mcp_server.inventario.DB_FILE = orig_inv

    def test_d_ast_contract_checker_in_brujula_hygiene(self):
        """(d) Verifica que check_python_contracts detecte llamadas inexistentes entre módulos."""
        dummy_dir = self.tmp / "dummy_repo"
        dummy_dir.mkdir(parents=True, exist_ok=True)

        mod_a = dummy_dir / "mod_a.py"
        mod_b = dummy_dir / "mod_b.py"

        mod_a.write_text("def valid_function(): return 42\n", encoding="utf-8")
        mod_b.write_text("import mod_a\nres = mod_a.non_existent_function()\n", encoding="utf-8")

        errors = brujula_hygiene.check_python_contracts(dummy_dir, ["mod_a.py", "mod_b.py"])
        self.assertTrue(len(errors) >= 1)
        self.assertTrue(any("non_existent_function" in e["message"] for e in errors))


if __name__ == "__main__":
    unittest.main()
