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
import grafo_simbolico
import hardware_gates
import brujula_controller

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "jardinzen-brujula-mcp"
SERVER_VERSION = "3.0.0"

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
                "project": {
                    "type": "string",
                    "description": "Clave canónica opcional del proyecto para aplicar la política BRÚJULA por proyecto."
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
    },
    {
        "name": "open_code_window",
        "description": (
            "Agent-Computer Interface (SWE-agent ACI): Inspecciona un tramo acotado de código fuente "
            "o función específica (<= 80 líneas numeradas) evitando volcar archivos completos al contexto del LLM. "
            "Aplica validación anti-path-traversal y redacción estricta de secretos."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Ruta del archivo de código dentro de un workspace o proyecto autorizado."
                },
                "symbol_or_line": {
                    "type": ["string", "integer"],
                    "description": "Nombre de símbolo/función/clase (def, class, fn) o número de línea central."
                },
                "context_lines": {
                    "type": "integer",
                    "description": "Cantidad de líneas de contexto a mostrar alrededor del símbolo o línea (por defecto 35, máx 40).",
                    "default": 35
                }
            },
            "required": ["path", "symbol_or_line"]
        }
    },
    {
        "name": "save_ticket_handoff",
        "description": (
            "Memoria Paginada L1/L2 (MemGPT style): Persiste de forma estructurada y durable el resumen "
            "de 5 líneas (OBJETIVO, PUNTO, VISTO, CAUSA, SIGUIENTE) y métricas operativas en brujula_handoffs (brain.sqlite3). "
            "Rechaza payloads incompletos, placeholders vacíos o campos con >280 caracteres."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket": {
                    "type": "string",
                    "description": "Identificador único del ticket (ej: 'JZ-037')."
                },
                "project": {
                    "type": "string",
                    "description": "Proyecto asociado (por defecto 'JardinZen_Digital').",
                    "default": "JardinZen_Digital"
                },
                "objetivo": {
                    "type": "string",
                    "description": "Línea 1: qué se quería lograr y cómo se ve terminado (<= 280 caracteres)."
                },
                "punto": {
                    "type": "string",
                    "description": "Línea 2: rama @ commit y estado de firmware/código (<= 280 caracteres)."
                },
                "visto": {
                    "type": "string",
                    "description": "Línea 3: observación empírica o métrica numérica de prueba (<= 280 caracteres)."
                },
                "causa": {
                    "type": "string",
                    "description": "Línea 4: causa raíz confirmada o sospecha con archivo:línea (<= 280 caracteres)."
                },
                "siguiente": {
                    "type": "string",
                    "description": "Línea 5: una sola acción atómica a ejecutar a continuación (<= 280 caracteres)."
                },
                "quota_open_pct": {
                    "type": "number",
                    "description": "Porcentaje de cuota de contexto/modelo al abrir el ticket."
                },
                "quota_close_pct": {
                    "type": "number",
                    "description": "Porcentaje de cuota de contexto/modelo al cerrar el ticket."
                },
                "hardware_trips": {
                    "type": "integer",
                    "description": "Número de idas o intervenciones físicas en el hardware/equipo (por defecto 0).",
                    "default": 0
                },
                "load_minutes": {
                    "type": "number",
                    "description": "Minutos invertidos en compilación, carga o ejecución."
                },
                "commit_sha": {
                    "type": "string",
                    "description": "Hash SHA del commit Git local generado."
                },
                "agent_id": {
                    "type": "string",
                    "description": "Identificador del agente ejecutor."
                },
                "model": {
                    "type": "string",
                    "description": "Modelo de lenguaje utilizado."
                }
            },
            "required": ["ticket", "objetivo", "punto", "visto", "causa", "siguiente"]
        }
    },
    {
        "name": "get_ticket_handoff",
        "description": (
            "Memoria Paginada L1/L2: Recupera el último handoff o historial de resúmenes de 5 líneas "
            "asociados a un ticket o proyecto desde brujula_handoffs (brain.sqlite3) en < 10 ms."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ticket": {
                    "type": "string",
                    "description": "Identificador del ticket (opcional si se especifica project)."
                },
                "project": {
                    "type": "string",
                    "description": "Nombre del proyecto (opcional)."
                },
                "limit": {
                    "type": "integer",
                    "description": "Cantidad máxima de handoffs a retornar (por defecto 1, máx 20).",
                    "default": 1
                }
            }
        }
    },
    {
        "name": "inspect_scratch_log",
        "description": (
            "Agent-Computer Interface (SWE-agent ACI): Inspecciona un archivo de log temporal en scratch/, "
            "devolviendo solo las últimas líneas (cola) y líneas de error/falla, previniendo la saturación "
            "del contexto del agente por logs masivos."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "log_path": {
                    "type": "string",
                    "description": "Ruta del archivo de log dentro de scratch/ o workspace autorizado."
                },
                "tail_lines": {
                    "type": "integer",
                    "description": "Cantidad de líneas de cola a retornar (por defecto 5, máx 25).",
                    "default": 5
                }
            },
            "required": ["log_path"]
        }
    },
    {
        "name": "get_repo_map",
        "description": (
            "Grafo Simbólico Multi-lenguaje (JZ-038 · F2): Calcula el mapa de relevancia topológica "
            "y simbólica de un repositorio mediante Personalized PageRank (alpha=0.85) sobre aristas "
            "FACT (imports, includes, links_to) y definiciones de símbolos multi-lenguaje (Python, C/C++, TS/JS, Markdown)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_path": {
                    "type": "string",
                    "description": "Ruta canónica o relativa del proyecto/repositorio Git registrado."
                },
                "query_terms": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Términos conceptuales o nombres de símbolos para sesgar el vector de personalización (PPR)."
                },
                "top_k": {
                    "type": "integer",
                    "description": "Cantidad máxima de archivos ordenados a retornar (por defecto 10, máx 50).",
                    "default": 10
                }
            },
            "required": ["project_path"]
        }
    },
    {
        "name": "run_hardware_preflight",
        "description": (
            "Compuertas Físicas Pre-Hardware (JZ-041): Inspección pasiva de puertos COM (sin pulso DTR/reset), "
            "auditoría determinista de SRAM para ejecutables AVR (.elf <= 4,423 B) y runner de suite n0 en PC. "
            "Garantía Zero-Movement: nunca abre comunicación serial para mover motores ni flashear firmware."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "gate": {
                    "type": "string",
                    "enum": ["com_ports", "audit_sram", "n0_suite", "all"],
                    "description": "Compuerta a ejecutar: 'com_ports' (inspección pasiva), 'audit_sram' (Mega <= 4,423 B), 'n0_suite' (pruebas en PC), o 'all'.",
                    "default": "all"
                },
                "expected_mega_port": {
                    "type": "string",
                    "description": "Puerto COM esperado para Arduino Mega (opcional, ej: 'COM3')."
                },
                "expected_c5_port": {
                    "type": "string",
                    "description": "Puerto COM esperado para ESP32-C5 (opcional, ej: 'COM4')."
                },
                "elf_path": {
                    "type": "string",
                    "description": "Ruta al binario .elf a auditar para 'audit_sram' (opcional)."
                },
                "nm_output": {
                    "type": "string",
                    "description": "Volcado de texto de avr-nm para análisis directo sin binario (opcional)."
                }
            }
        }
    }
]


# Por defecto "content-length" para llamadas directas in-process de suites legacy (JZ-028);
# en stdio real (`main()`), auto-negocia "ndjson" cuando el cliente envía '{...}\n' (agy, codex, claude).
_WIRE_FRAMING = "content-length"


def send_response(req_id: Any, result: Any = None, error: Any = None) -> None:
    resp: Dict[str, Any] = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        resp["error"] = error
    else:
        resp["result"] = result
    # Garantizar una sola línea compacta sin saltos embebidos (requisito estricto MCP NDJSON)
    out = json.dumps(resp, ensure_ascii=False, separators=(",", ":"))
    encoded = out.encode("utf-8")
    if _WIRE_FRAMING == "content-length":
        payload = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii") + encoded
        if hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write(payload)
            sys.stdout.buffer.flush()
        else:
            sys.stdout.write(payload.decode("utf-8"))
            sys.stdout.flush()
    else:
        payload = encoded + b"\n"
        if hasattr(sys.stdout, "buffer"):
            sys.stdout.buffer.write(payload)
            sys.stdout.buffer.flush()
        else:
            sys.stdout.write(out + "\n")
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
    Conecta en modo lectura segura (?mode=ro, sin immutable=1 para evitar SQLITE_CORRUPT
    ante escrituras/purgas) limitando RAM (cache_size <= 16 MB, mmap_size=0).
    """
    con = sqlite3.connect(f"file:{Path(brain_db).as_posix()}?mode=ro", uri=True, timeout=15.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=15000")
    con.execute("PRAGMA query_only=ON")
    con.execute("PRAGMA cache_size=-16000")
    con.execute("PRAGMA mmap_size=0")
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

    project = args.get("project")
    if project is not None and (not isinstance(project, str) or not project.strip()):
        return {"status": "error", "error": "project debe ser una clave no vacía cuando se especifica."}
    try:
        permission = brujula_controller.status(project=project, repo_root=HERE)["permission"]
    except Exception as exc:
        return {"status": "error", "error": f"Controlador JZ-069 no disponible; mutación denegada: {type(exc).__name__}"}
    if permission["effective"] == "READ_ONLY":
        return {"status": "error", "error": "Mutación denegada: permiso efectivo READ_ONLY en el controlador JZ-069."}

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


def _get_confirmed_project_roots() -> List[Path]:
    """Recupera las raíces de proyectos confirmadas en inventario/brain para open_code_window."""
    roots = [PROJECT_WORKSPACE_ROOT, GARDEN_CANONICAL_ROOT] + AUTHORIZED_POT_ROOTS
    try:
        con = sqlite3.connect(f"file:{brain.DB_FILE}?mode=ro", uri=True, timeout=1.0)
        cur = con.cursor()
        cur.execute("SELECT canonical_path FROM project_entities WHERE canonical_path IS NOT NULL")
        for (cpath,) in cur.fetchall():
            if cpath and os.path.isdir(cpath):
                roots.append(Path(cpath).resolve())
        con.close()
    except Exception:
        pass
    # Deduplicar preservando orden
    dedup = []
    seen = set()
    for r in roots:
        sr = str(r).lower()
        if sr not in seen:
            seen.add(sr)
            dedup.append(r)
    return dedup


def handle_open_code_window(args: Dict[str, Any]) -> Dict[str, Any]:
    path_param = args.get("path", "").strip()
    symbol_or_line = args.get("symbol_or_line")
    context_lines = args.get("context_lines", 35)

    if not path_param or symbol_or_line is None:
        return {"status": "error", "error": "path y symbol_or_line son obligatorios."}

    try:
        context_lines = max(5, min(int(context_lines), 40))
    except (TypeError, ValueError):
        context_lines = 35

    allowed_roots = _get_confirmed_project_roots()
    safe, resolved, msg = validate_path_security(path_param, allowed_roots)
    if not safe or resolved is None:
        return {"status": "error", "error": f"Acceso a código denegado: {msg}"}

    # Comprobación de seguridad contra archivos y extensiones sensibles
    fname = resolved.name.lower()
    fext = resolved.suffix.lower()
    if fname in brain.SENSITIVE_NAMES or fext in brain.SENSITIVE_EXTS:
        return {"status": "error", "error": f"Acceso denegado: '{resolved.name}' es un archivo sensible o credencial protegida."}

    if not resolved.is_file():
        return {"status": "error", "error": f"El archivo '{resolved}' no existe o no es un archivo regular."}

    try:
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception as exc:
        return {"status": "error", "error": f"No se pudo leer el archivo: {exc}"}

    total_lines = len(lines)
    target_line = None

    # Si symbol_or_line es número o string convertible a entero
    is_line_number = False
    if isinstance(symbol_or_line, int):
        target_line = symbol_or_line
        is_line_number = True
    elif isinstance(symbol_or_line, str) and symbol_or_line.strip().isdigit():
        target_line = int(symbol_or_line.strip())
        is_line_number = True

    matched_symbol = None
    if not is_line_number:
        query = str(symbol_or_line).strip()
        # 1. Intentar resolver vía tabla code_symbols de brain.sqlite3 (JZ-038)
        try:
            con_sym = sqlite3.connect(brain.DB_FILE)
            cur_sym = con_sym.cursor()
            cur_sym.execute(
                """
                SELECT cs.line_start, cs.symbol_name
                FROM code_symbols cs
                JOIN documents d ON cs.doc_id = d.id
                WHERE (d.path = ? OR d.path = ?)
                  AND cs.symbol_name = ?
                LIMIT 1
                """,
                (str(resolved), str(resolved).lower(), query)
            )
            row_sym = cur_sym.fetchone()
            con_sym.close()
            if row_sym and row_sym[0]:
                target_line = int(row_sym[0])
                matched_symbol = str(row_sym[1])
        except Exception:
            pass

        # 2. Si no se encontró en code_symbols, fallback a escaneo de patrones en memoria
        if target_line is None:
            patterns = [
                re.compile(rf"^\s*(?:def|class|async\s+def)\s+{re.escape(query)}\b"),
                re.compile(rf"\b{re.escape(query)}\b")
            ]
            found = False
            for p in patterns:
                for idx, line in enumerate(lines, 1):
                    if p.search(line):
                        target_line = idx
                        matched_symbol = query
                        found = True
                        break
                if found:
                    break

        if target_line is None:
            return {
                "status": "error",
                "error": f"Símbolo o función '{query}' no encontrado en '{resolved.name}' ({total_lines} líneas)."
            }

    # Delimitar ventana alrededor de target_line (1-indexed)
    start_line = max(1, target_line - context_lines)
    end_line = min(total_lines, target_line + context_lines)
    # Acotación dura a <= 80 líneas
    if (end_line - start_line + 1) > 80:
        end_line = start_line + 79

    # Extraer y aplicar redacción de secretos línea por línea
    window_lines = []
    has_redactions = False
    for lno in range(start_line, end_line + 1):
        raw_l = lines[lno - 1].rstrip("\r\n")
        if brain.SECRET_RE.search(raw_l):
            raw_l = brain.SECRET_RE.sub("[REDACTED_SECRET]", raw_l)
            has_redactions = True
        window_lines.append(f"L{lno}: {raw_l}")

    formatted_snippet = "\n".join(window_lines)

    return {
        "status": "ok",
        "path": str(resolved),
        "name": resolved.name,
        "symbol_or_line": symbol_or_line,
        "matched_symbol": matched_symbol,
        "target_line": target_line,
        "start_line": start_line,
        "end_line": end_line,
        "total_file_lines": total_lines,
        "returned_lines": len(window_lines),
        "has_redactions": has_redactions,
        "snippet": formatted_snippet
    }


def handle_save_ticket_handoff(args: Dict[str, Any]) -> Dict[str, Any]:
    ticket = args.get("ticket", "").strip()
    project = args.get("project", "JardinZen_Digital").strip() or "JardinZen_Digital"
    objetivo = args.get("objetivo", "").strip()
    punto = args.get("punto", "").strip()
    visto = args.get("visto", "").strip()
    causa = args.get("causa", "").strip()
    siguiente = args.get("siguiente", "").strip()

    fields = {
        "ticket": ticket,
        "objetivo": objetivo,
        "punto": punto,
        "visto": visto,
        "causa": causa,
        "siguiente": siguiente
    }

    # 1. Validar presencia
    missing = [k for k, v in fields.items() if not v]
    if missing:
        return {
            "status": "error",
            "error": f"Campos obligatorios faltantes o vacíos: {', '.join(missing)}"
        }

    # 2. Validar longitud concisa (<= 280 caracteres por línea de resumen)
    long_fields = [k for k in ("objetivo", "punto", "visto", "causa", "siguiente") if len(fields[k]) > 280]
    if long_fields:
        return {
            "status": "error",
            "error": f"Los siguientes campos exceden el límite de 280 caracteres: {', '.join(long_fields)}"
        }

    # 3. Rechazar placeholders vacíos o indolentes
    invalid_patterns = re.compile(r"^(?:TODO|pendiente|por\s+definir|none|n/a|\?|-+)$", re.IGNORECASE)
    placeholder_fields = [k for k in ("objetivo", "punto", "visto", "causa", "siguiente") if invalid_patterns.match(fields[k])]
    if placeholder_fields:
        return {
            "status": "error",
            "error": f"Campos con placeholders no informativos ('TODO', 'pendiente'): {', '.join(placeholder_fields)}"
        }

    quota_open_pct = args.get("quota_open_pct")
    quota_close_pct = args.get("quota_close_pct")
    hardware_trips = args.get("hardware_trips", 0)
    load_minutes = args.get("load_minutes")
    commit_sha = args.get("commit_sha")
    agent_id = args.get("agent_id")
    model = args.get("model")

    created_at = datetime.datetime.now(datetime.timezone.utc).isoformat()

    try:
        con = sqlite3.connect(brain.DB_FILE, timeout=5.0)
        cur = con.cursor()
        cur.execute(
            """
            INSERT INTO brujula_handoffs
            (ticket, project, objetivo, punto, visto, causa, siguiente,
             quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
             commit_sha, agent_id, model, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ticket, project, objetivo, punto, visto, causa, siguiente,
                quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
                commit_sha, agent_id, model, created_at
            )
        )
        handoff_id = cur.lastrowid
        con.commit()
        con.close()
    except Exception as exc:
        return {"status": "error", "error": f"Error persistiendo handoff en SQLite: {exc}"}

    return {
        "status": "ok",
        "handoff_id": handoff_id,
        "ticket": ticket,
        "project": project,
        "created_at": created_at,
        "summary_5_lines": (
            f"OBJETIVO:  {objetivo}\n"
            f"PUNTO:     {punto}\n"
            f"VISTO:     {visto}\n"
            f"CAUSA:     {causa}\n"
            f"SIGUIENTE: {siguiente}"
        )
    }


def handle_get_ticket_handoff(args: Dict[str, Any]) -> Dict[str, Any]:
    ticket = args.get("ticket", "").strip() if args.get("ticket") else None
    project = args.get("project", "").strip() if args.get("project") else None
    limit = args.get("limit", 1)

    try:
        limit = max(1, min(int(limit), 20))
    except (TypeError, ValueError):
        limit = 1

    try:
        con = _connect_brain_readonly(str(brain.DB_FILE))
        cur = con.cursor()
        if ticket and project:
            cur.execute(
                """
                SELECT id, ticket, project, objetivo, punto, visto, causa, siguiente,
                       quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
                       commit_sha, agent_id, model, created_at
                FROM brujula_handoffs
                WHERE ticket = ? AND project = ?
                ORDER BY id DESC LIMIT ?
                """, (ticket, project, limit)
            )
        elif ticket:
            cur.execute(
                """
                SELECT id, ticket, project, objetivo, punto, visto, causa, siguiente,
                       quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
                       commit_sha, agent_id, model, created_at
                FROM brujula_handoffs
                WHERE ticket = ?
                ORDER BY id DESC LIMIT ?
                """, (ticket, limit)
            )
        elif project:
            cur.execute(
                """
                SELECT id, ticket, project, objetivo, punto, visto, causa, siguiente,
                       quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
                       commit_sha, agent_id, model, created_at
                FROM brujula_handoffs
                WHERE project = ?
                ORDER BY id DESC LIMIT ?
                """, (project, limit)
            )
        else:
            cur.execute(
                """
                SELECT id, ticket, project, objetivo, punto, visto, causa, siguiente,
                       quota_open_pct, quota_close_pct, hardware_trips, load_minutes,
                       commit_sha, agent_id, model, created_at
                FROM brujula_handoffs
                ORDER BY id DESC LIMIT ?
                """, (limit,)
            )

        rows = cur.fetchall()
        con.close()
    except Exception as exc:
        return {"status": "error", "error": f"Error leyendo brujula_handoffs: {exc}"}

    handoffs = [dict(r) for r in rows]
    for h in handoffs:
        h["summary_5_lines"] = (
            f"OBJETIVO:  {h['objetivo']}\n"
            f"PUNTO:     {h['punto']}\n"
            f"VISTO:     {h['visto']}\n"
            f"CAUSA:     {h['causa']}\n"
            f"SIGUIENTE: {h['siguiente']}"
        )

    return {
        "status": "ok",
        "count": len(handoffs),
        "latest": handoffs[0] if handoffs else None,
        "handoffs": handoffs
    }


def handle_inspect_scratch_log(args: Dict[str, Any]) -> Dict[str, Any]:
    log_path_param = args.get("log_path", "").strip()
    tail_lines_count = args.get("tail_lines", 5)

    if not log_path_param:
        return {"status": "error", "error": "log_path es obligatorio."}

    try:
        tail_lines_count = max(1, min(int(tail_lines_count), 25))
    except (TypeError, ValueError):
        tail_lines_count = 5

    # Permitir workspace local y proyectos confirmados
    allowed_roots = _get_confirmed_project_roots()
    safe, resolved, msg = validate_path_security(log_path_param, allowed_roots)
    if not safe or resolved is None:
        return {"status": "error", "error": f"Acceso a log denegado: {msg}"}

    fname = resolved.name.lower()
    fext = resolved.suffix.lower()
    if fname in brain.SENSITIVE_NAMES or fext in brain.SENSITIVE_EXTS:
        return {"status": "error", "error": f"Acceso denegado: '{resolved.name}' es sensible."}

    if not resolved.is_file():
        return {"status": "error", "error": f"El archivo de log '{resolved}' no existe o no es un archivo regular."}

    try:
        with open(resolved, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
    except Exception as exc:
        return {"status": "error", "error": f"No se pudo leer log: {exc}"}

    total_lines = len(all_lines)
    error_pattern = re.compile(r"(?i)\b(?:error|fail|failed|failure|exception|traceback|fatal|critical)\b")

    error_lines = []
    for idx, line in enumerate(all_lines, 1):
        if error_pattern.search(line):
            cleaned = line.rstrip("\r\n")
            if brain.SECRET_RE.search(cleaned):
                cleaned = brain.SECRET_RE.sub("[REDACTED_SECRET]", cleaned)
            error_lines.append(f"L{idx}: {cleaned}")
            if len(error_lines) >= 20:  # Limitar a máximo 20 líneas de error para no inflar contexto
                break

    # Obtener las últimas tail_lines
    start_tail_idx = max(0, total_lines - tail_lines_count)
    tail_slice = []
    for idx in range(start_tail_idx, total_lines):
        cleaned = all_lines[idx].rstrip("\r\n")
        if brain.SECRET_RE.search(cleaned):
            cleaned = brain.SECRET_RE.sub("[REDACTED_SECRET]", cleaned)
        tail_slice.append(f"L{idx + 1}: {cleaned}")

    return {
        "status": "ok",
        "log_path": str(resolved),
        "name": resolved.name,
        "total_lines": total_lines,
        "tail_lines_count": len(tail_slice),
        "tail": tail_slice,
        "error_lines_count": len(error_lines),
        "errors": error_lines
    }


def handle_get_repo_map(args: Dict[str, Any]) -> Dict[str, Any]:
    project_path_param = args.get("project_path", "").strip()
    query_terms = args.get("query_terms") or []
    top_k = args.get("top_k", 10)

    if not project_path_param:
        return {"status": "error", "error": "project_path es obligatorio."}

    try:
        top_k = max(1, min(int(top_k), 50))
    except (TypeError, ValueError):
        top_k = 10

    if isinstance(query_terms, str):
        query_terms = [q.strip() for q in query_terms.split() if q.strip()]

    # Validar seguridad de la ruta
    allowed_roots = _get_confirmed_project_roots()
    safe, resolved, msg = validate_path_security(project_path_param, allowed_roots)
    if not safe or resolved is None:
        return {"status": "error", "error": f"Acceso denegado a proyecto: {msg}"}

    try:
        repomap = grafo_simbolico.compute_repo_map(str(resolved), query_terms=query_terms, top_k=top_k)
        return {
            "status": "ok",
            "project_path": str(resolved),
            "query_terms": query_terms,
            "top_k": top_k,
            "repomap": repomap
        }
    except Exception as exc:
        return {"status": "error", "error": f"Fallo al calcular repo map: {exc}"}


def handle_run_hardware_preflight(args: Dict[str, Any]) -> Dict[str, Any]:
    gate = args.get("gate", "all")
    expected_mega = args.get("expected_mega_port")
    expected_c5 = args.get("expected_c5_port")
    elf_path = args.get("elf_path")
    nm_output = args.get("nm_output")

    result: Dict[str, Any] = {"status": "ok", "gate": gate}

    if gate in ("com_ports", "all"):
        result["com_ports"] = hardware_gates.preflight_com_ports(
            expected_mega_port=expected_mega,
            expected_c5_port=expected_c5
        )

    if gate in ("audit_sram", "all"):
        if nm_output:
            result["sram_audit"] = hardware_gates.audit_avr_elf_sram(nm_output, is_raw_output=True)
        elif elf_path:
            # Validar seguridad de la ruta elf
            allowed_roots = _get_confirmed_project_roots() + [PROJECT_WORKSPACE_ROOT]
            safe, resolved, msg = validate_path_security(elf_path, allowed_roots)
            if not safe or resolved is None:
                result["sram_audit"] = {"status": "error", "error": f"Acceso denegado a archivo ELF: {msg}", "allowed": False}
            else:
                result["sram_audit"] = hardware_gates.audit_avr_elf_sram(str(resolved))
        else:
            if gate == "audit_sram":
                result["sram_audit"] = {"status": "error", "error": "Se requiere 'elf_path' o 'nm_output' para audit_sram.", "allowed": False}

    if gate in ("n0_suite", "all"):
        # n0_suite por defecto solo se corre si se pidió explícitamente o como parte de preflight completo
        if gate == "n0_suite":
            result["n0_suite"] = hardware_gates.run_n0_suite()

    return result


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

        if tool_name == "open_code_window":
            res = handle_open_code_window(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "save_ticket_handoff":
            res = handle_save_ticket_handoff(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "get_ticket_handoff":
            res = handle_get_ticket_handoff(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "inspect_scratch_log":
            res = handle_inspect_scratch_log(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "get_repo_map":
            res = handle_get_repo_map(args)
            return send_response(req_id, {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(res, indent=2, ensure_ascii=False)
                    }
                ],
                "isError": res.get("status") == "error"
            })

        if tool_name == "run_hardware_preflight":
            res = handle_run_hardware_preflight(args)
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
    global _WIRE_FRAMING
    while True:
        line = sys.stdin.buffer.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue

        # Caso 1: Framing NDJSON estándar MCP (agy, codex, claude envían '{...}\n' por línea)
        if stripped.startswith(b"{"):
            _WIRE_FRAMING = "ndjson"
            try:
                req = json.loads(stripped.decode("utf-8"))
                handle_request(req)
            except Exception as exc:
                send_response(None, error={"code": -32700, "message": str(exc)})
            continue

        # Caso 2: Framing con cabeceras HTTP/LSP ('Content-Length: N\r\n\r\n')
        if stripped.lower().startswith(b"content-length:"):
            _WIRE_FRAMING = "content-length"
            try:
                content_length = int(stripped.split(b":", 1)[1].strip())
            except ValueError:
                continue
            # Consumir cabeceras restantes hasta línea vacía
            while True:
                hdr_line = sys.stdin.buffer.readline()
                if not hdr_line or hdr_line in (b"\r\n", b"\n"):
                    break
            body = b""
            while len(body) < content_length:
                chunk = sys.stdin.buffer.read(content_length - len(body))
                if not chunk:
                    break
                body += chunk
            try:
                req = json.loads(body[:content_length].decode("utf-8"))
                handle_request(req)
            except Exception as exc:
                send_response(None, error={"code": -32700, "message": str(exc)})


if __name__ == "__main__":
    main()
