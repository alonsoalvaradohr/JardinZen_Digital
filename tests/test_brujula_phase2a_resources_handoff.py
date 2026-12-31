#!/usr/bin/env python3
"""Unit tests for BRÚJULA Fase 2A: power/GPU/3D guards, complexity/quota routing, and smart pause/handoff."""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import brujula_controller as controller
import brujula_factory
import brujula_router
import brujula_state
import codex_quota
import quota_status
import resource_manager


class TestPhase2APowerGpuAnd3DControls(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="test_phase2a_ctrl_")
        self.root = Path(self.temp.name)
        self.config = self.root / "controller_config.json"
        self.audit = self.root / "controller_audit.jsonl"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        (self.repo / "brujula_hygiene.py").write_text("# soft\n", encoding="utf-8")
        self.cfg_patch = mock.patch.object(controller, "CONFIG_FILE", self.config)
        self.aud_patch = mock.patch.object(controller, "AUDIT_FILE", self.audit)
        self.cfg_patch.start()
        self.aud_patch.start()

    def tearDown(self) -> None:
        self.cfg_patch.stop()
        self.aud_patch.stop()
        self.temp.cleanup()

    def test_ac_plus_nvidia_gpu_enables_ollama_vs_battery_apu_disables(self) -> None:
        rm = resource_manager.ResourceManager()
        ctrl = controller.status(repo_root=self.repo)
        ac_gpu_snap = {
            "memory": {"free_gb": 5.5},
            "power": {"power_source": "AC"},
            "gpu": {"available": True, "source": "nvml_inproc", "vram_free_mb": 4096},
            "workload": {"interactive_heavy_active": False},
        }
        res_ac = rm.evaluate_ollama_eligibility(controller_status=ctrl, snapshot=ac_gpu_snap)
        self.assertTrue(res_ac["allowed"])
        self.assertEqual(res_ac["reason"], "ollama_eligible")

        bat_snap = {**ac_gpu_snap, "power": {"power_source": "battery"}}
        res_bat = rm.evaluate_ollama_eligibility(controller_status=ctrl, snapshot=bat_snap)
        self.assertFalse(res_bat["allowed"])
        self.assertIn("power_not_ac", res_bat["reason"])

        apu_snap = {**ac_gpu_snap, "gpu": {"available": False, "source": "ollama_ps_fallback", "vram_free_mb": None}}
        res_apu = rm.evaluate_ollama_eligibility(controller_status=ctrl, snapshot=apu_snap)
        self.assertFalse(res_apu["allowed"])
        self.assertEqual(res_apu["reason"], "no_nvidia_gpu")

    def test_manual_toggles_3d_design_mode_disable_ollama_immediately(self) -> None:
        rm = resource_manager.ResourceManager()
        ac_gpu_snap = {
            "memory": {"free_gb": 6.0},
            "power": {"power_source": "AC"},
            "gpu": {"available": True, "source": "nvml_inproc", "vram_free_mb": 4096},
            "workload": {"interactive_heavy_active": False},
            "pressure_mode": "NORMAL",
        }
        ctrl_3d = controller.configure({"scope": "global", "design_3d_mode": True}, self.repo)
        self.assertFalse(ctrl_3d["ollama_manual_allowed"])
        elig = rm.evaluate_ollama_eligibility(controller_status=ctrl_3d, snapshot=ac_gpu_snap)
        self.assertFalse(elig["allowed"])
        self.assertEqual(elig["reason"], "design_3d_or_harness_paused")
        adm = rm.admit_task("local_llm", snapshot=ac_gpu_snap, controller_status=ctrl_3d)
        self.assertFalse(adm["admitted"])

        ctrl_off = controller.configure({"scope": "global", "design_3d_mode": False, "ollama_enabled": False}, self.repo)
        self.assertFalse(ctrl_off["ollama_manual_allowed"])
        elig_off = rm.evaluate_ollama_eligibility(controller_status=ctrl_off, snapshot=ac_gpu_snap)
        self.assertFalse(elig_off["allowed"])
        self.assertEqual(elig_off["reason"], "ollama_manual_toggle_off")

    def test_cloud_task_admitted_with_low_ram_under_260gb(self) -> None:
        rm = resource_manager.ResourceManager()
        low_ram_snap = {
            "memory": {"free_gb": 1.15},
            "power": {"power_source": "battery"},
            "gpu": {"available": False, "vram_free_mb": None},
            "workload": {"interactive_heavy_active": True},
            "pressure_mode": "CRITICAL",
        }
        cloud_adm = rm.admit_task("cloud_task", snapshot=low_ram_snap)
        self.assertTrue(cloud_adm["admitted"])
        self.assertEqual(cloud_adm["action"], "RUN")
        # battery / interactive_heavy_active=True still blocks local_llm, NOT via RAM floor
        local_adm = rm.admit_task("local_llm", snapshot=low_ram_snap)
        self.assertFalse(local_adm["admitted"])
        self.assertEqual(local_adm["reason"], "battery_conservation_policy")

        # Very low RAM (0.10 GB / 0.50 GB) NEVER blocks cloud_task or local_llm when AC+GPU+toggles are enabled
        ctrl = controller.status(repo_root=self.repo)
        for free_gb in (0.10, 0.50):
            very_low_ac_gpu = {
                "memory": {"free_gb": free_gb},
                "power": {"power_source": "AC"},
                "gpu": {"available": True, "source": "nvml_inproc", "vram_free_mb": 4096},
                "workload": {"interactive_heavy_active": False},
                "pressure_mode": "CRITICAL",
            }
            self.assertTrue(rm.admit_task("cloud_task", snapshot=very_low_ac_gpu)["admitted"])
            elig = rm.evaluate_ollama_eligibility(controller_status=ctrl, snapshot=very_low_ac_gpu)
            self.assertTrue(elig["allowed"], f"Expected allowed at {free_gb} GB, got {elig}")
            self.assertEqual(elig["free_ram_gb"], free_gb)
            self.assertTrue(rm.admit_task("local_llm", snapshot=very_low_ac_gpu, controller_status=ctrl)["admitted"])

        now = time.time()
        pools_snap = {
            "memory": {"free_ram_gb": 1.15},
            "pools": {
                "CPU": {"available": True, "windows": []},
                "Ollama_Local": {"available": False, "installed_models": []},
                "AGY_Gemini": {
                    "available": True,
                    "windows": [
                        {"window": "5h", "remaining": 0.60, "hours_to_reset": 2.0, "reset_at": now + 7200, "floor": 0.05},
                        {"window": "7d", "remaining": 0.50, "hours_to_reset": 72.0, "reset_at": now + 259200, "floor": 0.10},
                    ],
                },
                "AGY_Claude_GPT": {
                    "available": True,
                    "windows": [
                        {"window": "5h", "remaining": 0.90, "hours_to_reset": 4.0, "reset_at": now + 14400, "floor": 0.05},
                        {"window": "7d", "remaining": 0.85, "hours_to_reset": 96.0, "reset_at": now + 345600, "floor": 0.10},
                    ],
                },
                "Codex_OpenAI": {"available": False, "windows": []},
            },
        }
        lvl0 = brujula_router.route_by_complexity(0, pools_snapshot=pools_snap, rm=rm)
        self.assertEqual(lvl0["selected"]["model_id"], "cpu-deterministic")
        lvl2 = brujula_router.route_by_complexity(2, pools_snapshot=pools_snap, rm=rm)
        self.assertEqual(lvl2["selected"]["quota_pool"], "AGY_Claude_GPT")


class TestPhase2AStrictQuotaAndHandoff(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="test_phase2a_state_")
        self.db_path = Path(self.temp.name) / "factory_state.sqlite3"
        self.db_patch = mock.patch.dict("os.environ", {"BRUJULA_FACTORY_DB": str(self.db_path)})
        self.db_patch.start()

    def tearDown(self) -> None:
        self.db_patch.stop()
        self.temp.cleanup()

    def test_missing_null_unknown_quota_never_equals_100_percent(self) -> None:
        with self.assertRaises(ValueError):
            quota_status.parse_usage(json.dumps({
                "status": "SUCCESS",
                "command": {"data": {"groups": [{"name": "Gemini Models", "buckets": [
                    {"window": "5h", "remaining_fraction": None, "reset_time": "2099-01-01T00:00:00Z"},
                ]}]}},
            }))

        with self.assertRaises(ValueError):
            codex_quota.parse_limits({"rateLimits": {"limitId": "codex", "primary": {"windowDurationMins": 300, "usedPercent": None, "resetsAt": 4102444800}}})

        now = 1_800_000_000.0
        agy_null = brujula_router.parse_agy_quota(json.dumps({
            "status": "SUCCESS",
            "command": {"data": {"groups": [{"name": "Gemini Models", "buckets": [
                {"window": "5h", "remaining_fraction": None, "reset_time": now + 3600},
                {"window": "weekly", "remaining_fraction": 0.8, "reset_time": now + 86400},
            ]}]}},
        }), now_ts=now)
        self.assertFalse(agy_null["AGY_Gemini"]["available"])

        codex_partial = brujula_router.parse_codex_live_rate_limits({
            "rateLimits": {"limitId": "codex", "primary": {"windowDurationMins": 300, "usedPercent": 10, "resetsAt": now + 3600}}
        }, now_ts=now)
        self.assertFalse(codex_partial["available"])
        self.assertIsNone(brujula_router.pool_combined_useful_quota({"available": True, "windows": [{"window": "5h", "remaining": None}]}))

    def test_dynamic_reserve_threshold_triggers_handoff_and_failover(self) -> None:
        self.assertAlmostEqual(brujula_router.dynamic_reserve_threshold("light"), 0.08)
        self.assertAlmostEqual(brujula_router.dynamic_reserve_threshold("medium"), 0.10)
        self.assertAlmostEqual(brujula_router.dynamic_reserve_threshold("complex"), 0.15)

        now = time.time()
        codex_low = {
            "available": True,
            "windows": [
                {"window": "5h", "remaining": 0.12, "hours_to_reset": 1.0, "reset_at": now + 3600, "floor": 0.05},
                {"window": "7d", "remaining": 0.50, "hours_to_reset": 72.0, "reset_at": now + 259200, "floor": 0.10},
            ],
        }
        check = brujula_router.check_reserve_threshold(codex_low, task_weight="complex")
        self.assertTrue(check["crossed"])

        run = brujula_state.create_run("JZ-2A-FAILOVER", self.temp.name)
        snap = {
            "memory": {"free_ram_gb": 1.50},
            "pools": {
                "CPU": {"available": True, "windows": []},
                "Ollama_Local": {"available": False, "installed_models": []},
                "Codex_OpenAI": codex_low,
                "AGY_Gemini": {
                    "available": True,
                    "windows": [
                        {"window": "5h", "remaining": 0.75, "hours_to_reset": 2.0, "reset_at": now + 7200, "floor": 0.05},
                        {"window": "7d", "remaining": 0.70, "hours_to_reset": 80.0, "reset_at": now + 288000, "floor": 0.10},
                    ],
                },
                "AGY_Claude_GPT": {"available": False, "windows": []},
            },
        }
        res = brujula_factory.handle_provider_interruption_and_handoff(
            run["run_id"],
            current_provider="Codex_OpenAI",
            reason=check["reason"],
            task_weight="complex",
            complexity_level=2,
            pools_snapshot=snap,
            completed_effects=["edit:resource_manager.py"],
            shared_context_refs={"brain": "brain.sqlite3", "checkpoint": "S6"},
            db_path=self.db_path,
            now_ts=now,
        )
        self.assertEqual(res["status"], "HANDOFF_REASSIGNED")
        self.assertFalse(res["paused"])
        self.assertEqual(res["to_provider"], "AGY_Gemini")
        self.assertEqual(res["handoff"]["completed_effects"], ["edit:resource_manager.py"])
        self.assertEqual(res["handoff"]["shared_context_refs"]["brain"], "brain.sqlite3")

    def test_governed_pause_and_auto_resume_when_all_pools_exhausted(self) -> None:
        now = 1_800_000_000.0
        run = brujula_state.create_run("JZ-2A-PAUSE", self.temp.name)
        exhausted_snap = {
            "memory": {"free_ram_gb": 1.50},
            "pools": {
                "CPU": {"available": True, "windows": []},
                "Ollama_Local": {"available": False, "installed_models": []},
                "Codex_OpenAI": {"available": False, "windows": [{"window": "5h", "remaining": 0.02, "reset_at": now + 1800, "hours_to_reset": 0.5, "floor": 0.05}]},
                "AGY_Gemini": {"available": False, "windows": [{"window": "5h", "remaining": 0.01, "reset_at": now + 3600, "hours_to_reset": 1.0, "floor": 0.05}]},
                "AGY_Claude_GPT": {"available": False, "windows": []},
            },
        }
        paused = brujula_factory.handle_provider_interruption_and_handoff(
            run["run_id"],
            current_provider="Codex_OpenAI",
            reason="all_pools_exhausted",
            pools_snapshot=exhausted_snap,
            db_path=self.db_path,
            now_ts=now,
        )
        self.assertEqual(paused["status"], "GOVERNED_PAUSE")
        self.assertTrue(paused["paused"])
        self.assertTrue(paused["automatic_resume"])
        self.assertEqual(paused["resume_at_epoch"], now + 1800)

        # Run is NOT failed/killed
        persisted = brujula_state.get_run(run["run_id"], db_path=self.db_path)
        self.assertNotEqual(persisted["state"], "S_COMPLETED")

        # Before reset -> not ready; after reset -> auto-resumable
        self.assertEqual(brujula_state.find_resumable_governed_pauses(db_path=self.db_path, now_ts=now + 600), [])
        ready = brujula_state.find_resumable_governed_pauses(db_path=self.db_path, now_ts=now + 1801)
        self.assertEqual(len(ready), 1)
        self.assertEqual(ready[0]["run_id"], run["run_id"])
        self.assertEqual(ready[0]["resume_reason"], "quota_reset_elapsed")

        # Closure requires all 5 gates
        not_ready = brujula_state.verify_closure_readiness({"codigo": True, "pruebas": True, "commit": True, "documentacion": False, "cierre": False})
        self.assertFalse(not_ready["ready"])
        self.assertEqual(not_ready["missing"], ["documentacion", "cierre"])


class TestPhase2CVisorControllerTogglesAndLowRam(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="test_phase2c_visor_")
        self.root = Path(self.temp.name)
        self.config = self.root / "controller_config.json"
        self.audit = self.root / "controller_audit.jsonl"
        self.cfg_patch = mock.patch.object(controller, "CONFIG_FILE", self.config)
        self.aud_patch = mock.patch.object(controller, "AUDIT_FILE", self.audit)
        self.cfg_patch.start()
        self.aud_patch.start()

    def tearDown(self) -> None:
        self.cfg_patch.stop()
        self.aud_patch.stop()
        self.temp.cleanup()

    def test_visor_http_toggles_persist_and_affect_real_eligibility(self) -> None:
        from http.server import ThreadingHTTPServer
        import threading
        import urllib.request
        import visor

        rm = resource_manager.ResourceManager()
        server = ThreadingHTTPServer(("127.0.0.1", 0), visor.Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def post_controller(payload: dict) -> dict:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/terreno/controller",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        def get_status() -> dict:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/terreno/status", timeout=5) as resp:
                return json.loads(resp.read().decode("utf-8"))

        with mock.patch.object(resource_manager, "get_manager", return_value=rm), \
             mock.patch.object(rm, "measure_memory", return_value={"free_gb": 0.10, "total_gb": 16.0, "used_pct": 99.0}), \
             mock.patch.object(rm, "measure_power", return_value={"power_source": "AC", "battery_pct": 100}), \
             mock.patch.object(rm, "measure_gpu", return_value={"available": True, "source": "nvml_inproc", "vram_free_mb": 4096}), \
             mock.patch.object(rm, "detect_interactive_workload", return_value={"interactive_heavy_active": False, "active_heavy_exes": []}), \
             mock.patch.object(rm, "unload_idle_ollama_models", return_value=[{"model": "qwen2.5:3b", "unloaded": True}]) as unload_mock:

            # 1. Baseline: AC + GPU + 0.10 GB RAM -> Ollama eligible
            st0 = get_status()
            self.assertTrue(st0["resources"]["ollama_eligibility"]["allowed"])

            # 2. Harness paused -> persists and blocks Ollama
            r_pause = post_controller({"scope": "global", "harness_paused": True})
            self.assertTrue(r_pause["controller"]["toggles"]["harness_paused"])
            self.assertFalse(r_pause["ollama_eligibility"]["allowed"])
            self.assertEqual(r_pause["ollama_eligibility"]["reason"], "design_3d_or_harness_paused")
            self.assertTrue(get_status()["controller"]["toggles"]["harness_paused"])
            post_controller({"scope": "global", "harness_paused": False})

            # 3. Soft Harness OFF -> persists and reflects in effective_mode
            r_soft = post_controller({"scope": "global", "soft_enabled": False})
            self.assertFalse(r_soft["controller"]["requested"]["soft_enabled"])
            self.assertFalse(get_status()["controller"]["effective"]["soft_enabled"])
            post_controller({"scope": "global", "soft_enabled": True})

            # 4. Hard Harness ON -> persists requested=True while JZ-062 keeps effective=False
            r_hard = post_controller({"scope": "global", "hard_enabled": True})
            self.assertTrue(r_hard["controller"]["requested"]["hard_enabled"])
            self.assertFalse(r_hard["controller"]["effective"]["hard_enabled"])
            self.assertTrue(get_status()["controller"]["requested"]["hard_enabled"])
            post_controller({"scope": "global", "hard_enabled": False})

            # 5. Ollama local OFF -> persists and blocks eligibility
            r_ol = post_controller({"scope": "global", "ollama_enabled": False})
            self.assertFalse(r_ol["controller"]["toggles"]["ollama_enabled"])
            self.assertFalse(r_ol["ollama_eligibility"]["allowed"])
            self.assertEqual(r_ol["ollama_eligibility"]["reason"], "ollama_manual_toggle_off")
            post_controller({"scope": "global", "ollama_enabled": True})

            # 6. Modo Diseño 3D ON -> persists, releases local Ollama, and blocks eligibility
            r_3d = post_controller({"scope": "global", "design_3d_mode": True})
            self.assertTrue(r_3d["controller"]["toggles"]["design_3d_mode"])
            self.assertFalse(r_3d["ollama_eligibility"]["allowed"])
            self.assertEqual(r_3d["ollama_eligibility"]["reason"], "design_3d_or_harness_paused")
            self.assertGreaterEqual(unload_mock.call_count, 1)
            self.assertTrue(get_status()["controller"]["toggles"]["design_3d_mode"])

            # 7. Modo Diseño 3D OFF -> restores eligibility even at 0.10 GB RAM
            r_restore = post_controller({"scope": "global", "design_3d_mode": False})
            self.assertTrue(r_restore["ollama_eligibility"]["allowed"])


if __name__ == "__main__":
    unittest.main()
