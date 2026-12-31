"""On-demand, cached provider quota telemetry; no model calls or session-log scraping."""
from __future__ import annotations
import datetime,json,math,os,shutil,subprocess,threading,time
import resource_manager
import codex_quota

def _reset(value):
    try:
        if type(value) in (float,int) and math.isfinite(value):
            parsed=datetime.datetime.fromtimestamp(value,datetime.timezone.utc)
        elif isinstance(value,str) and len(value)<64:
            parsed=datetime.datetime.fromisoformat(value.replace("Z","+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:return None
        else:return None
        return parsed.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")
    except (ValueError,OverflowError,OSError):pass
    return None


def parse_usage(raw):
    obj=json.loads(raw)
    if not isinstance(obj,dict) or obj.get("status")!="SUCCESS":raise ValueError("usage unavailable")
    try:groups=obj["command"]["data"]["groups"]
    except (KeyError,TypeError):raise ValueError("invalid quota schema")
    if not isinstance(groups,list):raise ValueError("invalid quota groups")
    result={};names={"Gemini Models":"gemini","Claude and GPT models":"claude_gpt"}
    for group in groups:
        if not isinstance(group,dict):raise ValueError("invalid quota group")
        label=names.get(group.get("name")) if isinstance(group.get("name"),str) else None
        if not label:continue
        if label in result:raise ValueError("duplicate quota group")
        buckets=group.get("buckets")
        if not isinstance(buckets,list):raise ValueError("invalid quota buckets")
        windows={};seen=set()
        for b in buckets:
            if not isinstance(b,dict):raise ValueError("invalid quota bucket")
            v=b.get("window");key={"5h":"short","weekly":"weekly"}.get(v) if isinstance(v,str) else None
            if not key:continue
            if key in seen:raise ValueError("duplicate quota window")
            seen.add(key);fraction=b.get("remaining_fraction")
            if type(fraction) in (float,int) and 0<=fraction<=1 and math.isfinite(fraction):
                windows[key]={"remaining_fraction":fraction,"reset_at":_reset(b.get("reset_time"))}
        result[label]=windows
    if not any(result.values()):raise ValueError("no verified windows")
    return result


def _quota_pool_telemetry(windows,*,source,measured_epoch,measured_at,now):
    age=None
    if type(measured_epoch) in (int,float) and type(now) in (int,float):
        try:
            if math.isfinite(measured_epoch) and math.isfinite(now):age=now-measured_epoch
        except OverflowError:pass
    freshness="UNKNOWN" if age is None else "STALE" if age<0 or age>600 else "FRESH"
    rows={}
    for name,minutes in (("short",300),("weekly",10080)):
        value=windows.get(name) if isinstance(windows,dict) else None
        value=value if isinstance(value,dict) else {}
        fraction=value.get("remaining_fraction")
        if type(fraction) not in (int,float) or not 0<=fraction<=1 or not math.isfinite(fraction):fraction=None
        reset=_reset(value.get("reset_at"));reset_epoch=None
        if reset:
            try:reset_epoch=datetime.datetime.fromisoformat(reset).timestamp()
            except (ValueError,OverflowError,OSError):pass
        if freshness!="FRESH":state=freshness
        elif fraction is None or reset_epoch is None:state="UNKNOWN"
        elif reset_epoch<=now:state="RESET_ELAPSED"
        elif fraction==0:state="EXHAUSTED"
        else:state="AVAILABLE"
        rows[name]={"window_minutes":minutes,"remaining_fraction":fraction,"unit":"fraction","reset_at":reset,"state":state}
    states={v["state"] for v in rows.values()}
    complete=states<={"AVAILABLE","EXHAUSTED"}
    pool_state="EXHAUSTED" if "EXHAUSTED" in states else "AVAILABLE" if complete else "STALE" if "STALE" in states else "RESET_ELAPSED" if "RESET_ELAPSED" in states else "UNKNOWN"
    return {"source":source,"observed_at":measured_at,"freshness":freshness,"windows":rows,"routing_data_complete":complete,"quota_eligible":states=={"AVAILABLE"},"state":pool_state}


def _quota_telemetry(data,codex_data,now):
    data=data if isinstance(data,dict) else {};codex_data=codex_data if isinstance(codex_data,dict) else {}
    groups=data.get("groups");groups=groups if isinstance(groups,dict) else {}
    out={name:_quota_pool_telemetry(groups.get(name),source="agy usage --json",measured_epoch=data.get("measured_epoch"),measured_at=data.get("measured_at"),now=now) for name in ("gemini","claude_gpt")}
    out["codex"]=_quota_pool_telemetry(codex_data.get("windows"),source="Codex app-server account/rateLimits/read",measured_epoch=codex_data.get("measured_epoch"),measured_at=codex_data.get("measured_at"),now=now)
    return out


def _query():
    exe=shutil.which("agy")
    if not exe:raise RuntimeError("Antigravity CLI no disponible.")
    env={k:os.environ[k] for k in ("SystemRoot","WINDIR","PATH","PATHEXT","USERPROFILE","HOME","APPDATA","LOCALAPPDATA","TEMP","TMP","USERNAME","USERDOMAIN","HOMEDRIVE","HOMEPATH","COMSPEC") if k in os.environ}
    r=subprocess.run([exe,"usage","--json"],env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=12,encoding="utf-8",errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if r.returncode or len(r.stdout.encode())>32768:raise RuntimeError("Telemetría de cuotas no verificada.")
    return parse_usage(r.stdout)

class QuotaCache:
    def __init__(self,query=_query,memory=lambda:resource_manager.get_manager().measure_memory(),codex_query=None):
        self.query=query;self.memory=memory;self.codex_query=codex_query;self.codex_data=None;self.codex_reason="Codex: consulta oficial pendiente.";self.lock=threading.RLock();self.data=None;self.last_attempt=0;self.reason="Pulsa Actualizar cuotas para consultar Antigravity."
    def status(self,refresh=False):
        with self.lock:
            now=time.time()
            if refresh and now-self.last_attempt>=120:
                self.last_attempt=now
                mem=self.memory();free=mem.get("free_gb")
                # Read-only CLI baseline was ~194 MiB RSS; retain system headroom.
                if type(free) not in (int,float) or not math.isfinite(free) or free<.9:
                    self.reason="Memoria insuficiente para una consulta adicional; se conserva la última lectura."
                else:
                    try:self.data={"groups":self.query(),"measured_at":datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),"measured_epoch":time.time()};self.reason="Cuota oficial Antigravity, fracción restante."
                    except Exception:self.reason="No se pudo verificar la cuota; se conserva la última lectura."
                if self.codex_query is not None:
                    try:
                        groups=self.codex_query();self.codex_data={"windows":groups,"measured_at":datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),"measured_epoch":time.time()};self.codex_reason="Cuenta Codex CLI configurada (no cuota Dot)."
                    except Exception:self.codex_reason="Codex: lectura diferida o no disponible; se conserva la ultima lectura verificada."
            now=time.time() # freshness is measured after the bounded provider metadata queries
            age=now-self.data["measured_epoch"] if self.data else None
            codex_age=now-self.codex_data["measured_epoch"] if self.codex_data else None
            return {"status":"ok","source":"agy usage --json","groups":self.data["groups"] if self.data else None,
                    "measured_at":self.data["measured_at"] if self.data else None,"age_seconds":round(max(0,age)) if age is not None else None,
                    "stale":age is None or age<0 or age>600,"reason":self.reason,"codex":self.codex_reason,"codex_windows":self.codex_data["windows"] if self.codex_data else None,"codex_measured_at":self.codex_data["measured_at"] if self.codex_data else None,"codex_stale":codex_age is None or codex_age<0 or codex_age>600,"codex_source":"Codex app-server account/rateLimits/read","tokens":None,
                    "local":"Sin cuota de proveedor; presupuesto RAM/VRAM separado.",
                    "quota_telemetry":_quota_telemetry(self.data,self.codex_data,now)}

QUOTAS=QuotaCache(codex_query=codex_quota.query_limits)
