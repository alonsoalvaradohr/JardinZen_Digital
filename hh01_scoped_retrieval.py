"""Scoped local ranking over the existing Brain schema, not a search engine.

Only registered owner-approved snapshot rows enter the queries. No indexing,
global FTS/KNN, filesystem, provider, network, database write, or stage advance.
The host must serialize its real authorization generation and durable Cache A
checkpoint separately. These are unsigned, local-only candidate findings.
"""
from __future__ import annotations
import hashlib
import math
import re
import sqlite3
import struct
from pathlib import Path, PurePosixPath, PureWindowsPath
import os
from contextlib import closing
from hh01_cache_a import CacheAScope, CacheARejected, digest

MAX_DOCUMENTS=32
MAX_CHUNKS=128
MAX_BYTES=1_048_576
MAX_BODY=16384
DIM=1024
EMBED_BYTES=DIM*4
MODEL="qwen3-embedding:0.6b"  # Existing public brain.EMBED_MODEL.
DISTANCE_LIMIT=.65           # Existing Brain semantic threshold.
MANIFEST_KEYS={"scope","authorization_id","database_path","database_identity","model","model_revision","issued_at","expires_at","documents"}
DOCUMENT_KEYS={"source_id","doc_id","path","sha256","indexed_at","parser","classification","chunks"}
CHUNK_KEYS={"chunk_id","chunk_ix","body_sha256","model","state","embedding_sha256","embedding_model_revision","embedding_proof_id"}
VECTOR_KEYS={"scope","query_sha256","model","model_revision","dimension","embedding_sha256","issued_at","expires_at","issuer_proof_id"}

def _require(ok,reason):
    if not ok:raise CacheARejected(reason)

def _sha(s):return isinstance(s,str) and re.fullmatch(r"[0-9a-f]{64}",s) is not None

def _id(s):return isinstance(s,str) and 0<len(s)<=256 and s==s.strip() and all(ord(c)>=32 and ord(c)!=127 for c in s)

def _int(v):return type(v) is int and 0<v<2**63

def _num(v):return type(v) in (int,float) and math.isfinite(v)

def _hash(b):return hashlib.sha256(b).hexdigest()

def _safe_path(value):
    """Reject ambiguous strings before SQL. Physical identities/aliases are
    authenticated by the host, not inferred from this database path label."""
    if not isinstance(value,str) or not 0<len(value)<=1024 or value!=value.strip() or any(ord(c)<32 or ord(c)==127 for c in value):return False
    if value.startswith(("\\\\","//")) or ("\\" in value and "/" in value):return False
    if "\\" in value:
        if not re.match(r"^[A-Za-z]:\\",value) or ":" in value[2:]:return False
        parts=value[3:].split("\\")
        absolute=PureWindowsPath(value).is_absolute()
    else:
        if not value.startswith("/") or ":" in value:return False
        parts=value[1:].split("/")
        absolute=PurePosixPath(value).is_absolute()
    return absolute and all(x not in ("",".","..") and x==x.strip() and not x.endswith(".") for x in parts)

def _manifest(scope,manifest,now):
    _require(isinstance(manifest,dict) and set(manifest)==MANIFEST_KEYS and manifest["scope"]==scope.material(),"FOREIGN_SCOPE")
    _require(_id(manifest["authorization_id"]) and manifest["model"]==MODEL and _sha(manifest["model_revision"]),"INVALID_MODEL")
    ident=manifest["database_identity"]
    _require(_safe_path(manifest["database_path"]) and isinstance(ident,list) and len(ident)==2 and all(type(x) is int and x>=0 for x in ident) and ident[1]>0,"INVALID_DATABASE_IDENTITY")
    i,e=manifest["issued_at"],manifest["expires_at"]
    _require(all(_num(x) for x in (i,e,now)) and i<=now<e and e-i<=3600,"EXPIRED_SCOPE")
    docs=manifest["documents"]
    _require(isinstance(docs,list) and 0<len(docs)<=MAX_DOCUMENTS,"INVALID_DOCUMENTS")
    ids=set(); paths=set(); srcs=set(); chunks=set()
    for doc in docs:
        _require(isinstance(doc,dict) and set(doc)==DOCUMENT_KEYS and _int(doc["doc_id"]) and _safe_path(doc["path"])
                 and all(_id(doc[k]) for k in ("source_id","indexed_at","parser")) and _sha(doc["sha256"])
                 and doc["classification"] in ("PRIVATE_LOCAL","PUBLIC_VERIFIED"),"INVALID_DOCUMENT")
        key=doc["path"].casefold()
        _require(doc["doc_id"] not in ids and key not in paths and doc["source_id"] not in srcs,"DUPLICATE_DOCUMENT")
        ids.add(doc["doc_id"]); paths.add(key); srcs.add(doc["source_id"])
        cs=doc["chunks"]
        _require(isinstance(cs,list) and 0<len(cs)<=MAX_CHUNKS,"INVALID_CHUNKS")
        indices=set()
        for ck in cs:
            _require(isinstance(ck,dict) and set(ck)==CHUNK_KEYS and _int(ck["chunk_id"])
                     and type(ck["chunk_ix"]) is int and 0<=ck["chunk_ix"]<2**31
                     and _sha(ck["body_sha256"]),"INVALID_CHUNK")
            _require(ck["chunk_id"] not in chunks and ck["chunk_ix"] not in indices,"DUPLICATE_CHUNK")
            chunks.add(ck["chunk_id"]); indices.add(ck["chunk_ix"])
            if ck["state"]=="embedded":
                _require(ck["model"]==MODEL and _sha(ck["embedding_sha256"]) and ck["embedding_model_revision"]==manifest["model_revision"] and _id(ck["embedding_proof_id"]),"INVALID_CHUNK_MODEL_PROVENANCE")
            else:
                _require(ck["state"]=="pending" and ck["model"] is None and ck["embedding_sha256"] is None and ck["embedding_model_revision"] is None and ck["embedding_proof_id"] is None,"INVALID_CHUNK_STATE")
    _require(len(chunks)<=MAX_CHUNKS,"CHUNK_LIMIT")

def _vector(scope,manifest,query_sha,query_vector,vector_receipt,verify_vector,now):
    """Actual packed vector and registered model/provenance verification only.
    No authenticated vector means unavailable, never negative search evidence."""
    if query_vector is None or vector_receipt is None or not callable(verify_vector):return None
    try:
        r=vector_receipt
        if (not isinstance(query_vector,bytes) or len(query_vector)!=EMBED_BYTES or not isinstance(r,dict) or set(r)!=VECTOR_KEYS
            or r["scope"]!=scope.material() or r["query_sha256"]!=query_sha or r["model"]!=manifest["model"]
            or r["model_revision"]!=manifest["model_revision"] or type(r["dimension"]) is not int or r["dimension"]!=DIM
            or r["embedding_sha256"]!=_hash(query_vector) or not _id(r["issuer_proof_id"])
            or not all(_num(r[k]) for k in ("issued_at","expires_at"))
            or not manifest["issued_at"]<=r["issued_at"]<=now<r["expires_at"]<=manifest["expires_at"]):return None
        v=struct.unpack("<1024f",query_vector)
        if not all(math.isfinite(x) for x in v) or not any(v):return None
        # Give the verifier immutable bytes and a fresh copy of metadata.
        if verify_vector(dict(r)|{"scope":dict(r["scope"])},query_vector) is not True:return None
        return v
    except (ValueError,TypeError,KeyError,struct.error):return None

def _terms(text):return set(re.findall(r"[\w-]{2,}",text.casefold()))

def _database_path(manifest):
    """Existing local database only, no URI from an untrusted caller."""
    p=Path(manifest["database_path"])
    _require(p.is_absolute() and not p.is_symlink() and p.is_file(),"INVALID_DATABASE_PATH")
    resolved=p.resolve(strict=True)
    _require(os.path.normcase(str(resolved))==os.path.normcase(str(p)),"DATABASE_ALIAS")
    st=p.stat(follow_symlinks=False)
    _require([st.st_dev,st.st_ino]==manifest["database_identity"],"DATABASE_IDENTITY_CHANGED")
    if getattr(st,"st_file_attributes",0)&0x400:raise CacheARejected("DATABASE_REPARSE_POINT")
    return resolved

def _authorizer(action,arg1,arg2,db,source):
    if action==sqlite3.SQLITE_SELECT:return sqlite3.SQLITE_OK
    if action==sqlite3.SQLITE_READ and db=="main" and arg1 in ("documents","chunks"):return sqlite3.SQLITE_OK
    if action==sqlite3.SQLITE_FUNCTION and arg2 in ("length","count"):return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY

def retrieve_scoped(scope:CacheAScope,manifest,query,*,verify_manifest,path_allowed,sensitive_patterns,
                    query_vector=None,vector_receipt=None,verify_vector=None,now):
    """Own one private read-only Brain snapshot after every registered callback.

    The host binds database identity, scope and source/model attestations in
    its verified manifest. The caller may not lend a mutable SQLite handle.
    All callbacks run before opening the connection. During the private read
    only immutable compiled patterns from the existing Brain policy are used;
    authorization/checkpoint coherence remains the real host's responsibility.
    """
    _require(isinstance(query,str) and 0<len(query.encode("utf-8"))<=2048 and query.strip(),"INVALID_QUERY")
    _require(callable(verify_manifest) and callable(path_allowed) and isinstance(sensitive_patterns,tuple)
             and 0<len(sensitive_patterns)<=16 and all(type(p) is re.Pattern and isinstance(p.pattern,str) for p in sensitive_patterns),"REGISTERED_POLICY_REQUIRED")
    import copy
    manifest=copy.deepcopy(manifest);_manifest(scope,manifest,now)
    _require(not any(p.search(query) for p in sensitive_patterns),"QUERY_EXCLUDED")
    query_sha=_hash(query.encode("utf-8")); terms=_terms(query)
    _require(bool(terms),"NO_LEXICAL_TERMS")
    for doc in manifest["documents"]:
        _require(path_allowed(doc["path"]) is True,"PATH_EXCLUDED")
    vector=_vector(scope,manifest,query_sha,query_vector,vector_receipt,verify_vector,now)
    # Authority is read last before opening; no arbitrary callback receives
    # the owned connection or private body material.
    _require(verify_manifest(copy.deepcopy(manifest)) is True,"OWNER_SCOPE_REQUIRED")
    path=_database_path(manifest)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=2.0)) as con:
        con.row_factory=sqlite3.Row
        con.execute("PRAGMA query_only=ON")
        con.execute("BEGIN")
        _require(con.in_transaction and con.execute("PRAGMA query_only").fetchone()[0]==1,"READ_ONLY_SNAPSHOT_REQUIRED")
        con.set_authorizer(_authorizer)
        result=_read_snapshot(con,scope,manifest,terms,query_sha,vector,sensitive_patterns)
        _require(con.in_transaction and _database_path(manifest)==path,"SNAPSHOT_CHANGED")
        return result

def _read_snapshot(con,scope,manifest,terms,query_sha,vector,sensitive_patterns):
    rows_by_source={}; total=0
    for doc in manifest["documents"]:
        # First validate exact metadata identity before selecting content.
        meta=con.execute("SELECT id,path,sha256,indexed_at,parser,state FROM documents WHERE id=? AND path=? COLLATE BINARY",
                         (doc["doc_id"],doc["path"])).fetchone()
        _require(meta is not None and meta["sha256"]==doc["sha256"] and meta["indexed_at"]==doc["indexed_at"]
                 and meta["parser"]==doc["parser"] and meta["state"]=="EXTRACTED","STALE_OR_EXCLUDED_DOCUMENT")
        # Exact declared chunk coverage required for NO_MATCH; no outside bodies
        # are fetched. Count is scoped by authorized doc_id only.
        count=con.execute("SELECT count(*) FROM chunks WHERE doc_id=?",(doc["doc_id"],)).fetchone()[0]
        _require(count==len(doc["chunks"]),"INCOMPLETE_DOCUMENT_SNAPSHOT")
        findings=[]
        for ck in doc["chunks"]:
            cm=con.execute("""SELECT id,chunk_ix,state,model,length(CAST(body AS BLOB)) AS body_bytes,
                              length(embedding) AS embed_bytes FROM chunks WHERE id=? AND doc_id=?""",
                           (ck["chunk_id"],doc["doc_id"])).fetchone()
            _require(cm is not None and cm["chunk_ix"]==ck["chunk_ix"] and cm["state"]==ck["state"]
                     and cm["model"]==ck["model"] and type(cm["body_bytes"]) is int and 0<cm["body_bytes"]<=MAX_BODY,
                     "STALE_CHUNK_METADATA")
            _require((cm["embed_bytes"]==EMBED_BYTES) if ck["state"]=="embedded" else cm["embed_bytes"] is None,"STALE_EMBEDDING_METADATA")
            total+=cm["body_bytes"]+(cm["embed_bytes"] or 0)
            _require(total<=MAX_BYTES,"SCOPED_BYTES_LIMIT")
            row=con.execute("SELECT body,embedding FROM chunks WHERE id=? AND doc_id=?",(ck["chunk_id"],doc["doc_id"])).fetchone()
            _require(row is not None and isinstance(row["body"],str),"MISSING_CHUNK")
            body=row["body"]; raw=body.encode("utf-8")
            _require(len(raw)==cm["body_bytes"] and _hash(raw)==ck["body_sha256"],"STALE_CHUNK_BODY")
            _require(not any(p.search(body) for p in sensitive_patterns),"CONTENT_EXCLUDED")
            emb=None
            if ck["state"]=="embedded":
                packed=row["embedding"]
                _require(isinstance(packed,bytes) and _hash(packed)==ck["embedding_sha256"],"STALE_EMBEDDING")
                emb=struct.unpack("<1024f",packed)
                _require(all(math.isfinite(x) for x in emb) and any(emb),"INVALID_EMBEDDING")
            findings.append((ck,body,emb))
        rows_by_source[doc["source_id"]]=findings
    # Rank only after every allowed row has passed provenance, path, integrity
    # and sensitivity. No global statistics or nearest-neighbour corpus.
    records=[]
    for doc in manifest["documents"]:
        rows=rows_by_source[doc["source_id"]];lex=[];sem=[]
        for ck,body,emb in rows:
            score=len(terms & _terms(body))
            f={"fragment_id":str(ck["chunk_id"]),"text":body,"sha256":ck["body_sha256"]}
            if score:lex.append((score,ck["chunk_id"],f))
            if vector is not None and emb is not None:
                distance=math.sqrt(math.fsum((a-b)**2 for a,b in zip(vector,emb)))
                if distance<=DISTANCE_LIMIT:sem.append((distance,ck["chunk_id"],f))
        lex.sort(key=lambda x:(-x[0],x[1]));sem.sort(key=lambda x:(x[0],x[1]))
        def candidate(method, ranked, unavailable=False):
            return {"source_id":doc["source_id"],"version":doc["indexed_at"],"document_sha256":doc["sha256"],
                    "classification":doc["classification"],"method":method,"query_sha256":query_sha,
                    "outcome":"UNAVAILABLE" if unavailable else "FOUND" if ranked else "NO_MATCH",
                    "fragments":[] if unavailable else [x[2] for x in ranked]}
        records.append(candidate("lexical",lex))
        # A partial embedding set cannot establish a vector negative.
        records.append(candidate("vector",sem,vector is None or any(x[2] is None for x in rows)))
    return {"status":"HOLD_AWAITING_ATOMIC_CHECKPOINT","scope":scope.material(),"source_manifest_sha256":digest(manifest),
            "query_sha256":query_sha,"destination":"LOCAL_ONLY","records":records,
            "authority_current":False,"checkpoint_persisted":False,"stage_advanced":False,"external_egress":False}
