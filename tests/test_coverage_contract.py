"""Pruebas unitarias de cobertura y contrato del segundo cerebro para JZ-026."""
import unittest
import os
import sqlite3
from contextlib import closing
import tempfile
import shutil
from pathlib import Path
from unittest.mock import patch

import brain
import inventario


class TestCoverageAndBrainContract(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.inv_db = self.tmp / "inventario.sqlite3"
        self.brain_db = self.tmp / "brain.sqlite3"

        # Crear fixture aislada de inventario.sqlite3
        with closing(sqlite3.connect(self.inv_db)) as conn, conn:
            conn.executescript("""
                CREATE TABLE items(
                    path TEXT PRIMARY KEY COLLATE NOCASE, root TEXT NOT NULL, parent TEXT,
                    name TEXT NOT NULL, kind TEXT NOT NULL, extension TEXT,
                    size INTEGER, created REAL, modified REAL, attributes INTEGER,
                    first_seen TEXT NOT NULL, last_seen TEXT NOT NULL);
            """)
            # Insertar 3 archivos en C:, 1 en E:, y 1 en I: (cloud out of scope)
            conn.execute("INSERT INTO items VALUES('C:\\test1.txt', 'C:\\', 'C:\\', 'test1.txt', 'file', '.txt', 100, 0, 0, 0, '2026-11-13', '2026-11-13')")
            conn.execute("INSERT INTO items VALUES('C:\\test2.py', 'C:\\', 'C:\\', 'test2.py', 'file', '.py', 200, 0, 0, 0, '2026-11-13', '2026-11-13')")
            conn.execute("INSERT INTO items VALUES('C:\\test3.bin', 'C:\\', 'C:\\', 'test3.bin', 'file', '.bin', 500, 0, 0, 0, '2026-11-13', '2026-11-13')")
            conn.execute("INSERT INTO items VALUES('E:\\test4.md', 'E:\\', 'E:\\', 'test4.md', 'file', '.md', 300, 0, 0, 0, '2026-11-13', '2026-11-13')")
            conn.execute("INSERT INTO items VALUES('I:\\drive.pdf', 'I:\\', 'I:\\', 'drive.pdf', 'file', '.pdf', 400, 0, 0, 0, '2026-11-13', '2026-11-13')")

        # Crear fixture aislada de brain.sqlite3
        with closing(sqlite3.connect(self.brain_db)) as conn, conn:
            conn.executescript("""
                CREATE TABLE jobs(id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                  finished_at TEXT, status TEXT NOT NULL, roots TEXT NOT NULL, cursor TEXT, total_items INTEGER NOT NULL,
                  scanned INTEGER NOT NULL DEFAULT 0, extracted INTEGER NOT NULL DEFAULT 0, embedded INTEGER NOT NULL DEFAULT 0,
                  skipped INTEGER NOT NULL DEFAULT 0, errors INTEGER NOT NULL DEFAULT 0, error TEXT,
                  phase TEXT NOT NULL DEFAULT 'scan', retries INTEGER NOT NULL DEFAULT 0,
                  superseded_by INTEGER, current_path TEXT);
                CREATE TABLE documents(id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE COLLATE NOCASE,
                  name TEXT NOT NULL, extension TEXT, size INTEGER, modified REAL, sha256 TEXT, parser TEXT,
                  state TEXT NOT NULL, raw_gzip BLOB, char_count INTEGER NOT NULL DEFAULT 0, project_path TEXT,
                  error TEXT, indexed_at TEXT NOT NULL);
                CREATE TABLE chunks(id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL, chunk_ix INTEGER NOT NULL,
                  body TEXT NOT NULL, model TEXT, embedding BLOB, state TEXT NOT NULL DEFAULT 'pending',
                  UNIQUE(doc_id,chunk_ix));
                CREATE TABLE edges(id INTEGER PRIMARY KEY, source TEXT NOT NULL, target TEXT NOT NULL,
                  relation TEXT NOT NULL, evidence TEXT NOT NULL, method TEXT NOT NULL, score REAL, state TEXT NOT NULL);
            """)
            conn.execute("INSERT INTO jobs VALUES(1, '2026-11-13', '2026-11-13', '2026-11-13', 'complete', '[\"C:\\\\\", \"D:\\\\\", \"E:\\\\\"]', 'E:\\test4.md', 4, 4, 3, 3, 1, 0, NULL, 'complete', 0, NULL, NULL)")
            conn.execute("INSERT INTO documents VALUES(1, 'C:\\test1.txt', 'test1.txt', '.txt', 100, 0, 'hash1', 'p1', 'EXTRACTED', NULL, 100, NULL, NULL, '2026-11-13')")
            conn.execute("INSERT INTO documents VALUES(2, 'C:\\test2.py', 'test2.py', '.py', 200, 0, 'hash2', 'p1', 'EXTRACTED', NULL, 200, NULL, NULL, '2026-11-13')")
            conn.execute("INSERT INTO documents VALUES(3, 'C:\\test3.bin', 'test3.bin', '.bin', 500, 0, 'hash3', 'p1', 'UNSUPPORTED_BINARY', NULL, 0, NULL, NULL, '2026-11-13')")
            conn.execute("INSERT INTO documents VALUES(4, 'E:\\test4.md', 'test4.md', '.md', 300, 0, 'hash4', 'p1', 'EXTRACTED', NULL, 300, NULL, NULL, '2026-11-13')")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_coverage_summary_isolated_fixture(self):
        with patch.object(inventario, "DB_FILE", self.inv_db), \
             patch.object(brain, "DB_FILE", self.brain_db):
            cov = brain.coverage_summary()
            self.assertEqual(cov["status"], "ok")
            self.assertEqual(cov["build"], brain.BUILD_ID)
            # Universo elegible en C + D + E debe ser 4
            self.assertEqual(cov["eligible_files"], 4)
            # Archivo en I: debe reportarse como cloud/fuera de alcance
            self.assertEqual(cov["cloud_out_of_scope_files"], 1)
            # C: tiene 3 archivos, E: tiene 1
            self.assertEqual(cov["roots"]["C:\\"]["files"], 3)
            self.assertEqual(cov["roots"]["E:\\"]["files"], 1)
            # Desglose en brain
            self.assertEqual(cov["brain_by_root"]["C:\\"]["EXTRACTED"], 2)
            self.assertEqual(cov["brain_by_root"]["C:\\"]["UNSUPPORTED_BINARY"], 1)
            self.assertEqual(cov["brain_by_root"]["E:\\"]["EXTRACTED"], 1)

    def test_build_id_and_contract(self):
        self.assertEqual(brain.BUILD_ID, "jz041-tensor-scheduler-v1")


if __name__ == "__main__":
    unittest.main()
