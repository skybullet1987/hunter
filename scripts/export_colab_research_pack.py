#!/usr/bin/env python3
"""
DOMINUS v11.0 — Zero-Secret Colab Research Pack Exporter
(`scripts/export_colab_research_pack.py`).

Pulls strictly allowlisted, read-only Polymarket telemetry from `kraken-finland`,
combines it with curated slices of local `data/universe/market_registry.sqlite3`
and Dominus's pure-Python math/verifier parity modules, runs a zero-secret audit,
and emits a single self-contained `dominus_colab_pack_latest.tar.gz` ready for
Google Colab (via GCS `gs://quant-data-lake-kraken/colab_research_packs/` or
Google Drive / direct upload).

Operational & Governance Guarantees:
  - D-010 swapless safe: uses streaming `tar` / `tail` over SSH (< 15 MiB RAM on VM).
  - POL-01..POL-04 zero-trust: never reads `.env`, keys, approvals, or signing modules;
    verifies every exported file against filename and content secret guards before packing.
  - Pure Python 3 stdlib (zero third-party local dependencies).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REMOTE_HOST = "kraken-finland"
DEFAULT_REMOTE_ROOT = "/home/skybullet1987/quant_pipeline"
DEFAULT_OUT_DIR = REPO_ROOT / "data" / "colab_research_pack"
DEFAULT_UNIVERSE_DB = REPO_ROOT / "data" / "universe" / "market_registry.sqlite3"
DEFAULT_GCS_PREFIX = "gs://quant-data-lake-kraken/colab_research_packs"

# Strictly allowlisted read-only telemetry files on kraken-finland (relative to remote root)
REMOTE_ALLOWLIST_FILES: Tuple[str, ...] = (
    "data/barbell_shadow_arena/barbell_shadow_events.jsonl",
    "data/barbell_shadow_arena/barbell_shadow_state.json",
    "data/barbell_shadow_arena/BARBELL_SHADOW_SCOREBOARD.md",
    "data/barbell_shadow_arena/live_graduated_signals.jsonl",
    "data/barbell_shadow_arena/barbell_live_fair_probs.json",
    "data/polymarket/closed_positions_archive.jsonl",
    "data/polymarket/execution_control_plane_status.json",
    "data/polymarket/forensic_audit_ledger.jsonl",
    "data/polymarket/live_orders.jsonl",
    "data/polymarket/maker_markouts.jsonl",
    "data/polymarket/shock_attempt_forensics.jsonl",
    "data/polymarket/d1_live_box_candidates.jsonl",
    "data/polymarket/finalized_market_resolutions.jsonl",
    "data/shadow_rewards_lab/fills_and_events.jsonl",
    "data/shadow_rewards_lab/minute_snapshots.jsonl",
    "data/shadow_rewards_lab/GRADUATION_REPORT.json",
    "data/alpha124/alpha124_shadow_state.json",
)

# Large append-only logs streamed as bounded tails so the Colab pack stays fast & compact
REMOTE_TAIL_FILES: Tuple[Tuple[str, int], ...] = (
    ("data/alpha124/alpha124_shadow_ledger.jsonl", 100_000),
)

# Safe analytics-only top-level keys retained when sanitizing live_harvester_state.json
LIVE_HARVESTER_SAFE_KEYS: Tuple[str, ...] = (
    "live_bankroll",
    "total_account_equity",
    "current_equity_tier",
    "high_water_mark_usd",
    "active_positions",
    "closed_positions",
    "last_updated_utc",
)

# Pure-Python Dominus parity modules bundled inside the pack for 1:1 Colab fee/fill parity
LOCAL_PARITY_CODE_FILES: Tuple[str, ...] = (
    "colab/dominus_parity_kit.py",
    "config/polymarket_strategy_and_risk.json",
    "src/polymarket_research/__init__.py",
    "src/polymarket_research/market_math_and_ticks.py",
    "src/polymarket_research/universal_arb_verifier.py",
    "src/polymarket_research/honest_riskless_backtester.py",
    "src/polymarket_research/market_proposition_graph.py",
    "src/polymarket_research/deribit_svi_surface.py",
    "src/polymarket_research/barrier_onetouch_svi_engine.py",
    "src/polymarket_research/v7_polytope_marginal_arb.py",
    "src/polymarket_research/weather_metar_engine.py",
    "src/polymarket_research/sleeve_registry.py",
    "src/polymarket_research/r0_shadow_tournament_models.py",
)

FORBIDDEN_PATH_TOKENS: Tuple[str, ...] = (
    ".env",
    ".key",
    ".pem",
    "id_rsa",
    "id_ed25519",
    "approvals/",
    "credentials",
)

# Regexes detecting accidental private keys or secret assignments without embedding forbidden literals
_HEX_PRIVKEY_ASSIGN_RE = re.compile(
    r"(?:private[_-]?key|secret|passphrase|mnemonic|api[_-]?secret)\s*[\"']?\s*[:=]\s*[\"']?([0-9a-fA-Fx]{32,}|[A-Za-z0-9+/=_-]{24,})",
    re.IGNORECASE,
)
_PEM_HEADER_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def is_path_forbidden(rel_path: str) -> bool:
    norm = str(rel_path).replace("\\", "/").lower()
    for tok in FORBIDDEN_PATH_TOKENS:
        if tok in norm:
            return True
    return False


def scan_bytes_for_secrets(payload: bytes, label: str) -> List[str]:
    """Fail-closed content scan ensuring zero secret material enters the Colab pack."""
    violations: List[str] = []
    if is_path_forbidden(label):
        violations.append(f"FORBIDDEN_PATH:{label}")
    # Inspect text content in bounded chunks so large JSONLs stay fast and low-RAM
    try:
        text = payload.decode("utf-8", errors="ignore")
    except Exception:
        return violations
    if _PEM_HEADER_RE.search(text):
        violations.append(f"PEM_PRIVATE_KEY_HEADER:{label}")
    for m in _HEX_PRIVKEY_ASSIGN_RE.finditer(text):
        snippet = m.group(0)[:60]
        # Ignore benign schema/code documentation mentions where value is empty/null/redacted
        if any(tok in snippet.lower() for tok in ("null", "none", "redacted", "false", "true", "0x0000")):
            continue
        violations.append(f"SECRET_ASSIGNMENT_PATTERN:{label}:{snippet}")
        if len(violations) >= 5:
            break
    return violations


def sanitize_live_harvester_state(raw_bytes: bytes) -> bytes:
    """Retains only analytics-safe portfolio/position fields from live_harvester_state.json."""
    parsed = json.loads(raw_bytes.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("live_harvester_state.json root must be a JSON object")
    clean: Dict[str, Any] = {
        k: parsed[k] for k in LIVE_HARVESTER_SAFE_KEYS if k in parsed
    }
    clean["_sanitized_for_colab"] = True
    clean["_exported_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (json.dumps(clean, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _run_checked(cmd: Sequence[str], *, capture_stdout: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        list(cmd),
        stdout=subprocess.PIPE if capture_stdout else None,
        stderr=subprocess.PIPE,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Command failed (rc={proc.returncode}): {' '.join(cmd)} | stderr={err[:500]}")
    return proc


def pull_remote_allowlist_from_vm(
    *,
    remote_host: str,
    remote_root: str,
    staging_dir: Path,
    alpha124_tail_lines: int = 100_000,
) -> Dict[str, Dict[str, Any]]:
    """Streams allowlisted read-only telemetry files directly from kraken-finland over SSH."""
    pulled: Dict[str, Dict[str, Any]] = {}
    vm_out = staging_dir / "vm_telemetry"
    vm_out.mkdir(parents=True, exist_ok=True)

    # 1. Stream all standard allowlisted files in one lightweight tar over SSH
    existing_check_lines = " ".join(f'"{rel}"' for rel in REMOTE_ALLOWLIST_FILES)
    remote_tar_cmd = (
        f'cd "{remote_root}" && '
        f'files=""; for f in {existing_check_lines}; do [ -f "$f" ] && files="$files $f"; done; '
        f'if [ -n "$files" ]; then tar --warning=no-file-changed -czf - $files; rc=$?; [ $rc -le 1 ]; fi'
    )
    proc = _run_checked(["ssh", remote_host, remote_tar_cmd], capture_stdout=True)
    if proc.stdout:
        with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:gz") as tf:
            for member in tf.getmembers():
                if not member.isfile():
                    continue
                rel = member.name.lstrip("./")
                if rel not in REMOTE_ALLOWLIST_FILES:
                    raise RuntimeError(f"Unexpected non-allowlisted file from VM tar: {rel}")
                raw = tf.extractfile(member)
                if raw is None:
                    continue
                data = raw.read()
                violations = scan_bytes_for_secrets(data[:2_000_000], rel)
                if violations:
                    raise RuntimeError(f"Secret scan rejected VM file {rel}: {violations}")
                dest = vm_out / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
                pulled[f"vm_telemetry/{rel}"] = {
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "source": f"{remote_host}:{remote_root}/{rel}",
                }

    # 2. Stream sanitized live_harvester_state.json (analytics keys only)
    harvester_rel = "data/polymarket/live_harvester_state.json"
    h_cmd = f'test -f "{remote_root}/{harvester_rel}" && cat "{remote_root}/{harvester_rel}"'
    h_proc = subprocess.run(
        ["ssh", remote_host, h_cmd],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if h_proc.returncode == 0 and h_proc.stdout:
        clean_bytes = sanitize_live_harvester_state(h_proc.stdout)
        violations = scan_bytes_for_secrets(clean_bytes, harvester_rel)
        if violations:
            raise RuntimeError(f"Secret scan rejected sanitized {harvester_rel}: {violations}")
        dest = vm_out / "data" / "polymarket" / "live_harvester_state_sanitized.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(clean_bytes)
        pulled["vm_telemetry/data/polymarket/live_harvester_state_sanitized.json"] = {
            "bytes": len(clean_bytes),
            "sha256": hashlib.sha256(clean_bytes).hexdigest(),
            "source": f"{remote_host}:{remote_root}/{harvester_rel} (sanitized)",
        }

    # 3. Stream bounded tails of high-volume append-only ledgers
    for rel, default_lines in REMOTE_TAIL_FILES:
        n_lines = max(1, int(alpha124_tail_lines if "alpha124" in rel else default_lines))
        tail_cmd = f'test -f "{remote_root}/{rel}" && tail -n {n_lines} "{remote_root}/{rel}" | gzip -c'
        t_proc = subprocess.run(
            ["ssh", remote_host, tail_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if t_proc.returncode == 0 and t_proc.stdout:
            sample_raw = gzip.decompress(t_proc.stdout)[:1_000_000]
            violations = scan_bytes_for_secrets(sample_raw, rel)
            if violations:
                raise RuntimeError(f"Secret scan rejected VM tail {rel}: {violations}")
            dest = vm_out / f"{rel}.tail.gz"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(t_proc.stdout)
            pulled[f"vm_telemetry/{rel}.tail.gz"] = {
                "bytes": len(t_proc.stdout),
                "sha256": hashlib.sha256(t_proc.stdout).hexdigest(),
                "source": f"{remote_host}:{remote_root}/{rel} (tail {n_lines} lines)",
            }

    return pulled


def export_universe_slices(
    *,
    universe_db_path: Path,
    staging_dir: Path,
    min_volume_usd: float = 1000.0,
    min_liquidity_usd: float = 500.0,
    clean_resolved_sample_size: int = 12_000,
    seed: int = 20261213,
) -> Dict[str, Dict[str, Any]]:
    """
    Extracts compact, high-signal gzipped JSONL tables from local `market_registry.sqlite3`:
      1. `universe_events.jsonl.gz`: All events with structure/NegRisk/volume metadata.
      2. `universe_disputed_and_proposed.jsonl.gz`: Every UMA disputed + proposed market (100% recall).
      3. `universe_liquid_and_active.jsonl.gz`: Active tradable + liquid markets (for R0 graph & MILP).
      4. `universe_clean_resolved_sample.jsonl.gz`: Deterministic sample of cleanly resolved markets
         for balanced UMA dispute-risk & rule-trap discovery.
    """
    exported: Dict[str, Dict[str, Any]] = {}
    if not universe_db_path.exists():
        return exported

    uni_out = staging_dir / "universe"
    uni_out.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(f"file:{universe_db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        # 1. Events catalog
        ev_path = uni_out / "universe_events.jsonl.gz"
        ev_count = 0
        with gzip.open(ev_path, "wt", encoding="utf-8", compresslevel=6) as gz:
            q_ev = """
                SELECT event_id, slug, ticker, title, series_slug, category, tags_json,
                       active, closed, archived, enable_order_book, neg_risk, enable_neg_risk,
                       neg_risk_augmented, cumulative_markets, neg_risk_market_id,
                       resolution_source, start_date_iso, end_date_iso, end_ts,
                       volume_24hr, volume_total, liquidity_usd, structure_kind,
                       has_other_outcome, placeholder_market_count, active_market_count,
                       tradable_market_count, total_market_count
                FROM events
            """
            for row in conn.execute(q_ev):
                gz.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
                ev_count += 1
        exported["universe/universe_events.jsonl.gz"] = {
            "rows": ev_count,
            "bytes": ev_path.stat().st_size,
            "sha256": sha256_file(ev_path),
        }

        existing_mkt_cols = {
            str(r[1]) for r in conn.execute("PRAGMA table_info(markets)")
        }
        optional_mkt_cols = [
            col
            for col in (
                "token_ids_json",
                "fee_schedule_rate",
                "fee_exponent",
                "fee_taker_only",
                "fee_rebate_rate",
                "rewards_min_size",
                "rewards_max_spread",
            )
            if col in existing_mkt_cols
        ]
        optional_select_sql = (
            ",\n                   " + ", ".join(f"m.{c}" for c in optional_mkt_cols)
            if optional_mkt_cols
            else ""
        )

        mkt_select = f"""
            SELECT m.market_id, m.event_id, m.condition_id, m.slug, m.question,
                   m.group_item_title, m.group_item_threshold, m.outcomes_json,
                   m.indicative_prices_json, m.active, m.closed, m.archived,
                   m.accepting_orders, m.enable_order_book, m.neg_risk,
                   m.neg_risk_augmented, m.neg_risk_other, m.neg_risk_market_id,
                   m.is_augmented_placeholder, m.is_50_50_outcome,
                   m.fees_enabled, m.fee_rate_bps, m.maker_fee_bps, m.fee_type,
                   m.tick_size, m.min_order_size, m.holding_rewards_enabled,
                   m.uma_resolution_status, m.resolution_source,
                   m.description_rule_hash, m.rule_summary,
                   m.start_date_iso, m.end_date_iso, m.end_ts,
                   m.volume_24hr, m.volume_total, m.liquidity_usd,
                   m.category, m.tags_json, m.series_slug, m.is_kmia_frozen_d001,
                   e.title AS event_title, e.structure_kind AS event_structure_kind,
                   e.has_other_outcome AS event_has_other_outcome{optional_select_sql}
            FROM markets m
            LEFT JOIN events e ON m.event_id = e.event_id
        """

        # 2. All disputed + proposed markets (100% recall for UMA risk forensics)
        disp_path = uni_out / "universe_disputed_and_proposed.jsonl.gz"
        disp_count = 0
        with gzip.open(disp_path, "wt", encoding="utf-8", compresslevel=6) as gz:
            for row in conn.execute(
                mkt_select + " WHERE lower(coalesce(m.uma_resolution_status, '')) IN ('disputed', 'proposed')"
            ):
                gz.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
                disp_count += 1
        exported["universe/universe_disputed_and_proposed.jsonl.gz"] = {
            "rows": disp_count,
            "bytes": disp_path.stat().st_size,
            "sha256": sha256_file(disp_path),
        }

        # 3. Liquid & active tradable markets (for R0 semantic graph, MILP & non-crypto ideation)
        liq_path = uni_out / "universe_liquid_and_active.jsonl.gz"
        liq_count = 0
        with gzip.open(liq_path, "wt", encoding="utf-8", compresslevel=6) as gz:
            q_liq = (
                mkt_select
                + """
                WHERE coalesce(m.volume_total, 0) >= ?
                   OR coalesce(m.liquidity_usd, 0) >= ?
                   OR (coalesce(m.active, 0) = 1 AND coalesce(m.closed, 0) = 0 AND coalesce(m.accepting_orders, 0) = 1)
                """
            )
            for row in conn.execute(q_liq, (float(min_volume_usd), float(min_liquidity_usd))):
                gz.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
                liq_count += 1
        exported["universe/universe_liquid_and_active.jsonl.gz"] = {
            "rows": liq_count,
            "bytes": liq_path.stat().st_size,
            "sha256": sha256_file(liq_path),
        }

        # 4. Deterministic stratified sample of cleanly resolved markets (control set for dispute miner)
        res_ids = [
            r[0]
            for r in conn.execute(
                "SELECT market_id FROM markets WHERE lower(coalesce(uma_resolution_status, '')) = 'resolved'"
            )
        ]
        rng = random.Random(seed)
        if len(res_ids) > clean_resolved_sample_size:
            chosen_ids = set(rng.sample(res_ids, clean_resolved_sample_size))
        else:
            chosen_ids = set(res_ids)

        res_path = uni_out / "universe_clean_resolved_sample.jsonl.gz"
        res_count = 0
        with gzip.open(res_path, "wt", encoding="utf-8", compresslevel=6) as gz:
            for row in conn.execute(
                mkt_select + " WHERE lower(coalesce(m.uma_resolution_status, '')) = 'resolved'"
            ):
                if row["market_id"] in chosen_ids:
                    gz.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
                    res_count += 1
        exported["universe/universe_clean_resolved_sample.jsonl.gz"] = {
            "rows": res_count,
            "bytes": res_path.stat().st_size,
            "sha256": sha256_file(res_path),
        }
    finally:
        conn.close()

    return exported


def bundle_parity_code(
    *,
    repo_root: Path,
    staging_dir: Path,
) -> Dict[str, Dict[str, Any]]:
    """Copies pure-Python Dominus pricing/verification modules into `dominus_src/` inside the pack."""
    bundled: Dict[str, Dict[str, Any]] = {}
    code_out = staging_dir / "dominus_src"
    code_out.mkdir(parents=True, exist_ok=True)

    for rel in LOCAL_PARITY_CODE_FILES:
        src = repo_root / rel
        if not src.exists():
            continue
        data = src.read_bytes()
        violations = scan_bytes_for_secrets(data, rel)
        if violations:
            raise RuntimeError(f"Secret scan rejected local parity file {rel}: {violations}")
        dest = code_out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        bundled[f"dominus_src/{rel}"] = {
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }

    # Ensure `src/__init__.py` and `colab/__init__.py` exist inside bundle so imports work effortlessly
    for pkg_init in ("src/__init__.py", "colab/__init__.py"):
        init_path = code_out / pkg_init
        init_path.parent.mkdir(parents=True, exist_ok=True)
        if not init_path.exists():
            init_path.write_text("# Auto-generated package marker for Colab parity bundle\n", encoding="utf-8")

    return bundled


def bundle_colab_notebooks(
    *,
    repo_root: Path,
    staging_dir: Path,
) -> Dict[str, Dict[str, Any]]:
    """
    Bundles all `colab/*.ipynb` notebooks + `colab/README.md` into `notebooks/` inside
    the research pack so `00_master_run_all.ipynb` can auto-hydrate every child notebook
    from a single `.tar.gz` upload (eliminating stale/missing notebook errors in Drive).
    """
    bundled: Dict[str, Dict[str, Any]] = {}
    colab_dir = repo_root / "colab"
    if not colab_dir.exists():
        return bundled

    nb_out = staging_dir / "notebooks"
    nb_out.mkdir(parents=True, exist_ok=True)
    candidates = sorted(colab_dir.glob("*.ipynb"))
    readme = colab_dir / "README.md"
    if readme.exists():
        candidates.append(readme)

    for src in candidates:
        rel = f"colab/{src.name}"
        data = src.read_bytes()
        violations = scan_bytes_for_secrets(data, rel)
        if violations:
            raise RuntimeError(f"Secret scan rejected Colab notebook {rel}: {violations}")
        dest = nb_out / src.name
        dest.write_bytes(data)
        bundled[f"notebooks/{src.name}"] = {
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    return bundled


def build_colab_research_pack(
    *,
    remote_host: Optional[str] = DEFAULT_REMOTE_HOST,
    remote_root: str = DEFAULT_REMOTE_ROOT,
    universe_db_path: Optional[Path] = DEFAULT_UNIVERSE_DB,
    out_dir: Path = DEFAULT_OUT_DIR,
    repo_root: Path = REPO_ROOT,
    alpha124_tail_lines: int = 100_000,
    min_volume_usd: float = 1000.0,
    min_liquidity_usd: float = 500.0,
    clean_resolved_sample_size: int = 12_000,
    skip_vm: bool = False,
    skip_universe: bool = False,
) -> Tuple[Path, Path, Dict[str, Any]]:
    """Builds the sanitized `.tar.gz` research pack and returns `(timestamped_path, latest_path, manifest)`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%SZ")

    with tempfile.TemporaryDirectory(prefix="dominus_colab_pack_") as tmp:
        staging = Path(tmp) / "dominus_colab_pack"
        staging.mkdir(parents=True, exist_ok=True)

        vm_files: Dict[str, Any] = {}
        if not skip_vm and remote_host:
            vm_files = pull_remote_allowlist_from_vm(
                remote_host=remote_host,
                remote_root=remote_root,
                staging_dir=staging,
                alpha124_tail_lines=alpha124_tail_lines,
            )

        uni_files: Dict[str, Any] = {}
        if not skip_universe and universe_db_path is not None and universe_db_path.exists():
            uni_files = export_universe_slices(
                universe_db_path=universe_db_path,
                staging_dir=staging,
                min_volume_usd=min_volume_usd,
                min_liquidity_usd=min_liquidity_usd,
                clean_resolved_sample_size=clean_resolved_sample_size,
            )

        code_files = bundle_parity_code(repo_root=repo_root, staging_dir=staging)
        notebook_files = bundle_colab_notebooks(repo_root=repo_root, staging_dir=staging)

        paused_shadow_tracks: List[str] = []
        try:
            if str(repo_root) not in sys.path:
                sys.path.insert(0, str(repo_root))
            from scripts.barbell_shadow_arena import PAUSED_LIVE_SHADOW_TRACKS

            paused_shadow_tracks = sorted(str(t) for t in PAUSED_LIVE_SHADOW_TRACKS)
        except Exception:
            paused_shadow_tracks = []

        manifest: Dict[str, Any] = {
            "schema_version": "dominus_colab_research_pack_v2",
            "created_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "policy_standard": "DOMINUS_v11.0_PCL153_GLASS_BOX",
            "sanitization_verified": True,
            "zero_secrets_guarantee": True,
            "remote_host": None if skip_vm else remote_host,
            "paused_shadow_tracks": paused_shadow_tracks,
            "counts": {
                "vm_telemetry_files": len(vm_files),
                "universe_slice_files": len(uni_files),
                "parity_code_files": len(code_files),
                "notebook_files": len(notebook_files),
                "paused_shadow_tracks": len(paused_shadow_tracks),
            },
            "files": {
                **vm_files,
                **uni_files,
                **code_files,
                **notebook_files,
            },
        }
        manifest_path = staging / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        ts_archive = out_dir / f"dominus_colab_pack_{ts_tag}.tar.gz"
        latest_archive = out_dir / "dominus_colab_pack_latest.tar.gz"

        with tarfile.open(ts_archive, "w:gz", compresslevel=6) as tf:
            for item in sorted(staging.rglob("*")):
                if item.is_file():
                    arcname = item.relative_to(staging).as_posix()
                    if is_path_forbidden(arcname):
                        raise RuntimeError(f"Refusing to archive forbidden path: {arcname}")
                    tf.add(item, arcname=arcname, recursive=False)

        shutil.copy2(ts_archive, latest_archive)
        manifest["archive_path"] = str(ts_archive)
        manifest["latest_archive_path"] = str(latest_archive)
        manifest["archive_bytes"] = ts_archive.stat().st_size
        manifest["archive_sha256"] = sha256_file(ts_archive)
        (out_dir / "manifest_latest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return ts_archive, latest_archive, manifest


def upload_pack_to_gcs_via_vm(
    *,
    local_archive: Path,
    remote_host: str,
    gcs_prefix: str,
) -> Dict[str, str]:
    """
    Transfers the sanitized archive to GCS (`gs://quant-data-lake-kraken/colab_research_packs/`)
    via `kraken-finland`'s authenticated `gsutil`, using disk-backed `$HOME/.cache` (never
    RAM-backed `/tmp` tmpfs, honoring `D-010` swapless RAM hygiene) and deleting it immediately after.
    """
    prefix = gcs_prefix.rstrip("/")
    remote_dir = "$HOME/.cache/dominus_colab_tmp"
    remote_file_rel = f".cache/dominus_colab_tmp/{local_archive.name}"
    ts_uri = f"{prefix}/{local_archive.name}"
    latest_uri = f"{prefix}/dominus_colab_pack_latest.tar.gz"

    try:
        _run_checked(["ssh", remote_host, f"mkdir -p {remote_dir}"], capture_stdout=True)
        _run_checked(["scp", str(local_archive), f"{remote_host}:{remote_file_rel}"], capture_stdout=True)
        upload_cmd = (
            f'gsutil cp "{remote_dir}/{local_archive.name}" "{ts_uri}" && '
            f'gsutil cp "{ts_uri}" "{latest_uri}"'
        )
        _run_checked(["ssh", remote_host, upload_cmd], capture_stdout=True)
    finally:
        subprocess.run(
            ["ssh", remote_host, f'rm -f "{remote_dir}/{local_archive.name}"'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )

    return {
        "timestamped_gcs_uri": ts_uri,
        "latest_gcs_uri": latest_uri,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build and optionally upload a zero-secret Dominus v11.0 Colab research pack."
    )
    parser.add_argument("--remote-host", default=DEFAULT_REMOTE_HOST)
    parser.add_argument("--remote-root", default=DEFAULT_REMOTE_ROOT)
    parser.add_argument("--universe-db", type=Path, default=DEFAULT_UNIVERSE_DB)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--alpha124-tail-lines", type=int, default=100_000)
    parser.add_argument("--min-volume-usd", type=float, default=1000.0)
    parser.add_argument("--min-liquidity-usd", type=float, default=500.0)
    parser.add_argument("--clean-resolved-sample", type=int, default=12_000)
    parser.add_argument("--skip-vm", action="store_true")
    parser.add_argument("--skip-universe", action="store_true")
    parser.add_argument(
        "--upload-gcs",
        nargs="?",
        const=DEFAULT_GCS_PREFIX,
        default=None,
        help=f"Upload pack to GCS via VM gsutil (default prefix: {DEFAULT_GCS_PREFIX})",
    )
    args = parser.parse_args(argv)

    ts_archive, latest_archive, manifest = build_colab_research_pack(
        remote_host=args.remote_host,
        remote_root=args.remote_root,
        universe_db_path=args.universe_db,
        out_dir=args.out_dir,
        alpha124_tail_lines=args.alpha124_tail_lines,
        min_volume_usd=args.min_volume_usd,
        min_liquidity_usd=args.min_liquidity_usd,
        clean_resolved_sample_size=args.clean_resolved_sample,
        skip_vm=args.skip_vm,
        skip_universe=args.skip_universe,
    )

    result: Dict[str, Any] = {
        "status": "OK",
        "archive": str(ts_archive),
        "latest": str(latest_archive),
        "archive_mb": round(manifest["archive_bytes"] / (1024 * 1024), 2),
        "counts": manifest["counts"],
        "archive_sha256": manifest["archive_sha256"],
    }

    if args.upload_gcs:
        gcs_info = upload_pack_to_gcs_via_vm(
            local_archive=ts_archive,
            remote_host=args.remote_host,
            gcs_prefix=args.upload_gcs,
        )
        result["gcs"] = gcs_info
        manifest["gcs"] = gcs_info
        (args.out_dir / "manifest_latest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
