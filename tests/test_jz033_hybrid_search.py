"""
Pruebas unitarias de invariantes para el motor de búsqueda híbrida JZ-033.
Verifica:
1. Invariante de calibración: ningún resultado puramente vectorial (matched_by == ['semantic_vec'])
   puede superar confidence = 0.80, incluso si tiene boosts ontológicos o de formato.
2. Invariante de abstención: consultas sin soporte léxico ni simbólico y con distancia L2 insuficiente
   se abstienen limpiamente devolviendo 0 resultados y abstention=True.
3. Invariante de fusión RRF: fusión balanceada de candidatos simbólicos, léxicos y semánticos.
4. Caché LRU de embeddings: invocaciones repetidas de _query_embedding no generan llamadas redundantes.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch, MagicMock
import brain


class TestJZ033HybridSearch(unittest.TestCase):

    def test_pure_vector_confidence_cap(self):
        """Verifica que un resultado puramente vectorial nunca supere 0.80 de confianza."""
        mock_doc = {
            "chunk_id": 1,
            "distance": 0.35,
            "doc_id": 101,
            "path": r"C:\Users\alons\JardinZen\referencias\documento_critico.md",
            "name": "documento_critico.md",
            "body": "un extracto de texto sobre calibracion"
        }

        with patch.object(brain, "_query_embedding_if_admitted", return_value=[0.1] * 768):
            with patch.object(brain, "_db") as mock_db:
                mock_conn = MagicMock()
                mock_db.return_value = mock_conn

                def fake_execute(query, params=()):
                    cursor = MagicMock()
                    if "FROM documents WHERE name LIKE" in query:
                        cursor.fetchall.return_value = []
                    elif "vec_chunks_bit" in query and "SELECT rowid FROM" in query:
                        cursor.fetchall.return_value = [(1,)]
                    elif "FROM chunks c JOIN documents d" in query:
                        cursor.fetchall.return_value = [mock_doc]
                    elif "vec_chunks" in query:
                        # Simulamos retorno del query SQL unificado en search()
                        cursor.fetchall.return_value = [mock_doc]
                    else:
                        cursor.fetchall.return_value = []
                        cursor.fetchone.return_value = None
                    return cursor

                mock_conn.execute.side_effect = fake_execute

                res = brain.search("consulta puramente vectorial", limit=5, mode="semantic")
                
                self.assertGreater(len(res.get("results", [])), 0)
                hit = res["results"][0]
                self.assertEqual(hit["matched_by"], ["semantic_vec"])
                # Invariante JZ-033: confidence <= 0.80
                self.assertLessEqual(
                    hit["confidence"],
                    0.80,
                    f"Un resultado puramente vectorial excedió 0.80: {hit['confidence']}"
                )

    def test_local_embedding_is_not_dispatched_when_resource_guard_denies(self):
        manager = MagicMock()
        manager.admit_task.return_value = {"admitted": False, "reason": "ram_below_budget(1.4<2.6)"}
        with patch("resource_manager.get_manager", return_value=manager), \
             patch.object(brain, "_query_embedding") as embedding:
            with self.assertRaisesRegex(RuntimeError, "local_embedding_resource_guarded"):
                brain._query_embedding_if_admitted("isolated guard test")
        embedding.assert_not_called()
        manager.register_active_task.assert_not_called()

    def test_strict_abstention_negative_query(self):
        """Verifica que consultas inexistentes se abstengan limpiamente en modo híbrido."""
        negative_query = "xyz_palabra_inexistente_999_test_jz033"
        res = brain.search(negative_query, limit=5, mode="hybrid")
        self.assertEqual(res["total_hits"], 0)
        self.assertEqual(len(res["results"]), 0)
        self.assertTrue(res.get("abstention", False))
        self.assertIn("abstention_reason", res)

    def test_query_embedding_lru_cache(self):
        """Verifica que _query_embedding posea caché LRU y no duplique cómputo."""
        brain._query_embedding.cache_clear()
        info_before = brain._query_embedding.cache_info()
        self.assertEqual(info_before.hits, 0)

        emb1 = brain._query_embedding("test cache query jz033")
        emb2 = brain._query_embedding("test cache query jz033")

        info_after = brain._query_embedding.cache_info()
        self.assertEqual(info_after.hits, 1)
        self.assertEqual(emb1, emb2)

    def test_rrf_scoring_invariants(self):
        """Verifica que RRF combine fuentes y favorezca documentos con evidencia múltiple."""
        res = brain.search("DM556", limit=5, mode="hybrid")
        self.assertGreater(len(res["results"]), 0)
        top = res["results"][0]
        self.assertGreaterEqual(top["confidence"], 0.85)
        self.assertTrue(any("symbolic" in m or "lexical" in m for m in top["matched_by"]))


if __name__ == "__main__":
    unittest.main()
