"""HH-01 Cache A contract. Local-only; no retrieval engine, provider or Trace advancement.

The caller owns the existing durable checkpoint transaction and coherent
authority generation. Submitted verifier callbacks are only evidence filters;
they cannot certify a current joint authorization. This module never writes
storage, returns READY, or authorizes a stage. The actual host must bind its live
principal, policy, source attestation and fresh time in one transaction guard
through an atomic compare-and-commit. No such host is installed by this module.
"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import json
import math
import re

class CacheARejected(ValueError):
    """A missing, stale, foreign or unverified prerequisite."""

def _require(value, reason):
    if not value:
        raise CacheARejected(reason)

def _sha(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None

def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")

def digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()

def _id(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and value == value.strip() and all(ord(c) >= 32 and ord(c) != 127 for c in value)

def _num(value):
    return type(value) in (int, float) and math.isfinite(value)

def _freeze(value):
    return json.loads(_canonical(value))

@dataclass(frozen=True)
class CacheABounds:
    max_items: int = 64
    max_bytes: int = 1_048_576
    max_tokens: int = 32768
    max_seconds: float = 15.0
    ttl_seconds: float = 900.0

    def validate(self):
        for value, maximum in ((self.max_items, 64), (self.max_bytes, 4_194_304), (self.max_tokens, 65536)):
            _require(type(value) is int and 0 < value <= maximum, "INVALID_BOUNDS")
        for value, maximum in ((self.max_seconds, 60), (self.ttl_seconds, 3600)):
            _require(_num(value) and 0 < value <= maximum, "INVALID_BOUNDS")

@dataclass(frozen=True)
class CacheAScope:
    run_id: str
    revision: str
    principal: str
    policy_sha256: str
    scope_sha256: str
    checkpoint_id: str

    def material(self):
        _require(all(_id(x) for x in (self.run_id, self.revision, self.principal, self.checkpoint_id))
                 and _sha(self.policy_sha256) and _sha(self.scope_sha256), "INVALID_SCOPE")
        return dict(self.__dict__)

SOURCE_KEYS = {"source_id","version","sha256","classification","locator","methods"}
RECEIPT_KEYS = {"source_id","version","document_sha256","classification","method","scope_sha256",
                "run_id","revision","policy_sha256","principal","scout_id","researcher_id","attestation_id",
                "outcome","fragments","doubts","contradictions","observed_at","issued_at","expires_at",
                "token_count","elapsed_seconds","receipt_sha256"}
MANIFEST_KEYS = {"scope","sources","scout_id","researcher_id","issued_at","expires_at","authorization_id"}
FRAGMENT_KEYS = {"fragment_id","text","sha256"}
OUTCOMES = {"FOUND","NO_MATCH","UNAVAILABLE"}
METHODS = {"lexical","vector"}

def _manifest(manifest, scope, bounds, now):
    _require(isinstance(manifest, dict) and set(manifest) == MANIFEST_KEYS, "INVALID_MANIFEST")
    _require(manifest["scope"] == scope.material(), "FOREIGN_SCOPE")
    _require(all(_id(manifest[k]) for k in ("scout_id","researcher_id","authorization_id")) and
             manifest["scout_id"] != manifest["researcher_id"], "INDEPENDENT_RESEARCHER_REQUIRED")
    start, end = manifest["issued_at"], manifest["expires_at"]
    _require(_num(now) and _num(start) and _num(end) and start <= now < end and end-start <= bounds.ttl_seconds, "EXPIRED_MANIFEST")
    sources = manifest["sources"]
    _require(isinstance(sources, list) and 0 < len(sources) <= bounds.max_items, "INVALID_SOURCES")
    seen = set()
    for source in sources:
        _require(isinstance(source, dict) and set(source) == SOURCE_KEYS, "INVALID_SOURCE")
        _require(all(_id(source[k]) for k in ("source_id","version","locator")) and _sha(source["sha256"])
                 and source["classification"] in ("PRIVATE_LOCAL","PUBLIC_VERIFIED"), "INVALID_SOURCE")
        methods = source["methods"]
        _require(isinstance(methods,list) and 0 < len(methods) <= 2 and all(isinstance(x,str) and x in METHODS for x in methods)
                 and len(set(methods)) == len(methods), "INVALID_METHOD")
        _require(source["source_id"] not in seen, "DUPLICATE_SOURCE")
        seen.add(source["source_id"])
    return {x["source_id"]:x for x in sources}

def prepare_metaprompt(scope, manifest, bounds, *, authority, now):
    """No paths/content leave this boundary: a local-only, allowlisted source plan.

    authority is a trusted immutable snapshot verifier, not model output. It
    must also enforce canonical paths/aliases/exclusions before source lookup.
    """
    bounds.validate()
    manifest = _freeze(manifest)
    sources = _manifest(manifest, scope, bounds, now)
    _require(callable(authority) and authority(_freeze(manifest)) is True, "AUTHORITY_REQUIRED")
    return {"scope":scope.material(),"manifest_sha256":digest(manifest),"destination":"LOCAL_ONLY",
            "source_ids":list(sources),"scout_id":manifest["scout_id"],"researcher_id":manifest["researcher_id"],
            "instruction":"Investigate only these authorized sources; report evidence, doubts, contradictions and unavailable sources without extrapolation."}

def seal_cache_a(scope, manifest, bounds, receipts, *, authority, verify_receipt, now):
    """Seal local evidence for the caller's existing atomic checkpoint.

    The input receipts come only from a registered scoped retrieval adapter.
    Receipt hashes detect corruption, not authority. Source fragments may
    remain private; this API has no external dispatch or egress.
    """
    bounds.validate()
    manifest = _freeze(manifest)
    sources = _manifest(manifest, scope, bounds, now)
    _require(callable(authority) and callable(verify_receipt) and authority(_freeze(manifest)) is True, "AUTHORITY_REQUIRED")
    _require(isinstance(receipts,list) and len(receipts)<=bounds.max_items, "INVALID_RECEIPTS")
    records=[]; seen=set(); attestations=set(); fragment_ids=set()
    total_tokens=0; total_seconds=0.0; total_fragments=0
    for record in receipts:
        record = _freeze(record)
        _require(isinstance(record,dict) and set(record)==RECEIPT_KEYS, "INVALID_RECEIPT")
        sid=record["source_id"]
        _require(isinstance(sid,str) and sid in sources, "SOURCE_NOT_ALLOWLISTED")
        source=sources[sid]
        _require(record["version"]==source["version"] and record["document_sha256"]==source["sha256"]
                 and record["classification"]==source["classification"] and record["method"] in source["methods"], "SOURCE_DRIFT")
        pair=(sid,record["method"])
        _require(pair not in seen, "DUPLICATE_SOURCE_METHOD")
        seen.add(pair)
        for key in ("run_id","revision","principal","policy_sha256","scope_sha256"):
            _require(record[key]==scope.material()[key], "FOREIGN_SCOPE")
        _require(record["scout_id"]==manifest["scout_id"] and record["researcher_id"]==manifest["researcher_id"]
                 and _id(record["attestation_id"]) and record["attestation_id"] not in attestations, "INVALID_PROVENANCE")
        attestations.add(record["attestation_id"])
        observed, issued, expiry = (record[k] for k in ("observed_at","issued_at","expires_at"))
        _require(all(_num(x) for x in (observed,issued,expiry)) and manifest["issued_at"]<=observed<=issued<=now<expiry<=manifest["expires_at"], "EXPIRED_EVIDENCE")
        _require(record["outcome"] in OUTCOMES, "INVALID_OUTCOME")
        fragments=record["fragments"]
        _require(isinstance(fragments,list) and (bool(fragments)==(record["outcome"]=="FOUND")), "AMBIGUOUS_NEGATIVE")
        for fragment in fragments:
            _require(isinstance(fragment,dict) and set(fragment)==FRAGMENT_KEYS and _id(fragment["fragment_id"])
                     and isinstance(fragment["text"],str) and fragment["text"].strip() and _sha(fragment["sha256"])
                     and hashlib.sha256(fragment["text"].encode("utf-8")).hexdigest()==fragment["sha256"], "FRAGMENT_HASH_MISMATCH")
            key=(sid,record["method"],fragment["fragment_id"])
            _require(key not in fragment_ids, "DUPLICATE_FRAGMENT")
            fragment_ids.add(key)
        for field in ("doubts","contradictions"):
            _require(isinstance(record[field],list) and len(record[field])<=bounds.max_items and all(_id(v) for v in record[field]), "INVALID_FINDINGS")
        count, elapsed=record["token_count"], record["elapsed_seconds"]
        _require(type(count) is int and 0<=count<=bounds.max_tokens and _num(elapsed) and 0<=elapsed<=bounds.max_seconds,
                 "INVALID_ATTESTED_COST")
        total_tokens+=count; total_seconds+=elapsed; total_fragments+=len(fragments)
        _require(total_tokens<=bounds.max_tokens and total_seconds<=bounds.max_seconds and total_fragments<=bounds.max_items, "CACHE_LIMIT")
        _require(_sha(record["receipt_sha256"]) and record["receipt_sha256"]==digest({k:v for k,v in record.items() if k!="receipt_sha256"}), "RECEIPT_HASH_MISMATCH")
        _require(verify_receipt(_freeze(manifest), _freeze(source), _freeze(record)) is True, "RETRIEVAL_ATTESTATION_REQUIRED")
        records.append(record)
    # Each declared source/method pair must produce a positive or explicit
    # negative receipt. Same-source lexical + vector are independent rows.
    records.sort(key=lambda item:(item["source_id"],item["method"]))
    declared={(sid,method) for sid,src in sources.items() for method in src["methods"]}
    missing=sorted(declared-seen)
    unavailable=sorted((r["source_id"],r["method"]) for r in records if r["outcome"]=="UNAVAILABLE")
    coverage={r["method"] for r in records if r["outcome"] in ("FOUND","NO_MATCH")}
    lex_vector_coverage=coverage==METHODS
    disposition=("INCOMPLETE_MISSING_OR_UNAVAILABLE" if missing or unavailable else
                 "INCOMPLETE_LEXICAL_AND_VECTOR_REQUIRED" if not lex_vector_coverage else
                 "COMPLETE_EVIDENCE_CANDIDATE")
    # No independent callbacks (even exact True) can prove synchronized live
    # authority after the last read. Preserve candidate only, never READY.
    packet={"version":1,"tier":"A","destination":"LOCAL_ONLY","scope":scope.material(),
            "manifest_sha256":digest(manifest),"bounds":dict(bounds.__dict__),"records":records,
            "missing_source_methods":[list(x) for x in missing],
            "unavailable_source_methods":[list(x) for x in unavailable],
            "status":"HOLD_AWAITING_ATOMIC_CHECKPOINT","evidence_disposition":disposition,
            "lexical_vector_evidence_present":lex_vector_coverage,
            "authority_current":False,"checkpoint_persisted":False,
            "stage_advanced":False,"external_egress":False}
    sealed=packet|{"checkpoint_sha256":digest(packet)}
    _require(len(_canonical(sealed))<=bounds.max_bytes, "CACHE_BYTE_LIMIT")
    return sealed

def reconcile_checkpoint(scope, candidate, prior, *, manifest, bounds, authority, verify_receipt, now):
    """Compare candidate material only; caller must not treat it as persistence.

    A real host must revalidate live scope, authority and attestation generation
    with fresh time inside a coherent transaction guard covering the commit.
    This comparison has no such host, no writes and no effects.
    """
    _require(isinstance(candidate,dict), "INVALID_CHECKPOINT")
    expected=seal_cache_a(scope,manifest,bounds,candidate.get("records"),authority=authority,verify_receipt=verify_receipt,now=now)
    _require(candidate==expected,"CHECKPOINT_MISMATCH")
    if prior is None:
        return "HOST_ATOMIC_COMMIT_REQUIRED"
    _require(prior==expected, "CHECKPOINT_CONFLICT")
    return "MATCHING_CANDIDATE_NO_REPLAY"
