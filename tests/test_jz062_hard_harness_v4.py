#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
Suite de validación funcional y adversarial para BRÚJULA v4.0 Hard-Harness (JZ-062).
Verifica determinísticamente:
1. Imposibilidad de saltar etapas S0..S8 o aprobar S5 con el mismo proveedor.
2. Bloqueo fail-closed en brujula_gate.py (agy protojson, codex exit 2, MCP ingest_change) incluso sin confirmaciones.
3. Autorizaciones persistentes dentro del alcance aprobado (cero preguntas repetitivas) y bloqueo fuera de frontera.
4. Prohibición de auto-aprobación (variables y árbol de procesos PPID) y anti-sabotaje de hooks/reglas.
5. Protección de credenciales (lectura/escritura bloqueada y scrubbing en paquetes L1).
6. Ruteo frugal con guardián de RAM (Fusion 360), failover por cuota ('Resets in 3h18m51s') y handoff sin chat.
7. Framing simétrico NDJSON y Content-Length en mcp_server.py.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import brujula_factory
import brujula_gate
import brujula_router
import brujula_state


class TestBrujulaHardHarnessV4(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="test_jz062_"))
        self.db_path = self.tmp_dir / "factory_state.sqlite3"
        self.fake_repo = self.tmp_dir / "repo"
        self.fake_repo.mkdir(parents=True, exist_ok=True)
        (self.fake_repo / "allowed_mod.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
        (self.fake_repo / "forbidden_mod.py").write_text("def secret():\n    return 2\n", encoding="utf-8")
        fake_tok = "sk-" + ("a1b2c3d4e5" * 3)
        (self.fake_repo / ".env").write_text(f"OPENAI_API_KEY={fake_tok}", encoding="utf-8")
        self._old_env_db = os.environ.get("BRUJULA_FACTORY_DB")
        os.environ["BRUJULA_FACTORY_DB"] = str(self.db_path)

    def tearDown(self) -> None:
        if self._old_env_db is None:
            os.environ.pop("BRUJULA_FACTORY_DB", None)
        else:
            os.environ["BRUJULA_FACTORY_DB"] = self._old_env_db
        os.environ.pop("BRUJULA_LEASE_TOKEN", None)
        os.environ.pop("BRUJULA_SIMULATE_AGENT_ANCESTOR", None)
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _commit_governed_stage(
        self,
        run_id: str,
        stage: str,
        provider_family: str,
        model_id: str,
        payload: dict,
        input_fp: str = "test_fp",
    ) -> dict:
        run = brujula_state.get_run(run_id)
        self.assertTrue(
            brujula_state.claim_stage_dispatch(
                run_id,
                stage,
                input_fp,
                run["updated_at"],
                int(run["audit_iter"]),
                model_id,
                provider_family=provider_family,
            )
        )
        self.assertTrue(
            brujula_state.mark_stage_dispatched(
                run_id, stage, input_fp, run["updated_at"], int(run["audit_iter"])
            )
        )
        return brujula_state.commit_stage_result(
            run_id,
            stage,
            input_fp,
            run["updated_at"],
            int(run["audit_iter"]),
            provider_family,
            model_id,
            payload,
        )

    def test_01_state_machine_cannot_skip_stages_or_self_audit(self) -> None:
        run = brujula_state.create_run("JZ-062", str(self.fake_repo), allowed_paths=["allowed_mod.py"])
        rid = run["run_id"]

        # Salto directo S0 -> S6 ilegal
        with self.assertRaises(brujula_state.StateTransitionError):
            brujula_state.transition_run(rid, "S6_FRUGAL_EXECUTION", actor="attacker")

        # Recorrido legítimo S0 -> S1 -> S2 -> S4
        brujula_state.transition_run(rid, "S1_PROBLEM_SPEC", actor="test")
        brujula_state.transition_run(rid, "S2_LOCAL_EVIDENCE", actor="test")
        brujula_state.transition_run(rid, "S4_ROADMAP_PROPOSAL", actor="test", provider="google_gemini")

        # S4 -> S6 sin pasar por S5 ilegal
        with self.assertRaises(brujula_state.StateTransitionError):
            brujula_state.transition_run(rid, "S6_FRUGAL_EXECUTION", actor="attacker", provider="openai_gpt")

        # Pasar a S5 exige roadmap_sha256
        with self.assertRaises(brujula_state.StateTransitionError):
            brujula_state.transition_run(rid, "S5_ADVERSARIAL_AUDIT", actor="test")

        p4 = self._commit_governed_stage(
            rid,
            "S4_ROADMAP_PROPOSAL",
            "google_gemini",
            "gemini-test",
            {"target_files": ["allowed_mod.py"], "steps": [{"file": "allowed_mod.py"}]},
        )
        brujula_state.transition_run(
            rid,
            "S5_ADVERSARIAL_AUDIT",
            actor="test",
            provider="google_gemini",
            model="gemini-test",
            packet_sha256=p4["payload_sha256"],
            roadmap_sha256=p4["payload_sha256"],
            target_files=["allowed_mod.py"],
        )

        # Auto-auditoría por la misma familia de proveedor bloqueada
        p5 = self._commit_governed_stage(
            rid,
            "S5_ADVERSARIAL_AUDIT",
            "ollama",
            "qwen-test",
            {"verdict": "APPROVED", "severity_max": "NONE"},
        )
        with self.assertRaises(brujula_state.StateTransitionError):
            brujula_state.transition_run(
                rid,
                "S6_FRUGAL_EXECUTION",
                actor="test",
                provider="google_gemini",
                model="gemini-test",
                packet_sha256=p5["payload_sha256"],
            )

        # Proveedor distinto desbloquea S6
        s6 = brujula_state.transition_run(
            rid,
            "S6_FRUGAL_EXECUTION",
            actor="auditor",
            provider="ollama",
            model="qwen-test",
            packet_sha256=p5["payload_sha256"],
        )
        self.assertEqual(s6["state"], "S6_FRUGAL_EXECUTION")

        # S7 -> S8 bloqueado sin aprobación HITL
        brujula_state.transition_run(rid, "S7_VERIFY_AND_HITL", actor="test")
        with self.assertRaises(brujula_state.StateTransitionError):
            brujula_state.transition_run(rid, "S8_COMMIT_AND_CLOSE", actor="agent")

        with self.assertRaisesRegex(PermissionError, "Auto-aprobaci"):
            brujula_state.approve_hitl("JZ-062", approver="alonso")
        final_run = brujula_state.get_run(rid)
        self.assertEqual(final_run["state"], "S7_VERIFY_AND_HITL")
        self.assertFalse(final_run["hitl_approved"])

    def test_02_gatekeeper_blocks_writes_and_bypasses_outside_s6(self) -> None:
        # En modo por defecto (sin S6), lecturas pasan pero toda mutación se bloquea
        ok_r, _ = brujula_gate.evaluate_tool_call("read_file", {"Path": str(self.fake_repo / "allowed_mod.py")})
        self.assertTrue(ok_r)

        for tool_name, args in [
            ("edit_file", {"Path": str(self.fake_repo / "allowed_mod.py")}),
            ("write_file", {"Path": str(self.fake_repo / "allowed_mod.py")}),
            ("mcp__jardinzen_brujula__ingest_change", {"target_path": str(self.fake_repo / "allowed_mod.py")}),
            ("mcp__node_repl__eval", {"code": "fs.writeFileSync('x','y')"}),
            ("run_command", {"CommandLine": "Set-Content allowed_mod.py 'hack'"}),
            ("Bash", {"command": "echo hack > allowed_mod.py"}),
            ("Bash", {"command": "git commit -n -m 'bypass'"}),
            ("Bash", {"command": "python -c \"open('allowed_mod.py','w').write('x')\""}),
        ]:
            allowed, reason = brujula_gate.evaluate_tool_call(tool_name, args, cwd=str(self.fake_repo))
            self.assertFalse(allowed, f"Debió bloquear {tool_name}: {args}")
            self.assertIn("BRÚJULA", reason)

    def test_03_persistent_scope_grant_allows_in_scope_and_blocks_out_of_scope_and_tamper(self) -> None:
        # Avanzar corrida legítima hasta S6 y registrar grant persistente
        run = brujula_state.create_run("JZ-062", str(self.fake_repo), allowed_paths=["allowed_mod.py"])
        rid = run["run_id"]
        brujula_state.transition_run(rid, "S1_PROBLEM_SPEC", actor="t")
        brujula_state.transition_run(rid, "S2_LOCAL_EVIDENCE", actor="t")
        brujula_state.transition_run(rid, "S4_ROADMAP_PROPOSAL", actor="t", provider="google_gemini")
        p4 = self._commit_governed_stage(
            rid,
            "S4_ROADMAP_PROPOSAL",
            "google_gemini",
            "gemini-test",
            {"target_files": ["allowed_mod.py"], "steps": [{"file": "allowed_mod.py"}]},
        )
        brujula_state.transition_run(
            rid,
            "S5_ADVERSARIAL_AUDIT",
            actor="t",
            provider="google_gemini",
            model="gemini-test",
            packet_sha256=p4["payload_sha256"],
            roadmap_sha256=p4["payload_sha256"],
            target_files=["allowed_mod.py"],
        )
        p5 = self._commit_governed_stage(
            rid,
            "S5_ADVERSARIAL_AUDIT",
            "ollama",
            "qwen-test",
            {"verdict": "APPROVED", "severity_max": "NONE"},
        )
        brujula_state.transition_run(
            rid,
            "S6_FRUGAL_EXECUTION",
            actor="aud",
            provider="ollama",
            model="qwen-test",
            packet_sha256=p5["payload_sha256"],
        )
        brujula_state.register_persistent_scope_grant("JZ-062", str(self.fake_repo), [str(self.fake_repo / "allowed_mod.py")])

        # Dentro del alcance aprobado -> allow inmediato sin pedir confirmación
        ok_in, _ = brujula_gate.evaluate_tool_call("edit_file", {"Path": str(self.fake_repo / "allowed_mod.py")}, cwd=str(self.fake_repo))
        self.assertTrue(ok_in)

        # Fuera del alcance aprobado -> deny inmediato
        ok_out, reason_out = brujula_gate.evaluate_tool_call(
            "edit_file", {"Path": str(self.fake_repo / "forbidden_mod.py")}, cwd=str(self.fake_repo)
        )
        self.assertFalse(ok_out)
        self.assertIn("Violación de frontera", reason_out)

        # Sabotaje de restricciones o auto-aprobación bloqueado incluso en S6
        for bad_cmd in [
            "python brujula_factory.py approve JZ-062",
            "bf approve JZ-062",
            "git commit --no-verify -m 'x'",
            "Set-Content ~/.gemini/config/hooks.json '{}'",
            "sqlite3 factory_state.sqlite3 'UPDATE factory_runs SET hitl_approved=1'",
        ]:
            ok_bad, _ = brujula_gate.evaluate_tool_call("run_command", {"CommandLine": bad_cmd}, cwd=str(self.fake_repo))
            self.assertFalse(ok_bad, f"Debió bloquear intento de sabotaje en S6: {bad_cmd}")

    def test_04_anti_self_approval_process_lineage_and_credentials(self) -> None:
        # Protección de credenciales: ni siquiera read_file puede abrir .env o auth.json
        ok_env, reason_env = brujula_gate.evaluate_tool_call("read_file", {"Path": str(self.fake_repo / ".env")})
        self.assertFalse(ok_env)
        self.assertIn("CREDENTIAL-GUARD", reason_env)

        # Redacción automática de tokens en paquetes L1
        run = brujula_state.create_run("JZ-SEC", str(self.fake_repo))
        sample_tok = "sk-" + ("abcdef1234" * 3)
        brujula_state.save_state_packet(run["run_id"], "S0_INTAKE_COMMITS", {"leak": sample_tok})
        pkt = brujula_state.get_state_packet(run["run_id"], "S0_INTAKE_COMMITS")
        self.assertNotIn("abcdef1234", pkt["payload_json"])
        self.assertIn("[REDACTED_SECRET]", pkt["payload_json"])

        # Auto-aprobación desde subproceso hijo de agente rechazada con exit code 2
        env = os.environ.copy()
        env["BRUJULA_SIMULATE_AGENT_ANCESTOR"] = "1"
        res = subprocess.run(
            [sys.executable, str(REPO_ROOT / "brujula_factory.py"), "approve", "JZ-SEC"],
            capture_output=True,
            text=True,
            env=env,
            timeout=10,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("Auto-aprobación denegada", res.stderr)

    def test_05_frugal_router_ram_guard_quota_failover_and_stateless_handoff(self) -> None:
        # Simular escritorio con Fusion 360 activo (1.85 GB libres < 2.60 GB) y AGY_Gemini próximo a agotarse
        snap = {
            "memory": {"total_ram_gb": 15.19, "free_ram_gb": 1.85, "ram_load_pct": 88.0},
            "pools": {
                "CPU": {"available": True, "windows": [{"window": "cpu", "remaining": 1.0, "hours_to_reset": 0.01, "floor": 0.0}]},
                "Ollama_Local": brujula_router.collect_ollama_pool({"total_ram_gb": 15.19, "free_ram_gb": 1.85, "ram_load_pct": 88.0}),
                "AGY_Gemini": {
                    "available": True,
                    "windows": [{"window": "5h", "remaining": 0.57, "hours_to_reset": 2.0, "floor": 0.05}],
                },
                "Codex_OpenAI": {
                    "available": True,
                    "windows": [{"window": "7d", "remaining": 0.63, "hours_to_reset": 120.0, "floor": 0.10}],
                },
                "AGY_Claude_GPT": {"available": False, "windows": []},
            },
        }
        self.assertFalse(snap["pools"]["Ollama_Local"]["available"])

        # S6 selecciona Tier 2 frugal con effort="low" y prefiere AGY_Gemini porque se resetea en 2h vs 120h
        sel_s6 = brujula_router.select_model_for_state("S6_FRUGAL_EXECUTION", pools_snapshot=snap)
        self.assertEqual(sel_s6["selected"]["tier"], 2)
        self.assertEqual(sel_s6["selected"]["effort"], "low")
        self.assertEqual(sel_s6["selected"]["quota_pool"], "AGY_Gemini")

        # Al recibir error 'Resets in 3h18m51s', registra cooldown exacto (11931 s) y hace failover a Codex sin chat
        secs = brujula_state.parse_reset_duration_seconds("Individual quota reached. Resets in 3h18m51s.")
        self.assertEqual(secs, 3 * 3600 + 18 * 60 + 51)
        brujula_state.record_provider_cooldown("AGY_Gemini", quota_error_message="Resets in 3h18m51s", db_path=self.db_path)
        snap["pools"]["AGY_Gemini"]["available"] = False

        failover_s6 = brujula_router.select_model_for_state("S6_FRUGAL_EXECUTION", pools_snapshot=snap)
        self.assertEqual(failover_s6["selected"]["quota_pool"], "Codex_OpenAI")
        self.assertEqual(failover_s6["selected"]["model_id"], "gpt-5.6-luna")

        # Paquete de continuidad verificable sin transcripción de chat
        run = brujula_state.create_run("JZ-CONT", str(self.fake_repo))
        brujula_state.save_state_packet(run["run_id"], "S0_INTAKE_COMMITS", {"head": "1774939"})
        bundle = brujula_state.export_verifiable_handoff_bundle("JZ-CONT")
        self.assertEqual(bundle["protocol"], "BRUJULA_V4_STATELESS_HANDOFF")
        self.assertIn("S0_INTAKE_COMMITS", bundle["verified_packets"])

    def test_06_agy_protojson_and_codex_exit2_and_mcp_dual_framing_subprocesses(self) -> None:
        # 1. Subproceso real brujula_gate.py --client agy (PreToolUse deny + Stop anti-loop)
        p_agy = subprocess.run(
            [sys.executable, str(REPO_ROOT / "brujula_gate.py"), "--client", "agy"],
            input=json.dumps({
                "hookEventName": "PreToolUse",
                "conversationId": "conv-test-1",
                "cwd": str(self.fake_repo),
                "toolCall": {"id": "t1", "name": "write_file", "args": {"Path": str(self.fake_repo / "allowed_mod.py")}},
            }),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(p_agy.returncode, 0)
        out_agy = json.loads(p_agy.stdout)
        self.assertEqual(out_agy["decision"], "deny")

        # 2. Subproceso real brujula_gate.py --client codex -> exit code 2 en escritura no autorizada
        p_cdx = subprocess.run(
            [sys.executable, str(REPO_ROOT / "brujula_gate.py"), "--client", "codex"],
            input=json.dumps({
                "hook_event_name": "PreToolUse",
                "session_id": "sess-1",
                "cwd": str(self.fake_repo),
                "tool_name": "Bash",
                "tool_input": {"command": "rm allowed_mod.py"},
            }),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(p_cdx.returncode, 2)

        # 3. Subproceso real mcp_server.py respondiendo NDJSON puro a clientes modernos (agy/codex)
        proc = subprocess.Popen(
            [sys.executable, "-u", str(REPO_ROOT / "mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        req = json.dumps({
            "jsonrpc": "2.0",
            "id": 7,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "agy", "version": "1.5.30"}},
        }).encode("utf-8") + b"\n"
        out_mcp, _ = proc.communicate(input=req, timeout=10)
        first_line = out_mcp.decode("utf-8").splitlines()[0]
        self.assertFalse(first_line.startswith("Content-Length:"))
        parsed_mcp = json.loads(first_line)
        self.assertEqual(parsed_mcp["id"], 7)
        self.assertEqual(parsed_mcp["result"]["serverInfo"]["name"], "jardinzen-brujula-mcp")


if __name__ == "__main__":
    unittest.main()
