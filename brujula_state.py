#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
BRÚJULA v4.0 — Máquina de Estados Determinista, Caché L1 de Handoff y Bus Multimodal (factory_state.sqlite3).

Autoría y propiedad: Alonso Alvarado Hernández (Harness personal BRÚJULA).
Base de datos ligera separada de brain.sqlite3 (< 10 MB, WAL, cache_size <= 4 MB, mmap_size=0)
para garantizar latencia < 2 ms en compuertas síncronas PreToolUse y cero impacto en RAM.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import jz_handoff as wiki

DEFAULT_STATE_DIR = Path(os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))) / "JardinZen"
DEFAULT_FACTORY_DB = DEFAULT_STATE_DIR / "factory_state.sqlite3"

VALID_MODES = {"READ_ONLY_QUERY", "FACTORY_MUTATION_RUN"}
VALID_CHANGE_KINDS = {
    "BEHAVIORAL_CODE",
    "REFACTOR_CODE",
    "DOCS_OR_GOVERNANCE",
    "CONFIG_OR_FIRMWARE_GATE",
}

STATES = (
    "S0_INTAKE_COMMITS",
    "S1_PROBLEM_SPEC",
    "S2_LOCAL_EVIDENCE",
    "S3_EXTERNAL_RESEARCH",
    "S4_ROADMAP_PROPOSAL",
    "S5_ADVERSARIAL_AUDIT",
    "S6_FRUGAL_EXECUTION",
    "S7_VERIFY_AND_HITL",
    "S8_COMMIT_AND_CLOSE",
    "S_COMPLETED",
    "S_HALTED_HITL",
)

ALLOWED_TRANSITIONS: Dict[str, set[str]] = {
    "S0_INTAKE_COMMITS": {"S1_PROBLEM_SPEC", "S_HALTED_HITL"},
    "S1_PROBLEM_SPEC": {"S2_LOCAL_EVIDENCE", "S_HALTED_HITL"},
    "S2_LOCAL_EVIDENCE": {"S3_EXTERNAL_RESEARCH", "S4_ROADMAP_PROPOSAL", "S_HALTED_HITL"},
    "S3_EXTERNAL_RESEARCH": {"S4_ROADMAP_PROPOSAL", "S_HALTED_HITL"},
    "S4_ROADMAP_PROPOSAL": {"S5_ADVERSARIAL_AUDIT", "S_HALTED_HITL"},
    "S5_ADVERSARIAL_AUDIT": {"S4_ROADMAP_PROPOSAL", "S6_FRUGAL_EXECUTION", "S_HALTED_HITL"},
    "S6_FRUGAL_EXECUTION": {"S6_FRUGAL_EXECUTION", "S7_VERIFY_AND_HITL", "S_HALTED_HITL"},
    "S7_VERIFY_AND_HITL": {"S8_COMMIT_AND_CLOSE", "S4_ROADMAP_PROPOSAL", "S_HALTED_HITL"},
    "S8_COMMIT_AND_CLOSE": {"S_COMPLETED", "S_HALTED_HITL"},
    "S_HALTED_HITL": {"S4_ROADMAP_PROPOSAL", "S6_FRUGAL_EXECUTION", "S7_VERIFY_AND_HITL"},
    "S_COMPLETED": set(),
}

MAX_AUDIT_ITERATIONS = 3
MAX_EXEC_ESCALATIONS = 1
CLOSURE_REQUIREMENTS = ("codigo", "pruebas", "commit", "documentacion", "cierre")


def verify_closure_readiness(checklist: Dict[str, Any]) -> Dict[str, Any]:
    """A task ONLY closes when code + tests + commit + docs + closure are all verified."""
    data = checklist if isinstance(checklist, dict) else {}
    missing = [req for req in CLOSURE_REQUIREMENTS if data.get(req) is not True]
    return {
        "ready": len(missing) == 0,
        "missing": missing,
        "requirements": list(CLOSURE_REQUIREMENTS),
    }


class StateTransitionError(RuntimeError):
    """Violación de invariante en la máquina de estados determinista BRÚJULA."""


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def get_factory_db_path(custom_path: Optional[Path] = None) -> Path:
    if custom_path is not None:
        return Path(custom_path)
    env_override = os.environ.get("BRUJULA_FACTORY_DB", "").strip()
    if env_override:
        return Path(env_override)
    return DEFAULT_FACTORY_DB


def _wiki_root(db_path):
    db = get_factory_db_path(db_path)
    return Path(__file__).parent if db == DEFAULT_FACTORY_DB else db.parent


def read_compiled_handoff(run_id, db_path=None):
    con = connect_factory_db(db_path, readonly=True)
    try:
        return wiki.read(con, _wiki_root(db_path), run_id)
    finally:
        con.close()



def connect_factory_db(db_path: Optional[Path] = None, readonly: bool = False) -> sqlite3.Connection:
    target = get_factory_db_path(db_path)
    if readonly:
        if not target.exists():
            raise FileNotFoundError(f"No existe factory_state.sqlite3 en {target}")
        con = sqlite3.connect(f"file:{target.resolve().as_posix()}?mode=ro", uri=True, timeout=5.0)
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA busy_timeout=5000")
            con.execute("PRAGMA query_only=ON")
            con.execute("PRAGMA cache_size=-4000")
            con.execute("PRAGMA mmap_size=0")
            return con
        except BaseException:
            con.close()
            raise

    target.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(target), timeout=10.0)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
        con.execute("PRAGMA busy_timeout=5000")
        con.execute("PRAGMA cache_size=-4000")
        con.execute("PRAGMA mmap_size=0")
        _init_schema(con)
        return con
    except BaseException:
        con.close()
        raise


def _init_schema(con: sqlite3.Connection) -> None:
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS factory_runs (
            run_id TEXT PRIMARY KEY,
            ticket TEXT NOT NULL,
            repo_root TEXT NOT NULL,
            mode TEXT NOT NULL,
            change_kind TEXT NOT NULL DEFAULT 'BEHAVIORAL_CODE',
            state TEXT NOT NULL,
            audit_iter INTEGER NOT NULL DEFAULT 0,
            exec_escalations INTEGER NOT NULL DEFAULT 0,
            proposer_provider TEXT,
            auditor_provider TEXT,
            degraded_single_family INTEGER NOT NULL DEFAULT 0,
            allowed_paths_json TEXT NOT NULL DEFAULT '[]',
            target_files_json TEXT NOT NULL DEFAULT '[]',
            roadmap_sha256 TEXT,
            hitl_approved INTEGER NOT NULL DEFAULT 0,
            hitl_approver TEXT,
            hitl_approved_at TEXT,
            hitl_note TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_factory_runs_ticket ON factory_runs(ticket, updated_at DESC);

        CREATE TABLE IF NOT EXISTS factory_transitions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            from_state TEXT,
            to_state TEXT NOT NULL,
            actor TEXT NOT NULL,
            provider TEXT,
            model TEXT,
            packet_sha256 TEXT,
            notes TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_factory_transitions_run ON factory_transitions(run_id, id ASC);

        CREATE TABLE IF NOT EXISTS factory_scope_revisions (
            revision_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            actor TEXT NOT NULL,
            previous_paths_json TEXT NOT NULL,
            revised_paths_json TEXT NOT NULL,
            packet_sha256 TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_factory_scope_revisions_run ON factory_scope_revisions(run_id, created_at ASC);

        CREATE TABLE IF NOT EXISTS factory_audit_provider_failures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            provider_family TEXT NOT NULL,
            model_id TEXT NOT NULL,
            failure_kind TEXT NOT NULL,
            detail TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_audit_provider_failures_run ON factory_audit_provider_failures(run_id, id ASC);

        CREATE TABLE IF NOT EXISTS governed_stage_dispatch (
            run_id TEXT NOT NULL, stage TEXT NOT NULL, iteration INTEGER NOT NULL,
            input_sha256 TEXT NOT NULL, run_updated_at TEXT NOT NULL, model_id TEXT NOT NULL,
            status TEXT NOT NULL, changed_at TEXT NOT NULL,
            provider_family TEXT, response_sha256 TEXT, packet_sha256 TEXT,
            PRIMARY KEY(run_id,stage,iteration)
        );

        CREATE TABLE IF NOT EXISTS governed_quota_calibrations (
            calibration_id TEXT PRIMARY KEY, authorization_sha256 TEXT NOT NULL, scope_sha256 TEXT NOT NULL,
            status TEXT NOT NULL, next_check_epoch REAL, decision_json TEXT NOT NULL, evidence_sha256 TEXT,
            changed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS governed_stage_quota_wait (
            run_id TEXT NOT NULL, stage TEXT NOT NULL, iteration INTEGER NOT NULL,
            input_sha256 TEXT NOT NULL, run_updated_at TEXT NOT NULL, policy_sha256 TEXT NOT NULL,
            status TEXT NOT NULL, next_check_epoch REAL, details_json TEXT NOT NULL, changed_at TEXT NOT NULL,
            PRIMARY KEY(run_id,stage,iteration)
        );

        CREATE TABLE IF NOT EXISTS factory_proposal_provider_failures (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            input_sha256 TEXT NOT NULL,
            provider_family TEXT NOT NULL,
            model_id TEXT NOT NULL,
            failure_kind TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(run_id, input_sha256, model_id)
        );

        CREATE TABLE IF NOT EXISTS factory_packets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id TEXT NOT NULL,
            state TEXT NOT NULL,
            input_sha256 TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            payload_sha256 TEXT NOT NULL,
            byte_size INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(run_id, state, input_sha256)
        );
        CREATE INDEX IF NOT EXISTS idx_factory_packets_lookup ON factory_packets(run_id, state, id DESC);

        CREATE TABLE IF NOT EXISTS slice_cache (
            cache_key TEXT PRIMARY KEY,
            path TEXT NOT NULL,
            symbol TEXT,
            start_line INTEGER NOT NULL,
            end_line INTEGER NOT NULL,
            file_size INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL,
            blob_sha256 TEXT NOT NULL,
            slice_text TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS active_leases (
            lease_id TEXT PRIMARY KEY,
            token_sha256 TEXT NOT NULL UNIQUE,
            run_id TEXT NOT NULL,
            stage TEXT NOT NULL,
            conversation_id TEXT,
            allowed_files_json TEXT NOT NULL DEFAULT '[]',
            expires_at REAL NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_active_leases_conv ON active_leases(conversation_id, revoked);

        CREATE TABLE IF NOT EXISTS multimodal_bus (
            msg_id TEXT PRIMARY KEY,
            channel TEXT NOT NULL,
            direction TEXT NOT NULL,
            modality TEXT NOT NULL,
            run_id TEXT,
            ticket TEXT,
            media_local_path TEXT,
            transcript_or_text TEXT,
            status TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_multimodal_bus_status ON multimodal_bus(status, created_at ASC);

        CREATE TABLE IF NOT EXISTS persistent_scope_grants (
            grant_id TEXT PRIMARY KEY,
            ticket TEXT NOT NULL,
            repo_root TEXT NOT NULL,
            allowed_paths_json TEXT NOT NULL DEFAULT '[]',
            allow_shell_tests INTEGER NOT NULL DEFAULT 1,
            granted_by TEXT NOT NULL,
            expires_at REAL NOT NULL,
            revoked INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_scope_grants_repo ON persistent_scope_grants(repo_root, revoked);

        CREATE TABLE IF NOT EXISTS provider_cooldowns (
            quota_pool TEXT PRIMARY KEY,
            cooldown_until REAL NOT NULL,
            error_ref TEXT,
            recorded_at TEXT NOT NULL
        );
        """
    )


def record_audit_provider_failure(
    run_id: str, provider_family: str, model_id: str, failure_kind: str, detail: str = "",
    db_path: Optional[Path] = None,
) -> None:
    """Record a real auditor transport failure without changing S5 state or verdict count."""
    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute(
                "INSERT INTO factory_audit_provider_failures (run_id, provider_family, model_id, failure_kind, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, provider_family, model_id, failure_kind, detail[:500], _utc_now()),
            )
    finally:
        con.close()


def get_audit_provider_failures(run_id: str, db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    con = connect_factory_db(db_path)
    try:
        return [dict(row) for row in con.execute(
            "SELECT provider_family, model_id, failure_kind, detail, created_at FROM factory_audit_provider_failures WHERE run_id=? ORDER BY id",
            (run_id,),
        ).fetchall()]
    finally:
        con.close()


def _dispatch_columns(con):
    cols={row[1] for row in con.execute("PRAGMA table_info(governed_stage_dispatch)")}
    for col in ("provider_family","response_sha256","packet_sha256","transport_receipt_json","transport_receipt_sha256"):
        if col not in cols:con.execute(f"ALTER TABLE governed_stage_dispatch ADD COLUMN {col} TEXT")


def _calibration_identity(calibration_id: str,authorization_sha256: str,scope_sha256: str) -> None:
    if not all(isinstance(x,str) and re.fullmatch(r"[0-9a-f]{64}",x) for x in (calibration_id,authorization_sha256,scope_sha256)):
        raise StateTransitionError("invalid calibration identity")


def _calibration_json(decision: Dict[str,Any]) -> str:
    raw=json.dumps(decision,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    if len(raw.encode("utf-8"))>16384 or scrub_credentials(raw)!=raw:raise StateTransitionError("calibration packet rejected")
    return raw


def save_calibration_wait(calibration_id: str,authorization_sha256: str,scope_sha256: str,
                          decision: Dict[str,Any],db_path: Optional[Path]=None) -> Dict[str,Any]:
    _calibration_identity(calibration_id,authorization_sha256,scope_sha256)
    status=decision.get("status")
    if status not in {"WAIT_QUOTA","WAIT_RESOURCE","NIGHTLY_CUTOFF"} or decision.get("formal_dispatch") is not False:
        raise StateTransitionError("invalid calibration wait disposition")
    raw=_calibration_json(decision);due=None
    if decision.get("next_check_utc") is not None:
        stamp=datetime.datetime.fromisoformat(decision["next_check_utc"])
        if stamp.utcoffset()!=datetime.timedelta(0) or stamp.timestamp()<=datetime.datetime.now(datetime.timezone.utc).timestamp():
            raise StateTransitionError("invalid calibration wait deadline")
        due=stamp.timestamp()
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT authorization_sha256,scope_sha256,status FROM governed_quota_calibrations WHERE calibration_id=?",(calibration_id,)).fetchone()
        if row and (tuple(row)[:2]!=(authorization_sha256,scope_sha256) or row["status"] not in {"WAIT_QUOTA","WAIT_RESOURCE","NIGHTLY_CUTOFF","BLOCKED_PRE_DISPATCH"}):
            raise StateTransitionError("calibration cannot overwrite claimed/dispatched result")
        if status == "WAIT_QUOTA":
            wiki.seal(con, _wiki_root(db_path), calibration_id, status, decision, "calibration")
        con.execute("""INSERT INTO governed_quota_calibrations(calibration_id,authorization_sha256,scope_sha256,status,next_check_epoch,decision_json,changed_at)
                       VALUES(?,?,?,?,?,?,?) ON CONFLICT(calibration_id) DO UPDATE SET status=excluded.status,next_check_epoch=excluded.next_check_epoch,decision_json=excluded.decision_json,changed_at=excluded.changed_at""",
                    (calibration_id,authorization_sha256,scope_sha256,status,due,raw,_utc_now()))
        con.commit()
        return {"calibration_id":calibration_id,"authorization_sha256":authorization_sha256,"scope_sha256":scope_sha256,**decision}
    finally:con.close()


def claim_quota_calibration(calibration_id: str,authorization_sha256: str,scope_sha256: str,
                            decision: Dict[str,Any],db_path: Optional[Path]=None) -> bool:
    _calibration_identity(calibration_id,authorization_sha256,scope_sha256)
    if decision.get("status")!="ELIGIBLE_CALIBRATION" or decision.get("formal_dispatch") is not False or decision.get("authorization_sha256")!=authorization_sha256:return False
    if not isinstance(decision.get("scope"),dict) or _sha256_text(json.dumps(decision["scope"],ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False))!=scope_sha256:return False
    now=datetime.datetime.now(datetime.timezone.utc).timestamp()
    try:checked=datetime.datetime.fromisoformat(decision["checked_at_utc"]).timestamp()
    except (TypeError,ValueError,KeyError,OverflowError):return False
    if not 0<=now-checked<=10 or type(decision.get("deadline_epoch")) not in (float,int) or not math.isfinite(decision["deadline_epoch"]) or decision["deadline_epoch"]<=now:return False
    if (DEFAULT_STATE_DIR/"STOP").exists():return False
    raw=_calibration_json(decision);con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT * FROM governed_quota_calibrations WHERE calibration_id=?",(calibration_id,)).fetchone()
        if row and ((row["authorization_sha256"],row["scope_sha256"])!=(authorization_sha256,scope_sha256)
            or row["status"] not in {"WAIT_QUOTA","WAIT_RESOURCE","BLOCKED_PRE_DISPATCH"} or (row["next_check_epoch"] is not None and row["next_check_epoch"]>now)):
            con.rollback();return False
        if row and row["status"] == "WAIT_QUOTA":
            wiki.read(con, _wiki_root(db_path), calibration_id)
        con.execute("""INSERT INTO governed_quota_calibrations(calibration_id,authorization_sha256,scope_sha256,status,next_check_epoch,decision_json,changed_at)
                       VALUES(?,?,?,'CLAIMED',NULL,?,?) ON CONFLICT(calibration_id) DO UPDATE SET status='CLAIMED',next_check_epoch=NULL,decision_json=excluded.decision_json,changed_at=excluded.changed_at""",
                    (calibration_id,authorization_sha256,scope_sha256,raw,_utc_now()))
        con.commit();return True
    finally:con.close()


def mark_quota_calibration_dispatched(calibration_id: str,authorization_sha256: str,scope_sha256: str,
                                      db_path: Optional[Path]=None) -> bool:
    _calibration_identity(calibration_id,authorization_sha256,scope_sha256)
    if (DEFAULT_STATE_DIR/"STOP").exists():return False
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT decision_json FROM governed_quota_calibrations WHERE calibration_id=? AND authorization_sha256=? AND scope_sha256=? AND status='CLAIMED'",(calibration_id,authorization_sha256,scope_sha256)).fetchone()
        if not row:con.rollback();return False
        decision=json.loads(row["decision_json"]);now=datetime.datetime.now(datetime.timezone.utc).timestamp()
        try:checked=datetime.datetime.fromisoformat(decision["checked_at_utc"]).timestamp()
        except (TypeError,ValueError,KeyError):con.rollback();return False
        if decision.get("deadline_epoch",0)<=now or not 0<=now-checked<=10:con.rollback();return False
        if decision.get("dispatch_deadline_utc") is not None:
            try:cutoff=datetime.datetime.fromisoformat(decision["dispatch_deadline_utc"].replace("Z","+00:00")).timestamp()
            except (ValueError,TypeError):con.rollback();return False
            if now>=cutoff:con.rollback();return False
        cur=con.execute("UPDATE governed_quota_calibrations SET status='DISPATCHED',changed_at=? WHERE calibration_id=? AND status='CLAIMED'",(_utc_now(),calibration_id))
        con.commit();return cur.rowcount==1
    finally:con.close()


def finish_quota_calibration(calibration_id: str,authorization_sha256: str,scope_sha256: str,status: str,
                              evidence_sha256: Optional[str]=None,db_path: Optional[Path]=None) -> bool:
    _calibration_identity(calibration_id,authorization_sha256,scope_sha256)
    if status not in {"RESULT_RECEIVED","UNCERTAIN","BLOCKED_PRE_DISPATCH"}:return False
    if status=="RESULT_RECEIVED" and (not isinstance(evidence_sha256,str) or not re.fullmatch(r"[0-9a-f]{64}",evidence_sha256)):return False
    prior="CLAIMED" if status=="BLOCKED_PRE_DISPATCH" else "DISPATCHED"
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        cur=con.execute("UPDATE governed_quota_calibrations SET status=?,evidence_sha256=?,changed_at=? WHERE calibration_id=? AND authorization_sha256=? AND scope_sha256=? AND status=?",
                    (status,evidence_sha256,_utc_now(),calibration_id,authorization_sha256,scope_sha256,prior))
        con.commit();return cur.rowcount==1
    finally:con.close()


def save_stage_quota_wait(run_id: str, stage: str, fingerprint: str, version: str, iteration: int,
                          policy_sha256: str, next_check_epoch: Optional[float], details: Dict[str,Any],
                          db_path: Optional[Path]=None) -> Dict[str,Any]:
    """Persist only pre-dispatch waits; never overwrite uncertain/received dispatch receipts."""
    if stage not in {"S4_ROADMAP_PROPOSAL","S5_ADVERSARIAL_AUDIT"} or not all(re.fullmatch(r"[0-9a-f]{64}",x or "") for x in (fingerprint,policy_sha256)):
        raise StateTransitionError("invalid quota checkpoint identity")
    now=datetime.datetime.now(datetime.timezone.utc).timestamp()
    if next_check_epoch is not None and (type(next_check_epoch) not in (int,float) or not math.isfinite(next_check_epoch) or next_check_epoch<=now):
        raise StateTransitionError("quota checkpoint requires a future verified reset")
    expected_iso=datetime.datetime.fromtimestamp(next_check_epoch,datetime.timezone.utc).isoformat() if next_check_epoch is not None else None
    if not isinstance(details,dict) or details.get("status")!="WAIT_QUOTA" or details.get("next_check_utc")!=expected_iso:
        raise StateTransitionError("invalid quota disposition")
    raw=json.dumps(details,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
    if len(raw.encode("utf-8"))>16384 or scrub_credentials(raw)!=raw:raise StateTransitionError("quota checkpoint payload rejected")
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        run=con.execute("SELECT state,updated_at,audit_iter FROM factory_runs WHERE run_id=?",(run_id,)).fetchone()
        if not run or (run["state"],run["updated_at"],int(run["audit_iter"]))!=(stage,version,iteration):raise StateTransitionError("stale quota checkpoint")
        receipt=con.execute("SELECT status FROM governed_stage_dispatch WHERE run_id=? AND stage=? AND iteration=?",(run_id,stage,iteration)).fetchone()
        if receipt and receipt["status"]!="BLOCKED_PRE_DISPATCH":raise StateTransitionError("quota wait cannot replace dispatched/uncertain receipt")
        old=con.execute("SELECT input_sha256,run_updated_at,policy_sha256 FROM governed_stage_quota_wait WHERE run_id=? AND stage=? AND iteration=?",(run_id,stage,iteration)).fetchone()
        if old and tuple(old)!=(fingerprint,version,policy_sha256):raise StateTransitionError("quota checkpoint identity changed")
        wiki.seal(con, _wiki_root(db_path), run_id, "WAIT_QUOTA", details, stage)
        con.execute("""INSERT INTO governed_stage_quota_wait(run_id,stage,iteration,input_sha256,run_updated_at,policy_sha256,status,next_check_epoch,details_json,changed_at)
                       VALUES(?,?,?,?,?,?,'WAIT_QUOTA',?,?,?)
                       ON CONFLICT(run_id,stage,iteration) DO UPDATE SET status='WAIT_QUOTA',next_check_epoch=excluded.next_check_epoch,details_json=excluded.details_json,changed_at=excluded.changed_at""",
                    (run_id,stage,iteration,fingerprint,version,policy_sha256,next_check_epoch,raw,_utc_now()))
        con.commit()
        return {"run_id":run_id,"stage":stage,"iteration":iteration,"input_sha256":fingerprint,
                "run_updated_at":version,"policy_sha256":policy_sha256,**details}
    finally:con.close()


def get_stage_quota_wait(run_id: str, stage: str, iteration: int, db_path: Optional[Path]=None) -> Optional[Dict[str,Any]]:
    con=connect_factory_db(db_path)
    try:
        row=con.execute("SELECT * FROM governed_stage_quota_wait WHERE run_id=? AND stage=? AND iteration=?",(run_id,stage,iteration)).fetchone()
        if not row:return None
        out=dict(row);details=json.loads(out.pop("details_json"))
        if row["status"] in ("WAIT_QUOTA", "GOVERNED_PAUSE", "HANDOFF_REASSIGNED"):
            wiki.read(con, _wiki_root(db_path), run_id)
        return {**details,**out}
    finally:con.close()


def get_stage_dispatch_status(run_id: str,stage: str,iteration: int,db_path: Optional[Path]=None) -> Optional[str]:
    con=connect_factory_db(db_path,readonly=True)
    try:
        row=con.execute("SELECT status FROM governed_stage_dispatch WHERE run_id=? AND stage=? AND iteration=?",(run_id,stage,iteration)).fetchone()
        return row["status"] if row else None
    finally:con.close()


def claim_stage_dispatch(run_id: str, stage: str, fingerprint: str, version: str, iteration: int,
                         model_id: str, db_path: Optional[Path]=None, provider_family: Optional[str]=None,
                         policy_sha256: Optional[str]=None, quota_revalidated: bool=False) -> bool:
    if stage not in {"S4_ROADMAP_PROPOSAL","S5_ADVERSARIAL_AUDIT"} or not provider_family:
        return False
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        _dispatch_columns(con)
        run=con.execute("SELECT state,updated_at,audit_iter FROM factory_runs WHERE run_id=?",(run_id,)).fetchone()
        if not run or (run["state"],run["updated_at"],int(run["audit_iter"])) != (stage,version,iteration):
            con.rollback();return False
        wait=con.execute("SELECT * FROM governed_stage_quota_wait WHERE run_id=? AND stage=? AND iteration=?",(run_id,stage,iteration)).fetchone()
        if wait:
            if (quota_revalidated is not True or (wait["input_sha256"],wait["run_updated_at"],wait["policy_sha256"])!=(fingerprint,version,policy_sha256)
                or (wait["status"]=="WAIT_QUOTA" and wait["next_check_epoch"] is not None and wait["next_check_epoch"]>datetime.datetime.now(datetime.timezone.utc).timestamp())):
                con.rollback();return False
            if wait["status"] == "WAIT_QUOTA":
                wiki.read(con, _wiki_root(db_path), run_id)
        existing=con.execute("SELECT * FROM governed_stage_dispatch WHERE run_id=? AND stage=? AND iteration=?",(run_id,stage,iteration)).fetchone()
        if existing and existing["status"]!="BLOCKED_PRE_DISPATCH":
            con.rollback();return False
        if existing:
            con.execute("UPDATE governed_stage_dispatch SET input_sha256=?,run_updated_at=?,model_id=?,provider_family=?,status='CLAIMED',changed_at=?,response_sha256=NULL,packet_sha256=NULL WHERE run_id=? AND stage=? AND iteration=? AND status='BLOCKED_PRE_DISPATCH'",
                        (fingerprint,version,model_id,provider_family,_utc_now(),run_id,stage,iteration))
        else:
            con.execute("INSERT INTO governed_stage_dispatch (run_id,stage,iteration,input_sha256,run_updated_at,model_id,provider_family,status,changed_at) VALUES (?,?,?,?,?,?,?,?,?)",
                        (run_id,stage,iteration,fingerprint,version,model_id,provider_family,"CLAIMED",_utc_now()))
        if wait and wait["status"]=="WAIT_QUOTA":
            con.execute("UPDATE governed_stage_quota_wait SET status='RESUMED',changed_at=? WHERE run_id=? AND stage=? AND iteration=?",(_utc_now(),run_id,stage,iteration))
        con.commit();return True
    finally:con.close()


def mark_stage_dispatched(run_id: str,stage: str,fingerprint: str,version: str,iteration: int,db_path: Optional[Path]=None)->bool:
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        cur=con.execute("UPDATE governed_stage_dispatch SET status='DISPATCHED',changed_at=? WHERE run_id=? AND stage=? AND iteration=? AND input_sha256=? AND run_updated_at=? AND status='CLAIMED' AND EXISTS (SELECT 1 FROM factory_runs WHERE run_id=? AND state=? AND updated_at=? AND audit_iter=?)",
            (_utc_now(),run_id,stage,iteration,fingerprint,version,run_id,stage,version,iteration))
        con.commit();return cur.rowcount==1
    finally:con.close()


def finish_stage_dispatch(run_id: str,stage: str,fingerprint: str,iteration:int,status:str,
                          expected_updated_at:Optional[str]=None,db_path:Optional[Path]=None)->bool:
    # A result can only be committed by commit_stage_result together with its packet.
    if status not in ("UNCERTAIN","BLOCKED_PRE_DISPATCH"):
        return False
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        prior="DISPATCHED" if status=="UNCERTAIN" else "CLAIMED"
        cur=con.execute("UPDATE governed_stage_dispatch SET status=?,changed_at=? WHERE run_id=? AND stage=? AND iteration=? AND input_sha256=? AND status=?",
                        (status,_utc_now(),run_id,stage,iteration,fingerprint,prior))
        con.commit();return cur.rowcount==1
    finally:con.close()


def _strict_codex_receipt_authorized(run_id,stage,fp,model_id,receipt):
    """Revalidate live owner policy and strict transport evidence without trusting a caller bool."""
    import brujula_router as router
    fresh=router.load_stage_policy(run_id)
    if not router.external_continue(fresh):return False
    profile=fresh.get("models",{}).get(stage,{}).get(model_id)
    spec=next((m for m in router.MODEL_CATALOG if m.model_id==model_id and m.cli=="codex"),None)
    if not isinstance(receipt,dict) or spec is None or not router.codex_isolated_contract(profile,spec):return False
    digest=_sha256_text(json.dumps(fresh,ensure_ascii=False,sort_keys=True,separators=(",",":")))
    required={"usage","latency_s","started_at","finished_at","attestation","attempt_count","tool_events_count","status","provider_family","client_bounds_only","no_credit_capacity_verified","model_id","input_sha256","wire_prompt_sha256","transport_evidence_sha256","quota_before","policy_sha256","schema_sha256"}
    if set(receipt)!=required or receipt.get("policy_sha256")!=digest or receipt.get("model_id")!=model_id or receipt.get("provider_family")!="openai_gpt" or receipt.get("input_sha256")!=fp or fp!=profile.get("prompt_sha256"):return False
    if any(receipt.get(k)!=profile.get(k) for k in ("schema_sha256","wire_prompt_sha256","transport_evidence_sha256")):return False
    if receipt.get("status")!="SUCCESS" or type(receipt.get("attempt_count")) is not int or receipt["attempt_count"]!=1 or type(receipt.get("tool_events_count")) is not int or receipt["tool_events_count"]!=0 or receipt.get("client_bounds_only") is not True or receipt.get("no_credit_capacity_verified") is not True:return False
    a=receipt.get("attestation");u=receipt.get("usage");q=receipt.get("quota_before")
    if not isinstance(a,dict) or set(a)!={"isolatedDynamicTools","ephemeral","environments","instructionSources","runtimeWorkspaceRoots","turns","model","provider","effort"} or a["isolatedDynamicTools"] is not True or a["ephemeral"] is not True or (a["model"],a["provider"],a["effort"])!=(model_id,profile["model_provider"],spec.effort) or any(type(a[k]) is not int or a[k]!=0 for k in ("environments","instructionSources","runtimeWorkspaceRoots","turns")):return False
    names={"input_tokens","output_tokens","total_tokens","thinking_tokens","cached_input_tokens","response_bytes"}
    if not isinstance(u,dict) or set(u)!=names or any(type(u[k]) is not int or u[k]<0 for k in names) or u["total_tokens"]>profile["max_total_tokens"] or u["output_tokens"]>profile["reserved_output_tokens"] or u["response_bytes"]>profile["max_response_bytes"] or u["cached_input_tokens"]>u["input_tokens"]:return False
    start,finish,latency=(receipt.get(k) for k in ("started_at","finished_at","latency_s"))
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (start,finish,latency)) or not 0<latency<=profile["timeout_s"] or not start<=finish:return False
    if not isinstance(q,dict) or set(q)!={"limit_id","observed_at","quota_unit","windows"} or q["limit_id"]!="codex" or q["quota_unit"]!="remaining_fraction" or not isinstance(q["windows"],list) or len(q["windows"])!=2:return False
    if not (type(q["observed_at"]) in (float,int) and 0<=start-q["observed_at"]<=120):return False
    return {w.get("window") for w in q["windows"] if isinstance(w,dict)}=={"5h","7d"}


def commit_stage_result(run_id: str, stage: str, fingerprint: str, version: str, iteration: int,
                        provider_family: str, model_id: str, response: Dict[str,Any],
                        db_path:Optional[Path]=None,*,transport_receipt:Optional[Dict[str,Any]]=None)->Dict[str,Any]:
    """One transaction writes exact sanitized response packet plus immutable dispatch receipt."""
    canonical=json.dumps(response,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    if scrub_credentials(canonical)!=canonical:
        raise ValueError("response contains credential-like data")
    size=len(canonical.encode("utf-8"))
    if size>32768:raise ValueError("stage response exceeds packet budget")
    digest=_sha256_text(canonical)
    transport_json=None;transport_sha=None
    strict=provider_family=="openai_gpt"
    if strict and not _strict_codex_receipt_authorized(run_id,stage,fingerprint,model_id,transport_receipt):raise StateTransitionError("Codex authority or strict receipt unavailable")
    if transport_receipt is not None:
        if not isinstance(transport_receipt,dict) or transport_receipt.get("model_id")!=model_id or transport_receipt.get("provider_family")!=provider_family or transport_receipt.get("input_sha256")!=fingerprint or transport_receipt.get("status")!="SUCCESS" or transport_receipt.get("attempt_count")!=1 or transport_receipt.get("tool_events_count")!=0:
            raise StateTransitionError("transport receipt binding mismatch")
        transport_json=json.dumps(transport_receipt,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
        if len(transport_json.encode())>8192 or scrub_credentials(transport_json)!=transport_json:raise StateTransitionError("transport receipt unsafe")
        transport_sha=_sha256_text(transport_json)
    con=connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT * FROM governed_stage_dispatch WHERE run_id=? AND stage=? AND iteration=?",(run_id,stage,iteration)).fetchone()
        run=con.execute("SELECT state,updated_at,audit_iter FROM factory_runs WHERE run_id=?",(run_id,)).fetchone()
        if not row or not run or (run["state"],run["updated_at"],int(run["audit_iter"]))!=(stage,version,iteration) or (row["status"],row["input_sha256"],row["run_updated_at"],row["provider_family"],row["model_id"])!=("DISPATCHED",fingerprint,version,provider_family,model_id):
            raise StateTransitionError("stage receipt binding mismatch")
        # A generic state-packet writer cannot replace this packet: on conflict fail closed.
        con.execute("INSERT INTO factory_packets (run_id,state,input_sha256,payload_json,payload_sha256,byte_size,created_at) VALUES (?,?,?,?,?,?,?)",
                    (run_id,stage,fingerprint,canonical,digest,size,_utc_now()))
        cur=con.execute("UPDATE governed_stage_dispatch SET status='RESULT_RECEIVED',response_sha256=?,packet_sha256=?,transport_receipt_json=?,transport_receipt_sha256=?,changed_at=? WHERE run_id=? AND stage=? AND iteration=? AND status='DISPATCHED'",
                        (digest,digest,transport_json,transport_sha,_utc_now(),run_id,stage,iteration))
        if cur.rowcount!=1:raise StateTransitionError("stage receipt changed")
        if strict and not _strict_codex_receipt_authorized(run_id,stage,fingerprint,model_id,transport_receipt):raise StateTransitionError("Codex authority revoked at commit boundary")
        con.commit()
        return {"run_id":run_id,"state":stage,"input_sha256":fingerprint,"payload_sha256":digest,"payload":response,"byte_size":size,"transport_receipt_sha256":transport_sha}
    finally:con.close()


def record_proposal_provider_failure(run_id: str, input_sha256: str, provider_family: str,
                                     model_id: str, failure_kind: str,
                                     db_path: Optional[Path] = None) -> None:
    if failure_kind not in {"timeout", "process_launch"}:
        raise ValueError("invalid proposal failure")
    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute("INSERT OR IGNORE INTO factory_proposal_provider_failures "
                        "(run_id,input_sha256,provider_family,model_id,failure_kind,created_at) VALUES (?,?,?,?,?,?)",
                        (run_id,input_sha256,provider_family,model_id,failure_kind,_utc_now()))
    finally:
        con.close()


def get_proposal_provider_failures(run_id: str, input_sha256: str,
                                  db_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    con = connect_factory_db(db_path)
    try:
        return [dict(row) for row in con.execute(
            "SELECT provider_family,model_id,failure_kind,created_at FROM factory_proposal_provider_failures "
            "WHERE run_id=? AND input_sha256=? ORDER BY id", (run_id,input_sha256))]
    finally:
        con.close()


def create_run(
    ticket: str,
    repo_root: str,
    mode: str = "FACTORY_MUTATION_RUN",
    change_kind: str = "BEHAVIORAL_CODE",
    allowed_paths: Optional[List[str]] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    if mode not in VALID_MODES:
        raise ValueError(f"Modo inválido: {mode}")
    if change_kind not in VALID_CHANGE_KINDS:
        raise ValueError(f"change_kind inválido: {change_kind}")

    now = _utc_now()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    run_id = f"RUN-{stamp}-{secrets.token_hex(4)}"
    norm_root = str(Path(repo_root).resolve())
    allowed_json = json.dumps(allowed_paths or [], ensure_ascii=False)

    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute(
                """
                INSERT INTO factory_runs (
                    run_id, ticket, repo_root, mode, change_kind, state,
                    allowed_paths_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'S0_INTAKE_COMMITS', ?, ?, ?)
                """,
                (run_id, ticket.strip(), norm_root, mode, change_kind, allowed_json, now, now),
            )
            con.execute(
                """
                INSERT INTO factory_transitions (run_id, from_state, to_state, actor, notes, created_at)
                VALUES (?, NULL, 'S0_INTAKE_COMMITS', 'kernel', 'Inicio determinista de corrida BRÚJULA v4.0', ?)
                """,
                (run_id, now),
            )
        return get_run(run_id, db_path=db_path)
    finally:
        con.close()


def get_run(run_id: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    con = connect_factory_db(db_path)
    try:
        row = con.execute("SELECT * FROM factory_runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            raise KeyError(f"No existe run_id={run_id}")
        d = dict(row)
        d["allowed_paths"] = json.loads(d.get("allowed_paths_json") or "[]")
        d["target_files"] = json.loads(d.get("target_files_json") or "[]")
        return d
    finally:
        con.close()


def get_latest_run_for_ticket(ticket: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    con = connect_factory_db(db_path)
    try:
        row = con.execute(
            "SELECT run_id FROM factory_runs WHERE UPPER(ticket)=UPPER(?) ORDER BY updated_at DESC, rowid DESC LIMIT 1",
            (ticket.strip(),),
        ).fetchone()
        if not row:
            return None
        return get_run(row["run_id"], db_path=db_path)
    finally:
        con.close()


def revise_run_scope(run_id: str, additional_paths: List[str], actor: str = "bf_resume", db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Audibly extend an interrupted S4 run's relative scope before its independent S5 review."""
    run = get_run(run_id, db_path=db_path)
    if run["state"] == "S5_ADVERSARIAL_AUDIT" and not additional_paths:
        return {"run": run, "scope_revised": False}
    if run["state"] != "S4_ROADMAP_PROPOSAL":
        raise StateTransitionError("El alcance solo puede revisarse al reanudar una corrida detenida en S4.")
    if not additional_paths:
        return {"run": run, "scope_revised": False}

    repo_root = Path(run["repo_root"]).resolve()
    if not repo_root.is_dir():
        raise ValueError("La raíz del repositorio persistida no existe o no es un directorio.")

    normalized_additions: List[str] = []
    for raw in additional_paths:
        if not isinstance(raw, str) or not raw.strip() or raw != raw.strip():
            raise ValueError("Cada ruta de alcance debe ser una ruta relativa no vacía.")
        portable = raw.replace("\\", "/")
        rel = Path(portable)
        if rel.is_absolute() or re.match(r"^[A-Za-z]:", portable) or any(part in {"", ".", ".."} for part in portable.split("/")):
            raise ValueError(f"La ruta de alcance debe ser relativa y no contener traversal: {raw}")
        if any(ch in portable for ch in "*?[]"):
            raise ValueError(f"No se permiten patrones glob en el alcance: {raw}")
        resolved = (repo_root / rel).resolve()
        try:
            resolved.relative_to(repo_root)
        except ValueError as exc:
            raise ValueError(f"La ruta escapa la raíz del repositorio: {raw}") from exc
        normalized_additions.append(rel.as_posix())

    previous = list(run["allowed_paths"])
    revised = list(dict.fromkeys(previous + normalized_additions))
    if revised == previous:
        return {"run": run, "scope_revised": False}

    prior_packet = get_state_packet(run_id, "S1_PROBLEM_SPEC", db_path=db_path)
    if not prior_packet:
        raise StateTransitionError("No se puede revisar alcance sin el paquete verificado S1.")
    s1_payload = dict(prior_packet["payload"])
    s1_payload["allowed_paths"] = revised
    revision_id = f"SCR-{secrets.token_hex(6)}"
    created_at = _utc_now()
    fingerprint = f"scope_revision:{revision_id}"
    input_sha = _sha256_text(fingerprint)
    canonical = scrub_credentials(json.dumps(s1_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    packet_sha = _sha256_text(canonical)

    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute(
                "UPDATE factory_runs SET allowed_paths_json=?, updated_at=? WHERE run_id=? AND state='S4_ROADMAP_PROPOSAL'",
                (json.dumps(revised, ensure_ascii=False), created_at, run_id),
            )
            if con.execute("SELECT changes()").fetchone()[0] != 1:
                raise StateTransitionError("La corrida dejó S4 durante la revisión del alcance.")
            con.execute(
                "INSERT INTO factory_packets (run_id,state,input_sha256,payload_json,payload_sha256,byte_size,created_at) VALUES (?,?,?,?,?,?,?)",
                (run_id, "S1_PROBLEM_SPEC", input_sha, canonical, packet_sha, len(canonical.encode("utf-8")), created_at),
            )
            con.execute(
                "INSERT INTO factory_scope_revisions (revision_id,run_id,actor,previous_paths_json,revised_paths_json,packet_sha256,created_at) VALUES (?,?,?,?,?,?,?)",
                (revision_id, run_id, actor, json.dumps(previous), json.dumps(revised), packet_sha, created_at),
            )
        return {
            "run": get_run(run_id, db_path=db_path),
            "scope_revised": True,
            "revision_id": revision_id,
            "previous_paths": previous,
            "revised_paths": revised,
            "s1_packet_sha256": packet_sha,
        }
    finally:
        con.close()


SECRET_SCRUB_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"),
    re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
] if "re" in globals() else []


def scrub_credentials(text: str) -> str:
    import re as _re
    out = text
    for pat in (
        r"(?s)-----BEGIN ((?:[A-Z0-9-]+ )*PRIVATE KEY)-----.*?-----END \1-----",
        r"\bsk-[A-Za-z0-9_-]{20,}\b",
        r"\bgh[pousr]_[A-Za-z0-9]{20,}\b",
        r"\bAIza[0-9A-Za-z\-_]{35}\b",
        r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b",
        r"(?i)bearer\s+[A-Za-z0-9\-._~+/]{16,}=*",
    ):
        out = _re.sub(pat, "[REDACTED_SECRET]", out)
    return out


def save_state_packet(
    run_id: str,
    state: str,
    payload: Dict[str, Any],
    input_fingerprint: str = "default",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persiste un paquete JSON compacto en la caché L1 de handoff entre estados (con redacción de secretos)."""
    if state not in STATES:
        raise ValueError(f"Estado inválido para paquete L1: {state}")
    raw_canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    canonical = scrub_credentials(raw_canonical)
    byte_size = len(canonical.encode("utf-8"))
    if byte_size > 32_768:
        raise ValueError(f"Paquete L1 excede límite anti-bloat (32 KB): {byte_size} bytes")
    in_sha = _sha256_text(input_fingerprint)
    out_sha = _sha256_text(canonical)
    now = _utc_now()

    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute(
                """
                INSERT INTO factory_packets (run_id, state, input_sha256, payload_json, payload_sha256, byte_size, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, state, input_sha256) DO UPDATE SET
                    payload_json=excluded.payload_json,
                    payload_sha256=excluded.payload_sha256,
                    byte_size=excluded.byte_size,
                    created_at=excluded.created_at
                """,
                (run_id, state, in_sha, canonical, out_sha, byte_size, now),
            )
        return {"run_id": run_id, "state": state, "input_sha256": in_sha, "payload_sha256": out_sha, "byte_size": byte_size}
    finally:
        con.close()


def get_state_packet(
    run_id: str,
    state: str,
    input_fingerprint: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    con = connect_factory_db(db_path)
    try:
        if input_fingerprint is not None:
            in_sha = _sha256_text(input_fingerprint)
            row = con.execute(
                "SELECT * FROM factory_packets WHERE run_id=? AND state=? AND input_sha256=?",
                (run_id, state, in_sha),
            ).fetchone()
        else:
            row = con.execute(
                "SELECT * FROM factory_packets WHERE run_id=? AND state=? ORDER BY id DESC LIMIT 1",
                (run_id, state),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["payload"] = json.loads(d["payload_json"])
        return d
    finally:
        con.close()


def cache_code_slice(
    file_path: str,
    start_line: int,
    end_line: int,
    symbol: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Lee y cachea en L1 solo el tramo requerido, indexado por tamaño, mtime_ns y SHA-256."""
    p = Path(file_path).resolve()
    raw = p.read_bytes()
    st = p.stat()
    blob_sha = hashlib.sha256(raw).hexdigest()
    s_line = max(1, int(start_line))
    e_line = max(s_line, min(s_line + 119, int(end_line)))
    key_raw = f"{p.as_posix()}|{st.st_size}|{st.st_mtime_ns}|{blob_sha}|{symbol or ''}|{s_line}|{e_line}"
    cache_key = _sha256_text(key_raw)

    con = connect_factory_db(db_path)
    try:
        hit = con.execute("SELECT * FROM slice_cache WHERE cache_key=?", (cache_key,)).fetchone()
        if hit:
            out = dict(hit)
            out["cache_hit"] = True
            return out

        lines = raw.decode("utf-8", errors="replace").splitlines()
        e_clamped = min(len(lines), e_line)
        numbered = "\n".join(f"L{idx}: {lines[idx - 1]}" for idx in range(s_line, e_clamped + 1))
        now = _utc_now()
        with con:
            con.execute(
                """
                INSERT OR REPLACE INTO slice_cache (
                    cache_key, path, symbol, start_line, end_line, file_size, mtime_ns, blob_sha256, slice_text, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (cache_key, str(p), symbol, s_line, e_clamped, int(st.st_size), int(st.st_mtime_ns), blob_sha, numbered, now),
            )
        return {
            "cache_key": cache_key,
            "path": str(p),
            "symbol": symbol,
            "start_line": s_line,
            "end_line": e_clamped,
            "blob_sha256": blob_sha,
            "slice_text": numbered,
            "cache_hit": False,
        }
    finally:
        con.close()


def transition_run(
    run_id: str,
    to_state: str,
    actor: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    packet_sha256: Optional[str] = None,
    notes: str = "",
    target_files: Optional[List[str]] = None,
    roadmap_sha256: Optional[str] = None,
    degraded_single_family: bool = False,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Aplica y audita una transición determinista verificando todas las invariantes del Hard Harness."""
    con = connect_factory_db(db_path)
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM factory_runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            raise KeyError(f"No existe run_id={run_id}")

        cur_state = row["state"]
        if to_state not in ALLOWED_TRANSITIONS.get(cur_state, set()):
            raise StateTransitionError(f"Transición ilegal: {cur_state} -> {to_state}")

        audit_iter = int(row["audit_iter"])
        receipt=None
        bound_packet=None
        if (cur_state=="S4_ROADMAP_PROPOSAL" and to_state=="S5_ADVERSARIAL_AUDIT") or (cur_state=="S5_ADVERSARIAL_AUDIT" and to_state in {"S4_ROADMAP_PROPOSAL","S6_FRUGAL_EXECUTION","S_HALTED_HITL"}):
            _dispatch_columns(con)
            receipt=con.execute("SELECT * FROM governed_stage_dispatch WHERE run_id=? AND stage=? AND iteration=?", (run_id,cur_state,audit_iter)).fetchone()
            if (not receipt or receipt["status"]!="RESULT_RECEIVED" or receipt["run_updated_at"]!=row["updated_at"]
                or receipt["provider_family"]!=provider or receipt["model_id"]!=model
                or receipt["packet_sha256"]!=packet_sha256 or receipt["response_sha256"]!=packet_sha256):
                raise StateTransitionError("missing or stale exact governed dispatch receipt")
            if receipt["provider_family"]=="openai_gpt":
                raw=receipt["transport_receipt_json"]
                try:strict_ok=isinstance(raw,str) and _sha256_text(raw)==receipt["transport_receipt_sha256"] and _strict_codex_receipt_authorized(run_id,cur_state,receipt["input_sha256"],receipt["model_id"],json.loads(raw))
                except (ValueError,TypeError):strict_ok=False
                if not strict_ok:
                    con.execute("UPDATE governed_stage_dispatch SET status='UNCERTAIN',changed_at=? WHERE run_id=? AND stage=? AND iteration=? AND status='RESULT_RECEIVED'",(_utc_now(),run_id,cur_state,audit_iter));con.commit()
                    raise StateTransitionError("Codex authority/receipt revoked before stage advance; held")
            bound_packet=con.execute("SELECT payload_json,payload_sha256 FROM factory_packets WHERE run_id=? AND state=? AND input_sha256=?",(run_id,cur_state,receipt["input_sha256"])).fetchone()
            if not bound_packet or bound_packet["payload_sha256"]!=packet_sha256 or _sha256_text(bound_packet["payload_json"])!=packet_sha256:
                raise StateTransitionError("bound stage packet digest mismatch")
            if cur_state=="S4_ROADMAP_PROPOSAL":
                bound_roadmap=json.loads(bound_packet["payload_json"])
                approved_targets=bound_roadmap.get("target_files")
                approved_steps=bound_roadmap.get("steps")
                persisted=json.loads(row["allowed_paths_json"])
                if (roadmap_sha256!=packet_sha256 or not isinstance(approved_targets,list)
                        or not approved_targets or target_files!=approved_targets
                        or any(not isinstance(x,str) for x in approved_targets)
                        or len(approved_targets)!=len(set(approved_targets)) or not set(approved_targets)<=set(persisted)
                        or not isinstance(approved_steps,list) or not approved_steps
                        or any(not isinstance(x,dict) or x.get("file") not in approved_targets for x in approved_steps)):
                    raise StateTransitionError("roadmap receipt target/step mismatch")
            elif target_files is not None or roadmap_sha256 is not None:
                raise StateTransitionError("S5 cannot override bound S4 target or roadmap")
        exec_esc = int(row["exec_escalations"])
        proposer_prov = row["proposer_provider"]
        auditor_prov = row["auditor_provider"]
        degraded = int(row["degraded_single_family"]) or (1 if degraded_single_family else 0)

        # Invariantes específicas por estado
        if to_state == "S4_ROADMAP_PROPOSAL":
            if cur_state == "S5_ADVERSARIAL_AUDIT":
                if audit_iter >= MAX_AUDIT_ITERATIONS:
                    raise StateTransitionError(
                        f"Cortacircuitos S5 alcanzado ({audit_iter}/{MAX_AUDIT_ITERATIONS}); debe pasar a S_HALTED_HITL."
                    )
            if provider:
                proposer_prov = provider

        elif to_state == "S5_ADVERSARIAL_AUDIT":
            if provider:
                proposer_prov = provider
            audit_iter += 1
            if audit_iter > MAX_AUDIT_ITERATIONS:
                raise StateTransitionError(f"Máximo de iteraciones de auditoría excedido ({MAX_AUDIT_ITERATIONS}).")
            if target_files is not None and (not target_files or not set(target_files)<=set(json.loads(row["allowed_paths_json"]))):
                raise StateTransitionError("target outside persisted scope")
            if not (roadmap_sha256 or row["roadmap_sha256"]):
                raise StateTransitionError("No se puede auditar en S5 sin roadmap_sha256 registrado en S4.")

        elif to_state == "S6_FRUGAL_EXECUTION":
            if cur_state == "S5_ADVERSARIAL_AUDIT":
                if not provider:
                    raise StateTransitionError("S5 -> S6 requiere registrar el proveedor del agente auditor.")
                auditor_prov = provider
                if not proposer_prov or auditor_prov == proposer_prov or degraded_single_family:
                    raise StateTransitionError(
                        f"Violación de independencia adversarial: proposer ({proposer_prov}) == auditor ({auditor_prov}) sin flag degraded_single_family."
                    )
                s5_pkt=bound_packet
                if not s5_pkt:
                    raise StateTransitionError("missing exact S5 bound result")
                verdict_obj = json.loads(s5_pkt["payload_json"])
                if (verdict_obj.get("verdict") != "APPROVED" or verdict_obj.get("severity_max") not in ("NONE","LOW")
                        or any(verdict_obj.get(key) for key in ("fallacies","missing_edge_cases","scope_violations"))):
                    raise StateTransitionError(f"El auditor S5 no aprobó el roadmap (verdict={verdict_obj.get('verdict')}).")
            elif cur_state == "S6_FRUGAL_EXECUTION":
                exec_esc += 1
                if exec_esc > MAX_EXEC_ESCALATIONS:
                    raise StateTransitionError("Cortacircuitos S6: máximo 1 escalamiento permitido antes de S_HALTED_HITL.")

        elif to_state == "S8_COMMIT_AND_CLOSE":
            if int(row["hitl_approved"]) != 1:
                raise StateTransitionError(
                    "Bloqueo HITL: S7 -> S8 requiere aprobación explícita de Alonso (`bf approve <ticket>`)."
                )

        now = _utc_now()
        new_targets = (
            json.dumps(target_files, ensure_ascii=False)
            if target_files is not None
            else row["target_files_json"]
        )
        new_rm_sha = roadmap_sha256 or row["roadmap_sha256"]

        with con:
            con.execute(
                """
                UPDATE factory_runs
                   SET state=?, audit_iter=?, exec_escalations=?,
                       proposer_provider=?, auditor_provider=?, degraded_single_family=?,
                       target_files_json=?, roadmap_sha256=?, updated_at=?
                 WHERE run_id=?
                """,
                (
                    to_state,
                    audit_iter,
                    exec_esc,
                    proposer_prov,
                    auditor_prov,
                    degraded,
                    new_targets,
                    new_rm_sha,
                    now,
                    run_id,
                ),
            )
            if receipt is not None:
                if receipt["provider_family"]=="openai_gpt" and not _strict_codex_receipt_authorized(run_id,cur_state,receipt["input_sha256"],receipt["model_id"],json.loads(receipt["transport_receipt_json"])):
                    con.rollback();con.execute("BEGIN IMMEDIATE")
                    con.execute("UPDATE governed_stage_dispatch SET status='UNCERTAIN',changed_at=? WHERE run_id=? AND stage=? AND iteration=? AND status='RESULT_RECEIVED'",(_utc_now(),run_id,cur_state,int(row["audit_iter"])));con.commit()
                    raise StateTransitionError("Codex authority revoked at transition boundary; held")
                consumed=con.execute("UPDATE governed_stage_dispatch SET status='CONSUMED',changed_at=? WHERE run_id=? AND stage=? AND iteration=? AND status='RESULT_RECEIVED' AND packet_sha256=?",(_utc_now(),run_id,cur_state,int(row["audit_iter"]),packet_sha256))
                if consumed.rowcount!=1:raise StateTransitionError("receipt not consumed")
            con.execute(
                """
                INSERT INTO factory_transitions (run_id, from_state, to_state, actor, provider, model, packet_sha256, notes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (run_id, cur_state, to_state, actor, provider, model, packet_sha256, notes[:500], now),
            )
        return get_run(run_id, db_path=db_path)
    finally:
        con.close()


def issue_stage_lease(
    run_id: str,
    stage: str,
    allowed_files: Optional[List[str]] = None,
    ttl_seconds: int = 1800,
    conversation_id: Optional[str] = None,
    db_path: Optional[Path] = None,
) -> Tuple[str, str]:
    """
    Emite un token efímero en RAM (256 bits CSPRNG) y persiste en SQLite ÚNICAMENTE su hash SHA-256.
    Incluso si un script lee factory_state.sqlite3, no puede invertir SHA-256 para falsificar BRUJULA_LEASE_TOKEN.
    """
    raw_token = f"brl_{secrets.token_urlsafe(32)}"
    tok_hash = _sha256_text(raw_token)
    lease_id = f"LSE-{secrets.token_hex(4)}"
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    exp_ts = now_dt.timestamp() + max(30, int(ttl_seconds))

    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute(
                """
                INSERT INTO active_leases (
                    lease_id, token_sha256, run_id, stage, conversation_id, allowed_files_json, expires_at, revoked, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    lease_id,
                    tok_hash,
                    run_id,
                    stage,
                    conversation_id,
                    json.dumps(allowed_files or [], ensure_ascii=False),
                    exp_ts,
                    now_dt.isoformat(timespec="seconds"),
                ),
            )
        return lease_id, raw_token
    finally:
        con.close()


def verify_stage_lease(
    raw_token: str,
    conversation_id: Optional[str] = None,
    bind_conversation: bool = True,
    db_path: Optional[Path] = None,
) -> Optional[Dict[str, Any]]:
    """Valida un token de capacidad recibido por variable de entorno y lo ata al conversationId del primer turno."""
    if not raw_token or not raw_token.startswith("brl_"):
        return None
    tok_hash = _sha256_text(raw_token)
    now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()

    con = connect_factory_db(db_path)
    try:
        row = con.execute(
            """
            SELECT l.*, r.state AS run_state, r.ticket, r.repo_root, r.hitl_approved
              FROM active_leases l
              JOIN factory_runs r ON r.run_id = l.run_id
             WHERE l.token_sha256=? AND l.revoked=0
            """,
            (tok_hash,),
        ).fetchone()
        if not row:
            return None
        if float(row["expires_at"]) < now_ts:
            return None
        bound_conv = row["conversation_id"]
        if bound_conv and conversation_id and bound_conv != conversation_id:
            return None
        if not bound_conv and conversation_id and bind_conversation:
            with con:
                con.execute(
                    "UPDATE active_leases SET conversation_id=? WHERE lease_id=?",
                    (conversation_id, row["lease_id"]),
                )
            bound_conv = conversation_id

        out = dict(row)
        out["conversation_id"] = bound_conv
        out["allowed_files"] = json.loads(out.get("allowed_files_json") or "[]")
        return out
    finally:
        con.close()


def revoke_run_leases(run_id: str, db_path: Optional[Path] = None) -> int:
    con = connect_factory_db(db_path)
    try:
        with con:
            cur = con.execute("UPDATE active_leases SET revoked=1 WHERE run_id=? AND revoked=0", (run_id,))
            return cur.rowcount
    finally:
        con.close()


def approve_hitl(
    ticket_or_run_id: str,
    approver: str = "alonso_local_console",
    note: str = "",
    channel: str = "local_cli",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Registra la aprobación HITL en S7 y deja traza en el bus multimodal para futura integración con Telegram."""
    if os.environ.get("BRUJULA_LEASE_TOKEN"):
        raise PermissionError("[BRÚJULA HITL] Auto-aprobación denegada: lease de agente activo.")
    try:
        import brujula_gate
        ancestor = brujula_gate.detect_agent_ancestor_process()
    except Exception as exc:
        raise PermissionError("[BRÚJULA HITL] No se pudo verificar el origen humano; aprobación denegada.") from exc
    if ancestor:
        raise PermissionError(
            f"[BRÚJULA HITL] Auto-aprobación denegada: agente detectado en el árbol de procesos ({ancestor})."
        )

    con = connect_factory_db(db_path)
    try:
        row = con.execute(
            "SELECT * FROM factory_runs WHERE run_id=? OR UPPER(ticket)=UPPER(?) ORDER BY updated_at DESC LIMIT 1",
            (ticket_or_run_id.strip(), ticket_or_run_id.strip()),
        ).fetchone()
        if not row:
            raise KeyError(f"No se encontró corrida para '{ticket_or_run_id}'")
        if row["state"] not in ("S7_VERIFY_AND_HITL", "S_HALTED_HITL"):
            raise StateTransitionError(
                f"Solo se puede aprobar HITL en S7_VERIFY_AND_HITL (estado actual: {row['state']})"
            )
        now = _utc_now()
        msg_id = f"MSG-{secrets.token_hex(5)}"
        with con:
            con.execute(
                """
                UPDATE factory_runs
                   SET hitl_approved=1, hitl_approver=?, hitl_approved_at=?, hitl_note=?, updated_at=?
                 WHERE run_id=?
                """,
                (approver, now, note[:500], now, row["run_id"]),
            )
            con.execute(
                """
                INSERT INTO multimodal_bus (
                    msg_id, channel, direction, modality, run_id, ticket, transcript_or_text, status, metadata_json, created_at
                ) VALUES (?, ?, 'INBOUND', 'approval_event', ?, ?, ?, 'APPROVED', ?, ?)
                """,
                (
                    msg_id,
                    channel,
                    row["run_id"],
                    row["ticket"],
                    note[:500] or "HITL Approved",
                    json.dumps({"approver": approver}, ensure_ascii=False),
                    now,
                ),
            )
        return get_run(row["run_id"], db_path=db_path)
    finally:
        con.close()


def enqueue_multimodal_message(
    channel: str,
    direction: str,
    modality: str,
    text: str = "",
    media_local_path: Optional[str] = None,
    ticket: Optional[str] = None,
    run_id: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
    db_path: Optional[Path] = None,
) -> str:
    """
    Cimentación del bus multimodal (texto, notas de voz, fotos y resúmenes de audio)
    para conectar el futuro chatbot-orquestador remoto de Telegram sin rediseñar el kernel.
    """
    if modality not in {"text", "voice_note", "photo", "audio_summary", "approval_event"}:
        raise ValueError(f"Modalidad no soportada: {modality}")
    if direction not in {"INBOUND", "OUTBOUND"}:
        raise ValueError(f"Dirección inválida: {direction}")

    msg_id = f"MSG-{secrets.token_hex(6)}"
    now = _utc_now()
    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute(
                """
                INSERT INTO multimodal_bus (
                    msg_id, channel, direction, modality, run_id, ticket,
                    media_local_path, transcript_or_text, status, metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'QUEUED', ?, ?)
                """,
                (
                    msg_id,
                    channel,
                    direction,
                    modality,
                    run_id,
                    ticket,
                    media_local_path,
                    text,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                ),
            )
        return msg_id
    finally:
        con.close()


def register_persistent_scope_grant(
    ticket: str,
    repo_root: str,
    allowed_paths: List[str],
    granted_by: str = "s5_approved_scope",
    ttl_seconds: int = 14400,
    allow_shell_tests: bool = True,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Autorización persistente dentro del alcance aprobado para operar sin preguntas repetitivas."""
    grant_id = f"GRT-{secrets.token_hex(4)}"
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    exp_ts = now_dt.timestamp() + max(60, int(ttl_seconds))
    norm_root = str(Path(repo_root).resolve())
    con = connect_factory_db(db_path)
    try:
        with con:
            if granted_by.startswith("s5_auditor:"):
                row=con.execute("SELECT state,target_files_json,allowed_paths_json FROM factory_runs WHERE ticket=? AND repo_root=? ORDER BY updated_at DESC LIMIT 1",(ticket.strip(),norm_root)).fetchone()
                if not row or row["state"]!="S6_FRUGAL_EXECUTION" or not allowed_paths or set(allowed_paths)!=set(json.loads(row["target_files_json"])) or not set(allowed_paths)<=set(json.loads(row["allowed_paths_json"])):
                    raise StateTransitionError("S5 grant exceeds accepted run scope")
            con.execute(
                """
                INSERT INTO persistent_scope_grants (
                    grant_id, ticket, repo_root, allowed_paths_json, allow_shell_tests, granted_by, expires_at, revoked, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    grant_id,
                    ticket.strip(),
                    norm_root,
                    json.dumps(allowed_paths, ensure_ascii=False),
                    1 if allow_shell_tests else 0,
                    granted_by,
                    exp_ts,
                    now_dt.isoformat(timespec="seconds"),
                ),
            )
        return {
            "grant_id": grant_id,
            "ticket": ticket.strip(),
            "repo_root": norm_root,
            "allowed_paths": allowed_paths,
            "expires_at": exp_ts,
        }
    finally:
        con.close()


def get_active_scope_grant(ticket: str, repo_root: str, db_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()
    norm_root = str(Path(repo_root).resolve())
    con = connect_factory_db(db_path)
    try:
        row = con.execute(
            """
            SELECT * FROM persistent_scope_grants
             WHERE UPPER(ticket)=UPPER(?) AND lower(repo_root)=lower(?)
               AND revoked=0 AND expires_at > ?
             ORDER BY rowid DESC LIMIT 1
            """,
            (ticket.strip(), norm_root, now_ts),
        ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["allowed_paths"] = json.loads(d.get("allowed_paths_json") or "[]")
        return d
    finally:
        con.close()


def parse_reset_duration_seconds(message: str) -> int:
    """Extrae segundos exactos de mensajes de cuota como 'Resets in 3h18m51s', '1d 2h' o '45m10s'."""
    import re as _re
    txt = message or ""
    anchor = _re.search(r"resets?\s+in\s+([0-9dhms\s]+)", txt, _re.IGNORECASE)
    scope = anchor.group(1) if anchor else txt
    multipliers = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    matches = _re.findall(r"(\d+)\s*([dhms])", scope.lower())
    total = sum(int(val) * multipliers[unit] for val, unit in matches)
    return total if total > 0 else 3600


def record_provider_cooldown(
    quota_pool: str,
    cooldown_seconds: Optional[int] = None,
    quota_error_message: str = "",
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Registra agotamiento temporal de un proveedor para failover inmediato sin perder el estado."""
    secs = cooldown_seconds if cooldown_seconds is not None else parse_reset_duration_seconds(quota_error_message)
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    until_ts = now_dt.timestamp() + max(30, int(secs))
    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute(
                """
                INSERT INTO provider_cooldowns (quota_pool, cooldown_until, error_ref, recorded_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(quota_pool) DO UPDATE SET
                    cooldown_until=excluded.cooldown_until,
                    error_ref=excluded.error_ref,
                    recorded_at=excluded.recorded_at
                """,
                (quota_pool, until_ts, scrub_credentials(quota_error_message)[:300], now_dt.isoformat(timespec="seconds")),
            )
        return {"quota_pool": quota_pool, "cooldown_until": until_ts, "cooldown_seconds": secs}
    finally:
        con.close()


def get_active_cooldowns(db_path: Optional[Path] = None, *, strict: bool=False) -> Dict[str, float]:
    now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()
    try:
        con = connect_factory_db(db_path, readonly=True)
    except FileNotFoundError:
        if strict:raise
        return {}
    try:
        rows = con.execute(
            "SELECT quota_pool, cooldown_until FROM provider_cooldowns WHERE cooldown_until > ?",
            (now_ts,),
        ).fetchall()
        return {r["quota_pool"]: float(r["cooldown_until"]) for r in rows}
    except sqlite3.Error:
        if strict:raise
        return {}
    finally:
        con.close()


def export_verifiable_handoff_bundle(ticket_or_run_id: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """
    Construye un paquete compacto (< 4 KB) de continuidad entre proveedores desde estado verificable,
    sin importar jamás conversaciones completas (0% arrastre de transcripciones).
    """
    con = connect_factory_db(db_path)
    try:
        row = con.execute(
            "SELECT * FROM factory_runs WHERE run_id=? OR UPPER(ticket)=UPPER(?) ORDER BY updated_at DESC LIMIT 1",
            (ticket_or_run_id.strip(), ticket_or_run_id.strip()),
        ).fetchone()
        if not row:
            raise KeyError(f"No existe corrida para '{ticket_or_run_id}'")
        run_id = row["run_id"]
        pkts = {}
        for pr in con.execute(
            "SELECT state, payload_json, payload_sha256, created_at FROM factory_packets WHERE run_id=? ORDER BY id ASC",
            (run_id,),
        ).fetchall():
            pkts[pr["state"]] = {
                "sha256": pr["payload_sha256"],
                "created_at": pr["created_at"],
                "data": json.loads(pr["payload_json"]),
            }
        return {
            "protocol": "BRUJULA_V4_STATELESS_HANDOFF",
            "run_id": run_id,
            "ticket": row["ticket"],
            "repo_root": row["repo_root"],
            "current_state": row["state"],
            "change_kind": row["change_kind"],
            "audit_iter": row["audit_iter"],
            "proposer_provider": row["proposer_provider"],
            "auditor_provider": row["auditor_provider"],
            "roadmap_sha256": row["roadmap_sha256"],
            "target_files": json.loads(row["target_files_json"] or "[]"),
            "hitl_approved": bool(row["hitl_approved"]),
            "verified_packets": pkts,
        }
    finally:
        con.close()


def recover_interrupted_runs(db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Limpia leases vencidos tras caídas/cuotas agotadas y devuelve corridas reanudables desde su último paquete L1."""
    now_ts = datetime.datetime.now(datetime.timezone.utc).timestamp()
    con = connect_factory_db(db_path)
    try:
        with con:
            expired = con.execute(
                "UPDATE active_leases SET revoked=1 WHERE revoked=0 AND expires_at <= ?",
                (now_ts,),
            ).rowcount
        resumable = []
        for r in con.execute(
            "SELECT run_id, ticket, repo_root, state, audit_iter, updated_at FROM factory_runs "
            "WHERE state NOT IN ('S_COMPLETED') ORDER BY updated_at DESC"
        ).fetchall():
            last_pkt = con.execute(
                "SELECT state, payload_sha256 FROM factory_packets WHERE run_id=? ORDER BY id DESC LIMIT 1",
                (r["run_id"],),
            ).fetchone()
            resumable.append({
                "run_id": r["run_id"],
                "ticket": r["ticket"],
                "state": r["state"],
                "last_verified_packet": dict(last_pkt) if last_pkt else None,
                "updated_at": r["updated_at"],
            })
        return {"expired_leases_revoked": expired, "resumable_runs": resumable}
    finally:
        con.close()


def save_governed_pause_and_handoff(
    run_id: str,
    *,
    reason: str,
    from_provider: str,
    status: str = "GOVERNED_PAUSE",
    to_provider: Optional[str] = None,
    to_model: Optional[str] = None,
    resume_at_epoch: Optional[float] = None,
    resume_trigger: str = "quota_reset",
    shared_context_refs: Optional[Dict[str, Any]] = None,
    completed_effects: Optional[List[str]] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Persist compact handoff checkpoint and governed pause/reassignment without killing the run."""
    run = get_run(run_id, db_path=db_path)
    effects = list(dict.fromkeys(str(x) for x in (completed_effects or []) if str(x).strip()))
    refs = dict(shared_context_refs or {})
    checkpoint_payload = {
        "protocol": "BRUJULA_V4_STATELESS_HANDOFF",
        "run_id": run_id,
        "ticket": run["ticket"],
        "state": run["state"],
        "reason": reason,
        "from_provider": from_provider,
        "to_provider": to_provider,
        "to_model": to_model,
        "shared_context_refs": refs,
        "completed_effects": effects,
        "automatic_resume": True,
        "resume_at_epoch": resume_at_epoch,
        "resume_trigger": resume_trigger,
        "recorded_at": _utc_now(),
    }
    con = connect_factory_db(db_path)
    try:
        with con:
            con.execute("BEGIN IMMEDIATE")
            phase = "WAIT_QUOTA" if status == "GOVERNED_PAUSE" else status
            compiled = wiki.seal(con, _wiki_root(db_path), run_id, phase, checkpoint_payload, run["state"])
            checkpoint_payload["completed_effects"] = compiled["completed_effects"]
            pkt_json = json.dumps(checkpoint_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            pkt_sha = _sha256_text(pkt_json)
            con.execute(
                """
                INSERT INTO factory_packets
                (run_id, state, input_sha256, payload_json, payload_sha256, byte_size, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, state, input_sha256) DO UPDATE SET
                    payload_json=excluded.payload_json,
                    payload_sha256=excluded.payload_sha256,
                    byte_size=excluded.byte_size,
                    created_at=excluded.created_at
                """,
                (run_id, "HANDOFF_CHECKPOINT", pkt_sha, pkt_json, pkt_sha, len(pkt_json.encode("utf-8")), _utc_now()),
            )
            details = {**checkpoint_payload, "handoff_sha256": pkt_sha, "status": status}
            con.execute(
                """
                INSERT INTO governed_stage_quota_wait
                (run_id, stage, iteration, input_sha256, run_updated_at, policy_sha256, status, next_check_epoch, details_json, changed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, stage, iteration) DO UPDATE SET
                    input_sha256=excluded.input_sha256,
                    run_updated_at=excluded.run_updated_at,
                    policy_sha256=excluded.policy_sha256,
                    status=excluded.status,
                    next_check_epoch=excluded.next_check_epoch,
                    details_json=excluded.details_json,
                    changed_at=excluded.changed_at
                """,
                (
                    run_id,
                    run["state"],
                    int(run["audit_iter"]),
                    pkt_sha,
                    run["updated_at"],
                    "governed_handoff",
                    status,
                    resume_at_epoch,
                    json.dumps(details, ensure_ascii=False, sort_keys=True),
                    _utc_now(),
                ),
            )
        return {"handoff_sha256": pkt_sha, **checkpoint_payload}
    finally:
        con.close()


def find_resumable_governed_pauses(
    db_path: Optional[Path] = None,
    *,
    now_ts: Optional[float] = None,
    available_pools: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """Return governed-paused runs ready for automatic resume on quota reset or resource recovery."""
    now = datetime.datetime.now(datetime.timezone.utc).timestamp() if now_ts is None else float(now_ts)
    any_pool_up = bool(
        isinstance(available_pools, dict)
        and any(isinstance(p, dict) and p.get("available") is True for k, p in available_pools.items() if k != "CPU")
    )
    con = connect_factory_db(db_path)
    try:
        rows = con.execute(
            """
            SELECT w.run_id, w.stage, w.iteration, w.next_check_epoch, w.details_json, r.ticket, r.state
            FROM governed_stage_quota_wait w
            JOIN factory_runs r ON r.run_id = w.run_id
            WHERE w.status = 'GOVERNED_PAUSE' AND r.state != 'S_COMPLETED'
            ORDER BY w.changed_at ASC
            """
        ).fetchall()
        ready: List[Dict[str, Any]] = []
        for row in rows:
            due = row["next_check_epoch"]
            reset_due = due is not None and float(due) <= now
            if reset_due or any_pool_up:
                ready.append({
                    "run_id": row["run_id"],
                    "ticket": row["ticket"],
                    "state": row["state"],
                    "next_check_epoch": due,
                    "resume_reason": "quota_reset_elapsed" if reset_due else "resource_or_pool_recovered",
                    "compiled": wiki.read(con, _wiki_root(db_path), row["run_id"]),
                    "details": json.loads(row["details_json"]),
                    "handoff_bundle": export_verifiable_handoff_bundle(row["run_id"], db_path=db_path),
                })
        return ready
    finally:
        con.close()
