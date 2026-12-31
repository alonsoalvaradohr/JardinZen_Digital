#!/usr/bin/env python3
"""FASE 4 — Adaptive Resource Manager for BRÚJULA / GardenSE.

Measures RAM, CPU, GPU/VRAM, Windows power state, resident Ollama models,
active processes, quotas, and concurrency. Prioritizes interactive user work
(e.g., Fusion 360 / CAD / browser) via hysteresis, per-task budgets, idle model
release, and automatic deferral of heavy jobs under memory pressure while
keeping the queue and control plane responsive.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import time
import urllib.request
from typing import Any

import win_process

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
INTERACTIVE_HEAVY_EXES = {
    "fusion360.exe",
    "accoreconsole.exe",
    "blender.exe",
    "cura.exe",
    "orca-slicer.exe",
    "prusa-slicer.exe",
    "bambu-studio.exe",
    "solidworks.exe",
}

# Hysteresis thresholds (GB free RAM): enter pressure below LOW, exit only above HIGH
RAM_PRESSURE_ENTER_GB = 2.60
RAM_PRESSURE_EXIT_GB = 3.20
RAM_CRITICAL_GB = 1.50
DEFAULT_IDLE_MODEL_SECONDS = 300


@dataclass(frozen=True)
class TaskBudget:
    task_class: str
    min_free_ram_gb: float
    max_vram_mb: int
    max_concurrency: int
    priority: int  # Lower number = higher priority (0=control plane, 1=interactive, 2=background, 3=heavy)
    allow_on_battery: bool = True


TASK_BUDGETS: dict[str, TaskBudget] = {
    "control_plane": TaskBudget("control_plane", min_free_ram_gb=0.25, max_vram_mb=0, max_concurrency=4, priority=0, allow_on_battery=True),
    "cloud_task": TaskBudget("cloud_task", min_free_ram_gb=0.25, max_vram_mb=0, max_concurrency=4, priority=1, allow_on_battery=True),
    "read_only_audit": TaskBudget("read_only_audit", min_free_ram_gb=0.50, max_vram_mb=0, max_concurrency=2, priority=1, allow_on_battery=True),
    "light_task": TaskBudget("light_task", min_free_ram_gb=1.80, max_vram_mb=2048, max_concurrency=2, priority=2, allow_on_battery=True),
    "local_llm": TaskBudget("local_llm", min_free_ram_gb=RAM_PRESSURE_ENTER_GB, max_vram_mb=6144, max_concurrency=1, priority=2, allow_on_battery=False),
    "heavy_batch": TaskBudget("heavy_batch", min_free_ram_gb=3.50, max_vram_mb=6144, max_concurrency=1, priority=3, allow_on_battery=False),
}
MIN_NVIDIA_VRAM_FREE_MB = 1536


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


class _SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


class _FILETIME(ctypes.Structure):
    _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(wintypes.ULONG)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def _ft_to_int(ft: _FILETIME) -> int:
    return (int(ft.dwHighDateTime) << 32) | int(ft.dwLowDateTime)


class ResourceManager:
    """Thread-safe adaptive resource governor with hysteresis and interactive priority."""

    def __init__(self, *, ollama_url: str = "http://127.0.0.1:11434") -> None:
        self._lock = threading.RLock()
        self._ollama_url = ollama_url.rstrip("/")
        self._pressure_mode: str = "NORMAL"  # NORMAL | PRESSURE | CRITICAL
        self._active_tasks: dict[str, str] = {}  # task_id -> task_class
        self._last_cpu_times: tuple[int, int, int] | None = None
        self._model_last_used: dict[str, float] = {}
        self._snapshot_cache: dict[str, Any] = {"at": 0.0, "data": None}

    def measure_memory(self) -> dict[str, Any]:
        if os.name == "nt":
            try:
                st = _MEMORYSTATUSEX()
                st.dwLength = ctypes.sizeof(st)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                    return {
                        "available": True,
                        "total_gb": round(st.ullTotalPhys / (1024 ** 3), 2),
                        "free_gb": round(st.ullAvailPhys / (1024 ** 3), 2),
                        "used_gb": round((st.ullTotalPhys - st.ullAvailPhys) / (1024 ** 3), 2),
                        "load_pct": int(st.dwMemoryLoad),
                    }
            except Exception:
                pass
        return {"available": False, "total_gb": None, "free_gb": None, "used_gb": None, "load_pct": None}

    def measure_cpu_pct(self) -> float | None:
        if os.name != "nt":
            return None
        try:
            idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
            if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
                return None
            cur = (_ft_to_int(idle), _ft_to_int(kernel), _ft_to_int(user))
            with self._lock:
                prev = self._last_cpu_times
                self._last_cpu_times = cur
            if prev is None:
                return 0.0
            d_idle = cur[0] - prev[0]
            d_total = (cur[1] - prev[1]) + (cur[2] - prev[2])
            if d_total <= 0:
                return 0.0
            busy = max(0.0, min(100.0, (1.0 - (d_idle / d_total)) * 100.0))
            return round(busy, 1)
        except Exception:
            return None

    def measure_power(self) -> dict[str, Any]:
        if os.name != "nt":
            return {"status": "unavailable", "power_source": "unknown", "battery_percent": None}
        try:
            st = _SYSTEM_POWER_STATUS()
            if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                return {"status": "unavailable", "power_source": "unknown", "battery_percent": None}
            source = {0: "battery", 1: "AC", 255: "unknown"}.get(st.ACLineStatus, "unknown")
            return {
                "status": "ok",
                "power_source": source,
                "battery_percent": None if st.BatteryLifePercent == 255 else int(st.BatteryLifePercent),
                "battery_saver": bool(st.SystemStatusFlag),
            }
        except Exception:
            return {"status": "unavailable", "power_source": "unknown", "battery_percent": None}

    def measure_ollama_models(self) -> dict[str, Any]:
        """Inspect installed and currently resident (VRAM/RAM) Ollama models via loopback HTTP."""
        installed: list[str] = []
        resident: list[dict[str, Any]] = []
        online = False
        try:
            with urllib.request.urlopen(f"{self._ollama_url}/api/tags", timeout=1.5) as r:
                if r.status == 200:
                    online = True
                    payload = json.loads(r.read().decode("utf-8"))
                    installed = [m.get("name", "") for m in payload.get("models", []) if m.get("name")]
        except Exception:
            return {"online": False, "installed": [], "resident": [], "vram_used_mb": 0}
        try:
            with urllib.request.urlopen(f"{self._ollama_url}/api/ps", timeout=1.5) as r:
                if r.status == 200:
                    payload = json.loads(r.read().decode("utf-8"))
                    for m in payload.get("models", []):
                        name = str(m.get("name", ""))
                        size_vram = int(m.get("size_vram", 0) or 0)
                        size_total = int(m.get("size", 0) or 0)
                        resident.append({
                            "name": name,
                            "size_mb": round(size_total / (1024 * 1024), 1),
                            "vram_mb": round(size_vram / (1024 * 1024), 1),
                            "expires_at": m.get("expires_at"),
                        })
                        with self._lock:
                            self._model_last_used.setdefault(name, time.monotonic())
        except Exception:
            pass
        vram_used = round(sum(m["vram_mb"] for m in resident), 1)
        return {"online": online, "installed": installed, "resident": resident, "vram_used_mb": vram_used}

    def measure_gpu(self, ollama_info: dict[str, Any] | None = None) -> dict[str, Any]:
        """Measure GPU/VRAM purely in-process via NVML ctypes or Ollama /api/ps (0 child processes, 0 conhost)."""
        if os.name == "nt":
            try:
                nvml_candidates = [
                    Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "nvml.dll",
                    Path(r"C:\Program Files\NVIDIA Corporation\NVSMI\nvml.dll"),
                ]
                nvml_path = next((p for p in nvml_candidates if p.is_file()), None)
                if nvml_path is not None:
                    nvml = ctypes.WinDLL(str(nvml_path))
                    if nvml.nvmlInit_v2() == 0:
                        try:
                            handle = ctypes.c_void_p()
                            if nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) == 0:
                                class _NvmlMem(ctypes.Structure):
                                    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong), ("used", ctypes.c_ulonglong)]
                                class _NvmlUtil(ctypes.Structure):
                                    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]
                                mem = _NvmlMem()
                                util = _NvmlUtil()
                                name_buf = ctypes.create_string_buffer(96)
                                nvml.nvmlDeviceGetName(handle, name_buf, 96)
                                if nvml.nvmlDeviceGetMemoryInfo(handle, ctypes.byref(mem)) == 0:
                                    gpu_util = util.gpu if nvml.nvmlDeviceGetUtilizationRates(handle, ctypes.byref(util)) == 0 else None
                                    return {
                                        "available": True,
                                        "source": "nvml_inproc",
                                        "name": name_buf.value.decode("utf-8", errors="replace"),
                                        "vram_total_mb": int(mem.total // (1024 * 1024)),
                                        "vram_used_mb": int(mem.used // (1024 * 1024)),
                                        "vram_free_mb": int(mem.free // (1024 * 1024)),
                                        "utilization_pct": gpu_util,
                                    }
                        finally:
                            nvml.nvmlShutdown()
            except Exception:
                pass
        # Fallback to Ollama resident VRAM (zero subprocesses, never fakes total GPU stats)
        ol = ollama_info if ollama_info is not None else self.measure_ollama_models()
        return {
            "available": False,
            "source": "ollama_ps_fallback",
            "name": "GPU telemetry via Ollama /api/ps (0 subprocess)",
            "vram_total_mb": None,
            "vram_used_mb": ol.get("vram_used_mb", 0),
            "vram_free_mb": None,
            "utilization_pct": None,
        }

    def detect_interactive_workload(self) -> dict[str, Any]:
        """Detect heavy interactive desktop apps via native Win32 Toolhelp32 (0 subprocesses)."""
        detected: list[str] = []
        total_procs = 0
        if os.name == "nt":
            snap = ctypes.windll.kernel32.CreateToolhelp32Snapshot(0x00000002, 0)
            if snap != wintypes.HANDLE(-1).value:
                try:
                    entry = _PROCESSENTRY32W()
                    entry.dwSize = ctypes.sizeof(entry)
                    if ctypes.windll.kernel32.Process32FirstW(snap, ctypes.byref(entry)):
                        while True:
                            total_procs += 1
                            exe = str(entry.szExeFile).lower()
                            if exe in INTERACTIVE_HEAVY_EXES and exe not in detected:
                                detected.append(exe)
                            if not ctypes.windll.kernel32.Process32NextW(snap, ctypes.byref(entry)):
                                break
                finally:
                    ctypes.windll.kernel32.CloseHandle(snap)
        return {
            "interactive_heavy_active": bool(detected),
            "detected_apps": sorted(detected),
            "total_processes": total_procs,
        }

    def is_ac_power(self, power_info: dict[str, Any] | None = None) -> bool:
        """Return True only when running on AC mains power (never on battery/APU)."""
        power = power_info if power_info is not None else self.measure_power()
        return power.get("power_source") == "AC"

    def has_sufficient_nvidia_gpu(
        self,
        *,
        min_vram_free_mb: int = MIN_NVIDIA_VRAM_FREE_MB,
        gpu_info: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        """Verify real NVIDIA GPU availability and free VRAM (mockable on Windows)."""
        gpu = gpu_info if gpu_info is not None else self.measure_gpu()
        if not gpu.get("available"):
            return False, "no_nvidia_gpu"
        vram_free = gpu.get("vram_free_mb")
        if not isinstance(vram_free, (int, float)) or isinstance(vram_free, bool) or vram_free < min_vram_free_mb:
            return False, f"insufficient_vram({vram_free}<{min_vram_free_mb})"
        return True, "nvidia_gpu_ok"

    def evaluate_ollama_eligibility(
        self,
        *,
        min_vram_free_mb: int = MIN_NVIDIA_VRAM_FREE_MB,
        controller_status: dict[str, Any] | None = None,
        snapshot: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Enable local Ollama ONLY if:
        (a) manual Ollama toggle is ON,
        (b) AC power + NVIDIA GPU with sufficient free VRAM + RAM >= 2.60 GB,
        (c) user has NOT disabled Harness/Ollama for 3D design.
        """
        ctrl = controller_status
        if ctrl is None:
            try:
                import brujula_controller
                ctrl = brujula_controller.status()
            except Exception:
                ctrl = {}
        toggles = ctrl.get("toggles") if isinstance(ctrl, dict) else {}
        toggles = toggles if isinstance(toggles, dict) else {}
        ollama_enabled = bool(toggles.get("ollama_enabled", True))
        design_3d_mode = bool(toggles.get("design_3d_mode", False))
        harness_paused = bool(toggles.get("harness_paused", False))

        snap = snapshot or {}
        mem = snap.get("memory") or self.measure_memory()
        power = snap.get("power") or self.measure_power()
        gpu = snap.get("gpu") or self.measure_gpu()
        workload = snap.get("workload") or self.detect_interactive_workload()

        free_gb = mem.get("free_gb")
        power_source = power.get("power_source", "unknown")
        gpu_ok, gpu_reason = self.has_sufficient_nvidia_gpu(min_vram_free_mb=min_vram_free_mb, gpu_info=gpu)
        interactive_3d = bool(workload.get("interactive_heavy_active", False))

        if design_3d_mode or harness_paused or interactive_3d:
            allowed, reason = False, "design_3d_or_harness_paused"
        elif not ollama_enabled:
            allowed, reason = False, "ollama_manual_toggle_off"
        elif not self.is_ac_power(power):
            allowed, reason = False, f"power_not_ac({power_source})"
        elif not gpu_ok:
            allowed, reason = False, gpu_reason
        elif free_gb is None or free_gb < RAM_PRESSURE_ENTER_GB:
            allowed, reason = False, f"ram_below_local_llm_budget({free_gb}<{RAM_PRESSURE_ENTER_GB})"
        else:
            allowed, reason = True, "ollama_eligible"

        return {
            "allowed": allowed,
            "reason": reason,
            "power_source": power_source,
            "gpu_available": bool(gpu.get("available")),
            "vram_free_mb": gpu.get("vram_free_mb"),
            "free_ram_gb": free_gb,
            "ollama_enabled": ollama_enabled,
            "design_3d_mode": design_3d_mode,
            "harness_paused": harness_paused,
            "interactive_heavy_active": interactive_3d,
        }

    def update_pressure_state(self, free_ram_gb: float | None, interactive_heavy: bool = False) -> str:
        """Apply hysteresis so pressure state does not oscillate around 2.6 GB."""
        with self._lock:
            if free_ram_gb is None:
                self._pressure_mode = "CRITICAL"
                return self._pressure_mode
            if free_ram_gb < RAM_CRITICAL_GB:
                self._pressure_mode = "CRITICAL"
            elif self._pressure_mode == "CRITICAL":
                if free_ram_gb >= RAM_PRESSURE_EXIT_GB and not interactive_heavy:
                    self._pressure_mode = "NORMAL"
                elif free_ram_gb >= RAM_PRESSURE_ENTER_GB:
                    self._pressure_mode = "PRESSURE"
            elif self._pressure_mode == "PRESSURE":
                if free_ram_gb >= RAM_PRESSURE_EXIT_GB and not interactive_heavy:
                    self._pressure_mode = "NORMAL"
            else:  # NORMAL
                if free_ram_gb < RAM_PRESSURE_ENTER_GB or interactive_heavy:
                    self._pressure_mode = "PRESSURE"
            return self._pressure_mode

    def admit_task(
        self,
        task_class: str,
        *,
        snapshot: dict[str, Any] | None = None,
        controller_status: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Evaluate whether a task may run now or must be deferred to protect interactive work."""
        budget = TASK_BUDGETS.get(task_class, TASK_BUDGETS["light_task"])
        snap = snapshot or self.snapshot(use_cache=True)
        # Control plane is ALWAYS admitted so queue/UI/Telegram stay responsive
        if budget.task_class == "control_plane":
            return {"admitted": True, "action": "RUN", "reason": "control_plane_always_available", "budget": budget.__dict__}

        mem = snap.get("memory", {})
        free_gb = mem.get("free_gb")
        power = snap.get("power", {})
        workload = snap.get("workload", {})
        pressure = snap.get("pressure_mode", "PRESSURE")

        with self._lock:
            active_in_class = sum(1 for c in self._active_tasks.values() if c == budget.task_class)

        if active_in_class >= budget.max_concurrency:
            return {"admitted": False, "action": "DEFER", "reason": "concurrency_limit_reached", "budget": budget.__dict__}
        if free_gb is None or free_gb < budget.min_free_ram_gb:
            return {
                "admitted": False,
                "action": "DEFER",
                "reason": f"ram_below_budget({free_gb}<{budget.min_free_ram_gb})",
                "pressure_mode": pressure,
                "budget": budget.__dict__,
            }
        # Cloud tasks only require control-plane RAM and are never blocked by local 2.60 GB / battery / 3D guards
        if budget.task_class == "cloud_task":
            return {"admitted": True, "action": "RUN", "reason": "cloud_control_plane_budget_ok", "pressure_mode": pressure, "budget": budget.__dict__}
        if not budget.allow_on_battery and power.get("power_source") == "battery":
            return {"admitted": False, "action": "DEFER", "reason": "battery_conservation_policy", "budget": budget.__dict__}
        if budget.task_class == "local_llm":
            elig = self.evaluate_ollama_eligibility(controller_status=controller_status, snapshot=snap)
            if not elig["allowed"]:
                return {"admitted": False, "action": "DEFER", "reason": elig["reason"], "pressure_mode": pressure, "budget": budget.__dict__}
        if budget.priority >= 3 and (pressure in ("PRESSURE", "CRITICAL") or workload.get("interactive_heavy_active")):
            return {
                "admitted": False,
                "action": "DEFER",
                "reason": "interactive_priority_protection",
                "pressure_mode": pressure,
                "budget": budget.__dict__,
            }
        return {"admitted": True, "action": "RUN", "reason": "within_budget", "pressure_mode": pressure, "budget": budget.__dict__}

    def reserve_task_atomic(self, task_id: str, task_class: str, snapshot: dict[str, Any]) -> dict[str, Any]:
        """Reserve a permitted task under the same lock as active-task accounting."""
        with self._lock:
            if task_id in self._active_tasks or self._active_tasks:
                return {"admitted":False,"reason":"active_work_or_duplicate"}
            decision=self.admit_task(task_class,snapshot=snapshot)
            if decision.get("admitted") is True:
                self._active_tasks[task_id]=task_class
            return decision

    def register_active_task(self, task_id: str, task_class: str) -> None:
        with self._lock:
            self._active_tasks[task_id] = task_class

    def release_active_task(self, task_id: str) -> None:
        with self._lock:
            self._active_tasks.pop(task_id, None)

    def mark_model_used(self, model_name: str) -> None:
        with self._lock:
            self._model_last_used[model_name] = time.monotonic()

    def unload_idle_ollama_models(
        self,
        *,
        idle_seconds: int = DEFAULT_IDLE_MODEL_SECONDS,
        force_under_pressure: bool = False,
    ) -> list[dict[str, Any]]:
        """Release idle Ollama models from VRAM/RAM using keep_alive=0."""
        ollama = self.measure_ollama_models()
        if not ollama.get("online"):
            return []
        now = time.monotonic()
        results: list[dict[str, Any]] = []
        for model in ollama.get("resident", []):
            name = model["name"]
            with self._lock:
                last_used = self._model_last_used.get(name, 0.0)
            idle_for = now - last_used
            if force_under_pressure or idle_for >= idle_seconds:
                ok = False
                try:
                    body = json.dumps({"model": name, "keep_alive": 0, "prompt": ""}).encode("utf-8")
                    req = urllib.request.Request(
                        f"{self._ollama_url}/api/generate",
                        data=body,
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        ok = resp.status == 200
                except Exception:
                    ok = False
                results.append({"model": name, "unloaded": ok, "idle_seconds": round(idle_for, 1)})
        return results

    def snapshot(self, *, use_cache: bool = True, cache_ttl: float = 5.0) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if use_cache and self._snapshot_cache["data"] and (now - self._snapshot_cache["at"] < cache_ttl):
                return self._snapshot_cache["data"]
        mem = self.measure_memory()
        cpu_pct = self.measure_cpu_pct()
        power = self.measure_power()
        ollama = self.measure_ollama_models()
        gpu = self.measure_gpu(ollama)
        workload = self.detect_interactive_workload()
        pressure = self.update_pressure_state(mem.get("free_gb"), workload.get("interactive_heavy_active", False))
        with self._lock:
            active_tasks = dict(self._active_tasks)
        data = {
            "ok": True,
            "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "cpu": {"count": os.cpu_count(), "utilization_pct": cpu_pct},
            "memory": mem,
            "gpu": gpu,
            "power": power,
            "ollama": ollama,
            "workload": workload,
            "pressure_mode": pressure,
            "hysteresis": {
                "enter_pressure_gb": RAM_PRESSURE_ENTER_GB,
                "exit_pressure_gb": RAM_PRESSURE_EXIT_GB,
                "critical_gb": RAM_CRITICAL_GB,
            },
            "concurrency": {
                "active_count": len(active_tasks),
                "active_tasks": active_tasks,
                "budgets": {k: v.__dict__ for k, v in TASK_BUDGETS.items()},
            },
            "control_plane_available": True,
            "heavy_jobs_deferred": pressure in ("PRESSURE", "CRITICAL") or workload.get("interactive_heavy_active", False),
        }
        with self._lock:
            self._snapshot_cache.update(at=now, data=data)
        return data


_GLOBAL_MANAGER = ResourceManager()


def get_manager() -> ResourceManager:
    return _GLOBAL_MANAGER
