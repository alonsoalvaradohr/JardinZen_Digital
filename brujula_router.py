#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
BRÚJULA v4.0 — Ruteador Frugal de Modelos por Cuota, Tiempo de Recuperación y Guardián de RAM/VRAM.

Autoría y propiedad: Alonso Alvarado Hernández (Harness personal BRÚJULA).
Selecciona siempre el MENOR modelo capaz para el estado actual (Smallest-First),
protegiendo la RAM del escritorio (Fusion 360 / multi-monitor) y maximizando las llamadas
sostenibles por hora antes del próximo reset de cuota.
"""
from __future__ import annotations

import ctypes
import datetime
import glob
import json
import os
import shutil
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

import win_process

# Si hay menos de 2.6 GB de RAM física libre (ej. Fusion 360 activo), NO levantar LLM local en Ollama
MIN_FREE_RAM_FOR_LOCAL_LLM_GB = 2.60

RESERVE_FLOOR_5H = 0.05
RESERVE_FLOOR_7D = 0.10


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    cli: str               # "cpu" | "ollama" | "agy" | "codex"
    provider_family: str   # "deterministic" | "local_qwen" | "google_gemini" | "openai_gpt" | "anthropic_claude"
    quota_pool: str        # "CPU" | "Ollama_Local" | "AGY_Gemini" | "Codex_OpenAI" | "AGY_Claude_GPT"
    tier: int              # 0..4
    effort: str            # "none" | "low" | "medium" | "high"
    pool_cost_fraction: float  # Fracción estimada consumida de su propio pool por llamada


MODEL_CATALOG: List[ModelSpec] = [
    # Tier 0 — Determinista CPU (0 tokens)
    ModelSpec("cpu-deterministic", "cpu", "deterministic", "CPU", 0, "none", 0.0),

    # Tier 1 — Local ligero en Ollama (0 tokens cloud; descarga a los 45s; sujeto a Guardián de RAM)
    ModelSpec("qwen2.5:3b", "ollama", "local_qwen", "Ollama_Local", 1, "low", 0.0001),

    # Tier 2 — Cloud Ultra-Frugal (Ejecutor por defecto S6, S1, consultas READ_ONLY)
    ModelSpec("gemini-4-hydrogen-low", "agy", "google_gemini", "AGY_Gemini", 2, "low", 0.004),
    ModelSpec("gpt-5.6-luna", "codex", "openai_gpt", "Codex_OpenAI", 2, "low", 0.004),
    ModelSpec("gemini-4-hydrogen-medium", "agy", "google_gemini", "AGY_Gemini", 2, "medium", 0.007),
    ModelSpec("gpt-6-luna", "codex", "openai_gpt", "Codex_OpenAI", 2, "medium", 0.007),

    # Tier 3 — Cloud Balanceado (Proponente de Roadmap S4, síntesis S3 y escalamiento único de S6)
    ModelSpec("gemini-4-carbon-medium", "agy", "google_gemini", "AGY_Gemini", 3, "medium", 0.015),
    ModelSpec("gpt-6-sol", "codex", "openai_gpt", "Codex_OpenAI", 3, "medium", 0.015),
    ModelSpec("gemini-4-neon-medium", "agy", "google_gemini", "AGY_Gemini", 3, "medium", 0.018),
    ModelSpec("gpt-6.1-sol", "codex", "openai_gpt", "Codex_OpenAI", 3, "medium", 0.018),

    # Tier 4 — Cloud Frontier High (Reservado exclusivamente a Auditoría Adversarial S5 y arquitectura crítica)
    ModelSpec("gpt-6.2-sol", "codex", "openai_gpt", "Codex_OpenAI", 4, "high", 0.030),
    ModelSpec("gemini-4-carbon-high", "agy", "google_gemini", "AGY_Gemini", 4, "high", 0.030),
    ModelSpec("gpt-6.3-astra", "codex", "openai_gpt", "Codex_OpenAI", 4, "high", 0.035),
    ModelSpec("gemini-4-neon-high", "agy", "google_gemini", "AGY_Gemini", 4, "high", 0.035),
    ModelSpec("claude-sonnet-5-5-high", "agy", "anthropic_claude", "AGY_Claude_GPT", 4, "high", 0.035),
]

STATE_MIN_TIER: Dict[str, int] = {
    "S0_INTAKE_COMMITS": 0,
    "S1_PROBLEM_SPEC": 2,
    "S2_LOCAL_EVIDENCE": 0,
    "S3_EXTERNAL_RESEARCH": 3,
    "S4_ROADMAP_PROPOSAL": 3,
    "S5_ADVERSARIAL_AUDIT": 4,
    "S6_FRUGAL_EXECUTION": 2,
    "S7_VERIFY_AND_HITL": 0,
    "S8_COMMIT_AND_CLOSE": 1,
    "READ_ONLY_QUERY": 2,
}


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


def get_system_memory_status() -> Dict[str, float]:
    """Lee RAM física disponible en Windows en < 0.1 ms sin dependencias externas."""
    if os.name != "nt":
        return {"total_ram_gb": 16.0, "free_ram_gb": 4.0, "ram_load_pct": 75.0}
    stat = _MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(stat)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
    return {
        "total_ram_gb": round(stat.ullTotalPhys / (1024 ** 3), 2),
        "free_ram_gb": round(stat.ullAvailPhys / (1024 ** 3), 2),
        "ram_load_pct": float(stat.dwMemoryLoad),
    }


@contextmanager
def acquire_tensor_mutex(timeout_ms: int = 15000) -> Generator[bool, None, None]:
    """Named Mutex global de Windows para evitar colisiones de VRAM entre procesos BRÚJULA."""
    if os.name != "nt":
        yield True
        return
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.CreateMutexW(None, False, "Local\\JardinZenTensorLock")
    if not handle:
        yield False
        return
    acquired = False
    try:
        res = kernel32.WaitForSingleObject(handle, int(timeout_ms))
        acquired = res in (0x00000000, 0x00000080)  # WAIT_OBJECT_0 o WAIT_ABANDONED
        yield acquired
    finally:
        if acquired:
            kernel32.ReleaseMutex(handle)
        kernel32.CloseHandle(handle)


def _hours_until(iso_or_epoch: Any, now_ts: float, default_hours: float) -> float:
    if iso_or_epoch is None or iso_or_epoch == "":
        return default_hours
    try:
        if isinstance(iso_or_epoch, (int, float)):
            target_ts = float(iso_or_epoch)
        else:
            s = str(iso_or_epoch).strip()
            if s.isdigit():
                target_ts = float(s)
            else:
                if s.endswith("Z"):
                    s = s[:-1] + "+00:00"
                target_ts = datetime.datetime.fromisoformat(s).timestamp()
        return (target_ts - now_ts) / 3600.0
    except Exception:
        return default_hours


def collect_ollama_pool(mem_info: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    mem = mem_info or get_system_memory_status()
    free_ram = mem["free_ram_gb"]
    if free_ram < MIN_FREE_RAM_FOR_LOCAL_LLM_GB:
        return {
            "available": False,
            "reason": f"RAM libre ({free_ram:.2f} GB) < umbral seguro ({MIN_FREE_RAM_FOR_LOCAL_LLM_GB:.2f} GB; protegiendo Fusion 360/escritorio)",
            "installed_models": [],
            "windows": [],
        }
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        names = [m.get("name", "") for m in data.get("models", [])]
        return {
            "available": len(names) > 0,
            "reason": "ok",
            "installed_models": names,
            "windows": [{"window": "local", "remaining": 1.0, "hours_to_reset": 0.25, "floor": 0.0}],
        }
    except Exception as exc:
        return {"available": False, "reason": f"Ollama inactivo: {exc}", "installed_models": [], "windows": []}


def resolve_provider_binary(cli_name: str) -> Optional[str]:
    """Localiza ejecutables de proveedores en PATH o rutas estándar de Windows."""
    direct = shutil.which(cli_name)
    if direct and Path(direct).is_file():
        return direct
    known: Dict[str, List[str]] = {
        "codex": [
            os.path.expandvars(r"%APPDATA%\npm\codex.CMD"),
            os.path.expandvars(r"%APPDATA%\npm\codex.ps1"),
        ],
        "agy": [
            os.path.expandvars(r"%LOCALAPPDATA%\agy\bin\agy.EXE"),
            os.path.expandvars(r"%LOCALAPPDATA%\agy\bin\agy.exe"),
        ],
        "claude": [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\claude\claude.exe"),
            os.path.expanduser(r"~\.local\bin\claude.exe"),
        ],
        "ollama": [
            os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.EXE"),
        ],
    }
    for cand in known.get(cli_name, []):
        if cand and Path(cand).is_file():
            return cand
    return None


def probe_provider_status(cli_name: str) -> Dict[str, Any]:
    """Distingue ausencia técnica (MISSING_BINARY) de telemetría fallida o disponibilidad real."""
    bin_path = resolve_provider_binary(cli_name)
    if not bin_path:
        return {"cli": cli_name, "status": "MISSING_BINARY", "binary": None}
    if cli_name == "agy":
        try:
            res = win_process.run_silent([bin_path, "usage"], timeout=8)
            has_table = any("\t" in ln for ln in (res.stdout + "\n" + res.stderr).splitlines())
            if res.returncode != 0 or not has_table:
                return {"cli": cli_name, "status": "TELEMETRY_UNAVAILABLE", "binary": bin_path, "rc": res.returncode}
        except Exception as exc:
            return {"cli": cli_name, "status": "TELEMETRY_UNAVAILABLE", "binary": bin_path, "error": str(exc)}
    return {"cli": cli_name, "status": "AVAILABLE", "binary": bin_path}


def collect_agy_pools(now_ts: Optional[float] = None) -> Dict[str, Dict[str, Any]]:
    now = now_ts or time.time()
    pools: Dict[str, Dict[str, Any]] = {
        "AGY_Gemini": {"available": True, "windows": []},
        "AGY_Claude_GPT": {"available": True, "windows": []},
    }
    agy_bin = resolve_provider_binary("agy")
    if not agy_bin:
        for pk in pools:
            pools[pk]["available"] = False
            pools[pk]["status"] = "MISSING_BINARY"
        return pools
    try:
        res = win_process.run_silent(
            [agy_bin, "usage"],
            encoding="utf-8",
            errors="replace",
            timeout=8,
        )
        raw_lines = [ln.strip() for ln in (res.stdout + "\n" + res.stderr).splitlines() if "\t" in ln]
        for ln in raw_lines:
            parts = [p.strip() for p in ln.split("\t")]
            if len(parts) < 3:
                continue
            group, win_label, val_str = parts[0], parts[1], parts[2]
            reset_str = parts[3] if len(parts) >= 4 else ""
            pool_key = "AGY_Gemini" if "gemini" in group.lower() else "AGY_Claude_GPT"

            if val_str.lower() == "disabled":
                continue
            if val_str.endswith("%"):
                rem = max(0.0, min(1.0, float(val_str[:-1]) / 100.0))
            else:
                continue

            is_5h = "five hour" in win_label.lower() or "5h" in win_label.lower()
            default_h = 5.0 if is_5h else 168.0
            hrs = _hours_until(reset_str, now, default_h)
            if hrs <= 0:
                rem = 1.0
                hrs = default_h
            pools[pool_key]["windows"].append({
                "window": "5h" if is_5h else "7d",
                "remaining": rem,
                "hours_to_reset": hrs,
                "floor": RESERVE_FLOOR_5H if is_5h else RESERVE_FLOOR_7D,
            })
    except Exception as exc:
        # Fallback conservador si el CLI no responde
        for pk in pools:
            pools[pk]["error"] = str(exc)

    for pk, pdata in pools.items():
        if not pdata["windows"]:
            pdata["available"] = False
        elif any(w["remaining"] <= w["floor"] for w in pdata["windows"]):
            pdata["available"] = False
    return pools


def collect_codex_pool(now_ts: Optional[float] = None, sessions_root: Optional[Path] = None) -> Dict[str, Any]:
    now = now_ts or time.time()
    root = sessions_root or Path(os.path.expanduser(r"~\.codex\sessions"))
    if not root.exists():
        return {"available": False, "reason": "No existe ~/.codex/sessions", "windows": []}

    files = sorted(glob.glob(str(root / "**" / "*.jsonl"), recursive=True), key=os.path.getmtime, reverse=True)
    for fp in files[:8]:
        try:
            with open(fp, encoding="utf-8", errors="ignore") as f:
                lines = f.readlines()
            for ln in reversed(lines):
                if '"rate_limits"' not in ln:
                    continue
                ev = json.loads(ln)
                rl = (ev.get("payload") or {}).get("rate_limits") or {}
                windows = []
                for key, w_name, default_h, floor in (
                    ("primary", "5h", 5.0, RESERVE_FLOOR_5H),
                    ("secondary", "7d", 168.0, RESERVE_FLOOR_7D),
                ):
                    w_obj = rl.get(key)
                    if not isinstance(w_obj, dict):
                        continue
                    used_pct = float(w_obj.get("used_percent", 0.0))
                    rem = max(0.0, min(1.0, 1.0 - (used_pct / 100.0)))
                    win_h = float(w_obj.get("window_minutes", default_h * 60.0)) / 60.0
                    hrs = _hours_until(w_obj.get("resets_at"), now, win_h)
                    # Proyección de rollover determinista cuando el log es anterior al reset ya cumplido
                    if hrs <= 0:
                        rem = 1.0
                        hrs = win_h
                    windows.append({
                        "window": w_name,
                        "remaining": round(rem, 4),
                        "hours_to_reset": round(hrs, 3),
                        "floor": floor,
                    })
                if windows:
                    avail = all(w["remaining"] > w["floor"] for w in windows)
                    return {"available": avail, "source_file": fp, "windows": windows}
        except Exception:
            continue
    return {"available": False, "reason": "Sin eventos rate_limits recientes", "windows": []}


def collect_all_quota_pools(now_ts: Optional[float] = None, db_path: Optional[Path] = None) -> Dict[str, Any]:
    now = now_ts or time.time()
    mem = get_system_memory_status()
    agy = collect_agy_pools(now_ts=now)
    pools = {
        "CPU": {"available": True, "windows": [{"window": "cpu", "remaining": 1.0, "hours_to_reset": 0.01, "floor": 0.0}]},
        "Ollama_Local": collect_ollama_pool(mem_info=mem),
        "AGY_Gemini": agy["AGY_Gemini"],
        "AGY_Claude_GPT": agy["AGY_Claude_GPT"],
        "Codex_OpenAI": collect_codex_pool(now_ts=now),
    }
    # Integrar cooldowns dinámicos por interrupción de cuota ("Individual quota reached. Resets in ...")
    try:
        import brujula_state
        cooldowns = brujula_state.get_active_cooldowns(db_path=db_path)
        for pool_name, until_ts in cooldowns.items():
            if pool_name in pools and until_ts > now:
                pools[pool_name]["available"] = False
                pools[pool_name]["cooldown_remaining_sec"] = round(until_ts - now, 1)
    except Exception:
        pass

    return {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "memory": mem,
        "pools": pools,
    }


def score_model(spec: ModelSpec, pools_snapshot: Dict[str, Any]) -> Optional[float]:
    """
    Calcula llamadas sostenibles por hora (Lambda_m) aplicando primero la guarda dura
    de headroom instantáneo: R_{p,w} - R_{min,w} >= pool_cost_fraction.
    Retorna None si el modelo no es elegible.
    """
    if spec.tier == 0:
        return 1e9

    pool = (pools_snapshot.get("pools") or {}).get(spec.quota_pool)
    if not pool or not pool.get("available"):
        return None

    if spec.cli == "ollama":
        installed = {m.lower() for m in pool.get("installed_models", [])}
        if spec.model_id.lower() not in installed:
            return None

    windows = pool.get("windows") or []
    if not windows:
        return None

    cost = max(1e-6, spec.pool_cost_fraction)
    rates: List[float] = []
    for w in windows:
        net_rem = float(w["remaining"]) - float(w["floor"])
        if net_rem < cost:
            return None  # Guarda dura: evita fallo 429 a mitad de turno
        dt_hours = max(0.25, float(w["hours_to_reset"]))
        rates.append((net_rem / dt_hours) / cost)

    return min(rates) if rates else None


def select_model_for_state(
    state: str,
    exclude_provider_family: Optional[str] = None,
    escalate_tier: int = 0,
    pools_snapshot: Optional[Dict[str, Any]] = None,
    exclude_model_ids: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Selección lexicográfica Smallest-First:
    1. Empieza en el tier mínimo requerido por el estado (+ escalate_tier si aplica).
    2. Nunca sube a un tier más caro si existe un modelo viable en el tier actual
       (salvo que Tier 1 local esté desactivado por baja RAM para proteger Fusion 360,
        en cuyo caso salta limpiamente a Tier 2 frugal).
    3. En S5_ADVERSARIAL_AUDIT impone familia de proveedor distinta a S4; si solo queda
       1 familia viva en toda la PC, marca degraded_single_family=True explícitamente.
    """
    snap = pools_snapshot or collect_all_quota_pools()
    excluded_models = {str(x) for x in (exclude_model_ids or []) if str(x).strip()}
    base_tier = min(4, STATE_MIN_TIER.get(state, 2) + max(0, int(escalate_tier)))

    if base_tier == 0:
        cpu_spec = MODEL_CATALOG[0]
        return {
            "selected": cpu_spec.__dict__,
            "sustainable_calls_per_hour": 1e9,
            "degraded_single_family": False,
            "memory": snap["memory"],
        }

    # Intentar desde base_tier hacia arriba solo si el tier inferior completo no está disponible (ej. Tier 1 sin RAM libre)
    for tier in range(base_tier, 5):
        tier_candidates = [m for m in MODEL_CATALOG if m.tier == tier]
        scored: List[tuple[float, ModelSpec]] = []
        for m in tier_candidates:
            if m.model_id in excluded_models:
                continue
            if exclude_provider_family and m.provider_family == exclude_provider_family:
                continue
            sc = score_model(m, snap)
            if sc is not None:
                scored.append((sc, m))

        if scored:
            # Ordenar por menor costo fraccional primero (menor effort) y mayor runway horario
            scored.sort(key=lambda pair: (-pair[0], pair[1].pool_cost_fraction))
            best_score, best_spec = scored[0]
            return {
                "selected": best_spec.__dict__,
                "sustainable_calls_per_hour": round(best_score, 3),
                "degraded_single_family": False,
                "memory": snap["memory"],
            }

    # Fallback degradado únicamente si se pidió diversidad de proveedor (S5) y solo sobrevive 1 familia con cuota
    if exclude_provider_family:
        fallback_scored: List[tuple[float, ModelSpec]] = []
        for m in MODEL_CATALOG:
            if m.model_id in excluded_models:
                continue
            if m.tier >= base_tier:
                sc = score_model(m, snap)
                if sc is not None:
                    fallback_scored.append((sc, m))
        if fallback_scored:
            fallback_scored.sort(key=lambda pair: (pair[1].tier, -pair[0]))
            best_score, best_spec = fallback_scored[0]
            return {
                "selected": best_spec.__dict__,
                "sustainable_calls_per_hour": round(best_score, 3),
                "degraded_single_family": True,
                "memory": snap["memory"],
            }

    raise RuntimeError("Ningún pool de modelos tiene cuota o RAM suficiente por encima del piso de seguridad.")


if __name__ == "__main__":
    snap_now = collect_all_quota_pools()
    report = {
        "quota_snapshot": snap_now,
        "recommended_by_state": {
            st: select_model_for_state(st, pools_snapshot=snap_now)["selected"]
            for st in ("S1_PROBLEM_SPEC", "S4_ROADMAP_PROPOSAL", "S6_FRUGAL_EXECUTION", "S8_COMMIT_AND_CLOSE")
        },
    }
    s4_fam = report["recommended_by_state"]["S4_ROADMAP_PROPOSAL"]["provider_family"]
    report["recommended_by_state"]["S5_ADVERSARIAL_AUDIT"] = select_model_for_state(
        "S5_ADVERSARIAL_AUDIT", exclude_provider_family=s4_fam, pools_snapshot=snap_now
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
