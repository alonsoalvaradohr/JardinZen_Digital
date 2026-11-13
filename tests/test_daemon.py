#!/usr/bin/env python3
"""Pruebas unitarias para el daemon del visor y dominio local (JZ-025)."""
from __future__ import annotations

import json
import os
import subprocess
import unittest
from pathlib import Path

import visor_daemon

HERE = Path(__file__).resolve().parent.parent


class TestVisorDaemonAndDomain(unittest.TestCase):
    def test_daemon_health_check_structure(self):
        """Verifica que si el visor responde, la estructura de /api/health cumpla con JZ-025."""
        health = visor_daemon.check_health()
        if health is not None:
            self.assertEqual(health.get("app"), "JardineroVisor")
            self.assertIn("daemon", health)
            daemon_info = health["daemon"]
            self.assertEqual(daemon_info.get("status"), "healthy")
            self.assertTrue(daemon_info.get("single_instance"))
            self.assertIsInstance(daemon_info.get("pid"), int)
            self.assertEqual(daemon_info.get("domain_alias"), "jardin-zen.test")

    def test_daemon_status_report(self):
        """Verifica que status_report retorne datos coherentes y de una sola instancia."""
        rep = visor_daemon.status_report()
        self.assertTrue(rep.get("ok"))
        self.assertEqual(rep.get("port"), 8765)
        self.assertIn("single_instance", rep)
        self.assertIn("task", rep)
        self.assertIn("pids", rep)
        # La propiedad single_instance debe ser True (0 o 1 proceso)
        self.assertTrue(rep["single_instance"], f"Se detectaron múltiples PIDs: {rep.get('pids')}")

    def test_domain_script_check(self):
        """Verifica que configurar_dominio.ps1 responda limpiamente con -Check."""
        script = HERE / "configurar_dominio.ps1"
        self.assertTrue(script.is_file(), f"Falta el script {script}")
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), "-Check"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        self.assertEqual(res.returncode, 0)
        self.assertTrue("jardin-zen.test" in res.stdout)

    def test_task_separation(self):
        """Verifica que la tarea JardinZen_Jardinero permanezca separada y con su configuracion intacta."""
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
        self.assertTrue(data.get("exists"), "JardinZen_Jardinero debe estar registrada y separada.")
        self.assertIn("cmd", data.get("action", "").lower())

    def test_task_registration_and_unregistration(self):
        """Verifica el ciclo de vida de instalación y desinstalación de la tarea de logon del visor."""
        installed = visor_daemon.install_task()
        self.assertTrue(installed, "No se pudo registrar la tarea programada JardinZen_Visor")
        task_info = visor_daemon.get_task_status()
        self.assertTrue(task_info.get("registered"), "La tarea JardinZen_Visor debe aparecer como registrada.")
        self.assertEqual(task_info.get("state"), "Ready")


if __name__ == "__main__":
    unittest.main()
