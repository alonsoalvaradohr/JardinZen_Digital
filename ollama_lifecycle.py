"""JardinZen's local Ollama lifecycle: never adopts or terminates another application."""
from __future__ import annotations
import json
import hashlib
import re
import ctypes
import contextlib
import os
import pathlib
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request

PORT=11434
URL="http://127.0.0.1:11434"
PS=r"""
$ErrorActionPreference='Stop'
$me=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$ps=@(Get-CimInstance Win32_Process -Filter "Name='ollama.exe' OR Name='ollama app.exe'" | ForEach-Object {
 $p=$_; $s=Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid
 [pscustomobject]@{pid=[int]$p.ProcessId;parent=[int]$p.ParentProcessId;name=$p.Name;exe=$p.ExecutablePath;created=$p.CreationDate.ToUniversalTime().ToString('o');owner=$s.Sid;session=[int]$p.SessionId;serve=($p.CommandLine -match '^"?[^\r\n]+ollama\.exe"? serve$')}
})
$conn=@(Get-NetTCPConnection -LocalPort 11434 -ErrorAction SilentlyContinue | Where-Object State -in @('Listen','Established') | ForEach-Object {
 [pscustomobject]@{state=[string]$_.State;local=$_.LocalAddress;pid=[int]$_.OwningProcess}
})
@{owner=$me;processes=$ps;connections=$conn} | ConvertTo-Json -Depth 4 -Compress
"""
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))

def _inspect():
    if os.name!="nt":raise RuntimeError("windows_required")
    reply=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",PS],
        capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=12,
        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if reply.returncode!=0:raise RuntimeError("process_identity_unavailable")
    value=json.loads(reply.stdout)
    if not isinstance(value,dict) or not value.get("owner") or not isinstance(value.get("processes"),list) or not isinstance(value.get("connections"),list):
        raise RuntimeError("process_identity_invalid")
    return value

def _api(path):
    try:
        with OPENER.open(URL+path,timeout=2) as r:
            value=json.loads(r.read(262144))
            return value if isinstance(value,dict) else None
    except (OSError,ValueError):return None

def _hash_executable(path):
    p=pathlib.Path(path)
    if not _valid_exe(p) or p.stat().st_nlink!=1:raise RuntimeError("unsafe_executable")
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
    return h.hexdigest()

def _host_identity(pid=None):
    pid=os.getpid() if pid is None else int(pid)
    ps=r"""
$ErrorActionPreference='Stop'
$p=Get-CimInstance Win32_Process -Filter "ProcessId=__PID__"
if(-not $p){exit 2}
$o=Invoke-CimMethod -InputObject $p -MethodName GetOwnerSid
$b=(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToUniversalTime().ToString('o')
@{pid=[int]$p.ProcessId;created=$p.CreationDate.ToUniversalTime().ToString('o');session=[int]$p.SessionId;owner=$o.Sid;boot=$b} | ConvertTo-Json -Compress
""".replace("__PID__",str(pid))
    r=subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",ps],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=12,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if r.returncode!=0:return None
    try:return json.loads(r.stdout)
    except ValueError:return None

def _pid_gone(pid):
    # Access denied/unknown is not proof of exit; PID reuse is conservatively live.
    k=ctypes.windll.kernel32;k.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong];k.OpenProcess.restype=ctypes.c_void_p
    k.CloseHandle.argtypes=[ctypes.c_void_p];k.CloseHandle.restype=ctypes.c_int
    k.SetLastError.argtypes=[ctypes.c_ulong];k.SetLastError(0)
    h=k.OpenProcess(0x100000,False,int(pid))
    if h:k.CloseHandle(h);return False
    return k.GetLastError()==87

class _ObservedProcess:
    """Reopened handle allows only observation/wait, never termination."""
    def __init__(self,pid):
        self.pid=int(pid);self.k=ctypes.windll.kernel32
        self.k.OpenProcess.argtypes=[ctypes.c_ulong,ctypes.c_int,ctypes.c_ulong];self.k.OpenProcess.restype=ctypes.c_void_p
        self.k.WaitForSingleObject.argtypes=[ctypes.c_void_p,ctypes.c_ulong];self.k.WaitForSingleObject.restype=ctypes.c_ulong
        self.k.CloseHandle.argtypes=[ctypes.c_void_p];self.k.CloseHandle.restype=ctypes.c_int
        self.handle=self.k.OpenProcess(0x100000|0x1000,False,self.pid)
        if not self.handle:raise RuntimeError("process_handle_unavailable")
    def poll(self):
        status=self.k.WaitForSingleObject(self.handle,0)
        if status==0:return 0
        if status==258:return None
        raise RuntimeError("process_wait_unknown")
    def wait(self,timeout):
        status=self.k.WaitForSingleObject(self.handle,int(timeout*1000))
        if status!=0:raise subprocess.TimeoutExpired("observed process",timeout)
        return 0
    def close(self):
        if self.handle:self.k.CloseHandle(self.handle);self.handle=None

def _seal(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()

def _journal_path():
    return pathlib.Path(os.environ.get("LOCALAPPDATA",str(pathlib.Path.home()/"AppData/Local")))/"JardinZen"/"ollama_launch_journal.json"

def _valid_host(h):
    return isinstance(h,dict) and set(h)=={"pid","created","session","owner","boot"} and type(h["pid"]) is int and h["pid"]>0 and type(h["session"]) is int and h["session"]>=0 and all(isinstance(h[k],str) and h[k] for k in ("created","owner","boot"))

def _valid_identity(i):
    return isinstance(i,dict) and set(i)=={"pid","parent","name","exe","created","owner","session","serve"} and type(i["pid"]) is int and i["pid"]>0 and type(i["parent"]) is int and i["parent"]>0 and i["name"].lower()=="ollama.exe" and i["serve"] is True and type(i["session"]) is int and all(isinstance(i[k],str) and i[k] for k in ("exe","created","owner"))

def _valid_journal(value):
    if not isinstance(value,dict):return False
    keys={"schema","nonce","phase","launch_owner","controller","exe","exe_sha256","parallelism","identity","port","seal"}
    if set(value)!=keys or value.get("schema")!=1 or value.get("port")!="127.0.0.1:11434" or value.get("phase") not in {"PENDING","SEALED","RETIRED"}:return False
    if not isinstance(value.get("nonce"),str) or not re.fullmatch(r"[0-9a-f]{32}",value["nonce"]):return False
    if not _valid_host(value["launch_owner"]) or not _valid_host(value["controller"]) or not isinstance(value["exe"],str) or not isinstance(value["exe_sha256"],str) or not re.fullmatch(r"[0-9a-f]{64}",value["exe_sha256"]):return False
    if value["parallelism"]!=1:return False
    a,b=value["launch_owner"],value["controller"]
    if any(a[k]!=b[k] for k in ("owner","session","boot")):return False
    i=value["identity"]
    if value["phase"]=="SEALED" and (not _valid_identity(i) or i["parent"]!=a["pid"] or i["owner"]!=a["owner"] or i["session"]!=a["session"] or os.path.normcase(i["exe"])!=os.path.normcase(value["exe"])):return False
    if value["phase"]=="PENDING" and i is not None:return False
    return value["seal"]==_seal({k:v for k,v in value.items() if k!="seal"})

def _unsafe_stat(st):
    return bool(getattr(st,"st_file_attributes",0)&0x400 or st.st_nlink!=1)
def _same_file(a,b):
    return a.st_dev==b.st_dev and a.st_ino==b.st_ino
def _safe_parent(path):
    for parent in [path.parent,*path.parent.parents]:
        if parent.is_symlink() or getattr(parent.lstat(),"st_file_attributes",0)&0x400:raise RuntimeError("journal_parent_unsafe")
def _journal_read(path):
    if path is None:return None
    try:
        _safe_parent(path);st=path.lstat()
        if path.is_symlink() or _unsafe_stat(st) or st.st_size>16384:raise RuntimeError("journal_unsafe")
        with path.open("rb") as f:
            opened=os.fstat(f.fileno())
            if _unsafe_stat(opened) or not _same_file(st,opened):raise RuntimeError("journal_changed")
            data=f.read(16385);end=os.fstat(f.fileno())
        after=path.lstat()
        if len(data)>16384 or _unsafe_stat(after) or not _same_file(st,after) or not _same_file(st,end) or st.st_mtime_ns!=after.st_mtime_ns or st.st_size!=after.st_size:raise RuntimeError("journal_changed")
        value=json.loads(data)
        if not _valid_journal(value):raise RuntimeError("journal_invalid")
        return value
    except FileNotFoundError:return None

def _journal_write(path,value):
    value=dict(value);value.pop("seal",None);value["seal"]=_seal(value)
    if not _valid_journal(value):raise RuntimeError("journal_invalid")
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+"."+secrets.token_hex(6)+".tmp")
    try:
        with tmp.open("x",encoding="utf-8") as stream:json.dump(value,stream,separators=(",",":"),sort_keys=True);stream.flush();os.fsync(stream.fileno())
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)
    return value

@contextlib.contextmanager
def _journal_lock(path):
    # A single OS lock serializes ownership transfer and launch across watchdog restarts.
    if path is None:yield;return
    import msvcrt
    lock=path.with_name(path.name+".lock");lock.parent.mkdir(parents=True,exist_ok=True);_safe_parent(lock)
    try:
        before=lock.lstat()
        if lock.is_symlink() or _unsafe_stat(before):raise RuntimeError("journal_lock_unsafe")
        f=lock.open("r+b")
    except FileNotFoundError:
        f=lock.open("x+b");before=os.fstat(f.fileno())
    with f:
        opened=os.fstat(f.fileno());after=lock.lstat()
        if _unsafe_stat(opened) or _unsafe_stat(after) or not _same_file(before,opened) or not _same_file(opened,after):raise RuntimeError("journal_lock_changed")
        f.seek(0,os.SEEK_END)
        if f.tell()==0:f.write(b"0");f.flush()
        f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        try:yield
        finally:f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def _same(a,b):
    return all(a.get(k)==b.get(k) for k in ("pid","parent","name","exe","created","owner","session","serve"))

def _identity(snapshot,pid):
    return next((x for x in snapshot["processes"] if x.get("pid")==pid),None)

def _listeners(snapshot):
    return [x for x in snapshot["connections"] if x.get("state")=="Listen"]

def _valid_exe(path):
    p=pathlib.Path(path)
    if p.name.lower()!="ollama.exe" or not p.is_file():return False
    return not getattr(p.stat(follow_symlinks=False),"st_file_attributes",0)&0x400

def _exe():
    root=pathlib.Path(os.environ.get("LOCALAPPDATA",""))/"Programs"/"Ollama"/"ollama.exe"
    return str(root.resolve()) if _valid_exe(root) else None

def _port_free():
    try:
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            if os.name=="nt" and hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
            sock.bind(("127.0.0.1",PORT))
        return True
    except OSError:return False

def _launch(exe):
    # A private hidden console allows Ctrl+C to only the console we created.
    si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=0
    env={k:os.environ[k] for k in ("SystemRoot","WINDIR","PATH","PATHEXT","USERPROFILE","HOME","APPDATA","LOCALAPPDATA","TEMP","TMP","USERNAME","USERDOMAIN","HOMEDRIVE","HOMEPATH","COMSPEC","OLLAMA_MODELS") if k in os.environ}
    env["OLLAMA_HOST"]="127.0.0.1:11434"
    env["OLLAMA_NUM_PARALLEL"]="1";env["OLLAMA_MAX_LOADED_MODELS"]="1"
    return subprocess.Popen([exe,"serve"],cwd=str(pathlib.Path(exe).parent),env=env,
        stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NEW_CONSOLE,startupinfo=si)

def _stop_owned(process,identity):
    # The helper attaches only to this launch's private console and checks all
    # attached PIDs before requesting a graceful Ctrl+C. No terminate/kill fallback.
    payload=json.dumps(identity,separators=(",",":"))
    res=subprocess.run([sys.executable,"-B",__file__,"--graceful-stop"],input=payload,text=True,
        capture_output=True,timeout=12,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if res.returncode!=0:return False
    try:process.wait(timeout=12)
    except subprocess.TimeoutExpired:return False
    return True

def _stop_recovered(process,identity):
    payload=json.dumps(identity,separators=(",",":"))
    res=subprocess.run([sys.executable,"-B",__file__,"--graceful-stop-recovered"],input=payload,text=True,capture_output=True,timeout=20,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if res.returncode!=0:return False
    try:process.wait(timeout=20)
    except subprocess.TimeoutExpired:return False
    return True

def _graceful_helper(recovered=False):
    identity=json.loads(sys.stdin.read(4096))
    snap=_inspect();actual=_identity(snap,identity["pid"])
    if not actual or not _same(actual,identity) or actual["owner"]!=snap["owner"]:return 2
    if recovered:
        j=_journal_read(_journal_path());parent=_host_identity(os.getppid())
        if not j or j["phase"]!="SEALED" or j["controller"]!=parent or not _same(j["identity"],identity) or _hash_executable(identity["exe"])!=j["exe_sha256"] or not _pid_gone(j["launch_owner"]["pid"]):return 2
    elif actual["parent"]!=os.getppid():return 2
    models=_api("/api/ps")
    if models is None or models.get("models")!=[]:return 3
    if any(x.get("state")=="Established" for x in snap["connections"]):return 4
    k=ctypes.windll.kernel32
    k.FreeConsole()
    if not k.AttachConsole(int(identity["pid"])):return 5
    try:
        values=(ctypes.c_ulong*32)();count=k.GetConsoleProcessList(values,32)
        if count<1 or count>32 or not set(values[:count])<={int(identity["pid"]),os.getpid()} or int(identity["pid"]) not in values[:count]:
            return 6
        if not k.SetConsoleCtrlHandler(None,True):return 7
        if not k.GenerateConsoleCtrlEvent(0,0):return 8
        time.sleep(.5)
        return 0
    finally:k.FreeConsole()

class OllamaLifecycle:
    def __init__(self,inspect=_inspect,api=_api,exe=_exe,launch=_launch,stop=_stop_owned,port_free=_port_free,state_path=None,journal_path=None,host_identity=_host_identity,pid_gone=_pid_gone,hash_exe=_hash_executable,open_process=_ObservedProcess,stop_recovered=_stop_recovered):
        self.inspect=inspect;self.api=api;self.exe=exe;self.launch=launch;self.stop=stop;self.port_free=port_free
        self.lock=threading.RLock();self.process=None;self.identity=None;self.expected_exe=None;self.launched_at=None;self.tokens={}
        self.state_path=pathlib.Path(state_path) if state_path is not None else None
        self._requested=False;self.boot_checked=False;self.boot_reason=None;self.profiled_parallelism=None
        self.journal_path=pathlib.Path(journal_path) if journal_path is not None else None;self.host_identity=host_identity;self.pid_gone=pid_gone;self.hash_exe=hash_exe;self.open_process=open_process;self.stop_recovered=stop_recovered
        self.recovered=False;self.journal=None;self.host=None
    def requested(self):
        if self.state_path is None:return self._requested
        try:
            if self.state_path.stat().st_size>1024:return False
            value=json.loads(self.state_path.read_text(encoding="utf-8"))
            return isinstance(value,dict) and set(value)=={"schema","requested"} and value["schema"]==1 and value["requested"] is True
        except (OSError,ValueError):return False
    def _save(self,on):
        if self.state_path is not None:
            self.state_path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.state_path.with_name(self.state_path.name+"."+secrets.token_hex(8)+".tmp")
            try:
                with tmp.open("x",encoding="utf-8") as stream:
                    json.dump({"schema":1,"requested":on},stream,separators=(",",":"));stream.flush();os.fsync(stream.fileno())
                os.replace(tmp,self.state_path)
            finally:tmp.unlink(missing_ok=True)
        self._requested=on
    def restore_on_boot(self,admit,quiesce):
        # Existing visor/watchdog has one owner. No new service, no adoption,
        # no model loading and no retry loop (manual retry remains possible).
        with self.lock:
            if self.boot_checked:return {"status":"skipped","reason":"boot_already_checked"}
            self.boot_checked=True
            if not self.requested():return {"status":"skipped","reason":"requested_off"}
            try:
                state=self.status(quiesced=quiesce())
                if state.get("owned") is True and state.get("online") is True:return {"status":"ok","action":"reconciled"}
                if not state.get("can_start"):
                    self.boot_reason=state.get("reason");return {"status":"blocked","reason":self.boot_reason}
                if admit() is not True:
                    self.boot_reason="Arranque diferido: recursos o trabajo activo no acreditados.";return {"status":"blocked","reason":self.boot_reason}
                result=self._start(quiesce)
                self.boot_reason=result.get("reason") if result.get("status")=="blocked" else None
                return result
            except Exception:
                self.boot_reason="Arranque no acreditado. No se reintenta automaticamente.";return {"status":"blocked","reason":self.boot_reason}
    def _start(self,quiesce):
        exe=self.exe();snap=self.inspect()
        if snap["processes"] or _listeners(snap) or not exe or not self.port_free():return {"status":"blocked","reason":"Puerto o proceso cambio."}
        with _journal_lock(self.journal_path):
            snap=self.inspect()
            if snap["processes"] or _listeners(snap) or not self.port_free():return {"status":"blocked","reason":"Puerto o proceso cambio."}
            if self.journal_path is not None:
                self.host=self.host_identity()
                if not _valid_host(self.host):raise RuntimeError("launch_owner_unknown")
                prior=_journal_read(self.journal_path)
                if prior and prior["phase"]!="RETIRED" and prior["controller"]["boot"]==self.host["boot"] and prior["controller"]["pid"]!=self.host["pid"] and not self.pid_gone(prior["controller"]["pid"]):return {"status":"blocked","reason":"Previous controller still alive."}
                self.journal=_journal_write(self.journal_path,{"schema":1,"nonce":secrets.token_hex(16),"phase":"PENDING","launch_owner":self.host,"controller":self.host,"exe":exe,"exe_sha256":self.hash_exe(exe),"parallelism":1,"identity":None,"port":"127.0.0.1:11434"})
            self.expected_exe=exe;self.identity=None;self.launched_at=time.monotonic();self.recovered=False;self.process=self.launch(exe)
        self.profiled_parallelism=1 if self.launch is _launch or self.journal_path is not None else None
        observed=self.status(quiesced=quiesce())
        if observed.get("owned") is True and observed.get("online") is True:return {"status":"ok","action":"started"}
        if self.process.poll() is None:return {"status":"pending","action":"starting","reason":"Iniciando servidor propio; consulta estado hasta verificar."}
        return {"status":"blocked","reason":"Proceso termino antes de verificar; no se inicia otra instancia automaticamente."}
    def _reconcile_own_launch(self,snap):
        # The retained Popen handle is the only adoption path; never adopt
        # another tray/server solely on name or listener.
        if self.process is None or self.process.poll() is not None or not self.expected_exe:return
        actual=_identity(snap,self.process.pid)
        if (not actual or actual.get("parent")!=os.getpid() or actual.get("owner")!=snap.get("owner")
                or not actual.get("created") or not actual.get("exe")
                or os.path.normcase(actual["exe"])!=os.path.normcase(self.expected_exe)):
            return
        if self.identity is None:
            if self.journal_path is not None:
                with _journal_lock(self.journal_path):
                    current=_journal_read(self.journal_path)
                    if not self.journal or current!=self.journal or current["phase"]!="PENDING" or not _valid_identity(actual) or actual["session"]!=self.host["session"]:return
                    self.journal=_journal_write(self.journal_path,dict(current,phase="SEALED",identity=actual))
            self.identity=actual
        # If a previously recorded identity disagrees, preserve it and fail closed.
    def _recover(self,snap):
        if self.journal_path is None or self.process is not None:return
        with _journal_lock(self.journal_path):
            j=_journal_read(self.journal_path)
            if not j or j["phase"]!="SEALED":return
            i=_identity(snap,j["identity"]["pid"])
            if not i or not _same(i,j["identity"]) or _listeners(snap)!=[{"state":"Listen","local":"127.0.0.1","pid":i["pid"]}] or len(snap["processes"])!=1:return
            host=self.host_identity()
            if not _valid_host(host) or any(host[k]!=j["controller"][k] for k in ("owner","session","boot")) or host["pid"]==j["controller"]["pid"] or not self.pid_gone(j["controller"]["pid"]) or not self.pid_gone(j["launch_owner"]["pid"]):return
            if self.hash_exe(i["exe"])!=j["exe_sha256"]:return
            handle=self.open_process(i["pid"])
            try:
                fresh=self.inspect();actual=_identity(fresh,i["pid"])
                if handle.poll() is not None or not actual or not _same(actual,i) or _listeners(fresh)!=[{"state":"Listen","local":"127.0.0.1","pid":i["pid"]}] or _journal_read(self.journal_path)!=j:return
                self.journal=_journal_write(self.journal_path,dict(j,controller=host))
                self.host=host;self.process=handle;self.identity=i;self.expected_exe=i["exe"];self.profiled_parallelism=j["parallelism"];self.recovered=True
                handle=None
            finally:
                if handle is not None:handle.close()
    def _owned(self,snap):
        self._recover(snap)
        if not self.recovered:self._reconcile_own_launch(snap)
        if self.process is None or self.identity is None or self.process.poll() is not None:return False
        actual=_identity(snap,self.process.pid);listens=_listeners(snap)
        if self.journal_path is not None:
            current=_journal_read(self.journal_path)
            if not self.journal or current!=self.journal or current["phase"]!="SEALED" or current["controller"]!=self.host or not _same(current["identity"],self.identity):return False
        return bool(actual and _same(actual,self.identity) and (self.recovered or actual["parent"]==os.getpid()) and actual["owner"]==snap["owner"]
            and listens==[{"state":"Listen","local":"127.0.0.1","pid":self.process.pid}])
    def status(self,quiesced=False,authorize=False):
        with self.lock:
            try:
                snap=self.inspect();listeners=_listeners(snap);owned=self._owned(snap)
                tags=self.api("/api/tags");ps=self.api("/api/ps")
                online=tags is not None;resident=len(ps["models"]) if ps and isinstance(ps.get("models"),list) else None
                tray=any(str(x.get("name","")).lower()=="ollama app.exe" for x in snap["processes"])
                busy=any(x.get("state")=="Established" for x in snap["connections"])
                launch_pending=self.process is not None and self.process.poll() is None and not owned
                can_start=not launch_pending and not snap["processes"] and not listeners and not online and bool(self.exe()) and self.port_free()
                can_stop=owned and quiesced is True and resident==0 and not busy
                startup_expired=launch_pending and self.launched_at is not None and time.monotonic()-self.launched_at>=35
                if startup_expired:reason="Arranque propio no confirmado después del plazo. No iniciar otra instancia; revisar identidad/puerto."
                elif launch_pending:reason="Iniciando servidor propio; esperando identidad y puerto. No iniciar otra instancia."
                elif tray:reason="Primero salir de Ollama desde su icono de bandeja (Quit)."
                elif listeners and not owned:reason="Servidor ajeno al gestor; no se detendrá."
                elif owned and not quiesced:reason="Pausa el despacho global y espera a que no queden trabajos activos."
                elif owned and (resident!=0 or busy):reason="Modelos o conexiones activas; detener bloqueado."
                elif can_start:reason="Puerto libre; listo para iniciar servidor local gestionado."
                elif can_stop:reason="Servidor propio verificado, sin trabajo ni modelos."
                else:reason="Identidad o estado no demostrado; control bloqueado."
                result={"status":"ok","online":online,"owned":owned,"resident":resident,"can_start":can_start,"can_stop":can_stop,"startup_state":"UNCONFIRMED" if startup_expired else "STARTING" if launch_pending else "READY" if owned and online else "OFF" if can_start else "UNMANAGED","reason":reason}
            except Exception:
                result={"status":"error","online":None,"owned":False,"resident":None,"can_start":False,"can_stop":False,"reason":"No se pudo verificar identidad/puerto."}
            result["requested"]=self.requested();result["boot_reason"]=self.boot_reason
            result["ownership_source"]="RECOVERED_JOURNAL" if result.get("owned") and self.recovered else "LIVE_LAUNCH" if result.get("owned") else "UNVERIFIED"
            if authorize:
                now=time.monotonic()
                self.tokens={k:v for k,v in self.tokens.items() if v>now}
                token=secrets.token_urlsafe(24)
                if len(self.tokens)<32:self.tokens[token]=now+60;result["operator_nonce"]=token
            return result
    def control(self,action,token,quiesce):
        with self.lock:
            expiry=self.tokens.pop(token,None) if isinstance(token,str) else None
            if expiry is None or expiry<=time.monotonic() or action not in ("start","stop"):raise PermissionError("operator_nonce_or_action_invalid")
            state=self.status(quiesced=quiesce())
            self._save(action=="start")
            self.boot_reason=None
            if action=="start":
                if not state["can_start"]:return {"status":"blocked","reason":state["reason"]}
                return self._start(quiesce)
            if state.get("online") is False and state.get("can_start") is True:return {"status":"ok","action":"stopped"}
            if not state["can_stop"]:return {"status":"blocked","reason":state["reason"]}
            # Quiesce and identity rechecked just before the graceful request.
            snap=self.inspect();ps=self.api("/api/ps")
            if not self._owned(snap) or not quiesce() or not ps or ps.get("models")!=[] or any(x.get("state")=="Established" for x in snap["connections"]):
                return {"status":"blocked","reason":"Trabajo o identidad cambió; parada denegada."}
            if self.journal_path is not None and self.hash_exe(self.identity["exe"])!=self.journal["exe_sha256"]:return {"status":"blocked","reason":"Executable identity changed; stop denied."}
            if not (self.stop_recovered if self.recovered else self.stop)(self.process,self.identity):return {"status":"blocked","reason":"Cierre ordenado no acreditado; no se fuerza."}
            if _listeners(self.inspect()) or self.api("/api/tags") is not None:return {"status":"blocked","reason":"Puerto sigue activo; estado no confirmado."}
            if self.journal_path is not None:
                with _journal_lock(self.journal_path):
                    if _journal_read(self.journal_path)!=self.journal:raise RuntimeError("ownership_changed")
                    self.journal=_journal_write(self.journal_path,dict(self.journal,phase="RETIRED"))
            if self.recovered:self.process.close()
            self.process=None;self.identity=None;self.expected_exe=None;self.launched_at=None;self.profiled_parallelism=None;self.recovered=False
            return {"status":"ok","action":"stopped"}

MANAGER=OllamaLifecycle(state_path=pathlib.Path(os.environ.get("LOCALAPPDATA",str(pathlib.Path.home()/"AppData/Local")))/"JardinZen"/"ollama_server_request.json",journal_path=_journal_path())
if __name__=="__main__" and sys.argv[1:] in (["--graceful-stop"],["--graceful-stop-recovered"]):
    raise SystemExit(_graceful_helper(sys.argv[1]=="--graceful-stop-recovered"))
