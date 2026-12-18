#!/usr/bin/env python3
"""Silent pythonw runner for the scheduled JardinZen_Jardinero hourly task.

Replaces visible cmd.exe / powershell.exe scheduled launches so hourly pot
ingestion never flashes a console window on Windows.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time

import win_process

HERE = Path(__file__).resolve().parent
STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
RUNTIME_FILE = STATE_DIR / "runtime.json"
CONFIG_FILE = HERE / "config.json"
LOG_FILE = STATE_DIR / "logs" / "jardinero-scheduled.jsonl"


def main() -> int:
    logger = win_process.get_rotating_logger("jardinzen.scheduled_runner", LOG_FILE)
    if not RUNTIME_FILE.is_file():
        logger.info(json.dumps({
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "event": "runner_skipped_uninitialized",
            "runtime_exists": False,
        }, sort_keys=True))
        return 0
    cmd = [
        str(win_process.preferred_pythonw()),
        "-B",
        str(HERE / "jardinero.py"),
        "run",
        "--runtime",
        str(RUNTIME_FILE),
        "--config",
        str(CONFIG_FILE),
    ]
    started = time.monotonic()
    try:
        res = win_process.run_silent(cmd, cwd=HERE, timeout=3600, check=False)
        logger.info(json.dumps({
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "event": "runner_completed",
            "returncode": res.returncode,
            "elapsed_sec": round(time.monotonic() - started, 2),
        }, sort_keys=True))
        return int(res.returncode)
    except Exception as exc:
        logger.info(json.dumps({
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "event": "runner_error",
            "error": type(exc).__name__,
            "elapsed_sec": round(time.monotonic() - started, 2),
        }, sort_keys=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
