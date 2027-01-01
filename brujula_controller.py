#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Persistent Soft/Hard composition controller for the local GardenSE viewer.

Harness selection and permission policy are stored independently. Pause and
3D mode temporarily inhibit Hard without discarding the owner selection.
"""
from __future__ import annotations

import json
import os
import threading
import uuid
import copy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
CONFIG_FILE = STATE_DIR / "controller_config.json"
AUDIT_FILE = STATE_DIR / "controller_audit.jsonl"
HARD_ACTIVATION_SUSPENDED = False
PERMISSION_MODES = {"READ_ONLY", "HARD_LOCAL", "HARD_FACTORY"}
_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "revision": 0,
        "global": {
            "soft_enabled": True,
            "hard_enabled": False,
            "permission_mode": "READ_ONLY",
            "ollama_enabled": True,
            "design_3d_mode": False,
            "harness_paused": False,
        },
        "projects": {},
    }


def _read() -> dict[str, Any]:
    if not CONFIG_FILE.exists():
        return _default()
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("global"), dict) or not isinstance(data.get("projects"), dict):
            raise ValueError("estructura de configuración no reconocida")
        scopes = [data["global"], *data["projects"].values()]
        for scope in scopes:
            if not isinstance(scope, dict):
                raise ValueError("alcance de configuración no reconocido")
            for key in ("soft_enabled", "hard_enabled", "ollama_enabled", "design_3d_mode", "harness_paused"):
                if key in scope and not isinstance(scope[key], bool):
                    raise ValueError(f"{key} debe ser booleano")
            if scope.get("permission_mode", "READ_ONLY") not in PERMISSION_MODES:
                raise ValueError("permission_mode no reconocido")
        return data
    except (OSError, ValueError, TypeError) as exc:
        raise RuntimeError(f"configuración del controlador inválida: {exc}") from exc


def _atomic_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _audit(record: dict[str, Any]) -> None:
    AUDIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with AUDIT_FILE.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _effective(requested: dict[str, Any], soft_available: bool, hard_available: bool, toggles: dict[str, bool]) -> dict[str, Any]:
    soft = requested["soft_enabled"]
    hard = requested["hard_enabled"]
    if soft and hard:
        requested_mode = "SOFT_THEN_HARD"
    elif hard:
        requested_mode = "HARD"
    elif soft:
        requested_mode = "SOFT"
    else:
        requested_mode = "DIRECT_RESTRICTED"

    reasons: list[str] = []
    paused = toggles["harness_paused"]
    design = toggles["design_3d_mode"]
    soft_allowed = soft_available and not paused
    hard_allowed = hard_available and not (HARD_ACTIVATION_SUSPENDED or paused or design)
    effective_soft = soft and soft_allowed
    effective_hard = hard and hard_allowed
    if paused:
        reasons.append("Arneses en pausa por el propietario")
    if hard and design:
        reasons.append("Hard en pausa por modo Diseño 3D")
    if soft and not soft_available:
        reasons.append("Soft Harness no disponible: falta brujula_hygiene.py")
    if hard and not hard_available:
        reasons.append("Hard Harness no disponible: falta brujula_gate.py")
    if hard and HARD_ACTIVATION_SUSPENDED:
        reasons.append("Hard suspendido globalmente por JZ-062; requiere reanudación expresa y certificación")

    if effective_soft and effective_hard:
        effective_mode = "SOFT_THEN_HARD"
    elif effective_hard:
        effective_mode = "HARD"
    elif effective_soft:
        effective_mode = "SOFT"
    else:
        effective_mode = "DIRECT_RESTRICTED"
    return {
        "requested_mode": requested_mode,
        "effective_mode": effective_mode,
        "requested": {"soft_enabled": soft, "hard_enabled": hard},
        "effective": {"soft_enabled": effective_soft, "hard_enabled": effective_hard},
        "available": {"soft": soft_available, "hard": hard_available},
        "activation_allowed": {"soft": soft_allowed, "hard": hard_allowed},
        "blocked_reasons": reasons,
    }


def status(project: str | None = None, repo_root: Path | None = None) -> dict[str, Any]:
    root = repo_root or Path(__file__).resolve().parent
    with _LOCK:
        data = _read()
    base = data["global"]
    override = data["projects"].get(project, {}) if project else {}
    requested = {
        "soft_enabled": override.get("soft_enabled", base.get("soft_enabled", True)),
        "hard_enabled": override.get("hard_enabled", base.get("hard_enabled", False)),
    }
    toggles = {
        "ollama_enabled": base.get("ollama_enabled", True) and override.get("ollama_enabled", True),
        "design_3d_mode": base.get("design_3d_mode", False) or override.get("design_3d_mode", False),
        "harness_paused": base.get("harness_paused", False) or override.get("harness_paused", False),
    }
    ollama_manual_allowed = bool(
        toggles["ollama_enabled"] and not toggles["design_3d_mode"] and not toggles["harness_paused"]
    )
    permission = override.get("permission_mode", base.get("permission_mode", "READ_ONLY"))
    soft_available = (root / "brujula_hygiene.py").is_file()
    hard_available = (root / "brujula_gate.py").is_file()
    composition = _effective(requested, soft_available, hard_available, toggles)
    permission_blocked = permission in {"HARD_LOCAL", "HARD_FACTORY"} and (
        not composition["effective"]["hard_enabled"]
    )
    return {
        "status": "ok",
        "scope": "project" if project else "global",
        "project": project,
        "revision": data.get("revision", 0),
        **composition,
        "permission": {
            "requested": permission,
            "effective": "READ_ONLY" if permission_blocked else permission,
            "blocked": permission_blocked,
            "reason": "El permiso requiere Hard efectivo" if permission_blocked else None,
        },
        "hard_activation_suspended": HARD_ACTIVATION_SUSPENDED,
        "active_runs_preserved": True,
        "toggles": toggles,
        "ollama_manual_allowed": ollama_manual_allowed,
        "updated_at": data.get("updated_at"),
    }


def configure(payload: dict[str, Any], repo_root: Path | None = None) -> dict[str, Any]:
    project = payload.get("project")
    if project is not None and (not isinstance(project, str) or not project.strip() or len(project) > 512):
        raise ValueError("project debe ser una clave de proyecto no vacía de hasta 512 caracteres")
    target = payload.get("scope", "project" if project else "global")
    if target not in {"global", "project"}:
        raise ValueError("scope debe ser global o project")
    if target == "project" and not project:
        raise ValueError("project es obligatorio para scope=project")

    changes: dict[str, Any] = {}
    for key in ("soft_enabled", "hard_enabled", "ollama_enabled", "design_3d_mode", "harness_paused"):
        if key in payload:
            if not isinstance(payload[key], bool):
                raise ValueError(f"{key} debe ser booleano")
            changes[key] = payload[key]
    if "permission_mode" in payload:
        mode = payload["permission_mode"]
        if mode not in PERMISSION_MODES:
            raise ValueError("permission_mode no reconocido")
        changes["permission_mode"] = mode
    if not changes:
        raise ValueError("no se proporcionaron cambios")

    with _LOCK:
        previous = _read()
        data = copy.deepcopy(previous)
        if target == "global":
            data["global"].update(changes)
        else:
            data["projects"].setdefault(project, {}).update(changes)
        data["revision"] = int(data.get("revision", 0)) + 1
        data["updated_at"] = _now()
        event_id = uuid.uuid4().hex
        event = {"event_id": event_id, "timestamp": data["updated_at"], "revision": data["revision"],
                 "scope": target, "project": project, "changes": changes, "actor": "terreno"}
        _audit({**event, "phase": "REQUESTED"})
        _atomic_json(CONFIG_FILE, data)
        try:
            _audit({**event, "phase": "APPLIED"})
        except OSError as exc:
            _atomic_json(CONFIG_FILE, previous)
            _audit({**event, "phase": "ROLLED_BACK", "reason": type(exc).__name__})
            raise RuntimeError("auditoría no disponible; configuración restaurada") from exc
    return status(project if target == "project" else None, repo_root)

