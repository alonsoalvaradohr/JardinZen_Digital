"""
hardware_gates.py — Compuertas Físicas Pre-Hardware y Preflight Determinista (JZ-041)

Garantías Innegociables BRÚJULA / KinetiX:
1. Zero-Movement Guarantee: Ninguna función abre descriptores serie (COMx) para lectura/escritura,
   lo cual en Arduino Mega provocaría un pulso DTR y auto-reset de placa.
2. Inspección pasiva de puertos COM vía Win32_PnPEntity / Win32_SerialPort.
3. Auditor determinista de SRAM para ejecutables AVR (.elf o volcado avr-nm):
   - Tope duro: 4,423 bytes (54.0% de 8,192 B de ATmega2560).
   - Bloqueo inmediato si excede 4,423 bytes.
   - Listado top-10 de símbolos en memoria RAM (.data + .bss: tipos D, d, B, b).
4. Runner compacto n0 con salida estricta de <= 5 líneas para no saturar el contexto del agente,
   persistiendo el log detallado completo en scratch/n0-latest.log.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
SCRATCH_DIR = HERE / "scratch"

# Límites duros del hardware Arduino Mega 2560 (KinetiX H-Gantry / Material-IA-CRAIA H6)
MEGA_SRAM_TOTAL_BYTES = 8192
MEGA_SRAM_MAX_ALLOWED_BYTES = 4423  # 54.0% tope duro
MEGA_SRAM_WARNING_THRESHOLD_BYTES = 4393  # Hoy usa 4,393 B (quedan 30 B)


def preflight_com_ports(expected_mega_port: Optional[str] = None,
                        expected_c5_port: Optional[str] = None) -> Dict[str, Any]:
    """
    Inspección pasiva de puertos COM en Windows usando PowerShell CIM/WMI.
    NUNCA abre el descriptor COMx (evita pulso DTR y auto-reset).
    Retorna información de puertos detectados y coincidencias con Mega y C5.
    """
    ports: List[Dict[str, Any]] = []
    error_msg: Optional[str] = None

    if os.name == "nt":
        ps_cmd = (
            "Get-CimInstance Win32_PnPEntity | "
            "Where-Object { $_.PNPClass -eq 'Ports' -or $_.Caption -match 'COM\\d+' } | "
            "Select-Object Name, Caption, DeviceID, Present, Status | "
            "ConvertTo-Json -Compress"
        )
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=10,
                check=False
            )
            raw = res.stdout.strip()
            if raw:
                try:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        data = [data]
                    for item in data:
                        name = item.get("Name") or item.get("Caption") or ""
                        dev_id = item.get("DeviceID") or ""
                        status = item.get("Status") or "OK"
                        com_match = re.search(r"\b(COM\d+)\b", name, re.IGNORECASE)
                        com_port = com_match.group(1).upper() if com_match else None
                        ports.append({
                            "port": com_port,
                            "name": name,
                            "device_id": dev_id,
                            "status": status,
                            "present": bool(item.get("Present", True))
                        })
                except Exception as exc:
                    error_msg = f"Error al parsear salida JSON de puertos: {exc}"
        except Exception as exc:
            error_msg = f"Error al consultar puertos vía WMI/CIM: {exc}"
    else:
        # Modo fallback no-Windows para pruebas unitarias / entornos POSIX
        dev_serial = Path("/dev/serial/by-id")
        if dev_serial.is_dir():
            for p in dev_serial.iterdir():
                ports.append({
                    "port": p.name,
                    "name": p.resolve().name,
                    "device_id": str(p),
                    "status": "OK",
                    "present": True
                })

    # Análisis de puertos para Mega y ESP32-C5
    detected_mega = None
    detected_c5 = None
    for p in ports:
        name_lower = p["name"].lower()
        dev_lower = p["device_id"].lower()
        port_id = p.get("port") or ""

        # Detección heurística de Arduino Mega (CH340, ATmega16U2, FTDI o match con puerto esperado)
        if expected_mega_port and port_id.upper() == expected_mega_port.upper():
            detected_mega = p
        elif not detected_mega and ("mega" in name_lower or "2560" in name_lower or "ch340" in name_lower or "16u2" in dev_lower):
            detected_mega = p

        # Detección heurística de ESP32-C5 / USB-JTAG-Serial
        if expected_c5_port and port_id.upper() == expected_c5_port.upper():
            detected_c5 = p
        elif not detected_c5 and ("esp32" in name_lower or "cp210" in name_lower or "jtag" in name_lower or "ch9102" in dev_lower):
            detected_c5 = p

    # Construir resumen conciso (<= 5 líneas)
    summary_lines = [
        f"Puertos COM detectados: {len(ports)}",
        f"Mega: {detected_mega['port'] if detected_mega else 'NO DETECTADO'} ({detected_mega['name'] if detected_mega else 'esperado: ' + str(expected_mega_port)})",
        f"ESP32-C5: {detected_c5['port'] if detected_c5 else 'NO DETECTADO'} ({detected_c5['name'] if detected_c5 else 'esperado: ' + str(expected_c5_port)})",
        f"Modo: Inspección pasiva sin apertura serial (Zero DTR pulse guarantee)",
        f"Estado global: {'LISTO' if (detected_mega or detected_c5) else 'SIN DISPOSITIVOS ROBÓTICOS'}"
    ]

    return {
        "status": "ok" if not error_msg else "warning",
        "error": error_msg,
        "total_ports": len(ports),
        "ports": ports,
        "detected_mega": detected_mega,
        "detected_c5": detected_c5,
        "summary": summary_lines[:5]
    }


def parse_nm_symbols(nm_output: str) -> Tuple[int, List[Dict[str, Any]]]:
    """
    Parsea la salida de `avr-nm --size-sort -S` (o texto equivalente).
    Filtra variables de RAM (.data y .bss: 'D', 'd', 'B', 'b').
    Retorna (total_sram_bytes, top_symbols).
    """
    symbols: List[Dict[str, Any]] = []
    total_sram = 0

    for line in nm_output.strip().splitlines():
        parts = line.split()
        if len(parts) >= 4:
            # Formato común: <address> <size> <type> <name>
            addr_str, size_str, sym_type, sym_name = parts[0], parts[1], parts[2], parts[3]
            if sym_type in ("D", "d", "B", "b"):
                try:
                    sz = int(size_str, 16)
                except ValueError:
                    try:
                        sz = int(size_str)
                    except ValueError:
                        continue
                total_sram += sz
                symbols.append({
                    "name": sym_name,
                    "size": sz,
                    "type": sym_type,
                    "section": ".data" if sym_type in ("D", "d") else ".bss",
                    "address": addr_str
                })
        elif len(parts) == 3:
            # Formato alternativo: <address> <type> <name> (sin columna de tamaño explícita)
            pass

    symbols.sort(key=lambda s: s["size"], reverse=True)
    return total_sram, symbols


def audit_avr_elf_sram(elf_path_or_nm_output: str,
                       is_raw_output: bool = False,
                       avr_nm_bin: str = "avr-nm") -> Dict[str, Any]:
    """
    Auditor determinista de SRAM para firmware Arduino Mega 2560.
    Calcula bytes exactos usados (.data + .bss) y valida contra el tope de 4,423 B.
    """
    nm_text = ""
    target_name = "raw_output"

    if is_raw_output:
        nm_text = elf_path_or_nm_output
    else:
        p = Path(elf_path_or_nm_output)
        if not p.is_file():
            return {
                "status": "error",
                "error": f"Archivo ELF no encontrado: {elf_path_or_nm_output}",
                "allowed": False
            }
        target_name = p.name
        # Invocar avr-nm --size-sort -S
        try:
            res = subprocess.run(
                [avr_nm_bin, "--size-sort", "-S", str(p)],
                capture_output=True,
                text=True,
                check=False,
                timeout=15
            )
            if res.returncode != 0:
                return {
                    "status": "error",
                    "error": f"Fallo al ejecutar {avr_nm_bin}: {res.stderr[:200]}",
                    "allowed": False
                }
            nm_text = res.stdout
        except FileNotFoundError:
            return {
                "status": "error",
                "error": f"No se encontró la herramienta {avr_nm_bin} en PATH.",
                "allowed": False
            }
        except Exception as exc:
            return {
                "status": "error",
                "error": f"Excepción al ejecutar {avr_nm_bin}: {exc}",
                "allowed": False
            }

    total_sram, symbols = parse_nm_symbols(nm_text)
    pct = round((total_sram / MEGA_SRAM_TOTAL_BYTES) * 100.0, 2)
    bytes_over = max(0, total_sram - MEGA_SRAM_MAX_ALLOWED_BYTES)
    allowed = (total_sram <= MEGA_SRAM_MAX_ALLOWED_BYTES)
    margin_bytes = MEGA_SRAM_MAX_ALLOWED_BYTES - total_sram

    top_10 = symbols[:10]

    # Resumen estricto en 5 líneas
    summary = [
        f"Auditoría SRAM Mega: {total_sram} B / {MEGA_SRAM_TOTAL_BYTES} B ({pct}%)",
        f"Límite máximo permitido: {MEGA_SRAM_MAX_ALLOWED_BYTES} B (54.0%)",
        f"Margen restante: {margin_bytes} B (base: 4,393 B, tope: 4,423 B)",
        f"Resultado compuerta: {'APROBADO' if allowed else f'BLOQUEADO (exceso de {bytes_over} B)'}",
        f"Top 1 RAM: {top_10[0]['name']} ({top_10[0]['size']} B, {top_10[0]['section']})" if top_10 else "Sin símbolos"
    ]

    return {
        "status": "ok" if allowed else "blocked",
        "target": target_name,
        "sram_bytes": total_sram,
        "sram_total_bytes": MEGA_SRAM_TOTAL_BYTES,
        "sram_pct": pct,
        "max_allowed_bytes": MEGA_SRAM_MAX_ALLOWED_BYTES,
        "margin_bytes": margin_bytes,
        "bytes_over": bytes_over,
        "allowed": allowed,
        "top_symbols": top_10,
        "summary": summary[:5]
    }


def run_n0_suite(test_command: Optional[List[str]] = None,
                 log_filename: str = "n0-latest.log") -> Dict[str, Any]:
    """
    Ejecuta la suite de pruebas n0 en PC midiendo con cronómetro cada grupo.
    Guarda el log exhaustivo en scratch/<log_filename> y devuelve al agente un
    resumen compacto de máximo 5 líneas.
    """
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    log_path = SCRATCH_DIR / log_filename

    # Comando por defecto: correr pytest en el repositorio
    if not test_command:
        test_command = ["pytest", "-v"]

    start_time = time.monotonic()
    success = False
    returncode = -1
    raw_output = ""

    try:
        proc = subprocess.run(
            test_command,
            capture_output=True,
            text=True,
            timeout=180
        )
        returncode = proc.returncode
        raw_output = f"=== STDOUT ===\n{proc.stdout}\n\n=== STDERR ===\n{proc.stderr}\n"
        success = (returncode == 0)
    except subprocess.TimeoutExpired as exc:
        raw_output = f"TIMEOUT EXPIRED: {exc}\n{exc.stdout}\n{exc.stderr}"
        returncode = 124
    except Exception as exc:
        raw_output = f"ERROR AL EJECUTAR N0: {exc}"
        returncode = 1

    elapsed = round(time.monotonic() - start_time, 2)

    # Persistir log en scratch/
    try:
        log_path.write_text(raw_output, encoding="utf-8", errors="replace")
    except Exception as exc:
        raw_output += f"\nError al guardar log en {log_path}: {exc}"

    # Generar salida compacta de 5 líneas
    cmd_str = " ".join(test_command)
    summary_lines = [
        f"n0 Suite: {'PASS' if success else 'FAIL'} (código {returncode})",
        f"Comando: {cmd_str[:60]}",
        f"Duración: {elapsed} s",
        f"Log completo: scratch/{log_filename}",
        f"Estado: {'Pruebas de PC concluidas sin errores' if success else 'Fallo detectado en suite n0'}"
    ]

    return {
        "status": "ok" if success else "failed",
        "returncode": returncode,
        "elapsed_sec": elapsed,
        "log_path": str(log_path),
        "summary": summary_lines[:5]
    }
