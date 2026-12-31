"""Explicit local model request, separate from Ollama server lifecycle.
No automatic inference, loading after restart, downloads, or forced unload."""
from __future__ import annotations
import json,os,secrets,threading,time,urllib.request,math
from pathlib import Path
import ollama_lifecycle as lifecycle
import resource_manager

def _post(path,body,timeout=30):
    request=urllib.request.Request(lifecycle.URL+path,data=json.dumps(body).encode("utf-8"),headers={"Content-Type":"application/json"},method="POST")
    with lifecycle.OPENER.open(request,timeout=timeout) as response:
        data=json.loads(response.read(262144))
        if not isinstance(data,dict):raise RuntimeError("invalid Ollama response")
        return data

def _model_names(tags):
    return [m["name"] for m in tags.get("models",[]) if isinstance(m,dict) and isinstance(m.get("name"),str)]

class LocalModelControl:
    def __init__(self,state_path=None,manager=lifecycle.MANAGER,api=lifecycle._api,post=_post,resources=resource_manager.get_manager):
        self.path=state_path or Path(os.environ.get("LOCALAPPDATA",str(Path.home()/"AppData/Local")))/"JardinZen"/"ollama_model_request.json"
        self.manager=manager;self.api=api;self.post=post;self.resources=resources
        self.lock=threading.RLock();self.tokens={};self.owned_model=None
    def _read(self):
        try:
            value=json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(value,dict) and type(value.get("requested")) is bool and (value.get("model") is None or isinstance(value.get("model"),str)):
                return {k:value.get(k) for k in ("requested","model","updated_at","reason")}
        except (OSError,ValueError):pass
        return {"requested":False,"model":None,"updated_at":None,"reason":"Modelo local desactivado por defecto."}
    def _save(self,requested,model,reason):
        value={"requested":requested,"model":model,"updated_at":time.time(),"reason":reason}
        self.path.parent.mkdir(parents=True,exist_ok=True)
        tmp=self.path.with_name(self.path.name+"."+secrets.token_hex(6)+".tmp")
        try:
            tmp.write_text(json.dumps(value,separators=(",",":")),encoding="utf-8")
            os.replace(tmp,self.path)
        finally:
            if tmp.exists():tmp.unlink()
        return value
    def _snapshot(self):
        tags=self.api("/api/tags");ps=self.api("/api/ps")
        if not isinstance(tags,dict) or not isinstance(tags.get("models"),list) or not isinstance(ps,dict) or not isinstance(ps.get("models"),list):return None,None
        return tags,ps
    def status(self,authorize=False,quiesced=False):
        with self.lock:
            request=self._read();tags,ps=self._snapshot()
            installed=_model_names(tags) if tags else None
            resident=_model_names(ps) if ps else None
            model=request["model"]
            own=self.manager.status(quiesced=quiesced).get("owned") is True
            reason=request.get("reason")
            effective=model in resident if model and resident is not None else False if resident is not None else None
            result={"status":"ok","requested":request["requested"],"model":model,"installed":installed,"resident":resident,"effective":effective,
                    "server_owned":own,"quiesced":quiesced,"reason":reason,"retention_seconds":300,
                    "can_request":owned_and_known(own,installed,resident)}
            if authorize:
                now=time.monotonic();self.tokens={k:v for k,v in self.tokens.items() if v>now}
                if len(self.tokens)<32:
                    token=secrets.token_urlsafe(24);self.tokens[token]=now+60;result["operator_nonce"]=token
            return result
    def control(self,requested,model,token,quiesce):
        with self.lock,self.manager.lock:
            expiry=self.tokens.pop(token,None) if isinstance(token,str) else None
            if expiry is None or expiry<=time.monotonic() or type(requested) is not bool or not isinstance(model,str) or not model:
                raise PermissionError("operator nonce/action invalid")
            tags,ps=self._snapshot()
            if not tags or not ps or model not in _model_names(tags):
                return {"status":"blocked","reason":"Modelo no acreditado entre los instalados."}
            if not requested and self.owned_model is not None and self.owned_model[0]!=model:
                return {"status":"blocked","reason":"Selecciona el modelo propio actualmente residente para descargarlo."}
            self._save(requested,model,"Solicitud registrada; estado efectivo pendiente.")
            snap=self.manager.inspect()
            if not self.manager._owned(snap):
                return self._blocked(requested,model,"Servidor no gestionado por Jardín; no se toca.")
            if not quiesce():
                return self._blocked(requested,model,"Pausa despacho y espera cero trabajos activos para cambiar residencia.")
            if any(x.get("state")=="Established" for x in snap["connections"]):
                return self._blocked(requested,model,"Hay conexiones Ollama activas; espera.")
            loaded=_model_names(ps)
            if not requested:
                if model not in loaded:
                    self._save(False,model,"Modelo no residente.")
                    return {"status":"ok","effective":False}
                if self.owned_model!=(model,self.manager.identity):
                    return self._blocked(False,model,"Residencia ajena o identidad perdida; no descargar.")
                if loaded!=[model]:return self._blocked(False,model,"Otros modelos residentes; no descargar.")
                rm=self.resources();reservation="operator-unload-"+secrets.token_hex(8)
                decision=rm.reserve_task_atomic(reservation,"control_plane",rm.snapshot(use_cache=False))
                if not decision.get("admitted"):
                    return self._blocked(False,model,"Trabajo activo; descarga bloqueada.")
                try:
                    check=self.manager.inspect();current=self.api("/api/ps")
                    if not quiesce(reservation) or not self.manager._owned(check) or not isinstance(current,dict) or _model_names(current)!=[model] or any(x.get("state")=="Established" for x in check["connections"]):
                        return self._blocked(False,model,"Estado cambió; descarga cancelada.")
                    self.post("/api/generate",{"model":model,"prompt":"","keep_alive":0,"stream":False})
                    after=self.api("/api/ps")
                    if not isinstance(after,dict) or model in _model_names(after):
                        return self._blocked(False,model,"Descarga no confirmada; no forzar.")
                    self.owned_model=None;self._save(False,model,"Descarga del modelo propio verificada.")
                    return {"status":"ok","effective":False}
                finally:rm.release_active_task(reservation)
            if loaded:return self._blocked(True,model,"Ya hay modelos residentes; no adoptar ni sobrecargar.")
            # Model metadata only: verify a generative capability before loading.
            show=self.post("/api/show",{"model":model},timeout=5)
            if "completion" not in show.get("capabilities",[]):
                return self._blocked(True,model,"Modelo generativo no acreditado.")
            entry=next((m for m in tags["models"] if m.get("name")==model),{})
            disk_size=entry.get("size")
            rm=self.resources();s=rm.snapshot(use_cache=False)
            free=s.get("memory",{}).get("free_gb");vram=s.get("gpu",{}).get("vram_free_mb")
            budget=s.get("concurrency",{}).get("budgets",{}).get("local_llm",{})
            if not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in (disk_size,free,vram,budget.get("max_vram_mb"))):
                return self._blocked(True,model,"RAM, VRAM o huella de modelo desconocidas.")
            # Existing local-LLM guard remains authoritative. The model archive
            # size plus margin is a conservative preflight, not a certified footprint.
            if free<2.6 or s.get("pressure_mode")!="NORMAL" or s.get("workload",{}).get("interactive_heavy_active") or s.get("power",{}).get("power_source")!="AC":
                return self._blocked(True,model,"Guard vigente local: RAM/energía/presión no permiten cargar el modelo.")
            if disk_size/2**20+512>min(vram,budget["max_vram_mb"]):
                return self._blocked(True,model,"Presupuesto VRAM no acredita huella del modelo.")
            reservation="operator-model-"+secrets.token_hex(8)
            decision=rm.reserve_task_atomic(reservation,"local_llm",s)
            if not decision.get("admitted"):
                return self._blocked(True,model,"Admisión rechazada: "+str(decision.get("reason","sin presupuesto")))
            try:
                # STOP/queue was checked before reservation; recheck process identity,
                # residents and connections immediately. Resource reservation stays held.
                check=self.manager.inspect();current=self.api("/api/ps");memory=rm.measure_memory()
                if not quiesce(reservation) or not self.manager._owned(check) or not isinstance(current,dict) or current.get("models")!=[] or any(x.get("state")=="Established" for x in check["connections"]) or not isinstance(memory.get("free_gb"),(int,float)) or memory["free_gb"]<2.6:
                    return self._blocked(True,model,"Estado cambió antes de cargar; no se ejecutó.")
                self.post("/api/generate",{"model":model,"prompt":"","keep_alive":"5m","stream":False},timeout=45)
                after=self.api("/api/ps")
                if not isinstance(after,dict) or _model_names(after)!=[model]:
                    return self._blocked(True,model,"Carga no confirmada; no repetir automáticamente.")
                self.owned_model=(model,dict(self.manager.identity))
                rm.mark_model_used(model);self._save(True,model,"Modelo propio residente; expiración ociosa 5 minutos.")
                return {"status":"ok","effective":True}
            finally:rm.release_active_task(reservation)
    def _blocked(self,requested,model,reason):
        self._save(requested,model,reason)
        return {"status":"blocked","reason":reason}

def owned_and_known(owned,installed,resident):
    return owned and isinstance(installed,list) and isinstance(resident,list)

MODEL_CONTROL=LocalModelControl()
