#!/usr/bin/env python3
"""FASE 5 — TERRENO Organic Vine Graph, Workflow Simulator, Validator & Rollback Store.

Persists node positions, connections, and versioned workflows in %LOCALAPPDATA%\\JardinZen
without mutating Git or violating JZ-062 suspension / physical interlocks.
"""
from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import uuid
from typing import Any

import brujula_controller
import resource_manager

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
CANVAS_FILE = STATE_DIR / "terreno_canvas.json"
HISTORY_FILE = STATE_DIR / "terreno_canvas_history.jsonl"
_LOCK = threading.RLock()

LAYER_META = {
    "roots": {"label": "Raíces (Conocimiento y Proyectos)", "color": "#7c5e3c"},
    "irrigation": {"label": "Riego (Recursos y Energía)", "color": "#4d8b8c"},
    "trunk": {"label": "Tronco (BRÚJULA Kernel)", "color": "#163a2d"},
    "branches": {"label": "Ramas (Workflows)", "color": "#5e7a4b"},
    "leaves": {"label": "Hojas (Agentes)", "color": "#83a56b"},
    "seeds": {"label": "Semillas (Tareas)", "color": "#e6aa5d"},
    "fruits": {"label": "Frutos (Entregables)", "color": "#d68263"},
}

FORBIDDEN_INTERLOCK_TOKENS = (
    "bypass_stop",
    "bypass_jz062",
    "force_hard",
    "open_com_port",
    "disable_dtr_guard",
    "raw_shell",
)


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_workflows() -> list[dict[str, Any]]:
    return [
        {
            "id": "wf-audit-ro",
            "name": "Auditoría Read-Only Verificable",
            "enabled": True,
            "task_class": "read_only_audit",
            "steps": ["root-projects", "trunk-brujula", "leaf-codex", "fruit-audit", "fruit-pdf"],
            "description": "Inspección git/AST solo lectura + dictamen Codex independiente + PDF.",
            "requires_hard": False,
        },
        {
            "id": "wf-telegram-sat",
            "name": "Delegación Móvil Telegram SAT",
            "enabled": True,
            "task_class": "light_task",
            "steps": ["seed-sat-001", "trunk-brujula", "leaf-agy", "leaf-codex", "fruit-pdf", "fruit-voice"],
            "description": "Receptor único Telegram -> cola SQLite -> auditoría -> texto/PDF/voz ES.",
            "requires_hard": False,
        },
        {
            "id": "wf-recovery-tiered",
            "name": "Recuperación Escalonada L0-L4",
            "enabled": True,
            "task_class": "control_plane",
            "steps": ["irrigation-ram", "trunk-brujula", "leaf-ollama", "leaf-agy", "leaf-codex"],
            "description": "Reglas L0 -> Ollama L1 (si RAM>=2.6GB) -> Agy L2 -> Codex L3 -> HIL L4.",
            "requires_hard": False,
        },
    ]


def _default_edges() -> list[dict[str, Any]]:
    return [
        {"id": "e-brain-trunk", "source": "root-brain", "target": "trunk-brujula", "label": "RAG/FTS5", "kind": "nutrient"},
        {"id": "e-wiki-trunk", "source": "root-wiki", "target": "trunk-brujula", "label": "docs/tickets", "kind": "nutrient"},
        {"id": "e-rag-trunk", "source": "root-rag", "target": "trunk-brujula", "label": "RRF vec", "kind": "nutrient"},
        {"id": "e-proj-trunk", "source": "root-projects", "target": "trunk-brujula", "label": "alcance", "kind": "nutrient"},
        {"id": "e-ram-trunk", "source": "irrigation-ram", "target": "trunk-brujula", "label": "presupuesto RAM", "kind": "irrigation"},
        {"id": "e-gpu-trunk", "source": "irrigation-gpu", "target": "trunk-brujula", "label": "VRAM/energía", "kind": "irrigation"},
        {"id": "e-trunk-wf1", "source": "trunk-brujula", "target": "branch-wf-audit-ro", "label": "rama", "kind": "branch"},
        {"id": "e-trunk-wf2", "source": "trunk-brujula", "target": "branch-wf-telegram-sat", "label": "rama", "kind": "branch"},
        {"id": "e-trunk-wf3", "source": "trunk-brujula", "target": "branch-wf-recovery-tiered", "label": "rama", "kind": "branch"},
        {"id": "e-wf1-codex", "source": "branch-wf-audit-ro", "target": "leaf-codex", "label": "audita", "kind": "agent"},
        {"id": "e-wf2-agy", "source": "branch-wf-telegram-sat", "target": "leaf-agy", "label": "ejecuta", "kind": "agent"},
        {"id": "e-wf2-codex", "source": "branch-wf-telegram-sat", "target": "leaf-codex", "label": "verifica", "kind": "agent"},
        {"id": "e-wf3-ollama", "source": "branch-wf-recovery-tiered", "target": "leaf-ollama", "label": "L1 JSON", "kind": "agent"},
        {"id": "e-wf3-jardinero", "source": "branch-wf-recovery-tiered", "target": "leaf-jardinero", "label": "macetas", "kind": "agent"},
        {"id": "e-seed-wf2", "source": "seed-sat-001", "target": "branch-wf-telegram-sat", "label": "siembra", "kind": "seed"},
        {"id": "e-codex-audit", "source": "leaf-codex", "target": "fruit-audit", "label": "veredicto", "kind": "fruit"},
        {"id": "e-agy-pdf", "source": "leaf-agy", "target": "fruit-pdf", "label": "informe", "kind": "fruit"},
        {"id": "e-agy-voice", "source": "leaf-agy", "target": "fruit-voice", "label": "voz ES", "kind": "fruit"},
    ]


def _default_positions() -> dict[str, dict[str, float]]:
    return {
        # Roots (bottom)
        "root-brain": {"x": 180, "y": 540},
        "root-wiki": {"x": 340, "y": 555},
        "root-rag": {"x": 500, "y": 555},
        "root-projects": {"x": 660, "y": 540},
        # Irrigation (left)
        "irrigation-ram": {"x": 95, "y": 385},
        "irrigation-gpu": {"x": 95, "y": 270},
        # Trunk (center)
        "trunk-brujula": {"x": 420, "y": 380},
        # Branches (middle-upper)
        "branch-wf-audit-ro": {"x": 240, "y": 255},
        "branch-wf-telegram-sat": {"x": 430, "y": 235},
        "branch-wf-recovery-tiered": {"x": 635, "y": 255},
        # Leaves (canopy)
        "leaf-ollama": {"x": 690, "y": 140},
        "leaf-agy": {"x": 465, "y": 125},
        "leaf-codex": {"x": 275, "y": 125},
        "leaf-jardinero": {"x": 790, "y": 205},
        # Seeds (input side)
        "seed-sat-001": {"x": 620, "y": 385},
        # Fruits (top harvest)
        "fruit-audit": {"x": 215, "y": 40},
        "fruit-pdf": {"x": 405, "y": 35},
        "fruit-voice": {"x": 575, "y": 45},
    }


def _default_store() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "revision": 1,
        "updated_at": _utcnow(),
        "positions": _default_positions(),
        "edges": _default_edges(),
        "workflows": _default_workflows(),
    }


def _atomic_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _append_history(snapshot: dict[str, Any], reason: str) -> None:
    HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    rec = {"at": _utcnow(), "reason": reason, "revision": snapshot.get("revision", 0), "snapshot": snapshot}
    with HISTORY_FILE.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def load_store() -> dict[str, Any]:
    with _LOCK:
        if not CANVAS_FILE.is_file():
            data = _default_store()
            _atomic_write(CANVAS_FILE, data)
            return data
        try:
            data = json.loads(CANVAS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("schema_version") == 1:
                return data
        except (OSError, ValueError):
            pass
        return _default_store()


def build_live_graph(
    *,
    terreno_data: dict[str, Any],
    orchestrator_data: dict[str, Any],
    resource_data: dict[str, Any] | None = None,
    wiki_count: int = 0,
) -> dict[str, Any]:
    """Hydrate the persistent organic vine graph with live telemetry, permissions, and runs."""
    store = load_store()
    res = resource_data or resource_manager.get_manager().snapshot(use_cache=True)
    ctrl = terreno_data.get("controller", {})
    provs = terreno_data.get("providers", {})
    queues = terreno_data.get("queues", {})
    projects_total = (terreno_data.get("projects") or {}).get("total", len((terreno_data.get("projects") or {}).get("items", [])))
    mem = res.get("memory", {})
    gpu = res.get("gpu", {})
    power = res.get("power", {})
    ol = res.get("ollama", {})
    orch_health = orchestrator_data.get("health", {})
    jobs = orchestrator_data.get("jobs", [])
    deliveries = orchestrator_data.get("deliveries", [])

    positions = store.get("positions") or _default_positions()

    def node(nid: str, label: str, layer: str, status: str, meta: dict[str, Any]) -> dict[str, Any]:
        pos = positions.get(nid, {"x": 420, "y": 300})
        return {
            "id": nid,
            "label": label,
            "layer": layer,
            "status": status,
            "color": LAYER_META[layer]["color"],
            "position": {"x": float(pos.get("x", 420)), "y": float(pos.get("y", 300))},
            "meta": meta,
        }

    sb_q = queues.get("second_brain", {})
    nodes: list[dict[str, Any]] = [
        # Raíces
        node("root-brain", "Second Brain", "roots", "ok" if sb_q.get("status") != "error" else "warn", {
            "tipo": "Raíz · Corpus SQLite/FTS5/Vec",
            "estado": sb_q.get("status", "operativo"),
            "procesados": sb_q.get("processed", "155k+"),
            "pendientes_embeddings": sb_q.get("pending_embeddings", 0),
        }),
        node("root-wiki", f"Wiki ({wiki_count})", "roots", "ok", {
            "tipo": "Raíz · Documentación Markdown",
            "documentos": wiki_count,
            "modo": "solo lectura (dato inerte)",
        }),
        node("root-rag", "RAG Híbrido", "roots", "ok", {
            "tipo": "Raíz · RRF BM25 + Vectores L2",
            "recall_at_5": "91.1%",
            "abstencion": "100%",
        }),
        node("root-projects", f"Proyectos ({projects_total})", "roots", "ok", {
            "tipo": "Raíz · Catálogo autorizado",
            "proyectos_totales": projects_total,
            "alcance_controlador": ctrl.get("scope", "global"),
            "proyecto_activo": ctrl.get("project") or "Global",
        }),
        # Riego
        node("irrigation-ram", f"RAM {mem.get('free_gb', '?')} GB", "irrigation",
             "ok" if res.get("pressure_mode") == "NORMAL" else "warn", {
            "tipo": "Riego · Memoria y CPU",
            "ram_libre_gb": mem.get("free_gb"),
            "ram_total_gb": mem.get("total_gb"),
            "carga_ram_pct": mem.get("load_pct"),
            "cpu_pct": (res.get("cpu") or {}).get("utilization_pct"),
            "presion": res.get("pressure_mode"),
            "pesados_aplazados": res.get("heavy_jobs_deferred"),
        }),
        node("irrigation-gpu", f"GPU/Energía ({power.get('power_source', '?')})", "irrigation",
             "ok" if ol.get("online") else "warn", {
            "tipo": "Riego · VRAM, Ollama y Energía",
            "energia": power.get("power_source"),
            "bateria_pct": power.get("battery_percent"),
            "ollama_online": ol.get("online"),
            "modelos_residentes": [m.get("name") for m in ol.get("resident", [])],
            "vram_usada_mb": gpu.get("vram_used_mb"),
        }),
        # Tronco
        node("trunk-brujula", f"BRÚJULA · {ctrl.get('effective_mode', 'SOFT')}", "trunk", "ok", {
            "tipo": "Tronco · Controlador Soft/Hard",
            "solicitado": ctrl.get("requested_mode"),
            "efectivo": ctrl.get("effective_mode"),
            "permiso_solicitado": (ctrl.get("permission") or {}).get("requested"),
            "permiso_efectivo": (ctrl.get("permission") or {}).get("effective"),
            "jz062_suspendido": ctrl.get("hard_activation_suspended", True),
            "interlocks": "STOP + allowed_paths + Zero-DTR activos",
            "bloqueos": ctrl.get("blocked_reasons", []),
        }),
        # Hojas (Agentes)
        node("leaf-ollama", "Ollama Local", "leaves",
             "ok" if (ol.get("online") and (mem.get("free_gb") or 0) >= 2.6) else "warn", {
            "tipo": "Hoja · Agente Local L1",
            "online": ol.get("online"),
            "modelos": ol.get("installed", []),
            "ram_guard": "PERMITIDO" if (mem.get("free_gb") or 0) >= 2.6 else "BLOQUEADO (<2.6 GB)",
        }),
        node("leaf-agy", "Antigravity L2", "leaves",
             "ok" if (provs.get("agy") or {}).get("status") == "INSTALLED" else "warn", {
            "tipo": "Hoja · Agente Investigación/Ejecución L2",
            "binario": (provs.get("agy") or {}).get("status", "UNKNOWN"),
        }),
        node("leaf-codex", "Codex Auditor L3", "leaves",
             "ok" if (provs.get("codex") or {}).get("status") == "INSTALLED" else "warn", {
            "tipo": "Hoja · Auditor Independiente Read-Only L3",
            "binario": (provs.get("codex") or {}).get("status", "UNKNOWN"),
        }),
        node("leaf-jardinero", "Jardinero", "leaves", "ok", {
            "tipo": "Hoja · Organizador Macetas (pythonw silencioso)",
            "frecuencia": "cada 60 min (sin ventana)",
        }),
        # Semillas (Tareas)
        node("seed-sat-001", f"Tareas ({len(jobs)})", "seeds",
             "ok" if orch_health.get("supervisor") == "RUNNING" else "warn", {
            "tipo": "Semilla · Cola SQLite Durable",
            "supervisor": orch_health.get("supervisor"),
            "receptores": orch_health.get("receiver_count"),
            "trabajos_recientes": [f"{j.get('run_id')} ({j.get('state')})" for j in jobs[:5]],
            "certificacion_8h": orch_health.get("duration_certification"),
        }),
        # Frutos (Entregables)
        node("fruit-audit", "Dictamen Auditoría", "fruits", "ok", {
            "tipo": "Fruto · Veredicto Independiente",
            "politica": "APPROVED obligatorio antes de PASS",
        }),
        node("fruit-pdf", f"Informes PDF ({len(deliveries)})", "fruits", "ok", {
            "tipo": "Fruto · Reporte PDF UTF-8",
            "entregas_registradas": len(deliveries),
        }),
        node("fruit-voice", "Nota de Voz ES", "fruits", "ok", {
            "tipo": "Fruto · Audio Contextual Piper/Opus",
            "idioma": "es-MX",
        }),
    ]

    # Ramas (Workflows)
    for idx, wf in enumerate(store.get("workflows") or _default_workflows()):
        nid = f"branch-{wf['id']}"
        if nid not in positions:
            positions[nid] = {"x": 240 + idx * 195, "y": 245}
        nodes.append(node(nid, wf["name"], "branches", "ok" if wf.get("enabled", True) else "paused", {
            "tipo": "Rama · Workflow Editable",
            "workflow_id": wf["id"],
            "habilitado": wf.get("enabled", True),
            "clase_recurso": wf.get("task_class", "light_task"),
            "pasos": wf.get("steps", []),
            "descripcion": wf.get("description", ""),
            "requiere_hard": bool(wf.get("requires_hard", False)),
        }))

    return {
        "status": "ok",
        "revision": store.get("revision", 1),
        "updated_at": store.get("updated_at"),
        "layers": LAYER_META,
        "nodes": nodes,
        "edges": store.get("edges") or _default_edges(),
        "workflows": store.get("workflows") or _default_workflows(),
        "history_count": _count_history(),
        "resources": res,
    }


def _count_history() -> int:
    if not HISTORY_FILE.is_file():
        return 0
    try:
        return sum(1 for line in HISTORY_FILE.read_text(encoding="utf-8").splitlines() if line.strip())
    except OSError:
        return 0


def save_layout(positions_patch: dict[str, dict[str, float]]) -> dict[str, Any]:
    if not isinstance(positions_patch, dict):
        raise ValueError("positions_invalid")
    with _LOCK:
        store = load_store()
        pos = store.setdefault("positions", {})
        for nid, coords in positions_patch.items():
            if not isinstance(nid, str) or len(nid) > 80 or not isinstance(coords, dict):
                continue
            pos[nid] = {"x": round(float(coords.get("x", 0)), 1), "y": round(float(coords.get("y", 0)), 1)}
        store["updated_at"] = _utcnow()
        _atomic_write(CANVAS_FILE, store)
    return {"status": "ok", "saved": len(positions_patch), "revision": store["revision"]}


def mutate_edge(action: str, source: str, target: str, label: str = "enlace") -> dict[str, Any]:
    if action not in {"connect", "disconnect"}:
        raise ValueError("edge_action_invalid")
    if not source or not target or source == target:
        raise ValueError("edge_endpoints_invalid")
    with _LOCK:
        store = load_store()
        _append_history(copy.deepcopy(store), f"edge_{action}:{source}->{target}")
        edges = list(store.get("edges", []))
        if action == "connect":
            if any(e["source"] == source and e["target"] == target for e in edges):
                return {"status": "ok", "changed": False, "edges": edges, "revision": store["revision"]}
            # Simple cycle guard: reject direct reverse edge
            if any(e["source"] == target and e["target"] == source for e in edges):
                raise ValueError("direct_cycle_not_allowed")
            edges.append({
                "id": f"e-{uuid.uuid4().hex[:8]}",
                "source": source,
                "target": target,
                "label": str(label)[:40] or "enlace",
                "kind": "custom",
            })
        else:
            edges = [e for e in edges if not (e["source"] == source and e["target"] == target)]
        store["edges"] = edges
        store["revision"] = int(store.get("revision", 1)) + 1
        store["updated_at"] = _utcnow()
        _atomic_write(CANVAS_FILE, store)
        return {"status": "ok", "changed": True, "edges": edges, "revision": store["revision"]}


def validate_workflow(wf: dict[str, Any], *, project: str | None = None) -> dict[str, Any]:
    """Validate workflow schema, DAG acyclicity, JZ-062 suspension, and physical interlocks."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(wf, dict):
        return {"valid": False, "errors": ["workflow_must_be_object"], "warnings": []}
    wf_id = str(wf.get("id", "")).strip()
    name = str(wf.get("name", "")).strip()
    steps = wf.get("steps")
    if not wf_id or len(wf_id) > 64:
        errors.append("workflow_id_invalid")
    if not name or len(name) > 120:
        errors.append("workflow_name_invalid")
    if not isinstance(steps, list) or len(steps) < 2:
        errors.append("workflow_requires_at_least_2_steps")
    else:
        if len(steps) != len(set(steps)):
            errors.append("workflow_contains_cycle_or_duplicate_step")
    raw_blob = json.dumps(wf, ensure_ascii=False).lower()
    for tok in FORBIDDEN_INTERLOCK_TOKENS:
        if tok in raw_blob:
            errors.append(f"physical_or_policy_interlock_violation:{tok}")
    if wf.get("requires_hard") and brujula_controller.HARD_ACTIVATION_SUSPENDED:
        errors.append("jz062_hard_activation_suspended")
    ctrl = brujula_controller.status(project=project)
    if ctrl["effective"]["hard_enabled"] is False and wf.get("requires_hard"):
        warnings.append("Hard efectivo bloqueado por suspensión JZ-062.")
    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings, "controller_effective": ctrl["effective_mode"]}


def simulate_workflow(wf: dict[str, Any], *, project: str | None = None) -> dict[str, Any]:
    """Dry-run a workflow against live resource budgets and controller permissions."""
    val = validate_workflow(wf, project=project)
    rm = resource_manager.get_manager()
    snap = rm.snapshot(use_cache=False)
    task_class = str(wf.get("task_class", "light_task"))
    admission = rm.admit_task(task_class, snapshot=snap)
    trace = []
    for idx, step in enumerate(wf.get("steps") or [], 1):
        step_status = "PASS"
        note = "Ejecutable dentro del alcance actual"
        if step == "leaf-ollama" and (snap.get("memory", {}).get("free_gb") or 0) < 2.6:
            step_status = "DEFER"
            note = "RAM libre < 2.6 GB: saltar Ollama L1 y usar alternativa compatible"
        trace.append({"order": idx, "node": step, "status": step_status, "note": note})
    overall = "BLOCKED" if not val["valid"] else ("PASS" if admission["admitted"] else "DEFER")
    return {
        "status": "ok",
        "simulation_verdict": overall,
        "validation": val,
        "resource_admission": admission,
        "pressure_mode": snap.get("pressure_mode"),
        "trace": trace,
    }


def apply_workflow(wf: dict[str, Any], *, project: str | None = None) -> dict[str, Any]:
    val = validate_workflow(wf, project=project)
    if not val["valid"]:
        return {"status": "rejected", "validation": val}
    with _LOCK:
        store = load_store()
        _append_history(copy.deepcopy(store), f"apply_workflow:{wf['id']}")
        workflows = [w for w in store.get("workflows", []) if w.get("id") != wf["id"]]
        clean_wf = {
            "id": str(wf["id"]).strip(),
            "name": str(wf["name"]).strip(),
            "enabled": bool(wf.get("enabled", True)),
            "task_class": str(wf.get("task_class", "light_task")),
            "steps": [str(s).strip() for s in wf["steps"]],
            "description": str(wf.get("description", ""))[:300],
            "requires_hard": bool(wf.get("requires_hard", False)),
        }
        workflows.append(clean_wf)
        store["workflows"] = workflows
        store["revision"] = int(store.get("revision", 1)) + 1
        store["updated_at"] = _utcnow()
        _atomic_write(CANVAS_FILE, store)
    return {"status": "ok", "applied": clean_wf, "revision": store["revision"], "validation": val}


def rollback_last() -> dict[str, Any]:
    with _LOCK:
        if not HISTORY_FILE.is_file():
            return {"status": "noop", "reason": "no_history_available"}
        lines = [ln for ln in HISTORY_FILE.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            return {"status": "noop", "reason": "no_history_available"}
        last = json.loads(lines[-1])
        restored = last["snapshot"]
        restored["updated_at"] = _utcnow()
        _atomic_write(CANVAS_FILE, restored)
        HISTORY_FILE.write_text("\n".join(lines[:-1]) + ("\n" if len(lines) > 1 else ""), encoding="utf-8")
        return {"status": "ok", "restored_revision": restored.get("revision"), "reason": last.get("reason")}
