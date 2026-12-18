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

import win_process

HERE = Path(__file__).resolve().parent
VISOR_SCRIPT = HERE / "visor.py"
PORT = int(os.environ.get("JARDINERO_VIEWER_PORT", "8765"))
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
LOG_DIR = STATE_DIR / "logs"
DAEMON_LOG = LOG_DIR / "daemon.log"
VISOR_STATE_DIR = STATE_DIR / "visor"
VISOR_SHUTDOWN = VISOR_STATE_DIR / "SHUTDOWN"
TASK_NAME = "JardinZen_Visor"
RUN_KEY_NAME = "JardinZen_Visor"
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
        # Match the exact script path. A substring check for 'visor.py' also
        # matches 'supervisor.py' and can otherwise stop the Telegram service.
        f"$script = '{str(VISOR_SCRIPT).replace(chr(39), chr(39)*2).lower()}'; "
        "$allPy = @(Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | Where-Object { "
        "  ($_.CommandLine -and $_.CommandLine.ToLower().Contains($script)) -or ($portOwners -contains $_.ProcessId) "
        "} | Select-Object -ExpandProperty ProcessId); "
        "if ($allPy) { $allPy -join ',' }"
    )
    try:
        res = win_process.run_silent(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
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


def watchdog_guard_active() -> bool | None:
    """Return whether the persistent watcher lock has a live PID; None means unreadable."""
    guard = VISOR_STATE_DIR / "watchdog.lock"
    try:
        pid = int(guard.read_text(encoding="ascii").strip())
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return None
    return win_process.is_pid_alive(pid)


def get_task_status() -> dict:
    """Consulta el estado del autoinicio del visor (preferencia HKCU Run nativo, 0 ventanas)."""
    run_cmd = win_process.read_hkcu_run(RUN_KEY_NAME)
    if run_cmd:
        return {"registered": True, "state": "Ready", "mode": "registry_guardian", "source": "winreg"}
    try:
        res = win_process.run_silent(
            ["schtasks.exe", "/Query", "/TN", TASK_NAME, "/FO", "LIST", "/V"],
            check=False,
            timeout=5,
        )
        if res.returncode == 0 and res.stdout.strip():
            return {"registered": True, "state": "Ready", "mode": "task_scheduler", "source": "schtasks_silent"}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        pass
    return {"registered": None, "state": "UNVERIFIED", "mode": "not_visible_to_current_token"}


def _install_run_key() -> None:
    pythonw = win_process.preferred_pythonw()
    watcher = HERE / "visor_watchdog.py"
    command = f'"{pythonw}" "{watcher}"'
    win_process.write_hkcu_run(RUN_KEY_NAME, command)


def install_task() -> bool:
    """Registra un único propietario de autoinicio (HKCU Run -> visor_watchdog.py en pythonw)."""
    log(f"Instalando autoinicio único '{RUN_KEY_NAME}' al iniciar sesion...")
    watcher = HERE / "visor_watchdog.py"
    if not watcher.is_file():
        log("Error: falta visor_watchdog.py")
        return False
    try:
        _install_run_key()
        # Retirar tarea duplicada si existiera para evitar dos watchdogs compitiendo al iniciar sesión.
        win_process.run_silent(["schtasks.exe", "/Delete", "/TN", TASK_NAME, "/F"], timeout=10, check=False)
        VISOR_SHUTDOWN.unlink(missing_ok=True)
        log("Propietario único HKCU Run registrado con pythonw.exe + visor_watchdog.py.")
        return True
    except Exception as exc:
        log(f"Error registrando inicio HKCU: {type(exc).__name__}")
        return False


def uninstall_task() -> bool:
    """Elimina el autoinicio del visor (HKCU Run y tarea legacy si existe)."""
    log(f"Desinstalando autoinicio del visor '{TASK_NAME}'...")
    try:
        res = win_process.run_silent(["schtasks.exe", "/Delete", "/TN", TASK_NAME, "/F"], timeout=10, check=False)
        task_removed = res.returncode == 0
        if os.name == "nt":
            win_process.delete_hkcu_run(RUN_KEY_NAME)
        VISOR_STATE_DIR.mkdir(parents=True, exist_ok=True)
        VISOR_SHUTDOWN.write_text("shutdown requested\n", encoding="utf-8")
        log(f"Autoinicio del visor retirado; tarea legacy eliminada={task_removed}.")
        return task_removed or True
    except Exception as exc:
        log(f"Excepcion al desinstalar tarea: {exc}")
        return False


def start_daemon() -> bool:
    """Inicia el visor en segundo plano mediante un único visor_watchdog.py en pythonw."""
    health = check_health()
    if health:
        log("El visor ya se encuentra activo y saludable en http://127.0.0.1:8765.")
        return True

    pids = get_running_visor_pids()
    if pids:
        log(f"Hay instancias previas sin responder (PIDs: {pids}); deteniendo...")
        stop_daemon()

    log("Lanzando visor en segundo plano vía visor_watchdog.py (sin consola)...")
    VISOR_STATE_DIR.mkdir(parents=True, exist_ok=True)
    VISOR_SHUTDOWN.unlink(missing_ok=True)
    if not watchdog_guard_active():
        pythonw = win_process.preferred_pythonw()
        watcher = HERE / "visor_watchdog.py"
        win_process.popen_silent(
            [str(pythonw), str(watcher)],
            cwd=HERE,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            detached=True,
            close_fds=True,
        )

    for _ in range(20):
        time.sleep(0.4)
        h = check_health()
        if h:
            log(f"Visor en segundo plano iniciado exitosamente (Build: {h.get('build')}).")
            return True

    log("Error: el visor no respondio a tiempo tras el arranque.")
    return False


def stop_daemon() -> bool:
    """Detiene cualquier instancia activa de visor.py sin lanzar ventanas."""
    pids = get_running_visor_pids()
    if not pids:
        log("No hay procesos de visor activos.")
        return True

    log(f"Deteniendo procesos de visor (PIDs: {pids})...")
    for pid in pids:
        win_process.terminate_pid(pid)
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
    guard_active = watchdog_guard_active()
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
        "single_instance": (len(pids) == 1) if pids else (True if health and guard_active else None if health else False),
        "watchdog_guard_active": guard_active,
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
