#!/usr/bin/env python3
"""Unit tests for FASE 5: TERRENO organic vine graph, edges, workflow validate/simulate/apply/rollback."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import brujula_controller
import terreno_graph


class TestTerrenoGraph(unittest.TestCase):
    def test_layout_edges_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            cfile = Path(td) / "terreno_canvas.json"
            hfile = Path(td) / "terreno_canvas_history.jsonl"
            with mock.patch.object(terreno_graph, "CANVAS_FILE", cfile), \
                 mock.patch.object(terreno_graph, "HISTORY_FILE", hfile):
                s0 = terreno_graph.load_store()
                rev0 = s0["revision"]

                # Save dragged position
                lay = terreno_graph.save_layout({"trunk-brujula": {"x": 512, "y": 333}})
                self.assertEqual(lay["status"], "ok")
                self.assertEqual(terreno_graph.load_store()["positions"]["trunk-brujula"]["x"], 512.0)

                # Connect edge
                c = terreno_graph.mutate_edge("connect", "root-wiki", "leaf-codex", "contexto")
                self.assertTrue(c["changed"])
                self.assertEqual(c["revision"], rev0 + 1)

                # Reject direct cycle
                with self.assertRaises(ValueError):
                    terreno_graph.mutate_edge("connect", "leaf-codex", "root-wiki")

                # Disconnect edge
                d = terreno_graph.mutate_edge("disconnect", "root-wiki", "leaf-codex")
                self.assertTrue(d["changed"])

                # Rollback restores previous revision
                rb = terreno_graph.rollback_last()
                self.assertEqual(rb["status"], "ok")
                self.assertEqual(rb["restored_revision"], rev0 + 1)

    def test_workflow_validation_enforces_jz062_and_interlocks(self):
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(brujula_controller, "CONFIG_FILE", Path(td) / "ctrl.json"), \
             mock.patch.object(brujula_controller, "AUDIT_FILE", Path(td) / "ctrl.jsonl"):
            # JZ-062 hard suspension must reject requires_hard=True
            bad_hard = {
                "id": "wf-hard-test",
                "name": "Try Hard",
                "steps": ["trunk-brujula", "leaf-codex"],
                "requires_hard": True,
            }
            with mock.patch.object(brujula_controller, "HARD_ACTIVATION_SUSPENDED", True):
                v = terreno_graph.validate_workflow(bad_hard)
                self.assertFalse(v["valid"])
                self.assertIn("jz062_hard_activation_suspended", v["errors"])
            self.assertIn("hard_not_effective", terreno_graph.validate_workflow(bad_hard)["errors"])
            brujula_controller.configure({"hard_enabled": True})
            self.assertTrue(terreno_graph.validate_workflow(bad_hard)["valid"])

            # Interlock violation rejected
            bad_interlock = {
                "id": "wf-bad",
                "name": "Open COM",
                "steps": ["trunk-brujula", "open_com_port"],
                "requires_hard": False,
            }
            v2 = terreno_graph.validate_workflow(bad_interlock)
            self.assertFalse(v2["valid"])
            self.assertTrue(any("physical_or_policy_interlock_violation" in e for e in v2["errors"]))

    def test_workflow_simulate_apply_and_rollback(self):
        with tempfile.TemporaryDirectory() as td:
            cfile = Path(td) / "terreno_canvas.json"
            hfile = Path(td) / "terreno_canvas_history.jsonl"
            with mock.patch.object(terreno_graph, "CANVAS_FILE", cfile), \
                 mock.patch.object(terreno_graph, "HISTORY_FILE", hfile), \
                 mock.patch.object(brujula_controller, "CONFIG_FILE", Path(td) / "ctrl.json"), \
                 mock.patch.object(brujula_controller, "AUDIT_FILE", Path(td) / "ctrl.jsonl"):
                wf = {
                    "id": "wf-custom-audit",
                    "name": "Auditoría Rápida",
                    "task_class": "control_plane",
                    "steps": ["root-projects", "trunk-brujula", "leaf-codex", "fruit-pdf"],
                    "requires_hard": False,
                }
                sim = terreno_graph.simulate_workflow(wf)
                self.assertEqual(sim["status"], "ok")
                self.assertTrue(sim["validation"]["valid"])
                self.assertEqual(sim["simulation_verdict"], "PASS")

                app = terreno_graph.apply_workflow(wf)
                self.assertEqual(app["status"], "ok")
                ids = [w["id"] for w in terreno_graph.load_store()["workflows"]]
                self.assertIn("wf-custom-audit", ids)

                rb = terreno_graph.rollback_last()
                self.assertEqual(rb["status"], "ok")
                ids_after = [w["id"] for w in terreno_graph.load_store()["workflows"]]
                self.assertNotIn("wf-custom-audit", ids_after)


if __name__ == "__main__":
    unittest.main()
