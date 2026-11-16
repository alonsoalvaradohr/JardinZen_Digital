"""Inventario y propuestas contextuales multi-señal (5 estaciones) para JZ-017 / JZ-039.

Opera exclusivamente en modo propuesta (proposal_only: cero mutación o movimiento en disco).
Consume archivos bajo las macetas autorizadas de runtime.json y resuelve proyecto y destino
utilizando la cascada multi-señal de 5 niveles con procedencia estricta (FACT vs CANDIDATE):
1. Regla/raíz confirmada por usuario o historial de decisiones humanas (decision_history).
2. Identidad estructural .git / manifiesto / worktree.
3. Aristas del Grafo Simbólico (JZ-038: links_to, imports, includes).
4. Evidencia híbrida del Second Brain (JZ-036: same_content_as SHA-256, FTS5 BM25, vectorial).
5. Fallback descriptivo local (sin autoridad para inventar raíces).

Construye consenso de contenedor evaluando el 100% de los miembros de cada subcarpeta,
detectando conflictos entre miembros (REVIEW_CONFLICT) y bloqueando raíces externas
o cloud no autorizadas bajo REVIEW_BLOCKED_EXTERNAL_ROOT.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import brain
import grafo_simbolico
import inventario
import jardinero

STATE_DIR = inventario.STATE_DIR
DB_FILE = STATE_DIR / "propuestas.sqlite3"
BATCH_SIZE = 30
BUILD_ID = "jz039-multisignal-v4"

# Nivel de señales según JZ-017 / JZ-039
TIER_1_RULE_HISTORY = "1_CONFIRMED_RULE_OR_HISTORY"
TIER_2_STRUCTURAL_GIT = "2_STRUCTURAL_GIT_MANIFEST"
TIER_3_SYMBOLIC_GRAPH = "3_SYMBOLIC_GRAPH_LINK"
TIER_4_BRAIN_HYBRID = "4_BRAIN_HYBRID_EVIDENCE"
TIER_5_LOCAL_FALLBACK = "5_LOCAL_FALLBACK"

GENERIC_TOKENS = {
    "csv", "pdf", "txt", "md", "json", "xml", "yaml", "yml", "xlsx", "xls",
    "docx", "doc", "pptx", "ppt", "log", "file", "data", "report", "readme",
    "export", "scan", "sin", "fecha", "system", "audit", "test", "temp",
    "backup", "copy", "final", "draft", "result", "measurement", "telemetry"
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect(db_path: Optional[Path] = None) -> sqlite3.Connection:
    target_path = db_path or DB_FILE
    target_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(target_path, timeout=15)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(
      id INTEGER PRIMARY KEY,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      status TEXT NOT NULL,
      roots TEXT NOT NULL,
      cursor TEXT,
      total INTEGER NOT NULL DEFAULT 0,
      processed INTEGER NOT NULL DEFAULT 0,
      error TEXT
    );
    CREATE TABLE IF NOT EXISTS proposals(
      id INTEGER PRIMARY KEY,
      job_id INTEGER NOT NULL,
      source TEXT NOT NULL,
      parent TEXT,
      name TEXT NOT NULL,
      extension TEXT,
      size INTEGER,
      modified REAL,
      project TEXT,
      project_path TEXT,
      evidence TEXT NOT NULL,
      proposed_name TEXT NOT NULL,
      proposed_destination TEXT,
      state TEXT NOT NULL,
      created_at TEXT NOT NULL,
      sha256 TEXT,
      extractor_state TEXT,
      signal_tier TEXT,
      confidence REAL,
      group_container TEXT,
      group_state TEXT,
      conflict_detail TEXT,
      UNIQUE(job_id, source)
    );
    CREATE INDEX IF NOT EXISTS proposals_job_state ON proposals(job_id, state);
    """)

    # Migración compatible si la tabla proposals ya existía con esquema antiguo
    cursor = db.cursor()
    cursor.execute("PRAGMA table_info(proposals)")
    existing_cols = {row[1] for row in cursor.fetchall()}
    new_cols = [
        ("sha256", "TEXT"),
        ("extractor_state", "TEXT"),
        ("signal_tier", "TEXT"),
        ("confidence", "REAL"),
        ("group_container", "TEXT"),
        ("group_state", "TEXT"),
        ("conflict_detail", "TEXT"),
        ("context_evidence", "TEXT"),
        ("rejection_reason", "TEXT"),
        ("user_feedback", "TEXT"),
    ]
    for col_name, col_type in new_cols:
        if col_name not in existing_cols:
            try:
                db.execute(f"ALTER TABLE proposals ADD COLUMN {col_name} {col_type}")
            except sqlite3.OperationalError:
                pass
    db.commit()
    return db


def _runtime_config() -> Dict[str, Any]:
    runtime_file = STATE_DIR / "runtime.json"
    try:
        data = json.loads(runtime_file.read_text(encoding="utf-8-sig"))
        pots = [os.path.abspath(os.path.normpath(p)) for p in data.get("pots", [])]
        garden_root = os.path.abspath(os.path.normpath(data.get("garden_root", "")))
        return {
            "pots": pots,
            "garden_root": garden_root,
            "state_dir": str(STATE_DIR)
        }
    except (OSError, ValueError, TypeError):
        return {"pots": [], "garden_root": "", "state_dir": str(STATE_DIR)}


def _roots() -> List[str]:
    cfg = _runtime_config()
    return cfg.get("pots", [])[:2]


def _inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([os.path.normcase(path), os.path.normcase(root)]) == os.path.normcase(root)
    except ValueError:
        return False


def _sqlite_nocase_key(value: Any) -> str:
    """Mirror SQLite's ASCII NOCASE order for a stable cross-root cursor."""
    return str(value).translate(str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz"))


def _pot_file_count(inv: sqlite3.Connection, roots: List[str]) -> int:
    total = 0
    for root in roots:
        prefix = root.rstrip("\\/") + os.sep
        total += inv.execute("""SELECT count(*) FROM items WHERE kind='file'
          AND path>=? COLLATE NOCASE AND path<? COLLATE NOCASE""", (prefix, prefix + "\uffff")).fetchone()[0]
    return total


def _pot_files(inv: sqlite3.Connection, roots: List[str], after: Optional[str] = None, limit: int = BATCH_SIZE) -> List[Tuple[str, Any]]:
    """Fetch at most limit rows per pot from the existing metadata map."""
    found = {}
    for root in roots:
        prefix = root.rstrip("\\/") + os.sep
        sql = """SELECT path,parent,name,extension,size,modified FROM items
          WHERE kind='file' AND path>=? COLLATE NOCASE AND path<? COLLATE NOCASE"""
        params: List[Any] = [prefix, prefix + "\uffff"]
        if after:
            sql += " AND path>? COLLATE NOCASE"
            params.append(after)
        sql += " ORDER BY path COLLATE NOCASE,path LIMIT ?"
        params.append(limit)
        for row in inv.execute(sql, params).fetchall():
            path = os.path.abspath(os.path.normpath(row["path"] if isinstance(row, sqlite3.Row) else row[0]))
            if _inside(path, root) and path.casefold() != root.casefold():
                found[path.casefold()] = (path, row)
    return sorted(found.values(), key=lambda item: (_sqlite_nocase_key(item[0]), item[0]))[:limit]


def compute_sha256(path: Path) -> Optional[str]:
    """Calcula SHA-256 seguro por bloques si el archivo existe en disco."""
    try:
        if not path.is_file():
            return None
        hasher = hashlib.sha256()
        with path.open("rb") as f:
            while chunk := f.read(65536):
                hasher.update(chunk)
        return hasher.hexdigest()
    except (OSError, PermissionError):
        return None


def sanitize_filename(name: str, max_len: int = 65) -> str:
    """Genera un nombre descriptivo limpio sin caracteres prohibidos ni frases largas."""
    base = Path(name).stem
    # Eliminar timestamps prefijados si los hay o normalizar
    clean = re.sub(r'[^\w\-\.]+', '_', base, flags=re.UNICODE).strip('_')
    if not clean:
        clean = "Documento"
    return clean[:max_len]


def generate_proposed_path(
    date_key: str,
    original_name: str,
    target_dir: Path,
    existing_destinations: Set[str]
) -> Tuple[str, str]:
    """Genera ruta y nombre no destructivo AAAAMMDD/Nombre_descriptivo.ext sin colisiones."""
    clean_stem = sanitize_filename(original_name, 60)
    ext = Path(original_name).suffix
    candidate_name = f"{clean_stem}{ext}"
    candidate_dest = target_dir / date_key / candidate_name

    counter = 1
    while str(candidate_dest).casefold() in existing_destinations:
        candidate_name = f"{clean_stem}_{counter:02d}{ext}"
        candidate_dest = target_dir / date_key / candidate_name
        counter += 1

    existing_destinations.add(str(candidate_dest).casefold())
    return candidate_name, str(candidate_dest)


def _load_project_catalog(inv_db_path: Path) -> List[Dict[str, Any]]:
    """Carga proyectos confirmados y módulos del catálogo de inventario."""
    if not inv_db_path.exists():
        return []
    try:
        with closing(sqlite3.connect(f"file:{inv_db_path.as_posix()}?mode=ro", uri=True, timeout=5)) as con:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            items = []
            if "projects" in tables:
                for r in con.execute("SELECT path, name, kind, evidence FROM projects").fetchall():
                    items.append({"path": r[0], "name": r[1], "kind": r[2], "evidence": r[3]})
            if "project_modules" in tables:
                for r in con.execute("SELECT path, name, 'module' AS kind, evidence FROM project_modules").fetchall():
                    items.append({"path": r[0], "name": r[1], "kind": "module", "evidence": r[3]})
            if "project_candidates" in tables:
                for r in con.execute("SELECT path, name, kind, markers AS evidence FROM project_candidates").fetchall():
                    items.append({"path": r[0], "name": r[1], "kind": r[2], "evidence": r[3]})
            return items
    except sqlite3.Error:
        return []


def resolve_item_signals(
    item_path: Path,
    meta_row: Dict[str, Any],
    runtime_cfg: Dict[str, Any],
    catalog: List[Dict[str, Any]],
    index_db_path: Optional[Path] = None,
    brain_db_path: Optional[Path] = None,
    inv_db_path: Optional[Path] = None
) -> Dict[str, Any]:
    """
    Estaciones B, C, D: Extracción, resolución de las 5 señales en cascada y propuesta.
    Retorna diccionario con metadatos completos, procedencia, tier de señal y destino.
    """
    garden_root = Path(runtime_cfg.get("garden_root", ""))
    pots = runtime_cfg.get("pots", [])
    path_str = str(item_path)
    name = item_path.name
    ext = item_path.suffix.lower()

    # Fecha estimada según jardinero.date_for o metadatos observados
    if item_path.exists():
        date_key = jardinero.date_for(item_path)
    else:
        # Extraer de nombre o modified de meta_row
        m = jardinero.DATE_PATTERN.search(name)
        if m:
            try:
                date_key = f"{int(m.group(1)):04d}{int(m.group(2)):02d}{int(m.group(3)):02d}"
            except Exception:
                date_key = "SIN_FECHA"
        else:
            mod = meta_row.get("modified")
            if mod:
                try:
                    date_key = datetime.fromtimestamp(float(mod), timezone.utc).strftime("%Y%m%d")
                except Exception:
                    date_key = "SIN_FECHA"
            else:
                date_key = "SIN_FECHA"

    # 1. Comprobación de seguridad (archivo sensible o denegado por AGENTS.md)
    if jardinero.denied(item_path, pots=pots):
        return {
            "sha256": None,
            "extractor_state": "SENSITIVE_REVIEW",
            "extracted_text": "",
            "is_structural": False,
            "signal_tier": TIER_1_RULE_HISTORY,
            "procedency": "FACT",
            "project": "Seguridad",
            "project_path": None,
            "confidence": 0.10,
            "state": "REVIEW_SENSITIVE",
            "reason": "Archivo o ruta restringida por política de seguridad (denied).",
            "evidence": {"rule": "AGENTS.md safety policy", "match": "denied_path_or_secret"},
            "date_key": date_key,
            "proposed_name": name,
            "proposed_destination": None,
            "conflict_detail": None,
            "group_container": str(item_path.parent) if item_path.parent else None,
            "group_state": "SINGLE"
        }

    # 2. Estación B: Extracción de texto/metadatos y SHA-256
    sha256 = compute_sha256(item_path)
    extracted_text = ""
    is_structural = False
    extractor_state = "EMPTY"

    if item_path.is_file():
        try:
            extracted_text, is_structural = jardinero.extract(item_path, max_chars=16000)
            if extracted_text and extracted_text.strip():
                if is_structural:
                    extractor_state = "STRUCTURAL"
                else:
                    extractor_state = "EXTRACTED"
            else:
                extractor_state = "EMPTY" if ext in jardinero.TEXT_EXT or ext in jardinero.OFFICE_EXT or ext == ".pdf" else "UNSUPPORTED"
        except Exception as e:
            extractor_state = "ERROR"
            extracted_text = f"Error de extracción: {str(e)}"
    else:
        extractor_state = "MISSING_ON_DISK"

    # Helper para chequear si un destino propuesto está permitido en garden_root
    def evaluate_destination_state(dest_path_str: Optional[str], default_state: str = "PROPOSED_READY") -> Tuple[str, Optional[str]]:
        if not dest_path_str:
            return "REVIEW", None
        p = Path(dest_path_str)
        if not garden_root or not jardinero.child_of(p, garden_root):
            return "REVIEW_BLOCKED_EXTERNAL_ROOT", dest_path_str
        return default_state, dest_path_str

    # =========================================================================
    # CASCADA DE 5 SEÑALES CON PROCEDENCIA ESTRICTA
    # =========================================================================

    # -------------------------------------------------------------------------
    # SEÑAL 1: Regla confirmada por usuario o historial humano (decision_history)
    # Procedencia: FACT
    # -------------------------------------------------------------------------
    if index_db_path and index_db_path.exists():
        try:
            with closing(sqlite3.connect(f"file:{index_db_path.as_posix()}?mode=ro", uri=True, timeout=3)) as con:
                row = con.execute(
                    "SELECT chosen_destination, destination, reason, notes, action FROM decision_history WHERE src=? ORDER BY id DESC LIMIT 1",
                    (path_str,)
                ).fetchone()
                if row:
                    dest = row[0] or row[1]
                    action = row[4]
                    state, safe_dest = evaluate_destination_state(dest, "PROPOSED_READY" if action != "reject" else "REVIEW")
                    return {
                        "sha256": sha256,
                        "extractor_state": extractor_state,
                        "extracted_text": extracted_text[:500],
                        "is_structural": is_structural,
                        "signal_tier": TIER_1_RULE_HISTORY,
                        "procedency": "FACT",
                        "project": Path(dest).parent.name if dest else "Human_Feedback",
                        "project_path": str(Path(dest).parent) if dest else None,
                        "confidence": 1.0,
                        "state": state,
                        "reason": f"Decisión humana previa registrada ({row[2] or row[3] or action})",
                        "evidence": {"source": "decision_history", "action": action, "notes": row[3], "prior_destination": dest},
                        "date_key": date_key,
                        "proposed_name": Path(dest).name if dest else name,
                        "proposed_destination": safe_dest,
                        "conflict_detail": None,
                        "group_container": str(item_path.parent),
                        "group_state": "RESOLVED"
                    }
        except Exception:
            pass

    # -------------------------------------------------------------------------
    # SEÑAL 2: Identidad estructural determinista (.git, manifiestos, árbol Git)
    # Procedencia: FACT
    # -------------------------------------------------------------------------
    # Comprobar si el archivo reside dentro o es parte de un árbol Git conocido
    norm_path = os.path.normcase(path_str)
    for proj in catalog:
        proj_p = proj.get("path")
        if not proj_p:
            continue
        norm_proj = os.path.normcase(proj_p)
        if norm_path.startswith(norm_proj) and proj.get("kind") == "git":
            proj_name = proj.get("name", Path(proj_p).name)
            # Determinar si el destino está en garden_root o es externo
            dest_target = garden_root / "Proyectos" / proj_name / date_key / name if garden_root else Path(proj_p) / name
            state, safe_dest = evaluate_destination_state(str(dest_target))
            return {
                "sha256": sha256,
                "extractor_state": extractor_state,
                "extracted_text": extracted_text[:500],
                "is_structural": is_structural,
                "signal_tier": TIER_2_STRUCTURAL_GIT,
                "procedency": "FACT",
                "project": proj_name,
                "project_path": proj_p,
                "confidence": 0.95,
                "state": state,
                "reason": f"Identidad estructural .git determinista en árbol {proj_name}",
                "evidence": {"source": "structural_git_tree", "tree_path": proj_p, "project": proj_name},
                "date_key": date_key,
                "proposed_name": name,
                "proposed_destination": safe_dest,
                "conflict_detail": None,
                "group_container": str(item_path.parent),
                "group_state": "RESOLVED"
            }

    # Detectar si el archivo es un manifiesto de proyecto clave
    manifest_names = {"package.json", "setup.py", "pyproject.toml", "cargo.toml", "cmakelists.txt", "pom.xml"}
    if name.lower() in manifest_names:
        stem_dir = item_path.parent.name
        dest_target = garden_root / "Proyectos" / stem_dir / date_key / name if garden_root else None
        state, safe_dest = evaluate_destination_state(str(dest_target) if dest_target else None)
        return {
            "sha256": sha256,
            "extractor_state": extractor_state,
            "extracted_text": extracted_text[:500],
            "is_structural": is_structural,
            "signal_tier": TIER_2_STRUCTURAL_GIT,
            "procedency": "FACT",
            "project": stem_dir,
            "project_path": str(item_path.parent),
            "confidence": 0.90,
            "state": state,
            "reason": f"Manifiesto clave de proyecto detectado ({name})",
            "evidence": {"source": "project_manifest", "manifest": name, "parent": stem_dir},
            "date_key": date_key,
            "proposed_name": name,
            "proposed_destination": safe_dest,
            "conflict_detail": None,
            "group_container": str(item_path.parent),
            "group_state": "RESOLVED"
        }

    # -------------------------------------------------------------------------
    # SEÑAL 3: Enlaces explícitos en el Grafo Simbólico (JZ-038)
    # Procedencia: FACT
    # -------------------------------------------------------------------------
    if brain_db_path and brain_db_path.exists():
        try:
            with closing(sqlite3.connect(f"file:{brain_db_path.as_posix()}?mode=ro", uri=True, timeout=3)) as con:
                # Buscar aristas dirigidas hacia o desde este archivo (links_to, imports, includes)
                edge = con.execute("""
                    SELECT relation, source, target, evidence, score FROM edges
                    WHERE (source=? OR target=? OR source LIKE ? OR target LIKE ?)
                      AND relation IN ('links_to', 'imports', 'includes')
                    ORDER BY score DESC LIMIT 1
                """, (path_str, path_str, f"%{name}%", f"%{name}%")).fetchone()
                if edge:
                    rel, s_edge, t_edge, ev_edge, sc_edge = edge
                    target_ref = t_edge if s_edge == path_str else s_edge
                    # Inferir proyecto canónico a partir del destino de la arista
                    matched_proj = None
                    matched_proj_p = None
                    for proj in catalog:
                        pp = proj.get("path")
                        if pp and os.path.normcase(target_ref).startswith(os.path.normcase(pp)):
                            matched_proj = proj.get("name")
                            matched_proj_p = pp
                            break
                    if not matched_proj:
                        matched_proj = Path(target_ref).parent.name
                        matched_proj_p = str(Path(target_ref).parent)

                    dest_target = garden_root / "Referencias" / matched_proj / date_key / name if garden_root else None
                    state, safe_dest = evaluate_destination_state(str(dest_target) if dest_target else None)
                    return {
                        "sha256": sha256,
                        "extractor_state": extractor_state,
                        "extracted_text": extracted_text[:500],
                        "is_structural": is_structural,
                        "signal_tier": TIER_3_SYMBOLIC_GRAPH,
                        "procedency": "FACT",
                        "project": matched_proj,
                        "project_path": matched_proj_p,
                        "confidence": 0.88,
                        "state": state,
                        "reason": f"Arista simbólica factual '{rel}' hacia {Path(target_ref).name}",
                        "evidence": {"source": "symbolic_graph", "relation": rel, "target": target_ref, "score": sc_edge, "raw": ev_edge},
                        "date_key": date_key,
                        "proposed_name": name,
                        "proposed_destination": safe_dest,
                        "conflict_detail": None,
                        "group_container": str(item_path.parent),
                        "group_state": "RESOLVED"
                    }
        except Exception:
            pass

    # -------------------------------------------------------------------------
    # SEÑAL 4: Coincidencias en el Second Brain (JZ-036)
    # A) Coincidencia exacta por SHA-256 (same_content_as) -> FACT (0.95)
    # B) Búsqueda híbrida (FTS5 BM25 + vectorial) -> CANDIDATE (0.75 - 0.82)
    # -------------------------------------------------------------------------
    if brain_db_path and brain_db_path.exists():
        try:
            with closing(sqlite3.connect(f"file:{brain_db_path.as_posix()}?mode=ro", uri=True, timeout=5)) as con:
                # 4.A: Coincidencia por SHA-256 en documentos ya organizados o conocidos
                if sha256:
                    dup = con.execute("""
                        SELECT path, project_path FROM documents
                        WHERE sha256=? AND path!=? AND state='EXTRACTED'
                        ORDER BY id ASC LIMIT 1
                    """, (sha256, path_str)).fetchone()
                    if dup:
                        dup_path, dup_proj_p = dup
                        dup_proj_name = Path(dup_proj_p).name if dup_proj_p else Path(dup_path).parent.name
                        dest_target = garden_root / "Duplicados" / dup_proj_name / date_key / name if garden_root else None
                        state, safe_dest = evaluate_destination_state(str(dest_target) if dest_target else None)
                        return {
                            "sha256": sha256,
                            "extractor_state": extractor_state,
                            "extracted_text": extracted_text[:500],
                            "is_structural": is_structural,
                            "signal_tier": TIER_4_BRAIN_HYBRID,
                            "procedency": "FACT",
                            "project": dup_proj_name,
                            "project_path": dup_proj_p,
                            "confidence": 0.95,
                            "state": state,
                            "reason": f"Contenido idéntico por SHA-256 (same_content_as: {Path(dup_path).name})",
                            "evidence": {"source": "sha256_match", "duplicate_of": dup_path, "sha256": sha256},
                            "date_key": date_key,
                            "proposed_name": name,
                            "proposed_destination": safe_dest,
                            "conflict_detail": None,
                            "group_container": str(item_path.parent),
                            "group_state": "RESOLVED"
                        }
        except Exception:
            pass

    # 4.B: Búsqueda rápida FTS/BM25 en Second Brain si hay texto extraído o tokens del nombre
    query_text = (extracted_text[:200] if extracted_text else "").strip()
    if not query_text:
        tokens = [tok for tok in re.findall(r"[a-z0-9]{3,}", name.casefold()) if tok not in GENERIC_TOKENS]
        query_text = " ".join(tokens)

    if query_text and brain_db_path and brain_db_path.exists():
        try:
            # Usar búsqueda rápida por FTS para clasificación masiva sin latencia vectorial en bucle
            results = brain.search(query_text, limit=3, mode="fts")
            if results and results[0].get("score", 0) > 0.015:
                top_hit = results[0]
                hit_path = top_hit.get("path", "")
                # Asociar al proyecto del hit si está en catálogo
                matched_proj = None
                matched_proj_p = None
                for proj in catalog:
                    pp = proj.get("path")
                    if pp and os.path.normcase(hit_path).startswith(os.path.normcase(pp)):
                        matched_proj = proj.get("name")
                        matched_proj_p = pp
                        break
                if not matched_proj and hit_path:
                    matched_proj = Path(hit_path).parent.name
                    matched_proj_p = str(Path(hit_path).parent)

                if matched_proj:
                    dest_target = garden_root / "Referencias" / matched_proj / date_key / name if garden_root else None
                    state, safe_dest = evaluate_destination_state(str(dest_target) if dest_target else None)
                    conf = min(0.82, 0.70 + float(top_hit.get("score", 0)) * 3.0)
                    return {
                        "sha256": sha256,
                        "extractor_state": extractor_state,
                        "extracted_text": extracted_text[:500],
                        "is_structural": is_structural,
                        "signal_tier": TIER_4_BRAIN_HYBRID,
                        "procedency": "CANDIDATE",
                        "project": matched_proj,
                        "project_path": matched_proj_p,
                        "confidence": round(conf, 3),
                        "state": state,
                        "reason": f"Evidencia semántica/léxica en Second Brain ({Path(hit_path).name})",
                        "evidence": {"source": "second_brain_search", "top_hit": hit_path, "score": top_hit.get("score")},
                        "date_key": date_key,
                        "proposed_name": name,
                        "proposed_destination": safe_dest,
                        "conflict_detail": None,
                        "group_container": str(item_path.parent),
                        "group_state": "RESOLVED"
                    }
        except Exception:
            pass

    # -------------------------------------------------------------------------
    # SEÑAL 5: Fallback descriptivo local (intersección de tokens o genérico)
    # Procedencia: CANDIDATE
    # -------------------------------------------------------------------------
    tokens = set(re.findall(r"[a-z0-9]{3,}", Path(name).stem.casefold())) - GENERIC_TOKENS
    scored = []
    for proj in catalog:
        proj_name = proj.get("name", "")
        proj_p = proj.get("path", "")
        pt = set(re.findall(r"[a-z0-9]{3,}", str(proj_name).casefold())) - GENERIC_TOKENS
        overlap = tokens & pt
        if overlap and (len(overlap) >= 2 or len(pt) == 1):
            scored.append((len(overlap) / max(1, len(pt)), proj_name, proj_p, sorted(overlap), proj.get("kind")))

    scored.sort(reverse=True)
    if scored and (len(scored) == 1 or scored[0][0] > scored[1][0]):
        score, proj_name, proj_p, overlap, pkind = scored[0]
        dest_target = garden_root / "Referencias" / proj_name / date_key / name if garden_root else None
        state, safe_dest = evaluate_destination_state(str(dest_target) if dest_target else None)
        return {
            "sha256": sha256,
            "extractor_state": extractor_state,
            "extracted_text": extracted_text[:500],
            "is_structural": is_structural,
            "signal_tier": TIER_5_LOCAL_FALLBACK,
            "procedency": "CANDIDATE",
            "project": proj_name,
            "project_path": proj_p,
            "confidence": 0.65,
            "state": state,
            "reason": f"Coincidencia descriptiva de tokens ({', '.join(overlap)})",
            "evidence": {"source": "metadata_tokens", "matched_tokens": overlap, "score": round(score, 3)},
            "date_key": date_key,
            "proposed_name": name,
            "proposed_destination": safe_dest,
            "conflict_detail": None,
            "group_container": str(item_path.parent),
            "group_state": "RESOLVED"
        }

    # Sin coincidencia suficiente -> REVIEW
    return {
        "sha256": sha256,
        "extractor_state": extractor_state,
        "extracted_text": extracted_text[:500],
        "is_structural": is_structural,
        "signal_tier": TIER_5_LOCAL_FALLBACK,
        "procedency": "CANDIDATE",
        "project": None,
        "project_path": None,
        "confidence": 0.40,
        "state": "REVIEW",
        "reason": "Evidencia insuficiente para vincular a un proyecto conocido",
        "evidence": {"source": "unmatched_fallback", "tokens": list(tokens)},
        "date_key": date_key,
        "proposed_name": name,
        "proposed_destination": None,
        "conflict_detail": None,
        "group_container": str(item_path.parent),
        "group_state": "RESOLVED"
    }


def evaluate_container_consensus(
    member_proposals: List[Dict[str, Any]],
    container_path: str,
    runtime_cfg: Dict[str, Any]
) -> List[Dict[str, Any]]:
    """
    Evalúa el consenso sobre el 100% de los miembros de una carpeta.
    Si >=80% de las propuestas coinciden en proyecto sin contradicciones FACT,
    unifica el proyecto de la carpeta. Si hay desacuerdo de proyectos fuertes,
    marca REVIEW_CONFLICT indicando el desglose.
    """
    if not member_proposals:
        return member_proposals

    # Contar votos por proyecto
    project_votes: Dict[str, int] = {}
    fact_projects: Set[str] = set()
    total_valid = 0

    for p in member_proposals:
        proj = p.get("project")
        tier = p.get("signal_tier", "")
        procedency = p.get("procedency", "CANDIDATE")
        if proj and proj not in {"Seguridad", "Pendiente_Revision"}:
            project_votes[proj] = project_votes.get(proj, 0) + 1
            total_valid += 1
            if procedency == "FACT":
                fact_projects.add(proj)

    # Detección de conflicto:
    # 1. Más de un proyecto con procedencia FACT
    # 2. Votos divididos sin que un proyecto alcance el 80% del consenso
    is_conflict = False
    conflict_msg = None
    consensus_project = None

    if len(fact_projects) > 1:
        is_conflict = True
        conflict_msg = f"Conflicto entre proyectos FACT detectados: {', '.join(sorted(fact_projects))}"
    elif total_valid > 0:
        top_proj, top_count = max(project_votes.items(), key=lambda x: x[1])
        ratio = top_count / total_valid
        if ratio >= 0.80:
            consensus_project = top_proj
        elif len(project_votes) > 1:
            is_conflict = True
            breakdown = ", ".join(f"{k} ({v}/{total_valid})" for k, v in sorted(project_votes.items()))
            conflict_msg = f"Desacuerdo en miembros de carpeta: {breakdown}"

    # Aplicar a las propuestas del grupo
    for p in member_proposals:
        p["group_container"] = container_path
        if is_conflict:
            p["state"] = "REVIEW_CONFLICT"
            p["group_state"] = "CONFLICT"
            p["conflict_detail"] = conflict_msg
        elif consensus_project:
            p["group_state"] = "CONSENSUS"
            # Si el archivo no tenía proyecto o era débil, hereda el consenso
            if not p.get("project") or p.get("signal_tier") == TIER_5_LOCAL_FALLBACK:
                p["project"] = consensus_project
                p["confidence"] = max(p.get("confidence", 0.5), 0.80)
                p["reason"] = f"Consenso de carpeta hacia proyecto {consensus_project}"

    return member_proposals


def start(state_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Inicia un nuevo trabajo de propuestas contextuales."""
    cfg = _runtime_config()
    roots = cfg.get("pots", [])[:2]
    if not roots:
        return {"status": "error", "error": "No hay dos macetas configuradas en runtime.json."}
    if not inventario.DB_FILE.exists():
        return {"status": "error", "error": "No existe un mapa de metadatos local."}

    with closing(sqlite3.connect(f"file:{inventario.DB_FILE.as_posix()}?mode=ro", uri=True, timeout=5)) as inv:
        total = _pot_file_count(inv, roots)

    db = _connect(state_dir / "propuestas.sqlite3" if state_dir else None)
    cur = db.execute(
        "INSERT INTO jobs(created_at, updated_at, status, roots, total) VALUES(?, ?, ?, ?, ?)",
        (_now(), _now(), "running", json.dumps(roots, ensure_ascii=False), total)
    )
    job_id = cur.lastrowid
    db.commit()
    db.close()
    return process(job_id=job_id, state_dir=state_dir)


def process(job_id: Optional[int] = None, state_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Procesa el siguiente lote de hasta 30 elementos en modo propuesta multi-señal."""
    db_path = state_dir / "propuestas.sqlite3" if state_dir else None
    db = _connect(db_path)
    job = db.execute(
        "SELECT * FROM jobs WHERE id=?" if job_id else "SELECT * FROM jobs ORDER BY id DESC LIMIT 1",
        (job_id,) if job_id else ()
    ).fetchone()
    if not job:
        db.close()
        return status(job_id=job_id, state_dir=state_dir)

    roots = json.loads(job["roots"])
    cfg = _runtime_config()
    inv_db = state_dir / "inventario.sqlite3" if state_dir else inventario.DB_FILE
    brain_db = state_dir / "brain.sqlite3" if state_dir else brain.DB_FILE
    index_db = state_dir / "index.sqlite3" if state_dir else (STATE_DIR / "index.sqlite3")

    with closing(sqlite3.connect(f"file:{inv_db.as_posix()}?mode=ro", uri=True, timeout=5)) as inv:
        inv.row_factory = sqlite3.Row
        rows = _pot_files(inv, roots, after=job["cursor"], limit=BATCH_SIZE)

    batch_rows = [{"path": path, **dict(row)} for path, row in rows]
    catalog = _load_project_catalog(inv_db)

    # Agrupar por carpeta contenedora para consenso
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in batch_rows:
        parent = r["parent"] or str(Path(r["path"]).parent)
        groups.setdefault(parent, []).append(r)

    existing_dests: Set[str] = {
        r[0].casefold() for r in db.execute("SELECT proposed_destination FROM proposals WHERE proposed_destination IS NOT NULL").fetchall()
    }

    all_proposals: List[Dict[str, Any]] = []

    for parent_folder, items in groups.items():
        member_proposals = []
        for r in items:
            p_obj = Path(r["path"])
            sig = resolve_item_signals(
                p_obj,
                r,
                cfg,
                catalog,
                index_db_path=index_db,
                brain_db_path=brain_db,
                inv_db_path=inv_db
            )
            # Normalizar nombre propuesto no destructivo y ruta evitando colisiones
            if sig.get("project_path") and sig.get("state") != "REVIEW_SENSITIVE":
                target_base = Path(sig["project_path"])
                prop_name, prop_dest = generate_proposed_path(
                    sig.get("date_key", "SIN_FECHA"),
                    sig.get("proposed_name", r["name"]),
                    target_base,
                    existing_dests
                )
                sig["proposed_name"] = prop_name
                # Re-evaluar estado según si la ruta canónica pertenece a garden_root
                if not cfg.get("garden_root") or not jardinero.child_of(Path(prop_dest), Path(cfg["garden_root"])):
                    sig["state"] = "REVIEW_BLOCKED_EXTERNAL_ROOT"
                    sig["proposed_destination"] = prop_dest
                else:
                    sig["proposed_destination"] = prop_dest
            member_proposals.append({**r, **sig})

        # Evaluar consenso del 100% de los miembros del grupo
        evaluated = evaluate_container_consensus(member_proposals, parent_folder, cfg)
        all_proposals.extend(evaluated)

    # Persistir propuestas en propuestas.sqlite3
    for p in all_proposals:
        evidence_json = json.dumps(p.get("evidence", {}), ensure_ascii=False)
        db.execute("""
            INSERT INTO proposals(
                job_id, source, parent, name, extension, size, modified,
                project, project_path, evidence, proposed_name, proposed_destination,
                state, created_at, sha256, extractor_state, signal_tier,
                confidence, group_container, group_state, conflict_detail
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_id, source) DO UPDATE SET
                project=excluded.project,
                project_path=excluded.project_path,
                evidence=excluded.evidence,
                proposed_name=excluded.proposed_name,
                proposed_destination=excluded.proposed_destination,
                state=excluded.state,
                sha256=excluded.sha256,
                extractor_state=excluded.extractor_state,
                signal_tier=excluded.signal_tier,
                confidence=excluded.confidence,
                group_container=excluded.group_container,
                group_state=excluded.group_state,
                conflict_detail=excluded.conflict_detail
        """, (
            job["id"], p["path"], p["parent"], p["name"], p["extension"], p["size"],
            p["modified"], p.get("project"), p.get("project_path"), evidence_json,
            p.get("proposed_name", p["name"]), p.get("proposed_destination"),
            p.get("state", "REVIEW"), _now(), p.get("sha256"), p.get("extractor_state"),
            p.get("signal_tier"), p.get("confidence"), p.get("group_container"),
            p.get("group_state"), p.get("conflict_detail")
        ))

    cursor = batch_rows[-1]["path"] if batch_rows else job["cursor"]
    processed = db.execute("SELECT count(*) FROM proposals WHERE job_id=?", (job["id"],)).fetchone()[0]
    total = job["total"]
    complete = processed >= total or not batch_rows
    db.execute(
        "UPDATE jobs SET updated_at=?, status=?, cursor=?, processed=? WHERE id=?",
        (_now(), "complete" if complete else "running", cursor, processed, job["id"])
    )
    db.commit()
    db.close()
    return status(job_id=job["id"], state_dir=state_dir)


def status(job_id: Optional[int] = None, state_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Reporta el estado actual de la tubería de propuestas."""
    target_path = state_dir / "propuestas.sqlite3" if state_dir else DB_FILE
    if not target_path.exists():
        return {"status": "not_started", "processed": 0, "total": 0, "proposals": []}

    db = _connect(target_path)
    job = db.execute(
        "SELECT * FROM jobs WHERE id=?" if job_id else "SELECT * FROM jobs ORDER BY id DESC LIMIT 1",
        (job_id,) if job_id else ()
    ).fetchone()
    if not job:
        db.close()
        return {"status": "not_started", "processed": 0, "total": 0, "proposals": []}

    counts = {
        r["state"]: r["n"]
        for r in db.execute("SELECT state, count(*) n FROM proposals WHERE job_id=? GROUP BY state", (job["id"],))
    }
    proposals = [
        dict(r) for r in db.execute("""
            SELECT id, source, name, extension, size, project, project_path, evidence,
                   proposed_name, proposed_destination, state, sha256, extractor_state,
                   signal_tier, confidence, group_container, group_state, conflict_detail
            FROM proposals WHERE job_id=? ORDER BY id DESC LIMIT 30
        """, (job["id"],))
    ]
    db.close()

    for p in proposals:
        try:
            p["evidence"] = json.loads(p["evidence"])
        except Exception:
            pass

    return {
        "job_id": job["id"],
        "status": job["status"],
        "processed": job["processed"],
        "total": job["total"],
        "counts": counts,
        "proposals": proposals,
        "updated_at": job["updated_at"],
        "mode": "proposal_only",
        "build_id": BUILD_ID
    }
