#!/usr/bin/env python3
"""
BRÚJULA — Grafo Simbólico Multi-Lenguaje y Personalized PageRank (JZ-038 / Fase F2).

Este módulo implementa el motor de extracción estática determinista (100% libre de LLM)
y localización topológica de código para el World Model del Jardín Digital.

Capacidades:
1. Parsers estáticos para:
   - Python: ast.parse para FunctionDef, AsyncFunctionDef, ClassDef, Import e ImportFrom.
   - C/C++/Arduino: regex léxicas seguras y conteo de llaves para structs, classes,
     enums, defines/constantes, funciones e includes (#include "...").
   - TypeScript/JavaScript: regex deterministas para import ... from '...',
     export (function, class, interface, type, enum, const).
   - Markdown: enlaces relativos Markdown [label](target) y wikilinks [[target]].
2. Tablas y relaciones en brain.sqlite3:
   - Tabla `code_symbols`: símbolos extraídos (doc_id, project_path, symbol_name,
     kind, line_start, line_end, signature).
   - Aristas en `edges`: relaciones tipadas `imports`, `includes`, `links_to`,
     con estado 'FACT', score=1.0 y método 'static_symbol_parser'.
3. Localizador Personalized PageRank (PPR, damping=0.85, power iteration):
   - `compute_repo_map(project_path, query_terms, top_k=10)`
"""
from __future__ import annotations

import ast
import datetime
import gzip
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

DEFAULT_BRAIN_DB = Path(os.path.expandvars(r"%LOCALAPPDATA%\JardinZen\brain.sqlite3"))
DEFAULT_INV_DB = Path(os.path.expandvars(r"%LOCALAPPDATA%\JardinZen\inventario.sqlite3"))

MAX_FILE_SIZE_BYTES = 500_000

PYTHON_EXTS = {".py"}
CPP_EXTS = {".h", ".hpp", ".c", ".cpp", ".ino"}
TS_JS_EXTS = {".ts", ".tsx", ".js", ".jsx"}
MD_EXTS = {".md"}
ALL_SYMBOLIC_EXTS = PYTHON_EXTS | CPP_EXTS | TS_JS_EXTS | MD_EXTS


# ==============================================================================
# 1. PARSERS ESTÁTICOS DETERMINISTAS (Zero-LLM)
# ==============================================================================

def parse_python_symbols_and_imports(content: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Extrae definiciones de símbolos y módulos importados de código Python."""
    symbols: List[Dict[str, Any]] = []
    imports: List[str] = []

    try:
        tree = ast.parse(content)
    except SyntaxError:
        return symbols, imports

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args_list = []
            for arg in node.args.args:
                args_list.append(arg.arg)
            sig = f"def {node.name}({', '.join(args_list)})"
            symbols.append({
                "symbol_name": node.name,
                "kind": "function",
                "line_start": node.lineno,
                "line_end": getattr(node, "end_lineno", node.lineno),
                "signature": sig
            })
        elif isinstance(node, ast.ClassDef):
            bases_list = [ast.unparse(b) for b in node.bases] if hasattr(ast, "unparse") else []
            base_str = f"({', '.join(bases_list)})" if bases_list else ""
            sig = f"class {node.name}{base_str}"
            symbols.append({
                "symbol_name": node.name,
                "kind": "class",
                "line_start": node.lineno,
                "line_end": getattr(node, "end_lineno", node.lineno),
                "signature": sig
            })
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            dots = "." * (node.level or 0)
            target = f"{dots}{mod}" if dots else mod
            if target:
                imports.append(target)
            for alias in node.names:
                if target:
                    imports.append(f"{target}.{alias.name}")
                else:
                    imports.append(alias.name)

    return symbols, imports


C_INCLUDE_RE = re.compile(r'^[ \t]*#[ \t]*include[ \t]*["<]([^">]+)[">]', re.MULTILINE)
C_STRUCT_CLASS_RE = re.compile(
    r'^[ \t]*(?:typedef[ \t]+)?(struct|class|enum)[ \t]+([a-zA-Z_][a-zA-Z0-9_]*)',
    re.MULTILINE
)
C_DEFINE_MACRO_RE = re.compile(
    r'^[ \t]*#[ \t]*define[ \t]+([a-zA-Z_][a-zA-Z0-9_]*)(?:\(([^)]*)\))?[ \t]*(.*)',
    re.MULTILINE
)
C_FUNC_RE = re.compile(
    r'^[ \t]*([a-zA-Z_][a-zA-Z0-9_*& \t]+?)\b([a-zA-Z_][a-zA-Z0-9_]*)\s*\(([^)]*)\)\s*(?:const\s*)?\{',
    re.MULTILINE
)

C_CONTROL_KEYWORDS = {"if", "for", "while", "switch", "catch", "return"}


def parse_cpp_symbols_and_includes(content: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Extrae definiciones e includes de código C/C++/Arduino."""
    symbols: List[Dict[str, Any]] = []
    includes: List[str] = []

    # Extraer #include
    for match in C_INCLUDE_RE.finditer(content):
        inc = match.group(1).strip()
        if inc:
            includes.append(inc)

    # Convertir a líneas para cálculo de lineno
    lines = content.splitlines(keepends=True)
    line_offsets = []
    curr = 0
    for l in lines:
        line_offsets.append(curr)
        curr += len(l)

    def offset_to_line(off: int) -> int:
        import bisect
        idx = bisect.bisect_right(line_offsets, off) - 1
        return max(1, idx + 1)

    # Extraer macros / defines importantes
    for match in C_DEFINE_MACRO_RE.finditer(content):
        m_name = match.group(1).strip()
        if m_name and not m_name.startswith("_"):
            lno = offset_to_line(match.start())
            sig = match.group(0).strip()
            if len(sig) > 80:
                sig = sig[:77] + "..."
            symbols.append({
                "symbol_name": m_name,
                "kind": "macro_const",
                "line_start": lno,
                "line_end": lno,
                "signature": sig
            })

    # Extraer structs / classes / enums
    for match in C_STRUCT_CLASS_RE.finditer(content):
        kind_str = match.group(1).strip()
        c_name = match.group(2).strip()
        lno = offset_to_line(match.start())
        sig = f"{kind_str} {c_name}"
        symbols.append({
            "symbol_name": c_name,
            "kind": kind_str,
            "line_start": lno,
            "line_end": lno,
            "signature": sig
        })

    # Extraer funciones con conteo de llaves para delimitar line_end
    for match in C_FUNC_RE.finditer(content):
        ret_type = match.group(1).strip()
        func_name = match.group(2).strip()
        params = match.group(3).strip()

        # Filtrar palabras reservadas
        if func_name in C_CONTROL_KEYWORDS or ret_type in C_CONTROL_KEYWORDS:
            continue
        if any(kw in ret_type.split() for kw in C_CONTROL_KEYWORDS):
            continue

        l_start = offset_to_line(match.start())
        # Encontrar llave de cierre
        open_brace_idx = match.end() - 1
        depth = 1
        i = open_brace_idx + 1
        n = len(content)
        while i < n and depth > 0:
            ch = content[i]
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
            i += 1
        l_end = offset_to_line(i - 1) if depth == 0 else l_start

        sig = f"{ret_type} {func_name}({params})".strip()
        symbols.append({
            "symbol_name": func_name,
            "kind": "function",
            "line_start": l_start,
            "line_end": l_end,
            "signature": sig
        })

    return symbols, includes


TS_IMPORT_RE = re.compile(
    r'''^[ \t]*import\s+(?:(?:(?:\*\s+as\s+[a-zA-Z0-9_$]+)|(?:\{[^}]*\})|(?:[a-zA-Z0-9_$]+))\s+from\s+)?['"]([^'"]+)['"]''',
    re.MULTILINE
)
TS_EXPORT_FUNC_RE = re.compile(
    r'''^[ \t]*export\s+(?:default\s+)?(?:async\s+)?function\s+([a-zA-Z0-9_$]+)\s*\(([^)]*)\)''',
    re.MULTILINE
)
TS_EXPORT_CLASS_INTERFACE_RE = re.compile(
    r'''^[ \t]*export\s+(?:default\s+)?(class|interface|type|enum)\s+([a-zA-Z0-9_$]+)''',
    re.MULTILINE
)
TS_EXPORT_CONST_RE = re.compile(
    r'''^[ \t]*export\s+const\s+([a-zA-Z0-9_$]+)''',
    re.MULTILINE
)


def parse_ts_js_symbols_and_imports(content: str) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Extrae exports e imports de código TypeScript/JavaScript."""
    symbols: List[Dict[str, Any]] = []
    imports: List[str] = []

    for match in TS_IMPORT_RE.finditer(content):
        imp = match.group(1).strip()
        if imp:
            imports.append(imp)

    lines = content.splitlines(keepends=True)
    line_offsets = []
    curr = 0
    for l in lines:
        line_offsets.append(curr)
        curr += len(l)

    def offset_to_line(off: int) -> int:
        import bisect
        idx = bisect.bisect_right(line_offsets, off) - 1
        return max(1, idx + 1)

    for match in TS_EXPORT_FUNC_RE.finditer(content):
        f_name = match.group(1).strip()
        params = match.group(2).strip()
        l_start = offset_to_line(match.start())
        sig = f"function {f_name}({params})"
        symbols.append({
            "symbol_name": f_name,
            "kind": "function",
            "line_start": l_start,
            "line_end": l_start,
            "signature": sig
        })

    for match in TS_EXPORT_CLASS_INTERFACE_RE.finditer(content):
        kind = match.group(1).strip()
        c_name = match.group(2).strip()
        l_start = offset_to_line(match.start())
        sig = f"{kind} {c_name}"
        symbols.append({
            "symbol_name": c_name,
            "kind": kind,
            "line_start": l_start,
            "line_end": l_start,
            "signature": sig
        })

    for match in TS_EXPORT_CONST_RE.finditer(content):
        c_name = match.group(1).strip()
        l_start = offset_to_line(match.start())
        symbols.append({
            "symbol_name": c_name,
            "kind": "const",
            "line_start": l_start,
            "line_end": l_start,
            "signature": f"const {c_name}"
        })

    return symbols, imports


MD_LINK_RE = re.compile(r'\[([^\]]+)\]\(([^)]+)\)')
MD_WIKILINK_RE = re.compile(r'\[\[([^\]|]+)(?:\|[^\]]+)?\]\]')


def parse_markdown_links(content: str) -> List[str]:
    """Extrae enlaces relativos y wikilinks de documentos Markdown."""
    links: List[str] = []

    for match in MD_LINK_RE.finditer(content):
        target = match.group(2).strip()
        if not target.startswith(("http://", "https://", "mailto:", "#")):
            clean_target = target.split("#")[0].split("?")[0].strip()
            if clean_target:
                links.append(clean_target)

    for match in MD_WIKILINK_RE.finditer(content):
        w_target = match.group(1).strip()
        if w_target:
            links.append(w_target)

    return links


# ==============================================================================
# 2. RESOLUCIÓN DE RUTAS Y CONSTRUCCIÓN DE GRAFO INCREMENTAL
# ==============================================================================

def normalize_path(p: str) -> str:
    """Normaliza ruta de archivo para comparaciones consistentes."""
    return os.path.normcase(os.path.normpath(p))


def ensure_symbolic_schema(conn: sqlite3.Connection) -> None:
    """Crea la tabla code_symbols y los índices necesarios en brain.sqlite3."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS code_symbols (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id INTEGER NOT NULL,
            project_path TEXT NOT NULL,
            symbol_name TEXT NOT NULL,
            kind TEXT NOT NULL,
            line_start INTEGER NOT NULL,
            line_end INTEGER NOT NULL,
            signature TEXT,
            FOREIGN KEY(doc_id) REFERENCES documents(id)
        );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_code_symbols_project ON code_symbols(project_path, symbol_name);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_code_symbols_name ON code_symbols(symbol_name COLLATE NOCASE);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_code_symbols_doc ON code_symbols(doc_id);")
    conn.commit()


def get_confirmed_project_trees(inv_db_path: Path = DEFAULT_INV_DB) -> List[Dict[str, Any]]:
    """Obtiene la lista de los 14 árboles Git confirmados desde inventario.sqlite3."""
    if not inv_db_path.exists():
        return []
    conn = sqlite3.connect(inv_db_path)
    cur = conn.cursor()
    trees = []
    try:
        rows = cur.execute("SELECT name, path, kind FROM projects WHERE kind='git'").fetchall()
        for r in rows:
            trees.append({"name": r[0], "path": r[1], "kind": r[2]})
    finally:
        conn.close()
    return trees


def resolve_include_target(
    inc_str: str,
    src_path: str,
    project_doc_map: Dict[str, int],
    name_to_docs: Dict[str, List[Tuple[int, str]]]
) -> Optional[int]:
    """Resuelve un #include de C/C++ al doc_id correspondiente dentro del proyecto."""
    src_dir = os.path.dirname(src_path)
    cand_rel = normalize_path(os.path.join(src_dir, inc_str))
    if cand_rel in project_doc_map:
        return project_doc_map[cand_rel]

    inc_name = os.path.basename(inc_str).lower()
    candidates = name_to_docs.get(inc_name, [])
    if len(candidates) == 1:
        return candidates[0][0]
    elif len(candidates) > 1:
        inc_norm = inc_str.replace("/", "\\").lower()
        for doc_id, c_path in candidates:
            if inc_norm in c_path.lower():
                return doc_id
        return candidates[0][0]

    return None


def resolve_ts_import_target(
    imp_str: str,
    src_path: str,
    project_doc_map: Dict[str, int],
    name_to_docs: Dict[str, List[Tuple[int, str]]]
) -> Optional[int]:
    """Resuelve un import de TS/JS (relativo o de librería interna) al doc_id correspondiente."""
    src_dir = os.path.dirname(src_path)

    if imp_str.startswith("."):
        base_cand = os.path.join(src_dir, imp_str)
        for ext in (".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.js"):
            cand = normalize_path(base_cand + ext)
            if cand in project_doc_map:
                return project_doc_map[cand]
        cand_exact = normalize_path(base_cand)
        if cand_exact in project_doc_map:
            return project_doc_map[cand_exact]

    imp_name = os.path.basename(imp_str).lower()
    candidates = name_to_docs.get(imp_name + ".ts", []) + name_to_docs.get(imp_name + ".js", [])
    if candidates:
        return candidates[0][0]

    return None


def resolve_python_import_target(
    imp_str: str,
    src_path: str,
    project_doc_map: Dict[str, int],
    name_to_docs: Dict[str, List[Tuple[int, str]]]
) -> Optional[int]:
    """Resuelve un import de Python (relativo o absoluto dentro del repo) a su doc_id."""
    src_dir = os.path.dirname(src_path)

    if imp_str.startswith("."):
        dots = len(imp_str) - len(imp_str.lstrip("."))
        sub = imp_str.lstrip(".").replace(".", os.sep)
        curr = src_dir
        for _ in range(dots - 1):
            curr = os.path.dirname(curr)
        base_cand = os.path.join(curr, sub) if sub else curr
        cand_py = normalize_path(base_cand + ".py")
        if cand_py in project_doc_map:
            return project_doc_map[cand_py]
        cand_init = normalize_path(os.path.join(base_cand, "__init__.py"))
        if cand_init in project_doc_map:
            return project_doc_map[cand_init]

    parts = imp_str.split(".")
    mod_name = parts[-1].lower() + ".py"
    if mod_name in name_to_docs:
        return name_to_docs[mod_name][0][0]

    return None


def resolve_markdown_link_target(
    link_str: str,
    src_path: str,
    project_doc_map: Dict[str, int],
    name_to_docs: Dict[str, List[Tuple[int, str]]]
) -> Optional[int]:
    """Resuelve un enlace Markdown o wikilink a su doc_id."""
    src_dir = os.path.dirname(src_path)
    cand_rel = normalize_path(os.path.join(src_dir, link_str))
    if cand_rel in project_doc_map:
        return project_doc_map[cand_rel]

    cand_md = normalize_path(os.path.join(src_dir, link_str + ".md"))
    if cand_md in project_doc_map:
        return project_doc_map[cand_md]

    target_name = os.path.basename(link_str).lower()
    if not target_name.endswith(".md"):
        target_name += ".md"
    candidates = name_to_docs.get(target_name, [])
    if candidates:
        return candidates[0][0]

    return None


def index_symbolic_graph_for_project(
    conn: sqlite3.Connection,
    project_path: str,
    verbose: bool = False
) -> Dict[str, int]:
    """
    Indexa los símbolos y aristas simbólicas (imports, includes, links_to)
    para un árbol o proyecto específico.
    """
    ensure_symbolic_schema(conn)

    cur = conn.cursor()
    rows = cur.execute("""
        SELECT id, path, name, extension, size, raw_gzip
        FROM documents
        WHERE project_path = ?
          AND state = 'EXTRACTED'
          AND size <= ?
          AND instr(path, '.tooling') = 0
          AND instr(path, '.history') = 0
    """, (project_path, MAX_FILE_SIZE_BYTES)).fetchall()

    if not rows:
        return {"documents_processed": 0, "symbols_extracted": 0, "edges_inserted": 0}

    project_doc_map: Dict[str, int] = {}
    name_to_docs: Dict[str, List[Tuple[int, str]]] = {}
    doc_records: List[Dict[str, Any]] = []

    for r in rows:
        doc_id, path, name, ext, size, raw_gz = r
        norm_p = normalize_path(path)
        project_doc_map[norm_p] = doc_id
        name_lower = name.lower()
        if name_lower not in name_to_docs:
            name_to_docs[name_lower] = []
        name_to_docs[name_lower].append((doc_id, path))
        doc_records.append({
            "id": doc_id,
            "path": path,
            "name": name,
            "ext": ext.lower(),
            "raw_gzip": raw_gz
        })

    # Limpiar símbolos anteriores de este proyecto para idempotencia
    conn.execute("DELETE FROM code_symbols WHERE project_path = ?", (project_path,))

    symbols_to_insert = []
    edges_to_insert = []

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()

    for doc in doc_records:
        doc_id = doc["id"]
        path = doc["path"]
        ext = doc["ext"]
        raw_gz = doc["raw_gzip"]

        if not raw_gz:
            continue

        try:
            content = gzip.decompress(raw_gz).decode("utf-8", "replace")
        except Exception:
            continue

        doc_symbols: List[Dict[str, Any]] = []
        outgoing_refs: List[Tuple[str, str]] = []

        if ext in PYTHON_EXTS:
            doc_symbols, imports = parse_python_symbols_and_imports(content)
            for imp in imports:
                target_doc_id = resolve_python_import_target(imp, path, project_doc_map, name_to_docs)
                if target_doc_id and target_doc_id != doc_id:
                    outgoing_refs.append(("imports", f"doc:{target_doc_id}"))

        elif ext in CPP_EXTS:
            doc_symbols, includes = parse_cpp_symbols_and_includes(content)
            for inc in includes:
                target_doc_id = resolve_include_target(inc, path, project_doc_map, name_to_docs)
                if target_doc_id and target_doc_id != doc_id:
                    outgoing_refs.append(("includes", f"doc:{target_doc_id}"))

        elif ext in TS_JS_EXTS:
            doc_symbols, imports = parse_ts_js_symbols_and_imports(content)
            for imp in imports:
                target_doc_id = resolve_ts_import_target(imp, path, project_doc_map, name_to_docs)
                if target_doc_id and target_doc_id != doc_id:
                    outgoing_refs.append(("imports", f"doc:{target_doc_id}"))

        elif ext in MD_EXTS:
            links = parse_markdown_links(content)
            for lk in links:
                target_doc_id = resolve_markdown_link_target(lk, path, project_doc_map, name_to_docs)
                if target_doc_id and target_doc_id != doc_id:
                    outgoing_refs.append(("links_to", f"doc:{target_doc_id}"))

        for sym in doc_symbols:
            symbols_to_insert.append((
                doc_id,
                project_path,
                sym["symbol_name"],
                sym["kind"],
                sym["line_start"],
                sym["line_end"],
                sym["signature"]
            ))

        src_tag = f"doc:{doc_id}"
        for relation, target_tag in outgoing_refs:
            ev = json.dumps({"source_path": path, "project_path": project_path, "relation": relation, "indexed_at": now_iso})
            edges_to_insert.append((
                src_tag,
                target_tag,
                relation,
                ev,
                "static_symbol_parser",
                1.0,
                "FACT"
            ))

    if symbols_to_insert:
        conn.executemany("""
            INSERT INTO code_symbols (doc_id, project_path, symbol_name, kind, line_start, line_end, signature)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, symbols_to_insert)

    if edges_to_insert:
        conn.executemany("""
            INSERT OR REPLACE INTO edges (source, target, relation, evidence, method, score, state)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, edges_to_insert)

    conn.commit()

    if verbose:
        print(f"[{project_path}] {len(doc_records)} docs procesados | {len(symbols_to_insert)} símbolos | {len(edges_to_insert)} aristas")

    return {
        "documents_processed": len(doc_records),
        "symbols_extracted": len(symbols_to_insert),
        "edges_inserted": len(edges_to_insert)
    }


def index_all_confirmed_trees(
    brain_db_path: Path = DEFAULT_BRAIN_DB,
    inv_db_path: Path = DEFAULT_INV_DB,
    verbose: bool = True
) -> Dict[str, Any]:
    """Indexa incrementalmente el grafo simbólico para todos los proyectos confirmados."""
    conn = sqlite3.connect(brain_db_path)
    cur = conn.cursor()

    rows = cur.execute("""
        SELECT DISTINCT project_path
        FROM documents
        WHERE project_path IS NOT NULL
          AND state = 'EXTRACTED'
    """).fetchall()

    project_paths = [r[0] for r in rows if r[0]]

    total_docs = 0
    total_syms = 0
    total_edges = 0

    results = {}
    for p_path in project_paths:
        res = index_symbolic_graph_for_project(conn, p_path, verbose=verbose)
        results[p_path] = res
        total_docs += res["documents_processed"]
        total_syms += res["symbols_extracted"]
        total_edges += res["edges_inserted"]

    conn.close()

    summary = {
        "projects_count": len(project_paths),
        "total_documents_processed": total_docs,
        "total_symbols_extracted": total_syms,
        "total_edges_inserted": total_edges,
        "per_project": results
    }
    return summary


# ==============================================================================
# 3. PERSONALIZED PAGERANK (RepoMap Topological Localizer)
# ==============================================================================

def _expand_query_terms(terms: List[str]) -> List[str]:
    """Expande términos de búsqueda con variaciones morfológicas simples."""
    expanded: Set[str] = set()
    for t in terms:
        clean = t.strip().lower()
        if not clean:
            continue
        expanded.add(clean)
        if clean.endswith("cion"):
            expanded.add(clean[:-4] + "tion")
            expanded.add(clean[:6])
        elif clean.endswith("tion"):
            expanded.add(clean[:-4] + "cion")
            expanded.add(clean[:6])
    return list(expanded)


def compute_repo_map(
    project_path: str,
    query_terms: Optional[List[str]] = None,
    top_k: int = 10,
    brain_db_path: Path = DEFAULT_BRAIN_DB,
    alpha: float = 0.85,
    max_iter: int = 20
) -> Dict[str, Any]:
    """
    Calcula el mapa de repositorio por centralidad estructurada usando Personalized PageRank (PPR).
    Propaga la relevancia desde los términos coincidentes hacia las dependencias e interfaces centrales.
    """
    t0 = time.perf_counter()
    if not brain_db_path.exists():
        return {"status": "error", "error": f"Base de datos {brain_db_path} no existe.", "elapsed_ms": 0}

    conn = sqlite3.connect(brain_db_path)
    cur = conn.cursor()

    ensure_symbolic_schema(conn)

    # 1. Cargar nodos (documentos) del proyecto
    doc_rows = cur.execute("""
        SELECT id, path, name, extension
        FROM documents
        WHERE project_path = ?
          AND state = 'EXTRACTED'
          AND instr(path, '.tooling') = 0
          AND instr(path, '.history') = 0
    """, (project_path,)).fetchall()

    if not doc_rows:
        conn.close()
        return {
            "status": "ok",
            "project_path": project_path,
            "nodes_count": 0,
            "ranked_files": [],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2)
        }

    doc_ids = set()
    doc_meta = {}
    for r in doc_rows:
        d_id = r[0]
        doc_ids.add(d_id)
        doc_meta[d_id] = {"path": r[1], "name": r[2], "ext": r[3]}

    # 2. Cargar aristas dirigidas entre documentos del proyecto
    edges_rows = cur.execute("""
        SELECT source, target, relation
        FROM edges
        WHERE relation IN ('imports', 'includes', 'links_to')
          AND source LIKE 'doc:%'
          AND target LIKE 'doc:%'
    """).fetchall()

    adj: Dict[int, List[int]] = {d_id: [] for d_id in doc_ids}
    in_degree: Dict[int, int] = {d_id: 0 for d_id in doc_ids}

    for s_tag, t_tag, rel in edges_rows:
        try:
            s_id = int(s_tag.split(":")[1])
            t_id = int(t_tag.split(":")[1])
        except (IndexError, ValueError):
            continue

        if s_id in doc_ids and t_id in doc_ids:
            adj[s_id].append(t_id)
            in_degree[t_id] = in_degree.get(t_id, 0) + 1

    # 3. Construir vector de personalización / teleportación (p)
    raw_terms = query_terms or []
    terms = _expand_query_terms(raw_terms)
    teleport_weights: Dict[int, float] = {d_id: 1.0 for d_id in doc_ids}

    sym_rows = cur.execute("""
        SELECT doc_id, symbol_name, kind, signature, line_start, line_end
        FROM code_symbols
        WHERE project_path = ?
    """, (project_path,)).fetchall()

    doc_symbols_map: Dict[int, List[Dict[str, Any]]] = {d_id: [] for d_id in doc_ids}
    for r in sym_rows:
        d_id = r[0]
        if d_id in doc_symbols_map:
            doc_symbols_map[d_id].append({
                "symbol_name": r[1],
                "kind": r[2],
                "signature": r[3],
                "line_start": r[4],
                "line_end": r[5]
            })

    if terms:
        compiled_patterns = []
        for term in terms:
            if len(term) <= 2:
                compiled_patterns.append(re.compile(rf'(?:^|[_\W]){re.escape(term)}(?:$|[_\W])', re.IGNORECASE))
            else:
                compiled_patterns.append(re.compile(rf'(?:^|[_\W]){re.escape(term)}', re.IGNORECASE))

        for d_id in doc_ids:
            meta = doc_meta[d_id]
            f_name = meta["name"]
            syms = doc_symbols_map.get(d_id, [])

            match_score = 0.0
            for pat in compiled_patterns:
                if pat.search(f_name):
                    match_score += 50.0
                for s in syms:
                    if pat.search(s["symbol_name"]):
                        match_score += 40.0
                        break

            if match_score > 0:
                teleport_weights[d_id] += match_score

    sum_teleport = sum(teleport_weights.values())
    if sum_teleport > 0:
        teleport = {k: v / sum_teleport for k, v in teleport_weights.items()}
    else:
        n_nodes = len(doc_ids)
        teleport = {k: 1.0 / n_nodes for k, v in doc_ids}

    # 4. Power Iteration para PageRank
    n = len(doc_ids)
    rank = {d_id: 1.0 / n for d_id in doc_ids}

    for _ in range(max_iter):
        new_rank = {d_id: (1.0 - alpha) * teleport[d_id] for d_id in doc_ids}
        dangling_sum = 0.0
        for d_id in doc_ids:
            neighbors = adj[d_id]
            if neighbors:
                share = (alpha * rank[d_id]) / len(neighbors)
                for dest in neighbors:
                    new_rank[dest] += share
            else:
                dangling_sum += rank[d_id]

        if dangling_sum > 0:
            for d_id in doc_ids:
                new_rank[d_id] += alpha * dangling_sum * teleport[d_id]

        rank = new_rank

    # 5. Ordenar por score y seleccionar top_k
    sorted_docs = sorted(rank.items(), key=lambda kv: kv[1], reverse=True)[:top_k]

    ranked_files = []
    for d_id, score in sorted_docs:
        meta = doc_meta[d_id]
        syms = doc_symbols_map.get(d_id, [])

        if terms:
            relevant_syms = []
            other_syms = []
            for s in syms:
                s_name = s["symbol_name"]
                if any(p.search(s_name) for p in compiled_patterns):
                    relevant_syms.append(s)
                else:
                    other_syms.append(s)
            chosen_syms = relevant_syms + other_syms
        else:
            chosen_syms = syms

        ranked_files.append({
            "doc_id": d_id,
            "path": meta["path"],
            "name": meta["name"],
            "pagerank_score": round(score, 6),
            "in_degree": in_degree.get(d_id, 0),
            "symbols_count": len(syms),
            "key_symbols": chosen_syms[:5]
        })

    conn.close()
    elapsed = round((time.perf_counter() - t0) * 1000, 2)

    return {
        "status": "ok",
        "project_path": project_path,
        "query_terms": raw_terms,
        "total_project_nodes": len(doc_ids),
        "ranked_files": ranked_files,
        "elapsed_ms": elapsed
    }


# ==============================================================================
# 4. CLI OPERACIONAL
# ==============================================================================

def main() -> None:
    import argparse
    parser = argparse.ArgumentParser(description="BRÚJULA — Grafo Simbólico Multi-Lenguaje y RepoMap PageRank")
    parser.add_argument("--index-all", action="store_true", help="Indexar todos los árboles confirmados")
    parser.add_argument("--project", type=str, help="Indexar o consultar un proyecto específico")
    parser.add_argument("--repomap", action="store_true", help="Calcular RepoMap por Personalized PageRank")
    parser.add_argument("--query", nargs="*", help="Términos de personalización para el RepoMap")
    parser.add_argument("--top-k", type=int, default=10, help="Número de resultados para el RepoMap")
    parser.add_argument("--stats", action="store_true", help="Mostrar estadísticas de la tabla code_symbols y edges")

    args = parser.parse_args()

    if args.index_all:
        print("[BRÚJULA] Iniciando indexación simbólica de todos los árboles confirmados...")
        t0 = time.perf_counter()
        res = index_all_confirmed_trees(verbose=True)
        t1 = time.perf_counter()
        print(f"\n[OK] Indexación completada en {t1 - t0:.2f}s:")
        print(f"  - Proyectos: {res['projects_count']}")
        print(f"  - Documentos procesados: {res['total_documents_processed']}")
        print(f"  - Símbolos extraídos: {res['total_symbols_extracted']}")
        print(f"  - Nuevas aristas FACT: {res['total_edges_inserted']}")

    elif args.repomap:
        if not args.project:
            print("Error: --repomap requiere especificar --project <ruta_o_nombre>")
            sys.exit(1)
        res = compute_repo_map(args.project, query_terms=args.query, top_k=args.top_k)
        print(json.dumps(res, indent=2))

    elif args.stats:
        conn = sqlite3.connect(DEFAULT_BRAIN_DB)
        cur = conn.cursor()
        sym_count = cur.execute("SELECT count(*) FROM code_symbols").fetchone()[0] if "code_symbols" in [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")] else 0
        edge_dist = cur.execute("SELECT relation, state, count(*) FROM edges GROUP BY relation, state").fetchall()
        print(f"Tabla code_symbols: {sym_count} filas")
        print("Distribución en edges:")
        for rel, st, cnt in edge_dist:
            print(f"  - {rel} ({st}): {cnt}")
        conn.close()

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
