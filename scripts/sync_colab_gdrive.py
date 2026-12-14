#!/usr/bin/env python3
"""
DOMINUS v11.0 — Automated 2-Way Google Drive Colab Sync Bridge (`scripts/sync_colab_gdrive.py`).

Automates pushing sanitized research packs + Glass-Box notebooks (`00`..`09`) to `/MyDrive/Dominus`
and pulling Colab execution results, Glass-Box Idea Cards, and `DSR` trial ledger rows back from
`/MyDrive/Dominus/outputs` via the authenticated `gdrive` CLI.

Subcommands:
  - `status` : Inspect `/MyDrive/Dominus`, remote Colab `DRIVE_RUN_HEARTBEAT.json` progress,
               pack parity, and direct `https://colab.research.google.com/drive/<ID>` links.
  - `push`   : Optionally rebuild `dominus_colab_pack_latest.tar.gz` (`--refresh-pack`), verify
               zero secrets, and update pack + notebooks `00`..`09` IN-PLACE in Google Drive
               (preserving permanent Colab URLs and registering Colab MIME types).
  - `pull`   : Download `dominus_colab_results_latest.tar.gz` / `MASTER_RUN_SUMMARY.*` / cards
               from `/MyDrive/Dominus/outputs`, enforce Glass-Box zero-binary-weights firewall,
               sync `.md` Idea Cards to `ops/autonomy/colab_ideas/`, and optionally append
               deduplicated trial rows to `ops/autonomy/colab_experiment_ledger.md`.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from colab.dominus_parity_kit import FORBIDDEN_BINARY_WEIGHT_SUFFIXES
from scripts.export_colab_research_pack import (
    DEFAULT_OUT_DIR,
    build_colab_research_pack,
    is_path_forbidden,
    scan_bytes_for_secrets,
    sha256_file,
)

COLAB_MIME_TYPE = "application/vnd.google.colaboratory"
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
DRIVE_ROOT_FOLDER_NAME = "Dominus"
DEFAULT_SYNC_STATE_PATH = DEFAULT_OUT_DIR / "gdrive_sync_state.json"
DEFAULT_PULLED_OUT_DIR = DEFAULT_OUT_DIR / "pulled_outputs"
DEFAULT_IDEA_CARDS_DIR = REPO_ROOT / "ops" / "autonomy" / "colab_ideas"
DEFAULT_LEDGER_PATH = REPO_ROOT / "ops" / "autonomy" / "colab_experiment_ledger.md"

RunnerFn = Callable[[Sequence[str]], subprocess.CompletedProcess]


def _default_gdrive_runner(args: Sequence[str], max_attempts: int = 8) -> subprocess.CompletedProcess:
    """
    Invokes bare `gdrive` CLI with automatic exponential/jittered retry on transient
    Google Drive API per-minute project quota windows (`RATE_LIMIT_EXCEEDED`).
    """
    cmd = ["gdrive", *list(args)]
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode == 0:
            return proc
        combined = f"{proc.stderr}\n{proc.stdout}"
        if attempt < max_attempts and any(
            tok in combined for tok in ("rateLimitExceeded", "RATE_LIMIT_EXCEEDED", "Quota exceeded", "429", "503")
        ):
            time.sleep(min(45.0, 7.0 * attempt + random.uniform(0.5, 2.5)))
            continue
        raise RuntimeError(
            f"gdrive command failed (rc={proc.returncode}): {' '.join(cmd)}\n"
            f"stderr={proc.stderr.strip()[:600]}\nstdout={proc.stdout.strip()[:400]}"
        )
    raise RuntimeError(f"gdrive exhausted retries: {' '.join(cmd)}")


def colab_url_for_file_id(file_id: str) -> str:
    return f"https://colab.research.google.com/drive/{file_id}"


def drive_folder_url(folder_id: str) -> str:
    return f"https://drive.google.com/drive/folders/{folder_id}"


def _gdrive_json(args: Sequence[str], runner: RunnerFn = _default_gdrive_runner) -> Any:
    proc = runner([*list(args), "--json"])
    raw = (proc.stdout or "").strip()
    if not raw:
        return []
    return json.loads(raw)


def discover_dominus_drive_layout(
    *,
    create_missing_folders: bool = False,
    runner: RunnerFn = _default_gdrive_runner,
) -> Dict[str, Any]:
    """
    Resolves `/MyDrive/Dominus`, `notebooks/`, `outputs/`, existing `dominus_colab_pack_latest.tar.gz`,
    and all existing notebook/output file records on Google Drive.
    """
    hits = _gdrive_json(["readonly", "search", "--name-exact", DRIVE_ROOT_FOLDER_NAME], runner=runner)
    folders = [
        h for h in (hits or [])
        if isinstance(h, Mapping) and h.get("mimeType") == FOLDER_MIME_TYPE
    ]
    if not folders:
        if not create_missing_folders:
            raise FileNotFoundError(f"Google Drive folder '{DRIVE_ROOT_FOLDER_NAME}' not found.")
        created = _gdrive_json(["mutate", "mkdir", DRIVE_ROOT_FOLDER_NAME], runner=runner)
        root_id = str(created["id"])
    else:
        # Prefer folder owned by current user
        owned = [f for f in folders if any(o.get("me") for o in (f.get("owners") or []))]
        chosen = owned[0] if owned else folders[0]
        root_id = str(chosen["id"])

    root_items = _gdrive_json(["readonly", "ls", root_id, "--max", "100"], runner=runner) or []
    subfolders: Dict[str, str] = {}
    root_files: Dict[str, Dict[str, Any]] = {}
    for item in root_items:
        if not isinstance(item, Mapping):
            continue
        nm = str(item.get("name") or "")
        if item.get("mimeType") == FOLDER_MIME_TYPE:
            subfolders[nm] = str(item["id"])
        else:
            root_files[nm] = dict(item)

    for sub_req in ("notebooks", "outputs"):
        if sub_req not in subfolders and create_missing_folders:
            mk = _gdrive_json(["mutate", "mkdir", sub_req, "--parent", root_id], runner=runner)
            subfolders[sub_req] = str(mk["id"])

    notebooks_map: Dict[str, Dict[str, Any]] = {}
    if "notebooks" in subfolders:
        nb_items = _gdrive_json(["readonly", "ls", subfolders["notebooks"], "--max", "100"], runner=runner) or []
        for it in nb_items:
            if isinstance(it, Mapping) and it.get("name"):
                notebooks_map[str(it["name"])] = dict(it)

    outputs_map: Dict[str, Dict[str, Any]] = {}
    if "outputs" in subfolders:
        out_items = _gdrive_json(["readonly", "ls", subfolders["outputs"], "--max", "200"], runner=runner) or []
        for it in out_items:
            if isinstance(it, Mapping) and it.get("name"):
                outputs_map[str(it["name"])] = dict(it)

    return {
        "root_folder_id": root_id,
        "root_folder_url": drive_folder_url(root_id),
        "notebooks_folder_id": subfolders.get("notebooks"),
        "outputs_folder_id": subfolders.get("outputs"),
        "root_files": root_files,
        "notebooks": notebooks_map,
        "outputs": outputs_map,
    }


def _read_remote_json_file(
    file_meta: Optional[Mapping[str, Any]],
    *,
    runner: RunnerFn = _default_gdrive_runner,
) -> Optional[Dict[str, Any]]:
    if not file_meta or not file_meta.get("id"):
        return None
    with tempfile.TemporaryDirectory(prefix="dominus_gdrive_json_") as tmp:
        dst = Path(tmp) / "remote.json"
        runner(["readonly", "download", str(file_meta["id"]), "--out", str(dst)])
        if not dst.exists():
            return None
        try:
            obj = json.loads(dst.read_text(encoding="utf-8"))
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None


def inspect_colab_gdrive_status(
    *,
    pack_dir: Path = DEFAULT_OUT_DIR,
    colab_dir: Path = REPO_ROOT / "colab",
    runner: RunnerFn = _default_gdrive_runner,
) -> Dict[str, Any]:
    """Read-only status check of Drive pack parity, notebook links, and remote Colab heartbeat."""
    layout = discover_dominus_drive_layout(create_missing_folders=False, runner=runner)
    local_manifest_path = pack_dir / "manifest_latest.json"
    local_manifest = (
        json.loads(local_manifest_path.read_text(encoding="utf-8"))
        if local_manifest_path.exists()
        else {}
    )
    local_pack_sha = str(local_manifest.get("archive_sha256") or "")
    local_pack_bytes = int(local_manifest.get("archive_bytes") or 0)

    drive_pack = layout["root_files"].get("dominus_colab_pack_latest.tar.gz")
    drive_pack_bytes = int(drive_pack.get("size") or 0) if drive_pack else 0

    local_nbs = sorted(p.name for p in colab_dir.glob("*.ipynb"))
    drive_nbs = layout["notebooks"]
    missing_on_drive = [nm for nm in local_nbs if nm not in drive_nbs]
    notebook_links = {
        nm: colab_url_for_file_id(str(drive_nbs[nm]["id"]))
        for nm in sorted(drive_nbs.keys())
        if nm.endswith(".ipynb")
    }

    heartbeat = _read_remote_json_file(layout["outputs"].get("DRIVE_RUN_HEARTBEAT.json"), runner=runner)
    remote_summary = _read_remote_json_file(layout["outputs"].get("MASTER_RUN_SUMMARY.json"), runner=runner)

    return {
        "status": "OK",
        "checked_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "drive_root_folder_id": layout["root_folder_id"],
        "drive_root_url": layout["root_folder_url"],
        "master_runner_colab_url": notebook_links.get("00_master_run_all.ipynb"),
        "pack_sync": {
            "local_pack_bytes": local_pack_bytes,
            "local_pack_sha256": local_pack_sha,
            "drive_pack_id": drive_pack.get("id") if drive_pack else None,
            "drive_pack_bytes": drive_pack_bytes,
            "drive_pack_modified_utc": drive_pack.get("modifiedTime") if drive_pack else None,
            "size_matches_local": bool(drive_pack and local_pack_bytes > 0 and drive_pack_bytes == local_pack_bytes),
        },
        "notebooks_on_drive_count": len(notebook_links),
        "missing_notebooks_on_drive": missing_on_drive,
        "notebook_colab_urls": notebook_links,
        "remote_heartbeat": heartbeat,
        "remote_master_summary": {
            "completed_utc": remote_summary.get("completed_utc") if remote_summary else None,
            "preset": remote_summary.get("preset") if remote_summary else None,
            "pack_sha256": remote_summary.get("pack_sha256") if remote_summary else None,
            "matches_local_pack_sha256": bool(
                remote_summary and local_pack_sha and remote_summary.get("pack_sha256") == local_pack_sha
            ),
            "results_tarball_present": "dominus_colab_results_latest.tar.gz" in layout["outputs"],
        },
    }


def push_colab_to_gdrive(
    *,
    pack_dir: Path = DEFAULT_OUT_DIR,
    colab_dir: Path = REPO_ROOT / "colab",
    refresh_pack: bool = False,
    notebooks_only: bool = False,
    sync_state_path: Path = DEFAULT_SYNC_STATE_PATH,
    runner: RunnerFn = _default_gdrive_runner,
) -> Dict[str, Any]:
    """
    Pushes `dominus_colab_pack_latest.tar.gz` and all `colab/*.ipynb` notebooks (`00`..`09`)
    to `/MyDrive/Dominus`, updating existing files IN-PLACE so permanent Colab links never break.
    """
    if refresh_pack and not notebooks_only:
        build_colab_research_pack(out_dir=pack_dir, repo_root=REPO_ROOT)

    layout = discover_dominus_drive_layout(create_missing_folders=True, runner=runner)
    root_id = str(layout["root_folder_id"])
    nb_folder_id = str(layout["notebooks_folder_id"])

    pack_action = "SKIPPED"
    pack_file_id: Optional[str] = None
    pack_sha = ""
    latest_pack = pack_dir / "dominus_colab_pack_latest.tar.gz"

    if not notebooks_only:
        if not latest_pack.exists():
            raise FileNotFoundError(f"Missing local research pack: {latest_pack}")
        # Fail-closed zero-secret guard on pack manifest + sample header
        manifest_latest_p = pack_dir / "manifest_latest.json"
        if manifest_latest_p.exists():
            mf = json.loads(manifest_latest_p.read_text(encoding="utf-8"))
            if not mf.get("sanitization_verified") or not mf.get("zero_secrets_guarantee"):
                raise RuntimeError("Refusing Drive upload: local pack manifest missing sanitization_verified=True")
        pack_sha = sha256_file(latest_pack)
        existing_pack = layout["root_files"].get("dominus_colab_pack_latest.tar.gz")
        if existing_pack and existing_pack.get("id"):
            pack_file_id = str(existing_pack["id"])
            runner(["mutate", "update", pack_file_id, str(latest_pack)])
            pack_action = "UPDATED_IN_PLACE"
        else:
            up = _gdrive_json(["mutate", "upload", str(latest_pack), "--parent", root_id], runner=runner)
            pack_file_id = str(up["id"])
            pack_action = "UPLOADED_NEW"

    updated_nbs: List[str] = []
    uploaded_nbs: List[str] = []
    notebook_urls: Dict[str, str] = {}

    for nb_path in sorted(colab_dir.glob("*.ipynb")):
        raw = nb_path.read_bytes()
        violations = scan_bytes_for_secrets(raw, f"colab/{nb_path.name}")
        if violations:
            raise RuntimeError(f"Secret scan blocked notebook {nb_path.name}: {violations}")

        existing_nb = layout["notebooks"].get(nb_path.name)
        if existing_nb and existing_nb.get("id"):
            fid = str(existing_nb["id"])
            runner(["mutate", "update", fid, str(nb_path), "--mime-type", COLAB_MIME_TYPE])
            updated_nbs.append(nb_path.name)
        else:
            up_nb = _gdrive_json(
                [
                    "mutate",
                    "upload",
                    str(nb_path),
                    "--parent",
                    nb_folder_id,
                    "--mime-type",
                    COLAB_MIME_TYPE,
                ],
                runner=runner,
            )
            fid = str(up_nb["id"])
            uploaded_nbs.append(nb_path.name)
        notebook_urls[nb_path.name] = colab_url_for_file_id(fid)

    state_payload = {
        "last_push_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "drive_root_folder_id": root_id,
        "drive_notebooks_folder_id": nb_folder_id,
        "drive_outputs_folder_id": layout["outputs_folder_id"],
        "pack_file_id": pack_file_id,
        "pack_action": pack_action,
        "pack_sha256": pack_sha,
        "updated_notebooks": updated_nbs,
        "uploaded_notebooks": uploaded_nbs,
        "master_runner_colab_url": notebook_urls.get("00_master_run_all.ipynb"),
        "notebook_colab_urls": notebook_urls,
    }
    sync_state_path.parent.mkdir(parents=True, exist_ok=True)
    sync_state_path.write_text(
        json.dumps(state_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return state_payload


def append_deduplicated_ledger_rows(
    new_rows: Sequence[str],
    *,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
) -> List[str]:
    """Appends only genuinely unseen Markdown table rows to `colab_experiment_ledger.md` (pure LF)."""
    existing_text = ledger_path.read_text(encoding="utf-8") if ledger_path.exists() else ""
    existing_lines = {ln.strip() for ln in existing_text.splitlines() if ln.strip().startswith("|")}
    appended: List[str] = []
    for r in new_rows:
        clean = str(r).strip()
        if not clean.startswith("|") or "Idea / Sweep ID" in clean or ":---" in clean:
            continue
        if clean not in existing_lines:
            existing_lines.add(clean)
            appended.append(clean)
    if appended:
        base = existing_text.replace("\r\n", "\n").rstrip("\n") + "\n"
        ledger_path.write_text(base + "\n".join(appended) + "\n", encoding="utf-8", newline="\n")
    return appended


def pull_colab_outputs_from_gdrive(
    *,
    pulled_dir: Path = DEFAULT_PULLED_OUT_DIR,
    idea_cards_dir: Path = DEFAULT_IDEA_CARDS_DIR,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    sync_cards: bool = True,
    append_ledger: bool = False,
    runner: RunnerFn = _default_gdrive_runner,
) -> Dict[str, Any]:
    """
    Pulls Colab artifacts from `/MyDrive/Dominus/outputs`, enforces Glass-Box zero-weights
    & path-traversal safety, syncs `.md` Idea Cards into `ops/autonomy/colab_ideas/`, and
    optionally appends deduplicated `DSR` rows to `ops/autonomy/colab_experiment_ledger.md`.
    """
    layout = discover_dominus_drive_layout(create_missing_folders=False, runner=runner)
    outputs = layout["outputs"]
    pulled_dir = Path(pulled_dir)
    pulled_dir.mkdir(parents=True, exist_ok=True)

    downloaded_files: List[str] = []
    extracted_from_tar: List[str] = []
    blocked_files: List[str] = []

    # 1. Prefer compact 1-click return bundle `dominus_colab_results_latest.tar.gz` when available
    tar_meta = outputs.get("dominus_colab_results_latest.tar.gz")
    if tar_meta and tar_meta.get("id"):
        local_tar = pulled_dir / "dominus_colab_results_latest.tar.gz"
        runner(["readonly", "download", str(tar_meta["id"]), "--out", str(local_tar)])
        downloaded_files.append(local_tar.name)
        with tarfile.open(local_tar, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                mp = Path(member.name)
                if mp.is_absolute() or ".." in mp.parts or len(mp.parts) != 1:
                    blocked_files.append(f"UNSAFE_PATH:{member.name}")
                    continue
                if mp.suffix.lower() in FORBIDDEN_BINARY_WEIGHT_SUFFIXES or is_path_forbidden(member.name):
                    blocked_files.append(f"FORBIDDEN_ARTIFACT:{member.name}")
                    continue
                raw_f = tf.extractfile(member)
                if raw_f is None:
                    continue
                payload = raw_f.read().replace(b"\r\n", b"\n")
                (pulled_dir / mp.name).write_bytes(payload)
                extracted_from_tar.append(mp.name)

    # 2. Always pull latest control metadata (`DRIVE_RUN_HEARTBEAT.json`, `MASTER_RUN_SUMMARY.*`, ledger rows)
    #    plus standalone `.md`/`.json` files if no tarball was present yet
    always_pull_names = {
        "DRIVE_RUN_HEARTBEAT.json",
        "MASTER_RUN_SUMMARY.json",
        "MASTER_RUN_SUMMARY.md",
        "colab_experiment_ledger_append.md",
        "ledger_append_rows.md",
    }
    for fname, meta in sorted(outputs.items()):
        if not meta.get("id"):
            continue
        ext = Path(fname).suffix.lower()
        if ext in FORBIDDEN_BINARY_WEIGHT_SUFFIXES:
            blocked_files.append(f"FORBIDDEN_REMOTE_WEIGHT:{fname}")
            continue
        if fname.startswith("executed_") or fname.endswith(".tar.gz"):
            continue
        should_dl = (fname in always_pull_names) or (not extracted_from_tar and ext in (".md", ".json"))
        if should_dl:
            dst = pulled_dir / fname
            runner(["readonly", "download", str(meta["id"]), "--out", str(dst)])
            if dst.exists():
                dst.write_bytes(dst.read_bytes().replace(b"\r\n", b"\n"))
                if fname not in downloaded_files:
                    downloaded_files.append(fname)

    # 3. Sync Glass-Box Idea / Blueprint `.md` cards into `ops/autonomy/colab_ideas/`
    synced_cards: List[str] = []
    skip_md = {"MASTER_RUN_SUMMARY.md", "colab_experiment_ledger_append.md", "ledger_append_rows.md", "README.md"}
    if sync_cards:
        idea_cards_dir = Path(idea_cards_dir)
        idea_cards_dir.mkdir(parents=True, exist_ok=True)
        for p in sorted(pulled_dir.glob("*.md")):
            if p.name in skip_md:
                continue
            data = p.read_bytes().replace(b"\r\n", b"\n")
            if scan_bytes_for_secrets(data, p.name):
                blocked_files.append(f"SECRET_SCAN_BLOCKED:{p.name}")
                continue
            target = idea_cards_dir / p.name
            old_sha = hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else ""
            new_sha = hashlib.sha256(data).hexdigest()
            if old_sha != new_sha:
                target.write_bytes(data)
                synced_cards.append(p.name)

    # 4. Optionally append deduplicated trial rows into `ops/autonomy/colab_experiment_ledger.md`
    discovered_rows: List[str] = []
    for cand_ledger in ("colab_experiment_ledger_append.md", "ledger_append_rows.md"):
        lp = pulled_dir / cand_ledger
        if lp.exists():
            for ln in lp.read_text(encoding="utf-8").splitlines():
                if ln.strip().startswith("|"):
                    discovered_rows.append(ln.strip())
            if discovered_rows:
                break

    appended_rows: List[str] = []
    if append_ledger and discovered_rows:
        appended_rows = append_deduplicated_ledger_rows(discovered_rows, ledger_path=ledger_path)

    hb_path = pulled_dir / "DRIVE_RUN_HEARTBEAT.json"
    heartbeat = json.loads(hb_path.read_text(encoding="utf-8")) if hb_path.exists() else None

    return {
        "status": "OK",
        "pulled_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "pulled_dir": str(pulled_dir),
        "downloaded_files": downloaded_files,
        "extracted_from_tar": extracted_from_tar,
        "synced_idea_cards": synced_cards,
        "discovered_ledger_rows_count": len(discovered_rows),
        "appended_ledger_rows_count": len(appended_rows),
        "blocked_files": blocked_files,
        "remote_heartbeat": heartbeat,
    }


def preflight_verify_local_push(
    *,
    pack_dir: Path = DEFAULT_OUT_DIR,
    colab_dir: Path = REPO_ROOT / "colab",
    notebooks_only: bool = False,
) -> Dict[str, Any]:
    """Fail-closed local zero-secret & sanitization pre-flight check before `gdrive mutate`."""
    if not notebooks_only:
        latest_pack = pack_dir / "dominus_colab_pack_latest.tar.gz"
        if not latest_pack.exists():
            raise FileNotFoundError(f"Missing local research pack: {latest_pack}")
        mf_path = pack_dir / "manifest_latest.json"
        if not mf_path.exists():
            raise FileNotFoundError(f"Missing pack manifest: {mf_path}")
        mf = json.loads(mf_path.read_text(encoding="utf-8"))
        if not mf.get("sanitization_verified") or not mf.get("zero_secrets_guarantee"):
            raise RuntimeError("Pack manifest failed sanitization_verified / zero_secrets_guarantee check.")

    checked_nbs: List[str] = []
    for nb_path in sorted(colab_dir.glob("*.ipynb")):
        raw = nb_path.read_bytes()
        violations = scan_bytes_for_secrets(raw, f"colab/{nb_path.name}")
        if violations:
            raise RuntimeError(f"Secret scan blocked notebook {nb_path.name}: {violations}")
        checked_nbs.append(nb_path.name)

    return {
        "status": "PREFLIGHT_OK",
        "notebooks_verified": checked_nbs,
        "pack_verified": not notebooks_only,
    }


def ingest_local_pulled_outputs(
    *,
    pulled_dir: Path = DEFAULT_PULLED_OUT_DIR,
    idea_cards_dir: Path = DEFAULT_IDEA_CARDS_DIR,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    sync_cards: bool = True,
    append_ledger: bool = False,
) -> Dict[str, Any]:
    """
    Offline Glass-Box ingestion of files already downloaded into `pulled_dir` by `gdrive readonly download`:
      - Unpacks `dominus_colab_results_latest.tar.gz` while blocking binary weights & unsafe paths
      - Syncs `.md` Idea Cards to `ops/autonomy/colab_ideas/` (pure LF)
      - Optionally appends deduplicated `DSR` rows to `ops/autonomy/colab_experiment_ledger.md`
    """
    pulled_dir = Path(pulled_dir)
    pulled_dir.mkdir(parents=True, exist_ok=True)
    extracted_from_tar: List[str] = []
    blocked_files: List[str] = []

    local_tar = pulled_dir / "dominus_colab_results_latest.tar.gz"
    if local_tar.exists():
        with tarfile.open(local_tar, "r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                mp = Path(member.name)
                if mp.is_absolute() or ".." in mp.parts or len(mp.parts) != 1:
                    blocked_files.append(f"UNSAFE_PATH:{member.name}")
                    continue
                if mp.suffix.lower() in FORBIDDEN_BINARY_WEIGHT_SUFFIXES or is_path_forbidden(member.name):
                    blocked_files.append(f"FORBIDDEN_ARTIFACT:{member.name}")
                    continue
                raw_f = tf.extractfile(member)
                if raw_f is None:
                    continue
                payload = raw_f.read().replace(b"\r\n", b"\n")
                (pulled_dir / mp.name).write_bytes(payload)
                extracted_from_tar.append(mp.name)

    for p in sorted(pulled_dir.iterdir()):
        if p.is_file() and p.suffix.lower() in FORBIDDEN_BINARY_WEIGHT_SUFFIXES:
            blocked_files.append(f"FORBIDDEN_LOCAL_WEIGHT:{p.name}")
            p.unlink(missing_ok=True)

    synced_cards: List[str] = []
    skip_md = {"MASTER_RUN_SUMMARY.md", "colab_experiment_ledger_append.md", "ledger_append_rows.md", "README.md"}
    if sync_cards:
        idea_cards_dir = Path(idea_cards_dir)
        idea_cards_dir.mkdir(parents=True, exist_ok=True)
        for p in sorted(pulled_dir.glob("*.md")):
            if p.name in skip_md:
                continue
            data = p.read_bytes().replace(b"\r\n", b"\n")
            if scan_bytes_for_secrets(data, p.name):
                blocked_files.append(f"SECRET_SCAN_BLOCKED:{p.name}")
                continue
            target = idea_cards_dir / p.name
            old_sha = hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else ""
            if old_sha != hashlib.sha256(data).hexdigest():
                target.write_bytes(data)
                synced_cards.append(p.name)

    discovered_rows: List[str] = []
    for cand_ledger in ("colab_experiment_ledger_append.md", "ledger_append_rows.md"):
        lp = pulled_dir / cand_ledger
        if lp.exists():
            for ln in lp.read_text(encoding="utf-8").splitlines():
                if ln.strip().startswith("|"):
                    discovered_rows.append(ln.strip())
            if discovered_rows:
                break

    appended_rows: List[str] = []
    if append_ledger and discovered_rows:
        appended_rows = append_deduplicated_ledger_rows(discovered_rows, ledger_path=ledger_path)

    hb_path = pulled_dir / "DRIVE_RUN_HEARTBEAT.json"
    heartbeat = json.loads(hb_path.read_text(encoding="utf-8")) if hb_path.exists() else None
    sum_path = pulled_dir / "MASTER_RUN_SUMMARY.json"
    master_summary = json.loads(sum_path.read_text(encoding="utf-8")) if sum_path.exists() else None

    return {
        "status": "INGEST_OK",
        "pulled_dir": str(pulled_dir),
        "extracted_from_tar": extracted_from_tar,
        "synced_idea_cards": synced_cards,
        "discovered_ledger_rows_count": len(discovered_rows),
        "appended_ledger_rows_count": len(appended_rows),
        "blocked_files": blocked_files,
        "remote_heartbeat": heartbeat,
        "master_summary_completed_utc": master_summary.get("completed_utc") if isinstance(master_summary, Mapping) else None,
    }


def render_antigravity_powershell_snippet(
    mode: str,
    *,
    refresh_pack: bool = False,
    notebooks_only: bool = False,
    append_ledger: bool = False,
) -> str:
    """
    Emits an in-process Windows PowerShell 5.1 snippet that calls bare `gdrive` at the
    top-level shell scope (compatible with Antigravity's OAuth sandbox AND Windows
    Restricted ExecutionPolicy via `| Invoke-Expression`) with built-in rate-limit retry.
    """
    py_exe = r"C:\Program Files\LibreOffice\program\python.exe"
    repo_s = str(REPO_ROOT)
    lines = [
        '$ErrorActionPreference = "Stop"',
        f'$RepoRoot = "{repo_s}"',
        f'$PyExe = "{py_exe}"',
        '$PackDir = Join-Path $RepoRoot "data\\colab_research_pack"',
        '$PulledDir = Join-Path $PackDir "pulled_outputs"',
        '$ColabDir = Join-Path $RepoRoot "colab"',
        'function Invoke-BareGDrive([string[]]$ga) {',
        '    for ($i = 1; $i -le 10; $i++) {',
        '        $prev = $ErrorActionPreference; $ErrorActionPreference = "Continue"',
        '        $out = & gdrive @ga 2>&1 | Out-String; $rc = $LASTEXITCODE',
        '        $ErrorActionPreference = $prev',
        '        if ($rc -eq 0) { return $out }',
        '        if ($out -match "rateLimitExceeded|RATE_LIMIT_EXCEEDED|Quota exceeded|429|503") { Start-Sleep -Seconds (7 * $i); continue }',
        '        throw "gdrive failed (rc=$rc): $out"',
        '    }',
        '    throw "gdrive exhausted retries"',
        '}',
        '$rootHits = (Invoke-BareGDrive @("readonly","search","--name-exact","Dominus","--json") | ConvertFrom-Json)',
        '$RootId = ($rootHits | Where-Object { $_.mimeType -eq "application/vnd.google-apps.folder" } | Select-Object -First 1).id',
        '$RootItems = (Invoke-BareGDrive @("readonly","ls",$RootId,"--max","100","--json") | ConvertFrom-Json)',
        '$NbFolder = $RootItems | Where-Object { $_.name -eq "notebooks" } | Select-Object -First 1',
        '$OutFolder = $RootItems | Where-Object { $_.name -eq "outputs" } | Select-Object -First 1',
        '$DrivePack = $RootItems | Where-Object { $_.name -eq "dominus_colab_pack_latest.tar.gz" } | Select-Object -First 1',
    ]
    m = mode.lower().strip()
    if m == "status":
        lines.extend([
            '$NbItems = if ($NbFolder) { (Invoke-BareGDrive @("readonly","ls",$NbFolder.id,"--max","100","--json") | ConvertFrom-Json) } else { @() }',
            '$OutItems = if ($OutFolder) { (Invoke-BareGDrive @("readonly","ls",$OutFolder.id,"--max","200","--json") | ConvertFrom-Json) } else { @() }',
            '$urls = [ordered]@{}; foreach ($it in ($NbItems | Sort-Object name)) { $urls[$it.name] = "https://colab.research.google.com/drive/$($it.id)" }',
            '$hbMeta = $OutItems | Where-Object { $_.name -eq "DRIVE_RUN_HEARTBEAT.json" } | Select-Object -First 1',
            '$hb = $null; if ($hbMeta) { New-Item -ItemType Directory -Force -Path $PulledDir | Out-Null; $hp = Join-Path $PulledDir "DRIVE_RUN_HEARTBEAT.json"; Invoke-BareGDrive @("readonly","download",$hbMeta.id,"--out",$hp) | Out-Null; if (Test-Path $hp) { $hb = Get-Content $hp -Raw | ConvertFrom-Json } }',
            '([ordered]@{ status="OK"; drive_root_url="https://drive.google.com/drive/folders/$RootId"; master_runner_colab_url=$urls["00_master_run_all.ipynb"]; drive_pack_bytes=(if($DrivePack){[int64]$DrivePack.size}else{0}); drive_pack_modified_utc=(if($DrivePack){$DrivePack.modifiedTime}else{$null}); notebooks_count=$urls.Count; results_tarball_present=[bool]($OutItems | Where-Object { $_.name -eq "dominus_colab_results_latest.tar.gz" }); remote_heartbeat=$hb; notebook_colab_urls=$urls } | ConvertTo-Json -Depth 6)',
        ])
    elif m == "push":
        if refresh_pack and not notebooks_only:
            lines.append('& $PyExe (Join-Path $RepoRoot "scripts\\export_colab_research_pack.py"); if ($LASTEXITCODE -ne 0) { throw "pack refresh failed" }')
        pre_flag = ' "--notebooks-only"' if notebooks_only else ""
        lines.append(f'& $PyExe (Join-Path $RepoRoot "scripts\\sync_colab_gdrive.py") "preflight-push"{pre_flag} | Out-Null; if ($LASTEXITCODE -ne 0) {{ throw "preflight failed" }}')
        if not notebooks_only:
            lines.extend([
                '$lp = Join-Path $PackDir "dominus_colab_pack_latest.tar.gz"',
                'if ($DrivePack) { Invoke-BareGDrive @("mutate","update",$DrivePack.id,$lp,"--json") | Out-Null; $pa="UPDATED_IN_PLACE" } else { $up=(Invoke-BareGDrive @("mutate","upload",$lp,"--parent",$RootId,"--json")|ConvertFrom-Json); $pa="UPLOADED_NEW" }',
            ])
        else:
            lines.append('$pa = "SKIPPED"')
        lines.extend([
            '$NbItems = (Invoke-BareGDrive @("readonly","ls",$NbFolder.id,"--max","100","--json") | ConvertFrom-Json)',
            '$byName = @{}; foreach ($it in $NbItems) { $byName[$it.name] = $it }',
            '$upd = @(); $upl = @(); $urls = [ordered]@{}',
            'foreach ($f in (Get-ChildItem -Path $ColabDir -Filter "*.ipynb" | Sort-Object Name)) {',
            '    if ($byName.ContainsKey($f.Name)) { $fid = $byName[$f.Name].id; Invoke-BareGDrive @("mutate","update",$fid,$f.FullName,"--mime-type","application/vnd.google.colaboratory","--json") | Out-Null; $upd += $f.Name }',
            '    else { $u = (Invoke-BareGDrive @("mutate","upload",$f.FullName,"--parent",$NbFolder.id,"--mime-type","application/vnd.google.colaboratory","--json") | ConvertFrom-Json); $fid = $u.id; $upl += $f.Name }',
            '    $urls[$f.Name] = "https://colab.research.google.com/drive/$fid"',
            '}',
            '([ordered]@{ status="PUSH_OK"; pack_action=$pa; master_runner_colab_url=$urls["00_master_run_all.ipynb"]; updated_notebooks=$upd; uploaded_notebooks=$upl; notebook_colab_urls=$urls } | ConvertTo-Json -Depth 5)',
        ])
    elif m == "pull":
        app_flag = ' "--append-ledger"' if append_ledger else ""
        lines.extend([
            'New-Item -ItemType Directory -Force -Path $PulledDir | Out-Null',
            '$OutItems = (Invoke-BareGDrive @("readonly","ls",$OutFolder.id,"--max","200","--json") | ConvertFrom-Json)',
            '$targets = @("dominus_colab_results_latest.tar.gz","DRIVE_RUN_HEARTBEAT.json","MASTER_RUN_SUMMARY.json","MASTER_RUN_SUMMARY.md","colab_experiment_ledger_append.md","ledger_append_rows.md")',
            '$hasTar = [bool]($OutItems | Where-Object { $_.name -eq "dominus_colab_results_latest.tar.gz" })',
            'foreach ($it in $OutItems) { $ext = [System.IO.Path]::GetExtension($it.name).ToLowerInvariant(); if (($targets -contains $it.name) -or ((-not $hasTar) -and (-not $it.name.StartsWith("executed_")) -and ($ext -in @(".md",".json")))) { Invoke-BareGDrive @("readonly","download",$it.id,"--out",(Join-Path $PulledDir $it.name)) | Out-Null } }',
            f'& $PyExe (Join-Path $RepoRoot "scripts\\sync_colab_gdrive.py") "ingest-pulled"{app_flag}',
        ])
    else:
        raise ValueError(f"Unknown emit-ps mode: {mode}")
    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Automated 2-Way Google Drive Colab Sync Bridge for Dominus v11.0."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Inspect Drive pack parity, Colab URLs, and live run heartbeat.")

    p_push = sub.add_parser("push", help="Push/update research pack and notebooks 00..09 in Google Drive.")
    p_push.add_argument("--refresh-pack", action="store_true", help="Run export_colab_research_pack.py before pushing.")
    p_push.add_argument("--notebooks-only", action="store_true", help="Update only notebooks 00..09 (skip 66MB tarball).")

    p_pull = sub.add_parser("pull", help="Pull Colab outputs, Idea Cards, and DSR ledger rows from Google Drive.")
    p_pull.add_argument("--no-sync-cards", action="store_true", help="Do not copy .md cards into ops/autonomy/colab_ideas/.")
    p_pull.add_argument("--append-ledger", action="store_true", help="Append deduplicated DSR rows to colab_experiment_ledger.md.")

    p_pre = sub.add_parser("preflight-push", help="Fail-closed local zero-secret pre-flight check before PowerShell gdrive push.")
    p_pre.add_argument("--notebooks-only", action="store_true")

    p_ing = sub.add_parser("ingest-pulled", help="Offline Glass-Box ingestion of files downloaded by PowerShell gdrive pull.")
    p_ing.add_argument("--no-sync-cards", action="store_true")
    p_ing.add_argument("--append-ledger", action="store_true")

    p_ps = sub.add_parser("emit-ps", help="Emit top-level PowerShell gdrive snippet for `| Invoke-Expression` in Antigravity.")
    p_ps.add_argument("mode", choices=("status", "push", "pull"))
    p_ps.add_argument("--refresh-pack", action="store_true")
    p_ps.add_argument("--notebooks-only", action="store_true")
    p_ps.add_argument("--append-ledger", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "emit-ps":
        sys.stdout.write(
            render_antigravity_powershell_snippet(
                args.mode,
                refresh_pack=args.refresh_pack,
                notebooks_only=args.notebooks_only,
                append_ledger=args.append_ledger,
            )
        )
        return 0
    if args.command == "status":
        res = inspect_colab_gdrive_status()
    elif args.command == "push":
        res = push_colab_to_gdrive(
            refresh_pack=args.refresh_pack,
            notebooks_only=args.notebooks_only,
        )
    elif args.command == "pull":
        res = pull_colab_outputs_from_gdrive(
            sync_cards=not args.no_sync_cards,
            append_ledger=args.append_ledger,
        )
    elif args.command == "preflight-push":
        res = preflight_verify_local_push(notebooks_only=args.notebooks_only)
    elif args.command == "ingest-pulled":
        res = ingest_local_pulled_outputs(
            sync_cards=not args.no_sync_cards,
            append_ledger=args.append_ledger,
        )
    else:
        raise ValueError(f"Unsupported command: {args.command}")

    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
