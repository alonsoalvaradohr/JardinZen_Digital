"""Owner-requested one-shot calibration of an already installed local model.
No downloads, tool calls, user data, cloud inference, forced unload or automatic retries after uncertainty.
"""
from __future__ import annotations
import ctypes,datetime,hashlib,json,math,os,re,secrets,threading,time,urllib.request
from pathlib import Path
import ollama_lifecycle as lifecycle
import ollama_model_control as model_control
import resource_manager

MODEL="qwen2.5:3b"
DIGEST="357c53fb659c5076de1d65ccb0b397446227b71a42be9d1603d46168015c9e4b"
SERVER_VERSION="0.40.26"
NUM_CTX=4096
NUM_PREDICT=256
PARALLEL=1
MAX_RESPONSE_BYTES=8192
KEEP_ALIVE="45s"
PREFLIGHT_RAM_GIB=2.6 # existing owner guard; not a measured model footprint
CUTOFF_UTC=datetime.datetime(2026,12,28,10,0,0,tzinfo=datetime.timezone.utc).timestamp()
AUTHORIZATION="owner-request-20261227-1846"
ROOT=Path(os.environ.get("LOCALAPPDATA",str(Path.home()/"AppData/Local")))/"JardinZen"
TASK=ROOT/"ollama_calibration_request.json"
PROFILE=ROOT/"ollama_calibration_profile.json"
SCHEMA={"type":"object","properties":{"ok":{"type":"boolean"}},"required":["ok"],"additionalProperties":False}
# Synthetic repeated words intentionally exercise the configured context; no user data.
PROMPT=("alpha beta gamma delta "*875)+"\nReturn exactly JSON object with ok true."
TERMINAL={"PASS_PENDING_REVIEW","FAILED","UNCERTAIN_CLEANED","CANCELLED","EXPIRED"}

class Perf(ctypes.Structure):
    _fields_=[("cb",ctypes.c_ulong)]+[(k,ctypes.c_size_t) for k in ("CommitTotal","CommitLimit","CommitPeak","PhysicalTotal","PhysicalAvailable","SystemCache","KernelTotal","KernelPaged","KernelNonpaged","PageSize")]+[(k,ctypes.c_ulong) for k in ("HandleCount","ProcessCount","ThreadCount")]
class PdhValue(ctypes.Structure):
    _fields_=[("CStatus",ctypes.c_ulong),("value",ctypes.c_double)]

def finite(x):return type(x) in (int,float) and math.isfinite(x) and x>=0

def utc():return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
def request_scope():return {"schema":1,"model":MODEL,"model_digest":DIGEST,"server_version":SERVER_VERSION,"context_limit":NUM_CTX,"reserved_output_tokens":NUM_PREDICT,"profiled_parallelism":PARALLEL,"max_response_bytes":MAX_RESPONSE_BYTES,"expires_at":CUTOFF_UTC,"authorization":AUTHORIZATION}
MAX_SESSION_SECONDS=7200
# Exact measured-context ladder for the same installed model/digest. No new model.
ADAPTIVE_RUNGS={512:64,1024:128,2048:192,4096:256}
# Verified qwen2 metadata for DIGEST: 36 blocks, 16 heads/2 KV heads, embedding 2048.
# F16 KV size is an estimate only, never a certified host footprint.
KV_BYTES_PER_TOKEN=36*2*(2048//16)*2*2

def calibration_plan(context):
    if type(context) is not int or context not in ADAPTIVE_RUNGS:raise ValueError("unapproved_context_rung")
    output=ADAPTIVE_RUNGS[context];target=context-output-32
    return {"context_limit":context,"reserved_output_tokens":output,"minimum_prompt_tokens":max(1,int(context*.70)),
            "prompt_words":target//4,"kv_increment_bytes_estimate":KV_BYTES_PER_TOKEN*context}

def request_plan(t):
    if t.get("schema")==3:
        plan=calibration_plan(t["context_limit"])
        if t.get("calibration_plan_sha256")!=digest(plan):raise ValueError("adaptive_scope_changed")
        return plan
    return None

def adaptive_scope(t):
    base=session_scope(t);base["schema"]=3
    plan=calibration_plan(t.get("context_limit"))
    base.update(context_limit=plan["context_limit"],reserved_output_tokens=plan["reserved_output_tokens"],
        calibration_mode="adaptive_single_rung",calibration_plan_sha256=digest(plan))
    return base

def _profile_context_valid(profile):
    if not isinstance(profile,dict):return False
    ctx=profile.get("context_limit");out=profile.get("reserved_output_tokens")
    return type(ctx) is int and ctx in ADAPTIVE_RUNGS and type(out) is int and out==ADAPTIVE_RUNGS[ctx]

def adaptive_next_plan(profile,current,margins,reservations,*,verify_owner):
    """Recommendation only. Reuse measured cold/warm profile, not disk size.
    Never authorize a model load or replace the existing initial unprofiled guard.
    A next-rung KV estimate is charged conservatively to all three resources;
    an independent owner registry must attest exact prior profile authority.
    """
    result={"status":"WAIT_PROFILE","dispatch_authorized":False}
    try:
        if not callable(verify_owner) or not _profile_context_valid(profile) or profile.get("status")!="PASS_PENDING_REVIEW":return result
        p=json.loads(json.dumps(profile,sort_keys=True,allow_nan=False));body={k:v for k,v in p.items() if k!="calibration_sha256"}
        if p.get("calibration_sha256")!=digest(body) or any(p.get(k)!=v for k,v in {"model_digest":DIGEST,"server_version":SERVER_VERSION,"profiled_parallelism":1}.items()):return result
        sealed=json.loads(json.dumps(p,sort_keys=True,allow_nan=False));q=json.loads(json.dumps(p,sort_keys=True,allow_nan=False))
        if verify_owner(q) is not True or digest(q)!=digest(sealed):return result
        ctx=p["context_limit"];higher=next((x for x in ADAPTIVE_RUNGS if x>ctx),None)
        if higher is None:return result|{"status":"MAX_MEASURED_CONTEXT"}
        if not isinstance(current,dict) or current.get("pressure")!="NORMAL" or not finite(current.get("pages_read_sec")) or current["pages_read_sec"]>p.get("max_pages_input_per_sec",-1):return result|{"status":"WAIT_RESOURCE"}
        if not isinstance(margins,dict) or not isinstance(reservations,list) or any(not isinstance(x,dict) for x in reservations):return result|{"status":"WAIT_RESOURCE"}
        ids=[r.get("id") for r in reservations]
        if any(not isinstance(x,str) or not x for x in ids) or len(ids)!=len(set(ids)):return result|{"status":"WAIT_RESOURCE"}
        extra=(higher-ctx)*KV_BYTES_PER_TOKEN/2**30;needs={}
        for k in ("ram_gb","commit_gb","vram_gb"):
            prior=p.get("incremental_"+k);margin=margins.get(k);available=current.get(k);reserved=[r.get(k) for r in reservations]
            if not all(finite(x) for x in [prior,margin,available]+reserved) or margin<=0:return result|{"status":"WAIT_RESOURCE"}
            needs[k]=prior+extra+margin+sum(reserved)
            if available<needs[k]:return result|{"status":"WAIT_RESOURCE"}
        return result|{"status":"NEXT_RUNG_CANDIDATE","plan":calibration_plan(higher),"previous_calibration_sha256":p["calibration_sha256"],"conservative_requirements_gb":needs,"requires_fresh_owner_admission":True}
    except Exception:return result

def session_scope(t):
    base=request_scope();base.pop("authorization");base.pop("expires_at");base["schema"]=2
    return dict(base,**{k:t.get(k) for k in ("issued_at","expires_at","authorization","session_id","previous_scope_sha256","previous_request_sha256")})
def valid_request(t):
    if not isinstance(t,dict):return False
    if t.get("schema")==1:
        scope=request_scope()
    elif t.get("schema") in (2,3):
        try:scope=adaptive_scope(t) if t.get("schema")==3 else session_scope(t)
        except (TypeError,ValueError,KeyError):return False
        issued=scope["issued_at"];expires=scope["expires_at"]
        if not finite(issued) or not finite(expires) or not 0<expires-issued<=MAX_SESSION_SECONDS:return False
        if issued>time.time()+5:return False
        if scope["authorization"]!="authenticated-local-operator":return False
        if not isinstance(scope["session_id"],str) or not re.fullmatch(r"[0-9a-f]{32}",scope["session_id"]):return False
        if not all(isinstance(scope[k],str) and re.fullmatch(r"[0-9a-f]{64}",scope[k]) for k in ("previous_scope_sha256","previous_request_sha256")):return False
    else:return False
    return all(t.get(k)==v for k,v in scope.items()) and t.get("scope_sha256")==digest(scope)
def cutoff(t):return t["expires_at"] if valid_request(t) else 0
def clean_expired(t):
    if not valid_request(t) or t.get("status")!="EXPIRED" or cutoff(t)>time.time():return False
    if t.get("cleanup_pending") is False:return True
    return t.get("schema")==1 and "cleanup_pending" not in t and not t.get("pause_marker") and not t.get("reservation_id")
def read(path):
    try:
        if path.stat().st_size>131072:return None
        value=json.loads(path.read_text(encoding="utf-8"));return value if isinstance(value,dict) else None
    except (OSError,ValueError):return None

def atomic(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+"."+secrets.token_hex(6)+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as stream:json.dump(value,stream,sort_keys=True,separators=(",",":"));stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def occupied(path):
    try:path.lstat();return True
    except FileNotFoundError:return False
    except OSError:return True

def atomic_new(path,value):
    """Publish a complete profile once; concurrent prior evidence wins."""
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+"."+secrets.token_hex(6)+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as stream:json.dump(value,stream,sort_keys=True,separators=(",",":"));stream.flush();os.fsync(stream.fileno())
        os.link(tmp,path)
    finally:tmp.unlink(missing_ok=True)

def commit_available():
    if os.name!="nt":return None
    value=Perf();value.cb=ctypes.sizeof(value)
    try:
        f=ctypes.windll.psapi.GetPerformanceInfo;f.argtypes=[ctypes.POINTER(Perf),ctypes.c_ulong];f.restype=ctypes.c_int
        if f(ctypes.byref(value),value.cb):return (value.CommitLimit-value.CommitTotal)*value.PageSize/2**30
    except (OSError,AttributeError):pass
    return None

class Paging:
    def __enter__(self):
        self.pdh=ctypes.windll.pdh;self.query=ctypes.c_void_p();self.counter=ctypes.c_void_p()
        self.pdh.PdhOpenQueryW.argtypes=[ctypes.c_wchar_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_void_p)]
        self.pdh.PdhAddEnglishCounterW.argtypes=[ctypes.c_void_p,ctypes.c_wchar_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_void_p)]
        self.pdh.PdhCollectQueryData.argtypes=[ctypes.c_void_p]
        self.pdh.PdhGetFormattedCounterValue.argtypes=[ctypes.c_void_p,ctypes.c_ulong,ctypes.c_void_p,ctypes.POINTER(PdhValue)]
        self.pdh.PdhCloseQuery.argtypes=[ctypes.c_void_p]
        if self.pdh.PdhOpenQueryW(None,0,ctypes.byref(self.query))!=0:raise RuntimeError("paging_query_unavailable")
        if self.pdh.PdhAddEnglishCounterW(self.query,"\\Memory\\Page Reads/sec",0,ctypes.byref(self.counter))!=0:
            self.pdh.PdhCloseQuery(self.query);raise RuntimeError("paging_counter_unavailable")
        self.pdh.PdhCollectQueryData(self.query);return self
    def sample(self):
        value=PdhValue()
        if self.pdh.PdhCollectQueryData(self.query)!=0 or self.pdh.PdhGetFormattedCounterValue(self.counter,0x200,None,ctypes.byref(value))!=0 or value.CStatus not in (0,1) or not finite(value.value):return None
        return value.value
    def __exit__(self,*args):self.pdh.PdhCloseQuery(self.query)

def sample(rm,paging):
    ram=rm.measure_memory().get("free_gb");gpu=rm.measure_gpu();vr=gpu.get("vram_free_mb");p=paging.sample();commit=commit_available()
    if gpu.get("source")!="nvml_inproc" or not all(finite(x) for x in (ram,vr,p,commit)):raise RuntimeError("telemetry_unknown")
    return {"ram_gb":ram,"commit_gb":commit,"vram_gb":vr/1024,"pages_read_sec":p}

def calm(samples):
    # A conservative first calibration needs quiet disk-paging observations;
    # distinguish an isolated spike from sustained hard-read pressure.
    return len(samples)>=4 and sum(x["pages_read_sec"]>16 for x in samples)<=1 and max(x["pages_read_sec"] for x in samples)<=64

def model_entry(api):
    tags=api("/api/tags");version=api("/api/version")
    if not isinstance(tags,dict) or not isinstance(version,dict) or version.get("version")!=SERVER_VERSION:return None
    m=next((x for x in tags.get("models",[]) if isinstance(x,dict) and x.get("name")==MODEL and str(x.get("digest","")).removeprefix("sha256:")==DIGEST),None)
    return m if m and finite(m.get("size")) and m["size"]>0 else None

def _post_generate(body):
    req=urllib.request.Request(lifecycle.URL+"/api/generate",data=json.dumps(body).encode(),headers={"Content-Type":"application/json"},method="POST")
    with lifecycle.OPENER.open(req,timeout=40) as response:
        raw=response.read(MAX_RESPONSE_BYTES+1)
    if len(raw)>MAX_RESPONSE_BYTES:raise RuntimeError("response_bytes_exceeded")
    obj=json.loads(raw)
    if not isinstance(obj,dict):raise RuntimeError("invalid_local_response")
    return obj

def validate_response(obj,plan=None):
    if obj.get("model")!=MODEL or obj.get("done") is not True or obj.get("done_reason")!="stop":raise ValueError("local_generation_incomplete")
    try:payload=json.loads(obj.get("response",""))
    except (ValueError,TypeError):raise ValueError("local_schema_invalid")
    if not isinstance(payload,dict) or set(payload)!={"ok"} or payload["ok"] is not True:raise ValueError("local_schema_invalid")
    count=obj.get("prompt_eval_count");out=obj.get("eval_count")
    if type(count) is not int or type(out) is not int or not (plan["minimum_prompt_tokens"] if plan else 3000)<=count<=(plan["context_limit"]-plan["reserved_output_tokens"] if plan else NUM_CTX-NUM_PREDICT) or not 1<=out<=(plan["reserved_output_tokens"] if plan else NUM_PREDICT):raise ValueError("profile_context_or_output_unverified")
    durations=[obj.get(k) for k in ("total_duration","load_duration","eval_duration")]
    if not all(type(x) is int and x>=0 for x in durations):raise ValueError("local_metrics_invalid")
    return {"prompt_tokens":count,"output_tokens":out,"total_duration_ns":durations[0],"load_duration_ns":durations[1],"eval_duration_ns":durations[2]}

def request_body(plan=None):
    if plan is None:ctx,out,prompt=NUM_CTX,NUM_PREDICT,PROMPT
    else:
        if plan!=calibration_plan(plan.get("context_limit")):raise ValueError("adaptive_plan_invalid")
        ctx,out=plan["context_limit"],plan["reserved_output_tokens"]
        prompt=("alpha beta gamma delta "*plan["prompt_words"])+"\nReturn exactly JSON object with ok true."
    return {"model":MODEL,"prompt":prompt,"format":SCHEMA,"stream":False,"keep_alive":KEEP_ALIVE,"options":{"num_ctx":ctx,"num_predict":out,"temperature":0.1}}

def derived_profile(baseline,cold,warm,after,receipts,plan=None):
    if not calm(baseline) or not cold or not warm or not after or not all(finite(x[k]) for x in baseline+cold+warm+after for k in ("ram_gb","commit_gb","vram_gb","pages_read_sec")):raise ValueError("incomplete_profile")
    base={k:max(x[k] for x in baseline) for k in ("ram_gb","commit_gb","vram_gb")};allrun=cold+warm
    peak={k:max(0.0,base[k]-min(x[k] for x in allrun)) for k in base}
    if peak["vram_gb"]<=0 or not receipts or len(receipts)!=2:raise ValueError("model_footprint_not_observed")
    profile={"schema":"brujula.local_model_profile.v1","transport":"ollama_generate_strict_v1","model":MODEL,"model_digest":DIGEST,"server_version":SERVER_VERSION,"profiled_parallelism":PARALLEL,"context_limit":plan["context_limit"] if plan else NUM_CTX,"reserved_output_tokens":plan["reserved_output_tokens"] if plan else NUM_PREDICT,"max_response_bytes":MAX_RESPONSE_BYTES,"max_calibrated_prompt_tokens":min(x["prompt_tokens"] for x in receipts),"keep_alive":KEEP_ALIVE,"incremental_ram_gb":round(peak["ram_gb"],3),"incremental_commit_gb":round(peak["commit_gb"],3),"incremental_vram_gb":round(peak["vram_gb"],3),"max_pages_input_per_sec":max(x["pages_read_sec"] for x in baseline+allrun),"cold":receipts[0],"warm":receipts[1],"baseline":baseline,"cold_samples":cold,"warm_samples":warm,"after_unload":after,"measured_at":utc(),"owner_profiled_policy_approved":False,"status":"PASS_PENDING_REVIEW"}
    if plan is not None:profile["adaptive_plan_sha256"]=digest(plan)
    profile["calibration_sha256"]=digest(profile);return profile

def profiled_admission(profile,current,*,owner_approved=False,margins=None):
    """Pure admission contract; no automatic approval or relaxation of existing guard."""
    if not owner_approved or not isinstance(profile,dict) or profile.get("status")!="PASS_PENDING_REVIEW":return False
    declared=profile.get("calibration_sha256");body={k:v for k,v in profile.items() if k!="calibration_sha256"}
    if declared!=digest(body) or not _profile_context_valid(profile) or any(profile.get(k)!=v for k,v in {"model_digest":DIGEST,"server_version":SERVER_VERSION,"profiled_parallelism":1}.items()):return False
    if not isinstance(margins,dict):return False
    for k in ("ram_gb","commit_gb","vram_gb"):
        need=profile.get("incremental_"+k);margin=margins.get(k);available=current.get(k)
        if not all(finite(x) for x in (need,margin,available)) or margin<=0 or available<need+margin:return False
    return finite(current.get("pages_read_sec")) and current["pages_read_sec"]<=profile.get("max_pages_input_per_sec",-1)

class Calibration:
    def __init__(self,path=TASK,profile=PROFILE,manager=lifecycle.MANAGER,model=model_control.MODEL_CONTROL,resources=resource_manager.get_manager,api=lifecycle._api,generate=_post_generate):
        self.path=path;self.profile=profile;self.manager=manager;self.local=model;self.resources=resources;self.api=api;self.generate=generate;self._inflight=None
        self.session_lock=threading.Lock();self.operator_tokens={};self.wake=threading.Event()
    def rearm_status(self,authorize=False):
        result=self.status();result["can_rearm"]=False
        if not self.session_lock.acquire(blocking=False):return result
        try:
            t=read(self.path)
            if occupied(self.profile) or not clean_expired(t):return result
            result["can_rearm"]=True
            if authorize:
                now=time.monotonic();self.operator_tokens={k:v for k,v in self.operator_tokens.items() if v[0]>now}
                if len(self.operator_tokens)<16:
                    token=secrets.token_urlsafe(24);self.operator_tokens[token]=(now+60,digest(t));result["rearm_nonce"]=token
            return result
        finally:self.session_lock.release()
    def rearm(self,expires_at,token,can_pause,*,adaptive=False):
        if not finite(expires_at) or not isinstance(token,str):raise PermissionError("invalid_request")
        if not self.session_lock.acquire(blocking=False):return {"status":"blocked","reason":"calibration_busy"}
        try:
            grant=self.operator_tokens.pop(token,None);t=read(self.path);now=time.time()
            if grant is None or grant[0]<=time.monotonic() or not valid_request(t) or digest(t)!=grant[1]:raise PermissionError("invalid_or_stale_nonce")
            if occupied(self.profile):return {"status":"blocked","reason":"profile_exists_or_unknown"}
            if not clean_expired(t):return {"status":"blocked","reason":"previous_session_not_clean_expired"}
            if not 0<expires_at-now<=MAX_SESSION_SECONDS:return {"status":"blocked","reason":"deadline_outside_session_window"}
            request=self.local._read()
            if request.get("requested") is not True or request.get("model")!=MODEL or self.manager.requested() is not True or not can_pause():return {"status":"blocked","reason":"manual_off_stop_or_active_work"}
            session={"issued_at":now,"expires_at":expires_at,"authorization":"authenticated-local-operator","session_id":secrets.token_hex(16),"previous_scope_sha256":t["scope_sha256"],"previous_request_sha256":digest(t)}
            scope=adaptive_scope(dict(session,context_limit=min(ADAPTIVE_RUNGS))) if adaptive is True else session_scope(session)
            next_task=dict(scope,scope_sha256=digest(scope),status="PENDING",reason="New authenticated calibration session; resource guard unchanged.",updated_at=utc(),next_check_at=now,cleanup_pending=False)
            if not valid_request(next_task):raise RuntimeError("scope_invalid")
            # Durable predecessor retained as a dedicated immutable, hash-verified evidence artifact.
            history=self.path.with_name(self.path.name+".expired-"+digest(t)+".json")
            if history.exists():
                if read(history)!=t:return {"status":"blocked","reason":"prior_evidence_conflict"}
            else:atomic(history,t)
            if occupied(self.profile) or read(history)!=t or read(self.path)!=t or self.local._read().get("requested") is not True or self.local._read().get("model")!=MODEL or self.manager.requested() is not True or not can_pause():return {"status":"blocked","reason":"compare_and_swap_changed"}
            atomic(self.path,next_task);self.wake.set()
            return {"status":"ok","session_id":scope["session_id"],"expires_at":expires_at,"calibration":self.status()}
        finally:self.session_lock.release()
    def status(self):
        t=read(self.path);p=read(self.profile)
        unreadable=t is None and self.path.exists();invalid=bool(t and not valid_request(t));state="UNCERTAIN" if unreadable else ("UNCERTAIN" if t.get("status") in ("IN_PROGRESS","UNCERTAIN") or t.get("cleanup_pending") else "FAILED") if invalid else t.get("status") if t else "NOT_REQUESTED"
        return {"status":state,"reason":"Calibration request unreadable; fail closed." if unreadable else "Calibration request scope invalid; fail closed." if invalid else t.get("reason") if t else None,"next_check_at":t.get("next_check_at") if t else None,"profile_sha256":p.get("calibration_sha256") if p else None,"certified":False,"model":MODEL,"context_limit":t.get("context_limit") if t and not invalid else None,"reserved_output_tokens":t.get("reserved_output_tokens") if t and not invalid else None,"calibration_mode":t.get("calibration_mode","legacy_fixed") if t and not invalid else None,"cleanup_pending":unreadable or bool(t and (t.get("cleanup_pending") or invalid and state=="UNCERTAIN"))}
    def _update(self,t,status,reason,delay=180):
        t=dict(t,status=status,reason=reason,updated_at=utc(),next_check_at=time.time()+delay);atomic(self.path,t);return t
    def tick(self,quiesce,can_pause,acquire_pause,release_pause,marker_owned=lambda token:False):
        if not self.session_lock.acquire(blocking=False):return
        try:self._tick(quiesce,can_pause,acquire_pause,release_pause,marker_owned)
        finally:self.session_lock.release()
    def _tick(self,quiesce,can_pause,acquire_pause,release_pause,marker_owned):
        t=read(self.path)
        if not t:return
        if not valid_request(t):
            if t.get("status") not in ("IN_PROGRESS","UNCERTAIN") and not t.get("cleanup_pending"):self._update(t,"FAILED","Calibration request scope invalid; no model load.")
            return
        if t.get("status") in TERMINAL:return
        if t.get("status")=="IN_PROGRESS":
            t=self._update(dict(t,cleanup_pending=True),"UNCERTAIN","Previous calibration interrupted; no automatic re-run.")
        if t.get("status")=="UNCERTAIN":
            if t.get("cleanup_pending") and time.time()<cutoff(t) and time.time()>=t.get("next_check_at",0):self._reconcile(t,quiesce,release_pause,marker_owned)
            return
        if t.get("status")!="PENDING" or not finite(t.get("expires_at")) or not finite(t.get("next_check_at")):return
        if occupied(self.profile):self._update(t,"FAILED","Existing or inaccessible profile preserved; no calibration.");return
        if time.time()>=cutoff(t):self._update(t,"EXPIRED","Calibration eligibility window ended.");return
        if time.time()<t["next_check_at"]:return
        request=self.local._read()
        if request.get("requested") is not True or request.get("model")!=MODEL or self.manager.requested() is not True:self._update(t,"CANCELLED","Operator requested server/model OFF or another model.");return
        rm=self.resources();snap=rm.snapshot(use_cache=False);memory=snap.get("memory",{}).get("free_gb");gpu=snap.get("gpu",{}).get("vram_free_mb")
        if not finite(memory) or memory<PREFLIGHT_RAM_GIB or snap.get("pressure_mode")!="NORMAL" or snap.get("power",{}).get("power_source")!="AC" or snap.get("workload",{}).get("interactive_heavy_active") is not False or not finite(gpu):self._update(t,"PENDING","Current guard, AC, or resource telemetry not eligible.");return
        if not can_pause():self._update(t,"PENDING","Active work or supervisor state not quiescent.");return
        if not self.local.lock.acquire(blocking=False):self._update(t,"PENDING","Model control busy.");return
        try:
            if not self.manager.lock.acquire(blocking=False):self._update(t,"PENDING","Lifecycle busy.");return
            try:self._run(t,rm,quiesce,can_pause,acquire_pause,release_pause,marker_owned)
            finally:self.manager.lock.release()
        finally:self.local.lock.release()
    def _resident(self,ps,expected):
        if not isinstance(ps,dict) or not isinstance(ps.get("models"),list):return False
        models=ps["models"]
        if not expected:return models==[]
        return len(models)==1 and isinstance(models[0],dict) and models[0].get("name")==MODEL and str(models[0].get("digest","")).removeprefix("sha256:")==DIGEST
    def _identity_and_idle(self,identity,expected,quiesce,reservation):
        ps=self.api("/api/ps");check=self.manager.inspect()
        return self._resident(ps,expected) and self.manager._owned(check) and self.manager.identity is not None and lifecycle._same(self.manager.identity,identity) and not any(x.get("state")=="Established" for x in check["connections"]) and quiesce(reservation)
    def _fresh_effect(self,*,phase,t,rm,paging,baseline,entry,identity,marker,reservation,quiesce,marker_owned):
        unload=phase=="unload";expected=phase!="cold"
        if not unload and occupied(self.profile):raise RuntimeError("existing_profile_preserved")
        request=self.local._read()
        if time.time()>=cutoff(t) or request.get("requested") is not True or request.get("model")!=MODEL or self.manager.requested() is not True:raise RuntimeError("request_or_cutoff_changed")
        if not marker_owned(marker) or not self._identity_and_idle(identity,expected,quiesce,reservation):raise RuntimeError("marker_identity_or_reservation_changed")
        data=sample(rm,paging)
        if not unload:
            if rm.measure_power().get("power_source")!="AC" or rm.detect_interactive_workload().get("interactive_heavy_active") is not False:raise RuntimeError("interactive_or_power_changed")
            if data["ram_gb"]<PREFLIGHT_RAM_GIB or data["commit_gb"]<PREFLIGHT_RAM_GIB or rm.update_pressure_state(data["ram_gb"],False)!="NORMAL":raise RuntimeError("fresh_ram_commit_guard")
            if data["pages_read_sec"]>max(64,max(x["pages_read_sec"] for x in baseline)+32):raise RuntimeError("fresh_paging_guard")
            if phase=="cold" and entry["size"]/2**20+512>data["vram_gb"]*1024:raise RuntimeError("fresh_vram_guard")
            if phase=="warm" and data["vram_gb"]<=0:raise RuntimeError("fresh_vram_unknown_or_exhausted")
        # Recheck interlock and the exact live server after collecting the
        # resource sample; no intervening effect or unrelated lease allowed.
        if (not unload and occupied(self.profile)) or time.time()>=cutoff(t) or self.local._read().get("requested") is not True or self.local._read().get("model")!=MODEL or self.manager.requested() is not True or not marker_owned(marker) or not self._identity_and_idle(identity,expected,quiesce,reservation):raise RuntimeError("pre_post_state_changed")
        return data
    def _reconcile(self,t,quiesce,release_pause,marker_owned):
        marker=t.get("pause_marker");reservation=t.get("reservation_id")
        if not isinstance(marker,str) or not marker.startswith("calibration-owned-") or not isinstance(reservation,str) or not reservation.startswith("ollama-calibration-"):return
        if self._inflight is not None and not self._inflight.is_set():return
        if not self.manager.lock.acquire(blocking=False):return
        try:
            check=self.manager.inspect();ps=self.api("/api/ps")
            if not self.manager._owned(check) or not self._resident(ps,False) or any(x.get("state")=="Established" for x in check["connections"]) or not quiesce(reservation):return
            self.resources().release_active_task(reservation)
            if marker_owned(marker):release_pause(marker)
            self._update(dict(t,cleanup_pending=False),"UNCERTAIN_CLEANED","Uncertain result discarded; zero residents/connections and own lease released. No rerun.")
        except Exception:pass
        finally:self.manager.lock.release()
    def _run(self,t,rm,quiesce,can_pause,acquire_pause,release_pause,marker_owned):
        marker=None;reservation=None;started=False;owned_resident=False;outcome="PENDING";reason="Preflight not eligible";profile=None;inflight=False;safe_cleanup=True;identity=None;baseline=[]
        try:
            plan=request_plan(t)
            entry=model_entry(self.api);state=self.manager.status(quiesced=False);snapshot=self.manager.inspect();ps=self.api("/api/ps")
            if not entry or state.get("owned") is not True or state.get("online") is not True or not self._resident(ps,False) or any(x.get("state")=="Established" for x in snapshot["connections"]):return
            if getattr(self.manager,"profiled_parallelism",None)!=PARALLEL or self.manager.identity is None:return
            identity=dict(self.manager.identity)
            if self.local._read().get("requested") is not True or self.local._read().get("model")!=MODEL or self.manager.requested() is not True or not can_pause():return
            if time.time()>=cutoff(t):outcome="EXPIRED";reason="Calibration cutoff reached";return
            marker=acquire_pause()
            if marker is None or not marker_owned(marker) or not quiesce():return
            snap=rm.snapshot(use_cache=False)
            if snap.get("pressure_mode")!="NORMAL" or snap.get("memory",{}).get("free_gb",0)<PREFLIGHT_RAM_GIB or snap.get("power",{}).get("power_source")!="AC" or snap.get("workload",{}).get("interactive_heavy_active") is not False:return
            vram=snap.get("gpu",{}).get("vram_free_mb");limit=snap.get("concurrency",{}).get("budgets",{}).get("local_llm",{}).get("max_vram_mb")
            if not all(finite(x) for x in (vram,limit)) or entry["size"]/2**20+512>min(vram,limit):return
            key="ollama-calibration-"+secrets.token_hex(6)
            if rm.reserve_task_atomic(key,"local_llm",snap).get("admitted") is not True:return
            reservation=key
            with Paging() as paging:
                for _ in range(4):time.sleep(.5);baseline.append(sample(rm,paging))
                if not calm(baseline) or min(x["ram_gb"] for x in baseline)<PREFLIGHT_RAM_GIB or min(x["commit_gb"] for x in baseline)<PREFLIGHT_RAM_GIB:return
                if time.time()>=cutoff(t):outcome="EXPIRED";reason="Calibration cutoff reached";return
                t=self._update(dict(t,pause_marker=marker,reservation_id=reservation,cleanup_pending=True),"IN_PROGRESS","Cold/warm local synthetic calibration started.");started=True
                all_samples=[];receipts=[]
                for phase in ("cold","warm"):
                    pre=self._fresh_effect(phase=phase,t=t,rm=rm,paging=paging,baseline=baseline,entry=entry,identity=identity,marker=marker,reservation=reservation,quiesce=quiesce,marker_owned=marker_owned)
                    values=[pre];result=[];failure=[];event=threading.Event();self._inflight=event
                    def run():
                        try:result.append(self.generate(request_body(plan)))
                        except Exception as exc:failure.append(type(exc).__name__)
                        finally:event.set()
                    worker=threading.Thread(target=run,daemon=True);worker.start();unsafe=False;consecutive=0;inflight=True;deadline=time.monotonic()+45
                    while not event.wait(.25):
                        if time.monotonic()>=deadline:safe_cleanup=False;raise RuntimeError("local_request_deadline_uncertain")
                        try:
                            x=sample(rm,paging);values.append(x);consecutive=consecutive+1 if x["pages_read_sec"]>max(64,max(y["pages_read_sec"] for y in baseline)+32) else 0
                            if x["ram_gb"]<.5 or x["commit_gb"]<.5 or consecutive>=3:unsafe=True
                        except Exception:unsafe=True
                    inflight=False
                    final=sample(rm,paging);values.append(final);consecutive=consecutive+1 if final["pages_read_sec"]>max(64,max(y["pages_read_sec"] for y in baseline)+32) else 0
                    if final["ram_gb"]<.5 or final["commit_gb"]<.5 or consecutive>=3:unsafe=True
                    # Ownership requires a completed response from our own request,
                    # not merely a coincidentally resident model with the same name.
                    owned_resident=bool(result and result[0].get("model")==MODEL and result[0].get("done") is True and self._identity_and_idle(identity,True,quiesce,reservation))
                    if not owned_resident or failure or unsafe or not marker_owned(marker):raise RuntimeError("generation_or_resource_uncertain")
                    receipts.append(validate_response(result[0],plan));all_samples.append(values)
                self._fresh_effect(phase="unload",t=t,rm=rm,paging=paging,baseline=baseline,entry=entry,identity=identity,marker=marker,reservation=reservation,quiesce=quiesce,marker_owned=marker_owned)
                self.local.post("/api/generate",{"model":MODEL,"prompt":"","keep_alive":0,"stream":False},timeout=20)
                if not self._identity_and_idle(identity,False,quiesce,reservation):raise RuntimeError("unload_unconfirmed")
                owned_resident=False;after=[]
                for _ in range(3):time.sleep(.5);after.append(sample(rm,paging))
                profile=derived_profile(baseline,all_samples[0],all_samples[1],after,receipts,plan);atomic_new(self.profile,profile);outcome="PASS_PENDING_REVIEW";reason="Profile measured; independent review required before resource guard relaxation."
        except Exception as exc:outcome="UNCERTAIN" if started else "PENDING";reason=type(exc).__name__+": calibration not certified."
        finally:
            if owned_resident and reservation is not None and not inflight and marker_owned(marker):
                try:
                    with Paging() as cleanup_paging:
                        time.sleep(.5)
                        self._fresh_effect(phase="unload",t=t,rm=rm,paging=cleanup_paging,baseline=baseline,entry=entry,identity=identity,marker=marker,reservation=reservation,quiesce=quiesce,marker_owned=marker_owned)
                        self.local.post("/api/generate",{"model":MODEL,"prompt":"","keep_alive":0,"stream":False},timeout=20)
                except Exception:pass
            if marker is not None and started:
                try:safe_cleanup=safe_cleanup and not inflight and self._identity_and_idle(identity,False,quiesce,reservation)
                except Exception:safe_cleanup=False
            if reservation is not None and safe_cleanup:rm.release_active_task(reservation)
            if marker is not None and safe_cleanup and marker_owned(marker):release_pause(marker)
            if not safe_cleanup:outcome="UNCERTAIN";reason="Generation/cleanup uncertain; admission interlock retained for safe reconciliation."
            t=dict(t,cleanup_pending=not safe_cleanup)
            if outcome=="UNCERTAIN" and safe_cleanup:outcome="UNCERTAIN_CLEANED"
            self._update(t,outcome,reason)

CALIBRATION=Calibration()
