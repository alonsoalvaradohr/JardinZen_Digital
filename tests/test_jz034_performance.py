import os
import time
import sqlite3
from pathlib import Path
import unittest
from unittest.mock import patch

import brain
import inventario
import visor
import jardinero


class TestJZ034Performance(unittest.TestCase):
    """
    Pruebas de verificación de eficiencia, índices cubrientes, cachés e invariantes de JZ-034.
    """

    def test_brain_symbolic_and_coverage_indexes(self):
        """Verifica que brain.sqlite3 resuelva la búsqueda simbólica y agrupaciones con USING COVERING INDEX."""
        db = brain._db(readonly=True)
        try:
            # 1. Búsqueda simbólica
            cur = db.execute("EXPLAIN QUERY PLAN SELECT id, path, name FROM documents WHERE name LIKE '%test%' OR path LIKE '%test%' LIMIT 20")
            plans = [r[3] for r in cur.fetchall()]
            has_covering_sym = any("idx_documents_sym" in p and "COVERING INDEX" in p for p in plans)
            self.assertTrue(has_covering_sym, f"La consulta simbólica debe usar idx_documents_sym. Planes: {plans}")

            # 2. Coverage por estado y ruta
            cur = db.execute("EXPLAIN QUERY PLAN SELECT state, count(1) FROM documents WHERE path LIKE 'C:%' GROUP BY state")
            plans = [r[3] for r in cur.fetchall()]
            has_covering_cov = any("idx_documents_path_state" in p and "COVERING INDEX" in p for p in plans)
            self.assertTrue(has_covering_cov, f"La agrupación de cobertura debe usar idx_documents_path_state. Planes: {plans}")

            # 3. Formatos top en brain
            cur = db.execute("""
                EXPLAIN QUERY PLAN
                SELECT extension, count(1) as total,
                       sum(case when state='EXTRACTED' then 1 else 0 end) as ext
                FROM documents
                GROUP BY extension
                ORDER BY total DESC
                LIMIT 20
            """)
            plans = [r[3] for r in cur.fetchall()]
            has_covering_formats = any("idx_documents_cov" in p and "COVERING INDEX" in p for p in plans)
            self.assertTrue(has_covering_formats, f"Los formatos top deben usar idx_documents_cov. Planes: {plans}")
        finally:
            db.close()

    def test_inventario_items_root_kind_index(self):
        """Verifica que inventario resuelva los conteos de (root, kind) usando items_root_kind."""
        con = sqlite3.connect(f"file:{inventario.DB_FILE.as_posix()}?mode=ro", uri=True)
        try:
            cur = con.execute("EXPLAIN QUERY PLAN SELECT count(1) FROM items WHERE root=? AND kind=?", ("C:\\", "file"))
            plans = [r[3] for r in cur.fetchall()]
            has_covering_root_kind = any("items_root_kind" in p and "COVERING INDEX" in p for p in plans)
            self.assertTrue(has_covering_root_kind, f"El conteo de inventario debe usar items_root_kind. Planes: {plans}")
        finally:
            con.close()

    def test_skipped_in_pots_cache_invalidation(self):
        """Verifica que el caché de skipped_in_pots se invalide cuando cambie el mtime o tamaño."""
        rt = visor.read_json(visor.RUNTIME_FILE, {})
        pots = rt.get("pots", [])
        if not pots:
            self.skipTest("No hay macetas configuradas para verificar")

        # Primera llamada (puebla el caché)
        q1 = jardinero.get_review_queue(rt)
        self.assertIn("skipped_in_pots", q1)

        # Buscar un elemento en maceta para verificar su firma en caché
        first_pot = Path(pots[0])
        entries = [e for e in sorted(first_pot.iterdir()) if e.is_file() and not e.name.startswith(".")]
        if not entries:
            return

        target_file = entries[0]
        src_str = str(target_file)
        st = target_file.stat()
        old_sig = (src_str, st.st_mtime_ns, st.st_size)

        with jardinero._skipped_pots_lock:
            cached_entry = jardinero._skipped_pots_cache.get(src_str)
            self.assertIsNotNone(cached_entry, f"El archivo {src_str} debe estar en el caché")
            self.assertEqual(cached_entry[0], old_sig)

            # Simular cambio de mtime en caché para comprobar invalidación
            fake_sig = (src_str, st.st_mtime_ns + 9999, st.st_size)
            jardinero._skipped_pots_cache[src_str] = (fake_sig, cached_entry[1])

        # Llamar de nuevo: debe detectar que st.st_mtime_ns != fake_sig y recalcular
        q2 = jardinero.get_review_queue(rt)
        with jardinero._skipped_pots_lock:
            updated_entry = jardinero._skipped_pots_cache.get(src_str)
            self.assertEqual(updated_entry[0], old_sig, "El caché debe actualizarse a la firma física real de disco")

    def test_coverage_summary_cache_and_latency_budget(self):
        """Verifica que coverage_summary responda con el presupuesto de latencia (< 200ms en cached)."""
        # Primera llamada asegura el caché
        brain.coverage_summary()

        # Prueba en cached
        t0 = time.perf_counter()
        cov = brain.coverage_summary()
        t1 = time.perf_counter()
        lat_ms = (t1 - t0) * 1000
        self.assertEqual(cov.get("status"), "ok")
        self.assertLess(lat_ms, 200.0, f"coverage_summary cached debe responder en < 200ms, tardó {lat_ms:.2f}ms")

    def test_visor_overview_latency_budget(self):
        """Verifica que visor.overview() responda desacoplado en < 250ms."""
        # Ejecutar 1 llamada previa para calentar cachés del sistema operativo
        visor.overview()

        t0 = time.perf_counter()
        ov = visor.overview()
        t1 = time.perf_counter()
        lat_ms = (t1 - t0) * 1000
        self.assertTrue(ov.get("ok"))
        self.assertLess(lat_ms, 250.0, f"visor.overview() debe responder en < 250ms, tardó {lat_ms:.2f}ms")

    def test_review_queue_latency_budget(self):
        """Verifica que jardinero.get_review_queue() responda con caché en < 150ms."""
        rt = visor.read_json(visor.RUNTIME_FILE, {})
        # Primera llamada asegura el caché de macetas
        jardinero.get_review_queue(rt)

        t0 = time.perf_counter()
        q = jardinero.get_review_queue(rt)
        t1 = time.perf_counter()
        lat_ms = (t1 - t0) * 1000
        self.assertIn("items", q)
        self.assertLess(lat_ms, 150.0, f"get_review_queue() con caché debe responder en < 150ms, tardó {lat_ms:.2f}ms")


if __name__ == "__main__":
    unittest.main()
