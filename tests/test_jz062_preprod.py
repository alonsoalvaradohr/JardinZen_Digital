#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
Pruebas de Preproducción BRÚJULA v4.0.0-rc1 sobre candidato aislado:
- Concurrencia SQLite WAL (8 hilos simultáneos)
- Idempotencia de paquetes L1
- Aislamiento estricto entre proyectos (grant en repo_A bloqueado en repo_B)
- Reanudación efectiva (cmd_resume) sin crear corrida nueva
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

CAND_DIR = Path(r"C:\Users\alons\AppData\Local\JardinZen\candidates\jz062_step2")
_CANDIDATE_MODULES = ("brujula_factory", "brujula_gate", "brujula_state", "brujula_router")
_PREVIOUS_PATH = sys.path[:]
_PREVIOUS_MODULES = {name: sys.modules.get(name) for name in _CANDIDATE_MODULES}
sys.path.insert(0, str(CAND_DIR))
for _name in _CANDIDATE_MODULES:
    sys.modules.pop(_name, None)
try:
    import brujula_factory  # noqa: E402
    import brujula_gate  # noqa: E402
    import brujula_state  # noqa: E402
finally:
    sys.path[:] = _PREVIOUS_PATH
    for _name, _module in _PREVIOUS_MODULES.items():
        if _module is None:
            sys.modules.pop(_name, None)
        else:
            sys.modules[_name] = _module


class TestPreprodBrujulaV4RC1(unittest.TestCase):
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
        con = brujula_state.connect_factory_db(self.db_path, readonly=True)
        cnt = con.execute("SELECT COUNT(*) FROM factory_packets WHERE run_id=?", (rid,)).fetchone()[0]
        con.close()
        self.assertEqual(cnt, 1)  # Idempotente: 8 escrituras con misma clave -> 1 fila

    def test_02_cross_project_scope_isolation(self) -> None:
        run = brujula_state.create_run("JZ-ISO", str(self.repo_a), allowed_paths=["a.py"], db_path=self.db_path)
        rid = run["run_id"]
        brujula_state.transition_run(rid, "S1_PROBLEM_SPEC", actor="t", db_path=self.db_path)
        brujula_state.transition_run(rid, "S2_LOCAL_EVIDENCE", actor="t", db_path=self.db_path)
        brujula_state.transition_run(rid, "S4_ROADMAP_PROPOSAL", actor="t", provider="google_gemini", db_path=self.db_path)
        p4 = brujula_state.save_state_packet(rid, "S4_ROADMAP_PROPOSAL", {"steps": []}, db_path=self.db_path)
        brujula_state.transition_run(
            rid, "S5_ADVERSARIAL_AUDIT", actor="t", roadmap_sha256=p4["payload_sha256"], target_files=["a.py"], db_path=self.db_path
        )
        brujula_state.save_state_packet(rid, "S5_ADVERSARIAL_AUDIT", {"verdict": "APPROVED"}, db_path=self.db_path)
        brujula_state.transition_run(rid, "S6_FRUGAL_EXECUTION", actor="aud", provider="openai_gpt", db_path=self.db_path)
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
        rc = brujula_factory.cmd_resume(mock.Mock(ticket="JZ-RES"))
        self.assertEqual(rc, 0)
        # Verifica que no se creó una segunda corrida
        con = brujula_state.connect_factory_db(self.db_path, readonly=True)
        total_runs = con.execute("SELECT COUNT(*) FROM factory_runs").fetchone()[0]
        con.close()
        self.assertEqual(total_runs, 1)


if __name__ == "__main__":
    unittest.main()
