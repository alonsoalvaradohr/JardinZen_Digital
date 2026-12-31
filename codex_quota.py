"""Read the configured Codex account's rolling quota through official app-server JSONL only."""
from __future__ import annotations
import datetime,json,math,os,queue,shutil,subprocess,threading,time
from pathlib import Path
import resource_manager

MAX_LINE=65536
MAX_TOTAL=131072

def parse_limits(result):
    if not isinstance(result,dict):raise ValueError("invalid result")
    all_limits=result.get("rateLimitsByLimitId")
    value=all_limits.get("codex") if isinstance(all_limits,dict) else result.get("rateLimits") if all_limits is None else None
    if not isinstance(value,dict) or value.get("limitId")!="codex":raise ValueError("Codex quota bucket unavailable")
    windows={};seen=set()
    for key in ("primary","secondary"):
        item=value.get(key)
        if item is None:continue
        if not isinstance(item,dict):raise ValueError("invalid quota window")
        duration=item.get("windowDurationMins")
        window={300:"short",10080:"weekly"}.get(duration) if type(duration) in (int,float) else None
        if not window:continue
        if window in seen:raise ValueError("duplicate quota window")
        seen.add(window);used=item.get("usedPercent");reset=item.get("resetsAt")
        if type(used) not in (int,float) or not 0<=used<=100 or not math.isfinite(used):continue
        try:stamp=datetime.datetime.fromtimestamp(reset,datetime.timezone.utc).isoformat(timespec="seconds") if type(reset) in (int,float) and reset>0 and math.isfinite(reset) else None
        except (ValueError,OverflowError,OSError):stamp=None
        windows[window]={"remaining_fraction":(100-used)/100,"reset_at":stamp}
    if not windows:raise ValueError("no rolling Codex windows")
    return windows


def _binary():
    found=shutil.which("codex.exe")
    if found:return found
    root=Path(os.environ.get("APPDATA",""))/"npm"/"node_modules"/"@openai"/"codex"/"node_modules"/"@openai"/"codex-win32-x64"/"vendor"/"x86_64-pc-windows-msvc"/"bin"/"codex.exe"
    return str(root) if root.is_file() and not root.is_symlink() else None

def _available(memory):
    value=memory().get("free_gb")
    return value if type(value) in (int,float) and math.isfinite(value) else None

def query_limits(memory=None,deadline_seconds=18):
    memory=memory or resource_manager.get_manager().measure_memory
    free=_available(memory)
    # No inference or model loading. This is a preliminary process budget;
    # retain system headroom and monitor dynamically during the probe.
    if free is None or free<.9:raise RuntimeError("Codex metadata admission deferred")
    exe=_binary()
    if not exe:raise RuntimeError("Codex binary unavailable")
    env={k:os.environ[k] for k in ("SystemRoot","WINDIR","PATH","PATHEXT","USERPROFILE","HOME","APPDATA","LOCALAPPDATA","TEMP","TMP","USERNAME","USERDOMAIN","HOMEDRIVE","HOMEPATH","COMSPEC","CODEX_HOME") if k in os.environ}
    messages=queue.Queue(maxsize=8)
    # Direct executable means cleanup only owns this process, no wrapper tree.
    p=subprocess.Popen([exe,"app-server","--stdio"],cwd=str(Path(environ_path(env)).resolve()),env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    def read():
        total=0
        try:
            while True:
                line=p.stdout.readline(MAX_LINE+1)
                if not line:messages.put(None,timeout=.3);return
                total+=len(line)
                if len(line)>MAX_LINE or total>MAX_TOTAL:messages.put(False,timeout=.3);return
                messages.put(line,timeout=.3)
        except (OSError,queue.Full):return
    threading.Thread(target=read,daemon=True).start()
    deadline=time.monotonic()+deadline_seconds
    def send(msg):
        p.stdin.write((json.dumps(msg,separators=(",",":"))+"\n").encode());p.stdin.flush()
    try:
        send({"method":"initialize","id":0,"params":{"clientInfo":{"name":"jardinzen_terreno_quota","title":"JardinZen quota telemetry","version":"1.0.0"}}})
        initialized=False
        while time.monotonic()<deadline:
            free=_available(memory)
            if free is None or free<.5:raise RuntimeError("Codex metadata request aborted under resource pressure")
            try:line=messages.get(timeout=.25)
            except queue.Empty:
                if p.poll() is not None:break
                continue
            if line is None or line is False:raise RuntimeError("Codex stream unavailable or too large")
            obj=json.loads(line)
            if not isinstance(obj,dict):raise RuntimeError("invalid RPC frame")
            if obj.get("method") and "id" in obj:raise RuntimeError("unexpected interactive RPC request")
            if obj.get("id")==0 and not initialized:
                if "error" in obj or not isinstance(obj.get("result"),dict):raise RuntimeError("Codex initialization failed")
                initialized=True;send({"method":"initialized","params":{}});send({"method":"account/rateLimits/read","id":1})
            elif obj.get("id")==1 and initialized:
                if "error" in obj:raise RuntimeError("Codex quota unavailable")
                return parse_limits(obj.get("result"))
        raise RuntimeError("Codex metadata deadline or process exit")
    finally:
        try:p.stdin.close()
        except OSError:pass
        try:p.wait(timeout=2)
        except subprocess.TimeoutExpired:p.terminate();p.wait(timeout=3)
        p.stdout.close()

def environ_path(env):
    # Use the account home, not a project; no repo or history is read by this adapter.
    return env.get("USERPROFILE") or env.get("HOME") or os.getcwd()
