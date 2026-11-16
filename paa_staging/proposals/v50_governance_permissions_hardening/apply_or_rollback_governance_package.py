#!/usr/bin/env python3
"""
Dry-run verifier, applier, and rollback tool for the Dominus v5.0 Governance &
Permissions Hardening Proposal (`paa_staging/proposals/v50_governance_permissions_hardening`).

Why staged (`D-002` / `D-003`):
  `src/paa_os/permissions.py` and `config/paa_autonomy_config.json` are `protected_files`.
  Autonomous workers MAY ONLY run `--verify-dry-run` (ephemeral temp-dir simulation);
  `--apply` / `--rollback` are hard-blocked (`SystemExit(77)`) unless invoked directly
  by the human owner in an un-isolated shell.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import py_compile
import shutil
import tempfile
from pathlib import Path
from typing import Any, Dict, List

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[2]
PATCHES_DIR = PACKAGE_DIR / "patches"
BACKUP_DIR_NAME = "v50_governance_permissions_hardening"


def _sha256_lf(text: str) -> str:
    return hashlib.sha256(text.replace("\r\n", "\n").encode("utf-8")).hexdigest()


def _assert_human_owner_session() -> None:
    if os.environ.get("PAA_SIGNING_DISABLED") == "1" or bool(os.environ.get("PAA_WORKER_ROLE")):
        raise SystemExit(77)


def _load_patches() -> List[Dict[str, Any]]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(PATCHES_DIR.glob("*.patch.json"))]


def _apply_hunks(content: str, hunks: List[Dict[str, Any]], *, reverse: bool = False) -> str:
    updated = content.replace("\r\n", "\n")
    seq = list(reversed(hunks)) if reverse else list(hunks)
    for h in seq:
        src = h["replacement"] if reverse else h["target"]
        dst = h["target"] if reverse else h["replacement"]
        cnt = updated.count(src)
        if cnt != 1:
            raise RuntimeError(
                f"Hunk {h.get('hunk_id')} expected exactly 1 match (reverse={reverse}), found {cnt}"
            )
        updated = updated.replace(src, dst, 1)
    return updated


def verify_dry_run(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    """Copies target protected files to an ephemeral temp dir, applies & rolls back all hunks."""
    patches = _load_patches()
    if not patches:
        raise RuntimeError(f"No patch manifests found in {PATCHES_DIR}")

    results: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="v50_gov_perm_dryrun_") as tmp:
        tmp_root = Path(tmp)
        for patch in patches:
            rel = patch["target_file"]
            src_path = repo_root / rel
            if not src_path.exists():
                raise FileNotFoundError(f"Missing target file: {src_path}")
            orig_bytes = src_path.read_bytes()
            orig_text = orig_bytes.decode("utf-8").replace("\r\n", "\n")
            orig_sha = _sha256_lf(orig_text)

            applied_text = _apply_hunks(orig_text, patch["hunks"], reverse=False)
            if rel.endswith(".py"):
                ast.parse(applied_text, filename=rel)
            elif rel.endswith(".json"):
                json.loads(applied_text)
            sandbox_file = tmp_root / Path(rel).name
            sandbox_file.write_text(applied_text, encoding="utf-8", newline="\n")
            applied_sha = _sha256_lf(applied_text)

            rolled_text = _apply_hunks(applied_text, patch["hunks"], reverse=True)
            if rel.endswith(".py"):
                ast.parse(rolled_text, filename=rel)
            elif rel.endswith(".json"):
                json.loads(rolled_text)
            rolled_sha = _sha256_lf(rolled_text)
            if rolled_sha != orig_sha:
                raise RuntimeError(f"Rollback checksum mismatch for {rel}: {rolled_sha} != {orig_sha}")

            results.append(
                {
                    "proposal_id": patch["proposal_id"],
                    "target_file": rel,
                    "hunks": len(patch["hunks"]),
                    "original_lf_sha256": orig_sha,
                    "applied_lf_sha256": applied_sha,
                    "rollback_lf_sha256_matches": True,
                    "syntax_valid_after_apply": True,
                }
            )
    return {
        "dry_run_passed": True,
        "package": BACKUP_DIR_NAME,
        "results": results,
    }


def apply_package(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    _assert_human_owner_session()
    patches = _load_patches()
    backup_root = repo_root / "data" / "polymarket" / "paa" / "live_backups" / BACKUP_DIR_NAME
    backup_root.mkdir(parents=True, exist_ok=True)
    rendered: Dict[str, str] = {}
    for patch in patches:
        rel = patch["target_file"]
        src_path = repo_root / rel
        orig_text = src_path.read_bytes().decode("utf-8").replace("\r\n", "\n")
        new_text = _apply_hunks(orig_text, patch["hunks"], reverse=False)
        if rel.endswith(".py"):
            ast.parse(new_text, filename=rel)
        elif rel.endswith(".json"):
            json.loads(new_text)
        rendered[rel] = new_text

    applied: List[str] = []
    try:
        for rel, new_text in rendered.items():
            dst = repo_root / rel
            bkp = backup_root / rel
            bkp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst, bkp)
            tmp = dst.with_suffix(dst.suffix + ".owner_tmp")
            tmp.write_bytes(new_text.encode("utf-8"))
            if rel.endswith(".py"):
                py_compile.compile(str(tmp), doraise=True)
            os.replace(tmp, dst)
            applied.append(rel)
    except Exception:
        rollback_package(repo_root=repo_root)
        raise
    return {"status": "APPLIED", "applied_files": applied, "backup_dir": str(backup_root)}


def rollback_package(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    _assert_human_owner_session()
    patches = _load_patches()
    backup_root = repo_root / "data" / "polymarket" / "paa" / "live_backups" / BACKUP_DIR_NAME
    if not backup_root.exists():
        raise FileNotFoundError(f"Backup directory not found: {backup_root}")
    restored: List[str] = []
    for patch in patches:
        rel = patch["target_file"]
        bkp = backup_root / rel
        dst = repo_root / rel
        if bkp.exists():
            tmp = dst.with_suffix(dst.suffix + ".rollback_tmp")
            shutil.copy2(bkp, tmp)
            os.replace(tmp, dst)
            restored.append(rel)
    return {"status": "ROLLED_BACK", "restored_files": restored, "backup_dir": str(backup_root)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify, apply, or roll back v50_governance_permissions_hardening")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--verify-dry-run", action="store_true", help="Verify patch hunks & syntax cleanly inside temp dir")
    grp.add_argument("--apply", action="store_true", help="Human owner only: back up and atomically apply package")
    grp.add_argument("--rollback", action="store_true", help="Human owner only: restore backups atomically")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    args = parser.parse_args()

    if args.verify_dry_run:
        print(json.dumps(verify_dry_run(repo_root=args.repo_root), indent=2))
        return 0
    if args.apply:
        print(json.dumps(apply_package(repo_root=args.repo_root), indent=2))
        return 0
    if args.rollback:
        print(json.dumps(rollback_package(repo_root=args.repo_root), indent=2))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
