#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""
BRÚJULA v4.0 — Mantenimiento Independiente y Autorizado del Kernel (Owner-Only).

Autoría y propiedad: Alonso Alvarado Hernández.
Permite preparar, validar, respaldar, promover y revertir una versión candidata
aislada del kernel BRÚJULA sin alterar el Soft Harness operativo, configuraciones
globales ni bases productivas hasta superar validación y recibir autorización
explícita del propietario (sin ancestro de agente en el árbol de procesos).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import stat
import tempfile
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import brujula_gate

KERNEL_FILES = (
    "brujula_state.py",
    "brujula_router.py",
    "brujula_gate.py",
    "brujula_factory.py",
    "brujula_hygiene.py",
    "mcp_server.py",
)

CODEX_TRANSPORT_FILE = "codex_isolated_transport.py"
RELEASE_FILES = KERNEL_FILES + (CODEX_TRANSPORT_FILE,)

DEFAULT_STATE_DIR = Path(os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))) / "JardinZen"


def _utc_stamp() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_owner_context() -> None:
    """Verifica que la operación no sea invocada por un agente o subproceso con lease."""
    if os.environ.get("BRUJULA_LEASE_TOKEN") or os.environ.get("BRUJULA_HEADLESS_STAGE"):
        raise PermissionError("[BRÚJULA MAINTENANCE] Prohibido ejecutar mantenimiento desde un subproceso de agente.")
    ancestor = brujula_gate.detect_agent_ancestor_process()
    if ancestor:
        raise PermissionError(
            f"[BRÚJULA MAINTENANCE] Operación owner-only denegada: agente '{ancestor}' detectado en árbol de procesos."
        )


def _plain(path: Path) -> Path:
    """Reject link/reparse targets before resolving. No arbitrary manifest paths."""
    absolute=Path(os.path.abspath(path))
    for part in (absolute,*absolute.parents):
        if part.is_symlink() or (part.exists() and getattr(part.lstat(),"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0)):
            raise RuntimeError("[BRUJULA MAINTENANCE] Enlace/reparse directo o ancestro no autorizado.")
    return path


def _roots(a: Path, b: Path) -> tuple[Path, Path]:
    a,b=_plain(a).resolve(),_plain(b).resolve()
    if a==b or a in b.parents or b in a.parents:
        raise RuntimeError("[BRUJULA MAINTENANCE] Raíces de mantenimiento no aisladas.")
    return a,b


def _inventory(names) -> tuple[str,...]:
    if not isinstance(names,(tuple,list,dict)) or not names or len(names)!=len(set(names)) or not set(names)<=set(RELEASE_FILES):
        raise RuntimeError("[BRUJULA MAINTENANCE] Inventario fuera del alcance autorizado.")
    return tuple(n for n in RELEASE_FILES if n in names)


def _hash_map(value):
    if not isinstance(value,dict) or any(not isinstance(v,str) or len(v)!=64 or any(c not in "0123456789abcdef" for c in v) for v in value.values()):
        raise RuntimeError("[BRUJULA MAINTENANCE] Huellas de inventario inválidas.")
    _inventory(value)
    return value


def _new_dir(path):
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise RuntimeError("[BRUJULA MAINTENANCE] Directorio candidato/respaldo no vacío.")
    path.mkdir(parents=True,exist_ok=True)


def _read_manifest(root, name):
    fp=_plain(root/name)
    if not fp.is_file():raise FileNotFoundError(name)
    value=json.loads(fp.read_text(encoding="utf-8"))
    if not isinstance(value,dict):raise RuntimeError("Manifiesto inválido")
    return value


def _destination_is(dst, allowed):
    _plain(dst)
    current=_sha256_file(dst) if dst.is_file() else None if not dst.exists() else "NOT_FILE"
    if current not in allowed:raise RuntimeError("[BRUJULA MAINTENANCE] Destino cambió fuera de las huellas autorizadas.")


def _atomic_copy(src, dst, expected, *, allowed_destination=None):
    _plain(src);_plain(dst)
    if not src.is_file() or _sha256_file(src)!=expected:
        raise RuntimeError("[BRUJULA MAINTENANCE] Fuente SHA-256 no coincide.")
    fd,temp=tempfile.mkstemp(prefix=".brujula-release-",dir=dst.parent);os.close(fd);tmp=Path(temp)
    try:
        shutil.copy2(src,tmp)
        if _sha256_file(tmp)!=expected:raise RuntimeError("Copia SHA-256 no coincide")
        _plain(dst)
        if allowed_destination is not None:_destination_is(dst,allowed_destination)
        os.replace(tmp,dst)
    finally:
        if tmp.exists():tmp.unlink()


def stage_candidate(repo_root: Path, candidate_dir: Path, files: Optional[List[str]]=None,
                    *, include_codex_transport: bool=False) -> Dict[str,Any]:
    """Owner stages six required files; only the named optional module can be admitted."""
    assert_owner_context()
    repo_root,candidate_dir=_roots(repo_root,candidate_dir)
    optional=_plain(repo_root/CODEX_TRANSPORT_FILE)
    target_list=_inventory(files if files is not None else (RELEASE_FILES if include_codex_transport or optional.exists() else KERNEL_FILES))
    if files is None and optional.exists() and CODEX_TRANSPORT_FILE not in target_list:raise RuntimeError("No omitir módulo existente")
    for rel in target_list:
        if rel!=CODEX_TRANSPORT_FILE and not _plain(repo_root/rel).is_file():raise FileNotFoundError(rel)
    _new_dir(candidate_dir)
    manifest={}
    for rel in target_list:
        src=_plain(repo_root/rel)
        if not src.is_file():
            if rel==CODEX_TRANSPORT_FILE and not src.exists():continue
            raise FileNotFoundError(rel)
        digest=_sha256_file(src);_atomic_copy(src,candidate_dir/rel,digest);manifest[rel]=digest
    absent=[CODEX_TRANSPORT_FILE] if CODEX_TRANSPORT_FILE in target_list and CODEX_TRANSPORT_FILE not in manifest else []
    meta={"candidate_dir":str(candidate_dir),"source_repo":str(repo_root),"created_at":_utc_stamp(),
          "admitted_files":list(target_list),"source_files":dict(manifest),"source_absent":absent,"files":manifest,"validated":False}
    (candidate_dir/"candidate_manifest.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
    return meta


def _source_inventory(meta,target_list):
    source=_hash_map(meta.get("source_files"));absent=meta.get("source_absent")
    if absent not in ([],[CODEX_TRANSPORT_FILE]) or set(absent)&set(source) or set(source)|set(absent)!=set(target_list):
        raise RuntimeError("Manifiesto de origen incompleto o alterado; stage nuevo requerido")
    return source,absent


def _verify_source(repo_root, source, absent):
    for rel,digest in source.items():_destination_is(repo_root/rel,{digest})
    for rel in absent:_destination_is(repo_root/rel,{None})


def validate_candidate(candidate_dir: Path) -> Dict[str,Any]:
    """Owner validates exact admitted file inventory, including required new module bytes."""
    assert_owner_context()
    candidate_dir=_plain(candidate_dir).resolve()
    meta=_read_manifest(candidate_dir,"candidate_manifest.json")
    if str(candidate_dir)!=meta.get("candidate_dir"):raise RuntimeError("Identidad candidato no coincide")
    prior=_hash_map(meta.get("files"));target_list=_inventory(meta.get("admitted_files",prior));_source_inventory(meta,target_list)
    if not set(prior)<=set(target_list):raise RuntimeError("Inventario candidato alterado")
    if CODEX_TRANSPORT_FILE not in target_list and _plain(candidate_dir/CODEX_TRANSPORT_FILE).exists():raise RuntimeError("Módulo no admitido por propietario")
    errors=[];checked=0;manifest={}
    for rel in target_list:
        fp=_plain(candidate_dir/rel)
        if not fp.is_file():errors.append(f"Falta archivo candidato: {rel}");continue
        raw=fp.read_bytes();manifest[rel]=hashlib.sha256(raw).hexdigest()
        try:compile(raw,str(fp),"exec")
        except SyntaxError as exc:errors.append(f"SyntaxError en {rel}:{exc.lineno}: {exc.msg}")
        checked+=1
    # Keep the original complete core hash map when optional file is absent, so owner can complete it later.
    if set(target_list)<=set(manifest):meta["files"]=manifest
    meta.update(validated=not errors and set(manifest)==set(target_list),validated_at=_utc_stamp(),validation_errors=errors)
    _plain(candidate_dir/"candidate_manifest.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
    return {"ok":meta["validated"],"checked":checked,"errors":errors,"candidate_dir":str(candidate_dir)}


def backup_kernel(repo_root: Path, backup_dir: Path, *, promotion_files: Optional[Dict[str,str]]=None) -> Dict[str,Any]:
    """Record absence only for the specifically admitted module and only before promotion."""
    assert_owner_context();repo_root,backup_dir=_roots(repo_root,backup_dir)
    optional=_plain(repo_root/CODEX_TRANSPORT_FILE)
    target_list=_inventory(promotion_files if promotion_files is not None else (RELEASE_FILES if optional.exists() else KERNEL_FILES))
    if promotion_files is not None:_hash_map(promotion_files)
    if promotion_files is None and optional.exists() and CODEX_TRANSPORT_FILE not in target_list:raise RuntimeError("No omitir módulo existente")
    for rel in target_list:
        if rel!=CODEX_TRANSPORT_FILE and not _plain(repo_root/rel).is_file():raise FileNotFoundError(rel)
    _new_dir(backup_dir);manifest={};absent=[]
    for rel in target_list:
        src=_plain(repo_root/rel)
        if src.is_file():
            digest=_sha256_file(src);_atomic_copy(src,backup_dir/rel,digest);manifest[rel]=digest
        elif rel==CODEX_TRANSPORT_FILE and promotion_files is not None and not src.exists():absent.append(rel)
        else:raise FileNotFoundError(rel)
    meta={"backup_dir":str(backup_dir),"repo_root":str(repo_root),"created_at":_utc_stamp(),"files":manifest,
          "absent_before":absent,"promotion_files":promotion_files or {}}
    (backup_dir/"backup_manifest.json").write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding="utf-8")
    return meta


def promote_candidate(candidate_dir: Path, repo_root: Path, backup_dir: Path, owner_confirm: bool=False) -> Dict[str,Any]:
    assert_owner_context()
    if owner_confirm is not True:raise PermissionError("[BRUJULA MAINTENANCE] Falta --owner-confirm explícito del propietario.")
    repo_root,candidate_dir=_roots(repo_root,candidate_dir);repo_root,backup_dir=_roots(repo_root,backup_dir);_roots(candidate_dir,backup_dir)
    meta=_read_manifest(candidate_dir,"candidate_manifest.json")
    if meta.get("validated") is not True or meta.get("candidate_dir")!=str(candidate_dir) or meta.get("source_repo")!=str(repo_root):
        raise RuntimeError("[BRUJULA MAINTENANCE] Candidato no validado o fuente diferente.")
    files=_hash_map(meta.get("files"));target_list=_inventory(meta.get("admitted_files",files));source,absent=_source_inventory(meta,target_list)
    if set(target_list)!=set(files):raise RuntimeError("Archivo admitido sin validar")
    for rel in target_list:
        fp=_plain(candidate_dir/rel);_plain(repo_root/rel)
        if not fp.is_file() or _sha256_file(fp)!=files[rel]:raise RuntimeError("Candidato cambió después de validar")
    _verify_source(repo_root,source,absent)
    bkp=backup_kernel(repo_root,backup_dir,promotion_files=files);promoted=[]
    if bkp["files"]!=source or bkp["absent_before"]!=absent:raise RuntimeError("Origen cambió durante respaldo; promoción no iniciada")
    _verify_source(repo_root,source,absent)
    try:
        for rel in target_list:
            _atomic_copy(candidate_dir/rel,repo_root/rel,files[rel],allowed_destination={source.get(rel)});promoted.append(rel)
    except Exception as exc:
        rollback_kernel(backup_dir,repo_root)
        raise RuntimeError("[BRUJULA MAINTENANCE] Promoción fallida; rollback ejecutado.") from exc
    return {"status":"promoted","promoted_files":promoted,"backup_dir":bkp["backup_dir"]}


def rollback_kernel(backup_dir: Path, repo_root: Path) -> Dict[str,Any]:
    """Check all backup bytes first; remove only the exact new module proven absent before."""
    assert_owner_context();repo_root,backup_dir=_roots(repo_root,backup_dir)
    meta=_read_manifest(backup_dir,"backup_manifest.json")
    if meta.get("backup_dir")!=str(backup_dir) or meta.get("repo_root")!=str(repo_root):raise RuntimeError("Identidad respaldo no coincide")
    files=_hash_map(meta.get("files"));absent=meta.get("absent_before",[]);expected=meta.get("promotion_files",{})
    if absent not in ([],[CODEX_TRANSPORT_FILE]) or set(absent)&set(files):raise RuntimeError("Inventario ausencia inválido")
    if expected:
        _hash_map(expected)
        if set(expected)!=set(files)|set(absent):raise RuntimeError("Inventario promoción/respaldo no coincide")
    elif absent:raise RuntimeError("Ausencia sin huella de promoción")
    for rel,digest in files.items():
        src=_plain(backup_dir/rel);_plain(repo_root/rel)
        if not src.is_file() or _sha256_file(src)!=digest:raise RuntimeError("Respaldo SHA-256 no coincide")
        # Legacy backup without promoted hashes may only restore identical bytes; never clobber unknown WIP.
        _destination_is(repo_root/rel,{digest,expected.get(rel,digest)})
    for rel in absent:
        dst=_plain(repo_root/rel)
        if dst.exists() and (not dst.is_file() or _sha256_file(dst)!=expected[rel]):raise RuntimeError("Módulo nuevo cambió; rollback no elimina contenido ajeno")
    restored=[];removed=[]
    for rel,digest in files.items():_atomic_copy(backup_dir/rel,repo_root/rel,digest,allowed_destination={digest,expected.get(rel,digest)});restored.append(rel)
    for rel in absent:
        dst=_plain(repo_root/rel)
        if dst.exists():
            if not dst.is_file() or _sha256_file(dst)!=expected[rel]:raise RuntimeError("Módulo nuevo cambió; no eliminar")
            dst.unlink();removed.append(rel)
    return {"status":"rolled_back","restored_files":restored,"removed_new_files":removed,"backup_dir":str(backup_dir)}


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description="BRÚJULA v4.0 — Mantenimiento Owner-Only del Kernel.")
    sub = p.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("stage", help="Crea una versión candidata aislada del kernel.")
    p_st.add_argument("--candidate-dir", required=True)
    p_st.add_argument("--repo-root", default=str(HERE))
    p_st.add_argument("--include-codex-transport",action="store_true",help="Admite únicamente codex_isolated_transport.py en el candidato.")

    p_va = sub.add_parser("validate", help="Valida sintaxis y hashes del candidato aislado.")
    p_va.add_argument("--candidate-dir", required=True)

    p_pr = sub.add_parser("promote", help="Promueve candidato validado con respaldo previo y --owner-confirm.")
    p_pr.add_argument("--candidate-dir", required=True)
    p_pr.add_argument("--repo-root", default=str(HERE))
    p_pr.add_argument("--backup-dir", required=True)
    p_pr.add_argument("--owner-confirm", action="store_true")

    p_rb = sub.add_parser("rollback", help="Revierte el kernel desde un respaldo SHA-256.")
    p_rb.add_argument("--backup-dir", required=True)
    p_rb.add_argument("--repo-root", default=str(HERE))

    args = p.parse_args(argv)
    if args.cmd == "stage":
        print(json.dumps(stage_candidate(Path(args.repo_root), Path(args.candidate_dir),include_codex_transport=args.include_codex_transport), indent=2, ensure_ascii=False))
    elif args.cmd == "validate":
        res = validate_candidate(Path(args.candidate_dir))
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res["ok"] else 1
    elif args.cmd == "promote":
        print(json.dumps(promote_candidate(Path(args.candidate_dir), Path(args.repo_root), Path(args.backup_dir), args.owner_confirm), indent=2, ensure_ascii=False))
    elif args.cmd == "rollback":
        print(json.dumps(rollback_kernel(Path(args.backup_dir), Path(args.repo_root)), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
