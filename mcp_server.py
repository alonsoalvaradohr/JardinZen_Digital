#!/usr/bin/env python3
"""
Servidor local MCP (Model Context Protocol) para Jardinero y JardinZen (JZ-024).
Exposicion estándar de herramientas de búsqueda local para agentes de IA (Claude, Codex, Antigravity).

Protocolo: JSON-RPC 2.0 sobre stdio.
Seguridad: Solo lectura sobre el corpus local, offline, sin telemetría externa.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import brain

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "jardinzen-search-mcp"
SERVER_VERSION = "1.0.0"

TOOLS = [
    {
        "name": "search_local_brain",
        "description": (
            "Busca en los 2.9 millones de archivos inventariados y más de 1.15 millones de pasajes "
            "embebidos del equipo local. Combina búsqueda léxica (FTS5 BM25), semántica vectorial (sqlite-vec) "
            "y coincidencias simbólicas exactas de nombres de archivo y rutas con ranking RRF explicable."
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
    }
]


def send_response(req_id, result=None, error=None):
    resp = {"jsonrpc": "2.0", "id": req_id}
    if error is not None:
        resp["error"] = error
    else:
        resp["result"] = result
    out = json.dumps(resp, ensure_ascii=False)
    sys.stdout.write(f"Content-Length: {len(out.encode('utf-8'))}\r\n\r\n{out}")
    sys.stdout.flush()


def handle_request(req):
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

        return send_response(req_id, error={"code": -32601, "message": f"Herramienta desconocida: {tool_name}"})

    return send_response(req_id, error={"code": -32601, "message": f"Método no implementado: {method}"})


def main():
    buffer = ""
    while True:
        line = sys.stdin.readline()
        if not line:
            break
        buffer += line
        if "\r\n\r\n" in buffer or "\n\n" in buffer:
            header_part, rest = buffer.split("\n\n" if "\n\n" in buffer else "\r\n\r\n", 1)
            content_length = None
            for h in header_part.splitlines():
                if h.lower().startswith("content-length:"):
                    content_length = int(h.split(":", 1)[1].strip())
            if content_length is not None:
                body = rest
                while len(body.encode("utf-8")) < content_length:
                    chunk = sys.stdin.read(content_length - len(body.encode("utf-8")))
                    if not chunk:
                        break
                    body += chunk
                buffer = body[content_length:]
                try:
                    req = json.loads(body[:content_length])
                    handle_request(req)
                except Exception as exc:
                    send_response(None, error={"code": -32700, "message": str(exc)})
            else:
                # Intento de parseo directo línea por línea si no hay Content-Length
                try:
                    req = json.loads(header_part.strip())
                    handle_request(req)
                except Exception:
                    pass
                buffer = rest


if __name__ == "__main__":
    main()
