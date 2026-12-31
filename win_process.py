#!/usr/bin/env python3
"""Centralized no-window process, native Windows PID/registry, and rotating log utilities.

Prevents console popup flashes when background daemons running under pythonw.exe
invoke helper tools on Windows, and avoids broken os.kill(pid, 0) checks on
console-less Windows processes.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Mapping, Sequence

NO_WINDOW_FLAGS: int = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
DETACHED_NO_WINDOW_FLAGS: int = (
    (getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    if os.name == "nt"
    else 0
)


def _hidden_startupinfo() -> Any:
    if os.name != "nt":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 0  # SW_HIDE
    return si


def preferred_pythonw() -> Path:
    exe = Path(sys.executable)
    if os.name == "nt":
        candidate = exe.with_name("pythonw.exe")
        if candidate.is_file():
            return candidate
    return exe


def run_silent(
    cmd: Sequence[str],
    *,
    cwd: str | Path | None = None,
    timeout: float | None = 15,
    input: str | bytes | None = None,
    text: bool = True,
    check: bool = False,
    env: Mapping[str, str] | None = None,
    encoding: str | None = "utf-8",
    errors: str | None = "replace",
) -> subprocess.CompletedProcess[Any]:
    """Run a child command without opening a Windows console window."""
    kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd is not None else None,
        "capture_output": True,
        "text": text,
        "timeout": timeout,
        "check": check,
        "shell": False,
    }
    if input is not None:
        kwargs["input"] = input
    else:
        kwargs["stdin"] = subprocess.DEVNULL
    if env is not None:
        kwargs["env"] = dict(env)
    if text:
        kwargs["encoding"] = encoding
        kwargs["errors"] = errors
    if os.name == "nt":
        kwargs["creationflags"] = NO_WINDOW_FLAGS
        kwargs["startupinfo"] = _hidden_startupinfo()
    return subprocess.run(list(cmd), **kwargs)


def popen_silent(
    cmd: Sequence[str],
    *,
    cwd: str | Path | None = None,
    stdin: Any = subprocess.DEVNULL,
    stdout: Any = subprocess.DEVNULL,
    stderr: Any = subprocess.DEVNULL,
    detached: bool = False,
    env: Mapping[str, str] | None = None,
    text: bool = False,
    encoding: str | None = None,
    errors: str | None = None,
    close_fds: bool = True,
) -> subprocess.Popen[Any]:
    """Spawn a background child process with CREATE_NO_WINDOW and SW_HIDE."""
    kwargs: dict[str, Any] = {
        "cwd": str(cwd) if cwd is not None else None,
        "stdin": stdin,
        "stdout": stdout,
        "stderr": stderr,
        "shell": False,
        "close_fds": close_fds,
        "text": text,
    }
    if env is not None:
        kwargs["env"] = dict(env)
    if text and encoding is not None:
        kwargs["encoding"] = encoding
    if text and errors is not None:
        kwargs["errors"] = errors
    if os.name == "nt":
        kwargs["creationflags"] = DETACHED_NO_WINDOW_FLAGS if detached else NO_WINDOW_FLAGS
        kwargs["startupinfo"] = _hidden_startupinfo()
    return subprocess.Popen(list(cmd), **kwargs)


def _configure_kernel32() -> Any:
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetExitCodeProcess.restype = wintypes.BOOL
    k32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    k32.TerminateProcess.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    k32.CloseHandle.restype = wintypes.BOOL
    return k32


def is_pid_alive(pid: int) -> bool:
    """Reliably check whether a PID is running, including pythonw.exe on Windows."""
    try:
        pid_int = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        ERROR_ACCESS_DENIED = 5
        kernel32 = _configure_kernel32()
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid_int)
        if not handle:
            return ctypes.get_last_error() == ERROR_ACCESS_DENIED
        try:
            exit_code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid_int, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def terminate_pid(pid: int) -> bool:
    """Terminate a process via native Win32 API without spawning taskkill.exe."""
    try:
        pid_int = int(pid)
    except (TypeError, ValueError):
        return False
    if pid_int <= 0:
        return False
    if os.name == "nt":
        PROCESS_TERMINATE = 0x0001
        kernel32 = _configure_kernel32()
        handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid_int)
        if not handle:
            return False
        try:
            return bool(kernel32.TerminateProcess(handle, 1))
        finally:
            kernel32.CloseHandle(handle)
    try:
        import signal
        os.kill(pid_int, signal.SIGTERM)
        return True
    except OSError:
        return False


def read_hkcu_run(name: str) -> str | None:
    if os.name != "nt":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as key:
            value, _ = winreg.QueryValueEx(key, name)
            return str(value)
    except OSError:
        return None


def write_hkcu_run(name: str, command: str) -> None:
    if os.name != "nt":
        raise RuntimeError("windows_registry_required")
    import winreg
    with winreg.CreateKeyEx(
        winreg.HKEY_CURRENT_USER,
        r"Software\Microsoft\Windows\CurrentVersion\Run",
        0,
        winreg.KEY_SET_VALUE,
    ) as key:
        winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)


def delete_hkcu_run(name: str) -> bool:
    if os.name != "nt":
        return False
    import winreg
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0,
            winreg.KEY_SET_VALUE,
        ) as key:
            winreg.DeleteValue(key, name)
        return True
    except FileNotFoundError:
        return False


def enumerate_com_ports_native() -> list[dict[str, Any]]:
    """Passively enumerate Windows COM ports via Registry (Zero PowerShell, Zero DTR pulse)."""
    if os.name != "nt":
        return []
    import winreg

    ports: list[dict[str, Any]] = []
    seen_ports: dict[str, dict[str, Any]] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            index = 0
            while True:
                try:
                    dev_name, com_val, _ = winreg.EnumValue(key, index)
                except OSError:
                    break
                index += 1
                com_str = str(com_val).strip().upper()
                if not re.fullmatch(r"COM\d+", com_str):
                    continue
                entry = {
                    "port": com_str,
                    "name": f"{dev_name} ({com_str})",
                    "device_id": str(dev_name),
                    "status": "OK",
                    "present": True,
                    "source": "winreg_serialcomm",
                }
                seen_ports[com_str] = entry
    except OSError:
        return []

    if not seen_ports:
        return []

    # Passive friendly-name enrichment from HKLM\SYSTEM\CurrentControlSet\Enum\USB & FTDIBUS
    for bus in ("USB", "FTDIBUS", "ACPI"):
        base_path = rf"SYSTEM\CurrentControlSet\Enum\{bus}"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_path) as bus_key:
                i = 0
                while True:
                    try:
                        hw_id = winreg.EnumKey(bus_key, i)
                    except OSError:
                        break
                    i += 1
                    try:
                        with winreg.OpenKey(bus_key, hw_id) as hw_key:
                            j = 0
                            while True:
                                try:
                                    inst = winreg.EnumKey(hw_key, j)
                                except OSError:
                                    break
                                j += 1
                                try:
                                    with winreg.OpenKey(hw_key, inst) as inst_key:
                                        friendly = ""
                                        try:
                                            friendly = str(winreg.QueryValueEx(inst_key, "FriendlyName")[0])
                                        except OSError:
                                            pass
                                        if not friendly:
                                            continue
                                        m = re.search(r"\b(COM\d+)\b", friendly, re.IGNORECASE)
                                        if m:
                                            com_key = m.group(1).upper()
                                            if com_key in seen_ports:
                                                seen_ports[com_key]["name"] = friendly
                                                seen_ports[com_key]["device_id"] = f"{bus}\\{hw_id}\\{inst}"
                                except OSError:
                                    continue
                    except OSError:
                        continue
        except OSError:
            continue

    for com_key in sorted(seen_ports.keys(), key=lambda x: int(x[3:])):
        ports.append(seen_ports[com_key])
    return ports


def get_rotating_logger(
    name: str,
    log_path: Path,
    *,
    max_bytes: int = 5 * 1024 * 1024,
    backup_count: int = 5,
) -> logging.Logger:
    """Create or return a UTF-8 rotating file logger."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    target = str(log_path.resolve())
    for handler in logger.handlers:
        if isinstance(handler, RotatingFileHandler) and getattr(handler, "baseFilename", None) == target:
            return logger
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        target,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    return logger
