import unittest
import json
import sqlite3
import tempfile
import shutil
from pathlib import Path

import brain
import jardinero


class TestSearchEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.rt = {
            "state_dir": str(self.tmp),
            "garden_dir": str(self.tmp / "garden"),
            "pots": [str(self.tmp / "pot")]
        }
        (self.tmp / "garden").mkdir(parents=True)
        (self.tmp / "pot").mkdir(parents=True)
        self.cfg = {
            "embed_model": "qwen3-embedding:0.6b",
            "classify_model": "qwen2.5:3b"
        }
        # Crear base index.sqlite3 mínima
        db = jardinero.db_connect(self.tmp / "index.sqlite3")
        db.close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_term_normalization_and_phrases(self):
        ep, terms = brain._normalize_terms('¿Qué es "JardinZen Digital" y cómo funciona el motor?')
        self.assertIn("JardinZen Digital", ep)
        self.assertIn("funciona", terms)
        self.assertIn("motor", terms)
        # Las stop words como "¿Qué", "es", "y", "cómo", "el" deben ser filtradas
        self.assertNotIn("que", [t.casefold() for t in terms])
        self.assertNotIn("es", [t.casefold() for t in terms])

    def test_empty_query_abstention(self):
        res = brain.search("")
        self.assertEqual(res["status"], "error")
        res2 = brain.search("   ")
        self.assertEqual(res2["status"], "error")

    def test_search_results_structure_and_explanation(self):
        res = brain.search("DM556", limit=3, mode="lexical")
        self.assertEqual(res["status"], "ok")
        self.assertIn("results", res)
        self.assertGreater(len(res["results"]), 0)
        first = res["results"][0]
        self.assertIn("doc_id", first)
        self.assertIn("path", first)
        self.assertIn("name", first)
        self.assertIn("score", first)
        self.assertIn("confidence", first)
        self.assertIn("explanation", first)
        self.assertIn("matched_by", first)

    def test_cli_search_json_output(self):
        # Probar subcomando search en jardinero
        out = jardinero.search(self.rt, self.cfg, "DM556", limit=2, mode="lexical", format="json")
        self.assertEqual(out["status"], "ok")
        self.assertIn("results", out)

    def test_fallback_search_on_index_sqlite(self):
        # Insertar documento en index.sqlite3 local
        db = jardinero.db_connect(self.tmp / "index.sqlite3")
        db.execute("INSERT INTO docs(id, src, dest, digest, domain, project, description, date_key, created_at) VALUES(1, 'orig.txt', 'C:\\Garden\\doc.txt', 'hash1', 'Test', 'Proj', 'desc', '20261113', '2026-11-13')")
        db.execute("INSERT INTO chunks(id, doc_id, chunk_ix, body) VALUES(1, 1, 0, 'Contenido de calibracion de robotica y motores')")
        db.execute("INSERT INTO fts_docs(rowid, body) VALUES(1, 'Contenido de calibracion de robotica y motores')")
        db.commit()
        db.close()

        # Probar búsqueda sobre index sin invocar brain
        res = jardinero.search(self.rt, self.cfg, "calibracion robotica", limit=5, mode="lexical", format="json")
        self.assertEqual(res["status"], "ok")
        self.assertGreater(len(res["results"]), 0)


if __name__ == "__main__":
    unittest.main()
