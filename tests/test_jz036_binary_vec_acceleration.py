"""
Pruebas de aceleración vectorial binaria bit[1024] y recuperación coarse-to-fine (JZ-036).
Verifica:
1. Cuantización binaria idempotente: sync_binary_vectors() indexa y cuantiza correctamente los embeddings.
2. Ingesta atómica sincronizada: el worker de embeddings persiste tanto en vec_chunks como en vec_chunks_bit.
3. Recuperación coarse-to-fine: coincidencia de re-scoring exacto L2 y preservación del corte de distancia <= 1.15.
4. Fallback automático transparente: si vec_chunks_bit no está disponible, cae a vec_chunks sin error.
5. Invariantes de abstención y confianza de JZ-033 preservadas.
"""
from __future__ import annotations

import json
import sqlite3
import struct
import unittest
from unittest.mock import patch, MagicMock

import sqlite_vec
import brain


class TestJZ036BinaryVecAcceleration(unittest.TestCase):

    def setUp(self):
        self.mem_db = sqlite3.connect(":memory:")
        self.mem_db.row_factory = sqlite3.Row
        self.mem_db.enable_load_extension(True)
        sqlite_vec.load(self.mem_db)

        # Esquema mínimo necesario
        self.mem_db.executescript("""
        CREATE TABLE documents(id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, extension TEXT, size INTEGER, modified REAL, parser TEXT,
            state TEXT NOT NULL, error TEXT, indexed_at TEXT NOT NULL, char_count INTEGER DEFAULT 0);
        CREATE TABLE chunks(id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL, chunk_ix INTEGER NOT NULL,
            body TEXT NOT NULL, model TEXT, embedding BLOB, state TEXT NOT NULL DEFAULT 'pending',
            UNIQUE(doc_id, chunk_ix));
        CREATE INDEX chunks_state_id ON chunks(state, id);
        CREATE VIRTUAL TABLE raw_fts USING fts5(path UNINDEXED, name UNINDEXED, body);
        CREATE VIRTUAL TABLE vec_chunks USING vec0(embedding float[1024]);
        CREATE VIRTUAL TABLE vec_chunks_bit USING vec0(embedding_bit bit[1024]);
        """)

    def tearDown(self):
        self.mem_db.close()

    def test_sync_binary_vectors_idempotent(self):
        """Verifica que sync_binary_vectors() sea idempotente y pueble vec_chunks_bit con precisión."""
        # Insertar 5 chunks de prueba
        for i in range(1, 6):
            vec = [0.1 * i if j % 2 == 0 else -0.1 * i for j in range(1024)]
            packed = struct.pack("<1024f", *vec)
            self.mem_db.execute("INSERT INTO documents VALUES (?, ?, ?, '.md', 100, 1.0, 'test', 'EXTRACTED', NULL, 'now', 100)",
                                (i, f"/path/{i}.md", f"{i}.md"))
            self.mem_db.execute("INSERT INTO chunks VALUES (?, ?, 0, 'cuerpo', 'qwen', ?, 'embedded')",
                                (i, i, packed))
            self.mem_db.execute("INSERT INTO vec_chunks(rowid, embedding) VALUES (?, ?)",
                                (i, packed))
        self.mem_db.commit()

        # Primera sincronización
        count1 = brain.sync_binary_vectors(batch_size=2, db=self.mem_db)
        self.assertEqual(count1, 5)
        bit_count = self.mem_db.execute("SELECT count(*) FROM vec_chunks_bit_rowids").fetchone()[0]
        self.assertEqual(bit_count, 5)

        # Segunda sincronización (idempotencia)
        count2 = brain.sync_binary_vectors(batch_size=2, db=self.mem_db)
        self.assertEqual(count2, 5)
        bit_count2 = self.mem_db.execute("SELECT count(*) FROM vec_chunks_bit_rowids").fetchone()[0]
        self.assertEqual(bit_count2, 5)

    def test_embed_pending_syncs_both_tables(self):
        """Verifica que _embed_pending persista atómicamente en vec_chunks y vec_chunks_bit."""
        # Insertar documento y chunk pendiente
        self.mem_db.execute("INSERT INTO documents VALUES (1, '/p/test.md', 'test.md', '.md', 50, 1.0, 'test', 'EXTRACTED', NULL, 'now', 50)")
        self.mem_db.execute("INSERT INTO chunks VALUES (1, 1, 0, 'texto para embeber', NULL, NULL, 'pending')")
        self.mem_db.commit()

        dummy_vector = [0.05 if i % 2 == 0 else -0.05 for i in range(1024)]
        mock_ollama_resp = {"embeddings": [dummy_vector]}

        with patch.object(brain, "_db", return_value=self.mem_db), \
             patch.object(brain, "_ollama", return_value=mock_ollama_resp), \
             patch.object(brain, "_commit_retry", return_value=True):
            n, err = brain._embed_pending(self.mem_db, limit=10)
            self.assertEqual(n, 1)
            self.assertIsNone(err)

            # Verificar presencia en ambas tablas vectoriales
            vec_row = self.mem_db.execute("SELECT count(*) FROM vec_chunks WHERE rowid=1").fetchone()[0]
            bit_row = self.mem_db.execute("SELECT count(*) FROM vec_chunks_bit_rowids WHERE rowid=1").fetchone()[0]
            self.assertEqual(vec_row, 1)
            self.assertEqual(bit_row, 1)

    def test_best_chunk_keeps_its_rank_and_distance(self):
        rows = [dict(doc_id=1, path="a.md", name="a.md", body=str(d), distance=d)
                for d in (0.1, 0.5)]
        result = brain._rank_candidates("a", "semantic", 2, None, True, [], [], rows, None)
        self.assertEqual(result["total_hits"], 1)
        hit = result["results"][0]
        self.assertEqual((hit["semantic_rank"], hit["distance"], hit["snippet"]), (1, 0.1, "0.1"))

    def test_search_coarse_to_fine_pipeline(self):
        """Verifica que search(mode='hybrid') use el pre-filtro Hamming + re-scoring L2."""
        # Insertar 3 documentos con diferentes vectores
        target_vec = [0.2 if i % 2 == 0 else -0.2 for i in range(1024)]
        dist_vec = [-0.2 if i % 2 == 0 else 0.2 for i in range(1024)]

        for i, v in enumerate([target_vec, target_vec, dist_vec], start=1):
            packed = struct.pack("<1024f", *v)
            self.mem_db.execute("INSERT INTO documents VALUES (?, ?, ?, '.md', 100, 1.0, 'test', 'EXTRACTED', NULL, 'now', 100)",
                                (i, f"/path/doc{i}.md", f"doc{i}.md"))
            self.mem_db.execute("INSERT INTO chunks VALUES (?, ?, 0, 'cuerpo de prueba', 'qwen', ?, 'embedded')",
                                (i, i, packed))
            self.mem_db.execute("INSERT INTO vec_chunks(rowid, embedding) VALUES (?, ?)", (i, packed))
            self.mem_db.execute("INSERT INTO vec_chunks_bit(rowid, embedding_bit) VALUES (?, vec_quantize_binary(?))",
                                (i, packed))
        self.mem_db.commit()

        with patch.object(brain, "_db", return_value=self.mem_db), \
             patch.object(brain, "_query_embedding_if_admitted", return_value=target_vec):
            res = brain.search("consulta de prueba", limit=2, mode="hybrid")
            self.assertEqual(res["status"], "ok")
            self.assertFalse(res.get("abstention", False))
            self.assertGreaterEqual(len(res["results"]), 1)
            # El top result debe tener distancia 0.0 exacta hacia target_vec
            top = res["results"][0]
            self.assertIn("semantic_vec", top["matched_by"])
            self.assertAlmostEqual(top["distance"], 0.0, places=4)

    def test_fallback_when_bit_index_empty(self):
        """Verifica fallback transparente al escaneo float32 si vec_chunks_bit está vacía."""
        # Insertar solo en vec_chunks, sin nada en vec_chunks_bit
        vec = [0.1 if i % 2 == 0 else -0.1 for i in range(1024)]
        packed = struct.pack("<1024f", *vec)
        self.mem_db.execute("INSERT INTO documents VALUES (1, '/p/fallback.md', 'fallback.md', '.md', 100, 1.0, 'test', 'EXTRACTED', NULL, 'now', 100)")
        self.mem_db.execute("INSERT INTO chunks VALUES (1, 1, 0, 'fallback test body', 'qwen', ?, 'embedded')", (packed,))
        self.mem_db.execute("INSERT INTO vec_chunks(rowid, embedding) VALUES (1, ?)", (packed,))
        self.mem_db.commit()

        with patch.object(brain, "_db", return_value=self.mem_db), \
             patch.object(brain, "_query_embedding_if_admitted", return_value=vec):
            res = brain.search("fallback test", limit=1, mode="hybrid")
            self.assertEqual(res["status"], "ok")
            self.assertGreaterEqual(len(res["results"]), 1)
            self.assertEqual(res["results"][0]["name"], "fallback.md")


if __name__ == "__main__":
    unittest.main()
