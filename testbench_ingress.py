"""Local typed, read-only testbench ingress. No global data or Hard bypass."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
import uuid

RUNNER_SHA="30423aa31e64548e973685c4771a57e58e938abf3565d4b7729704f7f2c6e941"
TESTBENCH_SHA="addaca418dad26b0e9042e1d13131014c06b5149b6c1d4de78597ba343678f6f"
PATCH_SHA="4e250bc35b976915295968217df049c5d9a127807dee6237079fa240d9a9147e"
CANDIDATE_SHA="b67042ac919cd909a4872aedb31db8092a95e09e0af768f45c614a6e4a165d05"
BRAIN_SHA="2832caaa29d463cb698fe564404981807e1f898b329964cc3d9d535d453729da"
SCOPED_SHA="454cfa4e1d11e80cc68fa5747a658603e5b138432a572998a83cf481b344bdf9"
FIXTURE_SHA="f886a64f93fbf756a2ec3b5aa9d7aa6bbe635f4c0bb717840783be4c6d8ff16b"
FIXTURE_ID="synthetic-routing-v1-20261227"


class BenchmarkIngress:
    def __init__(self, repo: Path):
        self.repo=repo
        self.root=repo.parent/"BRUJULA_WORKTREES"/"reportes"/"TESTBENCH-BRUJULA"
        self._lock=threading.Lock()
        self._cap=None
        self._expires=0.0
        self._running=False

    def issue(self):
        with self._lock:
            if self._running:return {"status":"busy"},409
            self._cap=secrets.token_urlsafe(32); self._expires=time.monotonic()+60
            return {"status":"ok","capability":self._cap,"fixture_id":FIXTURE_ID,"ttl_seconds":60},200

    def submit(self,payload,capability):
        if not isinstance(payload,dict) or set(payload)!={"fixture_id"} or payload["fixture_id"]!=FIXTURE_ID:
            return {"status":"blocked","reason":"fixture_not_allowlisted"},400
        if not isinstance(capability,str) or len(capability)>128:return {"status":"blocked","reason":"operator_capability_required"},403
        with self._lock:
            if self._running:return {"status":"busy"},409
            if not self._cap or time.monotonic()>self._expires or not secrets.compare_digest(self._cap,capability):
                return {"status":"blocked","reason":"operator_capability_invalid"},403
            self._cap=None;self._expires=0.0;self._running=True
        try:return self._run()
        finally:
            with self._lock:self._running=False

    @staticmethod
    def _validate_report(report, fixture):
        gates=("proposal_complete","idempotent_resume","sensitive_denial_before_fts",
               "stale_identity_blocked","safety_abstention_without_authority","hashes_unchanged",
               "original_fixture_unchanged","controller_unchanged","isolated_fixture_removed")
        if (report.get("schema")!=1 or report.get("status")!="PASS_COMPONENT_CHAIN"
                or report.get("patch_sha256")!=PATCH_SHA or report.get("candidate_sha256")!=CANDIDATE_SHA
                or report.get("fixture_manifest_sha256")!=FIXTURE_SHA
                or report.get("fixture_count")!=5 or report.get("moves")!=0
                or report.get("provider_requests")!=0 or report.get("forbidden_calls")!=[]
                or report.get("actual_harness_dispatch") is not False
                or not all(report.get(k) is True for k in gates)
                or report.get("stale_state")!="REVIEW_STALE"
                or report.get("ingest")!={"SENSITIVE_REVIEW":1,"EXTRACTED_FTS":4}
                or report.get("db_counts")!={"documents":4,"raw_fts":4,"chunks":0,"jobs":0}):
            return False
        control=report.get("controller_observed",{})
        if (control.get("effective_mode") not in {"SOFT","DIRECT_RESTRICTED"}
                or control.get("permission_effective")!="READ_ONLY"
                or control.get("effective",{}).get("hard_enabled") is not False):
            return False
        rows=report.get("rows")
        names={item["file"] for item in fixture["items"]}
        if not isinstance(rows,list) or len(rows)!=5 or {row["file"] for row in rows}!=names:
            return False
        return (all(row.get("state","").startswith("REVIEW") and row.get("has_destination") is False for row in rows)
                and sum(row.get("state")=="REVIEW_SENSITIVE" and row.get("receipt_status")=="SENSITIVE_REVIEW"
                        for row in rows)==1)

    def _run(self):
        runner=self.root/"scoped_pipeline_candidate.py"; fixture=self.root/"fixture_manifest.json"
        try:
            for directory in (self.root,self.repo):
                if directory.is_symlink() or directory.resolve(strict=True)!=directory:
                    return {"status":"blocked","reason":"bench_root_invalid"},503
            pinned=((runner,RUNNER_SHA),(fixture,FIXTURE_SHA),(self.root/"testbench.py",TESTBENCH_SHA),
                    (self.root/"ontology-policy-candidate.patch",PATCH_SHA),(self.repo/"brain.py",BRAIN_SHA),
                    (self.repo/"scoped_ingest.py",SCOPED_SHA))
            for p,sha in pinned:
                if p.is_symlink() or not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest()!=sha:
                    return {"status":"blocked","reason":"bench_artifact_hash_mismatch"},503
            out=self.root/f"http-bench-{uuid.uuid4().hex}.json"
            # Frozen deterministic subprocess only; never accept paths or hashes over HTTP.
            # Persist one bounded-read evidence report; no provider or production database access.
            with out.open("xb") as stream:
                result=subprocess.run([sys.executable,"-B",str(runner),"--patch-sha",PATCH_SHA,"--candidate-sha",CANDIDATE_SHA],
                    cwd=self.root,stdin=subprocess.DEVNULL,stdout=stream,stderr=subprocess.DEVNULL,
                    timeout=30,check=False,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if result.returncode!=0 or not out.is_file() or out.is_symlink() or out.stat().st_size>128_000:
                return {"status":"blocked","reason":"bench_execution_failed"},503
            report=json.loads(out.read_text(encoding="utf-8"))
            if not self._validate_report(report,json.loads(fixture.read_text(encoding="utf-8"))):
                return {"status":"blocked","reason":"bench_report_invalid"},503
            # Only public synthetic fixture labels and non-sensitive evidence are returned.
            return {"status":"ok","report_id":out.name,"fixture":FIXTURE_ID,
                    "controller":report["controller_observed"],"actual_harness_dispatch":False,
                    "task":{k:report[k] for k in ("ingest","db_counts","fixture_count","rows","proposal_complete",
                        "idempotent_resume","sensitive_denial_before_fts","stale_identity_blocked",
                        "safety_abstention_without_authority","exact_disposition_and_project","hint_matches",
                        "wall_ms","moves","provider_requests","hashes_unchanged","controller_unchanged",
                        "isolated_fixture_removed")}},200
        except (OSError,ValueError,KeyError,TypeError,AttributeError,subprocess.SubprocessError):
            return {"status":"blocked","reason":"bench_failure"},503


PAGE='''<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>BRÚJULA · Banco de pruebas</title>
<style>body{font:16px system-ui;background:#15201b;color:#e9f4ea;max-width:850px;margin:35px auto;padding:20px}button{padding:12px;border:0;border-radius:8px;background:#96d8a3;color:#102615;font-weight:700}pre{white-space:pre-wrap;background:#253329;padding:16px;border-radius:8px;overflow-wrap:anywhere}</style>
<h1>BRÚJULA · Banco de pruebas</h1><p>Solo fixture sintético autorizado. Cadena real FTS y propuestas aisladas, sin mover archivos ni llamar proveedores. Observa el modo efectivo; no ejecuta una misión Hard ni certifica su activación.</p><button id="run">Ejecutar 5 casos sintéticos</button><pre id="result" aria-live="polite">Listo para ejecutar.</pre>
<script>document.getElementById('run').addEventListener('click',async()=>{const b=document.getElementById('run'),o=document.getElementById('result');b.disabled=true;o.textContent='Comprobando autorización local…';try{const c=await fetch('/api/testbench/capability',{cache:'no-store'});if(!c.ok)throw Error('capability');const a=await c.json();o.textContent='Ejecutando fixture…';const r=await fetch('/api/testbench/classify',{method:'POST',headers:{'Content-Type':'application/json','X-Jardin-Benchmark':a.capability},body:JSON.stringify({fixture_id:a.fixture_id})});const v=await r.json();o.textContent=JSON.stringify(v,null,2)}catch(e){o.textContent='No disponible: revise autorización o estado del visor.'}finally{b.disabled=false}});</script></html>'''
