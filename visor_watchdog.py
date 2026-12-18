#!/usr/bin/env python3
"""Per-user logon guardian for TERRENO, with bounded restart of visor.py."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

import win_process

ROOT = Path(__file__).resolve().parent
LOCAL = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
STATE = LOCAL / "visor"
LOG = LOCAL / "logs" / "visor-watchdog.jsonl"
SHUTDOWN = STATE / "SHUTDOWN"
GUARD = STATE / "watchdog.lock"
SCRIPT = ROOT / "visor.py"
PORT = int(os.environ.get("JARDINERO_VIEWER_PORT", "8765"))
_LOGGER = None


def _log(event: str, **fields: object) -> None:
    global _LOGGER
    if _LOGGER is None:
        _LOGGER = win_process.get_rotating_logger("jardinzen.visor_watchdog", LOG)
    record = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": event, **fields}
    _LOGGER.info(json.dumps(record, sort_keys=True))


def _healthy() -> bool:
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/liveness", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            if resp.status == 200:
                return True
    except OSError:
        pass
    try:
        with socket.create_connection(("127.0.0.1", PORT), timeout=1):
            return True
    except OSError:
        return False


_GUARD_HANDLE = None


def _guard() -> bool:
    """Acquire an OS-enforced exclusive lock on watchdog.lock (no stale-lock replace race)."""
    global _GUARD_HANDLE
    STATE.mkdir(parents=True, exist_ok=True)
    handle = None
    try:
        handle = open(GUARD, "a+", encoding="ascii")
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()))
        handle.flush()
        os.fsync(handle.fileno())
        _GUARD_HANDLE = handle
        return True
    except OSError:
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass
        return False


def _release_guard() -> None:
    global _GUARD_HANDLE
    if _GUARD_HANDLE is not None:
        try:
            if os.name == "nt":
                import msvcrt
                _GUARD_HANDLE.seek(0)
                msvcrt.locking(_GUARD_HANDLE.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(_GUARD_HANDLE.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            _GUARD_HANDLE.close()
        except OSError:
            pass
        _GUARD_HANDLE = None


def run() -> None:
    if not _guard():
        return
    python = win_process.preferred_pythonw()
    backoff = 2
    try:
        while not SHUTDOWN.exists():
            if _healthy():
                time.sleep(5)
                continue
            stdout_path = LOCAL / "logs" / "visor.stdout.log"
            stderr_path = LOCAL / "logs" / "visor.stderr.log"
            stdout_path.parent.mkdir(parents=True, exist_ok=True)
            with stdout_path.open("a", encoding="utf-8") as stdout, stderr_path.open("a", encoding="utf-8") as stderr:
                child = win_process.popen_silent(
                    [str(python), "-B", "-u", str(SCRIPT)],
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=stderr,
                    detached=False,
                    close_fds=True,
                )
            _log("visor_started", pid=child.pid)
            launched = time.monotonic()
            next_delay = backoff
            while child.poll() is None and not SHUTDOWN.exists():
                if _healthy():
                    backoff = 2
                elif time.monotonic() - launched > 45:
                    _log("health_timeout", pid=child.pid)
                    child.terminate()
                    break
                time.sleep(1)
            try:
                code = child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                _log("child_stop_timeout", pid=child.pid)
                child.kill()
                break
            if SHUTDOWN.exists():
                break
            _log("visor_exited", pid=child.pid, exit_code=code, restart_delay_seconds=next_delay)
            time.sleep(next_delay)
            backoff = min(60, backoff * 2)
    finally:
        _release_guard()


if __name__ == "__main__":
    run()
