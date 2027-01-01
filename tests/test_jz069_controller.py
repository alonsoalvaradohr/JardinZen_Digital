from __future__ import annotations

import tempfile
import unittest
import json
from pathlib import Path
from unittest import mock

import brujula_controller as controller
import mcp_server


class TestPersistentHarnessController(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="test_jz069_controller_")
        self.root = Path(self.temp.name)
        self.config = self.root / "controller_config.json"
        self.audit = self.root / "controller_audit.jsonl"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        (self.repo / "brujula_hygiene.py").write_text("# soft\n", encoding="utf-8")
        (self.repo / "brujula_gate.py").write_text("# hard\n", encoding="utf-8")
        self.config_patch = mock.patch.object(controller, "CONFIG_FILE", self.config)
        self.audit_patch = mock.patch.object(controller, "AUDIT_FILE", self.audit)
        self.config_patch.start()
        self.audit_patch.start()

    def tearDown(self) -> None:
        self.config_patch.stop()
        self.audit_patch.stop()
        self.temp.cleanup()

    def test_four_combinations_keep_requested_and_effective_separate(self) -> None:
        cases = [
            ({"soft_enabled": False, "hard_enabled": False}, "DIRECT_RESTRICTED", "DIRECT_RESTRICTED"),
            ({"soft_enabled": True, "hard_enabled": False}, "SOFT", "SOFT"),
            ({"soft_enabled": False, "hard_enabled": True}, "HARD", "HARD"),
            ({"soft_enabled": True, "hard_enabled": True}, "SOFT_THEN_HARD", "SOFT_THEN_HARD"),
        ]
        for requested, want_requested, want_effective in cases:
            with self.subTest(requested=requested):
                state = controller.configure({"scope": "global", **requested}, self.repo)
                self.assertEqual(state["requested_mode"], want_requested)
                self.assertEqual(state["effective_mode"], want_effective)
                self.assertEqual(state["requested"], requested)
                self.assertEqual(state["effective"]["hard_enabled"], requested["hard_enabled"])
                self.assertTrue(state["available"]["hard"])
                self.assertTrue(state["activation_allowed"]["hard"])

    def test_project_override_and_permission_policy_are_independent(self) -> None:
        controller.configure({"scope": "global", "soft_enabled": True, "hard_enabled": False}, self.repo)
        project = controller.configure({
            "scope": "project", "project": "GardenSE", "soft_enabled": False,
            "hard_enabled": True, "permission_mode": "HARD_FACTORY",
        }, self.repo)
        self.assertEqual(project["effective_mode"], "HARD")
        self.assertEqual(project["permission"]["requested"], "HARD_FACTORY")
        self.assertEqual(project["permission"]["effective"], "HARD_FACTORY")
        self.assertFalse(project["permission"]["blocked"])
        self.assertEqual(controller.status(repo_root=self.repo)["effective_mode"], "SOFT")

    def test_global_interlocks_preserve_selection_and_revoke_hard_permissions(self):
        controller.configure({"project": "p", "hard_enabled": True, "permission_mode": "HARD_LOCAL",
                              "harness_paused": False, "design_3d_mode": False}, self.repo)
        for flag in ("design_3d_mode", "harness_paused"):
            controller.configure({flag: True}, self.repo)
            state = controller.status("p", self.repo)
            self.assertTrue(state["requested"]["hard_enabled"])
            self.assertFalse(state["effective"]["hard_enabled"])
            self.assertEqual(state["effective"]["soft_enabled"], flag != "harness_paused")
            self.assertFalse(state["ollama_manual_allowed"])
            self.assertEqual(state["permission"]["effective"], "READ_ONLY")
            controller.configure({flag: False}, self.repo)
            self.assertEqual(controller.status("p", self.repo)["permission"]["effective"], "HARD_LOCAL")

    def test_configuration_is_persistent_and_audited(self) -> None:
        controller.configure({"scope": "global", "soft_enabled": False, "hard_enabled": False}, self.repo)
        state = controller.status(repo_root=self.repo)
        self.assertEqual(state["effective_mode"], "DIRECT_RESTRICTED")
        self.assertEqual(state["revision"], 1)
        self.assertTrue(self.audit.is_file())
        records = [json.loads(line) for line in self.audit.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([item["phase"] for item in records], ["REQUESTED", "APPLIED"])

    def test_rejects_invalid_types_scope_and_permission(self) -> None:
        for payload in (
            {"scope": "global", "hard_enabled": "false"},
            {"scope": "global", "permission_mode": "ROOT"},
            {"scope": "project", "soft_enabled": True},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                controller.configure(payload, self.repo)

    def test_malformed_config_fails_closed(self) -> None:
        self.config.write_text("{bad json", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "configuración del controlador inválida"):
            controller.status(repo_root=self.repo)
        self.config.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "configuración del controlador inválida"):
            controller.status(repo_root=self.repo)

    def test_failed_completion_audit_rolls_configuration_back(self) -> None:
        with mock.patch.object(controller, "_audit", side_effect=[None, OSError("disk full"), None]) as audit:
            with self.assertRaisesRegex(RuntimeError, "configuración restaurada"):
                controller.configure({"scope": "global", "soft_enabled": False}, self.repo)
        self.assertEqual(controller.status(repo_root=self.repo)["effective_mode"], "SOFT")
        self.assertEqual([call.args[0]["phase"] for call in audit.call_args_list], ["REQUESTED", "APPLIED", "ROLLED_BACK"])

    def test_mcp_mutation_is_denied_while_effective_permission_is_read_only(self) -> None:
        result = mcp_server.handle_ingest_change({
            "ticket": "JZ-069-TEST", "agent_id": "test", "client_name": "test",
            "operation": "write_file", "target_path": "docs/never-written.md", "content": "x",
        })
        self.assertEqual(result["status"], "error")
        self.assertIn("READ_ONLY", result["error"])


if __name__ == "__main__":
    unittest.main()
