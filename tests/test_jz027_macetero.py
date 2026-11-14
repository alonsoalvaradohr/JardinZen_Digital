"""Pruebas unitarias y de integración para JZ-027 — Macetero contextual y aprendizaje gobernado."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

import jardinero as g


class TestJZ027MaceteroContextual(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.garden = self.tmp / 'garden'
        self.state = self.tmp / 'state'
        self.pot_dl = self.tmp / 'Downloads' / '00_MACETA'
        self.pot_dt = self.tmp / 'Desktop' / '00_MACETA'
        self.rt = {
            'garden_root': str(self.garden),
            'state_dir': str(self.state),
            'pots': [str(self.pot_dl), str(self.pot_dt)]
        }
        self.cfg = {
            'classify_model': 'qwen2.5:3b',
            'embed_model': 'none',
            'min_confidence': 0.85,
            'max_items_per_run': 10,
            'max_item_bytes': 500000,
            'max_backup_bytes': 5000000
        }
        g.init(self.rt)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_schema_migration_columns_exist(self):
        """Verifica que las columnas de propuesta contextual y feedback existen en SQLite."""
        db = g.db_connect(self.state / 'index.sqlite3')
        dec_cols = [c[1] for c in db.execute('PRAGMA table_info(decisions)').fetchall()]
        dh_cols = [c[1] for c in db.execute('PRAGMA table_info(decision_history)').fetchall()]
        db.close()

        self.assertIn('proposed_name', dec_cols)
        self.assertIn('feedback_data', dec_cols)
        self.assertIn('context_evidence', dec_cols)
        self.assertIn('feedback_payload', dh_cols)
        self.assertIn('chosen_destination', dh_cols)

    def test_contextual_proposal_canonical_path_under_garden(self):
        """Verifica que get_contextual_proposal genere rutas canónicas estrictamente bajo garden_root."""
        sample_file = self.pot_dl / 'reporte_motor_dm556.txt'
        sample_file.write_text('Manual técnico y calibración de motor paso a paso DM556 para robótica.', encoding='utf-8')

        proposal = g.get_contextual_proposal(sample_file, sample_file.read_text(encoding='utf-8'), self.rt, self.cfg)

        self.assertIn('domain', proposal)
        self.assertIn('project', proposal)
        self.assertIn('proposed_name', proposal)
        self.assertIn('canonical_destination', proposal)
        self.assertIn('context_evidence', proposal)

        dest_path = Path(proposal['canonical_destination'])
        # Debe ser hijo estricto de garden_root
        self.assertTrue(g.child_of(dest_path, self.garden))
        # Formato canónico: garden_root / domain / project / date_key / original_stem / proposed_name
        rel = dest_path.relative_to(self.garden)
        self.assertGreaterEqual(len(rel.parts), 4)

    def test_low_confidence_retained_in_pot(self):
        """Un elemento con confianza < 0.85 debe retenerse en maceta y registrarse en REVIEW."""
        ambiguous_file = self.pot_dl / 'archivo_ambiguo_sin_contexto.txt'
        ambiguous_file.write_text('nota breve x123 sin datos claros', encoding='utf-8')
        # Ajustar mtime al pasado para superar el periodo de gracia de estabilidad (stable)
        past_time = os.path.getmtime(ambiguous_file) - 60
        os.utime(ambiguous_file, (past_time, past_time))

        # Forzar min_confidence alto para garantizar que se retenga
        cfg_strict = {**self.cfg, 'min_confidence': 0.99}
        code = g.run(self.rt, cfg_strict, max_items=5)
        self.assertEqual(code, 0)

        # El archivo original debe seguir en la maceta (NO trasplantado)
        self.assertTrue(ambiguous_file.exists())

        # Debe estar registrado en decisions con status REVIEW y propuesta visible
        db = g.db_connect(self.state / 'index.sqlite3')
        row = db.execute('SELECT status, category, proposed_destination, confidence FROM decisions WHERE src=?',
                         (str(ambiguous_file),)).fetchone()
        db.close()

        self.assertIsNotNone(row)
        self.assertEqual(row[0], 'REVIEW')
        self.assertEqual(row[1], 'low_confidence_or_invalid')
        self.assertIsNotNone(row[2])
        self.assertTrue(g.child_of(row[2], self.garden))

    def test_atomic_approval_and_undo_restores_origin(self):
        """Aprobar trasplante genera backup, hashes SHA-256 consistentes y undo restaura origen íntegro."""
        doc_file = self.pot_dt / 'especificacion_valida.txt'
        content = 'Especificacion tecnica formal de hardware y firmware para telemetria.'
        doc_file.write_text(content, encoding='utf-8')
        orig_hash = g.sha256(doc_file)

        # Simular registro previo en decisions
        db = g.db_connect(self.state / 'index.sqlite3')
        db.execute('''INSERT INTO decisions(src, status, reason, seen_at, human_reason, category,
                      proposed_domain, proposed_project) VALUES(?,?,?,?,?,?,?,?)''',
                   (str(doc_file), 'REVIEW', '123:456', g.timestamp(), 'Pendiente', 'low_confidence',
                    'Ingenieria', 'Telemetria'))
        db.commit()
        db.close()

        # Aprobar
        fb = {'source': 'test_runner', 'notes': 'Aprobado para integracion'}
        res = g.update_decision_action(self.rt, str(doc_file), 'approve', domain='Ingenieria',
                                       project='Telemetria', notes='Aprobado en test', feedback_payload=fb)
        self.assertEqual(res['status'], 'ok')
        dest_path = Path(res['dest'])

        # Origen no debe existir en maceta, destino sí y debe conservar hash exacto
        self.assertFalse(doc_file.exists())
        self.assertTrue(dest_path.exists())
        self.assertEqual(g.sha256(dest_path), orig_hash)

        # Comprobar que en decision_history se guardó feedback_payload y chosen_destination
        db = g.db_connect(self.state / 'index.sqlite3')
        dh_row = db.execute('SELECT action, feedback_payload, chosen_destination FROM decision_history WHERE src=? ORDER BY id DESC LIMIT 1',
                            (str(doc_file),)).fetchone()
        move_row = db.execute('SELECT id, backup FROM moves WHERE src=? ORDER BY created_at DESC LIMIT 1', (str(doc_file),)).fetchone()
        db.close()

        self.assertEqual(dh_row[0], 'approve')
        self.assertIn('test_runner', dh_row[1])
        self.assertEqual(dh_row[2], str(dest_path))

        # Probar UNDO
        op_id = move_row[0]
        backup_path = Path(move_row[1])
        self.assertTrue(backup_path.exists())
        self.assertEqual(g.sha256(backup_path), orig_hash)

        g.undo(self.rt, op_id)

        # Tras undo: el origen se restaura íntegro con su hash exacto
        self.assertTrue(doc_file.exists())
        self.assertEqual(g.sha256(doc_file), orig_hash)
        # Y el destino se conserva deliberadamente sin borrado destructivo
        self.assertTrue(dest_path.exists())

    def test_durable_human_feedback_influences_future_proposals(self):
        """Verifica que el feedback guardado en decision_history sea consultado en propuestas futuras."""
        # 1. Registrar una corrección humana previa en el historial
        db = g.db_connect(self.state / 'index.sqlite3')
        with db:
            db.execute('''INSERT INTO decision_history(src, previous_status, new_status, action, reason,
                          destination, notes, recorded_at, feedback_payload, chosen_destination)
                          VALUES(?,?,?,?,?,?,?,?,?,?)''',
                       (str(self.pot_dl / 'cryo_telemetry_sample.csv'), 'REVIEW', 'REVIEW', 'correct',
                        'Destino corregido: Ingenieria/CryoNode',
                        str(self.garden / 'Ingenieria' / 'CryoNode' / '20261113' / 'cryo_sample' / 'cryo_sample.csv'),
                        'Proyecto prioritario de criogenia', g.timestamp(),
                        json.dumps({'chosen_domain': 'Ingenieria', 'chosen_project': 'CryoNode'}),
                        str(self.garden / 'Ingenieria' / 'CryoNode' / '20261113' / 'cryo_sample' / 'cryo_sample.csv')))
        db.close()

        # 2. Consultar propuesta contextual para un archivo con token similar 'cryo'
        test_file = self.pot_dl / 'cryo_sensor_log.txt'
        test_file.write_text('registro de temperatura criogenica sensor A', encoding='utf-8')

        prop = g.get_contextual_proposal(test_file, test_file.read_text(encoding='utf-8'), self.rt, self.cfg)

        # Debe haber detectado el feedback previo en context_evidence
        ev = prop.get('context_evidence', {})
        matched_fb = ev.get('human_feedback_matched', [])
        self.assertGreater(len(matched_fb), 0)
        self.assertEqual(matched_fb[0]['action'], 'correct')


if __name__ == '__main__':
    unittest.main()
