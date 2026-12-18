import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import brain


class BrainRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.patches = [
            mock.patch.object(brain, "STATE_DIR", self.root),
            mock.patch.object(brain, "DB_FILE", self.root / "brain.sqlite3"),
            mock.patch.object(brain, "RAW_DIR", self.root / "vault"),
        ]
        for patcher in self.patches:
            patcher.start()
        brain._thread = None
        brain._active_job_id = None
        brain._pause.clear(); brain._stop.clear()
        brain._scan_done.clear(); brain._embed_done.clear(); brain._embed_failed.clear()
        db = brain._db()
        for job_id, status, scanned, cursor in (
            (1, "error", 1_825_292, r"C:\Users\x\Outlook\Cache\cursor"),
            (2, "stopped", 6_598, r"C:\Program Files\cursor"),
        ):
            db.execute("INSERT INTO jobs(id,started_at,updated_at,status,roots,cursor,total_items,scanned,phase,error) VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (job_id, "now", "now", status, json.dumps(["C:\\"]), cursor, 2_918_993, scanned, "scan",
                        "OperationalError: disk I/O error" if job_id == 1 else None))
        db.commit(); db.close()

    def tearDown(self):
        brain._thread = None
        brain._active_job_id = None
        brain._pause.clear(); brain._stop.clear()
        brain._scan_done.clear(); brain._embed_done.clear(); brain._embed_failed.clear()
        for patcher in reversed(self.patches):
            patcher.stop()
        self.temp.cleanup()

    def test_start_selects_highest_progress_error_without_creating_job(self):
        with mock.patch.object(brain, "_launch", return_value={"status": "running", "job_id": 1}) as launch:
            result = brain.start()
        self.assertEqual(result["job_id"], 1)
        launch.assert_called_once_with(1)
        db = sqlite3.connect(brain.DB_FILE)
        self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT cursor FROM jobs WHERE id=1").fetchone()[0], r"C:\Users\x\Outlook\Cache\cursor")
        db.close()

    def test_restart_recovers_most_advanced_running_job_and_quarantines_other(self):
        db = brain._db()
        db.execute("UPDATE jobs SET status='running' WHERE id=1")
        db.execute("UPDATE jobs SET status='running' WHERE id=2")
        db.commit(); db.close()
        launched = threading.Event(); seen = []

        def fake_worker(job_id):
            seen.append(job_id); launched.set()

        with mock.patch.object(brain, "_worker", side_effect=fake_worker):
            brain.resume_if_active()
            self.assertTrue(launched.wait(2))
            brain._thread.join(2)
        self.assertEqual(seen, [1])
        db = sqlite3.connect(brain.DB_FILE)
        self.assertEqual(db.execute("SELECT status FROM jobs WHERE id=2").fetchone()[0], "interrupted")
        self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 2)
        db.close()

    def test_commit_retries_transient_sqlite_io_error(self):
        db = mock.Mock()
        db.commit.side_effect = [sqlite3.OperationalError("disk I/O error"), None]
        with mock.patch.object(brain.time, "sleep"):
            brain._commit_retry(db)
        self.assertEqual(db.commit.call_count, 2)

    def test_binary_content_is_skipped_instead_of_counted_as_extraction_error(self):
        path = self.root / "opaque.txt"
        path.write_bytes(b"\x00\x01binary")
        db = brain._db()
        try:
            with mock.patch.object(brain, "_excluded", return_value=None):
                result = brain._process_file_once(db, (str(path), path.name, ".txt", path.stat().st_size, path.stat().st_mtime))
            self.assertEqual(result, "UNSUPPORTED_BINARY")
        finally:
            db.close()

    def test_desktop_ini_is_excluded_from_content_extraction(self):
        self.assertEqual(brain._excluded(r"C:\project\desktop.ini"), "EXCLUDED_GENERATED")

    def test_agent_session_corpus_is_excluded_from_content_extraction(self):
        for path in (
            r"C:\Users\x\Codex_Sesiones\rollout-001.jsonl",
            r"E:\project\agent_sessions\run.jsonl",
            r"E:\project\session_logs\run.jsonl",
        ):
            with self.subTest(path=path):
                self.assertEqual(brain._excluded(path), "EXCLUDED_GENERATED")

    def test_platformio_toolchain_is_skipped_as_a_generated_subtree(self):
        path = r"C:\project\.tooling\pio-core-c5\packages\framework\include\thing.h"
        self.assertEqual(brain._excluded(path), "EXCLUDED_GENERATED")
        self.assertEqual(brain._skip_root(path), r"C:\project\.tooling\pio-core-c5")

    def test_reconcile_idempotent_closure_when_complete(self):
        db = brain._db()
        db.execute("UPDATE jobs SET status='running', phase='embedding', scanned=2918993, total_items=2918993, embedded=10 WHERE id=1")
        # Insert test chunks
        db.execute("INSERT INTO chunks(id, doc_id, chunk_ix, body, model, embedding, state) VALUES(1, 1, 0, 't', 'm', X'00', 'embedded')")
        db.execute("INSERT INTO chunks(id, doc_id, chunk_ix, body, model, embedding, state) VALUES(2, 1, 1, 't', 'm', X'00', 'embedded')")
        db.commit(); db.close()

        res1 = brain.reconcile(1)
        self.assertEqual(res1["status"], "ok")
        self.assertEqual(res1["action"], "reconciled_complete")
        self.assertEqual(res1["embedded"], 2)

        db = sqlite3.connect(brain.DB_FILE)
        job1 = db.execute("SELECT status, phase, embedded, finished_at FROM jobs WHERE id=1").fetchone()
        self.assertEqual(job1[0], "complete")
        self.assertEqual(job1[1], "complete")
        self.assertEqual(job1[2], 2)
        self.assertIsNotNone(job1[3])
        events = db.execute("SELECT count(*) FROM job_events WHERE job_id=1 AND event='reconciled_complete'").fetchone()[0]
        self.assertEqual(events, 1)
        db.close()

        # Idempotent re-run
        res2 = brain.reconcile(1)
        self.assertEqual(res2["status"], "ok")
        self.assertEqual(res2["action"], "reconciled_complete")

    def test_reconcile_does_not_close_if_pending_embeddings(self):
        db = brain._db()
        db.execute("UPDATE jobs SET status='running', phase='embedding', scanned=2918993, total_items=2918993 WHERE id=1")
        db.execute("INSERT INTO chunks(id, doc_id, chunk_ix, body, model, embedding, state) VALUES(1, 1, 0, 't', 'm', NULL, 'pending')")
        db.commit(); db.close()

        res = brain.reconcile(1)
        self.assertEqual(res["status"], "noop")
        self.assertEqual(res["action"], "conditions_not_met")

        db = sqlite3.connect(brain.DB_FILE)
        job1 = db.execute("SELECT status FROM jobs WHERE id=1").fetchone()[0]
        self.assertEqual(job1, "running")
        db.close()


if __name__ == "__main__":
    unittest.main()
