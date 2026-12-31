#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Pruebas unitarias aisladas para brujula_maintenance.py (Paso 1 del roadmap reordenado JZ-062)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import brujula_maintenance


class TestBrujulaMaintenance(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test_jz062_maint_"))
        self.fake_repo = self.tmp / "repo"
        self.fake_repo.mkdir()
        (self.fake_repo / "brujula_gate.py").write_text("VALUE = 'v1'\n", encoding="utf-8")
        (self.fake_repo / "brujula_state.py").write_text("STATE = 1\n", encoding="utf-8")
        self.cand_dir = self.tmp / "candidate"
        self.bkp_dir = self.tmp / "backup"
        self._old_sim = os.environ.get("BRUJULA_SIMULATE_AGENT_ANCESTOR")
        os.environ.pop("BRUJULA_SIMULATE_AGENT_ANCESTOR", None)

    def tearDown(self) -> None:
        if self._old_sim is None:
            os.environ.pop("BRUJULA_SIMULATE_AGENT_ANCESTOR", None)
        else:
            os.environ["BRUJULA_SIMULATE_AGENT_ANCESTOR"] = self._old_sim
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_owner_only_blocks_agent_ancestor(self) -> None:
        os.environ["BRUJULA_SIMULATE_AGENT_ANCESTOR"] = "1"
        with self.assertRaises(PermissionError):
            brujula_maintenance.stage_candidate(self.fake_repo, self.cand_dir)

    def test_02_stage_validate_promote_and_rollback(self) -> None:
        with mock.patch.object(brujula_maintenance.brujula_gate, "detect_agent_ancestor_process", return_value=None):
            meta = brujula_maintenance.stage_candidate(
                self.fake_repo, self.cand_dir, files=["brujula_gate.py", "brujula_state.py"]
            )
            self.assertIn("brujula_gate.py", meta["files"])

            # Promoción sin validar debe fallar
            with self.assertRaises(RuntimeError):
                brujula_maintenance.promote_candidate(self.cand_dir, self.fake_repo, self.bkp_dir, owner_confirm=True)

            # Editar candidato y validar
            (self.cand_dir / "brujula_gate.py").write_text("VALUE = 'v2'\n", encoding="utf-8")
            val = brujula_maintenance.validate_candidate(self.cand_dir)
            self.assertTrue(val["ok"])

            # Promoción sin --owner-confirm debe fallar
            with self.assertRaises(PermissionError):
                brujula_maintenance.promote_candidate(self.cand_dir, self.fake_repo, self.bkp_dir, owner_confirm=False)

            # Promoción autorizada
            res = brujula_maintenance.promote_candidate(self.cand_dir, self.fake_repo, self.bkp_dir, owner_confirm=True)
            self.assertEqual(res["status"], "promoted")
            self.assertEqual((self.fake_repo / "brujula_gate.py").read_text(encoding="utf-8"), "VALUE = 'v2'\n")

            # Rollback restaura v1
            rb = brujula_maintenance.rollback_kernel(self.bkp_dir, self.fake_repo)
            self.assertEqual(rb["status"], "rolled_back")
            self.assertEqual((self.fake_repo / "brujula_gate.py").read_text(encoding="utf-8"), "VALUE = 'v1'\n")

    def test_03_rollback_on_promotion_failure_and_corrupt_backup_rejection(self) -> None:
        with mock.patch.object(brujula_maintenance.brujula_gate, "detect_agent_ancestor_process", return_value=None):
            brujula_maintenance.stage_candidate(
                self.fake_repo, self.cand_dir, files=["brujula_gate.py", "brujula_state.py"]
            )
            (self.cand_dir / "brujula_gate.py").write_text("VALUE = 'v2'\n", encoding="utf-8")
            (self.cand_dir / "brujula_state.py").write_text("STATE = 2\n", encoding="utf-8")
            self.assertTrue(brujula_maintenance.validate_candidate(self.cand_dir)["ok"])

            # Simular fallo en el segundo archivo durante promote_candidate
            orig_copy2 = brujula_maintenance.shutil.copy2
            calls = {"n": 0}

            def flaky_copy(src, dst, *a, **kw):
                calls["n"] += 1
                if str(dst).endswith("brujula_state.py") and calls["n"] == 4:
                    raise OSError("Simulated disk write failure mid-promotion")
                return orig_copy2(src, dst, *a, **kw)

            with mock.patch.object(brujula_maintenance.shutil, "copy2", side_effect=flaky_copy):
                with self.assertRaises(RuntimeError):
                    brujula_maintenance.promote_candidate(self.cand_dir, self.fake_repo, self.bkp_dir, owner_confirm=True)

            # Verificar que el repo quedó restaurado a v1 por rollback automático
            self.assertEqual((self.fake_repo / "brujula_gate.py").read_text(encoding="utf-8"), "VALUE = 'v1'\n")
            self.assertEqual((self.fake_repo / "brujula_state.py").read_text(encoding="utf-8"), "STATE = 1\n")

            # Verificar rechazo de respaldo corrupto
            (self.bkp_dir / "brujula_gate.py").write_text("CORRUPTED\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                brujula_maintenance.rollback_kernel(self.bkp_dir, self.fake_repo)

    def test_04_reject_tampered_candidate_after_validation(self) -> None:
        with mock.patch.object(brujula_maintenance.brujula_gate, "detect_agent_ancestor_process", return_value=None):
            brujula_maintenance.stage_candidate(
                self.fake_repo, self.cand_dir, files=["brujula_gate.py"]
            )
            self.assertTrue(brujula_maintenance.validate_candidate(self.cand_dir)["ok"])
            # Alterar candidato después de validar sin re-validar
            (self.cand_dir / "brujula_gate.py").write_text("VALUE = 'tampered'\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                brujula_maintenance.promote_candidate(self.cand_dir, self.fake_repo, self.bkp_dir, owner_confirm=True)


if __name__ == "__main__":
    unittest.main()
