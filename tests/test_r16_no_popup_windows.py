#!/usr/bin/env python3
"""Tests for R16 Phase 1: zero popup console windows, native PID checks, and endpoint separation."""
from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import hardware_gates
import visor
import visor_daemon
import visor_watchdog
import win_process


class TestR16NoPopupWindows(unittest.TestCase):
    def test_is_pid_alive_current_and_bogus(self):
        self.assertTrue(win_process.is_pid_alive(os.getpid()))
        self.assertFalse(win_process.is_pid_alive(0))
        self.assertFalse(win_process.is_pid_alive(-5))
        self.assertFalse(win_process.is_pid_alive(9999999))

    def test_run_silent_sets_create_no_window_on_nt(self):
        with mock.patch.object(subprocess, "run") as m_run:
            m_run.return_value = subprocess.CompletedProcess(["echo"], 0, "ok", "")
            win_process.run_silent(["echo", "ok"])
            self.assertEqual(m_run.call_count, 1)
            _, kwargs = m_run.call_args
            self.assertFalse(kwargs.get("shell", False))
            if os.name == "nt":
                self.assertEqual(kwargs.get("creationflags"), subprocess.CREATE_NO_WINDOW)
                self.assertIsNotNone(kwargs.get("startupinfo"))

    def test_gui_refresh_spawns_zero_powershell_or_subprocesses(self):
        visor._task_cache.update(at=0.0, value={})
        visor._visor_task_cache.update(at=0.0, value={})
        visor._hardware_cache.update(at=0.0, value={})
        with mock.patch.object(subprocess, "run", side_effect=AssertionError("subprocess.run must not be called")), \
             mock.patch.object(subprocess, "Popen", side_effect=AssertionError("subprocess.Popen must not be called")):
            live = visor.liveness_snapshot()
            self.assertTrue(live["ok"])
            self.assertEqual(live["status"], "alive")
            hw = hardware_gates.preflight_com_ports()
            self.assertIn("ports", hw)
            t1 = visor.task_health(allow_subprocess=False)
            t2 = visor.visor_task_health(allow_subprocess=False)
            self.assertIsInstance(t1, dict)
            self.assertIsInstance(t2, dict)

    def test_rotating_logger_writes_utf8(self):
        with tempfile.TemporaryDirectory() as td:
            log_file = Path(td) / "test.jsonl"
            logger = win_process.get_rotating_logger("test.r16.rot", log_file, max_bytes=1024, backup_count=2)
            logger.info('{"msg":"árbol BRÚJULA"}')
            for h in list(logger.handlers):
                h.flush()
                h.close()
                logger.removeHandler(h)
            self.assertIn("BRÚJULA", log_file.read_text(encoding="utf-8"))

    def test_watchdog_uses_os_exclusive_lock(self):
        with tempfile.TemporaryDirectory() as td:
            guard = Path(td) / "watchdog.lock"
            with mock.patch.object(visor_watchdog, "STATE", Path(td)), \
                 mock.patch.object(visor_watchdog, "GUARD", guard):
                self.assertTrue(visor_watchdog._guard())
                try:
                    other = open(guard, "a+", encoding="ascii")
                    try:
                        if os.name == "nt":
                            import msvcrt
                            other.seek(0)
                            with self.assertRaises(OSError):
                                msvcrt.locking(other.fileno(), msvcrt.LK_NBLCK, 1)
                    finally:
                        other.close()
                finally:
                    visor_watchdog._release_guard()


if __name__ == "__main__":
    unittest.main()
