# SPDX-License-Identifier: AGPL-3.0-only
"""Recibos de despacho para corridas JZ-062 en la base temporal de cada prueba."""

import brujula_state


class GovernedStagesMixin:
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

    def _advance_to_s6(self, rid: str, target: str) -> None:
        brujula_state.transition_run(rid, "S1_PROBLEM_SPEC", actor="test")
        brujula_state.transition_run(rid, "S2_LOCAL_EVIDENCE", actor="test")
        brujula_state.transition_run(rid, "S4_ROADMAP_PROPOSAL", actor="test", provider="google_gemini")
        p4 = self._commit_governed_stage(
            rid, "S4_ROADMAP_PROPOSAL", "google_gemini", "gemini-test",
            {"target_files": [target], "steps": [{"file": target}]},
        )
        brujula_state.transition_run(
            rid, "S5_ADVERSARIAL_AUDIT", actor="test", provider="google_gemini", model="gemini-test",
            packet_sha256=p4["payload_sha256"], roadmap_sha256=p4["payload_sha256"], target_files=[target],
        )
        p5 = self._commit_governed_stage(
            rid, "S5_ADVERSARIAL_AUDIT", "ollama", "qwen-test", {"verdict": "APPROVED", "severity_max": "NONE"},
        )
        brujula_state.transition_run(
            rid, "S6_FRUGAL_EXECUTION", actor="auditor", provider="ollama", model="qwen-test",
            packet_sha256=p5["payload_sha256"],
        )
