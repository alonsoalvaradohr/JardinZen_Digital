#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Pruebas unitarias y comprobación real del Paso 2 sobre el candidato aislado (sin tocar entorno productivo)."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path
from unittest import mock

import brujula_router as live_router

CANDIDATE_ROUTER = Path(r"C:\Users\alons\AppData\Local\JardinZen\candidates\jz062_step2\brujula_router.py")


def _load_candidate_router():
    spec = importlib.util.spec_from_file_location("candidate_brujula_router", str(CANDIDATE_ROUTER))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["candidate_brujula_router"] = mod
    spec.loader.exec_module(mod)
    return mod


class TestCandidateStep2Providers(unittest.TestCase):
    def test_01_distinguish_missing_binary_from_telemetry_unavailable(self) -> None:
        mod = _load_candidate_router()
        with mock.patch.object(mod, "resolve_provider_binary", return_value=None):
            st = mod.probe_provider_status("claude")
            self.assertEqual(st["status"], "MISSING_BINARY")

        with mock.patch.object(mod, "resolve_provider_binary", return_value=r"C:\fake\agy.exe"), \
             mock.patch.object(mod.subprocess, "run", return_value=mock.Mock(returncode=1, stdout="", stderr="")):
            st_agy = mod.probe_provider_status("agy")
            self.assertEqual(st_agy["status"], "TELEMETRY_UNAVAILABLE")

    def test_02_real_local_provider_probe(self) -> None:
        codex_st = live_router.probe_provider_status("codex")
        ollama_st = live_router.probe_provider_status("ollama")
        claude_st = live_router.probe_provider_status("claude")
        self.assertIn(codex_st["status"], {"AVAILABLE", "LAUNCH_UNAVAILABLE"})
        self.assertIn(ollama_st["status"], {"AVAILABLE", "RESOURCE_GUARDED", "SERVICE_UNAVAILABLE", "MISSING_BINARY"})
        self.assertEqual(claude_st["status"], "MISSING_BINARY")
        if ollama_st["status"] == "RESOURCE_GUARDED":
            self.assertTrue(bool(ollama_st.get("reason")))
            self.assertNotIn("2.60 GB", ollama_st["reason"])


if __name__ == "__main__":
    unittest.main()
