#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
Suite integral E2E sobre el candidato aislado (Pasos 3, 4, 5 y 6 de JZ-062).
No toca configuraciones globales, bases productivas ni el Soft Harness operativo.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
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


class TestCandidateSteps3To6(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test_jz062_cand_e2e_"))
        self.db_path = self.tmp / "factory_state.sqlite3"
        self.fake_repo = self.tmp / "repo"
        self.fake_repo.mkdir(parents=True, exist_ok=True)
        (self.fake_repo / "target.py").write_text("X = 1\n", encoding="utf-8")
        (self.fake_repo / "other.py").write_text("Y = 2\n", encoding="utf-8")
        self._old_db = os.environ.get("BRUJULA_FACTORY_DB")
        os.environ["BRUJULA_FACTORY_DB"] = str(self.db_path)

    def tearDown(self) -> None:
        if self._old_db is None:
            os.environ.pop("BRUJULA_FACTORY_DB", None)
        else:
            os.environ["BRUJULA_FACTORY_DB"] = self._old_db
        os.environ.pop("BRUJULA_SIMULATE_AGENT_ANCESTOR", None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_step3_hardened_gates_and_relative_scope_resolution(self) -> None:
        # 1. send_message permitido en READ_ONLY_QUERY
        ok_msg, _ = brujula_gate.evaluate_tool_call("send_message", {"Message": "ok"})
        self.assertTrue(ok_msg)

        # 2. Credenciales .pem y PRIVATE KEY bloqueadas/redactadas
        ok_pem, _ = brujula_gate.evaluate_tool_call("run_command", {"CommandLine": "Get-Content cert.pem"})
        self.assertFalse(ok_pem)
        scrubbed = brujula_state.scrub_credentials("-----BEGIN PRIVATE " + "KEY-----\nABC\n-----END PRIVATE " + "KEY-----")
        self.assertEqual(scrubbed, "[REDACTED_SECRET]")

        # 3. Auto-aprobación bloqueada directamente en brujula_state.approve_hitl
        os.environ["BRUJULA_SIMULATE_AGENT_ANCESTOR"] = "1"
        with self.assertRaises(PermissionError):
            brujula_state.approve_hitl("JZ-999", db_path=self.db_path)
        os.environ.pop("BRUJULA_SIMULATE_AGENT_ANCESTOR", None)

        # 4. Resolución de rutas relativas contra repo_root aunque cwd sea distinto
        run = brujula_state.create_run("JZ-SCOPE", str(self.fake_repo), allowed_paths=["target.py"], db_path=self.db_path)
        rid = run["run_id"]
        brujula_state.transition_run(rid, "S1_PROBLEM_SPEC", actor="t", db_path=self.db_path)
        brujula_state.transition_run(rid, "S2_LOCAL_EVIDENCE", actor="t", db_path=self.db_path)
        brujula_state.transition_run(rid, "S4_ROADMAP_PROPOSAL", actor="t", provider="google_gemini", db_path=self.db_path)
        p4 = brujula_state.save_state_packet(rid, "S4_ROADMAP_PROPOSAL", {"steps": []}, db_path=self.db_path)
        brujula_state.transition_run(
            rid, "S5_ADVERSARIAL_AUDIT", actor="t", roadmap_sha256=p4["payload_sha256"], target_files=["target.py"], db_path=self.db_path
        )
        brujula_state.save_state_packet(rid, "S5_ADVERSARIAL_AUDIT", {"verdict": "APPROVED"}, db_path=self.db_path)
        brujula_state.transition_run(rid, "S6_FRUGAL_EXECUTION", actor="aud", provider="openai_gpt", db_path=self.db_path)
        brujula_state.register_persistent_scope_grant("JZ-SCOPE", str(self.fake_repo), ["target.py"], db_path=self.db_path)

        ok_rel, _ = brujula_gate.evaluate_tool_call(
            "edit_file", {"Path": str(self.fake_repo / "target.py")}, cwd=str(self.fake_repo), db_path=self.db_path
        )
        self.assertTrue(ok_rel)
        ok_bad, _ = brujula_gate.evaluate_tool_call(
            "edit_file", {"Path": str(self.fake_repo / "other.py")}, cwd=str(self.fake_repo), db_path=self.db_path
        )
        self.assertFalse(ok_bad)

        # 5. node_repl bloqueado incluso en S6
        ok_nr, _ = brujula_gate.evaluate_tool_call("mcp__node_repl__eval", {"code": "1+1"}, db_path=self.db_path)
        self.assertFalse(ok_nr)

    def test_step4_and_step5_recovery_preserves_human_approval_boundary(self) -> None:
        run = brujula_state.create_run("JZ-E2E", str(self.fake_repo), allowed_paths=["target.py"], db_path=self.db_path)
        rid = run["run_id"]
        brujula_state.save_state_packet(rid, "S0_INTAKE_COMMITS", {"head": "abc1234"}, db_path=self.db_path)
        brujula_state.transition_run(rid, "S1_PROBLEM_SPEC", actor="t", db_path=self.db_path)
        brujula_state.transition_run(rid, "S2_LOCAL_EVIDENCE", actor="t", db_path=self.db_path)
        brujula_state.transition_run(rid, "S4_ROADMAP_PROPOSAL", actor="t", provider="google_gemini", db_path=self.db_path)
        p4 = brujula_state.save_state_packet(rid, "S4_ROADMAP_PROPOSAL", {"steps": [{"file": "target.py"}]}, db_path=self.db_path)
        brujula_state.transition_run(
            rid, "S5_ADVERSARIAL_AUDIT", actor="t", roadmap_sha256=p4["payload_sha256"], target_files=["target.py"], db_path=self.db_path
        )
        brujula_state.save_state_packet(rid, "S5_ADVERSARIAL_AUDIT", {"verdict": "APPROVED"}, db_path=self.db_path)
        brujula_state.transition_run(rid, "S6_FRUGAL_EXECUTION", actor="aud", provider="openai_gpt", db_path=self.db_path)

        # Paso 5: Continuidad y recuperación ante interrupción
        bundle = brujula_state.export_verifiable_handoff_bundle("JZ-E2E", db_path=self.db_path)
        self.assertEqual(bundle["current_state"], "S6_FRUGAL_EXECUTION")
        rec = brujula_state.recover_interrupted_runs(db_path=self.db_path)
        self.assertEqual(len(rec["resumable_runs"]), 1)

        # S6 -> S7 can be verified by the agent, but the agent must not impersonate the HIL approver.
        brujula_state.transition_run(rid, "S7_VERIFY_AND_HITL", actor="agent", notes="tests OK", db_path=self.db_path)
        with self.assertRaisesRegex(PermissionError, "Auto-aprobaci"):
            brujula_state.approve_hitl("JZ-E2E", approver="alonso", db_path=self.db_path)
        final_run = brujula_state.get_run(rid, db_path=self.db_path)
        self.assertEqual(final_run["state"], "S7_VERIFY_AND_HITL")
        self.assertFalse(final_run["hitl_approved"])


if __name__ == "__main__":
    unittest.main()
