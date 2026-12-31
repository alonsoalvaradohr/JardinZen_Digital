"""Scoped source-read-only Brain ingress. No moves, jobs, embeddings, proposals.

Apply authority is supplied by a trusted operator/server, NOT built from an HTTP
request. The CLI exposes preview only; production apply requires integration
with an approved operator boundary. The existing Brain writer performs RAW/FTS.
"""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import hashlib
import gzip
import io
import json
import os
from pathlib import Path
import re
import zipfile

import brain

MAX_BATCH = 30
MAX_BYTES = 20 * 1024 * 1024
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,96}$")
SENSITIVE = {"auth.json", "telegram_config.json", "credentials.json", "secrets.json",
             "hooks.json", "factory_state.sqlite3", "id_rsa", "id_ed25519"}
TEMP_EXT = {".lnk", ".url", ".tmp", ".part", ".crdownload", ".download", ".lock"}
PACKAGES = {".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp"}


class ScopeError(ValueError):
    """Fail-closed scope, identity or policy rejection."""


@dataclass(frozen=True)
class ScopeAuthorization:
    manifest_sha256: str
    allowed_roots: tuple[str, ...]
    ticket: str
    agent_id: str
    apply: bool = False


def manifest_digest(manifest):
    return hashlib.sha256(json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()


def _key(path):
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def _absolute(value):
    if not isinstance(value, str) or len(value) > 1500 or "\x00" in value:
        raise ScopeError("INVALID_PATH")
    path = Path(value)
    if not path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise ScopeError("INVALID_PATH")
    if os.name == "nt":
        if str(path).startswith(("\\\\", "//")) or not re.fullmatch(r"[A-Za-z]:", path.drive):
            raise ScopeError("OUT_OF_SCOPE")
        if any(":" in part or part.rstrip(" .") != part or
               part.split(".",1)[0].upper() in {"CON","PRN","AUX","NUL",
                   *("COM"+str(i) for i in range(1,10)), *("LPT"+str(i) for i in range(1,10))}
               for part in path.parts[1:]):
            raise ScopeError("INVALID_PATH")
    return path


def _scope_path(path, roots):
    p = _absolute(path)
    pk = _key(p)
    for r in roots:
        rk = _key(r)
        try:
            if os.path.commonpath((pk, rk)) == rk and pk != rk:
                return p
        except ValueError:
            pass
    raise ScopeError("OUT_OF_SCOPE")


def _deny(path,roots=()):
    """Shared policy: use Jardinero owner rules, plus Brain/ingress exclusions."""
    import jardinero
    path=Path(path)
    if jardinero.denied(path,pots=roots):
        return "SENSITIVE_REVIEW"
    name = path.name.casefold()
    parts = {x.casefold() for x in path.parts}
    if name.startswith(".env") or (name.startswith("brujula_") and name.endswith(".py")):
        return "SENSITIVE_REVIEW"
    if name in SENSITIVE or parts & {"onedrive", "worktrees", "scratch"}:
        return "SENSITIVE_REVIEW"
    if name.startswith("~$") or path.suffix.casefold() in TEMP_EXT:
        return "ACTIVE_REVIEW"
    return brain._excluded(str(path))


class _WinInfo(ctypes.Structure):
    _fields_ = [
        ("attrs", wintypes.DWORD), ("created", wintypes.FILETIME), ("accessed", wintypes.FILETIME),
        ("written", wintypes.FILETIME), ("volume", wintypes.DWORD),
        ("size_hi", wintypes.DWORD), ("size_lo", wintypes.DWORD), ("links", wintypes.DWORD),
        ("id_hi", wintypes.DWORD), ("id_lo", wintypes.DWORD),
    ]


@contextmanager
def _pinned(path):
    """Pin ancestors and source, deny reparse/links/writes; Windows only."""
    if os.name != "nt":
        raise ScopeError("UNSUPPORTED_PLATFORM")
    import msvcrt

    win = ctypes.WinDLL("kernel32", use_last_error=True)
    create = win.CreateFileW
    create.argtypes = [wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,wintypes.LPVOID,
                       wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    close = win.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    getinfo = win.GetFileInformationByHandle
    getinfo.argtypes = [wintypes.HANDLE,ctypes.POINTER(_WinInfo)]
    getinfo.restype = wintypes.BOOL
    final = win.GetFinalPathNameByHandleW
    final.argtypes = [wintypes.HANDLE,wintypes.LPWSTR,wintypes.DWORD,wintypes.DWORD]
    final.restype = wintypes.DWORD
    invalid = ctypes.c_void_p(-1).value
    parents, handle, stream = [], None, None

    def opened(p, access, share, flags):
        h = create(str(p),access,share,None,3,flags,None)
        if h in (None,invalid):
            raise ScopeError("ACTIVE_OR_INACCESSIBLE")
        return h

    def props(h):
        d = _WinInfo()
        if not getinfo(h,ctypes.byref(d)):
            raise ScopeError("IDENTITY_UNKNOWN")
        if d.attrs & (0x400 | 0x1000):
            raise ScopeError("REPARSE_OFFLINE")
        return d

    try:
        # Do not allow rename/deletion of any parent while source is being read.
        for parent in reversed(path.parents):
            h = opened(parent,0x80,0x3,0x02000000|0x00200000)
            parents.append(h)
            if not props(h).attrs & 0x10:
                raise ScopeError("INVALID_PARENT")
        # Existing reader/writer activity is detected with exclusive read probe.
        probe = opened(path,0x80000000,0,0x00200000)
        try:
            d = props(probe)
            if d.attrs & 0x10 or d.links != 1:
                raise ScopeError("LINK_OR_NOT_FILE")
        finally:
            close(probe)
        # Stable handle denies writes/deletes, permits only parser readers.
        handle = opened(path,0x80000000,1,0x00200000|0x08000000)
        d = props(handle)
        if d.attrs & (0x10|0x2|0x4) or d.links != 1:
            raise ScopeError("LINK_OR_PROTECTED_FILE")
        buf=ctypes.create_unicode_buffer(32768)
        n=final(handle,buf,len(buf),0)
        if not n or n>=len(buf):
            raise ScopeError("IDENTITY_UNKNOWN")
        actual=buf.value
        if actual.startswith("\\\\?\\"):
            actual=actual[4:]
        if _key(actual)!=_key(path):
            raise ScopeError("PATH_ALIAS")
        fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
        handle=None  # fd owns the handle.
        stream=os.fdopen(fd,"rb")
        ident=f"{int(d.volume):08x}:{int(d.id_hi):08x}{int(d.id_lo):08x}"
        yield stream,ident
    finally:
        if stream is not None:
            stream.close()
        elif handle is not None:
            close(handle)
        for h in reversed(parents):
            close(h)


def _snapshot(stream,identity):
    st=os.fstat(stream.fileno())
    if st.st_size>MAX_BYTES:
        raise ScopeError("TOO_LARGE")
    h=hashlib.sha256()
    stream.seek(0)
    for block in iter(lambda:stream.read(1024*1024),b""):
        h.update(block)
    stream.seek(0)
    return {"size":st.st_size,"mtime_ns":st.st_mtime_ns,
            "file_id":identity,"sha256":h.hexdigest()}


def inspect_source(path,allowed_roots):
    """Read hash and identity only for a permitted, non-sensitive source."""
    path=_scope_path(path,allowed_roots)
    denied=_deny(path,allowed_roots)
    if denied:
        raise ScopeError(denied)
    with _pinned(path) as (stream,ident):
        return _snapshot(stream,ident)


def _validate(manifest,auth):
    if not isinstance(auth,ScopeAuthorization) or not HASH_RE.fullmatch(auth.manifest_sha256):
        raise ScopeError("AUTHORIZATION_REQUIRED")
    if not isinstance(auth.ticket,str) or not isinstance(auth.agent_id,str) or not ID_RE.fullmatch(auth.ticket) or not ID_RE.fullmatch(auth.agent_id):
        raise ScopeError("AUTHORIZATION_REQUIRED")
    if not isinstance(manifest,dict) or set(manifest)!={"version","operation_id","mode","roots","entries"}:
        raise ScopeError("INVALID_MANIFEST")
    if manifest["version"]!=1 or manifest["mode"]!="metadata_fts_only":
        raise ScopeError("INVALID_MANIFEST")
    if not isinstance(manifest["operation_id"],str) or not ID_RE.fullmatch(manifest["operation_id"]):
        raise ScopeError("INVALID_MANIFEST")
    if manifest_digest(manifest)!=auth.manifest_sha256:
        raise ScopeError("MANIFEST_DIGEST_MISMATCH")
    if not isinstance(manifest["roots"],list) or not manifest["roots"]:
        raise ScopeError("INVALID_ROOTS")
    roots=tuple(_absolute(x) for x in manifest["roots"])
    allowed=tuple(_absolute(str(x)) for x in auth.allowed_roots)
    if not allowed or {_key(x) for x in roots}!={_key(x) for x in allowed}:
        raise ScopeError("ROOT_AUTHORIZATION_MISMATCH")
    for p in roots:
        if {x.casefold() for x in p.parts}&{"onedrive","my drive"}:
            raise ScopeError("EXTERNAL_ROOT")
    entries=manifest["entries"]
    if not isinstance(entries,list) or not 1<=len(entries)<=MAX_BATCH:
        raise ScopeError("INVALID_BATCH_SIZE")
    ids,paths=set(),set()
    for e in entries:
        if not isinstance(e,dict) or set(e)!={"id","path","size","mtime_ns","file_id","sha256","activity"}:
            raise ScopeError("INVALID_ENTRY")
        if not isinstance(e["id"],str) or not ID_RE.fullmatch(e["id"]) or e["id"] in ids:
            raise ScopeError("DUPLICATE_OR_INVALID_ID")
        path=_scope_path(e["path"],roots)
        if _key(path) in paths:
            raise ScopeError("DUPLICATE_PATH")
        if e["activity"] not in {"INACTIVE_CONFIRMED","REVIEW"}:
            raise ScopeError("INVALID_ACTIVITY")
        if e["activity"]=="INACTIVE_CONFIRMED":
            if (not isinstance(e["size"],int) or isinstance(e["size"],bool) or e["size"]<0 or
                not isinstance(e["mtime_ns"],int) or isinstance(e["mtime_ns"],bool) or
                not isinstance(e["file_id"],str) or not re.fullmatch(r"[0-9a-f]{8}:[0-9a-f]{16}",e["file_id"]) or
                not isinstance(e["sha256"],str) or not HASH_RE.fullmatch(e["sha256"])):
                raise ScopeError("INVALID_IDENTITY")
        ids.add(e["id"]);paths.add(_key(path))
    return roots


def _guard_package(path,stream):
    if path.suffix.lower() not in PACKAGES:
        return
    try:
        with zipfile.ZipFile(stream) as z:
            items=z.infolist()
            if len(items)>5000 or sum(i.file_size for i in items)>32*1024*1024:
                raise ScopeError("PACKAGE_LIMIT")
            if any(i.filename.casefold().endswith(("vbaproject.bin","/auth.json","/.env","/credentials.json",".pem",".key")) for i in items):
                raise ScopeError("PACKAGE_SENSITIVE_REVIEW")
            if any(i.file_size>16*1024*1024 or
                   (i.compress_size and i.file_size/i.compress_size>200) for i in items):
                raise ScopeError("PACKAGE_LIMIT")
    except zipfile.BadZipFile as exc:
        raise ScopeError("UNSUPPORTED_BINARY") from exc
    finally:
        stream.seek(0)


def _sealed_fts(db,path,doc_id):
    """Exact UTF-8 content seal; compare FTS with writer's compressed source text."""
    row=db.execute("SELECT f.body,d.raw_gzip FROM documents d JOIN raw_fts f "
                   "ON f.rowid=d.id AND f.path=d.path COLLATE NOCASE "
                   "WHERE d.id=? AND d.path=? COLLATE NOCASE AND d.state='EXTRACTED'",
                   (doc_id,str(path))).fetchone()
    if not row or not isinstance(row[0],str) or not row[1]:
        raise ScopeError("FTS_SEAL_MISMATCH")
    body=row[0].encode("utf-8")
    if len(body)>MAX_BYTES:
        raise ScopeError("FTS_SEAL_MISMATCH")
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(row[1])) as gz:
            raw=gz.read(MAX_BYTES+1)
    except (OSError,EOFError,ValueError) as exc:
        raise ScopeError("FTS_SEAL_MISMATCH") from exc
    if raw!=body:
        raise ScopeError("FTS_SEAL_MISMATCH")
    if brain.scoped_sensitive_text(row[0]):
        raise ScopeError("SENSITIVE_REVIEW")
    return row[0],hashlib.sha256(body).hexdigest()


def _seal_evidence(auth,entry,snap,doc_id,fts_sha256):
    return json.dumps({"manifest":auth.manifest_sha256,"entry":entry["id"],
                       "file_id":snap["file_id"],"doc_id":doc_id,"fts_sha256":fts_sha256},
                      sort_keys=True,separators=(",",":"))


def verify_fts_receipt(db,path,entry,authorization,receipt):
    """Trusted caller must hold approved manifest, verified/pinned source and DB snapshot."""
    if (receipt.get("status") not in {"EXTRACTED_FTS","UNCHANGED"} or receipt.get("fts") is not True or
        receipt.get("id")!=entry["id"] or receipt.get("sha256")!=entry["sha256"] or
        not isinstance(receipt.get("fts_sha256"),str) or not HASH_RE.fullmatch(receipt["fts_sha256"]) or
        type(receipt.get("doc_id")) is not int or type(receipt.get("receipt_id")) is not int):
        raise ScopeError("INVALID_FTS_RECEIPT")
    doc=db.execute("SELECT sha256,state,size,modified FROM documents WHERE id=? AND path=? COLLATE NOCASE",
                   (receipt["doc_id"],str(path))).fetchone()
    if (not doc or doc[0]!=entry["sha256"] or doc[1]!="EXTRACTED" or doc[2]!=entry["size"] or
        doc[3] is None or abs(doc[3]-entry["mtime_ns"]/1e9)>.001):
        raise ScopeError("BRAIN_EVIDENCE_MISMATCH")
    body,digest=_sealed_fts(db,path,receipt["doc_id"])
    if digest!=receipt["fts_sha256"]:
        raise ScopeError("FTS_SEAL_MISMATCH")
    ev=_seal_evidence(authorization,entry,entry,receipt["doc_id"],digest)
    if not db.execute("SELECT 1 FROM agent_mutations WHERE id=? AND operation='index_metadata_fts' "
                      "AND target_path=? COLLATE NOCASE AND after_sha256=? AND evidence=? AND status='EXTRACTED'",
                      (receipt["receipt_id"],str(path),entry["sha256"],ev)).fetchone():
        raise ScopeError("INVALID_FTS_RECEIPT")
    return body


def _existing(db,path,digest,size,mtime_ns):
    d=db.execute("SELECT id,state,sha256,size,modified FROM documents WHERE path=? COLLATE NOCASE",(str(path),)).fetchone()
    if not d:
        return None
    if d["sha256"]!=digest:
        return {"status":"REVIEW_EXISTING_CHANGED","doc_id":d["id"]}
    has_fts=bool(db.execute("SELECT rowid FROM raw_fts WHERE rowid=? AND path=? COLLATE NOCASE",
                            (d["id"],str(path))).fetchone())
    if d["size"]!=size or d["modified"] is None or abs(float(d["modified"])-mtime_ns/1_000_000_000)>1.0:
        return {"status":"REVIEW_EXISTING_METADATA_DRIFT","doc_id":d["id"]}
    if has_fts != (d["state"]=="EXTRACTED"):
        return {"status":"REVIEW_EXISTING_INCONSISTENT","doc_id":d["id"]}
    if d["state"] not in {"EXTRACTED","EMPTY","SENSITIVE_REVIEW"}:
        return {"status":"REVIEW_EXISTING_STATE","doc_id":d["id"]}
    result={"status":"UNCHANGED","doc_id":d["id"],"fts":has_fts}
    if has_fts:
        _,result["fts_sha256"]=_sealed_fts(db,path,d["id"])
    return result


def _record_index(db,auth,entry,snap,status,evidence):
    cur=db.execute("INSERT INTO agent_mutations(ticket,agent_id,client_name,model,operation,target_path,"
                   "before_sha256,after_sha256,evidence,status,recorded_at,details) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (auth.ticket,auth.agent_id,"JardinZen-scoped",None,"index_metadata_fts",
                    entry["path"],snap["sha256"],snap["sha256"],evidence,status,brain._now(),
                    "source_read_only; embeddings=false; moves=false"))
    return cur.lastrowid


def run_manifest(manifest,authorization,*,dry_run=True,db_factory=None,stop_requested=None):
    """Bounded trusted-callable ingress; preview opens no database."""
    roots=_validate(manifest,authorization)
    if not dry_run and (not authorization.apply or db_factory is None or not callable(stop_requested)):
        raise ScopeError("APPLY_AUTHORIZATION_REQUIRED")
    results=[]
    for entry in manifest["entries"]:
        result={"id":entry["id"],"status":"ERROR"}
        if stop_requested is not None and stop_requested():
            result["status"]="STOPPED";results.append(result);continue
        if entry["activity"]!="INACTIVE_CONFIRMED":
            result["status"]="ACTIVE_REVIEW";results.append(result);continue
        path=_scope_path(entry["path"],roots)
        denied=_deny(path,roots)
        if denied:
            result["status"]=denied;results.append(result);continue
        if path.suffix.casefold() not in brain.TEXT_EXTS:
            result["status"]="METADATA_ONLY_UNSUPPORTED";results.append(result);continue
        try:
            with _pinned(path) as (stream,ident):
                snap=_snapshot(stream,ident)
                if any(snap[k]!=entry[k] for k in ("file_id","size","mtime_ns","sha256")):
                    raise ScopeError("CHANGED")
                _guard_package(path,stream)
                result["sha256"]=snap["sha256"]
                if dry_run:
                    result["status"]="READY_PREVIEW";results.append(result);continue
                if stop_requested():
                    raise ScopeError("STOPPED")
                db=db_factory()
                try:
                    db.execute("BEGIN IMMEDIATE")
                    if db.execute("SELECT 1 FROM jobs WHERE status IN ('running','draining_embeddings') LIMIT 1").fetchone():
                        raise ScopeError("GLOBAL_JOB_ACTIVE")
                    previous=_existing(db,path,snap["sha256"],snap["size"],snap["mtime_ns"])
                    if previous is not None:
                        if previous.get("fts") is True and previous["status"]=="UNCHANGED":
                            ev=_seal_evidence(authorization,entry,snap,previous["doc_id"],previous["fts_sha256"])
                            old=db.execute("SELECT id FROM agent_mutations WHERE operation='index_metadata_fts' "
                                           "AND target_path=? COLLATE NOCASE AND after_sha256=? AND evidence=? AND status='EXTRACTED'",
                                           (str(path),snap["sha256"],ev)).fetchone()
                            if stop_requested():
                                raise ScopeError("STOPPED")
                            previous["receipt_id"]=old[0] if old else _record_index(
                                db,authorization,entry,snap,"EXTRACTED",ev)
                            db.commit()
                        else:
                            db.rollback()
                        result.update(previous);results.append(result);continue
                    if stop_requested():
                        raise ScopeError("STOPPED")
                    state=brain._process_file_once(db,
                        (str(path),path.name,path.suffix.casefold(),snap["size"],snap["mtime_ns"]/1_000_000_000),
                        queue_embeddings=False,expected_sha256=snap["sha256"])
                    if state not in {"EXTRACTED","EMPTY","SENSITIVE_REVIEW"}:
                        db.rollback();result["status"]=state;results.append(result);continue
                    d=db.execute("SELECT id,sha256,state FROM documents WHERE path=? COLLATE NOCASE",
                                 (str(path),)).fetchone()
                    if not d or d["sha256"]!=snap["sha256"] or d["state"]!=state:
                        raise ScopeError("INDEX_VERIFICATION_FAILED")
                    has_fts=bool(db.execute("SELECT rowid FROM raw_fts WHERE rowid=? AND path=? COLLATE NOCASE",
                                            (d["id"],str(path))).fetchone())
                    if has_fts!=(state=="EXTRACTED") or db.execute(
                            "SELECT 1 FROM chunks WHERE doc_id=? LIMIT 1",(d["id"],)).fetchone():
                        raise ScopeError("INDEX_VERIFICATION_FAILED")
                    if stop_requested():
                        raise ScopeError("STOPPED")
                    fts_sha256=_sealed_fts(db,path,d["id"])[1] if has_fts else None
                    ev=_seal_evidence(authorization,entry,snap,d["id"],fts_sha256)
                    rid=_record_index(db,authorization,entry,snap,state,ev)
                    db.commit()
                    result.update(status="EXTRACTED_FTS" if has_fts else state,
                                  doc_id=d["id"],fts=has_fts,receipt_id=rid,fts_sha256=fts_sha256)
                except Exception:
                    db.rollback()
                    raise
                finally:
                    db.close()
        except ScopeError as exc:
            result["status"]=str(exc)
        except (OSError,ValueError,zipfile.BadZipFile):
            result["status"]="ERROR"
        except Exception:
            result["status"]="INDEX_ERROR" # no source content/path in exception output
        results.append(result)
    return {"operation_id":manifest["operation_id"],"manifest_sha256":authorization.manifest_sha256,
            "dry_run":dry_run,"mode":"metadata_fts_only","scope_count":len(manifest["entries"]),
            "status_counts":dict(Counter(r["status"] for r in results)),"items":results,
            "embeddings":False,"moves":False,"proposals":False,"inventory_reconciled":False}



def reconcile_inventory(manifest, authorization, brain_receipt, *, brain_db_factory,
                        inventory_db_factory, stop_requested):
    """Second recoverable stage; only exact FTS evidence, never a file mutation.

    The trusted caller supplies both DB factories and the original authorization.
    Brain receipt is independently validated in SQLite; caller lacks authority
    to expand the manifest. Inventory commit and Brain ledger commit are separate:
    a crash between them is recovered by revalidating source and exact row.
    """
    import inventario
    roots = _validate(manifest, authorization)
    if not authorization.apply or not callable(stop_requested):
        raise ScopeError("APPLY_AUTHORIZATION_REQUIRED")
    expected = {"operation_id": manifest["operation_id"],
                "manifest_sha256": authorization.manifest_sha256,
                "dry_run": False, "mode": "metadata_fts_only",
                "scope_count": len(manifest["entries"]),
                "embeddings": False, "moves": False, "proposals": False}
    if not isinstance(brain_receipt, dict) or any(brain_receipt.get(k) != v for k,v in expected.items()):
        raise ScopeError("INVALID_BRAIN_RECEIPT")
    rows = brain_receipt.get("items")
    if not isinstance(rows,list) or len(rows)!=len(manifest["entries"]):
        raise ScopeError("INVALID_BRAIN_RECEIPT")
    by_id = {r["id"]:r for r in rows if isinstance(r,dict) and "id" in r}
    if set(by_id)!={e["id"] for e in manifest["entries"]}:
        raise ScopeError("INVALID_BRAIN_RECEIPT")
    results=[]
    for entry in manifest["entries"]:
        result={"id":entry["id"],"inventory_status":"NOT_ELIGIBLE"}
        prior=by_id[entry["id"]]
        if stop_requested():
            result["inventory_status"]="STOPPED"
        elif (entry["activity"]=="INACTIVE_CONFIRMED" and
              prior.get("status") in {"EXTRACTED_FTS","UNCHANGED"} and prior.get("fts") is True and
              prior.get("sha256")==entry["sha256"] and
              isinstance(prior.get("doc_id"),int) and not isinstance(prior.get("doc_id"),bool)):
            try:
                path=_scope_path(entry["path"],roots)
                denied=_deny(path,roots)
                if denied:
                    raise ScopeError(denied)
                with _pinned(path) as (stream,ident):
                    snap=_snapshot(stream,ident)
                    if any(snap[k]!=entry[k] for k in ("file_id","size","mtime_ns","sha256")):
                        raise ScopeError("CHANGED")
                    bdb=brain_db_factory()
                    try:
                        bdb.execute("BEGIN IMMEDIATE")
                        if bdb.execute("SELECT 1 FROM jobs WHERE status IN ('running','draining_embeddings') LIMIT 1").fetchone():
                            raise ScopeError("GLOBAL_JOB_ACTIVE")
                        doc=bdb.execute("SELECT id,sha256,state,size,modified FROM documents WHERE path=? COLLATE NOCASE",
                                        (str(path),)).fetchone()
                        if (not doc or doc["id"]!=prior["doc_id"] or doc["sha256"]!=snap["sha256"] or
                            doc["state"]!="EXTRACTED" or doc["size"]!=snap["size"] or doc["modified"] is None or
                            abs(doc["modified"]-snap["mtime_ns"]/1e9)>.001 or
                            not bdb.execute("SELECT 1 FROM raw_fts WHERE rowid=? AND path=? COLLATE NOCASE",
                                            (doc["id"],str(path))).fetchone()):
                            raise ScopeError("BRAIN_EVIDENCE_MISMATCH")
                        verify_fts_receipt(bdb,path,entry,authorization,prior)
                        if stop_requested():
                            raise ScopeError("STOPPED")
                        idb=inventory_db_factory()
                        try:
                            status=inventario.record_scoped_file(idb,path=path,snapshot=snap,
                                      stat_info=os.fstat(stream.fileno()),stop_requested=stop_requested)
                        finally:
                            idb.close()
                        result["inventory_status"]=status
                        if status in {"INVENTORY_RECORDED","INVENTORY_UNCHANGED"}:
                            result.update(sha256=snap["sha256"],doc_id=doc["id"],fts_sha256=prior["fts_sha256"])
                            ev=json.dumps({"manifest":authorization.manifest_sha256,"entry":entry["id"],
                                           "file_id":snap["file_id"],"doc_id":doc["id"],"fts_sha256":prior["fts_sha256"]},
                                          sort_keys=True,separators=(",",":"))
                            old=bdb.execute("SELECT id FROM agent_mutations WHERE operation='inventory_metadata_verified'"
                                            " AND target_path=? COLLATE NOCASE AND after_sha256=? AND evidence=?",
                                            (str(path),snap["sha256"],ev)).fetchone()
                            if old:
                                rid=old[0]
                            else:
                                cur=bdb.execute("INSERT INTO agent_mutations(ticket,agent_id,client_name,model,operation,"
                                    "target_path,before_sha256,after_sha256,evidence,status,recorded_at,details) "
                                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                                    (authorization.ticket,authorization.agent_id,"JardinZen-scoped",None,
                                     "inventory_metadata_verified",str(path),snap["sha256"],snap["sha256"],
                                     ev,"VERIFIED",brain._now(),"separate_inventory_commit; source_read_only"))
                                rid=cur.lastrowid
                            bdb.commit()
                            result["inventory_receipt_id"]=rid
                        else:
                            bdb.rollback()
                    except BaseException:
                        bdb.rollback()
                        if result["inventory_status"] in {"INVENTORY_RECORDED","INVENTORY_UNCHANGED"}:
                            result["inventory_status"]="INVENTORY_COMMITTED_RECEIPT_PENDING"
                        raise
                    finally:
                        bdb.close()
            except ScopeError as exc:
                result["inventory_status"]=str(exc)
            except Exception:
                if result["inventory_status"]!="INVENTORY_COMMITTED_RECEIPT_PENDING":
                    result["inventory_status"]="INVENTORY_ERROR"
        results.append(result)
    verified={"INVENTORY_RECORDED","INVENTORY_UNCHANGED"}
    return {"operation_id":manifest["operation_id"],"manifest_sha256":authorization.manifest_sha256,
            "scope_count":len(results),"items":results,"status_counts":dict(Counter(r["inventory_status"] for r in results)),
            "inventory_reconciled":all(r["inventory_status"] in verified for r in results),
            "atomic_across_databases":False,"moves":False,"embeddings":False,"proposals":False}


def main():
    parser=argparse.ArgumentParser(description="Dry-run scoped Brain manifest (no index writes).")
    parser.add_argument("manifest")
    parser.add_argument("--digest",required=True)
    parser.add_argument("--root",action="append",required=True)
    parser.add_argument("--ticket",required=True)
    args=parser.parse_args()
    manifest_path=_absolute(args.manifest)
    if manifest_path.suffix.lower()!=".json" or _deny(manifest_path):
        parser.error("manifest path not admitted")
    with _pinned(manifest_path) as (stream,_):
        if os.fstat(stream.fileno()).st_size>256*1024:
            parser.error("manifest too large")
        payload=stream.read(256*1024+1).decode("utf-8")
    if len(payload)>256*1024:
        parser.error("manifest too large")
    auth=ScopeAuthorization(args.digest,tuple(args.root),args.ticket,"operator-preview")
    print(json.dumps(run_manifest(json.loads(payload),auth),ensure_ascii=False))


if __name__=="__main__":
    main()
