#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
Pruebas de Preproducción BRÚJULA con base temporal:
- Concurrencia SQLite WAL (8 hilos simultáneos)
- Idempotencia de paquetes L1
- Aislamiento estricto entre proyectos (grant en repo_A bloqueado en repo_B)
- Reanudación efectiva (cmd_resume) sin crear corrida nueva
"""
from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
from contextlib import closing
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import brujula_factory
import brujula_gate
import brujula_state

if __package__:
    from .jz062_support import GovernedStagesMixin
else:
    from jz062_support import GovernedStagesMixin


class TestPreprodBrujulaV4RC1(GovernedStagesMixin, unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test_jz062_preprod_"))
        self.db_path = self.tmp / "factory_state.sqlite3"
        self.repo_a = self.tmp / "repo_a"
        self.repo_b = self.tmp / "repo_b"
        self.repo_a.mkdir()
        self.repo_b.mkdir()
        (self.repo_a / "a.py").write_text("A=1\n", encoding="utf-8")
        (self.repo_b / "b.py").write_text("B=1\n", encoding="utf-8")
        self._old_db = os.environ.get("BRUJULA_FACTORY_DB")
        os.environ["BRUJULA_FACTORY_DB"] = str(self.db_path)

    def tearDown(self) -> None:
        if self._old_db is None:
            os.environ.pop("BRUJULA_FACTORY_DB", None)
        else:
            os.environ["BRUJULA_FACTORY_DB"] = self._old_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_failed_sqlite_setup_releases_file(self):
        invalid = self.tmp / "invalid.sqlite3"
        invalid.write_bytes(b"invalid database" * 32)
        try:
            brujula_state.connect_factory_db(invalid)
        except sqlite3.DatabaseError:
            # Mantener vivo el traceback mientras Windows comprueba el cierre del archivo.
            invalid.rename(invalid.with_suffix(".closed"))
        else:
            self.fail("Expected SQLite to reject the invalid database")

    def test_01_wal_concurrency_and_packet_idempotency(self) -> None:
        run = brujula_state.create_run("JZ-CONC", str(self.repo_a), db_path=self.db_path)
        rid = run["run_id"]
        errors = []

        def worker(idx: int) -> None:
            try:
                brujula_state.save_state_packet(
                    rid, "S0_INTAKE_COMMITS", {"worker": idx, "ok": True}, input_fingerprint="same_key", db_path=self.db_path
                )
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(errors, [])
        with closing(brujula_state.connect_factory_db(self.db_path, readonly=True)) as con:
            cnt = con.execute("SELECT COUNT(*) FROM factory_packets WHERE run_id=?", (rid,)).fetchone()[0]
        self.assertEqual(cnt, 1)  # Idempotente: 8 escrituras con misma clave -> 1 fila

    def test_02_cross_project_scope_isolation(self) -> None:
        run = brujula_state.create_run("JZ-ISO", str(self.repo_a), allowed_paths=["a.py"], db_path=self.db_path)
        rid = run["run_id"]
        self._advance_to_s6(rid, "a.py")
        brujula_state.register_persistent_scope_grant("JZ-ISO", str(self.repo_a), ["a.py"], db_path=self.db_path)

        # En repo_A permitido
        ok_a, _ = brujula_gate.evaluate_tool_call(
            "edit_file", {"Path": str(self.repo_a / "a.py")}, cwd=str(self.repo_a), db_path=self.db_path
        )
        self.assertTrue(ok_a)

        # En repo_B bloqueado (aislamiento estricto por repo_root)
        ok_b, _ = brujula_gate.evaluate_tool_call(
            "edit_file", {"Path": str(self.repo_b / "b.py")}, cwd=str(self.repo_b), db_path=self.db_path
        )
        self.assertFalse(ok_b)

    def test_03_effective_resume_from_l1_without_new_run(self) -> None:
        run = brujula_state.create_run("JZ-RES", str(self.repo_a), db_path=self.db_path)
        rid = run["run_id"]
        brujula_state.save_state_packet(rid, "S0_INTAKE_COMMITS", {"head": "1774939"}, db_path=self.db_path)
        brujula_state.transition_run(rid, "S1_PROBLEM_SPEC", actor="t", db_path=self.db_path)
        brujula_state.save_state_packet(rid, "S1_PROBLEM_SPEC", {"ticket": "JZ-RES"}, db_path=self.db_path)
        brujula_state.transition_run(rid, "S2_LOCAL_EVIDENCE", actor="t", db_path=self.db_path)
        brujula_state.save_state_packet(rid, "S2_LOCAL_EVIDENCE", {"local_citations": []}, db_path=self.db_path)
        brujula_state.transition_run(rid, "S4_ROADMAP_PROPOSAL", actor="t", db_path=self.db_path)
        args = argparse.Namespace(run_id=rid, allow=[], evidence_file=[], refresh_quota=False)
        with mock.patch.object(brujula_factory, "_drive_s4_s5_loop", autospec=True, return_value=0) as drive:
            rc = brujula_factory.cmd_resume(args)
        drive.assert_called_once_with(rid, self.repo_a.resolve(), refresh_quota=False)
        self.assertEqual(rc, 0)
        # Verifica que no se creó una segunda corrida
        with closing(brujula_state.connect_factory_db(self.db_path, readonly=True)) as con:
            total_runs = con.execute("SELECT COUNT(*) FROM factory_runs").fetchone()[0]
        self.assertEqual(total_runs, 1)


if __name__ == "__main__":
    unittest.main()
