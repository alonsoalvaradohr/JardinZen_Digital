#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Regression tests for generic Windows CLI-shim launch and governed S4 recovery."""
from __future__ import annotations

import json
from contextlib import closing
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import brujula_factory
import brujula_router
import brujula_state


class TestWindowsProviderLaunch(unittest.TestCase):
    def test_provider_probe_requires_codex_launch_and_recognizes_ollama_service(self) -> None:
        with mock.patch.object(brujula_router, "resolve_provider_binary", return_value=r"C:\\codex.cmd"), \
             mock.patch.object(brujula_router.win_process, "run_silent", return_value=SimpleNamespace(returncode=127)):
            codex = brujula_router.probe_provider_status("codex")
        self.assertEqual(codex["status"], "LAUNCH_UNAVAILABLE")

        with mock.patch.object(brujula_router, "resolve_provider_binary", return_value=None), \
             mock.patch.object(brujula_router, "collect_ollama_pool", return_value={
                 "available": True, "reason": "ok", "installed_models": ["qwen2.5:3b"]
             }):
            ollama = brujula_router.probe_provider_status("ollama")
        self.assertEqual(ollama["status"], "AVAILABLE")
        self.assertIsNone(ollama["binary"])
        self.assertEqual(ollama["transport"], "http")

    def test_cmd_shim_uses_cmd_without_shell_interpolation(self) -> None:
        shim = r"C:\Program Files\Provider\provider.CMD"
        with tempfile.TemporaryDirectory() as temp_dir:
            args_file = Path(temp_dir) / "provider args.json"
            env = {}
            with mock.patch.object(brujula_factory.shutil, "which", side_effect=[shim, r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"]):
                command = brujula_factory.build_cli_command(
                    ["provider", "--prompt", "text & echo inert", "--schema", r"C:\temp dir\schema.json"],
                    windows=True,
                    arguments_file=args_file,
                    env=env,
                )
            self.assertIn("-EncodedCommand", command)
            self.assertEqual(len(command), 5)
            self.assertNotIn("text & echo inert", command)
            self.assertEqual(env["BRUJULA_PROVIDER_ARGUMENTS_FILE"], str(args_file))
            self.assertEqual(json.loads(args_file.read_text(encoding="utf-8")), {
                "executable": shim,
                "arguments": ["--prompt", "text & echo inert", "--schema", r"C:\temp dir\schema.json"],
            })

    def test_missing_cmd_shim_fails_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            missing_shim = str(Path(temp_dir) / "missing provider.cmd")
            powershell = shutil.which("powershell.exe")
            self.assertIsNotNone(powershell)
            env = os.environ.copy()
            with mock.patch.object(brujula_factory.shutil, "which", side_effect=[missing_shim, powershell]):
                command = brujula_factory.build_cli_command(
                    ["provider", "--version"],
                    arguments_file=Path(temp_dir) / "provider_args.json",
                    env=env,
                )
            result = subprocess.run(command, capture_output=True, text=True, timeout=10, env=env)
            self.assertNotEqual(result.returncode, 0)

    def test_missing_provider_is_reported_before_process_creation(self) -> None:
        with mock.patch.object(brujula_factory.shutil, "which", return_value=None):
            with self.assertRaisesRegex(FileNotFoundError, "provider"):
                brujula_factory.build_cli_command(["provider", "--version"], windows=True)

    @unittest.skipUnless(os.name == "nt", "Windows command shim integration")
    def test_installed_codex_cmd_version_launches(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            command = brujula_factory.build_cli_command(
                ["codex", "--version"],
                arguments_file=Path(temp_dir) / "provider_args.json",
                env=(env := os.environ.copy()),
            )
            result = subprocess.run(command, capture_output=True, text=True, timeout=10, env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("codex-cli", result.stdout.lower())


class TestGovernedS4Resume(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="test_jz068_resume_"))
        self.db = self.tmp / "factory_state.sqlite3"
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self._old_db = os.environ.get("BRUJULA_FACTORY_DB")
        os.environ["BRUJULA_FACTORY_DB"] = str(self.db)

    def tearDown(self) -> None:
        if self._old_db is None:
            os.environ.pop("BRUJULA_FACTORY_DB", None)
        else:
            os.environ["BRUJULA_FACTORY_DB"] = self._old_db
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_s4_run(self) -> str:
        run = brujula_state.create_run("JZ-068-TEST", str(self.repo), allowed_paths=["docs/ticket.md"])
        run_id = run["run_id"]
        brujula_state.save_state_packet(run_id, "S0_INTAKE_COMMITS", {"head_sha": "test"})
        brujula_state.transition_run(run_id, "S1_PROBLEM_SPEC", actor="test")
        brujula_state.save_state_packet(run_id, "S1_PROBLEM_SPEC", {"allowed_paths": ["docs/ticket.md"]})
        brujula_state.transition_run(run_id, "S2_LOCAL_EVIDENCE", actor="test")
        brujula_state.save_state_packet(run_id, "S2_LOCAL_EVIDENCE", {"evidence": "local"})
        brujula_state.transition_run(run_id, "S4_ROADMAP_PROPOSAL", actor="test")
        return run_id

    def test_s2_records_bounded_source_window_and_worktree_provenance(self) -> None:
        source = self.repo / "classifier.py"
        lines = ["header = 1"]
        lines += [f"before_{i} = {i}" for i in range(1, 20)]
        lines += ["def classify(features):"] + [f"    classify_{i} = {i}" for i in range(1, 20)]
        lines += ["def analyze_array(frame):"] + [f"    analyze_{i} = {i}" for i in range(1, 20)]
        source.write_text("\n".join(lines) + "\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "add", "classifier.py"], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "baseline"], cwd=self.repo, check=True)
        source.write_text(source.read_text(encoding="utf-8").replace("header = 1", "header = 2"), encoding="utf-8")

        evidence = brujula_factory.run_s2_local_search(self.repo, "classify analyze_array", ["classifier.py"], db_path=self.db)
        self.assertEqual(len(evidence["cached_slices"]), 2)
        item = evidence["cached_slices"][0]
        self.assertEqual(item["path"], "classifier.py")
        self.assertTrue(item["worktree_status"].endswith("classifier.py"))
        self.assertIn("M", item["worktree_status"])
        self.assertTrue(item["head_blob"])
        self.assertEqual(len(item["slice_text"].splitlines()), 18)
        self.assertIn("def classify", "\n".join(item["slice_text"] for item in evidence["cached_slices"]))
        self.assertIn("def analyze_array", "\n".join(item["slice_text"] for item in evidence["cached_slices"]))

    def test_scope_revision_is_relative_audited_and_limited_to_s4(self) -> None:
        run_id = self.make_s4_run()
        result = brujula_state.revise_run_scope(run_id, ["services/VisionNode"], actor="explicit_resume")
        self.assertTrue(result["scope_revised"])
        self.assertEqual(result["run"]["state"], "S4_ROADMAP_PROPOSAL")
        self.assertEqual(result["run"]["allowed_paths"], ["docs/ticket.md", "services/VisionNode"])
        packet = brujula_state.get_state_packet(run_id, "S1_PROBLEM_SPEC")
        self.assertEqual(packet["payload"]["allowed_paths"], result["run"]["allowed_paths"])

        con = brujula_state.connect_factory_db()
        try:
            revision = con.execute("SELECT * FROM factory_scope_revisions WHERE run_id=?", (run_id,)).fetchone()
            self.assertIsNotNone(revision)
            self.assertEqual(json.loads(revision["revised_paths_json"]), result["run"]["allowed_paths"])
        finally:
            con.close()

        with self.assertRaises(ValueError):
            brujula_state.revise_run_scope(run_id, ["../outside"])
        brujula_state.transition_run(run_id, "S_HALTED_HITL", actor="test")
        with self.assertRaises(brujula_state.StateTransitionError):
            brujula_state.revise_run_scope(run_id, ["other"])

    def test_real_auditor_transport_failure_is_persisted_without_state_advance(self) -> None:
        run_id = self.make_s4_run()
        brujula_state.record_audit_provider_failure(run_id, "google_gemini", "gemini-high", "timeout", "provider response timeout", db_path=self.db)
        failures = brujula_state.get_audit_provider_failures(run_id, db_path=self.db)
        self.assertEqual(failures[0]["model_id"], "gemini-high")
        self.assertEqual(brujula_state.get_run(run_id, db_path=self.db)["state"], "S4_ROADMAP_PROPOSAL")

    def test_s5_routes_around_timed_out_model_without_lowering_audit_tier(self) -> None:
        with mock.patch.object(brujula_router, "score_model", return_value=1.0):
            result = brujula_router.select_model_for_state(
                "S5_ADVERSARIAL_AUDIT",
                exclude_provider_family="openai_gpt",
                exclude_model_ids=["gemini-4-carbon-high"],
                pools_snapshot={"memory": {}, "pools": {}},
            )
        self.assertEqual(result["selected"]["tier"], 4)
        self.assertNotEqual(result["selected"]["model_id"], "gemini-4-carbon-high")
        self.assertNotEqual(result["selected"]["provider_family"], "openai_gpt")

    def test_resume_reuses_existing_run_and_verified_packets(self) -> None:
        run_id = self.make_s4_run()
        evidence_dir = self.repo / "services" / "VisionNode" / "docs"
        evidence_dir.mkdir(parents=True)
        evidence_file = evidence_dir / "audit.md"
        evidence_file.write_text("Known source C:/Users/Example Name/private.jpg\n96 occupied; do not infer EMPTY.\n", encoding="utf-8")
        with mock.patch.object(brujula_factory, "_drive_s4_s5_loop", return_value=0) as drive:
            result = brujula_factory.cmd_resume(SimpleNamespace(
                run_id=run_id,
                allow=["services/VisionNode"],
                evidence_file=["services/VisionNode/docs/audit.md"],
            ))
        self.assertEqual(result, 0)
        drive.assert_called_once_with(run_id, self.repo.resolve(), refresh_quota=False)
        self.assertEqual(brujula_state.get_run(run_id)["state"], "S4_ROADMAP_PROPOSAL")
        s2 = brujula_state.get_state_packet(run_id, "S2_LOCAL_EVIDENCE")["payload"]
        supplemental = s2["supplemental_evidence"]
        self.assertEqual(supplemental["sources"][0]["path"], "services/VisionNode/docs/audit.md")
        self.assertNotIn("C:/Users/Example Name", supplemental["sources"][0]["content"])

    def test_large_evidence_is_hashed_with_bounded_excerpt(self) -> None:
        evidence_dir = self.repo / "services" / "VisionNode" / "docs"
        evidence_dir.mkdir(parents=True)
        source = evidence_dir / "long.md"
        source.write_text("fact\n" * 3_000, encoding="utf-8")
        run = brujula_state.create_run("JZ-068-TEST", str(self.repo), allowed_paths=["services/VisionNode"])
        evidence = brujula_factory.load_resume_evidence(
            self.repo,
            run,
            ["services/VisionNode/docs/long.md"],
        )
        item = evidence["sources"][0]
        self.assertEqual(item["byte_size"], source.stat().st_size)
        self.assertTrue(item["sha256"])
        self.assertIn("Excerpt truncated", item["content"])
        self.assertLess(len(item["content"]), 9_000)

    def test_resume_s5_retries_timed_out_audit_without_state_advance(self) -> None:
        run_id = self.make_s4_run()
        roadmap = {"target_files": ["docs/ticket.md"], "steps": [{"file": "docs/ticket.md"}]}
        run = brujula_state.get_run(run_id)
        self.assertTrue(brujula_state.claim_stage_dispatch(
            run_id, "S4_ROADMAP_PROPOSAL", "iter_1", run["updated_at"], int(run["audit_iter"]), "codex-test", provider_family="openai_gpt"
        ))
        self.assertTrue(brujula_state.mark_stage_dispatched(
            run_id, "S4_ROADMAP_PROPOSAL", "iter_1", run["updated_at"], int(run["audit_iter"])
        ))
        dummy_receipt = {
            "model_id": "codex-test",
            "provider_family": "openai_gpt",
            "input_sha256": "iter_1",
            "status": "SUCCESS",
            "attempt_count": 1,
            "tool_events_count": 0,
        }
        with mock.patch.object(brujula_state, "_strict_codex_receipt_authorized", return_value=True):
            proposal = brujula_state.commit_stage_result(
                run_id,
                "S4_ROADMAP_PROPOSAL",
                "iter_1",
                run["updated_at"],
                int(run["audit_iter"]),
                "openai_gpt",
                "codex-test",
                roadmap,
                transport_receipt=dummy_receipt,
            )
            with closing(brujula_state.connect_factory_db()) as con, con:
                con.execute("UPDATE factory_runs SET proposer_provider=? WHERE run_id=?", ("openai_gpt", run_id))
            brujula_state.transition_run(
                run_id,
                "S5_ADVERSARIAL_AUDIT",
                actor="test_s4",
                provider="openai_gpt",
                model="codex-test",
                packet_sha256=proposal["payload_sha256"],
                roadmap_sha256=proposal["payload_sha256"],
                target_files=roadmap["target_files"],
            )

        auditor = {
            "provider_family": "google_gemini",
            "model_id": "gemini-test",
            "cli": "ollama",
            "effort": "low",
            "context_limit": 30000,
            "reserved_output_tokens": 2048,
        }
        policy = {
            "run_id": run_id,
            "resources": {"manual_paused": False},
            "evidence_consent": {"S4_ROADMAP_PROPOSAL": [], "S5_ADVERSARIAL_AUDIT": []},
            "budgets": {"S5_ADVERSARIAL_AUDIT": {"max_input_bytes": 24000, "max_total_tokens": 30000, "reserved_output_tokens": 2048}},
            "dispatch_deadline_utc": "2099-01-01T00:00:00Z",
        }
        with mock.patch.object(brujula_router, "load_stage_policy", return_value=policy), \
             mock.patch.object(brujula_router, "assert_dispatch_time", return_value=None), \
             mock.patch.object(brujula_router, "external_continue", return_value=True), \
             mock.patch.object(brujula_factory, "_approved_stage_input", side_effect=lambda v, *a, **kw: v), \
             mock.patch.object(brujula_factory, "_select_or_wait", return_value={
                 "selected": auditor, "degraded_single_family": False,
             }), \
             mock.patch.object(brujula_factory, "invoke_structured_llm", side_effect=TimeoutError("review timeout")):
            with self.assertRaisesRegex(TimeoutError, "review timeout"):
                brujula_factory.cmd_resume(SimpleNamespace(run_id=run_id, allow=[], evidence_file=[]))

        resumed = brujula_state.get_run(run_id)
        self.assertEqual(resumed["state"], "S5_ADVERSARIAL_AUDIT")
        self.assertEqual(resumed["run_id"], run_id)
        self.assertEqual(resumed["proposer_provider"], "openai_gpt")
        self.assertIsNone(resumed["auditor_provider"])
        self.assertIsNone(brujula_state.get_active_scope_grant("JZ-068-TEST", str(self.repo)))


class TestExternalContextScrubbing(unittest.TestCase):
    def test_absolute_paths_are_removed_and_relative_scope_is_preserved(self) -> None:
        value = {
            "citations": [{"path": r"C:\Users\Example Name\private\source.md", "snippet": "evidence"}],
            "allowed_paths": ["services/VisionNode/core"],
        }
        result = brujula_factory.sanitize_external_context(value)
        self.assertEqual(result["citations"][0]["path"], "<LOCAL_PATH>")
        self.assertEqual(result["allowed_paths"], value["allowed_paths"])

    def test_auditor_receives_hashed_in_scope_evidence_content(self) -> None:
        result = brujula_factory._compact_audit_context({
            "supplemental_evidence": {
                "sources": [{"path": "docs/audit.md", "sha256": "abc", "byte_size": 13, "content": "GT: 96 occupied"}],
                "content_bytes": 15,
            },
        })
        source = result["supplemental_evidence"]["sources"][0]
        self.assertEqual(source["sha256"], "abc")
        self.assertEqual(source["content"], "GT: 96 occupied")
        self.assertTrue(result["supplemental_evidence"]["content_forwarded_to_auditor"])

    def test_auditor_context_bounds_large_prompt_and_preserves_source_identity(self) -> None:
        result = brujula_factory._compact_audit_context({
            "local_citations": [{"snippet": "noise"}],
            "repomap_top": [{"path": "noise"}],
            "supplemental_evidence": {"sources": [{
                "path": "docs/audit.md", "sha256": "full-hash", "byte_size": 20_000, "content": "x" * 15_000,
            }]},
        })
        source = result["supplemental_evidence"]["sources"][0]
        self.assertEqual(source["sha256"], "full-hash")
        self.assertEqual(source["byte_size"], 20_000)
        self.assertIn("Excerpt truncated", source["content"])
        self.assertNotIn("local_citations", result)
        self.assertNotIn("repomap_top", result)

    def test_auditor_context_bounds_code_windows_without_losing_hashes(self) -> None:
        result = brujula_factory._compact_audit_context({"cached_slices": [{
            "path": "core/module.py", "current_sha256": "full-hash", "slice_text": "x" * 2_000,
        }]})
        item = result["cached_slices"][0]
        self.assertLess(len(item["slice_text"]), 800)
        self.assertEqual(item["current_sha256"], "full-hash")
        self.assertIn("full source SHA-256 retained", item["slice_text"])


class TestStructuredProviderOutputs(unittest.TestCase):
    def setUp(self) -> None:
        self.schema = {
            "type": "object",
            "properties": {"ok": {"type": "boolean"}},
            "required": ["ok"],
            "additionalProperties": False,
        }

    def test_agy_structured_output_is_extracted_from_envelope(self) -> None:
        envelope = {
            "status": "SUCCESS",
            "response": "provider metadata",
            "structured_output": {"ok": True},
        }
        result = brujula_factory.extract_structured_output(json.dumps(envelope), self.schema)
        self.assertEqual(result, {"ok": True})

    def test_success_envelope_without_structured_payload_fails_closed(self) -> None:
        envelope = {"status": "SUCCESS", "response": "", "usage": {"output_tokens": 10}}
        with self.assertRaisesRegex(RuntimeError, "carece de campos obligatorios"):
            brujula_factory.extract_structured_output(json.dumps(envelope), self.schema)

    def test_invalid_structured_payload_fails_schema_validation(self) -> None:
        envelope = {"status": "SUCCESS", "structured_output": {"unexpected": True}}
        with self.assertRaisesRegex(RuntimeError, "carece de campos obligatorios"):
            brujula_factory.extract_structured_output(json.dumps(envelope), self.schema)


if __name__ == "__main__":
    unittest.main()
