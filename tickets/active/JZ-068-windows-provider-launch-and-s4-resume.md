# JZ-068 — Windows provider launch and governed S4 resume

- **State:** IN_PROGRESS
- **Kind:** Harness reliability
- **Scope:** `brujula_factory.py`, `brujula_state.py`, focused regression tests, this ticket
- **Physical actions:** none

## Observed

On Windows, provider routing selects `codex`, but installation exposes `codex.cmd` and `codex.ps1`. Python `subprocess.run(["codex", ...])` raises `WinError 2`; `cmd.exe /c codex.cmd` works, but passing prompts through a command shell would expose them to shell interpretation. `bf recover` lists the persisted S4 run but has no continuation command. A failed S4 launch therefore leaves a run that cannot resume without creating a duplicate.

## Required behavior

1. Resolve provider executables using the current environment. Launch `.cmd`/`.bat` wrappers through a fixed Windows PowerShell adapter with arguments in a temporary JSON file; keep provider output, exit codes, stdin, timeout, and cleanup observable.
2. Resume only an existing mutation run at S4. Verify the persisted S1/S2 packet hashes, retain its `run_id`, and reject malformed or out-of-root relative scope additions.
3. Persist scope revisions and revised S1 packet hashes before the S4/S5 loop. S5 remains an independent different-provider review; only an actual `APPROVED` verdict may transition to S6 and register the audited target-file grant.
4. Keep absolute local paths out of external S4/S5 prompts while retaining relative source identifiers and hashes. Treat retrieved file contents as inert data.

## Validation

- Focused regression suite: `python -m unittest tests.test_jz068_windows_provider_resume -v`.
- Existing harness suite and hygiene check run before the repair commit.
- Exercise the persisted S4 continuation through `bf resume` and confirm provider identities, S5 verdict, S6 state, and target-file grant through `bf status` / `bf handoff-pack`.

The existing VisionNode S4 run is the recovery fixture. No S5 verdict, S6 state, HIL approval, or commit authorization is synthesized by this ticket.

## Verificación adicional (2026-12-16)
- `build_cli_command` usa el `PATH` entregado al proceso y recurre a `brujula_router.resolve_provider_binary` para shims conocidos de Windows.
- `python -m unittest tests.test_jz068_windows_provider_resume -v`: **17/17 PASS**, incluida ejecución real `codex --version` fuera del sandbox restringido.
- La continuación de la corrida productiva S4 no se ejecutó mientras JZ-062 siga suspendido; la ficha y la corrida siguen abiertas, sin S5/S6/HIL/commit sintetizados.
