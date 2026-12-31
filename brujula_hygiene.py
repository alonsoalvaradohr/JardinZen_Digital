#!/usr/bin/env python3
"""
BRÚJULA — Higiene, clasificación y gobernanza continua del repositorio (JZ-030).

Herramienta determinista y de solo lectura sobre el repositorio que:
1. Clasifica cada archivo rastreado por Git según la ontología canónica del repositorio.
2. Verifica cero archivos en categoría 'sin_clasificar'.
3. Verifica cero duplicados exactos por SHA-256 entre archivos rastreados (salvo lista blanca explícita).
4. Verifica cero enlaces Markdown relativos rotos en todos los archivos .md rastreados.
5. Verifica cero archivos o extensiones prohibidas (.sqlite3, .db, .env, .pem, .key, backups, estado vivo).
6. Escanea secretos y datos sensibles (claves privadas, tokens API, patrones de contraseñas) en archivos y diffs.
7. Compila sintácticamente todos los módulos Python (.py) rastreados.
8. Calcula el delta de cambios y sugiere qué documentos o mapas derivados requieren actualización.

RESTRICCIONES DE SEGURIDAD (AGENTS.md y JZ-030):
- NUNCA invoca un LLM en pre-commit ni en modo verificación.
- NUNCA borra, mueve ni reescribe archivos del repositorio automáticamente.
- El comando opcional `--sync-repo-index` actualiza únicamente las entradas del repositorio
  en `%LOCALAPPDATA%\\JardinZen\\inventario.sqlite3` de forma incremental e idempotente.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

HERE = Path(__file__).resolve().parent

ONTOLOGY_CATEGORIES: Dict[str, str] = {
    "producto/codigo": "Módulos Python ejecutables del producto (jardinero, inventario, brain, visor, daemon, proyectos, propuestas, evaluación)",
    "interfaz": "Interfaz gráfica web local del visor (HTML/CSS/JS)",
    "tooling/mcp": "Servidor MCP e integraciones de protocolo para agentes locales",
    "tooling/higiene": "Validador determinista de higiene, ganchos Git y CI del repositorio (JZ-030)",
    "tooling/skills": "Skills reutilizables para agentes locales (BRÚJULA y búsqueda local)",
    "tooling/lanzadores": "Scripts PowerShell y CMD para arranque, registro y operación en Windows",
    "configuracion": "Configuración base, dependencias y reglas de exclusión Git",
    "gobierno_craia": "Documentos rectores CRAIA en raíz (AGENTS, NORTHSTAR, WORLD_MODEL, BACKLOG, ROADMAP, STATE, TASKS)",
    "gobierno_craia/tickets": "Tickets CRAIA en cola, activos y archivados",
    "auditorias": "Auditorías técnicas de cierre, reportes verificables y manifiestos SHA-256",
    "pruebas": "Baterías de pruebas unitarias, de contrato y de integración",
    "datos/evaluacion": "Conjuntos de datos sintéticos o curados de evaluación (gold sets)",
    "documentacion": "Documentación técnica, manuales y guías operativas",
}

ROOT_CODE_FILES = {
    "harness_contract.py",
    "hh01_cache_a.py",
    "hh01_s3.py",
    "hh01_scoped_retrieval.py",
    "backup_manager.py",
    "brain.py",
    "brujula_controller.py",
    "brujula_factory.py",
    "brujula_gate.py",
    "brujula_gateway.py",
    "brujula_maintenance.py",
    "brujula_router.py",
    "brujula_state.py",
    "brujula_telegram.py",
    "jz_handoff.py",
    "codex_isolated_transport.py",
    "codex_quota.py",
    "ollama_calibration.py",
    "ollama_lifecycle.py",
    "ollama_model_control.py",
    "quota_status.py",
    "scoped_ingest.py",
    "testbench_ingress.py",
    "eval_search_battery.py",
    "grafo_simbolico.py",
    "hardware_gates.py",
    "inventario.py",
    "jardinero.py",
    "jardinero_runner.py",
    "propuestas.py",
    "proyectos.py",
    "resource_manager.py",
    "terreno_graph.py",
    "visor.py",
    "visor_daemon.py",
    "visor_watchdog.py",
    "win_process.py",
}

ROOT_GOVERNANCE_FILES = {
    "AGENTS.md",
    "BACKLOG.md",
    "CLAUDE.md",
    "GEMINI.md",
    "NORTHSTAR.md",
    "ROADMAP.md",
    "STATE.md",
    "TASKS.md",
    "WORLD_MODEL.md",
}

GOVERNANCE_LINE_CAPS: Dict[str, int] = {
    "AGENTS.md": 45,
    "CLAUDE.md": 15,
    "GEMINI.md": 15,
    "STATE.md": 35,
    "BACKLOG.md": 65,
    "TASKS.md": 45,
}

ROOT_DOC_FILES = {
    "MASTER.md",
    "LICENSE",
    "CITATION.cff",
    "CODE_OF_CONDUCT.md",
    "CONTRIBUTING.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "README.md",
}

ROOT_CONFIG_FILES = {
    ".gitmodules",
    "config.example.json",
    "integrations/Brujula-AI-Orchestrator",
    ".github/ISSUE_TEMPLATE/bug_report.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml",
    ".gitignore",
    "config.json",
    "requirements-brain.txt",
}

FORBIDDEN_EXTENSIONS = {
    ".sqlite",
    ".sqlite3",
    ".sqlite3-shm",
    ".sqlite3-wal",
    ".db",
    ".env",
    ".pem",
    ".key",
    ".pfx",
    ".p12",
    ".bak",
    ".orig",
    ".pyc",
    ".pyo",
}

FORBIDDEN_FILENAMES = {
    "runtime.json",
    "STATE.json",
    "RUN.json",
    "STOP",
    "telegram_config.json",
    ".env",
    ".env.local",
    ".env.production",
}

SECRET_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("private_key_header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("openai_or_api_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("github_pat", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("telegram_bot_token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
]

MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def classify_path(rel_path: str) -> str:
    """Clasifica una ruta relativa del repositorio dentro de la ontología canónica."""
    norm = rel_path.replace("\\", "/").strip()
    while norm.startswith("./"):
        norm = norm[2:]

    if norm in ROOT_CODE_FILES:
        return "producto/codigo"
    if norm == "visor.html" or norm.startswith("static/"):
        return "interfaz"
    if norm == "mcp_server.py":
        return "tooling/mcp"
    if norm == "brujula_hygiene.py" or norm.startswith(".githooks/") or norm.startswith(".github/workflows/"):
        return "tooling/higiene"
    if norm.startswith("skills/"):
        return "tooling/skills"
    if "/" not in norm and (norm.endswith(".ps1") or norm.endswith(".cmd")):
        return "tooling/lanzadores"
    if norm in ROOT_CONFIG_FILES:
        return "configuracion"
    if norm in ROOT_GOVERNANCE_FILES:
        return "gobierno_craia"
    if norm.startswith("tickets/"):
        return "gobierno_craia/tickets"
    if norm.startswith("audits/"):
        return "auditorias"
    if norm.startswith("tests/") and norm.endswith(".py"):
        return "pruebas"
    if norm.startswith("tests/") and norm.endswith(".json"):
        return "datos/evaluacion"
    if norm in ROOT_DOC_FILES or norm.startswith("docs/"):
        return "documentacion"

    return "sin_clasificar"


def get_tracked_files(repo_root: Path, staged_only: bool = False) -> List[str]:
    """Obtiene la lista de archivos rastreados (o en staging) relativos a la raíz del repositorio."""
    try:
        if staged_only:
            cmd = ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"]
        else:
            cmd = ["git", "ls-files"]
        res = subprocess.run(
            cmd,
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        files = [line.strip().replace("\\", "/") for line in res.stdout.splitlines() if line.strip()]
        return sorted(set(files))
    except Exception:
        # Fallback determinista para entornos de prueba sin repositorio Git inicializado
        out: List[str] = []
        for p in sorted(repo_root.rglob("*")):
            if p.is_file():
                rel = p.relative_to(repo_root).as_posix()
                if rel.startswith(".git/") or "/__pycache__/" in f"/{rel}/" or rel.startswith("tmp/"):
                    continue
                out.append(rel)
        return out


def check_forbidden_files(files: List[str]) -> List[Dict[str, str]]:
    """Detecta archivos o extensiones prohibidas que no deben versionarse en Git."""
    issues: List[Dict[str, str]] = []
    for rel in files:
        p = Path(rel)
        name = p.name
        suffix = p.suffix.lower()
        if name in FORBIDDEN_FILENAMES or name.startswith(".env."):
            issues.append({
                "path": rel,
                "rule": "forbidden_filename",
                "message": f"Archivo de estado vivo o entorno prohibido en Git: {name}",
            })
        elif suffix in FORBIDDEN_EXTENSIONS or rel.endswith(".sqlite3-wal") or rel.endswith(".sqlite3-shm"):
            issues.append({
                "path": rel,
                "rule": "forbidden_extension",
                "message": f"Extensión prohibida en Git ({suffix}): {rel}",
            })
        elif rel.startswith("backups/") or rel.startswith("logs/") or rel.startswith("tmp/") or rel.startswith("scratch/"):
            issues.append({
                "path": rel,
                "rule": "forbidden_directory",
                "message": f"Directorio transitorio o privado versionado en Git: {rel}",
            })
    return issues


def check_duplicates(repo_root: Path, files: List[str], allowlist: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    """Detecta archivos rastreados con contenido idéntico (SHA-256 exacto)."""
    allow = allowlist or set()
    by_hash: Dict[str, List[str]] = {}
    for rel in files:
        if rel in allow:
            continue
        full = repo_root / rel
        if not full.is_file():
            continue
        digest = hashlib.sha256(full.read_bytes()).hexdigest()
        by_hash.setdefault(digest, []).append(rel)

    duplicates: List[Dict[str, Any]] = []
    for digest, paths in sorted(by_hash.items()):
        if len(paths) > 1:
            duplicates.append({
                "sha256": digest,
                "paths": paths,
                "rule": "exact_duplicate_sha256",
                "message": f"Archivos duplicados por SHA-256 ({digest[:12]}): {', '.join(paths)}",
            })
    return duplicates


def check_markdown_links(repo_root: Path, files: List[str]) -> List[Dict[str, Any]]:
    """Verifica que todos los enlaces relativos en archivos Markdown rastreados existan en el repositorio."""
    broken: List[Dict[str, Any]] = []
    for rel in files:
        if not rel.lower().endswith(".md"):
            continue
        full = repo_root / rel
        if not full.is_file():
            continue
        try:
            text = full.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        # Ignorar enlaces dentro de bloques de código cercados (```)
        lines = text.splitlines()
        in_fence = False
        for line_no, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence:
                continue

            for match in MARKDOWN_LINK_RE.finditer(line):
                target = match.group(2).strip()
                if not target or target.startswith(("#", "http://", "https://", "mailto:", "file://", "conversation://")):
                    continue
                target_path = target.split("#", 1)[0].split("?", 1)[0].strip()
                if not target_path:
                    continue
                # Ignorar comodines o plantillas explícitas entre <>
                if "*" in target_path or "<" in target_path or ">" in target_path:
                    continue

                resolved_rel = (full.parent / target_path).resolve()
                resolved_root = (repo_root / target_path).resolve()
                if not resolved_rel.exists() and not resolved_root.exists():
                    # Permitir resolución histórica hacia tickets/archived/ en auditorías selladas por SHA-256
                    archived_ok = False
                    if rel.startswith("audits/") and "tickets/active/" in target_path:
                        alt_target = target_path.replace("tickets/active/", "tickets/archived/")
                        if (full.parent / alt_target).resolve().exists() or (repo_root / alt_target).resolve().exists():
                            archived_ok = True
                    if not archived_ok:
                        broken.append({
                            "file": rel,
                            "line": line_no,
                            "target": target,
                            "rule": "broken_markdown_link",
                            "message": f"Enlace Markdown roto en {rel}:{line_no} -> '{target}'",
                        })
    return broken


def check_secrets(repo_root: Path, files: List[str]) -> List[Dict[str, Any]]:
    """Escanea patrones de claves privadas y tokens API en los archivos rastreados."""
    findings: List[Dict[str, Any]] = []
    for rel in files:
        full = repo_root / rel
        if not full.is_file():
            continue
        try:
            content = full.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        for line_no, line in enumerate(content.splitlines(), start=1):
            for rule_name, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    # Ignorar definiciones de expresiones regulares del propio validador o pruebas de detección
                    if rel in ("brujula_hygiene.py", "tests/test_jz030_hygiene.py") and "re.compile" in line:
                        continue
                    findings.append({
                        "file": rel,
                        "line": line_no,
                        "rule": f"secret_{rule_name}",
                        "message": f"Posible secreto detectado ({rule_name}) en {rel}:{line_no}",
                    })
    return findings


def check_python_contracts(repo_root: Path, files: List[str]) -> List[Dict[str, Any]]:
    """Verifica con AST determinista que las llamadas cruzadas e imports entre módulos del repositorio
    respeten los contratos públicos (detectando cualquier atributo o función inexistente)."""
    import ast
    import importlib
    errors: List[Dict[str, Any]] = []

    # Descubrir todos los módulos raíz de código de producto/herramientas
    repo_mods = {f.name[:-3] for f in repo_root.glob("*.py")}
    if not repo_mods:
        return errors

    # Asegurar que repo_root esté en sys.path para introspección estática de atributos
    root_str = str(repo_root.resolve())
    added_to_path = False
    if root_str not in sys.path:
        sys.path.insert(0, root_str)
        added_to_path = True

    try:
        loaded_modules: Dict[str, Any] = {}
        for mod_name in repo_mods:
            try:
                loaded_modules[mod_name] = importlib.import_module(mod_name)
            except Exception:
                pass

        for rel in files:
            if not rel.endswith(".py"):
                continue
            full = repo_root / rel
            if not full.is_file():
                continue
            try:
                source_text = full.read_text(encoding="utf-8")
                tree = ast.parse(source_text, filename=str(full))
            except Exception:
                continue

            imports: Dict[str, str] = {}
            from_imports: Dict[str, Tuple[str, str]] = {}

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name in repo_mods:
                            imports[alias.asname or alias.name] = alias.name
                elif isinstance(node, ast.ImportFrom):
                    if node.module in repo_mods:
                        for alias in node.names:
                            from_imports[alias.asname or alias.name] = (node.module, alias.name)

            # Verificar llamadas 'modulo.atributo'
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                    if node.value.id in imports:
                        target_mod = imports[node.value.id]
                        attr = node.attr
                        mod_obj = loaded_modules.get(target_mod)
                        if mod_obj and not hasattr(mod_obj, attr):
                            errors.append({
                                "file": rel,
                                "line": node.lineno,
                                "rule": "broken_inter_module_contract",
                                "message": f"Contrato roto en {rel}:{node.lineno}: '{target_mod}.{attr}' no existe en el módulo destino.",
                            })

            # Verificar 'from modulo import atributo'
            for alias_name, (target_mod, original_attr) in from_imports.items():
                mod_obj = loaded_modules.get(target_mod)
                if mod_obj and not hasattr(mod_obj, original_attr):
                    errors.append({
                        "file": rel,
                        "line": 1,
                        "rule": "broken_inter_module_contract",
                        "message": f"Contrato roto en {rel}: importación 'from {target_mod} import {original_attr}' inexistente.",
                    })
    finally:
        if added_to_path and root_str in sys.path:
            sys.path.remove(root_str)

    return errors


def check_python_syntax(repo_root: Path, files: List[str]) -> List[Dict[str, Any]]:
    """Verifica que todos los archivos .py rastreados compilen en memoria sin errores de sintaxis ni mutar __pycache__."""
    errors: List[Dict[str, Any]] = []
    for rel in files:
        if not rel.endswith(".py"):
            continue
        full = repo_root / rel
        if not full.is_file():
            continue
        try:
            source_bytes = full.read_bytes()
            compile(source_bytes, str(full), "exec")
        except SyntaxError as exc:
            errors.append({
                "file": rel,
                "line": exc.lineno or 0,
                "rule": "python_syntax_error",
                "message": f"Error de sintaxis Python en {rel}:{exc.lineno or 0}: {exc.msg}",
            })
        except Exception as exc:
            errors.append({
                "file": rel,
                "rule": "python_syntax_error",
                "message": f"Error al compilar {rel}: {exc}",
            })
    return errors


STALE_GOVERNANCE_CLAIMS: List[Tuple[str, str, str]] = [
    ("STATE.md", "Fase 4: **PENDIENTE DE EVALUACIÓN**", "STATE.md declara Fase 4 como PENDIENTE DE EVALUACIÓN pese a haberse ejecutado en JZ-024/JZ-026"),
    ("STATE.md", "- F0: PENDIENTE", "STATE.md declara F0 como PENDIENTE pese a estar ejecutada"),
    ("STATE.md", "- F1: PENDIENTE", "STATE.md declara F1 como PENDIENTE pese a estar ejecutada"),
    ("STATE.md", "- F3: PENDIENTE", "STATE.md declara F3 como PENDIENTE pese a estar ejecutada"),
    ("STATE.md", "- F4: PENDIENTE", "STATE.md declara F4 como PENDIENTE pese a estar ejecutada"),
    ("ROADMAP.md", "No ejecutado en tu máquina desde este ZIP", "ROADMAP.md conserva texto obsoleto de entrega inicial en ZIP"),
    ("ROADMAP.md", "El job 1 continúa en segundo plano", "ROADMAP.md afirma que el job 1 sigue en segundo plano pese a estar reconciliado en JZ-022"),
    ("BACKLOG.md", "La ingesta total sigue en segundo plano", "BACKLOG.md afirma que la ingesta total sigue en segundo plano pese a estar completada en JZ-021/JZ-022"),
    ("BACKLOG.md", "El primer chat de ejecución debe atender solo JZ-026", "BACKLOG.md conserva nota obsoleta de planificación previa a JZ-026"),
]


def check_markdown_governance(repo_root: Path, files: List[str]) -> List[Dict[str, Any]]:
    """
    Audita la consistencia semántica y estructural de los archivos Markdown (.md):
    1. Documentos rectores CRAIA en raíz deben tener encabezado principal (`# `) y no estar vacíos.
    2. Ningún documento de gobernanza debe contener afirmaciones obsoletas conocidas (STALE_GOVERNANCE_CLAIMS).
    3. Ningún ticket activo (`tickets/active/*.md`) debe tener bloques `## Cierre` duplicados ni marcadores `OBJETIVO: pendiente` / `PUNTO: pendiente`.
    4. Las skills (`skills/*/SKILL.md`) deben tener frontmatter YAML válido (`name:` y `description:`).
    """
    issues: List[Dict[str, Any]] = []
    for rel in files:
        if not rel.lower().endswith(".md"):
            continue
        full = repo_root / rel
        if not full.is_file():
            continue
        try:
            text = full.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue

        stripped = text.strip()
        if not stripped:
            issues.append({
                "file": rel,
                "rule": "empty_markdown_file",
                "message": f"Archivo Markdown vacío: {rel}",
            })
            continue

        # 1. Documentos rectores en raíz y topes de densidad anti-bloat (BRÚJULA v4.0)
        if rel in ROOT_GOVERNANCE_FILES:
            lines_list = stripped.splitlines()
            has_h1 = any(line.lstrip("\ufeff").startswith("# ") for line in lines_list)
            if not has_h1:
                issues.append({
                    "file": rel,
                    "rule": "missing_h1_governance",
                    "message": f"Documento rector CRAIA sin encabezado principal '# ': {rel}",
                })
            max_lines = GOVERNANCE_LINE_CAPS.get(rel)
            if max_lines is not None and len(lines_list) > max_lines:
                issues.append({
                    "file": rel,
                    "rule": "governance_line_cap_exceeded",
                    "message": f"Documento rector {rel} excede tope de concisión ({len(lines_list)} > {max_lines} líneas).",
                })

        # 2. Afirmaciones obsoletas conocidas en documentos de gobernanza
        for target_file, forbidden_phrase, explanation in STALE_GOVERNANCE_CLAIMS:
            if rel == target_file and forbidden_phrase in text:
                issues.append({
                    "file": rel,
                    "rule": "stale_governance_claim",
                    "message": f"Contradicción u obsolescencia documental en {rel}: {explanation}",
                })

        # 3. Tickets activos: sin secciones '## Cierre' duplicadas ni placeholders 'OBJETIVO: pendiente'
        if rel.startswith("tickets/active/"):
            cierre_headings = [
                idx for idx, line in enumerate(stripped.splitlines(), start=1)
                if line.strip().lower() == "## cierre"
            ]
            if len(cierre_headings) > 1:
                issues.append({
                    "file": rel,
                    "line": cierre_headings[-1],
                    "rule": "duplicate_ticket_cierre",
                    "message": f"Ticket activo con sección '## Cierre' duplicada en {rel} (líneas {cierre_headings})",
                })
            if re.search(r"-\s*OBJETIVO:\s*pendiente\b", text, flags=re.IGNORECASE):
                issues.append({
                    "file": rel,
                    "rule": "stale_ticket_placeholder",
                    "message": f"Ticket activo conserva placeholder sin cerrar 'OBJETIVO: pendiente' en {rel}",
                })

        # 4. Skills de agentes: frontmatter YAML obligatorio
        if rel.startswith("skills/") and rel.endswith("SKILL.md"):
            if not stripped.startswith("---") or "name:" not in stripped[:400] or "description:" not in stripped[:600]:
                issues.append({
                    "file": rel,
                    "rule": "invalid_skill_frontmatter",
                    "message": f"Skill sin frontmatter YAML válido (name/description) en {rel}",
                })

    return issues


def suggest_derived_updates(changed_files: List[str]) -> List[str]:
    """Sugiere qué artefactos o mapas derivados actualizar según el delta de archivos modificados."""
    suggestions: List[str] = []
    changed_set = {f.replace("\\", "/") for f in changed_files}

    code_changed = any(classify_path(f) in ("producto/codigo", "interfaz", "tooling/mcp", "tooling/higiene") for f in changed_set)
    tickets_changed = any(f.startswith("tickets/") for f in changed_set)

    if code_changed:
        suggestions.append("Ejecutar `python brujula_hygiene.py --sync-repo-index` para actualizar los metadatos del repositorio en inventario.sqlite3.")
    if tickets_changed and "BACKLOG.md" not in changed_set:
        suggestions.append("Revisar si `BACKLOG.md`, `STATE.md` o `TASKS.md` requieren reflejar el cambio de estado del ticket.")
    if any(f.startswith("tickets/active/JZ-") for f in changed_set):
        for f in sorted(changed_set):
            m = re.match(r"tickets/active/(JZ-\d+)", f)
            if m:
                tid = m.group(1)
                audit_md = f"audits/{tid}-AUDITORIA.md"
                audit_sha = f"audits/{tid}-SHA256.txt"
                if audit_md not in changed_set or audit_sha not in changed_set:
                    suggestions.append(f"Al cerrar {tid}, asegurar evidencia en `{audit_md}` y `{audit_sha}`.")
    return suggestions


def run_hygiene_audit(repo_root: Path, staged_only: bool = False) -> Dict[str, Any]:
    """Ejecuta todas las comprobaciones deterministas de higiene y retorna el reporte estructurado."""
    all_tracked = get_tracked_files(repo_root, staged_only=False)
    target_files = get_tracked_files(repo_root, staged_only=staged_only) if staged_only else all_tracked

    catalog: List[Dict[str, Any]] = []
    category_counts: Dict[str, int] = {k: 0 for k in ONTOLOGY_CATEGORIES}
    unclassified: List[Dict[str, str]] = []

    for rel in target_files:
        cat = classify_path(rel)
        full = repo_root / rel
        size = full.stat().st_size if full.is_file() else 0
        sha = hashlib.sha256(full.read_bytes()).hexdigest() if full.is_file() else ""
        catalog.append({
            "path": rel,
            "category": cat,
            "size": size,
            "sha256": sha,
        })
        if cat == "sin_clasificar":
            unclassified.append({
                "path": rel,
                "rule": "unclassified_file",
                "message": f"Archivo fuera de la ontología canónica ('sin_clasificar'): {rel}",
            })
        else:
            category_counts[cat] = category_counts.get(cat, 0) + 1

    forbidden = check_forbidden_files(target_files)
    duplicates = check_duplicates(repo_root, all_tracked)
    broken_links = check_markdown_links(repo_root, target_files)
    markdown_governance = check_markdown_governance(repo_root, target_files)
    secrets = check_secrets(repo_root, target_files)
    syntax_errors = check_python_syntax(repo_root, target_files)
    contract_errors = check_python_contracts(repo_root, target_files)
    suggestions = suggest_derived_updates(target_files)

    all_errors = unclassified + forbidden + duplicates + broken_links + markdown_governance + secrets + syntax_errors + contract_errors
    status = "ok" if len(all_errors) == 0 else "error"

    return {
        "status": status,
        "mode": "staged" if staged_only else "full",
        "repo_root": str(repo_root),
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "metrics": {
            "total_files_checked": len(target_files),
            "total_tracked_files": len(all_tracked),
            "unclassified_count": len(unclassified),
            "forbidden_count": len(forbidden),
            "duplicate_groups_count": len(duplicates),
            "broken_links_count": len(broken_links),
            "markdown_governance_count": len(markdown_governance),
            "secrets_count": len(secrets),
            "syntax_errors_count": len(syntax_errors),
            "contract_errors_count": len(contract_errors),
            "total_errors": len(all_errors),
        },
        "category_counts": category_counts,
        "errors": all_errors,
        "suggestions": suggestions,
        "catalog": catalog,
    }


def sync_repo_to_local_inventory(repo_root: Path) -> Dict[str, Any]:
    """
    Actualiza incrementalmente las entradas del repositorio en %LOCALAPPDATA%\\JardinZen\\inventario.sqlite3
    (tablas `items` y `projects`) respetando exactamente el esquema de `inventario.py` y `proyectos.py`
    (`kind='directory'`, `kind='file'`, `projects.kind='git'`, `volume='E:'`, timestamps float Unix)
    sin escanear el resto del disco y sin bloquear brain.sqlite3.
    """
    app_data = Path(os.environ.get("LOCALAPPDATA", "")) / "JardinZen"
    inv_db = app_data / "inventario.sqlite3"
    if not inv_db.exists():
        return {"status": "skipped", "reason": f"No existe {inv_db}"}

    tracked = get_tracked_files(repo_root, staged_only=False)
    now_ts = time.time()
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    repo_str = str(repo_root.resolve())
    drive_root = repo_root.drive.rstrip("\\") + "\\" if repo_root.drive else "E:\\"
    volume_code = drive_root[:2]

    con = sqlite3.connect(str(inv_db), timeout=10.0)
    cur = con.cursor()
    upserted_items = 0
    total_bytes = 0

    try:
        # Asegurar el directorio raíz del repositorio y sus subdirectorios en `items` con kind='directory'
        dirs_seen: Set[Path] = {repo_root.resolve()}
        for rel in tracked:
            full = (repo_root / rel).resolve()
            if not full.exists():
                continue
            parent = full.parent
            while parent != repo_root.resolve() and repo_root.resolve() in parent.parents:
                dirs_seen.add(parent)
                parent = parent.parent

        for dpath in sorted(dirs_seen):
            try:
                st = dpath.stat()
                ctime = float(st.st_ctime)
                mtime = float(st.st_mtime)
            except OSError:
                ctime = mtime = now_ts
            cur.execute(
                """
                INSERT INTO items (path, root, parent, name, kind, extension, size, created, modified, attributes, first_seen, last_seen)
                VALUES (?, ?, ?, ?, 'directory', '', 0, ?, ?, 'directory', ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    kind='directory',
                    modified=excluded.modified,
                    last_seen=excluded.last_seen
                """,
                (str(dpath), drive_root, str(dpath.parent), dpath.name, ctime, mtime, now_ts, now_ts),
            )

        py_modules = 0
        for rel in tracked:
            full = (repo_root / rel).resolve()
            if not full.is_file():
                continue
            st = full.stat()
            size = int(st.st_size)
            total_bytes += size
            ctime = float(st.st_ctime)
            mtime = float(st.st_mtime)
            ext = full.suffix.lower()
            if ext == ".py":
                py_modules += 1

            cur.execute(
                """
                INSERT INTO items (path, root, parent, name, kind, extension, size, created, modified, attributes, first_seen, last_seen)
                VALUES (?, ?, ?, ?, 'file', ?, ?, ?, ?, 'archive', ?, ?)
                ON CONFLICT(path) DO UPDATE SET
                    kind='file',
                    size=excluded.size,
                    modified=excluded.modified,
                    last_seen=excluded.last_seen,
                    extension=excluded.extension
                """,
                (str(full), drive_root, str(full.parent), full.name, ext, size, ctime, mtime, now_ts, now_ts),
            )
            upserted_items += 1

        # Registrar/actualizar el proyecto JardinZen_Digital en la tabla `projects` con kind='git'
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='projects'")
        if cur.fetchone():
            evidence = {
                "markers": [".git", "AGENTS.md", "NORTHSTAR.md", "WORLD_MODEL.md"],
                "updated_by": "JZ-030",
                "updated_at": now_iso,
            }
            cur.execute(
                """
                INSERT INTO projects (path, name, kind, volume, plot_path, evidence, file_count, dir_count, bytes, branch_count, module_count)
                VALUES (?, ?, 'git', ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT(path) DO UPDATE SET
                    kind='git',
                    volume=excluded.volume,
                    evidence=excluded.evidence,
                    file_count=excluded.file_count,
                    dir_count=excluded.dir_count,
                    bytes=excluded.bytes,
                    module_count=excluded.module_count
                """,
                (
                    repo_str,
                    repo_root.name,
                    volume_code,
                    drive_root,
                    json.dumps(evidence, ensure_ascii=False),
                    upserted_items,
                    len(dirs_seen),
                    total_bytes,
                    py_modules,
                ),
            )

        con.commit()
        return {
            "status": "ok",
            "inventory_db": str(inv_db),
            "repo_path": repo_str,
            "upserted_files": upserted_items,
            "upserted_dirs": len(dirs_seen),
            "total_bytes": total_bytes,
            "py_modules": py_modules,
        }
    finally:
        con.close()


def install_git_hook(repo_root: Path) -> Dict[str, Any]:
    """Configura core.hooksPath hacia .githooks de forma local y reversible."""
    hooks_dir = repo_root / ".githooks"
    hook_file = hooks_dir / "pre-commit"
    if not hook_file.exists():
        return {"status": "error", "error": f"No existe {hook_file}"}

    subprocess.run(
        ["git", "config", "--local", "core.hooksPath", ".githooks"],
        cwd=str(repo_root),
        check=True,
    )
    return {
        "status": "ok",
        "hooks_path": ".githooks",
        "hook_file": str(hook_file),
        "bypass_hint": "git commit --no-verify (solo en emergencias documentadas)",
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="BRÚJULA — Validador determinista de higiene y clasificación del repositorio (JZ-030)."
    )
    parser.add_argument("--check", action="store_true", help="Ejecuta la auditoría completa sobre archivos rastreados.")
    parser.add_argument("--staged", action="store_true", help="Ejecuta la auditoría sobre archivos en staging (pre-commit).")
    parser.add_argument("--json", action="store_true", help="Imprime el reporte completo en formato JSON.")
    parser.add_argument("--omit-catalog", action="store_true", help="Omite la lista detallada del catálogo en la salida JSON.")
    parser.add_argument("--install-hook", action="store_true", help="Configura git core.hooksPath hacia .githooks.")
    parser.add_argument("--sync-repo-index", action="store_true", help="Sincroniza incrementalmente el repositorio en inventario.sqlite3.")
    parser.add_argument("--repo-root", type=str, default=str(HERE), help="Ruta raíz del repositorio a auditar.")
    args = parser.parse_args(argv)
    target_root = Path(args.repo_root).resolve()

    if args.install_hook:
        res = install_git_hook(target_root)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("status") == "ok" else 1

    if args.sync_repo_index:
        res = sync_repo_to_local_inventory(target_root)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("status") in ("ok", "skipped") else 1

    report = run_hygiene_audit(target_root, staged_only=args.staged)
    if args.omit_catalog:
        report.pop("catalog", None)

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        m = report["metrics"]
        print(
            f"[BRÚJULA Higiene JZ-030] modo={report['mode']} estado={report['status'].upper()} | "
            f"archivos={m['total_files_checked']} | sin_clasificar={m['unclassified_count']} | "
            f"duplicados={m['duplicate_groups_count']} | links_rotos={m['broken_links_count']} | "
            f"md_gobierno={m['markdown_governance_count']} | "
            f"prohibidos={m['forbidden_count']} | secretos={m['secrets_count']} | "
            f"errores_sintaxis={m['syntax_errors_count']} | "
            f"contratos_rotos={m.get('contract_errors_count', 0)}"
        )
        if report["errors"]:
            print("\nErrores detectados (ningún archivo fue modificado ni borrado automáticamente):")
            for err in report["errors"]:
                print(f"  - [{err['rule']}] {err['message']}")
        if report["suggestions"]:
            print("\nSugerencias de sincronización derivada:")
            for sug in report["suggestions"]:
                print(f"  * {sug}")

    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
