#!/usr/bin/env python3
"""visor_daemon.py - Administrador de ciclo de vida del daemon del visor web JardinZen.

Desacoplado estrictamente de JardinZen_Jardinero (organizador físico de macetas).
Gestiona el proceso del visor en segundo plano, la tarea programada de inicio de sesión
y la verificación de salud del endpoint local.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
VISOR_SCRIPT = HERE / "visor.py"
PORT = int(os.environ.get("JARDINERO_VIEWER_PORT", "8765"))
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
LOG_DIR = STATE_DIR / "logs"
DAEMON_LOG = LOG_DIR / "daemon.log"
TASK_NAME = "JardinZen_Visor"
BUILD_ID = "JZ-029-visor-alias-v1"


def log(msg: str):
    timestamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    entry = f"[{timestamp}] [daemon] {msg}"
    print(entry)
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        with DAEMON_LOG.open("a", encoding="utf-8") as f:
            f.write(entry + "\n")
    except OSError:
        pass


def check_health(host: str = "127.0.0.1", port: int = PORT, timeout: float = 2.0) -> dict | None:
    """Verifica si el visor está respondiendo correctamente en el puerto."""
    url = f"http://{host}:{port}/api/health"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "JardinZenDaemon/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return json.loads(resp.read().decode("utf-8"))
    except (OSError, ValueError, TimeoutError):
        return None
    return None


def get_running_visor_pids() -> list[int]:
    """Obtiene los PIDs de procesos python que ejecutan visor.py."""
    pids = []
    # Usar Get-NetTCPConnection para el puerto 8765 además de CommandLine
    cmd = (
        f"$connections = @(Get-NetTCPConnection -State Listen -LocalPort {PORT} -ErrorAction SilentlyContinue); "
        "$portOwners = @($connections | Select-Object -ExpandProperty OwningProcess -Unique); "
        "$script = 'visor.py'; "
        "$allPy = @(Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object { "
        "  ($_.CommandLine -and $_.CommandLine.ToLower().Contains($script)) -or ($portOwners -contains $_.ProcessId) "
        "} | Select-Object -ExpandProperty ProcessId); "
        "if ($allPy) { $allPy -join ',' }"
    )
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        out = res.stdout.strip()
        if out:
            for part in out.split(","):
                part = part.strip()
                if part.isdigit():
                    pids.append(int(part))
    except (OSError, subprocess.TimeoutExpired):
        pass
    return sorted(list(set(pids)))


def get_task_status() -> dict:
    """Consulta el estado de la tarea programada JardinZen_Visor."""
    cmd = (
        f"$t = Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue; "
        "if ($t) { "
        f"$i = Get-ScheduledTaskInfo -TaskName '{TASK_NAME}'; "
        "[ordered]@{registered=$true;state=[string]$t.State;lastRun=$i.LastRunTime.ToString('o');"
        "lastResult=$i.LastTaskResult} | ConvertTo-Json -Compress "
        "} else { [ordered]@{registered=$false} | ConvertTo-Json -Compress }"
    )
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        raw = res.stdout.strip()
        if raw:
            return json.loads(raw)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {"registered": False}


def install_task() -> bool:
    """Registra la tarea programada de Windows para iniciar sesión (logon)."""
    log(f"Instalando tarea programada '{TASK_NAME}' al iniciar sesion...")
    start_cmd = HERE / "INICIAR_VISOR.cmd"
    if not start_cmd.exists():
        log(f"Error: falta {start_cmd}")
        return False

    cmd = (
        f"$repo = '{str(HERE).replace(chr(39), chr(39)*2)}'; "
        f"$entry = Join-Path $repo 'INICIAR_VISOR.cmd'; "
        "$action = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/c \"\"{0}\"\"' -f $entry) -WorkingDirectory $repo; "
        "$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME; "
        "$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Days 0) -Hidden; "
        f"Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $action -Trigger $trigger -Settings $settings "
        "-Description 'Daemon local del visor JardinZen (JZ-025)' -Force -ErrorAction Stop | Out-Null; "
        f"(Get-ScheduledTask -TaskName '{TASK_NAME}').State"
    )
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        if res.returncode == 0:
            log(f"Tarea programada '{TASK_NAME}' registrada exitosamente en estado: {res.stdout.strip()}")
            return True
        else:
            log(f"Error al registrar tarea: {res.stderr.strip()}")
            return False
    except Exception as exc:
        log(f"Excepcion al registrar tarea: {exc}")
        return False


def uninstall_task() -> bool:
    """Elimina la tarea programada JardinZen_Visor."""
    log(f"Desinstalando tarea programada '{TASK_NAME}'...")
    cmd = f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false -ErrorAction SilentlyContinue"
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )
        log(f"Tarea programada '{TASK_NAME}' desinstalada.")
        return res.returncode == 0
    except Exception as exc:
        log(f"Excepcion al desinstalar tarea: {exc}")
        return False


def start_daemon() -> bool:
    """Inicia el visor en segundo plano si no está corriendo."""
    health = check_health()
    if health:
        log("El visor ya se encuentra activo y saludable en http://127.0.0.1:8765.")
        return True

    pids = get_running_visor_pids()
    if pids:
        log(f"Hay instancias previas sin responder (PIDs: {pids}); deteniendo...")
        stop_daemon()

    log("Lanzando visor en segundo plano...")
    # Si la tarea programada existe, ejecutar la tarea de Windows (persiste independientemente de la consola)
    task = get_task_status()
    if task.get("registered"):
        subprocess.run(["schtasks", "/run", "/tn", TASK_NAME], capture_output=True, check=False)
    else:
        start_cmd = HERE / "INICIAR_VISOR.cmd"
        if not start_cmd.exists():
            log(f"Error: no existe {start_cmd}")
            return False
        cmd = f"Start-Process -FilePath 'cmd.exe' -ArgumentList '/c \"\"{start_cmd}\"\"' -WorkingDirectory '{HERE}' -WindowStyle Hidden"
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], check=False)

    for i in range(20):
        time.sleep(0.4)
        h = check_health()
        if h:
            log(f"Visor en segundo plano iniciado exitosamente (Build: {h.get('build')}).")
            return True

    log("Error: el visor no respondio a tiempo tras el arranque.")
    return False


def stop_daemon() -> bool:
    """Detiene cualquier instancia activa de visor.py."""
    pids = get_running_visor_pids()
    if not pids:
        log("No hay procesos de visor activos.")
        return True

    log(f"Deteniendo procesos de visor (PIDs: {pids})...")
    for pid in pids:
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False)
        except OSError:
            pass
    time.sleep(0.5)
    remaining = get_running_visor_pids()
    if remaining:
        log(f"Advertencia: no se pudieron detener todos los procesos: {remaining}")
        return False
    log("Visor detenido correctamente.")
    return True


def status_report() -> dict:
    """Genera un informe completo de estado del daemon, tarea, salud y alias."""
    health = check_health()
    pids = get_running_visor_pids()
    task = get_task_status()
    alias_info = None
    try:
        import visor
        alias_info = visor.check_alias_status()
    except Exception:
        pass

    report = {
        "ok": True,
        "build": BUILD_ID,
        "port": PORT,
        "active": bool(health),
        "health": health,
        "pids": pids,
        "task": task,
        "alias": alias_info,
        "single_instance": len(pids) <= 1,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description="Gestor de daemon del visor JardinZen (JZ-025)")
    subparsers = parser.add_subparsers(dest="command", help="Comando a ejecutar")
    subparsers.add_parser("status", help="Muestra el estado del daemon, tarea programada y salud")
    subparsers.add_parser("start", help="Arranca el daemon si no esta corriendo")
    subparsers.add_parser("stop", help="Detiene el daemon")
    subparsers.add_parser("install", help="Instala la tarea programada al inicio de sesion (logon)")
    subparsers.add_parser("uninstall", help="Elimina la tarea programada del visor")

    args = parser.parse_args()
    if not args.command or args.command == "status":
        rep = status_report()
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0
    elif args.command == "start":
        ok = start_daemon()
        return 0 if ok else 1
    elif args.command == "stop":
        ok = stop_daemon()
        return 0 if ok else 1
    elif args.command == "install":
        ok = install_task()
        return 0 if ok else 1
    elif args.command == "uninstall":
        ok = uninstall_task()
        return 0 if ok else 1
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
