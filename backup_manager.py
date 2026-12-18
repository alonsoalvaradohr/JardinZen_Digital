#!/usr/bin/env python3
"""Backup inventory, SQLite online backup API, recoverability verification, and controlled retention.

FASE 2 (R16): Uses Git for versioned code and SQLite Online Backup API solely for
data protection or migrations. Never deletes existing backups without verifying
recoverability and exact duplicate SHA-256 match first.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import uuid
from typing import Any

STATE_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local"))) / "JardinZen"
BACKUPS_DIR = STATE_DIR / "backups"

DEFAULT_RETENTION_POLICY: dict[str, Any] = {
    "policy_version": 1,
    "code_backup_method": "git",
    "sqlite_backup_method": "sqlite3_online_backup_api",
    "keep_latest_per_db": 2,
    "keep_milestone_dirs": True,
    "remove_only_verified_duplicates": True,
    "require_quick_check_before_cleanup": True,
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_sqlite_recoverable(path: Path) -> dict[str, Any]:
    """Verify a SQLite backup file opens cleanly in read-only mode and passes quick_check."""
    if not path.is_file():
        return {"ok": False, "path": str(path), "error": "file_missing"}
    if path.stat().st_size == 0:
        return {"ok": False, "path": str(path), "error": "empty_file"}
    try:
        uri = path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as con:
            row = con.execute("PRAGMA quick_check").fetchone()
            status = row[0] if row else "unknown"
        return {"ok": status == "ok", "path": str(path), "quick_check": status}
    except (sqlite3.Error, OSError) as exc:
        return {"ok": False, "path": str(path), "error": f"{type(exc).__name__}: {exc}"}


def online_sqlite_backup(source_db: Path, dest_db: Path, *, verify: bool = True, overwrite: bool = False) -> dict[str, Any]:
    """Create a consistent SQLite snapshot using the SQLite Online Backup API + SHA-256 manifest."""
    if not source_db.is_file():
        raise FileNotFoundError(f"Source DB not found: {source_db}")
    dest_db.parent.mkdir(parents=True, exist_ok=True)
    if source_db.resolve() == dest_db.resolve():
        raise ValueError("source_and_destination_must_differ")
    if dest_db.exists() and not overwrite:
        raise FileExistsError(f"Destination backup already exists (refusing silent overwrite): {dest_db}")
    tmp = dest_db.with_name(f"{dest_db.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        src_uri = source_db.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(src_uri, uri=True, timeout=30)) as src_con, \
             closing(sqlite3.connect(str(tmp), timeout=30)) as dst_con:
            src_con.backup(dst_con, pages=1000)
        os.replace(tmp, dest_db)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    digest = sha256_file(dest_db)
    sidecar = Path(str(dest_db) + ".sha256")
    sidecar.write_text(f"{digest}  {dest_db.name}\n", encoding="utf-8")
    check = verify_sqlite_recoverable(dest_db) if verify else {"ok": True, "quick_check": "skipped"}
    return {
        "ok": bool(check.get("ok")),
        "source": str(source_db),
        "destination": str(dest_db),
        "bytes": dest_db.stat().st_size,
        "sha256": digest,
        "sidecar": str(sidecar),
        "verification": check,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def _is_reparse_or_link(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return True
    import stat
    if stat.S_ISLNK(info.st_mode) or getattr(path, "is_junction", lambda: False)():
        return True
    if getattr(info, "st_file_attributes", 0) & 0x400:  # FILE_ATTRIBUTE_REPARSE_POINT
        return True
    return False


def inventory_backups(backups_dir: Path = BACKUPS_DIR, *, full_hash_max_mb: int = 200) -> dict[str, Any]:
    """Inventory backup files and directories with sizes, hashes, and duplicate groups (denies reparse points)."""
    if not backups_dir.is_dir() or _is_reparse_or_link(backups_dir):
        return {"ok": True, "backups_dir": str(backups_dir), "total_bytes": 0, "entries": [], "duplicates": {}}
    entries: list[dict[str, Any]] = []
    hash_map: dict[str, list[str]] = {}
    total_bytes = 0
    max_bytes = full_hash_max_mb * 1024 * 1024

    for item in sorted(backups_dir.iterdir(), key=lambda p: p.name.lower()):
        if _is_reparse_or_link(item):
            continue
        if item.is_file():
            sz = item.stat().st_size
            total_bytes += sz
            sidecar = Path(str(item) + ".sha256")
            sidecar_tokens = (
                sidecar.read_text(encoding="utf-8", errors="replace").strip().split()
                if sidecar.is_file()
                else []
            )
            if sidecar_tokens:
                digest = sidecar_tokens[0].lower()
                mode = "sidecar_sha256"
            elif sz <= max_bytes:
                digest = sha256_file(item)
                mode = "full_sha256"
            else:
                h = hashlib.sha256()
                with item.open("rb") as f:
                    h.update(f.read(4 * 1024 * 1024))
                    f.seek(max(0, sz - 4 * 1024 * 1024))
                    h.update(f.read(4 * 1024 * 1024))
                digest = f"headtail:{sz}:{h.hexdigest()[:24]}"
                mode = "fast_fingerprint"
            if sz > 0 and not item.name.endswith((".sha256", "-shm", "-wal")):
                hash_map.setdefault(digest, []).append(item.name)
            entries.append({
                "name": item.name,
                "kind": "file",
                "bytes": sz,
                "sha256": digest,
                "hash_mode": mode,
                "mtime": datetime.fromtimestamp(item.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
            })
        elif item.is_dir():
            dsz = 0
            fcnt = 0
            for base, dirs, files in os.walk(item, followlinks=False):
                bp = Path(base)
                dirs[:] = [d for d in dirs if not _is_reparse_or_link(bp / d)]
                for fn in files:
                    fp = bp / fn
                    if _is_reparse_or_link(fp):
                        continue
                    try:
                        dsz += fp.stat().st_size
                        fcnt += 1
                    except OSError:
                        continue
            total_bytes += dsz
            entries.append({
                "name": item.name,
                "kind": "dir",
                "bytes": dsz,
                "file_count": fcnt,
                "mtime": datetime.fromtimestamp(item.stat().st_mtime, timezone.utc).isoformat(timespec="seconds"),
            })

    duplicates = {h: names for h, names in hash_map.items() if len(names) > 1}
    return {
        "ok": True,
        "backups_dir": str(backups_dir),
        "policy": DEFAULT_RETENTION_POLICY,
        "total_bytes": total_bytes,
        "total_gb": round(total_bytes / (1024 ** 3), 2),
        "entry_count": len(entries),
        "duplicate_groups": duplicates,
        "entries": entries,
    }


def plan_controlled_cleanup(backups_dir: Path = BACKUPS_DIR, *, apply: bool = False) -> dict[str, Any]:
    """Identify exact duplicate backups; only delete if survivor passes recoverability verification."""
    inv = inventory_backups(backups_dir)
    actions: list[dict[str, Any]] = []
    reclaimed = 0
    for digest, names in inv["duplicate_groups"].items():
        if not digest or digest.startswith("headtail:"):
            # Never auto-delete without full SHA-256 verification
            continue
        ordered = sorted(names)
        survivor = backups_dir / ordered[-1]  # Keep newest sorted filename
        if not survivor.is_file():
            continue
        # Always recompute real SHA-256 on survivor and candidates; never trust sidecars for deletion.
        survivor_real_sha = sha256_file(survivor)
        if survivor.suffix.lower() in (".sqlite3", ".db", ".bak"):
            ver = verify_sqlite_recoverable(survivor)
            if not ver.get("ok"):
                actions.append({
                    "action": "SKIP_UNRECOVERABLE_SURVIVOR",
                    "survivor": survivor.name,
                    "verification": ver,
                })
                continue
        for dup_name in ordered[:-1]:
            dup_path = backups_dir / dup_name
            if not dup_path.is_file():
                continue
            dup_real_sha = sha256_file(dup_path)
            if dup_real_sha != survivor_real_sha:
                actions.append({
                    "action": "SKIP_HASH_MISMATCH",
                    "target": dup_name,
                    "kept_survivor": survivor.name,
                    "expected_sha256": survivor_real_sha,
                    "actual_sha256": dup_real_sha,
                })
                continue
            sz = dup_path.stat().st_size
            rec = {
                "action": "DELETED" if apply else "DRY_RUN_DELETE",
                "target": dup_name,
                "kept_survivor": survivor.name,
                "sha256": survivor_real_sha,
                "bytes": sz,
            }
            if apply:
                dup_path.unlink()
                reclaimed += sz
            actions.append(rec)
    return {
        "ok": True,
        "applied": apply,
        "reclaimed_bytes": reclaimed,
        "actions": actions,
    }


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser(description="BRÚJULA Backup Manager (SQLite online backup & retention)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("inventory")
    p_clean = sub.add_parser("cleanup")
    p_clean.add_argument("--apply", action="store_true")
    p_bak = sub.add_parser("backup-sqlite")
    p_bak.add_argument("source", type=Path)
    p_bak.add_argument("dest", type=Path)
    args = parser.parse_args()
    if args.cmd == "inventory":
        print(json.dumps(inventory_backups(), ensure_ascii=False, indent=2))
    elif args.cmd == "cleanup":
        print(json.dumps(plan_controlled_cleanup(apply=args.apply), ensure_ascii=False, indent=2))
    elif args.cmd == "backup-sqlite":
        print(json.dumps(online_sqlite_backup(args.source, args.dest), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
