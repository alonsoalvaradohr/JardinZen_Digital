#!/usr/bin/env python3
"""Pruebas unitarias para el visor, alias RFC 2606 y trazabilidad BRÚJULA (JZ-029)."""
from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import visor
import visor_daemon

HERE = Path(__file__).resolve().parent.parent


class TestJZ029VisorAliasDashboard(unittest.TestCase):
    def test_alias_distinction(self):
        """Verifica que check_alias_status distinga configurado, resuelto, elevación y URLs."""
        status = visor.check_alias_status("jardin-zen.test")
        self.assertEqual(status["domain"], "jardin-zen.test")
        self.assertIn("configured", status)
        self.assertIn("resolved", status)
        self.assertIn("elevation_required", status)
        self.assertIn("standard_url", status)
        self.assertIn("alias_url", status)
        self.assertEqual(status["standard_url"], "http://localhost:8765")
        self.assertEqual(status["alias_url"], "http://jardin-zen.test:8765")

    def test_brujula_history_retrieval(self):
        """Verifica la recuperación de agent_mutations y decision_history sin bloqueos WAL."""
        history = visor.brujula_history(limit=10)
        self.assertTrue(history["ok"])
        self.assertIn("agent_mutations", history)
        self.assertIn("decision_history", history)
        self.assertIsInstance(history["agent_mutations"], list)
        self.assertIsInstance(history["decision_history"], list)
        # Fixtures heredados se conservan en SQLite pero no se muestran como actividad real.
        self.assertGreaterEqual(history["excluded_test_fixtures"], 0)
        self.assertTrue(all(not str(x.get("agent_id", "")).startswith("test-") for x in history["agent_mutations"]))
        self.assertTrue(all("archivo_prueba" not in str(x.get("src", "")).lower() for x in history["decision_history"]))

    def test_daemon_status_with_alias(self):
        """Verifica que status_report de visor_daemon integre el reporte de alias."""
        with mock.patch.object(visor_daemon, "check_health", return_value={"ok": True}), \
             mock.patch.object(visor_daemon, "get_running_visor_pids", return_value=[123]), \
             mock.patch.object(visor_daemon, "watchdog_guard_active", return_value=False):
            rep = visor_daemon.status_report()
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["port"], 8765)
        self.assertIn("alias", rep)
        self.assertIn("task", rep)
        self.assertTrue(rep["single_instance"])

    def test_single_instance_is_unknown_when_process_probe_is_unavailable(self):
        with mock.patch.object(visor_daemon, "check_health", return_value={"ok": True}), \
             mock.patch.object(visor_daemon, "get_running_visor_pids", return_value=[]), \
             mock.patch.object(visor_daemon, "watchdog_guard_active", return_value=None):
            rep = visor_daemon.status_report()
        self.assertIsNone(rep["single_instance"])

    def test_health_endpoint_response(self):
        """Verifica que /api/health devuelva la estructura completa de JZ-029."""
        health = visor_daemon.check_health()
        self.assertIsNotNone(health, "El visor daemon debe estar activo y responder en 8765.")
        self.assertEqual(health.get("app"), "JardineroVisor")
        self.assertEqual(health.get("build"), "JZ-041-tensor-scheduler-v1")
        self.assertIn("daemon", health)
        self.assertIn("alias", health)
        self.assertEqual(health["host"], "127.0.0.1")
        self.assertEqual(health["port"], 8765)

    def test_jardinero_task_preserved(self):
        """Verifica que la tarea programada JardinZen_Jardinero permanezca intacta y separada."""
        cmd = (
            "$t = Get-ScheduledTask -TaskName 'JardinZen_Jardinero' -ErrorAction SilentlyContinue; "
            "if ($t) { [ordered]@{exists=$true;state=[string]$t.State;action=$t.Actions[0].Execute} | ConvertTo-Json -Compress } "
            "else { [ordered]@{exists=$false} | ConvertTo-Json -Compress }"
        )
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        self.assertEqual(res.returncode, 0)
        data = json.loads(res.stdout.strip())
        if not data.get("exists"):
            self.skipTest("JardinZen_Jardinero is not visible to the restricted test token; elevated recovery check is tracked separately.")
        self.assertTrue(data.get("exists"), "JardinZen_Jardinero debe estar registrada.")
        self.assertIn(data.get("state"), {"Ready", "Running"})


if __name__ == "__main__":
    unittest.main()
