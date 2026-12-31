#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Pruebas unitarias y comprobación real del Paso 2 sobre el router local (sin tocar entorno productivo)."""
from __future__ import annotations

import unittest
from unittest import mock

import brujula_router


class TestCandidateStep2Providers(unittest.TestCase):
    def test_01_distinguish_missing_binary_from_telemetry_unavailable(self) -> None:
        with mock.patch.object(brujula_router, "resolve_provider_binary", return_value=None):
            st = brujula_router.probe_provider_status("claude")
            self.assertEqual(st["status"], "MISSING_BINARY")

        with mock.patch.object(brujula_router, "resolve_provider_binary", return_value=r"C:\fake\agy.exe"), \
             mock.patch.object(brujula_router.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="", stderr="")):
            st_agy = brujula_router.probe_provider_status("agy")
            self.assertEqual(st_agy["status"], "TELEMETRY_UNAVAILABLE")

    def test_02_real_local_provider_probe(self) -> None:
        codex_st = brujula_router.probe_provider_status("codex")
        ollama_st = brujula_router.probe_provider_status("ollama")
        claude_st = brujula_router.probe_provider_status("claude")
        self.assertIn(codex_st["status"], {"AVAILABLE", "LAUNCH_UNAVAILABLE"})
        self.assertIn(ollama_st["status"], {"AVAILABLE", "RESOURCE_GUARDED", "SERVICE_UNAVAILABLE", "MISSING_BINARY"})
        self.assertEqual(claude_st["status"], "MISSING_BINARY")
        if ollama_st["status"] == "RESOURCE_GUARDED":
            self.assertTrue(bool(ollama_st.get("reason")))
            self.assertNotIn("2.60 GB", ollama_st["reason"])


if __name__ == "__main__":
    unittest.main()
