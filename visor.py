#!/usr/bin/env python3
"""Visor web local, de solo lectura, para el estado real de Jardinero."""
from __future__ import annotations

import json
import os
import subprocess
import sqlite3
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import socket
import inventario
import proyectos
import propuestas
import brain
import jardinero
import grafo_simbolico
import brujula_telegram
import hardware_gates

HOST = "127.0.0.1"
PORT = int(os.environ.get("JARDINERO_VIEWER_PORT", "8765"))
HERE = Path(__file__).resolve().parent
HTML = HERE / "visor.html"
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
RUNTIME_FILE = STATE_DIR / "runtime.json"
DB_FILE = STATE_DIR / "index.sqlite3"
STATE_JSON = STATE_DIR / "STATE.json"
_task_cache = {"at": 0.0, "value": {"registered": False}}
_visor_task_cache = {"at": 0.0, "value": {"registered": False}}
_alias_cache = {"at": 0.0, "value": {}}
_hardware_cache = {"at": 0.0, "value": {}}


def hardware_health():
    """Consulta pasiva de puertos COM en mesa (cacheada a 10s para no saturar WMI)."""
    now = time.monotonic()
    if now - _hardware_cache["at"] < 10:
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
            uri = f"file:{brain_db.resolve().as_posix()}?immutable=1"
            with sqlite3.connect(uri, uri=True, timeout=2) as db:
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
            with sqlite3.connect(uri, uri=True, timeout=2) as db:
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
            uri = f"file:{brain_db.resolve().as_posix()}?immutable=1"
            with sqlite3.connect(uri, uri=True, timeout=2) as db:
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


def ollama_health():
    try:
        req = urllib.request.Request("http://127.0.0.1:11434/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as response:
            payload = json.load(response)
        return {"online": True, "models": [m.get("name", "") for m in payload.get("models", [])]}
    except (OSError, ValueError, TimeoutError):
        return {"online": False, "models": []}


def task_health():
    """Consulta el Programador de Windows; salida cacheada para no sondearlo cada segundo."""
    now = time.monotonic()
    if now - _task_cache["at"] < 30:
        return _task_cache["value"]
    command = ("$t=Get-ScheduledTask -TaskName 'JardinZen_Jardinero' -ErrorAction Stop; "
               "$i=Get-ScheduledTaskInfo -TaskName 'JardinZen_Jardinero'; "
               "[ordered]@{registered=$true;state=[string]$t.State;lastRun=$i.LastRunTime.ToString('o');"
               "nextRun=$i.NextRunTime.ToString('o');lastResult=$i.LastTaskResult} | ConvertTo-Json -Compress")
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, text=True, timeout=4, check=False)
        value = json.loads(result.stdout.strip()) if result.returncode == 0 and result.stdout.strip() else {"registered": False}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        value = {"registered": False}
    _task_cache.update(at=now, value=value)
    return value


def visor_task_health():
    """Consulta el estado de la tarea programada JardinZen_Visor (logon daemon)."""
    now = time.monotonic()
    if now - _visor_task_cache["at"] < 30:
        return _visor_task_cache["value"]
    command = ("$t=Get-ScheduledTask -TaskName 'JardinZen_Visor' -ErrorAction Stop; "
               "$i=Get-ScheduledTaskInfo -TaskName 'JardinZen_Visor'; "
               "[ordered]@{registered=$true;state=[string]$t.State;lastRun=$i.LastRunTime.ToString('o');"
               "lastResult=$i.LastTaskResult} | ConvertTo-Json -Compress")
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                                capture_output=True, text=True, timeout=4, check=False)
        value = json.loads(result.stdout.strip()) if result.returncode == 0 and result.stdout.strip() else {"registered": False}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        value = {"registered": False}
    _visor_task_cache.update(at=now, value=value)
    return value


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
        with sqlite3.connect(uri, uri=True, timeout=2) as db:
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


class Handler(BaseHTTPRequestHandler):
    server_version = "JardineroVisor/1.2"

    def do_GET(self):
        route = urlparse(self.path).path
        if route == "/api/health":
            alias_info = check_alias_status()
            hw_info = hardware_health()
            runtime_ollama = brain.ollama_runtime()
            self._json({"app": "JardineroVisor", "build": "JZ-041-tensor-scheduler-v1",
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
            from urllib.parse import parse_qs
            limit = int(parse_qs(urlparse(self.path).query).get("limit", [50])[0])
            self._json(brujula_history(limit))
            return
        if route == "/api/brujula/handoffs":
            from urllib.parse import parse_qs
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
            from urllib.parse import parse_qs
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
            from urllib.parse import parse_qs
            qs = parse_qs(urlparse(self.path).query)
            query = qs.get("q", [""])[0]
            limit = int(qs.get("limit", [10])[0])
            mode = qs.get("mode", ["hybrid"])[0]
            self._json(brain.search(query, limit=limit, mode=mode))
            return
        if route == "/api/brain/repomap":
            from urllib.parse import parse_qs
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

    def do_POST(self):
        route = urlparse(self.path).path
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


def main():
    if not HTML.is_file():
        raise SystemExit(f"Falta la interfaz: {HTML}")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    # Reserva el puerto antes de auto reanudar cualquier trabajo. Un proceso
    # duplicado que no consiga enlazar no puede iniciar un segundo escritor.
    brain.resume_if_active()
    print(f"Jardín local listo en http://127.0.0.1:{PORT}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
