"""Pruebas unitarias de revisión y gobernanza del macetero (JZ-023)."""
import importlib.util
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / 'jardinero.py'
spec = importlib.util.spec_from_file_location('jardinero', MODULE)
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)


class MaceteroGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = Path(self.folder.name)
        self.pots = [self.base / 'Downloads' / '00_MACETA', self.base / 'Desktop' / '00_MACETA']
        self.root = self.base / 'garden'
        self.state = self.base / 'state'
        self.rt = {'garden_root': str(self.root), 'state_dir': str(self.state), 'pots': [str(p) for p in self.pots]}
        self.cfg = {'classify_model': 'test-model', 'embed_model': 'test-embed', 'min_confidence': 0.85,
                    'max_items_per_run': 30, 'max_backup_bytes': 500000, 'max_item_bytes': 500000}
        g.init(self.rt)

    def tearDown(self):
        self.folder.cleanup()

    def write_item(self, pot_ix, name, content='Contenido de prueba'):
        path = self.pots[pot_ix] / name
        path.write_text(content, encoding='utf-8')
        os.utime(path, (time.time() - 120, time.time() - 120))
        return path

    def test_review_queue_reconciliation_and_categories(self):
        # 1. Archivo sin texto extraíble
        bin_file = self.pots[0] / 'sample.3mf'
        bin_file.write_bytes(b'PK\x03\x04test_3mf_binary')
        os.utime(bin_file, (time.time() - 120, time.time() - 120))

        # 2. Archivo normal con baja confianza
        txt_file = self.write_item(0, 'dudoso.txt', 'Texto ambiguo')

        db = g.db_connect(self.state / 'index.sqlite3')
        db.execute('''REPLACE INTO decisions(src, status, reason, seen_at, human_reason, category)
                      VALUES (?,?,?,?,?,?)''',
                   (str(bin_file), 'REVIEW', '123:456', g.timestamp(), 'Sin texto extraíble', 'no_extractable'))
        db.execute('''REPLACE INTO decisions(src, status, reason, seen_at, human_reason, category, confidence)
                      VALUES (?,?,?,?,?,?,?)''',
                   (str(txt_file), 'REVIEW', '789:012', g.timestamp(), 'Confianza insuficiente (0.40)', 'low_confidence', 0.40))
        db.commit()
        db.close()

        queue = g.get_review_queue(self.rt, self.cfg)
        self.assertEqual(queue['total_in_review'], 2)
        cats = queue['counts_by_category']
        self.assertEqual(cats.get('no_extractable'), 1)
        self.assertEqual(cats.get('low_confidence'), 1)

    def test_governance_keep_and_dismiss(self):
        item = self.write_item(0, 'evaluar.txt', 'Documento en evaluacion')
        db = g.db_connect(self.state / 'index.sqlite3')
        db.execute('REPLACE INTO decisions(src, status, reason, seen_at) VALUES (?,?,?,?)',
                   (str(item), 'REVIEW', '10:20', g.timestamp()))
        db.commit()
        db.close()

        # Acción KEEP
        res_keep = g.update_decision_action(self.rt, str(item), 'keep', notes='Mantener para revision en diciembre')
        self.assertEqual(res_keep['status'], 'ok')
        db = g.db_connect(self.state / 'index.sqlite3')
        row = db.execute('SELECT status, user_action, action_notes FROM decisions WHERE src=?', (str(item),)).fetchone()
        self.assertEqual(row[0], 'REVIEW')
        self.assertEqual(row[1], 'keep')
        self.assertEqual(row[2], 'Mantener para revision en diciembre')

        hist = db.execute('SELECT action, notes FROM decision_history WHERE src=?', (str(item),)).fetchone()
        self.assertEqual(hist[0], 'keep')
        db.close()

        # Acción DISMISS
        res_dismiss = g.update_decision_action(self.rt, str(item), 'dismiss', notes='Descartado, pertenece a otro equipo')
        self.assertEqual(res_dismiss['status'], 'ok')
        db = g.db_connect(self.state / 'index.sqlite3')
        row = db.execute('SELECT status, user_action FROM decisions WHERE src=?', (str(item),)).fetchone()
        self.assertEqual(row[0], 'DISMISSED')
        self.assertEqual(row[1], 'dismiss')
        db.close()

    def test_governance_correct_and_retry(self):
        item = self.write_item(0, 'proyecto_xyz.txt', 'Informacion de proyecto XYZ')
        db = g.db_connect(self.state / 'index.sqlite3')
        db.execute('REPLACE INTO decisions(src, status, reason, seen_at) VALUES (?,?,?,?)',
                   (str(item), 'REVIEW', '10:20', g.timestamp()))
        db.commit()
        db.close()

        # Acción CORRECT
        res_corr = g.update_decision_action(self.rt, str(item), 'correct', domain='Ingenieria', project='ProyectoXYZ',
                                           notes='Destino corregido manualmente')
        self.assertEqual(res_corr['status'], 'ok')
        db = g.db_connect(self.state / 'index.sqlite3')
        row = db.execute('SELECT proposed_domain, proposed_project, user_action FROM decisions WHERE src=?', (str(item),)).fetchone()
        self.assertEqual(row[0], 'Ingenieria')
        self.assertEqual(row[1], 'ProyectoXYZ')
        self.assertEqual(row[2], 'correct')
        db.close()

        # Acción RETRY (limpia la decision para forzar reclasificación)
        res_retry = g.update_decision_action(self.rt, str(item), 'retry', notes='Reclasificar con ontología ampliada')
        self.assertEqual(res_retry['status'], 'ok')
        db = g.db_connect(self.state / 'index.sqlite3')
        row = db.execute('SELECT * FROM decisions WHERE src=?', (str(item),)).fetchone()
        self.assertIsNone(row)
        hist = db.execute('SELECT action, new_status FROM decision_history WHERE src=? ORDER BY id DESC LIMIT 1', (str(item),)).fetchone()
        self.assertEqual(hist[0], 'retry')
        self.assertEqual(hist[1], 'PENDING_RETRY')
        db.close()

    def test_governance_approve_physical_move_digest_and_rollback(self):
        content = 'Reporte oficial de telemetría y calibración'
        item = self.write_item(0, 'telemetria_calibrada.txt', content)
        digest = g.sha256(item)

        db = g.db_connect(self.state / 'index.sqlite3')
        db.execute('REPLACE INTO decisions(src, status, reason, seen_at) VALUES (?,?,?,?)',
                   (str(item), 'REVIEW', '10:20', g.timestamp()))
        db.commit()
        db.close()

        # Aprobar y mover físicamente
        res = g.update_decision_action(self.rt, str(item), 'approve', domain='Ingenieria', project='Telemetria',
                                       notes='Aprobación física verificada')
        self.assertEqual(res['status'], 'ok')
        self.assertEqual(res['move_status'], 'COMPLETE')
        dest = Path(res['dest'])

        # Origen no debe existir en maceta, destino debe existir con el mismo SHA256
        self.assertFalse(item.exists())
        self.assertTrue(dest.exists())
        self.assertEqual(g.sha256(dest), digest)

        # Base de datos debe reflejar estado en moves y decisions
        db = g.db_connect(self.state / 'index.sqlite3')
        dec_row = db.execute('SELECT status, user_action FROM decisions WHERE src=?', (str(item),)).fetchone()
        self.assertEqual(dec_row[0], 'RESOLVED_MOVED')
        self.assertEqual(dec_row[1], 'approve')

        move_row = db.execute('SELECT id, status, digest, backup FROM moves WHERE src=?', (str(item),)).fetchone()
        self.assertIsNotNone(move_row)
        op_id, move_st, got_sha, backup_p = move_row
        self.assertEqual(move_st, 'COMPLETE')
        self.assertEqual(got_sha, digest)
        self.assertTrue(Path(backup_p).exists())
        self.assertEqual(g.sha256(Path(backup_p)), digest)
        db.close()

        # Demostrar Rollback verificable (undo)
        g.undo(self.rt, op_id)
        self.assertTrue(item.exists())
        self.assertEqual(g.sha256(item), digest)
        self.assertTrue(dest.exists())  # El destino se conserva por seguridad sin borrado automático


if __name__ == '__main__':
    unittest.main()
