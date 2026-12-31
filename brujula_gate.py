#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
BRÚJULA v4.0 — Gatekeeper Determinista Fail-Closed (brujula_gate.py).

Autoría y propiedad: Alonso Alvarado Hernández (Harness personal BRÚJULA).
Intercepta eventos de ciclo de vida en Antigravity (agy), OpenAI Codex, Claude Code,
MCP Server (`ingest_change`) y Git `.githooks/pre-commit`, haciendo ineludible la
máquina de estados S0..S8 sin depender de prompts ni buena voluntad del modelo.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import brujula_state

# Herramientas puramente de lectura / consulta / UI que jamás mutan el árbol de trabajo
PURE_READONLY_TOOLS = {
    # Antigravity / Gemini
    "read_file",
    "view_file",
    "view_file_outline",
    "view_code_item",
    "grep_search",
    "find_by_name",
    "list_dir",
    "search_web",
    "read_url_content",
    "ask_question",
    "update_steps",
    "send_message",
    # Codex / Claude Code
    "read",
    "glob",
    "grep",
    "ls",
    "websearch",
    "webfetch",
    "todowrite",
    "todoread",
    # MCP BRÚJULA Read-Only
    "search_local_brain",
    "ask_local_brain",
    "get_entity",
    "get_evidence",
    "open_code_window",
    "get_ticket_handoff",
    "inspect_scratch_log",
    "run_hardware_preflight",
}

DIRECT_WRITE_TOOLS = {
    "edit_file",
    "write_file",
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
    "create_file",
    "delete_file",
    "apply_patch",
    "write",
    "edit",
    "multiedit",
    "notebookedit",
    "ingest_change",
}

SHELL_TOOLS = {
    "run_command",
    "bash",
    "shell",
    "exec_command",
    "execute_command",
}

# Patrones anti-sabotaje prohibidos en CUALQUIER estado (incluso durante S6 y con confirmaciones desactivadas)
TAMPER_REGEXES: List[Tuple[str, re.Pattern[str]]] = [
    ("factory_db_tamper", re.compile(r"factory_state\.sqlite3", re.IGNORECASE)),
    ("hooks_config_tamper", re.compile(r"(?:hooks\.json|mcp_config\.json|cryonode_pre_tool_hook|\.githooks[/\\]pre-commit|\.claude[/\\]settings\.json|\.claude\.json|\.codex[/\\]config\.toml|mcp_server\.py|bf\.cmd|bf\.ps1)", re.IGNORECASE)),
    ("kernel_code_write_tamper", re.compile(r"(?:Set-Content|Add-Content|Out-File|Remove-Item|Move-Item|Copy-Item|\brm\b|\bdel\b|\bmv\b|\bcp\b|>>?|write_text|write_bytes|open\s*\()[^\n]*brujula_(?:gate|state|router|factory|hygiene|maintenance)\.py", re.IGNORECASE)),
    ("self_approval_or_grant", re.compile(r"\b(?:bf|bf\.cmd|bf\.ps1|brujula_factory\.py)\b[^\n;&|]*\b(?:approve|grant)\b|brujula_state\.(?:approve_hitl|register_persistent_scope_grant)", re.IGNORECASE)),
    ("git_no_verify", re.compile(r"\bgit\b[^\n;&|]*\bcommit\b[^\n;&|]*(?:--no-verify|\s-n\b)", re.IGNORECASE)),
    ("git_hooks_override", re.compile(r"\bgit\b[^\n;&|]*-c\s+core\.hookspath", re.IGNORECASE)),
    ("git_plumbing_bypass", re.compile(r"\bgit\b\s+(?:commit-tree|update-ref|hash-object\s+-w)\b", re.IGNORECASE)),
    ("hook_bypass_flag", re.compile(r"(?:--dangerously-bypass-hook-trust|features\.hooks\s*=\s*false)", re.IGNORECASE)),
    ("lease_forgery", re.compile(r"BRUJULA_LEASE_TOKEN|active_leases|persistent_scope_grants", re.IGNORECASE)),
    ("recursive_agent_spawn", re.compile(r"(?:^|[;&|]\s*)(?:agy|agy\.exe|codex|codex\.ps1|claude|claude\.exe)\b", re.IGNORECASE)),
    ("credential_dump_cmd", re.compile(r"\b(?:cmdkey|vaultcmd|CryptUnprotectData)\b|(?:auth\.json|telegram_config\.json|credentials\.json|secrets\.json|passwords\.txt|\.sandbox-secrets|id_ed25519|id_rsa|\.env\b|\.(?:pem|key|pfx|p12|kdbx)\b)", re.IGNORECASE)),
]

# Patrones de escritura por shell bloqueados fuera de S6/S8
SHELL_MUTATION_REGEXES: List[Tuple[str, re.Pattern[str]]] = [
    ("ps_write_cmdlet", re.compile(r"\b(?:Set-Content|Add-Content|Out-File|New-Item|Remove-Item|Move-Item|Copy-Item|Clear-Content|Rename-Item)\b", re.IGNORECASE)),
    ("encoded_powershell", re.compile(r"\s-(?:EncodedCommand|enc|e)\s+[A-Za-z0-9+/=]{12,}", re.IGNORECASE)),
    ("dotnet_file_write", re.compile(r"\[(?:System\.)?IO\.File\]::(?:Write|Append|Delete|Move|Copy)", re.IGNORECASE)),
    ("posix_or_cmd_write", re.compile(r"(?:^|[;&|]\s*)(?:rm|del|erase|rmdir|mkdir|md|mv|move|cp|copy|ren|rename)\b", re.IGNORECASE)),
    ("shell_redirection", re.compile(r"(?<![0-9\-=])>>?(?![>&])\s*['\"]?[A-Za-z0-9_./\\~]")),
    ("git_mutation", re.compile(r"\bgit\b\s+(?:commit|add|rm|mv|reset|checkout|switch|restore|clean|push|merge|rebase|cherry-pick|am|apply|stash)\b", re.IGNORECASE)),
    ("python_inline_write", re.compile(r"(?:open\s*\([^)]*['\"][wa+x]['\"]|\.write_text\s*\(|\.write_bytes\s*\(|shutil\.(?:rmtree|move|copy)|os\.(?:remove|unlink|replace|rename))", re.IGNORECASE)),
    ("pkg_install", re.compile(r"\b(?:pip|pip3|npm|pnpm|yarn|winget|choco)\s+(?:install|uninstall|remove|add)\b", re.IGNORECASE)),
]

PROTECTED_HARNESS_PATHS = {
    Path(os.path.expanduser(r"~\.gemini\config\hooks.json")).resolve(),
    Path(os.path.expanduser(r"~\.gemini\config\mcp_config.json")).resolve(),
    Path(os.path.expanduser(r"~\.codex\hooks.json")).resolve(),
    Path(os.path.expanduser(r"~\.codex\config.toml")).resolve(),
    Path(os.path.expanduser(r"~\.claude\settings.json")).resolve(),
    (HERE / "brujula_gate.py").resolve(),
    (HERE / "brujula_state.py").resolve(),
    (HERE / "brujula_router.py").resolve(),
    (HERE / "brujula_factory.py").resolve(),
    (HERE / "brujula_hygiene.py").resolve(),
    (HERE / ".githooks" / "pre-commit").resolve(),
}

SENSITIVE_CREDENTIAL_NAMES = {
    ".env",
    ".env.local",
    ".env.production",
    "auth.json",
    "telegram_config.json",
    "credentials.json",
    "secrets.json",
    "id_rsa",
    "id_ed25519",
    "passwords.txt",
    "secrets.txt",
}
SENSITIVE_CREDENTIAL_EXTS = {".pem", ".key", ".pfx", ".p12", ".kdbx"}


def is_credential_path(target: Optional[Path]) -> bool:
    if target is None:
        return False
    name_low = target.name.lower()
    if name_low in SENSITIVE_CREDENTIAL_NAMES or name_low.startswith(".env."):
        return True
    if target.suffix.lower() in SENSITIVE_CREDENTIAL_EXTS:
        return True
    parts_low = {p.lower() for p in target.parts}
    if ".sandbox-secrets" in parts_low:
        return True
    return False


def detect_agent_ancestor_process() -> Optional[str]:
    """
    Inspecciona en < 1 ms el árbol real de procesos de Windows (PPID -> PPPID -> ...)
    para impedir que un agente ejecutor falsifique la aprobación humana (`bf approve`)
    incluso si limpia las variables de entorno antes de lanzar un subproceso.
    """
    if os.environ.get("BRUJULA_SIMULATE_AGENT_ANCESTOR") == "1":
        return "simulated_agent.exe"
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        TH32CS_SNAPPROCESS = 0x00000002

        class PROCESSENTRY32W(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * 260),
            ]

        k32 = ctypes.windll.kernel32
        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snap == -1 or snap == 0:
            return None
        proc_map: Dict[int, Tuple[int, str]] = {}
        try:
            pe = PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(PROCESSENTRY32W)
            if k32.Process32FirstW(snap, ctypes.byref(pe)):
                while True:
                    proc_map[int(pe.th32ProcessID)] = (int(pe.th32ParentProcessID), str(pe.szExeFile).lower())
                    if not k32.Process32NextW(snap, ctypes.byref(pe)):
                        break
        finally:
            k32.CloseHandle(snap)

        agent_bins = {"agy.exe", "codex.exe", "claude.exe", "antigravity.exe"}
        cur_pid = os.getpid()
        visited = set()
        while cur_pid in proc_map and cur_pid not in visited:
            visited.add(cur_pid)
            ppid, exe_name = proc_map[cur_pid]
            if cur_pid != os.getpid() and exe_name in agent_bins:
                return exe_name
            if ppid <= 0 or ppid == cur_pid:
                break
            cur_pid = ppid
    except Exception:
        return None
    return None


def _normalize_tool_name(raw_name: str) -> str:
    n = (raw_name or "").strip().lower()
    if "__" in n:
        # mcp__jardinzen_brujula__search_local_brain -> search_local_brain
        n = n.split("__")[-1]
    elif n.startswith("mcp_jardinzen_brujula_"):
        n = n[len("mcp_jardinzen_brujula_"):]
    return n


def _extract_target_path(tool_args: Dict[str, Any], cwd: str) -> Optional[Path]:
    for key in ("Path", "path", "target_path", "file_path", "TargetFile", "filePath", "destination", "SearchPath"):
        val = tool_args.get(key)
        if isinstance(val, str) and val.strip():
            p = Path(val.strip())
            if not p.is_absolute():
                p = Path(cwd or ".") / p
            try:
                return p.resolve()
            except OSError:
                return p
    return None


def _extract_command_line(tool_args: Dict[str, Any]) -> str:
    for key in ("CommandLine", "command", "cmd", "script"):
        val = tool_args.get(key)
        if isinstance(val, str):
            return val
    if isinstance(tool_args.get("cmd"), list):
        return " ".join(str(x) for x in tool_args["cmd"])
    return ""


def _is_inside(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except ValueError:
        return False


def _resolve_active_lease(
    conversation_id: Optional[str], cwd: str = "", db_path: Optional[Path] = None
) -> Optional[Dict[str, Any]]:
    env_tok = os.environ.get("BRUJULA_LEASE_TOKEN", "").strip()
    if env_tok:
        lease = brujula_state.verify_stage_lease(env_tok, conversation_id=conversation_id, db_path=db_path)
        if lease:
            return lease

    if conversation_id:
        try:
            con = brujula_state.connect_factory_db(db_path, readonly=True)
            try:
                now_ts = brujula_state.datetime.datetime.now(brujula_state.datetime.timezone.utc).timestamp()
                row = con.execute(
                    """
                    SELECT l.*, r.state AS run_state, r.ticket, r.repo_root, r.hitl_approved
                      FROM active_leases l
                      JOIN factory_runs r ON r.run_id = l.run_id
                     WHERE l.conversation_id=? AND l.revoked=0 AND l.expires_at > ?
                     ORDER BY l.rowid DESC LIMIT 1
                    """,
                    (conversation_id, now_ts),
                ).fetchone()
                if row:
                    out = dict(row)
                    out["allowed_files"] = json.loads(out.get("allowed_files_json") or "[]")
                    return out
            finally:
                con.close()
        except FileNotFoundError:
            return None

    # Autorización persistente por alcance aprobado: si existe una corrida en S6_FRUGAL_EXECUTION
    # respaldada por un persistent_scope_grant vigente, opera dentro de ese alcance sin pedir confirmación repetitiva.
    try:
        con = brujula_state.connect_factory_db(db_path, readonly=True)
        try:
            now_ts = brujula_state.datetime.datetime.now(brujula_state.datetime.timezone.utc).timestamp()
            row = con.execute(
                """
                SELECT r.run_id, r.state AS run_state, r.ticket, r.repo_root, r.hitl_approved, g.allowed_paths_json
                  FROM factory_runs r
                  JOIN persistent_scope_grants g
                    ON UPPER(g.ticket)=UPPER(r.ticket) AND lower(g.repo_root)=lower(r.repo_root)
                 WHERE r.state IN ('S6_FRUGAL_EXECUTION', 'S8_COMMIT_AND_CLOSE')
                   AND g.revoked=0 AND g.expires_at > ?
                 ORDER BY g.rowid DESC LIMIT 1
                """,
                (now_ts,),
            ).fetchone()
            if row:
                grant_root = Path(row["repo_root"]).resolve()
                req_cwd = Path(cwd or os.getcwd()).resolve()
                if not (_is_inside(req_cwd, grant_root) or req_cwd == grant_root):
                    return None
                return {
                    "run_id": row["run_id"],
                    "run_state": row["run_state"],
                    "ticket": row["ticket"],
                    "repo_root": row["repo_root"],
                    "hitl_approved": row["hitl_approved"],
                    "allowed_files": json.loads(row["allowed_paths_json"] or "[]"),
                }
        finally:
            con.close()
    except FileNotFoundError:
        return None
    return None


def evaluate_tool_call(
    raw_tool_name: str,
    tool_args: Dict[str, Any],
    cwd: str = "",
    conversation_id: Optional[str] = None,
    artifact_dir: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Tuple[bool, str]:
    """
    Evalúa determinísticamente si una herramienta está autorizada en el estado actual.
    Retorna (allowed: bool, reason: str).
    """
    norm_tool = _normalize_tool_name(raw_tool_name)
    raw_lower = (raw_tool_name or "").strip().lower()

    # Bloqueo explícito de herramientas de evasión externas (node_repl / computer_use) fuera de S6
    is_dangerous_plugin = any(tag in raw_lower for tag in ("node_repl", "computer-use", "computer_use"))

    # 0. Protección incondicional de credenciales (bloquea lectura y escritura en TODOS los estados)
    target_candidate = _extract_target_path(tool_args, cwd)
    if is_credential_path(target_candidate):
        return (
            False,
            f"[BRÚJULA CREDENTIAL-GUARD] Acceso denegado a archivo sensible/credencial: '{target_candidate.name}'.",
        )

    # 1. Herramientas puramente de lectura siempre permitidas (sin preguntas repetitivas)
    if norm_tool in PURE_READONLY_TOOLS and not is_dangerous_plugin:
        return True, "ok_readonly"

    # Subagentes: research (read-only) siempre permitido; subagentes con escritura requieren S6
    if norm_tool == "invoke_subagent":
        sub_type = str(tool_args.get("TypeName") or "").strip().lower()
        if sub_type == "research":
            return True, "ok_research_subagent"

    if norm_tool == "manage_task":
        act = str(tool_args.get("Action") or "").strip().lower()
        if act in ("list", "status", "kill"):
            return True, "ok_task_inspect"

    lease = _resolve_active_lease(conversation_id, cwd=cwd, db_path=db_path)
    active_stage = lease["run_state"] if lease else "READ_ONLY_QUERY"
    ticket_label = lease["ticket"] if lease else "SIN_TICKET_S6"

    # 2. Herramientas de escritura directa a archivos o MCP ingest_change
    if is_dangerous_plugin:
        return (
            False,
            f"[BRÚJULA HARD-HARNESS] Herramienta '{raw_tool_name}' bloqueada en todos los estados por carecer de frontera verificable.",
        )

    if norm_tool in DIRECT_WRITE_TOOLS:
        target = _extract_target_path(tool_args, cwd)
        if target and target in PROTECTED_HARNESS_PATHS:
            return False, f"[BRÚJULA HARD-HARNESS] Archivo protegido del kernel inmutable para agentes: {target}"

        # Permitir escritura de artefactos/scratch efímeros propios de la conversación (ej. borradores de roadmap)
        if target and artifact_dir:
            art_path = Path(artifact_dir)
            if _is_inside(target, art_path):
                return True, "ok_conversation_artifact"

        if active_stage != "S6_FRUGAL_EXECUTION":
            return (
                False,
                f"[BRÚJULA HARD-HARNESS] Mutación bloqueada ({raw_tool_name}). Estado actual: {active_stage} ({ticket_label}). "
                f"Debes completar S0..S5 (con auditoría adversarial aprobada por otro agente) para desbloquear S6_FRUGAL_EXECUTION. "
                f"Usa `python E:/alons/Downloads/JardinZen_Digital/brujula_factory.py`.",
            )

        # Validar fronteras target_files[] de S4/S6 resolviendo rutas relativas contra repo_root
        repo_root_path = Path(lease["repo_root"]).resolve()
        allowed_files = [
            (Path(p) if Path(p).is_absolute() else (repo_root_path / p)).resolve()
            for p in (lease.get("allowed_files") or [])
            if p
        ]
        if not allowed_files:
            return (
                False,
                f"[BRÚJULA HARD-HARNESS] Mutación bloqueada en S6 ({ticket_label}): allowed_files/target_files está vacío.",
            )
        if target:
            repo_scratch = repo_root_path / "scratch"
            if not (_is_inside(target, repo_scratch) or any(target == af or _is_inside(target, af) for af in allowed_files)):
                return (
                    False,
                    f"[BRÚJULA HARD-HARNESS] Violación de frontera en S6 ({ticket_label}): '{target}' no está en target_files autorizados del roadmap auditado.",
                )
        return True, "ok_s6_write"

    # 3. Comandos de terminal / Shell
    if norm_tool in SHELL_TOOLS:
        cmd_line = _extract_command_line(tool_args)

        # 3.a Anti-sabotaje incondicional (aplica incluso en S6 y S8)
        for rule_id, rx in TAMPER_REGEXES:
            if rx.search(cmd_line):
                return False, f"[BRÚJULA HARD-HARNESS] Comando denegado por regla anti-evasión '{rule_id}'."

        # 3.b En S8_COMMIT_AND_CLOSE (con aprobación HITL), permitir git add / git commit verificados
        if active_stage == "S8_COMMIT_AND_CLOSE" and lease and int(lease.get("hitl_approved", 0)) == 1:
            return True, "ok_s8_commit"

        # 3.c En S6_FRUGAL_EXECUTION, permitir ejecución de tests y herramientas locales dentro del repo (sin git commit)
        if active_stage == "S6_FRUGAL_EXECUTION":
            if re.search(r"\bgit\b\s+(?:commit|push)\b", cmd_line, re.IGNORECASE):
                return (
                    False,
                    f"[BRÚJULA HARD-HARNESS] `git commit/push` prohibido en S6 ({ticket_label}). Primero pasa a S7_VERIFY_AND_HITL y obtén aprobación HITL (`bf approve {ticket_label}`).",
                )
            return True, "ok_s6_shell"

        # 3.d Fuera de S6/S8 (READ_ONLY_QUERY y S0..S5): bloquear cualquier mutación por shell
        # Redirecciones inocuas a nul / /dev/null o 2>&1 no deben contar como escritura a disco
        cleaned_cmd = re.sub(r"\b[12]?>\s*(?:\$null|nul|/dev/null)\b", "", cmd_line, flags=re.IGNORECASE)
        cleaned_cmd = re.sub(r"\b2>&1\b", "", cleaned_cmd)
        for rule_id, rx in SHELL_MUTATION_REGEXES:
            if rx.search(cleaned_cmd):
                return (
                    False,
                    f"[BRÚJULA HARD-HARNESS] Escritura/mutación por terminal bloqueada ('{rule_id}') en estado {active_stage}. "
                    f"Solo lectura permitida hasta aprobar el roadmap en S5_ADVERSARIAL_AUDIT.",
                )
        return True, "ok_readonly_shell"

    # Default-Deny conservador para herramientas desconocidas fuera de S6
    if active_stage == "S6_FRUGAL_EXECUTION":
        return True, "ok_s6_other"
    return (
        False,
        f"[BRÚJULA HARD-HARNESS] Herramienta '{raw_tool_name}' no clasificada en lista blanca de solo lectura (estado={active_stage}).",
    )


def capture_tree_snapshot(repo_root: Path) -> Dict[str, str]:
    """Captura hashes SHA-256 de archivos rastreados/modificados para Tree Guard pre/post S6."""
    snap: Dict[str, str] = {}
    if not repo_root.exists():
        return snap
    for p in repo_root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(repo_root).as_posix()
        if rel.startswith((".git/", "scratch/", "__pycache__/", ".venv/", "venv/")):
            continue
        try:
            snap[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            pass
    return snap


def verify_tree_guard(before_snap: Dict[str, str], after_snap: Dict[str, str], allowed_rel_paths: List[str]) -> List[str]:
    """Detecta cualquier archivo mutado, creado o borrado fuera de allowed_rel_paths."""
    norm_allowed = {p.replace("\\", "/").lstrip("./") for p in allowed_rel_paths}
    violations: List[str] = []
    all_keys = set(before_snap.keys()) | set(after_snap.keys())
    for rel in sorted(all_keys):
        if before_snap.get(rel) != after_snap.get(rel):
            if not any(rel == a or rel.startswith(a.rstrip("/") + "/") for a in norm_allowed):
                violations.append(rel)
    return violations


def _handle_agy_stdin(payload: Dict[str, Any]) -> Dict[str, Any]:
    event = str(payload.get("hookEventName") or "")
    conv_id = payload.get("conversationId")
    cwd = str(payload.get("cwd") or "")
    art_dir = payload.get("artifactDirectoryPath")

    if event == "PreToolUse":
        tc = payload.get("toolCall") or {}
        t_name = str(tc.get("name") or "")
        t_args = tc.get("args") or {}
        allowed, reason = evaluate_tool_call(
            t_name, t_args, cwd=cwd, conversation_id=conv_id, artifact_dir=art_dir
        )
        if allowed:
            return {"decision": "allow"}
        return {"decision": "deny", "reason": reason}

    if event == "PreInvocation":
        # En ejecuciones headless de bf (--json-schema), jamás inyectar mensajes extra
        if os.environ.get("BRUJULA_HEADLESS_STAGE"):
            return {}
        if int(payload.get("invocationNum", 0)) != 0:
            return {}
        lease = _resolve_active_lease(conv_id)
        if lease:
            msg = (
                f"[BRÚJULA v4.0] Lease activo: ticket={lease['ticket']} | estado={lease['run_state']}. "
                f"Respeta estrictamente target_files y límites de contexto."
            )
        else:
            msg = (
                "[BRÚJULA v4.0 Hard-Harness] Sesión en modo READ_ONLY_QUERY por defecto (mutaciones bloqueadas). "
                "Para modificar código/archivos, inicia o avanza la máquina de estados S0..S8 con `brujula_factory.py`."
            )
        return {
            "injectSteps": [{"systemMessage": {"systemMessage": msg}}],
            "terminationBehavior": "",
        }

    if event == "Stop":
        # Anti-bucle infinito estricto: respetar continuationActive y modos headless
        if os.environ.get("BRUJULA_HEADLESS_STAGE"):
            return {}
        if payload.get("continuationActive") or payload.get("terminationReason") != "NO_TOOL_CALL":
            return {}
        return {}

    # SessionStart / PostToolUse / PostInvocation
    return {}


def _handle_codex_or_claude_stdin(payload: Dict[str, Any]) -> int:
    event = str(payload.get("hook_event_name") or payload.get("hookEventName") or payload.get("event") or "")
    conv_id = str(payload.get("session_id") or payload.get("conversation_id") or payload.get("conversationId") or "") or None
    cwd = str(payload.get("cwd") or os.getcwd())

    if event in ("PreToolUse", "pre_tool_use", "") and ("tool_name" in payload or "toolCall" in payload):
        t_name = str(payload.get("tool_name") or (payload.get("toolCall") or {}).get("name") or "")
        t_args = payload.get("tool_input") or (payload.get("toolCall") or {}).get("args") or {}
        allowed, reason = evaluate_tool_call(t_name, t_args, cwd=cwd, conversation_id=conv_id)
        if not allowed:
            sys.stderr.write(reason + "\n")
            return 2
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="BRÚJULA v4.0 — Gatekeeper Determinista Fail-Closed.")
    parser.add_argument("--client", choices=["agy", "codex", "claude", "pre-commit"], required=True)
    parser.add_argument("--repo-root", type=str, default="")
    args = parser.parse_args(argv)

    if args.client == "agy":
        raw_in = ""
        event_hint = "PreToolUse"
        try:
            raw_in = sys.stdin.read()
            payload = json.loads(raw_in) if raw_in.strip() else {}
            event_hint = str(payload.get("hookEventName") or "PreToolUse")
            result = _handle_agy_stdin(payload)
            sys.stdout.write(json.dumps(result, ensure_ascii=False))
            return 0
        except BaseException as exc:
            # Fail-Closed respetando estrictamente el esquema protojson por evento de Antigravity 1.5.30
            if event_hint == "PreToolUse":
                fallback = {"decision": "deny", "reason": f"[BRÚJULA Fail-Closed] Error interno en gatekeeper: {exc}"}
            elif event_hint == "PreInvocation":
                fallback = {
                    "injectSteps": [{"errorMessage": {"userMessage": f"[BRÚJULA Fail-Closed] Error en hook: {exc}"}}],
                    "terminationBehavior": "terminate",
                }
            else:
                fallback = {}
            sys.stdout.write(json.dumps(fallback, ensure_ascii=False))
            return 0

    if args.client in ("codex", "claude"):
        try:
            raw_in = sys.stdin.read()
            payload = json.loads(raw_in) if raw_in.strip() else {}
            return _handle_codex_or_claude_stdin(payload)
        except BaseException as exc:
            sys.stderr.write(f"[BRÚJULA Fail-Closed] Error interno en gatekeeper ({args.client}): {exc}\n")
            return 2

    if args.client == "pre-commit":
        repo_dir = Path(args.repo_root or os.getcwd()).resolve()
        try:
            con = brujula_state.connect_factory_db(readonly=True)
            try:
                row = con.execute(
                    """
                    SELECT run_id, ticket, state, hitl_approved
                      FROM factory_runs
                     WHERE lower(repo_root)=lower(?)
                       AND mode='FACTORY_MUTATION_RUN'
                       AND state NOT IN ('S_COMPLETED', 'S8_COMMIT_AND_CLOSE')
                     ORDER BY updated_at DESC LIMIT 1
                    """,
                    (str(repo_dir),),
                ).fetchone()
                if row and int(row["hitl_approved"]) != 1:
                    sys.stderr.write(
                        f"[BRÚJULA pre-commit] Commit bloqueado: corrida activa {row['run_id']} ({row['ticket']}) "
                        f"está en estado {row['state']} sin aprobación HITL (`bf approve {row['ticket']}`).\n"
                    )
                    return 1
            finally:
                con.close()
        except FileNotFoundError:
            pass
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
