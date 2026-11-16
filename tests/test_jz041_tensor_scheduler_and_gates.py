"""
tests/test_jz041_tensor_scheduler_and_gates.py — Suite de pruebas para JZ-041.

Cubre bajo unittest estándar:
(a) Preempción de tarea P2 ante llamada interactiva P0 en brain.py.
(b) Cálculo exacto de SRAM (.data + .bss) y bloqueo cuando supera 4,423 bytes (54.0% de 8,192 B).
(c) Truncado a 5 líneas de n0 con guardado del log en scratch/.
(d) Listado pasivo de puertos COM sin abrir descriptores seriales.
(e) Integración MCP para run_hardware_preflight.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import brain
import hardware_gates
import mcp_server


class TestJZ041TensorSchedulerAndHardwareGates(unittest.TestCase):

    def test_01_tensor_scheduler_preemption_p0_over_p2(self):
        """Verifica que una llamada interactiva P0 activa preempción sobre lotes P2."""
        # Reset estado inicial
        brain._last_interactive_ts = 0.0
        self.assertFalse(brain.check_tensor_preemption("P2"))
        status = brain.tensor_scheduler_status()
        self.assertFalse(status["interactive_priority_active"])

        # Activar llamada interactiva P0
        brain.mark_interactive_activity("P0")
        self.assertTrue(brain.check_tensor_preemption("P2"))
        status = brain.tensor_scheduler_status()
        self.assertTrue(status["interactive_priority_active"])
        self.assertGreater(status["seconds_until_batch_resume"], 0.0)
        self.assertLessEqual(status["seconds_until_batch_resume"], 15.0)

        # Simular paso del tiempo (>15s)
        brain._last_interactive_ts = time.monotonic() - 16.0
        self.assertFalse(brain.check_tensor_preemption("P2"))
        status = brain.tensor_scheduler_status()
        self.assertFalse(status["interactive_priority_active"])
        self.assertEqual(status["seconds_until_batch_resume"], 0.0)

    def test_02_audit_avr_elf_sram_within_limit(self):
        """Verifica el cálculo exacto de SRAM (.data + .bss) dentro del margen permitido (<= 4,423 B)."""
        # Caso 1: 4,393 bytes (valor actual en KinetiX, quedan 30 bytes libres)
        # 0x800 = 2048, 0x929 = 2345. Total = 2048 + 2345 = 4393 bytes
        nm_sample_ok = """
00800100 00000800 D buffer_data_large
00800900 00000929 B buffer_bss_large
00000040 00000500 T setup_and_loop
"""
        res = hardware_gates.audit_avr_elf_sram(nm_sample_ok, is_raw_output=True)
        self.assertEqual(res["status"], "ok")
        self.assertTrue(res["allowed"])
        self.assertEqual(res["sram_bytes"], 4393)
        self.assertEqual(res["max_allowed_bytes"], 4423)
        self.assertEqual(res["margin_bytes"], 30)
        self.assertEqual(res["bytes_over"], 0)
        self.assertLessEqual(len(res["summary"]), 5)
        self.assertIn("APROBADO", res["summary"][3])

    def test_03_audit_avr_elf_sram_exceeding_hard_limit(self):
        """Verifica que si se exceden los 4,423 bytes (por ejemplo 4,424 B), la compuerta bloquea."""
        # 4424 bytes = 4393 + 31 bytes (supera los 30 bytes libres del Mega)
        # 0x800 = 2048, 0x948 = 2376. Total = 2048 + 2376 = 4424 bytes
        nm_sample_overflow = """
00800100 00000800 D buffer_data_large
00800900 00000948 B buffer_bss_overflow
00000040 00000500 T setup_and_loop
"""
        res = hardware_gates.audit_avr_elf_sram(nm_sample_overflow, is_raw_output=True)
        self.assertEqual(res["status"], "blocked")
        self.assertFalse(res["allowed"])
        self.assertEqual(res["sram_bytes"], 4424)
        self.assertEqual(res["bytes_over"], 1)
        self.assertEqual(res["margin_bytes"], -1)
        self.assertLessEqual(len(res["summary"]), 5)
        self.assertIn("BLOQUEADO", res["summary"][3])
        self.assertGreaterEqual(len(res["top_symbols"]), 2)
        self.assertEqual(res["top_symbols"][0]["name"], "buffer_bss_overflow")

    def test_04_run_n0_suite_five_lines_and_scratch_log(self):
        """Verifica que run_n0_suite devuelva <= 5 líneas y persista el log exhaustivo en scratch/."""
        test_cmd = [sys.executable, "-c", "print('Línea 1'); print('Línea 2'); print('Pruebas unitarias OK')"]
        log_file = "test-n0-scratch.log"

        res = hardware_gates.run_n0_suite(test_command=test_cmd, log_filename=log_file)
        self.assertEqual(res["status"], "ok")
        self.assertEqual(res["returncode"], 0)
        self.assertLessEqual(len(res["summary"]), 5)
        self.assertIn("PASS", res["summary"][0])

        # Verificar existencia y contenido del log en scratch/
        saved_log = HERE / "scratch" / log_file
        self.assertTrue(saved_log.is_file())
        content = saved_log.read_text(encoding="utf-8")
        self.assertIn("Pruebas unitarias OK", content)

    def test_05_preflight_com_ports_passive(self):
        """Verifica inspección pasiva de puertos COM sin abrir descriptores seriales."""
        res = hardware_gates.preflight_com_ports(expected_mega_port="COM3", expected_c5_port="COM4")
        self.assertIn(res["status"], ("ok", "warning"))
        self.assertIsInstance(res["ports"], list)
        self.assertLessEqual(len(res["summary"]), 5)
        self.assertIn("Zero DTR pulse guarantee", res["summary"][3])

    def test_06_mcp_hardware_preflight_tool(self):
        """Verifica la invocación de run_hardware_preflight a través del handler de mcp_server."""
        args = {
            "gate": "audit_sram",
            "nm_output": "00800100 00000020 D my_var\n00800120 00000100 B my_buf"
        }
        res = mcp_server.handle_run_hardware_preflight(args)
        self.assertEqual(res["status"], "ok")
        self.assertIn("sram_audit", res)
        self.assertEqual(res["sram_audit"]["sram_bytes"], 0x20 + 0x100)  # 32 + 256 = 288 bytes
        self.assertTrue(res["sram_audit"]["allowed"])


if __name__ == "__main__":
    unittest.main()
