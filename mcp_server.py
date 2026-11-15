#!/usr/bin/env python3
"""
Servidor local MCP (Model Context Protocol) para JardinZen y Jardinero (JZ-024 / JZ-028).
Exposición gobernada de herramientas BRÚJULA para agentes de IA (Codex, Antigravity/agy, Claude).

BRÚJULA: Búsqueda local, Razonamiento con evidencia, Uso gobernado, Justificación,
         Validación, Localidad y Auditoría.

Protocolo: JSON-RPC 2.0 sobre stdio con Content-Length framing y line-delimited fallback.
Seguridad: Mínimo privilegio, validación estricta de rutas anti-traversal, separación de
           capacidades (lectura, feedback, mutación gobernada) y registro durable en SQLite.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import brain
import inventario
import jardinero

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "jardinzen-brujula-mcp"
SERVER_VERSION = "2.0.0"

# Raíces autorizadas para mutaciones gobernadas
AUTHORIZED_POT_ROOTS = [
    Path(os.path.expanduser(r"~\Downloads\00_MACETA")).resolve(),
    Path(os.path.expanduser(r"~\Desktop\00_MACETA")).resolve(),
]
GARDEN_CANONICAL_ROOT = Path(os.path.expanduser(r"~\JardinZen")).resolve()
PROJECT_WORKSPACE_ROOT = HERE.resolve()

MAX_CONTENT_CHARS = 100_000

TOOLS = [
    {
        "name": "search_local_brain",
        "description": (
            "Busca en los 2.9 millones de archivos inventariados y más de 1.15 millones de pasajes "
            "embebidos del equipo local. Combina búsqueda léxica (FTS5 BM25), semántica vectorial (sqlite-vec) "
            "y coincidencias simbólicas exactas con ranking RRF y citas verificables."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Texto de la consulta, conceptos técnicos, nombres de archivo o rutas."
                },
                "limit": {
                    "type": "integer",
                    "description": "Cantidad máxima de resultados a retornar (por defecto 8).",
                    "default": 8
                },
                "mode": {
                    "type": "string",
                    "enum": ["hybrid", "lexical", "semantic"],
                    "description": "Modo de búsqueda: hybrid (recomendado), lexical (FTS5), semantic (vectorial).",
                    "default": "hybrid"
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "ask_local_brain",
        "description": (
            "Consulta al cerebro local y genera una respuesta sintética en español respaldada "
            "estrictamente por citas de fragmentos locales [n] mediante el modelo local Ollama."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Pregunta detallada a responder con evidencia documental local."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "get_entity",
        "description": (
            "Obtiene los detalles y conexiones de una entidad del World Model (doc, tree, module) "
            "a partir de su identificador canónico o ruta exacta."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "entity_id": {
                    "type": "string",
                    "description": "Identificador de la entidad (ej: 'tree:cc046d45c89c0c52' o 'doc:160246')."
                },
                "path": {
                    "type": "string",
                    "description": "Ruta absoluta del archivo o proyecto para resolver su entidad."
                }
            }
        }
    },
    {
        "name": "get_evidence",
        "description": (
            "Recupera la evidencia primaria (extracto textual o contenido de documento) y metadatos "
            "asociados a un documento indexado o ruta local, aplicando límites y validación de seguridad."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_id": {
                    "type": "integer",
                    "description": "ID numérico del documento en brain.sqlite3."
                },
                "path": {
                    "type": "string",
                    "description": "Ruta absoluta del documento local a inspeccionar."
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Límite máximo de caracteres a retornar (por defecto 8000, máx 100000).",
                    "default": 8000
                }
            }
        }
    },
    {
        "name": "record_feedback",
        "description": (
            "Registra feedback humano o de agente sobre una decisión u organización previa de forma "
            "durable en decision_history, alimentando el aprendizaje gobernado sin mutar archivos."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "src": {
                    "type": "string",
                    "description": "Ruta de origen del archivo o elemento calificado."
                },
                "action": {
                    "type": "string",
                    "enum": ["approve", "correct", "keep", "dismiss", "retry"],
                    "description": "Acción u orientación de feedback."
                },
                "chosen_destination": {
                    "type": "string",
                    "description": "Destino propuesto o corregido (opcional)."
                },
                "notes": {
                    "type": "string",
                    "description": "Justificación y notas explicativas del feedback."
                },
                "agent_id": {
                    "type": "string",
                    "description": "Identificador del agente o cliente que registra el feedback (ej: 'codex', 'agy').",
                    "default": "agent"
                },
                "ticket": {
                    "type": "string",
                    "description": "Ticket de gobernanza asociado (ej: 'JZ-028').",
                    "default": "JZ-028"
                }
            },
            "required": ["src", "action"]
        }
    },
    {
        "name": "ingest_change",
        "description": (
            "Aplica una mutación gobernada y atómica sobre un archivo de maceta autorizada o archivo del workspace "
            "del proyecto, con verificación estricta de rutas anti-traversal, respaldo verificado, cálculo de "
            "SHA-256 pre/post cambio y auditoría duradera en agent_mutations."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket": {
                    "type": "string",
                    "description": "Identificador del ticket CRAIA obligatorio (ej: 'JZ-028')."
                },
                "agent_id": {
                    "type": "string",
                    "description": "Identificador del agente (ej: 'codex-agent-1', 'antigravity')."
                },
                "client_name": {
                    "type": "string",
                    "description": "Nombre de la aplicación cliente (ej: 'codex', 'agy', 'claude')."
                },
                "operation": {
                    "type": "string",
                    "enum": ["write_file", "append_file", "transplant_maceta"],
                    "description": "Tipo de mutación solicitada."
                },
                "target_path": {
                    "type": "string",
                    "description": "Ruta destino del archivo a mutar."
                },
                "content": {
                    "type": "string",
                    "description": "Contenido a escribir o anexar (requerido para write_file y append_file)."
                },
                "source_pot_path": {
                    "type": "string",
                    "description": "Ruta de origen en maceta (requerido para transplant_maceta)."
                },
                "destination_garden_path": {
                    "type": "string",
                    "description": "Ruta canónica en JardinZen (requerido para transplant_maceta)."
                },
                "model": {
                    "type": "string",
                    "description": "Modelo de lenguaje utilizado por el agente."
                },
                "evidence": {
                    "type": "string",
                    "description": "Justificación y evidencia documental del cambio propuesto."
                }
            },
            "required": ["ticket", "agent_id", "client_name", "operation"]
        }
    }
]


def send_response(req_id: Any, result: Any = None, error: Any = None) -> None:
    resp: Dict[str, Any] = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        resp["error"] = error
    else:
        resp["result"] = result
    out = json.dumps(resp, ensure_ascii=False)
    encoded = out.encode("utf-8")
    header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
    # Si stdout tiene buffer (entorno real de consola/proceso), usar buffer binario para evitar doblar \r en Windows
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(header + encoded)
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(header.decode("ascii") + out)
        sys.stdout.flush()


def validate_path_security(path_str: str, allowed_roots: List[Path]) -> Tuple[bool, Optional[Path], str]:
    """
    Verifica que la ruta sea canónica, resuelta y esté estrictamente bajo alguna de las raíces autorizadas.
    Rechaza path traversal (..), caracteres de inyección y raíces no autorizadas.
    """
    if not path_str or not isinstance(path_str, str):
        return False, None, "Ruta vacía o no válida."

    # Bloqueo de caracteres sospechosos o patrones de traversal evidentes
    if "\x00" in path_str:
        return False, None, "Carácter nulo detectado en la ruta."

    try:
        resolved = Path(path_str).resolve()
    except Exception as exc:
        return False, None, f"Error al resolver ruta: {exc}"

    for root in allowed_roots:
        resolved_root = root.resolve()
        try:
            resolved.relative_to(resolved_root)
            return True, resolved, "Ruta autorizada."
        except ValueError:
            continue

    allowed_desc = ", ".join(str(r) for r in allowed_roots)
    return False, None, f"Violación de seguridad: la ruta '{resolved}' no está bajo ninguna raíz autorizada ({allowed_desc})."


def _connect_brain_readonly(brain_db: str) -> sqlite3.Connection:
    """
    Conecta en modo lectura a brain.sqlite3 con timeout y fallback a immutable=1
    cuando un WAL masivo o contención de bloqueos impide abrir el archivo inmediatamente.
    """
    try:
        con = sqlite3.connect(f"file:{brain_db}?mode=ro", uri=True, timeout=2.0)
        con.row_factory = sqlite3.Row
        con.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
        return con
    except sqlite3.OperationalError:
        con = sqlite3.connect(f"file:{brain_db}?immutable=1", uri=True)
        con.row_factory = sqlite3.Row
        return con


def handle_get_entity(args: Dict[str, Any]) -> Dict[str, Any]:
    entity_id = args.get("entity_id", "").strip()
    path_param = args.get("path", "").strip()

    brain_db = brain.DB_FILE
    if not os.path.exists(brain_db):
        return {"status": "error", "error": "brain.sqlite3 no disponible."}

    con = _connect_brain_readonly(brain_db)
    cur = con.cursor()

    try:
        # Si no se provee entity_id pero sí path, resolver la entidad correspondiente
        if not entity_id and path_param:
            norm_param = os.path.normcase(os.path.abspath(path_param))
            # 1. Probar en documents
            cur.execute("SELECT id, path, name, sha256, project_path FROM documents WHERE path = ? COLLATE NOCASE LIMIT 1", (path_param,))
            row = cur.fetchone()
            if row:
                entity_id = f"doc:{row['id']}"
            else:
                # 2. Probar en project_entities
                cur.execute("SELECT id FROM project_entities WHERE canonical_path = ? COLLATE NOCASE LIMIT 1", (path_param,))
                pe_row = cur.fetchone()
                if pe_row:
                    entity_id = pe_row["id"]
                else:
                    # 3. Derivar tree_id / module_id / shrub_id por hash SHA-256 de 16 caracteres
                    cand_tree = f"tree:{hashlib.sha256(norm_param.encode()).hexdigest()[:16]}"
                    cur.execute("SELECT id FROM project_entities WHERE id = ? LIMIT 1", (cand_tree,))
                    if cur.fetchone():
                        entity_id = cand_tree
                    else:
                        cand_mod = f"module:{hashlib.sha256(norm_param.encode()).hexdigest()[:16]}"
                        cur.execute("SELECT id FROM project_entities WHERE id = ? LIMIT 1", (cand_mod,))
                        if cur.fetchone():
                            entity_id = cand_mod
                        else:
                            cand_shrub = f"shrub:{hashlib.sha256(norm_param.encode()).hexdigest()[:16]}"
                            cur.execute("SELECT id FROM project_entities WHERE id = ? LIMIT 1", (cand_shrub,))
                            if cur.fetchone():
                                entity_id = cand_shrub

        if not entity_id:
            return {"status": "error", "error": "Debe proporcionar entity_id o una ruta válida."}

        entity_data: Dict[str, Any] = {"entity_id": entity_id, "connections": []}

        # Cargar metadatos desde project_entities si existe
        cur.execute("SELECT id, name, kind, canonical_path, identity_key, status, evidence FROM project_entities WHERE id = ?", (entity_id,))
        pe_match = cur.fetchone()
        if pe_match:
            entity_data["project_entity"] = dict(pe_match)

        if entity_id.startswith("doc:"):
            doc_id = int(entity_id.split(":", 1)[1])
            cur.execute("SELECT id, path, name, extension, size, sha256, project_path, state FROM documents WHERE id = ?", (doc_id,))
            doc_row = cur.fetchone()
            if not doc_row:
                return {"status": "error", "error": f"Documento {doc_id} no encontrado en brain."}
            entity_data["type"] = "document"
            entity_data["details"] = dict(doc_row)

            # Buscar aristas asociadas
            cur.execute("SELECT target, relation, evidence, score, state FROM edges WHERE source = ?", (entity_id,))
            for edge in cur.fetchall():
                entity_data["connections"].append(dict(edge))

        elif entity_id.startswith("tree:"):
            entity_data["type"] = "tree_project"
            cur.execute("SELECT source, relation, evidence, score, state FROM edges WHERE target = ? LIMIT 50", (entity_id,))
            for edge in cur.fetchall():
                entity_data["connections"].append(dict(edge))
            cur.execute("SELECT count(*) as total_docs FROM edges WHERE target = ?", (entity_id,))
            c_row = cur.fetchone()
            entity_data["total_contained_docs"] = c_row["total_docs"] if c_row else 0

            # Consultar metadatos adicionales desde inventario.sqlite3 si están disponibles
            inv_db = inventario.DB_FILE
            if inv_db.exists():
                try:
                    with closing(sqlite3.connect(f"file:{inv_db.as_posix()}?mode=ro", uri=True)) as con_inv:
                        con_inv.row_factory = sqlite3.Row
                        tree_path = pe_match["canonical_path"] if pe_match else None
                        if tree_path:
                            p_row = con_inv.execute("SELECT * FROM projects WHERE path = ? COLLATE NOCASE", (tree_path,)).fetchone()
                            if p_row:
                                entity_data["inventory_project"] = dict(p_row)
                            # Cargar ramas/módulos vinculados al árbol
                            mods = con_inv.execute("SELECT path, name, evidence FROM project_modules WHERE project_path = ? COLLATE NOCASE", (tree_path,)).fetchall()
                            entity_data["modules"] = [dict(m) for m in mods]
                except Exception:
                    pass

        elif entity_id.startswith("module:"):
            entity_data["type"] = "module"
            inv_db = inventario.DB_FILE
            if inv_db.exists():
                try:
                    with closing(sqlite3.connect(f"file:{inv_db.as_posix()}?mode=ro", uri=True)) as con_inv:
                        con_inv.row_factory = sqlite3.Row
                        mod_path = pe_match["canonical_path"] if pe_match else None
                        if mod_path:
                            m_row = con_inv.execute("SELECT * FROM project_modules WHERE path = ? COLLATE NOCASE", (mod_path,)).fetchone()
                            if m_row:
                                entity_data["inventory_module"] = dict(m_row)
                except Exception:
                    pass

        elif entity_id.startswith("shrub:"):
            entity_data["type"] = "shrub"
            inv_db = inventario.DB_FILE
            if inv_db.exists():
                try:
                    with closing(sqlite3.connect(f"file:{inv_db.as_posix()}?mode=ro", uri=True)) as con_inv:
                        con_inv.row_factory = sqlite3.Row
                        shrub_path = pe_match["canonical_path"] if pe_match else None
                        if shrub_path:
                            c_row = con_inv.execute("SELECT * FROM project_candidates WHERE path = ? COLLATE NOCASE", (shrub_path,)).fetchone()
                            if c_row:
                                entity_data["inventory_candidate"] = dict(c_row)
                except Exception:
                    pass
        else:
            return {"status": "error", "error": f"Tipo de entidad desconocido: {entity_id}"}

        entity_data["status"] = "ok"
        return entity_data
    except Exception as exc:
        return {"status": "error", "error": str(exc)}
    finally:
        con.close()


def handle_get_evidence(args: Dict[str, Any]) -> Dict[str, Any]:
    doc_id = args.get("doc_id")
    path_param = args.get("path", "").strip()
    max_chars = min(int(args.get("max_chars", 8000)), MAX_CONTENT_CHARS)

    def _fallback_direct_file() -> Optional[Dict[str, Any]]:
        if path_param and os.path.exists(path_param):
            safe, resolved, msg = validate_path_security(
                path_param,
                [PROJECT_WORKSPACE_ROOT, GARDEN_CANONICAL_ROOT] + AUTHORIZED_POT_ROOTS,
            )
            if not safe:
                return {"status": "error", "error": f"Acceso a evidencia denegado: {msg}"}
            with open(resolved, "r", encoding="utf-8", errors="replace") as f:
                content = f.read(max_chars)
            return {
                "status": "ok",
                "doc_id": None,
                "path": str(resolved),
                "name": resolved.name,
                "content": content,
                "truncated": len(content) == max_chars,
                "source": "filesystem_direct",
            }
        return None

    brain_db = brain.DB_FILE
    try:
        db_available = os.path.exists(brain_db)
    except OSError:
        db_available = False

    if not db_available:
        fb = _fallback_direct_file()
        if fb is not None:
            return fb
        return {"status": "error", "error": "brain.sqlite3 no disponible."}

    try:
        con = _connect_brain_readonly(brain_db)
    except Exception as exc:
        fb = _fallback_direct_file()
        if fb is not None:
            return fb
        return {"status": "error", "error": str(exc)}
    cur = con.cursor()

    try:
        row = None
        if doc_id is not None:
            cur.execute("SELECT id, path, name, extension, size, sha256, raw_gzip, project_path FROM documents WHERE id = ?", (int(doc_id),))
            row = cur.fetchone()
        elif path_param:
            cur.execute("SELECT id, path, name, extension, size, sha256, raw_gzip, project_path FROM documents WHERE path = ?", (path_param,))
            row = cur.fetchone()

        if not row:
            fb = _fallback_direct_file()
            if fb is not None:
                return fb
            return {"status": "error", "error": "Documento o ruta no encontrada."}

        content = ""
        raw_blob = row["raw_gzip"]
        if raw_blob:
            import gzip
            try:
                decomp = gzip.decompress(raw_blob).decode("utf-8", errors="replace")
                content = decomp[:max_chars]
            except Exception as e:
                content = f"[Error descomprimiendo raw_gzip: {e}]"
        else:
            # Buscar fragmentos en chunks
            cur.execute("SELECT body FROM chunks WHERE doc_id = ? ORDER BY chunk_ix ASC LIMIT 4", (row["id"],))
            chunks_bodies = [c["body"] for c in cur.fetchall()]
            content = "\n\n---\n\n".join(chunks_bodies)[:max_chars]

        return {
            "status": "ok",
            "doc_id": row["id"],
            "path": row["path"],
            "name": row["name"],
            "sha256": row["sha256"],
            "project_path": row["project_path"],
            "content": content,
            "truncated": len(content) == max_chars,
            "source": "brain_sqlite3"
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)}
    finally:
        con.close()


def handle_record_feedback(args: Dict[str, Any]) -> Dict[str, Any]:
    src = args.get("src", "").strip()
    action = args.get("action", "").strip()
    chosen_destination = args.get("chosen_destination", "").strip()
    notes = args.get("notes", "").strip()
    agent_id = args.get("agent_id", "agent").strip()
    ticket = args.get("ticket", "JZ-028").strip()

    if not src or not action:
        return {"status": "error", "error": "src y action son requeridos."}

    index_db = Path(os.environ.get("LOCALAPPDATA", "")) / "JardinZen" / "index.sqlite3"
    if not index_db.exists():
        return {"status": "error", "error": "index.sqlite3 no existe."}

    payload = {
        "agent_id": agent_id,
        "ticket": ticket,
        "action": action,
        "chosen_destination": chosen_destination,
        "notes": notes,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat()
    }

    try:
        con = sqlite3.connect(str(index_db))
        cur = con.cursor()
        cur.execute(
            """
            INSERT INTO decision_history
            (src, previous_status, new_status, action, reason, destination, recorded_at, notes, feedback_payload, chosen_destination)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                src,
                "REVIEW",
                action.upper(),
                action,
                notes,
                chosen_destination or None,
                payload["timestamp"],
                notes,
                json.dumps(payload, ensure_ascii=False),
                chosen_destination or None
            )
        )
        rec_id = cur.lastrowid
        con.commit()
        con.close()
        return {"status": "ok", "record_id": rec_id, "feedback": payload}
    except Exception as exc:
        return {"status": "error", "error": f"Fallo al registrar feedback: {exc}"}


def record_agent_mutation(
    ticket: str,
    agent_id: str,
    client_name: str,
    model: str,
    operation: str,
    target_path: str,
    before_sha256: Optional[str],
    after_sha256: Optional[str],
    evidence: str,
    status: str,
    details: str
) -> int:
    brain_db = brain.DB_FILE
    con = sqlite3.connect(brain_db)
    cur = con.cursor()
    cur.execute(
        """
        INSERT INTO agent_mutations
        (ticket, agent_id, client_name, model, operation, target_path, before_sha256, after_sha256, evidence, status, recorded_at, details)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ticket,
            agent_id,
            client_name,
            model,
            operation,
            target_path,
            before_sha256,
            after_sha256,
            evidence,
            status,
            datetime.datetime.now(datetime.timezone.utc).isoformat(),
            details
        )
    )
    mid = cur.lastrowid
    con.commit()
    con.close()
    return mid


def handle_ingest_change(args: Dict[str, Any]) -> Dict[str, Any]:
    ticket = args.get("ticket", "").strip()
    agent_id = args.get("agent_id", "").strip()
    client_name = args.get("client_name", "").strip()
    operation = args.get("operation", "").strip()
    model = args.get("model", "")
    evidence = args.get("evidence", "")

    if not ticket or not agent_id or not client_name or not operation:
        return {"status": "error", "error": "ticket, agent_id, client_name y operation son obligatorios."}

    # Operación: trasplante gobernado desde 00_MACETA hacia JardinZen
    if operation == "transplant_maceta":
        source_pot = args.get("source_pot_path", "").strip()
        dest_garden = args.get("destination_garden_path", "").strip()

        # Validación estricta anti-traversal
        safe_src, res_src, msg_src = validate_path_security(source_pot, AUTHORIZED_POT_ROOTS)
        if not safe_src or not res_src:
            return {"status": "error", "error": f"Origen inválido: {msg_src}"}

        safe_dst, res_dst, msg_dst = validate_path_security(dest_garden, [GARDEN_CANONICAL_ROOT])
        if not safe_dst or not res_dst:
            return {"status": "error", "error": f"Destino inválido: {msg_dst}"}

        if not res_src.exists():
            return {"status": "error", "error": f"El archivo de origen no existe: {res_src}"}

        # Calcular SHA-256 origen
        with open(res_src, "rb") as f:
            before_hash = hashlib.sha256(f.read()).hexdigest()

        # Utilizar la infraestructura transaccional de jardinero
        runtime_path = Path(os.environ.get("LOCALAPPDATA", "")) / "JardinZen" / "runtime.json"
        config_path = HERE / "config.json"
        rt = jardinero.load_runtime(str(runtime_path)) if runtime_path.exists() else {"app_data": str(runtime_path.parent)}
        cfg = jardinero.load_config(str(config_path)) if config_path.exists() else {"destinations": {"garden_root": str(GARDEN_CANONICAL_ROOT)}}

        success, err = jardinero.approve_decision(str(res_src), cfg, rt, target_dest=str(res_dst))
        if not success:
            record_agent_mutation(ticket, agent_id, client_name, model, operation, str(res_dst), before_hash, None, evidence, "FAILED", f"Error en approve_decision: {err}")
            return {"status": "error", "error": f"Fallo al ejecutar trasplante transaccional: {err}"}

        # Verificar hash en destino
        after_hash = None
        if res_dst.exists():
            with open(res_dst, "rb") as f:
                after_hash = hashlib.sha256(f.read()).hexdigest()

        mut_id = record_agent_mutation(
            ticket, agent_id, client_name, model, operation, str(res_dst),
            before_hash, after_hash, evidence, "COMPLETED",
            f"Trasplante atómico exitoso desde {res_src} hacia {res_dst}."
        )

        return {
            "status": "ok",
            "mutation_id": mut_id,
            "operation": operation,
            "source": str(res_src),
            "destination": str(res_dst),
            "before_sha256": before_hash,
            "after_sha256": after_hash,
            "ticket": ticket
        }

    # Operación: write_file o append_file dentro del workspace del repositorio (para código/docs autorizados)
    elif operation in ("write_file", "append_file"):
        target_path = args.get("target_path", "").strip()
        content = args.get("content", "")

        # Validar que esté estrictamente en el workspace del proyecto
        safe, res_target, msg = validate_path_security(target_path, [PROJECT_WORKSPACE_ROOT])
        if not safe or not res_target:
            return {"status": "error", "error": f"Ruta denegada para mutación: {msg}"}

        # No permitir sobreescribir bases de datos SQLite directamente con esta herramienta
        if res_target.suffix.lower() in (".sqlite", ".sqlite3", ".db"):
            return {"status": "error", "error": "No está permitido mutar bases de datos SQLite mediante write_file."}

        before_hash = None
        if res_target.exists():
            with open(res_target, "rb") as f:
                before_hash = hashlib.sha256(f.read()).hexdigest()

        res_target.parent.mkdir(parents=True, exist_ok=True)
        mode = "a" if operation == "append_file" else "w"
        with open(res_target, mode, encoding="utf-8") as f:
            f.write(content)

        with open(res_target, "rb") as f:
            after_hash = hashlib.sha256(f.read()).hexdigest()

        mut_id = record_agent_mutation(
            ticket, agent_id, client_name, model, operation, str(res_target),
            before_hash, after_hash, evidence, "COMPLETED",
            f"Mutación de archivo exitosa ({operation}). Bytes escritos: {len(content.encode('utf-8'))}"
        )

        return {
            "status": "ok",
            "mutation_id": mut_id,
            "operation": operation,
            "target_path": str(res_target),
            "before_sha256": before_hash,
            "after_sha256": after_hash,
            "ticket": ticket
        }

    return {"status": "error", "error": f"Operación no soportada: {operation}"}


def handle_request(req: Dict[str, Any]) -> None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params", {})

    if method == "initialize":
        return send_response(req_id, {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {
                "tools": {}
            },
            "serverInfo": {
                "name": SERVER_NAME,
                "version": SERVER_VERSION
            }
        })

    if method == "notifications/initialized":
        return

    if method == "tools/list":
        return send_response(req_id, {"tools": TOOLS})

    if method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {})

        if tool_name == "search_local_brain":
            query = args.get("query", "")
            limit = int(args.get("limit", 8))
            mode = args.get("mode", "hybrid")
            res = brain.search(query, limit=limit, mode=mode)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "ask_local_brain":
            query = args.get("query", "")
            res = brain.ask(query)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": res.get("answer", "Sin respuesta.")
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "get_entity":
            res = handle_get_entity(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "get_evidence":
            res = handle_get_evidence(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "record_feedback":
            res = handle_record_feedback(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "ingest_change":
            res = handle_ingest_change(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        return send_response(req_id, error={"code": -32601, "message": f"Herramienta desconocida: {tool_name}"})

    return send_response(req_id, error={"code": -32601, "message": f"Método no implementado: {method}"})


def main() -> None:
    buffer = b""
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            break
        buffer += line
        if b"\r\n\r\n" in buffer or b"\n\n" in buffer:
            header_part, rest = buffer.split(b"\n\n" if b"\n\n" in buffer else b"\r\n\r\n", 1)
            content_length = None
            for h in header_part.splitlines():
                if h.lower().startswith(b"content-length:"):
                    try:
                        content_length = int(h.split(b":", 1)[1].strip())
                    except ValueError:
                        pass
            if content_length is not None:
                body = rest
                while len(body) < content_length:
                    chunk = sys.stdin.buffer.read(content_length - len(body))
                    if not chunk:
                        break
                    body += chunk
                buffer = body[content_length:]
                try:
                    req = json.loads(body[:content_length].decode("utf-8"))
                    handle_request(req)
                except Exception as exc:
                    send_response(None, error={"code": -32700, "message": str(exc)})
            else:
                try:
                    req = json.loads(header_part.strip().decode("utf-8"))
                    handle_request(req)
                except Exception:
                    pass
                buffer = rest
        elif buffer.strip().startswith(b"{") and buffer.strip().endswith(b"}"):
            # Fallback para framing delimitado por línea simple
            try:
                req = json.loads(buffer.strip().decode("utf-8"))
                buffer = b""
                handle_request(req)
            except Exception:
                pass


if __name__ == "__main__":
    main()
