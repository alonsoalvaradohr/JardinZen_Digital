#!/usr/bin/env python3
"""Visor web local, de solo lectura, para el estado real de Jardinero."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sqlite3
from contextlib import closing
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import socket
import threading
import inventario
import proyectos
import propuestas
import brain
import jardinero
import grafo_simbolico
import brujula_telegram
import hardware_gates
import brujula_controller
import resource_manager
import ollama_lifecycle
import ollama_model_control
import ollama_calibration
import quota_status
import testbench_ingress
import terreno_graph
import win_process

HOST = "127.0.0.1"
PORT = int(os.environ.get("JARDINERO_VIEWER_PORT", "8765"))
HERE = Path(__file__).resolve().parent
BENCHMARK_INGRESS = testbench_ingress.BenchmarkIngress(HERE)
HTML = HERE / "visor.html"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
DISPATCH_CONTROL_LOCK=threading.RLock()
RUNTIME_FILE = STATE_DIR / "runtime.json"
DB_FILE = STATE_DIR / "index.sqlite3"
STATE_JSON = STATE_DIR / "STATE.json"
_START_TIME = time.monotonic()
_task_cache = {"at": 0.0, "value": {"registered": None, "state": "deferred_to_diagnostics", "source": "cache"}}
_visor_task_cache = {"at": 0.0, "value": {"registered": None, "state": "deferred_to_diagnostics", "source": "cache"}}
_alias_cache = {"at": 0.0, "value": {}}
_hardware_cache = {"at": 0.0, "value": {}}
_ollama_cache = {"at": 0.0, "value": {"online": False, "models": []}}


def hardware_health(force_refresh: bool = False):
    """Consulta pasiva de puertos COM vía Registro nativo (0 PowerShell, cacheada 30s)."""
    now = time.monotonic()
    if not force_refresh and _hardware_cache["value"] and (now - _hardware_cache["at"] < 30):
        return _hardware_cache["value"]
    try:
        val = hardware_gates.preflight_com_ports()
    except Exception as exc:
        val = {"status": "error", "error": str(exc), "total_ports": 0, "ports": [], "summary": []}
    _hardware_cache.update(at=now, value=val)
    return val


def check_alias_status(domain: str = "jardin-zen.test") -> dict:
    """Inspecciona con precisión el estado del alias RFC 2606 sin confundir estático con DNS real."""
    now = time.monotonic()
    if now - _alias_cache["at"] < 10:
        return _alias_cache["value"]

    hosts_file = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "drivers" / "etc" / "hosts"
    configured = False
    configured_ip = None
    if hosts_file.is_file():
        try:
            content = hosts_file.read_text(encoding="utf-8", errors="replace")
            for line in content.splitlines():
                line = line.strip()
                if line.startswith("#"):
                    continue
                parts = line.split()
                if len(parts) >= 2 and parts[1].lower() == domain.lower():
                    configured = True
                    configured_ip = parts[0]
                    break
        except OSError:
            pass

    resolved = False
    resolved_ip = None
    error_msg = None
    try:
        resolved_ip = socket.gethostbyname(domain)
        resolved = (resolved_ip in ("127.0.0.1", "::1"))
    except socket.gaierror as e:
        error_msg = str(e)
    except OSError as e:
        error_msg = str(e)

    res = {
        "domain": domain,
        "configured": configured,
        "configured_ip": configured_ip,
        "resolved": resolved,
        "resolved_ip": resolved_ip,
        "error": error_msg,
        "elevation_required": not configured,
        "standard_url": f"http://localhost:{PORT}",
        "alias_url": f"http://{domain}:{PORT}"
    }
    _alias_cache.update(at=now, value=res)
    return res


def brujula_history(limit: int = 50) -> dict:
    """Recupera la trazabilidad de mutaciones y decisiones de agentes locales bajo BRÚJULA."""
    mutations = []
    decisions = []
    excluded_test_fixtures = 0
    brain_db = STATE_DIR / "brain.sqlite3"
    index_db = STATE_DIR / "index.sqlite3"

    if brain_db.is_file():
        try:
            # En Windows con bases WAL masivas (15GB+), el modo immutable=1 o ro evita
            # bloqueos de lectura al consultar trazabilidad de mutaciones
            uri = f"file:{brain_db.resolve().as_posix()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
                db.row_factory = sqlite3.Row
                excluded_test_fixtures += db.execute(
                    "SELECT count(*) FROM agent_mutations "
                    "WHERE COALESCE(agent_id,'') LIKE 'test-%' "
                    "OR COALESCE(client_name,'') LIKE 'unit-test%'"
                ).fetchone()[0]
                rows = db.execute(
                    "SELECT id, ticket, agent_id, client_name, model, operation, target_path, "
                    "before_sha256, after_sha256, evidence, status, recorded_at, details "
                    "FROM agent_mutations "
                    "WHERE COALESCE(agent_id,'') NOT LIKE 'test-%' "
                    "AND COALESCE(client_name,'') NOT LIKE 'unit-test%' "
                    "ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
                mutations = [dict(r) for r in rows]
        except (sqlite3.Error, OSError):
            pass

    if index_db.is_file():
        try:
            uri = index_db.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
                db.row_factory = sqlite3.Row
                excluded_test_fixtures += db.execute(
                    "SELECT count(*) FROM decision_history "
                    "WHERE lower(COALESCE(src,'')) LIKE '%archivo_prueba%' "
                    "OR lower(COALESCE(notes,'')) LIKE '%inspección de pinout%'"
                ).fetchone()[0]
                rows = db.execute(
                    "SELECT id, src, previous_status, new_status, action, reason, destination, "
                    "recorded_at, notes, feedback_payload, chosen_destination "
                    "FROM decision_history "
                    "WHERE lower(COALESCE(src,'')) NOT LIKE '%archivo_prueba%' "
                    "AND lower(COALESCE(notes,'')) NOT LIKE '%inspección de pinout%' "
                    "ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
                decisions = [dict(r) for r in rows]
        except (sqlite3.Error, OSError):
            pass

    return {
        "ok": True,
        "build": "jz037-brujula-aci-v1",
        "agent_mutations": mutations,
        "decision_history": decisions,
        "total_mutations": len(mutations),
        "total_decisions": len(decisions),
        "excluded_test_fixtures": excluded_test_fixtures
    }


def brujula_handoffs_history(limit: int = 50, ticket: Optional[str] = None, project: Optional[str] = None):
    """
    Retorna el historial estructurado de handoffs de 5 líneas desde brujula_handoffs
    en brain.sqlite3, con modo de lectura no bloqueante (immutable=1 o mode=ro).
    """
    brain_db = STATE_DIR / "brain.sqlite3"
    handoffs = []
    excluded_test_fixtures = 0

    if brain_db.is_file():
        try:
            uri = f"file:{brain_db.resolve().as_posix()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db:
                db.row_factory = sqlite3.Row
                # Excluir fixtures de pruebas
                excluded_test_fixtures += db.execute(
                    "SELECT count(*) FROM brujula_handoffs "
                    "WHERE COALESCE(agent_id,'') LIKE 'test-%' "
                    "OR COALESCE(ticket,'') LIKE 'test-%'"
                ).fetchone()[0]

                query = (
                    "SELECT id, ticket, project, objetivo, punto, visto, causa, siguiente, "
                    "quota_open_pct, quota_close_pct, hardware_trips, load_minutes, "
                    "commit_sha, agent_id, model, created_at "
                    "FROM brujula_handoffs "
                    "WHERE COALESCE(agent_id,'') NOT LIKE 'test-%' "
                    "AND COALESCE(ticket,'') NOT LIKE 'test-%' "
                )
                params: List[Any] = []
                if ticket:
                    query += "AND ticket = ? "
                    params.append(ticket)
                if project:
                    query += "AND project = ? "
                    params.append(project)

                query += "ORDER BY id DESC LIMIT ?"
                params.append(limit)

                rows = db.execute(query, tuple(params)).fetchall()
                for r in rows:
                    h = dict(r)
                    h["summary_5_lines"] = (
                        f"OBJETIVO:  {h.get('objetivo', '')}\n"
                        f"PUNTO:     {h.get('punto', '')}\n"
                        f"VISTO:     {h.get('visto', '')}\n"
                        f"CAUSA:     {h.get('causa', '')}\n"
                        f"SIGUIENTE: {h.get('siguiente', '')}"
                    )
                    handoffs.append(h)
        except (sqlite3.Error, OSError):
            pass

    return {
        "ok": True,
        "build": "jz037-brujula-aci-v1",
        "handoffs": handoffs,
        "total_handoffs": len(handoffs),
        "excluded_test_fixtures": excluded_test_fixtures
    }


def read_json(path: Path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return fallback


def ollama_health(force_refresh: bool = False):
    now = time.monotonic()
    if not force_refresh and _ollama_cache["at"] > 0 and (now - _ollama_cache["at"] < 15):
        return _ollama_cache["value"]
    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as response:
            payload = json.load(response)
        val = {"online": True, "models": [m.get("name", "") for m in payload.get("models", [])]}
    except (OSError, ValueError, TimeoutError):
        val = {"online": False, "models": []}
    _ollama_cache.update(at=now, value=val)
    return val


def _query_schtasks_silent(task_name: str) -> dict:
    """Consulta schtasks.exe con CREATE_NO_WINDOW (nunca PowerShell) bajo demanda."""
    try:
        res = win_process.run_silent(
            ["schtasks.exe", "/Query", "/TN", task_name, "/FO", "LIST", "/V"],
            timeout=5,
            check=False,
            encoding="oem" if os.name == "nt" else "utf-8",
            errors="replace",
        )
        if res.returncode != 0 or not res.stdout.strip():
            return {"registered": False, "source": "schtasks_silent"}
        fields: dict[str, str] = {}
        for line in res.stdout.splitlines():
            if ":" in line:
                k, _, v = line.partition(":")
                fields[k.strip().lower()] = v.strip()

        def _pick(*needles: str) -> str:
            for k, v in fields.items():
                if any(n in k for n in needles):
                    return v
            return ""

        state = _pick("status", "estado") or "Ready"
        last_run = _pick("last run time", "ltima hora de ejecuci")
        next_run = _pick("next run time", "xima hora de ejecuci")
        last_result = _pick("last result", "ltimo resultado")
        return {
            "registered": True,
            "state": state,
            "lastRun": last_run,
            "nextRun": next_run,
            "lastResult": last_result,
            "source": "schtasks_silent",
        }
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {"registered": None, "state": "UNVERIFIED", "source": "schtasks_silent"}


def task_health(allow_subprocess: bool = False):
    """Consulta de tarea JardinZen_Jardinero sin lanzar PowerShell en refrescos de GUI."""
    now = time.monotonic()
    if _task_cache["at"] > 0 and (now - _task_cache["at"] < 300):
        return _task_cache["value"]
    if not allow_subprocess:
        state_data = read_json(STATE_JSON, {})
        val = {
            "registered": None,
            "state": "Ready" if state_data else "deferred_to_diagnostics",
            "lastRun": state_data.get("updated_at") or state_data.get("last_run"),
            "source": "state_json_zero_subprocess",
        }
        return val
    value = _query_schtasks_silent("JardinZen_Jardinero")
    _task_cache.update(at=now, value=value)
    return value


def visor_task_health(allow_subprocess: bool = False):
    """Consulta del autoinicio del visor vía winreg nativo (0 PowerShell)."""
    now = time.monotonic()
    if _visor_task_cache["at"] > 0 and (now - _visor_task_cache["at"] < 300):
        return _visor_task_cache["value"]
    run_cmd = win_process.read_hkcu_run("JardinZen_Visor")
    if run_cmd:
        value = {"registered": True, "state": "Ready", "mode": "hkcu_run_native", "source": "winreg"}
        _visor_task_cache.update(at=now, value=value)
        return value
    if not allow_subprocess:
        return {"registered": False, "state": "not_in_hkcu_run", "source": "winreg"}
    value = _query_schtasks_silent("JardinZen_Visor")
    _visor_task_cache.update(at=now, value=value)
    return value


def liveness_snapshot() -> dict:
    """Liveness puro: instantáneo, cero subprocesos, cero bloqueos de BD."""
    return {
        "ok": True,
        "status": "alive",
        "app": "JardineroVisor",
        "pid": os.getpid(),
        "uptime_seconds": round(time.monotonic() - _START_TIME, 2),
        "host": HOST,
        "port": PORT,
    }


def readiness_snapshot() -> dict:
    """Readiness separado de liveness y diagnóstico hardware (0 PowerShell)."""
    sqlite_ok = False
    if DB_FILE.is_file():
        try:
            uri = DB_FILE.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
                db.execute("PRAGMA query_only=ON")
                db.execute("SELECT 1").fetchone()
                sqlite_ok = True
        except (sqlite3.Error, OSError):
            sqlite_ok = False
    brain_present = (STATE_DIR / "brain.sqlite3").is_file()
    ollama = ollama_health()
    alias = check_alias_status()
    orch = orchestrator_snapshot()
    ready = sqlite_ok or brain_present
    return {
        "ok": ready,
        "status": "ready" if ready else "degraded",
        "sqlite_index": sqlite_ok,
        "brain_db_present": brain_present,
        "ollama": ollama,
        "alias": alias,
        "supervisor": orch.get("health", {}).get("supervisor", "UNKNOWN"),
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def hardware_diagnostics_snapshot(refresh_tasks: bool = True) -> dict:
    """Diagnóstico de hardware y tareas bajo demanda (0 PowerShell)."""
    memory = {"available": False, "free_bytes": None, "total_bytes": None}
    if os.name == "nt":
        try:
            import ctypes
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MemoryStatus()
            st.dwLength = ctypes.sizeof(st)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                memory = {
                    "available": True,
                    "free_bytes": st.ullAvailPhys,
                    "total_bytes": st.ullTotalPhys,
                    "memory_load_pct": st.dwMemoryLoad,
                }
        except Exception:
            pass
    return {
        "ok": True,
        "cpu_count": os.cpu_count(),
        "memory": memory,
        "power": power_snapshot(),
        "gpu": brain.ollama_runtime(),
        "hardware_com_ports": hardware_health(force_refresh=True),
        "tasks": {
            "jardinero": task_health(allow_subprocess=refresh_tasks),
            "visor": visor_task_health(allow_subprocess=refresh_tasks),
        },
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def pot_items(roots):
    pots = []
    for index, raw in enumerate(roots):
        path = Path(raw)
        try:
            items = sorted(path.iterdir(), key=lambda p: p.name.lower()) if path.is_dir() else []
        except OSError:
            items = []
        visible = [p for p in items if not p.name.startswith(".")]
        pots.append({
            "label": "Maceta de Descargas" if index == 0 else "Maceta del Escritorio" if index == 1 else f"Maceta {index + 1}",
            "path": str(path), "exists": path.is_dir(), "count": len(visible),
            "items": [{"name": p.name, "kind": "carpeta" if p.is_dir() else (p.suffix.lstrip(".").upper() or "ARCHIVO"),
                       "bytes": p.stat().st_size if p.is_file() else 0,
                       "modified": datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat()}
                      for p in visible[:30] if _stat_ok(p)]
        })
    return pots


def _stat_ok(path):
    try:
        path.stat()
        return True
    except OSError:
        return False


def overview():
    runtime = read_json(RUNTIME_FILE, {})
    state = read_json(STATE_JSON, {})
    run = read_json(STATE_DIR / "RUN.json", {})
    pots = pot_items(runtime.get("pots", []))
    alias_info = check_alias_status()
    hw_info = hardware_health()
    runtime_ollama = brain.ollama_runtime()
    payload = {"ok": True, "app": "JardineroVisor", "state": state,
               "garden_root": runtime.get("garden_root", str(Path.home() / "JardinZen")),
               "pots": pots, "health": {"sqlite": False, "ollama": ollama_health(),
                                        "tensor_scheduler": runtime_ollama.get("tensor_scheduler", {}),
                                        "hardware_com_ports": hw_info},
               "task": task_health(), "visor_task": visor_task_health(),
               "alias": alias_info,
               "brujula": brujula_history(15),
               "run": run, "run_events": recent_run_events(),
               "forest": [], "moves": [], "reviews": [], "totals": {"documents": 0, "moves": 0, "chunks": 0,
                   "embeddings": 0, "reviews": 0, "pot_items": sum(p["count"] for p in pots)}}
    payload["inventory"] = inventario.status()
    payload["garden"] = proyectos.overview()
    if not DB_FILE.exists():
        payload["error"] = "Aún no existe el índice local. Ejecuta primero INICIAR.cmd."
        return payload
    try:
        uri = DB_FILE.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=2)) as db:
            db.row_factory = sqlite3.Row
            # quick_check recorre páginas de toda la base en cada refresco del
            # dashboard; en el índice real esto bloquea la primera carga. La
            # integridad completa se ejecuta como tarea explícita de auditoría.
            db.execute("PRAGMA query_only=ON")
            db.execute("SELECT 1").fetchone()
            payload["health"]["sqlite"] = True
            payload["health"]["sqlite_check"] = "conexión de solo lectura; integridad completa no ejecutada"
            totals = db.execute("""SELECT (SELECT count(*) FROM docs) documents,
                (SELECT count(*) FROM moves WHERE status='COMPLETE') moves,
                (SELECT count(*) FROM chunks) chunks,
                (SELECT count(*) FROM chunks WHERE embedding IS NOT NULL) embeddings,
                (SELECT count(*) FROM decisions WHERE status='REVIEW') reviews""").fetchone()
            payload["totals"].update(dict(totals))
            payload["forest"] = [dict(row) for row in db.execute("""SELECT domain, project, count(*) AS documents,
                max(created_at) AS latest FROM docs GROUP BY domain, project ORDER BY domain, project""")]
            payload["moves"] = [dict(row) for row in db.execute("""SELECT src, dest, digest, status, created_at
                FROM moves ORDER BY created_at DESC LIMIT 40""")]
            payload["reviews"] = [dict(row) for row in db.execute("""SELECT src, status, reason, seen_at,
                human_reason, category, evidence, proposed_domain, proposed_project, proposed_destination,
                confidence, user_action, action_notes, action_at FROM decisions
                WHERE status='REVIEW' ORDER BY seen_at DESC""")]
            payload["review_queue"] = {"items": payload["reviews"], "total_in_review": payload["totals"]["reviews"]}
    except (sqlite3.Error, OSError) as exc:
        payload["error"] = f"No se pudo leer SQLite en modo seguro: {exc}"
    return payload


def recent_run_events(limit=12):
    logs = STATE_DIR / "logs"
    try:
        files = sorted(logs.glob("jardinero-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        events = []
        for path in files:
            raw = path.read_bytes()[-128_000:].decode("utf-8", errors="replace")
            for line in reversed(raw.splitlines()):
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                events.append({k: item[k] for k in ("time", "event", "source", "reason", "error", "confidence", "domain", "project") if k in item})
                if len(events) >= limit:
                    return list(reversed(events))
        return list(reversed(events))
    except OSError:
        return []


def terreno_snapshot(project: str | None = None) -> dict:
    """Observability for TERRENO; all factory state is read through SQLite mode=ro."""
    import brujula_router

    controller = brujula_controller.status(project=project, repo_root=HERE)
    providers = {}
    for name in ("codex", "agy", "claude", "ollama"):
        binary = brujula_router.resolve_provider_binary(name)
        providers[name] = {"status": "INSTALLED" if binary else "MISSING_BINARY"}

    memory = {"available": False, "free_bytes": None, "total_bytes": None}
    if os.name == "nt":
        try:
            import ctypes
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                memory = {"available": True, "free_bytes": status.ullAvailPhys, "total_bytes": status.ullTotalPhys}
        except Exception:
            pass

    runs = {"status": "unavailable", "items": [], "reason": "factory_state.sqlite3 no existe"}
    try:
        import brujula_state
        db = brujula_state.get_factory_db_path()
        if db.is_file():
            uri = f"file:{db.resolve().as_posix()}?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=2)) as con:
                con.row_factory = sqlite3.Row
                rows = con.execute("""SELECT run_id,ticket,state,created_at,updated_at,hitl_approved
                    FROM factory_runs WHERE state NOT IN ('S_COMPLETED')
                    ORDER BY updated_at DESC LIMIT 30""").fetchall()
            runs = {"status": "ok", "items": [dict(row) for row in rows], "count": len(rows)}
    except (sqlite3.Error, OSError, RuntimeError) as exc:
        runs = {"status": "error", "items": [], "reason": type(exc).__name__}

    tickets = []
    try:
        tickets = sorted(path.stem for path in (HERE / "tickets" / "active").glob("JZ-*.md"))
    except OSError:
        pass
    queues = {}
    for name, get_status in (("second_brain", brain.status), ("projects", proyectos.status),
                             ("proposals", propuestas.status), ("inventory", inventario.status)):
        try:
            value = get_status()
            queues[name] = {key: value[key] for key in ("status", "job_id", "processed", "total", "scanned", "pending_embeddings", "updated_at") if key in value}
        except Exception as exc:
            queues[name] = {"status": "error", "reason": type(exc).__name__}
    try:
        project_catalog = proyectos.overview(limit=400)
    except Exception as exc:
        project_catalog = {"status": "error", "items": [], "reason": type(exc).__name__}
    try:
        queues["scheduler"] = brain.tensor_scheduler_status()
    except Exception as exc:
        queues["scheduler"] = {"status": "error", "reason": type(exc).__name__}

    log_events = [{key: event[key] for key in ("time", "event", "reason", "error", "confidence", "domain", "project") if key in event}
                  for event in recent_run_events(20)]
    res_snap = resource_manager.get_manager().snapshot(use_cache=True)
    ollama_elig = resource_manager.get_manager().evaluate_ollama_eligibility(controller_status=controller, snapshot=res_snap)
    return {"status": "ok", "controller": controller, "providers": providers,
            "resources": {"cpu_count": os.cpu_count(), "memory": memory,
                          "gpu": brain.ollama_runtime(), "com_ports": hardware_health(),
                          "power": power_snapshot(), "manager": res_snap,
                          "ollama_eligibility": ollama_elig},
            "queues": queues, "projects": project_catalog, "tickets": tickets, "runs": runs,
            "logs": log_events,
            "recovery": {"status": "tiered_l0_l4_ready",
                         "reason": "Recuperación escalonada L0-L4 disponible; JZ-062 Hard permanece suspendido"},
            "machine_states": list(brujula_state.STATES) if "brujula_state" in locals() else []}


def power_snapshot() -> dict:
    """Read-only Windows power state; never mix it with Harness availability."""
    if os.name != "nt":
        return {"status": "unavailable", "source": "Windows power API required"}
    try:
        import ctypes
        class PowerStatus(ctypes.Structure):
            _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                        ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                        ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]
        value = PowerStatus()
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(value)):
            return {"status": "unavailable", "source": "GetSystemPowerStatus"}
        power = {0: "battery", 1: "AC", 255: "unknown"}.get(value.ACLineStatus, "unknown")
        return {"status": "ok", "power_source": power,
                "battery_percent": None if value.BatteryLifePercent == 255 else value.BatteryLifePercent,
                "battery_present": value.BatteryFlag not in (128, 255), "source": "Windows power API"}
    except Exception as exc:
        return {"status": "unavailable", "source": type(exc).__name__}


def _production_cache_view(db, *, now=None):
    """Read only the versioned aggregate, not a cached supervisor module or job payload."""
    missing={"version":1,"status":"STALE_OR_NOT_OBSERVED","factor":None,"factor_status":"NOT_MEASURED","current":None,
             "provider":{"local":{"eligible":None,"productive_seconds":None},"remote":{"eligible":None,"productive_seconds":None}}}
    try:
        row=db.execute("SELECT value,updated_at FROM supervisor_meta WHERE key='production_status_v1' AND length(value)<=16384").fetchone()
        if not row:return missing
        stamp=datetime.fromisoformat(row[1]);now=time.time() if now is None else now
        if stamp.tzinfo is None or not 0<=now-stamp.timestamp()<=120:return missing
        d=json.loads(row[0])
        if not isinstance(d,dict) or type(d.get("version")) is not int or d["version"]!=1 or d.get("factor") is not None:return missing
        status=d.get("status")
        if status not in {"OBSERVED_UNCALIBRATED","NO_OBSERVATION","NO_TELEMETRY_SCHEMA_OR_INVALID"}:return missing
        out={**missing,"status":status,"cache_age_seconds":round(now-stamp.timestamp(),1),
            "nominal_capacity_per_hour":None,"human_accepted_units":None,"productive_seconds":None,"idle_with_verified_eligible_seconds":None}
        def number(v,upper=1e12):return v if type(v) in (int,float) and 0<=v<=upper else None
        cats={"PAUSED","ACTIVE_UNVERIFIED","ACTIVE_STALLED_UNVERIFIED","IDLE_QUEUE_DUE_UNVERIFIED","WAIT_HELD","IDLE_NO_DEMAND"}
        window=d.get("window_seconds");out["window_seconds"]=window if type(window) is int and 60<=window<=86400 else None
        for k in ("unobserved_seconds","closed_attempt_wall_seconds","delivered_complete_attempt_wall_seconds"):out[k]=number(d.get(k))
        for k in ("observed_attempts","delivered_complete_units"):
            v=d.get(k);out[k]=v if type(v) is int and 0<=v<=1000000000 else None
        sample=d.get("sampled_seconds");out["sampled_seconds"]={k:v for k,v in sample.items() if k in cats and number(v,86400) is not None} if isinstance(sample,dict) else {}
        if out["window_seconds"] is None or sum(out["sampled_seconds"].values())>out["window_seconds"] or (out["unobserved_seconds"] is not None and out["unobserved_seconds"]>out["window_seconds"]):
            out["sampled_seconds"]={};out["unobserved_seconds"]=None
        cur=d.get("current")
        if status=="OBSERVED_UNCALIBRATED" and isinstance(cur,dict) and cur.get("category") in cats:
            out["current"]={"category":cur["category"],"eligible_due":None}
            for k in ("queue_due","active","stalled","held","wait_quota","wait_resource"):
                v=cur.get(k);out["current"][k]=v if type(v) is int and 0<=v<=1000000000 else None
        return out
    except (sqlite3.Error,ValueError,TypeError,OverflowError):return missing


def orchestrator_snapshot() -> dict:
    """Read supervisor health, jobs and receipts without initializing its DB."""
    orchestrator_root = Path(r"E:\alons\Downloads\Brujula-AI-Orchestrator")
    if not orchestrator_root.is_dir():
        return {"status": "unavailable", "jobs": [], "deliveries": []}
    if str(orchestrator_root) not in sys.path:
        sys.path.insert(0, str(orchestrator_root))
    try:
        import supervisor
        health = supervisor.supervisor_status()
        # Supervisor import may predate active release. Read only the versioned DB cache below.
        health["production"]={"version":1,"status":"STALE_OR_NOT_OBSERVED","factor":None,"factor_status":"NOT_MEASURED"}
        db_path = supervisor.DB_PATH
    except Exception as exc:
        return {"status": "error", "error": type(exc).__name__, "jobs": [], "deliveries": []}
    jobs = []
    deliveries: dict[str, dict] = {}
    if db_path.is_file():
        try:
            uri = db_path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
                db.row_factory = sqlite3.Row
                health["production"] = _production_cache_view(db)
                rows = db.execute("SELECT run_id,project_key,kind,state,attempts,created_at,updated_at FROM jobs ORDER BY created_at DESC LIMIT 20").fetchall()
                jobs = [dict(row) for row in rows]
                receipt_rows = db.execute("""SELECT r.run_id,r.channel,r.message_id,r.accepted_at,r.attempts,r.last_error,r.state,r.updated_at
                    FROM delivery_receipts r JOIN jobs j ON j.run_id=r.run_id
                    ORDER BY j.created_at DESC,r.channel LIMIT 60""").fetchall()
            for row in receipt_rows:
                item = dict(row)
                group = deliveries.setdefault(item["run_id"], {"run_id": item["run_id"], "channels": {}, "human_reception": "UNVERIFIED"})
                group["channels"][item["channel"]] = {
                    "state": item["state"], "api_accepted": item["state"] == "ACCEPTED",
                    "message_id": item["message_id"], "accepted_at": item["accepted_at"],
                    "attempts": item["attempts"], "updated_at": item["updated_at"],
                }
            for item in deliveries.values():
                safe_id = re.fullmatch(r"RUN-[A-Za-z0-9_-]+", item["run_id"])
                report = STATE_DIR / "orchestrator" / "deliveries" / item["run_id"] / f"{item['run_id']}.pdf"
                report_dir = report.parent
                if (safe_id and not report_dir.is_symlink() and not getattr(report_dir, "is_junction", lambda: False)()
                        and report.is_file() and not report.is_symlink()
                        and report.resolve(strict=True).is_relative_to(report_dir.resolve(strict=True))):
                    item["report_url"] = "/api/orchestrator/report?run_id=" + item["run_id"]
        except (sqlite3.Error, OSError):
            return {"status": "error", "error": "supervisor_db_read_failed", "health": health, "jobs": [], "deliveries": []}
    return {"status": "ok", "health": health, "jobs": jobs, "deliveries": list(deliveries.values())}


def wiki_list(query: str = "") -> dict:
    """List Markdown knowledge in docs and tickets; file contents stay inert."""
    roots = (HERE / "docs", HERE / "tickets")
    items = []
    needle = query.casefold().strip()[:120]
    skip = {".git", ".codex", ".agents", "scratch", "logs", "backups", "worktrees", "sessions"}
    for root in roots:
        if not root.is_dir() or root.is_symlink() or getattr(root, "is_junction", lambda: False)():
            continue
        for path in root.rglob("*.md"):
            try:
                relative = path.relative_to(HERE).as_posix()
                if any(part.casefold() in skip for part in Path(relative).parts):
                    continue
                components = [root.joinpath(*path.relative_to(root).parts[:index]) for index in range(1, len(path.relative_to(root).parts) + 1)]
                if any(part.is_symlink() or getattr(part, "is_junction", lambda: False)() for part in components):
                    continue
                if not path.resolve(strict=True).is_relative_to(HERE.resolve(strict=True)):
                    continue
                if needle and needle not in path.stem.casefold():
                    continue
                items.append({"path": relative, "title": path.stem, "modified": path.stat().st_mtime})
            except OSError:
                continue
    items.sort(key=lambda item: (item["path"].casefold()))
    return {"status": "ok", "source": "docs + tickets", "count": len(items), "items": items[:300]}


def wiki_read(relative: str) -> dict:
    from pathlib import PurePosixPath
    rel = PurePosixPath(relative)
    if rel.is_absolute() or ".." in rel.parts or not rel.parts or rel.suffix.lower() != ".md":
        raise ValueError("wiki_path_invalid")
    if rel.parts[0] not in {"docs", "tickets"}:
        raise ValueError("wiki_root_not_allowed")
    path = HERE.joinpath(*rel.parts)
    components = [HERE.joinpath(*rel.parts[:index]) for index in range(1, len(rel.parts) + 1)]
    if any(part.is_symlink() or getattr(part, "is_junction", lambda: False)() for part in components):
        raise ValueError("wiki_reparse_point_denied")
    real = path.resolve(strict=True)
    if not real.is_relative_to(HERE.resolve(strict=True)) or real.stat().st_size > 500_000:
        raise ValueError("wiki_file_out_of_scope")
    return {"status": "ok", "path": rel.as_posix(), "content": real.read_text(encoding="utf-8", errors="replace")[:200_000]}


def ollama_quiesced(ignore_task_id=None) -> bool:
    # STOP is the documented shared admission interlock. Require zero queued
    # runnable/leased jobs and observed resource workers before graceful stop.
    if not (STATE_DIR / "STOP").is_file():return False
    health=orchestrator_snapshot()
    if health.get("status")!="ok":return False
    counts=(health.get("health") or {}).get("queue")
    if not isinstance(counts,dict):return False
    terminal_or_blocked={"BLOCKED","COMPLETE","FAILED","CANCELLED","HALTED","REVIEW"}
    if any(str(k).upper() not in terminal_or_blocked and v for k,v in counts.items()):return False
    snapshot=resource_manager.get_manager().snapshot(use_cache=False)
    concurrency=snapshot.get("concurrency",{})
    active=concurrency.get("active_tasks")
    if ignore_task_id is not None:
        if not isinstance(active,dict) or any(k!=ignore_task_id for k in active):return False
    elif concurrency.get("active_count")!=0:return False
    return brain.status().get("status") in {"complete","not_started","stopped","paused","error","complete_with_errors"}


class Handler(BaseHTTPRequestHandler):
    server_version = "JardineroVisor/1.2"

    def _ollama_operator_boundary(self, action=False):
        # Browser-only local capability. Strict host/origin prevents remote and
        # cross-origin web callers; no token is persistent, logged, or shared.
        host=(self.headers.get("Host") or "").lower()
        allowed={f"127.0.0.1:{PORT}",f"localhost:{PORT}",f"jardin-zen.test:{PORT}"}
        if self.client_address[0]!="127.0.0.1" or host not in allowed or (self.headers.get("Sec-Fetch-Site") or "").lower()!="same-origin":
            return False
        if action and (self.headers.get("Origin") or "").lower()!=f"http://{host}":
            return False
        return True

    def do_GET(self):
        route = urlparse(self.path).path
        if route == "/benchmark":
            host=(self.headers.get("Host") or "").lower()
            if self.client_address[0]!="127.0.0.1" or host not in {f"127.0.0.1:{PORT}",f"localhost:{PORT}",f"jardin-zen.test:{PORT}"}:
                self._json({"status":"blocked","reason":"local_only"},403);return
            body=testbench_ingress.PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers();self.wfile.write(body);return
        if route == "/api/testbench/capability":
            if not self._ollama_operator_boundary():
                self._json({"status":"blocked","reason":"local_browser_required"},403);return
            payload, code=BENCHMARK_INGRESS.issue()
            self._json(payload,code);return
        if route=="/api/ollama/model":
            if not self._ollama_operator_boundary():
                self._json({"status":"error","reason":"control local reservado al visor"},403);return
            value=ollama_model_control.MODEL_CONTROL.status(authorize=True,quiesced=ollama_quiesced());value["calibration"]=ollama_calibration.CALIBRATION.rearm_status(authorize=True);self._json(value);return
        if route=="/api/quotas/status":
            if not self._ollama_operator_boundary():
                self._json({"status":"error","reason":"consulta local reservada al visor"},403);return
            self._json(quota_status.QUOTAS.status(refresh=parse_qs(urlparse(self.path).query).get("refresh",["0"])[0]=="1"));return
        if route=="/api/ollama/lifecycle":
            if not self._ollama_operator_boundary():
                self._json({"status":"error","reason":"control local reservado al visor"},403);return
            self._json(ollama_lifecycle.MANAGER.status(quiesced=ollama_quiesced(),authorize=True))
            return
        if route == "/api/orchestrator/status":
            self._json(orchestrator_snapshot())
            return
        if route == "/api/orchestrator/report":
            run_id = parse_qs(urlparse(self.path).query).get("run_id", [""])[0]
            if not re.fullmatch(r"RUN-[A-Za-z0-9_-]+", run_id):
                self._json({"status": "error", "error": "run_id_invalid"}, 400)
                return
            report = STATE_DIR / "orchestrator" / "deliveries" / run_id / f"{run_id}.pdf"
            try:
                if report.is_symlink() or getattr(report, "is_junction", lambda: False)():
                    raise ValueError("report_reparse_point_denied")
                real = report.resolve(strict=True)
                base = (STATE_DIR / "orchestrator" / "deliveries").resolve(strict=True)
                if not real.is_relative_to(base) or not real.is_file() or real.stat().st_size > 25 * 1024 * 1024:
                    raise ValueError("report_out_of_scope")
                data = real.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                self.send_header("Content-Disposition", f"attachment; filename=\"{run_id}.pdf\"")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (OSError, ValueError):
                self._json({"status": "not_found"}, 404)
            return
        if route == "/api/wiki/list":
            query = parse_qs(urlparse(self.path).query).get("q", [""])[0]
            self._json(wiki_list(query))
            return
        if route == "/api/wiki/read":
            relative = parse_qs(urlparse(self.path).query).get("file", [""])[0]
            try:
                self._json(wiki_read(relative))
            except (OSError, ValueError):
                self._json({"status": "error", "error": "wiki_document_unavailable"}, 404)
            return
        if route == "/static/cytoscape.min.js":
            asset = HERE / "static" / "cytoscape.min.js"
            if not asset.is_file() or asset.is_symlink():
                self.send_error(404)
                return
            data = asset.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=3600")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if route == "/api/resources/status":
            self._json(resource_manager.get_manager().snapshot(use_cache=False))
            return
        if route == "/api/terreno/graph":
            project = parse_qs(urlparse(self.path).query).get("project", [None])[0]
            try:
                t_snap = terreno_snapshot(project)
                o_snap = orchestrator_snapshot()
                w_snap = wiki_list()
                self._json(terreno_graph.build_live_graph(
                    terreno_data=t_snap,
                    orchestrator_data=o_snap,
                    resource_data=t_snap.get("resources", {}).get("manager"),
                    wiki_count=int(w_snap.get("count", 0)),
                ))
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 500)
            return
        if route == "/api/terreno/status":
            project = parse_qs(urlparse(self.path).query).get("project", [None])[0]
            try:
                self._json(terreno_snapshot(project))
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 500)
            return
        if route == "/api/liveness":
            self._json(liveness_snapshot())
            return
        if route == "/api/readiness":
            self._json(readiness_snapshot())
            return
        if route == "/api/diagnostics/hardware":
            refresh_tasks = parse_qs(urlparse(self.path).query).get("tasks", ["1"])[0] != "0"
            self._json(hardware_diagnostics_snapshot(refresh_tasks=refresh_tasks))
            return
        if route == "/api/health":
            alias_info = check_alias_status()
            hw_info = hardware_health()
            runtime_ollama = brain.ollama_runtime()
            self._json({"app": "JardineroVisor", "build": "JZ-041-tensor-scheduler-v1",
                        "liveness": "ok",
                        "uptime_seconds": round(time.monotonic() - _START_TIME, 2),
                        "proposal_build": propuestas.BUILD_ID, "proposal_api": True,
                        "brain_build": brain.BUILD_ID,
                        "daemon": {
                            "status": "healthy",
                            "single_instance": True,
                            "pid": os.getpid(),
                            "domain_alias": "jardin-zen.test"
                        },
                        "alias": alias_info,
                        "tensor_scheduler": runtime_ollama.get("tensor_scheduler", {}),
                        "hardware_com_ports": hw_info,
                        "host": HOST, "port": PORT})
            return
        if route == "/api/alias/status":
            self._json(check_alias_status())
            return
        if route == "/api/telegram/status":
            self._json(brujula_telegram.get_telegram_status())
            return
        if route == "/api/brujula/history":
            limit = int(parse_qs(urlparse(self.path).query).get("limit", [50])[0])
            self._json(brujula_history(limit))
            return
        if route == "/api/brujula/handoffs":
            qs = parse_qs(urlparse(self.path).query)
            limit = int(qs.get("limit", [50])[0])
            ticket = qs.get("ticket", [None])[0]
            project = qs.get("project", [None])[0]
            self._json(brujula_handoffs_history(limit=limit, ticket=ticket, project=project))
            return
        if route == "/api/brain/status":
            self._json(brain.status())
            return
        if route == "/api/brain/history":
            self._json(brain.history())
            return
        if route == "/api/brain/coverage":
            self._json(brain.coverage_summary())
            return
        if route == "/api/inventory/status":
            self._json(inventario.status())
            return
        if route == "/api/garden/project":
            path = parse_qs(urlparse(self.path).query).get("path", [""])[0]
            self._json(proyectos.detail(path))
            return
        if route == "/api/reviews/queue":
            runtime = read_json(RUNTIME_FILE, {})
            self._json(jardinero.get_review_queue(runtime))
            return
        if route == "/api/proposals/status":
            self._json(propuestas.status())
            return
        if route == "/api/brain/search":
            qs = parse_qs(urlparse(self.path).query)
            query = qs.get("q", [""])[0]
            limit = int(qs.get("limit", [10])[0])
            mode = qs.get("mode", ["hybrid"])[0]
            self._json(brain.search(query, limit=limit, mode=mode))
            return
        if route == "/api/brain/repomap":
            qs = parse_qs(urlparse(self.path).query)
            project = qs.get("project", [""])[0]
            query_str = qs.get("q", [""])[0]
            top_k = int(qs.get("top_k", [10])[0])
            terms = [t.strip() for t in query_str.split() if t.strip()]
            try:
                repomap = grafo_simbolico.compute_repo_map(project, query_terms=terms, top_k=top_k)
                self._json({"status": "ok", "project": project, "query_terms": terms, "repomap": repomap})
            except Exception as exc:
                self._json({"status": "error", "error": str(exc)}, status=500)
            return
        if route == "/api/overview":
            body = json.dumps(overview(), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if route not in ("/", "/index.html"):
            self.send_error(404)
            return
        try:
            body = HTML.read_bytes()
        except OSError:
            self.send_error(500, "No se encontró visor.html")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_csrf_and_body(self, max_bytes: int = 65536) -> bool:
        """Protect ALL mutating POST endpoints from cross-origin CSRF and oversized body desync."""
        allowed_origins = {
            f"http://127.0.0.1:{PORT}",
            f"http://localhost:{PORT}",
            f"http://jardin-zen.test:{PORT}",
        }
        sec_fetch = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_fetch and sec_fetch not in {"same-origin", "same-site", "none"}:
            self.close_connection = True
            self._json({"status": "error", "error": "csrf_cross_site_denied"}, 403)
            return False
        origin = (self.headers.get("Origin") or "").strip().rstrip("/")
        if origin and origin.lower() not in allowed_origins:
            self.close_connection = True
            self._json({"status": "error", "error": "csrf_origin_denied"}, 403)
            return False
        ct = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        if ct != "application/json":
            self.close_connection = True
            self._json({"status": "error", "error": "json_content_type_required"}, 415)
            return False
        try:
            raw_len = int(self.headers.get("Content-Length", "0") or "0")
        except ValueError:
            self.close_connection = True
            self._json({"status": "error", "error": "invalid_content_length"}, 400)
            return False
        if raw_len < 0 or raw_len > max_bytes:
            self.close_connection = True
            self._json({"status": "error", "error": "payload_too_large"}, 413)
            return False
        return True

    def do_POST(self):
        self.close_connection = True
        route = urlparse(self.path).path
        route_limits = {
            "/api/orchestrator/control": 4096,
            "/api/ollama/lifecycle": 1024,
            "/api/ollama/model": 1024,
            "/api/ollama/calibration/rearm": 1024,
            "/api/testbench/classify": 1024,
            "/api/resources/unload-idle": 1024,
            "/api/terreno/graph/layout": 32768,
            "/api/terreno/graph/edge": 4096,
            "/api/terreno/workflow": 16384,
            "/api/terreno/controller": 4096,
            "/api/reviews/action": 8192,
            "/api/telegram/test_card": 4096,
            "/api/brain/ask": 4096,
            "/api/brain/resume": 1024,
        }
        if not self._check_csrf_and_body(max_bytes=route_limits.get(route, 4096)):
            return
        if route == "/api/testbench/classify":
            if not self._ollama_operator_boundary(action=True):
                self._json({"status":"blocked","reason":"local_browser_origin_required"},403);return
            try:
                payload=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))) or b"{}")
            except (ValueError,UnicodeError):
                self._json({"status":"blocked","reason":"invalid_payload"},400);return
            result,code=BENCHMARK_INGRESS.submit(payload,self.headers.get("X-Jardin-Benchmark"))
            self._json(result,code);return
        if route=="/api/ollama/calibration/rearm":
            if not self._ollama_operator_boundary(action=True):
                self._json({"status":"error","reason":"control local reservado al visor"},403);return
            try:
                payload=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))) or b"{}")
                if set(payload)!={"expires_at","confirm"} or payload.get("confirm") is not True:raise PermissionError("operator_confirmation_required")
                result=ollama_calibration.CALIBRATION.rearm(payload["expires_at"],self.headers.get("X-Jardin-Operator"),calibration_can_pause,adaptive=True)
                self._json(result,200 if result.get("status")=="ok" else 409)
            except PermissionError:self._json({"status":"error","reason":"autorización local inválida o vencida"},403)
            except Exception:self._json({"status":"error","reason":"solicitud no verificada; no repetir automáticamente"},409)
            return
        if route=="/api/ollama/model":
            if not self._ollama_operator_boundary(action=True):
                self._json({"status":"error","reason":"control local reservado al visor"},403);return
            try:
                payload=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))) or b"{}")
                if set(payload)!={"requested","model","confirm"} or payload.get("confirm") is not True:raise PermissionError("operator_confirmation_required")
                result=ollama_model_control.MODEL_CONTROL.control(payload["requested"],payload["model"],self.headers.get("X-Jardin-Operator"),ollama_quiesced)
                self._json(result,200 if result.get("status")=="ok" else 409)
            except PermissionError:self._json({"status":"error","reason":"autorización local inválida o vencida"},403)
            except Exception:self._json({"status":"error","reason":"residencia no confirmada; no repetir automáticamente"},409)
            return
        if route=="/api/ollama/lifecycle":
            if not self._ollama_operator_boundary(action=True):
                self._json({"status":"error","reason":"control local reservado al visor"},403);return
            try:
                length=int(self.headers.get("Content-Length","0"))
                payload=json.loads(self.rfile.read(length) or b"{}")
                if set(payload)!={"action","confirm"} or payload.get("confirm") is not True:
                    raise PermissionError("operator_confirmation_required")
                result=ollama_lifecycle.MANAGER.control(payload["action"],self.headers.get("X-Jardin-Operator"),ollama_quiesced)
                self._json(result,200 if result.get("status")=="ok" else 202 if result.get("status")=="pending" else 409)
            except PermissionError:
                self._json({"status":"error","reason":"autorización local inválida o vencida"},403)
            except Exception:
                self._json({"status":"error","reason":"estado local no verificado"},409)
            return
        if route == "/api/orchestrator/control":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
                payload = json.loads(self.rfile.read(length) or b"{}")
                import supervisor
                queue = supervisor.DurableQueue()
                action = str(payload.get("action", ""))
                if action == "pause":
                    with DISPATCH_CONTROL_LOCK:
                        supervisor.STOP_FILE.parent.mkdir(parents=True, exist_ok=True)
                        # Manual pause supersedes a temporary calibration pause.
                        supervisor.STOP_FILE.write_text("pause requested\n", encoding="utf-8")
                    outcome = {"status": "paused"}
                elif action == "resume":
                    with DISPATCH_CONTROL_LOCK:
                        state=ollama_calibration.CALIBRATION.status().get("status")
                        try:calibration_marker=supervisor.STOP_FILE.read_text(encoding="utf-8").startswith("calibration-owned-")
                        except FileNotFoundError:calibration_marker=False
                        except OSError:calibration_marker=True
                        if state in ("IN_PROGRESS","UNCERTAIN") or calibration_marker:
                            self._json({"status":"blocked","reason":"Calibracion local en curso o pendiente de reconciliacion; no se despachan trabajos."},409);return
                        supervisor.STOP_FILE.unlink(missing_ok=True)
                    outcome = {"status": "resumed"}
                elif action == "recover":
                    outcome = {"status": "recovered", "leases": queue.recover()}
                elif action == "certify_duration":
                    watch = queue.start_duration_watch(8)
                    outcome = {"status": watch["state"], "watch_id": watch["watch_id"], "start_at": watch["start_at"]}
                elif action == "cancel":
                    run_id = str(payload.get("run_id", ""))
                    if not re.fullmatch(r"RUN-[A-Za-z0-9_-]+", run_id):
                        raise ValueError("run_id_invalid")
                    cfg = brujula_telegram.load_telegram_config()
                    cancelled = any(queue.cancel(run_id, int(user_id)) for user_id in cfg.get("allowed_user_ids", []))
                    outcome = {"status": "cancelled" if cancelled else "unchanged"}
                else:
                    raise ValueError("action_not_allowed")
                self._json({"status": "ok", "outcome": outcome})
            except Exception as exc:
                self._json({"status": "error", "error": type(exc).__name__}, 400)
            return
        if route == "/api/resources/unload-idle":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 1024)
                payload = json.loads(self.rfile.read(length) or b"{}")
                res = resource_manager.get_manager().unload_idle_ollama_models(
                    force_under_pressure=bool(payload.get("force", False))
                )
                self._json({"status": "ok", "results": res})
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 400)
            return
        if route == "/api/terreno/graph/layout":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 32768)
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._json(terreno_graph.save_layout(payload.get("positions", {})))
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 400)
            return
        if route == "/api/terreno/graph/edge":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._json(terreno_graph.mutate_edge(
                    str(payload.get("action", "")),
                    str(payload.get("source", "")),
                    str(payload.get("target", "")),
                    str(payload.get("label", "enlace")),
                ))
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 400)
            return
        if route == "/api/terreno/workflow":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 16384)
                payload = json.loads(self.rfile.read(length) or b"{}")
                action = str(payload.get("action", ""))
                wf = payload.get("workflow", {})
                project = payload.get("project")
                if action == "validate":
                    self._json({"status": "ok", **terreno_graph.validate_workflow(wf, project=project)})
                elif action == "simulate":
                    self._json(terreno_graph.simulate_workflow(wf, project=project))
                elif action == "apply":
                    self._json(terreno_graph.apply_workflow(wf, project=project))
                elif action == "rollback":
                    self._json(terreno_graph.rollback_last())
                else:
                    raise ValueError("workflow_action_not_allowed")
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 400)
            return
        if route == "/api/terreno/controller":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
                payload = json.loads(self.rfile.read(length) or b"{}")
                state = brujula_controller.configure(payload, HERE)
                toggles = state.get("toggles") or {}
                released: list[dict[str, Any]] = []
                if toggles.get("design_3d_mode") or toggles.get("harness_paused") or not toggles.get("ollama_enabled", True):
                    try:
                        released = resource_manager.get_manager().unload_idle_ollama_models(force_under_pressure=True)
                    except Exception:
                        released = []
                    if toggles.get("design_3d_mode"):
                        try:
                            lifecycle_state = ollama_lifecycle.MANAGER.status()
                            if lifecycle_state.get("online") and lifecycle_state.get("can_stop"):
                                ollama_lifecycle.MANAGER.control("stop", lifecycle_state.get("operator_nonce"), ollama_quiesced)
                        except Exception:
                            pass
                elig = resource_manager.get_manager().evaluate_ollama_eligibility(controller_status=state)
                self._json({"status": "ok", "controller": state, "ollama_eligibility": elig, "released_models": released})
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 400)
            return
        if route == "/api/reviews/action":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 8192)
                payload = json.loads(self.rfile.read(length) or b"{}")
                runtime = read_json(RUNTIME_FILE, {})
                src = payload.get("src")
                action = payload.get("action")
                domain = payload.get("domain")
                project = payload.get("project")
                destination = payload.get("destination")
                notes = payload.get("notes")
                feedback_payload = payload.get("feedback_payload") or {
                    "source": "visor",
                    "user_action": action,
                    "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "chosen_domain": domain,
                    "chosen_project": project,
                    "chosen_destination": destination,
                    "user_notes": notes
                }
                res = jardinero.update_decision_action(runtime, src, action, domain, project, destination, notes, feedback_payload=feedback_payload)
                self._json(res)
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 400)
            return
        if route == "/api/telegram/test_card":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
                payload = json.loads(self.rfile.read(length) or b"{}")
                event_type = payload.get("event_type", "Prueba HITL")
                summary = payload.get("summary_5_lines", "Notificación manual enviada desde visor local.")
                sent = brujula_telegram.send_notification(event_type, summary)
                self._json({"ok": True, "sent": sent})
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 400)
            return
        if route == "/api/brain/ask":
            try:
                length = min(int(self.headers.get("Content-Length", "0")), 4096)
                payload = json.loads(self.rfile.read(length) or b"{}")
                self._json(brain.ask(str(payload.get("query", ""))))
            except Exception as exc:
                self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 500)
            return
        if route == "/api/brain/resume":
            try:
                length=min(int(self.headers.get("Content-Length","0")),1024)
                payload=json.loads(self.rfile.read(length) or b"{}")
                job_id=payload.get("job_id")
                self._json(brain.resume(int(job_id)) if job_id is not None else brain.resume())
            except Exception as exc:
                self._json({"status":"error","error":f"{type(exc).__name__}: {exc}"},400)
            return
        actions = {"/api/inventory/start": inventario.start,
                   "/api/inventory/pause": inventario.pause,
                   "/api/inventory/resume": inventario.resume,
                   "/api/inventory/stop": inventario.stop,
                   "/api/projects/discover": proyectos.start,
                   "/api/proposals/start": propuestas.start,
                   "/api/proposals/next": propuestas.process,
                   "/api/brain/start": brain.start,
                   "/api/brain/pause": brain.pause,
                   "/api/brain/stop": brain.stop}
        action = actions.get(route)
        if not action:
            self.send_error(404)
            return
        try:
            self._json(action())
        except Exception as exc:
            self._json({"status": "error", "error": f"{type(exc).__name__}: {exc}"}, 500)

    def _json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f"[{datetime.now().isoformat(timespec='seconds')}] {fmt % args}")


def calibration_can_pause():
    # Independent of the normal STOP switch. Never start a calibration while
    # a human/migration has already paused dispatch.
    if (STATE_DIR/"STOP").exists():return False
    state=orchestrator_snapshot();counts=(state.get("health") or {}).get("queue")
    if state.get("status")!="ok" or not isinstance(counts,dict) or any(str(k).upper() not in {"BLOCKED","COMPLETE","FAILED","CANCELLED","HALTED","REVIEW"} and v for k,v in counts.items()):return False
    return resource_manager.get_manager().snapshot(use_cache=False).get("concurrency",{}).get("active_count")==0 and brain.status().get("status") in {"complete","not_started","stopped","paused","error","complete_with_errors"}

def calibration_pause():
    with DISPATCH_CONTROL_LOCK:
        if not calibration_can_pause():return None
        import secrets
        marker="calibration-owned-"+secrets.token_hex(16);path=STATE_DIR/"STOP"
        try:
            with path.open("x",encoding="utf-8") as stream:stream.write(marker);stream.flush();os.fsync(stream.fileno())
            return marker
        except OSError:return None

def calibration_marker_owned(marker):
    with DISPATCH_CONTROL_LOCK:
        try:return isinstance(marker,str) and (STATE_DIR/"STOP").read_text(encoding="utf-8")==marker
        except OSError:return False

def calibration_release(marker):
    with DISPATCH_CONTROL_LOCK:
        path=STATE_DIR/"STOP"
        try:
            if path.read_text(encoding="utf-8")==marker:path.unlink()
        except OSError:pass

def calibration_worker():
    # Only a pre-authorized state exists; no model request is synthesized here.
    # Durable timestamps are rechecked by Calibration before every admission.
    wake=ollama_calibration.CALIBRATION.wake
    while True:
        wake.clear()
        try:ollama_calibration.CALIBRATION.tick(ollama_quiesced,calibration_can_pause,calibration_pause,calibration_release,calibration_marker_owned)
        except Exception:pass
        wake.wait(180)

def restore_ollama_requested_state():
    # Explicit persistent request from the authenticated local operator only.
    # Empty server startup uses the established read-only control budget, not
    # the local-model inference threshold; never loads a model on boot.
    rm=resource_manager.get_manager();reservation="ollama-boot-server"
    def admit():
        health=orchestrator_snapshot();counts=(health.get("health") or {}).get("queue")
        terminal={"BLOCKED","COMPLETE","FAILED","CANCELLED","HALTED","REVIEW"}
        if health.get("status")!="ok" or not isinstance(counts,dict) or any(str(k).upper() not in terminal and v for k,v in counts.items()):return False
        if brain.status().get("status") not in {"complete","not_started","stopped","paused","error","complete_with_errors"}:return False
        snapshot=rm.snapshot(use_cache=False)
        if snapshot.get("workload",{}).get("interactive_heavy_active") is not False:return False
        return rm.reserve_task_atomic(reservation,"read_only_audit",snapshot).get("admitted") is True
    try:ollama_lifecycle.MANAGER.restore_on_boot(admit,ollama_quiesced)
    finally:rm.release_active_task(reservation)

def main():
    if not HTML.is_file():
        raise SystemExit(f"Falta la interfaz: {HTML}")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    import threading
    threading.Thread(target=restore_ollama_requested_state,name="ollama-requested-boot",daemon=True).start()
    threading.Thread(target=calibration_worker,name="ollama-calibration-pending",daemon=True).start()
    # The viewer observes persisted Second Brain jobs but never restarts
    # indexing as a side effect of opening the GUI.
    print(f"Jardín local listo en http://127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
