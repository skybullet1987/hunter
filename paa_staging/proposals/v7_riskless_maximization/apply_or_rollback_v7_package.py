#!/usr/bin/env python3
"""
Dry-run verifier, applier, and rollback tool for the Dominus v7 Cross-Venue
Protected-File Proposal Package (`paa_staging/proposals/v7_riskless_maximization`).

Autonomous workers MUST only invoke `--verify-dry-run` (operates exclusively inside
an ephemeral `tempfile.TemporaryDirectory()`). Direct `--apply` / `--rollback`
is reserved strictly for explicit human-owner invocation after reviewing
`APPLY_AND_ROLLBACK.md` and `CROSS_VENUE_V7_ROI_AND_CAPABILITY_REPORT.md`.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any, Dict, List


PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parent.parent.parent
PATCHES_DIR = PACKAGE_DIR / "patches"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_patches() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for p in sorted(PATCHES_DIR.glob("*.patch.json")):
        out.append(json.loads(p.read_text(encoding="utf-8")))
    return out


def _apply_hunks(content: str, hunks: List[Dict[str, Any]], *, reverse: bool = False) -> str:
    updated = content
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
    """Copies target protected files to an isolated temp sandbox, applies & rolls back all hunks."""
    patches = _load_patches()
    if not patches:
        raise RuntimeError(f"No patch manifests found in {PATCHES_DIR}")

    results: List[Dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="v7_xv_dryrun_") as tmp:
        tmp_root = Path(tmp)
        for patch in patches:
            rel = patch["target_file"]
            src_path = repo_root / rel
            if not src_path.exists():
                raise FileNotFoundError(f"Missing target file: {src_path}")
            orig_bytes = src_path.read_bytes()
            orig_text = orig_bytes.decode("utf-8")
            orig_sha = _sha256_bytes(orig_bytes)

            sandbox_file = tmp_root / Path(rel).name
            sandbox_file.write_bytes(orig_bytes)

            applied_text = _apply_hunks(orig_text, patch["hunks"], reverse=False)
            ast.parse(applied_text, filename=rel)
            sandbox_file.write_text(applied_text, encoding="utf-8", newline="\n")
            applied_sha = _sha256_bytes(sandbox_file.read_bytes())

            rolled_text = _apply_hunks(applied_text, patch["hunks"], reverse=True)
            ast.parse(rolled_text, filename=rel)
            rolled_sha = _sha256_bytes(rolled_text.encode("utf-8"))
            if rolled_sha != orig_sha:
                raise RuntimeError(f"Rollback checksum mismatch for {rel}: {rolled_sha} != {orig_sha}")

            results.append(
                {
                    "proposal_id": patch["proposal_id"],
                    "target_file": rel,
                    "hunks": len(patch["hunks"]),
                    "original_sha256": orig_sha,
                    "applied_sha256": applied_sha,
                    "rollback_sha256_matches": True,
                    "ast_valid_after_apply": True,
                }
            )
    return {
        "dry_run_passed": True,
        "protected_files_untouched_in_repo": True,
        "patches_verified": results,
    }


def apply_or_rollback(*, repo_root: Path = REPO_ROOT, rollback: bool = False) -> Dict[str, Any]:
    patches = _load_patches()
    changed: List[str] = []
    for patch in patches:
        rel = patch["target_file"]
        target = repo_root / rel
        cur_text = target.read_text(encoding="utf-8")
        new_text = _apply_hunks(cur_text, patch["hunks"], reverse=rollback)
        ast.parse(new_text, filename=rel)
        target.write_text(new_text, encoding="utf-8", newline="\n")
        changed.append(rel)
    return {"action": "rollback" if rollback else "apply", "files": changed}


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dominus v7 protected cross-venue package verifier")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--verify-dry-run", action="store_true", help="Verify clean apply + rollback in temp sandbox only")
    group.add_argument("--apply", action="store_true", help="Owner-only: apply staged hunks to protected files")
    group.add_argument("--rollback", action="store_true", help="Owner-only: revert staged hunks from protected files")
    args = parser.parse_args(argv)

    if args.verify_dry_run:
        res = verify_dry_run()
        print(json.dumps(res, indent=2))
        return 0
    if args.apply:
        print(json.dumps(apply_or_rollback(rollback=False), indent=2))
        return 0
    if args.rollback:
        print(json.dumps(apply_or_rollback(rollback=True), indent=2))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
