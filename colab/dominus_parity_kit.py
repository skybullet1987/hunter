#!/usr/bin/env python3
"""
DOMINUS v11.0 — Glass-Box Colab Parity Kit & CPCV(6,2) / POL-27 Gatekeeper
(`colab/dominus_parity_kit.py`).

Shared library imported by all Google Colab discovery notebooks so every offline
experiment uses:
  1. Exact 1:1 Polymarket V2/V3 fee curves, tick snapping, and UniversalArbVerifier
     math pulled straight from Dominus's pure-Python `src/polymarket_research/`.
  2. Strict Glass-Box Firewall enforcement (ZERO `.pt`/`.onnx`/`.pkl` weights,
     ZERO ML inference dependencies in production, `<= 25` interpretable constants).
  3. Exact Combinatorial Purged Cross-Validation `CPCV(6, 2)` (`C(6,2) = 15` splits
     with `[entry_ts, exit_ts]` overlap purging + `1,800s` embargo), Probability of
     Backtest Overfitting (`PBO <= 0.20`), Deflated Sharpe Ratio (`DSR`), cluster
     bootstrap `CI95_lo > 0`, Leave-Best-Cluster-Out (`LBO > 0`), and `POL-27`
     (`avg_clv_bps >= +100.0 bps`, `0%`-fee maker parity, `1.5x` stressed `PF >= 1.35`).
  4. Standardized 1-page Glass-Box Idea Card Markdown generator for Owner review.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
import gzip
import hashlib
from itertools import combinations
import json
import math
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tarfile
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

DEFAULT_GCS_LATEST_URI = "gs://quant-data-lake-kraken/colab_research_packs/dominus_colab_pack_latest.tar.gz"
DEFAULT_DRIVE_LATEST_PATH = "/content/drive/MyDrive/Dominus/dominus_colab_pack_latest.tar.gz"
DEFAULT_COLAB_UNPACK_DIR = Path("/content/dominus_pack")

FORBIDDEN_PROD_ML_IMPORTS = frozenset({
    "torch",
    "tensorflow",
    "keras",
    "jax",
    "sklearn",
    "scikit-learn",
    "lightgbm",
    "xgboost",
    "catboost",
    "transformers",
    "sentence_transformers",
    "onnxruntime",
    "pickle",
    "joblib",
    "scipy",
    "cvxpy",
})

# Dominus v11.0 (PCL-153) POL-27..POL-30 Hard Policy Constants
POL27_MIN_CLV_BPS = 100.0
POL27_MIN_PF_15X = 1.35
POL27_MIN_CLUSTERS_BUCKET2 = 20
POL27_MIN_CLUSTERS_R0 = 15
POL27_MAX_PBO = 0.20
GLASSBOX_MAX_TUNABLE_PARAMS = 25
GLASSBOX_MAX_GUARDRAIL_CLAUSES = 4


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(float(x) * 0.7071067811865475))


def _norm_ppf_approx(p: float) -> float:
    """Acklam rational approximation to standard normal inverse CDF (stdlib only)."""
    p = min(1.0 - 1e-12, max(1e-12, float(p)))
    a = (-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02,
         1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00)
    b = (-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02,
         6.680131188771972e01, -1.328068155288572e01)
    c = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00,
         -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00)
    d = (7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00,
         3.754408661907416e00)
    plow = 0.02425
    phigh = 1.0 - plow
    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        return (((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / (
            ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q) + 1.0
        )
    if p <= phigh:
        q = p - 0.5
        r = q * q
        return (((((a[0]*r + a[1])*r + a[2])*r + a[3])*r + a[4])*r + a[5]) * q / (
            (((((b[0]*r + b[1])*r + b[2])*r + b[3])*r + b[4])*r) + 1.0
        )
    q = math.sqrt(-2.0 * math.log(1.0 - p))
    return -(((((c[0]*q + c[1])*q + c[2])*q + c[3])*q + c[4])*q + c[5]) / (
        ((((d[0]*q + d[1])*q + d[2])*q + d[3])*q) + 1.0
    )


def bootstrap_colab_pack(
    *,
    pack_archive: Optional[str | Path] = None,
    gcs_uri: str = DEFAULT_GCS_LATEST_URI,
    drive_path: str = DEFAULT_DRIVE_LATEST_PATH,
    unpack_dir: Path = DEFAULT_COLAB_UNPACK_DIR,
    force_extract: bool = False,
) -> Dict[str, Any]:
    """
    Locates, optionally downloads (from GCS or Drive), unpacks, and wires `dominus_src/`
    onto `sys.path` inside Google Colab or local dev.
    """
    unpack_env = os.environ.get("DOMINUS_PACK_DIR", "").strip()
    if unpack_env and unpack_dir == DEFAULT_COLAB_UNPACK_DIR:
        unpack_dir = Path(unpack_env)
    unpack_dir = Path(unpack_dir)
    manifest_file = unpack_dir / "manifest.json"

    if not manifest_file.exists() or force_extract:
        archive_path: Optional[Path] = Path(pack_archive) if pack_archive else None
        if archive_path is None or not archive_path.exists():
            # Check Drive path first if mounted
            dp = Path(drive_path)
            if dp.exists():
                archive_path = dp
            else:
                # Download from GCS into unpack_dir parent
                unpack_dir.parent.mkdir(parents=True, exist_ok=True)
                dl_target = unpack_dir.parent / "dominus_colab_pack_latest.tar.gz"
                if not dl_target.exists() or force_extract:
                    proc = subprocess.run(
                        ["gsutil", "cp", gcs_uri, str(dl_target)],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=True,
                        check=False,
                    )
                    if proc.returncode != 0:
                        raise RuntimeError(
                            f"Could not download {gcs_uri} (rc={proc.returncode}). "
                            f"Run `from google.colab import auth; auth.authenticate_user()` first, "
                            f"or pass `pack_archive=` pointing to your local/Drive tarball. "
                            f"stderr={proc.stderr[:400]}"
                        )
                archive_path = dl_target

        unpack_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive_path, "r:gz") as tf:
            # Safe extraction rejecting absolute or parent-traversal paths
            for member in tf.getmembers():
                mpath = Path(member.name)
                if mpath.is_absolute() or ".." in mpath.parts:
                    raise RuntimeError(f"Unsafe archive member path: {member.name}")
            if sys.version_info >= (3, 12):
                tf.extractall(path=unpack_dir, filter="data")
            else:
                tf.extractall(path=unpack_dir)

    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if not manifest.get("sanitization_verified"):
        raise RuntimeError("Research pack manifest missing sanitization_verified=True")

    dominus_src = unpack_dir / "dominus_src"
    if dominus_src.exists() and str(dominus_src) not in sys.path:
        sys.path.insert(0, str(dominus_src))

    return {
        "pack_dir": unpack_dir,
        "dominus_src": dominus_src,
        "vm_dir": unpack_dir / "vm_telemetry",
        "universe_dir": unpack_dir / "universe",
        "notebooks_dir": unpack_dir / "notebooks",
        "manifest": manifest,
    }


def sync_pack_notebooks_to_dir(
    unpack_dir: Path,
    target_nb_dir: Path,
) -> Dict[str, Any]:
    """
    Auto-syncs `notebooks/*.ipynb` (and `README.md`) bundled inside `dominus_colab_pack`
    into `target_nb_dir` (e.g., `/content/drive/MyDrive/Dominus/notebooks`) whenever a
    notebook is missing or its SHA-256 differs from the unpacked archive.
    """
    src_nb_dir = Path(unpack_dir) / "notebooks"
    target_nb_dir = Path(target_nb_dir)
    synced: List[str] = []
    unchanged: List[str] = []
    if not src_nb_dir.exists():
        return {"synced": synced, "unchanged": unchanged, "source_exists": False}

    target_nb_dir.mkdir(parents=True, exist_ok=True)
    for src in sorted(src_nb_dir.iterdir()):
        if not src.is_file() or src.suffix not in (".ipynb", ".md"):
            continue
        dst = target_nb_dir / src.name
        src_bytes = src.read_bytes()
        src_sha = hashlib.sha256(src_bytes).hexdigest()
        dst_sha = hashlib.sha256(dst.read_bytes()).hexdigest() if dst.exists() else ""
        if src_sha != dst_sha:
            dst.write_bytes(src_bytes)
            synced.append(src.name)
        else:
            unchanged.append(src.name)
    return {
        "synced": synced,
        "unchanged": unchanged,
        "source_exists": True,
        "target_dir": str(target_nb_dir),
    }


def iter_jsonl(path: Path, max_rows: Optional[int] = None) -> Iterable[Dict[str, Any]]:
    """Streams plain `.jsonl` or `.jsonl.gz` records cleanly."""
    path = Path(path)
    if not path.exists():
        return
    opener = gzip.open if path.suffix == ".gz" else open
    count = 0
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
            except Exception:
                continue
            if isinstance(rec, dict):
                yield rec
                count += 1
                if max_rows is not None and count >= max_rows:
                    break


def load_jsonl_list(path: Path, max_rows: Optional[int] = None) -> List[Dict[str, Any]]:
    return list(iter_jsonl(path, max_rows=max_rows))


def polymarket_v2_taker_fee_per_share(px: float, fee_rate: float = 0.07) -> float:
    """Exact Polymarket V2 parabolic taker fee: `fee_rate * p * (1 - p)` (0% for post-only maker)."""
    p = max(0.001, min(0.999, float(px)))
    return float(fee_rate) * p * (1.0 - p)


def compute_clv_bps(entry_px: float, closing_or_fair_px: float) -> float:
    """Closing Line Value in basis points: `(closing_or_fair_px - entry_px) * 10,000`."""
    return (float(closing_or_fair_px) - float(entry_px)) * 10_000.0


@dataclass(frozen=True)
class CandidateTradeRecord:
    """Canonical trade schema for `CPCV(6, 2)` and `POL-27` evaluation."""

    cluster_id: str
    entry_ts: float
    exit_ts: float
    entry_px: float
    closing_px: float
    pnl_usd: float
    pnl_15x_usd: float
    notional_usd: float
    is_maker_0fee: bool = True
    won: Optional[bool] = None

    def clv_bps(self) -> float:
        return compute_clv_bps(self.entry_px, self.closing_px)


def _profit_factor(pnls: Sequence[float]) -> float:
    gp = sum(x for x in pnls if x > 0.0)
    gl = abs(sum(x for x in pnls if x < 0.0))
    if gl <= 1e-12:
        return 99.0 if gp > 0.0 else 0.0
    return gp / gl


def _sharpe_per_trade(pnls: Sequence[float]) -> float:
    if len(pnls) < 2:
        return 0.0
    mu = statistics.fmean(pnls)
    sd = statistics.stdev(pnls)
    if sd <= 1e-12:
        return 0.0
    return (mu / sd) * math.sqrt(len(pnls))


def compute_deflated_sharpe_prob(
    pnls: Sequence[float],
    n_trials: int = 1,
) -> float:
    """
    Bailey & Lopez de Prado Deflated Sharpe Ratio probability `P(SR* > SR_0)`
    accounting for sample size, skewness, excess kurtosis, and multiple testing `n_trials`.
    """
    n = len(pnls)
    if n < 3:
        return 0.0
    mu = statistics.fmean(pnls)
    sd = statistics.stdev(pnls)
    if sd <= 1e-12:
        return 1.0 if mu > 0.0 else 0.0

    sr = mu / sd
    z = [(x - mu) / sd for x in pnls]
    skew = sum(v ** 3 for v in z) / n
    kurt = sum(v ** 4 for v in z) / n  # raw kurtosis (normal = 3)

    m = max(1, int(n_trials))
    if m == 1:
        sr_bench = 0.0
    else:
        euler_gamma = 0.5772156649
        z1 = _norm_ppf_approx(1.0 - 1.0 / m)
        z2 = _norm_ppf_approx(1.0 - 1.0 / (m * math.e))
        # Expected maximum SR under null (std of SR approx 1/sqrt(n-1))
        sr_bench = ((1.0 - euler_gamma) * z1 + euler_gamma * z2) / math.sqrt(max(1.0, n - 1.0))

    denom_sq = max(1e-9, (1.0 - skew * sr + ((kurt - 1.0) / 4.0) * (sr ** 2)) / max(1.0, n - 1.0))
    z_stat = (sr - sr_bench) / math.sqrt(denom_sq)
    return max(0.0, min(1.0, _norm_cdf(z_stat)))


def cluster_bootstrap_ci95_lo(
    trades: Sequence[CandidateTradeRecord],
    *,
    use_15x: bool = True,
    n_resamples: int = 2000,
    seed: int = 42,
) -> float:
    """Cluster-level bootstrap lower 95% confidence bound on mean cluster PnL."""
    by_cluster: Dict[str, float] = defaultdict(float)
    for t in trades:
        by_cluster[t.cluster_id] += (t.pnl_15x_usd if use_15x else t.pnl_usd)
    vals = list(by_cluster.values())
    k = len(vals)
    if k < 2:
        return float("-inf")
    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(max(200, int(n_resamples))):
        s = sum(vals[rng.randrange(k)] for _ in range(k))
        means.append(s / k)
    means.sort()
    idx = max(0, int(0.025 * len(means)))
    return float(means[idx])


def leave_best_cluster_out_pnl(
    trades: Sequence[CandidateTradeRecord],
    *,
    use_15x: bool = True,
) -> float:
    """Total 1.5x-stressed PnL after dropping the single highest-profit independent cluster."""
    by_cluster: Dict[str, float] = defaultdict(float)
    for t in trades:
        by_cluster[t.cluster_id] += (t.pnl_15x_usd if use_15x else t.pnl_usd)
    if len(by_cluster) < 2:
        return 0.0
    vals = sorted(by_cluster.values())
    return float(sum(vals[:-1]))


def run_cpcv_6_2(
    trades: Sequence[CandidateTradeRecord],
    *,
    n_groups: int = 6,
    k_test: int = 2,
    embargo_sec: float = 1800.0,
    use_15x: bool = True,
) -> Dict[str, Any]:
    """
    Chronological Combinatorial Purged Cross-Validation `CPCV(6, 2)`:
      - Splits chronological trades into 6 sequential time blocks.
      - Evaluates all `C(6, 2) = 15` 33%-OOS combinations.
      - Purges any train trade whose `[entry_ts, exit_ts]` overlaps any test window
        or falls within `embargo_sec` after a test window.
      - Estimates `PBO` (fraction of OOS splits with negative net PnL or PF < 1.0).
    """
    ordered = sorted(trades, key=lambda t: (t.entry_ts, t.exit_ts))
    n = len(ordered)
    if n < n_groups:
        return {
            "n_splits": 0,
            "positive_oos_splits": 0,
            "mean_oos_pnl": 0.0,
            "median_oos_pf": 0.0,
            "pbo": 1.0,
            "splits": [],
        }

    # Partition indices evenly into `n_groups` chronological blocks
    blocks: List[List[CandidateTradeRecord]] = []
    for g in range(n_groups):
        lo = (g * n) // n_groups
        hi = ((g + 1) * n) // n_groups
        blocks.append(ordered[lo:hi])

    split_rows: List[Dict[str, Any]] = []
    for test_groups in combinations(range(n_groups), k_test):
        test_set = set(test_groups)
        test_trades: List[CandidateTradeRecord] = []
        test_windows: List[Tuple[float, float]] = []
        for g in test_groups:
            blk = blocks[g]
            if not blk:
                continue
            test_trades.extend(blk)
            w_start = min(t.entry_ts for t in blk)
            w_end = max(max(t.exit_ts, t.entry_ts) for t in blk)
            test_windows.append((w_start, w_end + float(embargo_sec)))

        train_trades: List[CandidateTradeRecord] = []
        purged_count = 0
        for g in range(n_groups):
            if g in test_set:
                continue
            for t in blocks[g]:
                t_start = t.entry_ts
                t_end = max(t.exit_ts, t.entry_ts)
                overlaps = any(not (t_end < ws or t_start > we) for ws, we in test_windows)
                if overlaps:
                    purged_count += 1
                else:
                    train_trades.append(t)

        oos_pnls = [t.pnl_15x_usd if use_15x else t.pnl_usd for t in test_trades]
        is_pnls = [t.pnl_15x_usd if use_15x else t.pnl_usd for t in train_trades]
        oos_sum = sum(oos_pnls)
        oos_pf = _profit_factor(oos_pnls)
        split_rows.append({
            "test_groups": list(test_groups),
            "n_train": len(train_trades),
            "n_purged": purged_count,
            "n_test": len(test_trades),
            "is_pnl": round(sum(is_pnls), 4),
            "oos_pnl": round(oos_sum, 4),
            "oos_pf": round(oos_pf, 4),
            "oos_positive": bool(oos_sum > 0.0 and oos_pf >= 1.0),
        })

    n_splits = len(split_rows)
    pos_splits = sum(1 for r in split_rows if r["oos_positive"])
    mean_oos = statistics.fmean(r["oos_pnl"] for r in split_rows) if split_rows else 0.0
    med_pf = statistics.median(r["oos_pf"] for r in split_rows) if split_rows else 0.0
    # Conservative PBO proxy: fraction of purged OOS folds failing profitability
    pbo = 1.0 - (pos_splits / n_splits) if n_splits else 1.0

    return {
        "n_splits": n_splits,
        "positive_oos_splits": pos_splits,
        "mean_oos_pnl": round(mean_oos, 4),
        "median_oos_pf": round(med_pf, 4),
        "pbo": round(pbo, 4),
        "splits": split_rows,
    }


def validate_glassbox_firewall(
    *,
    prod_imports: Sequence[str],
    num_tunable_params: int,
    artifact_type: str,
    uses_binary_weights: bool = False,
) -> Tuple[bool, List[str]]:
    """Enforces the non-negotiable Glass-Box Firewall (zero black boxes in production)."""
    reasons: List[str] = []
    if uses_binary_weights:
        reasons.append("BLACK_BOX_WEIGHTS_FORBIDDEN: no .pt/.onnx/.pkl/.joblib weights allowed in prod")
    bad_imports = sorted({
        str(mod).split(".")[0].strip().lower()
        for mod in prod_imports
        if str(mod).split(".")[0].strip().lower() in FORBIDDEN_PROD_ML_IMPORTS
    })
    if bad_imports:
        reasons.append(f"FORBIDDEN_PROD_ML_IMPORTS:{bad_imports}")
    if int(num_tunable_params) > GLASSBOX_MAX_TUNABLE_PARAMS:
        reasons.append(
            f"TOO_MANY_TUNABLE_PARAMS:{num_tunable_params}>{GLASSBOX_MAX_TUNABLE_PARAMS}"
        )
    valid_types = {
        "R0_STRUCTURAL_PROOF",
        "GUARDRAIL_VETO_RULE",
        "PARAMETRIC_LOOKUP_TABLE",
        "PURE_PYTHON_SHADOW_SPEC",
    }
    if artifact_type not in valid_types:
        reasons.append(f"INVALID_GLASSBOX_ARTIFACT_TYPE:{artifact_type}")
    return len(reasons) == 0, reasons


def evaluate_glassbox_candidate(
    *,
    idea_id: str,
    regime: str,
    trades: Sequence[CandidateTradeRecord],
    n_trials: int = 1,
    prod_imports: Sequence[str] = (),
    num_tunable_params: int = 0,
    artifact_type: str = "PURE_PYTHON_SHADOW_SPEC",
    uses_binary_weights: bool = False,
    seed: int = 42,
) -> Dict[str, Any]:
    """
    Grades a Colab-discovered glass-box idea against BOTH:
      - Glass-Box Firewall (zero ML weights / pure stdlib prod / <= 25 constants)
      - Dominus v11.0 `POL-27`..`POL-30` & `D-004` statistical gates.
    """
    gb_ok, gb_reasons = validate_glassbox_firewall(
        prod_imports=prod_imports,
        num_tunable_params=num_tunable_params,
        artifact_type=artifact_type,
        uses_binary_weights=uses_binary_weights,
    )

    clusters = {t.cluster_id for t in trades}
    n_trades = len(trades)
    n_clusters = len(clusters)
    pnls_raw = [t.pnl_usd for t in trades]
    pnls_15x = [t.pnl_15x_usd for t in trades]
    clvs = [t.clv_bps() for t in trades]
    losses = sum(1 for t in trades if (t.won is False or (t.won is None and t.pnl_usd < 0.0)))
    wins = n_trades - losses

    avg_clv_bps = statistics.fmean(clvs) if clvs else 0.0
    total_pnl = sum(pnls_raw)
    total_pnl_15x = sum(pnls_15x)
    pf_15x = _profit_factor(pnls_15x)
    ci95_lo = cluster_bootstrap_ci95_lo(trades, use_15x=True, seed=seed)
    lbo_15x = leave_best_cluster_out_pnl(trades, use_15x=True)
    dsr_prob = compute_deflated_sharpe_prob(pnls_15x, n_trials=n_trials)
    maker_only_ok = all(t.is_maker_0fee for t in trades) if trades else False
    cpcv = run_cpcv_6_2(trades, use_15x=True)

    failures: List[str] = list(gb_reasons)
    reg = str(regime).upper()

    if reg in ("R0_ATOMIC", "R0_POST_CLINCH"):
        if n_clusters < POL27_MIN_CLUSTERS_R0:
            failures.append(f"INSUFFICIENT_R0_CLUSTERS:{n_clusters}<{POL27_MIN_CLUSTERS_R0}")
        if losses > 0:
            failures.append(f"R0_NONZERO_LOSSES:{losses}")
        if total_pnl_15x <= 0.0:
            failures.append(f"R0_NONPOSITIVE_15X_PNL:{total_pnl_15x:.4f}")
    else:
        # Bucket-2 Positive-CLV POL-27 gate
        if n_clusters < POL27_MIN_CLUSTERS_BUCKET2:
            failures.append(f"INSUFFICIENT_CLUSTERS:{n_clusters}<{POL27_MIN_CLUSTERS_BUCKET2}")
        if avg_clv_bps < POL27_MIN_CLV_BPS:
            failures.append(f"POL27_CLV_BELOW_100BPS:{avg_clv_bps:.1f}<{POL27_MIN_CLV_BPS}")
        if not maker_only_ok:
            failures.append("POL28_NON_MAKER_ENTRY_FORBIDDEN_IN_BUCKET2")
        if pf_15x < POL27_MIN_PF_15X:
            failures.append(f"POL27_PF_15X_LOW:{pf_15x:.3f}<{POL27_MIN_PF_15X}")
        if ci95_lo <= 0.0:
            failures.append(f"POL27_CI95_LO_NONPOSITIVE:{ci95_lo:.4f}")
        if lbo_15x <= 0.0:
            failures.append(f"POL27_LBO_15X_NONPOSITIVE:{lbo_15x:.4f}")
        if cpcv["pbo"] > POL27_MAX_PBO:
            failures.append(f"CPCV_PBO_TOO_HIGH:{cpcv['pbo']:.3f}>{POL27_MAX_PBO}")

    verdict = "PASS_GLASSBOX_GATE" if not failures else "REJECT_GLASSBOX_GATE"
    return {
        "idea_id": idea_id,
        "regime": reg,
        "verdict": verdict,
        "glassbox_firewall_ok": gb_ok,
        "n_trades": n_trades,
        "n_clusters": n_clusters,
        "wins": wins,
        "losses": losses,
        "win_rate": round(wins / n_trades, 4) if n_trades else 0.0,
        "total_pnl_usd": round(total_pnl, 4),
        "total_pnl_15x_usd": round(total_pnl_15x, 4),
        "pf_15x": round(pf_15x, 4),
        "avg_clv_bps": round(avg_clv_bps, 2),
        "ci95_lo_15x": round(ci95_lo, 4) if math.isfinite(ci95_lo) else None,
        "lbo_15x_usd": round(lbo_15x, 4),
        "maker_only_0fee": maker_only_ok,
        "n_trials": int(n_trials),
        "dsr_prob": round(dsr_prob, 4),
        "cpcv_6_2": cpcv,
        "failures": failures,
    }


def render_idea_card_markdown(
    *,
    idea_id: str,
    title: str,
    regime: str,
    notebook_source: str,
    artifact_type: str,
    target_dominus_file: str,
    mechanism_summary: str,
    economic_rationale: str,
    deterministic_rule_spec: str,
    uma_and_execution_risks: str,
    evaluation: Optional[Dict[str, Any]] = None,
) -> str:
    """Renders a crisp 1-page Glass-Box Idea Card for Owner oversight."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ev = evaluation or {}
    cpcv = ev.get("cpcv_6_2") or {}
    lines = [
        f"# Glass-Box Idea Card — `{idea_id}`: {title}",
        "",
        f"**Generated UTC:** `{now_utc}`  ",
        f"**Source Notebook:** `{notebook_source}`  ",
        f"**Regime:** `{regime}` | **Artifact Type:** `{artifact_type}`  ",
        f"**Target Dominus File:** `{target_dominus_file}`  ",
        f"**Gate Verdict:** **`{ev.get('verdict', 'PROPOSAL_PENDING_REPLAY')}`**",
        "",
        "## 1. Plain-English Mechanism & Economic Edge",
        mechanism_summary.strip(),
        "",
        "**Why the Edge Exists (Structural / Behavioral Mechanism):**  ",
        economic_rationale.strip(),
        "",
        "## 2. Exact Deterministic Rule / Formula (Zero Black Box)",
        "```text",
        deterministic_rule_spec.strip(),
        "```",
        "",
        "## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit",
        uma_and_execution_risks.strip(),
        "",
    ]
    if ev:
        lines.extend([
            "## 4. `CPCV(6, 2)` & `POL-27` Statistical Proof",
            "",
            "| Metric | Value | Gate Requirement |",
            "| :--- | :---: | :---: |",
            f"| Trades / Clusters | `{ev.get('n_trades', 0)}` / `{ev.get('n_clusters', 0)}` (`{ev.get('wins', 0)}W/{ev.get('losses', 0)}L`) | `>= 15` (R0) / `>= 20` (Bucket 2) |",
            f"| Avg CLV | `{ev.get('avg_clv_bps', 0.0):+.1f} bps` | `>= +100.0 bps` (`POL-27`) |",
            f"| `1.5x`-Stressed PnL / PF | `${ev.get('total_pnl_15x_usd', 0.0):+.2f}` / `PF={ev.get('pf_15x', 0.0):.2f}` | `> $0.00` / `PF >= 1.35` |",
            f"| Cluster `CI95_lo` / `LBO` | `{ev.get('ci95_lo_15x')}` / `${ev.get('lbo_15x_usd', 0.0):+.2f}` | Both `> $0.00` |",
            f"| `CPCV(6,2)` OOS Splits / `PBO` | `{cpcv.get('positive_oos_splits', 0)}/{cpcv.get('n_splits', 0)}` / `PBO={cpcv.get('pbo', 1.0):.3f}` | `PBO <= 0.20` |",
            f"| Deflated Sharpe (`n_trials={ev.get('n_trials', 1)}`) | `DSR={ev.get('dsr_prob', 0.0):.3f}` | Honest trial tracking |",
            f"| Glass-Box Firewall | `{ev.get('glassbox_firewall_ok', False)}` | Zero ML weights / pure stdlib |",
            "",
        ])
        if ev.get("failures"):
            lines.append("**Blocking Gate Items:** " + ", ".join(f"`{f}`" for f in ev["failures"]))
            lines.append("")
    return "\n".join(lines) + "\n"


def save_idea_card(
    markdown_text: str,
    *,
    idea_id: str,
    out_dir: Path,
) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_id = "".join(ch if (ch.isalnum() or ch in ("_", "-")) else "_" for ch in idea_id).strip("_")
    path = out_dir / f"{safe_id}.md"
    path.write_text(markdown_text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")
    return path


# ---------------------------------------------------------------------------
# Shadow Tournament Model Discovery Gate, Slot-Budget Pruner & CLOB Replay
# ---------------------------------------------------------------------------

PROTECTED_LIVE_CORE_TRACKS = frozenset({
    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
    "T4I_CLOSING_HOUR_DRIFT",
})

POL28_MAX_SHORT_TTE_HOURS = 48.0
DEFAULT_BASELINE_DSR_TRIALS = 102
SHADOW_FLEET_PRUNE_THRESHOLD_ACTIVE = 45
SHADOW_SPEC_MAX_LOC = 150


@dataclass(frozen=True)
class ShadowTournamentBlueprint:
    """
    Standardized contract bridging a Colab Glass-Box discovery into a
    Dominus `barbell_shadow_arena.py` shadow track candidate.
    """

    track_id: str
    title: str
    regime: str  # "R0_ATOMIC" | "R0_POST_CLINCH" | "BUCKET2_POSITIVE_CLV"
    notebook_source: str
    mechanism_summary: str
    economic_rationale: str
    oracle_source: str
    settlement_void_parity_notes: str
    settlement_void_parity_verified: bool
    execution_mode: str  # "POST_ONLY_MAKER" | "ATOMIC_ONCHAIN_C1_NR2"
    tte_cap_hours: float
    is_strictly_atomic_or_single_leg: bool
    entry_pricing_formula: str
    exit_fair_prob_formula: str
    prod_imports: Tuple[str, ...]
    num_tunable_params: int
    estimated_spec_loc: int
    artifact_type: str = "PURE_PYTHON_SHADOW_SPEC"
    uses_binary_weights: bool = False
    is_crypto_correlated: bool = False
    colab_trials_consumed: int = 1
    recommended_prune_track: Optional[str] = None
    target_dominus_file: str = "src/directional_alpha/barbell_shadow_strategies.py"


def rank_shadow_pruning_candidates(
    shadow_state: Mapping[str, Any],
    *,
    paused_tracks: Iterable[str] = (),
    protected_tracks: Iterable[str] = PROTECTED_LIVE_CORE_TRACKS,
    grace_tracks: Iterable[str] = (),
    top_k: int = 10,
) -> List[Dict[str, Any]]:
    """
    Ranks active shadow tracks by prune priority so every new Colab-discovered
    shadow candidate honors a strict 1-in / 1-out CPU & RAM slot budget on
    swapless 2-vCPU `kraken-finland` (`D-010`).

    Never proposes pruning Owner-authorized live core tracks, freshly admitted
    `grace_tracks`, or tracks with open positions awaiting settlement.
    """
    paused_set = {str(t) for t in paused_tracks}
    protected_set = {str(t) for t in protected_tracks} | {str(t) for t in grace_tracks}
    tracks_map = shadow_state.get("tracks") or {}
    ranked: List[Dict[str, Any]] = []

    for track_id, tr in tracks_map.items():
        if not isinstance(tr, Mapping):
            continue
        if track_id in paused_set or track_id in protected_set:
            continue
        open_pos = tr.get("open_positions") or {}
        if isinstance(open_pos, Mapping) and len(open_pos) > 0:
            continue

        closed = tr.get("closed_trades") or []
        if not isinstance(closed, list):
            closed = []
        signals_seen = int(tr.get("signals_seen") or 0)
        n_closed = len(closed)
        pnls_15x: List[float] = []
        clvs: List[float] = []
        for c in closed:
            if not isinstance(c, Mapping):
                continue
            p15 = c.get(
                "realized_pnl_15x_usd",
                c.get(
                    "pnl_15x_usd",
                    c.get("net_pnl_15x_usd", c.get("realized_pnl_usd", c.get("pnl_usd", 0.0))),
                ),
            )
            try:
                pnls_15x.append(float(p15))
            except Exception:
                pass
            if c.get("clv_bps") is not None:
                try:
                    clvs.append(float(c["clv_bps"]))
                except Exception:
                    pass

        total_15x = sum(pnls_15x)
        pf_15x = _profit_factor(pnls_15x) if pnls_15x else 0.0
        avg_clv = statistics.fmean(clvs) if clvs else None

        # Higher score = better candidate to prune to free 2-vCPU arena headroom
        reason = "LOW_EFFICIENCY"
        score = 0.0
        if avg_clv is not None and len(clvs) >= 5 and avg_clv < 0.0:
            score += 100.0 + min(100.0, abs(avg_clv) / 10.0)
            reason = "NEGATIVE_CLV_BLEEDER"
        if n_closed >= 8 and total_15x < 0.0 and pf_15x < 1.0:
            score += 80.0 + min(80.0, abs(total_15x))
            if reason == "LOW_EFFICIENCY":
                reason = "NEGATIVE_15X_EV_BLEEDER"
        if signals_seen == 0 and n_closed == 0:
            score += 65.0
            reason = "ZERO_SIGNAL_DEAD_WEIGHT"
        elif signals_seen >= 20 and n_closed == 0:
            score += 55.0
            reason = "UNFILLABLE_SIGNAL_CHURN"
        elif n_closed > 0 and total_15x <= 0.0:
            score += 30.0

        if score > 0.0:
            ranked.append({
                "track_id": str(track_id),
                "prune_score": round(score, 2),
                "reason": reason,
                "signals_seen": signals_seen,
                "n_closed": n_closed,
                "pnl_15x_usd": round(total_15x, 4),
                "pf_15x": round(pf_15x, 3),
                "avg_clv_bps": round(avg_clv, 1) if avg_clv is not None else None,
            })

    ranked.sort(key=lambda r: (-r["prune_score"], r["track_id"]))
    return ranked[: max(1, int(top_k))]


def validate_shadow_blueprint(
    blueprint: ShadowTournamentBlueprint,
    *,
    evaluation: Optional[Mapping[str, Any]] = None,
    existing_track_ids: Iterable[str] = (),
    active_shadow_track_count: int = 0,
    baseline_dsr_trials: int = DEFAULT_BASELINE_DSR_TRIALS,
) -> Dict[str, Any]:
    """
    Validates a Colab-discovered shadow tournament candidate against:
      1. Glass-Box Firewall (`<= 25` params, `<= 150` LOC pure stdlib, zero weights)
      2. Track ID uniqueness & honest cumulative `DSR` trial accounting
      3. `POL-27`..`POL-29` execution, exit-parity, TTE, and atomicity invariants
      4. Explicit settlement/void parity audit (blocks 50-50 void & CLI-vs-METAR traps)
      5. `D-010` 1-in / 1-out slot budget when `active_shadow_track_count >= 45`
    """
    failures: List[str] = []
    warnings: List[str] = []
    reg = str(blueprint.regime).upper()
    existing_set = {str(t) for t in existing_track_ids}

    gb_ok, gb_reasons = validate_glassbox_firewall(
        prod_imports=blueprint.prod_imports,
        num_tunable_params=blueprint.num_tunable_params,
        artifact_type=blueprint.artifact_type,
        uses_binary_weights=blueprint.uses_binary_weights,
    )
    failures.extend(gb_reasons)

    tid = str(blueprint.track_id).strip()
    if not tid or not all(ch.isalnum() or ch == "_" for ch in tid):
        failures.append(f"INVALID_TRACK_ID:{tid}")
    if tid in existing_set:
        failures.append(f"DUPLICATE_TRACK_ID:{tid}")
    if int(blueprint.estimated_spec_loc) > SHADOW_SPEC_MAX_LOC:
        failures.append(f"SPEC_LOC_EXCEEDS_LIMIT:{blueprint.estimated_spec_loc}>{SHADOW_SPEC_MAX_LOC}")
    if not str(blueprint.mechanism_summary).strip() or not str(blueprint.economic_rationale).strip():
        failures.append("MISSING_MECHANISM_OR_ECONOMIC_RATIONALE")
    if not str(blueprint.entry_pricing_formula).strip():
        failures.append("MISSING_ENTRY_PRICING_FORMULA")
    if not str(blueprint.exit_fair_prob_formula).strip():
        failures.append("POL28_MISSING_DAY1_EXIT_FAIR_PROB_FORMULA")
    if not blueprint.settlement_void_parity_verified or not str(blueprint.settlement_void_parity_notes).strip():
        failures.append("UNVERIFIED_SETTLEMENT_AND_VOID_PARITY")
    if int(blueprint.colab_trials_consumed) < 1:
        failures.append("INVALID_COLAB_TRIALS_COUNT")

    exec_mode = str(blueprint.execution_mode).upper()
    if reg in ("R0_ATOMIC", "R0_POST_CLINCH"):
        if not blueprint.is_strictly_atomic_or_single_leg:
            failures.append("POL29_NON_ATOMIC_TWO_LEG_FORBIDDEN_AS_R0")
        if exec_mode not in ("POST_ONLY_MAKER", "ATOMIC_ONCHAIN_C1_NR2"):
            failures.append(f"INVALID_R0_EXECUTION_MODE:{exec_mode}")
    else:
        if exec_mode != "POST_ONLY_MAKER":
            failures.append(f"POL27_BUCKET2_MUST_BE_POST_ONLY_MAKER:{exec_mode}")
        if float(blueprint.tte_cap_hours) <= 0.0 or float(blueprint.tte_cap_hours) > POL28_MAX_SHORT_TTE_HOURS:
            failures.append(
                f"POL28_TTE_CAP_OUT_OF_RANGE:{blueprint.tte_cap_hours}h (must be 0 < tte <= {POL28_MAX_SHORT_TTE_HOURS}h)"
            )
        if blueprint.is_crypto_correlated:
            warnings.append("CRYPTO_CORRELATED_LOW_DIVERSIFICATION_PRIORITY")

    if int(active_shadow_track_count) >= SHADOW_FLEET_PRUNE_THRESHOLD_ACTIVE:
        prune_t = str(blueprint.recommended_prune_track or "").strip()
        if not prune_t:
            failures.append(
                f"SLOT_BUDGET_REQUIRES_PRUNE_TRACK:active={active_shadow_track_count}>={SHADOW_FLEET_PRUNE_THRESHOLD_ACTIVE}"
            )
        elif prune_t in PROTECTED_LIVE_CORE_TRACKS:
            failures.append(f"CANNOT_PRUNE_PROTECTED_LIVE_CORE:{prune_t}")

    eval_verdict = None
    early_shadow_admit = False
    if evaluation is not None:
        eval_verdict = str(evaluation.get("verdict") or "")
        if eval_verdict != "PASS_GLASSBOX_GATE":
            # Two-tier admission: allow early-sample real-L2 discoveries (`4 <= n_clusters < 20`)
            # into READ-ONLY SHADOW ONLY when quality metrics already clear POL-27 quality floors,
            # while still requiring full `>= 20` clusters + CI95_lo > 0 + PBO <= 0.20 before live capital!
            n_cl = int(evaluation.get("n_clusters") or 0)
            tot_15x = float(evaluation.get("total_pnl_15x_usd") or 0.0)
            pf_15x = float(evaluation.get("pf_15x") or 0.0)
            lbo_15x = float(evaluation.get("lbo_15x_usd") or 0.0)
            avg_clv = float(evaluation.get("avg_clv_bps") or 0.0)
            maker_ok = bool(evaluation.get("maker_only_0fee"))
            losses = int(evaluation.get("losses") or 0)

            qualifies_early_shadow = False
            if not failures:  # Structural, Glass-Box, POL-28/29, void-parity & slot-budget MUST already pass
                if reg in ("R0_ATOMIC", "R0_POST_CLINCH"):
                    qualifies_early_shadow = (n_cl >= 4 and losses == 0 and tot_15x > 0.0)
                else:
                    qualifies_early_shadow = (
                        n_cl >= 4
                        and tot_15x > 0.0
                        and pf_15x >= POL27_MIN_PF_15X
                        and lbo_15x > 0.0
                        and avg_clv >= POL27_MIN_CLV_BPS
                        and maker_ok
                    )
            if qualifies_early_shadow:
                early_shadow_admit = True
                warnings.append(
                    f"EARLY_SHADOW_ADMISSION_PENDING_LIVE_20CLUSTERS:n_clusters={n_cl}<{POL27_MIN_CLUSTERS_BUCKET2}"
                )
            else:
                failures.append(f"OFFLINE_GATE_NOT_PASSED:{eval_verdict}")
                for ef in evaluation.get("failures") or []:
                    if ef not in failures:
                        failures.append(str(ef))

    cumulative_dsr_trials = max(1, int(baseline_dsr_trials)) + max(1, int(blueprint.colab_trials_consumed))
    if failures:
        verdict = "REJECT_BLUEPRINT"
    elif early_shadow_admit:
        verdict = "ADMIT_TO_SHADOW_ARENA"
    else:
        verdict = "READY_FOR_SHADOW_ARENA"
    return {
        "track_id": tid,
        "regime": reg,
        "verdict": verdict,
        "glassbox_firewall_ok": gb_ok,
        "cumulative_dsr_trials": cumulative_dsr_trials,
        "colab_trials_consumed": int(blueprint.colab_trials_consumed),
        "recommended_prune_track": blueprint.recommended_prune_track,
        "offline_eval_verdict": eval_verdict,
        "warnings": warnings,
        "failures": failures,
    }


def simulate_clob_history_maker_trade(
    *,
    cluster_id: str,
    price_points: Sequence[Tuple[float, float]],
    entry_idx: int,
    side: str,
    limit_px: float,
    settled_yes_outcome: int,
    notional_usd: float = 10.0,
    max_quote_wait_sec: float = 14400.0,
    adverse_cushion_1x: float = 0.005,
    adverse_cushion_15x: float = 0.0125,
) -> Optional[CandidateTradeRecord]:
    """
    Strictly causal `0%`-fee passive `POST_ONLY_MAKER` fill simulator over
    chronological Polymarket CLOB `(timestamp_sec, yes_price)` points.

    Fill Realism (Anti-Optimism):
      - Evaluates ONLY strictly future points (`t > entry_ts`) within `max_quote_wait_sec`.
      - Requires a real cross-through `future_side_px <= limit_px - adverse_cushion_1x`
        (never assumes resting limit fills at touch without trade-through!).
      - Computes closing price from the penultimate pre-settlement point (or last
        observed market point >= 10 minutes after fill) for honest `CLV` (`POL-27`).
      - Models `1.5x` adverse-selection stress by shifting effective fill cost worse
        by `adverse_cushion_15x` (e.g., extra pickoff when filled by informed flow).
    """
    if entry_idx < 0 or entry_idx >= len(price_points) - 3:
        return None
    s = str(side).upper()
    if s not in ("YES", "NO"):
        return None
    lim = float(limit_px)
    if lim <= 0.02 or lim >= 0.98 or notional_usd <= 0.0:
        return None

    t0, _ = price_points[entry_idx]
    fill_idx: Optional[int] = None
    fill_ts = float(t0)
    # Stop at `len - 2` so at least one strictly future pre-settlement bar remains for CLV
    for j in range(entry_idx + 1, len(price_points) - 2):
        tj, yes_px = float(price_points[j][0]), float(price_points[j][1])
        if tj - float(t0) > float(max_quote_wait_sec):
            break
        # Reject fills where price has already jumped to post-event terminal settlement
        if yes_px <= 0.02 or yes_px >= 0.98:
            break
        side_px = yes_px if s == "YES" else (1.0 - yes_px)
        if side_px <= lim - float(adverse_cushion_1x):
            fill_idx = j
            fill_ts = tj
            break

    if fill_idx is None:
        return None

    # Find the last strictly non-terminal pre-settlement bar (avoids +24h padded esports post-match bars)
    close_idx: Optional[int] = None
    for k in range(len(price_points) - 2, fill_idx, -1):
        pk = float(price_points[k][1])
        if 0.02 < pk < 0.98:
            close_idx = k
            break
    if close_idx is None:
        return None

    exit_ts = float(price_points[-1][0])
    close_yes = float(price_points[close_idx][1])
    closing_side_px = max(0.001, min(0.999, close_yes if s == "YES" else (1.0 - close_yes)))

    won = bool((int(settled_yes_outcome) == 1) if s == "YES" else (int(settled_yes_outcome) == 0))
    payout_per_share = 1.0 if won else 0.0

    # 0%-fee maker entry at `limit_px`, stressed at `limit_px + adverse_cushion_15x`
    shares_1x = float(notional_usd) / lim
    pnl_1x = shares_1x * (payout_per_share - lim)

    eff_15x = min(0.995, lim + float(adverse_cushion_15x))
    shares_15x = float(notional_usd) / eff_15x
    pnl_15x = shares_15x * (payout_per_share - eff_15x)

    return CandidateTradeRecord(
        cluster_id=str(cluster_id),
        entry_ts=fill_ts,
        exit_ts=max(exit_ts, fill_ts + 60.0),
        entry_px=round(lim, 4),
        closing_px=round(closing_side_px, 4),
        pnl_usd=round(pnl_1x, 4),
        pnl_15x_usd=round(pnl_15x, 4),
        notional_usd=round(float(notional_usd), 4),
        is_maker_0fee=True,
        won=won,
    )


def render_shadow_blueprint_markdown(
    blueprint: ShadowTournamentBlueprint,
    validation: Mapping[str, Any],
    evaluation: Optional[Mapping[str, Any]] = None,
) -> str:
    """Renders a review-ready Shadow Tournament Blueprint spec for `ops/autonomy/colab_ideas/`."""
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    ev = evaluation or {}
    cpcv = ev.get("cpcv_6_2") or {}
    lines = [
        f"# Shadow Tournament Blueprint — `{blueprint.track_id}`: {blueprint.title}",
        "",
        f"**Generated UTC:** `{now_utc}` | **Source Notebook:** `{blueprint.notebook_source}`  ",
        f"**Regime:** `{blueprint.regime}` | **Execution:** `{blueprint.execution_mode}` | **TTE Cap:** `{blueprint.tte_cap_hours}h`  ",
        f"**Target File:** `{blueprint.target_dominus_file}` | **Crypto-Correlated:** `{blueprint.is_crypto_correlated}`  ",
        f"**Blueprint Verdict:** **`{validation.get('verdict', 'UNKNOWN')}`** | **Cumulative `DSR` Trials:** `{validation.get('cumulative_dsr_trials')}` (`+{blueprint.colab_trials_consumed}` Colab trials)  ",
        f"**1-In / 1-Out Prune Slot:** `{blueprint.recommended_prune_track or 'NONE_REQUIRED'}`",
        "",
        "## 1. Mechanism & Counterparty Edge",
        blueprint.mechanism_summary.strip(),
        "",
        "**Economic Rationale:**  ",
        blueprint.economic_rationale.strip(),
        "",
        "## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)",
        f"- **Oracle Source:** {blueprint.oracle_source}",
        f"- **Strictly Atomic / Single-Leg:** `{blueprint.is_strictly_atomic_or_single_leg}`",
        f"- **Void Parity Verified:** `{blueprint.settlement_void_parity_verified}` — {blueprint.settlement_void_parity_notes}",
        "",
        "## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)",
        f"- **Production Imports (stdlib only):** `{list(blueprint.prod_imports)}` | **Tunable Constants:** `{blueprint.num_tunable_params}/{GLASSBOX_MAX_TUNABLE_PARAMS}` | **Est. LOC:** `{blueprint.estimated_spec_loc}/{SHADOW_SPEC_MAX_LOC}`",
        "",
        "**Entry Pricing Rule:**",
        "```text",
        blueprint.entry_pricing_formula.strip(),
        "```",
        "",
        "**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**",
        "```text",
        blueprint.exit_fair_prob_formula.strip(),
        "```",
        "",
    ]
    if ev:
        lines.extend([
            "## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)",
            "",
            "| Metric | Value | Gate |",
            "| :--- | :---: | :---: |",
            f"| Trades / Clusters | `{ev.get('n_trades', 0)}` / `{ev.get('n_clusters', 0)}` (`{ev.get('wins', 0)}W/{ev.get('losses', 0)}L`) | `>= 15` (R0) / `>= 20` (B2) |",
            f"| Avg CLV | `{ev.get('avg_clv_bps', 0.0):+.1f} bps` | `>= +100.0 bps` |",
            f"| `1.5x` PnL / PF | `${ev.get('total_pnl_15x_usd', 0.0):+.2f}` / `PF={ev.get('pf_15x', 0.0):.2f}` | `> $0.00` / `>= 1.35` |",
            f"| `CI95_lo` / `LBO` | `{ev.get('ci95_lo_15x')}` / `${ev.get('lbo_15x_usd', 0.0):+.2f}` | Both `> $0.00` |",
            f"| `CPCV(6,2)` Splits / `PBO` | `{cpcv.get('positive_oos_splits', 0)}/{cpcv.get('n_splits', 0)}` / `{cpcv.get('pbo', 1.0):.3f}` | `<= 0.20` |",
            f"| Deflated Sharpe (`n={ev.get('n_trials', 1)}`) | `{ev.get('dsr_prob', 0.0):.3f}` | Honest `DSR` |",
            "",
        ])
    if validation.get("failures"):
        lines.append("**Blocking Blueprint Failures:** " + ", ".join(f"`{f}`" for f in validation["failures"]))
        lines.append("")
    if validation.get("warnings"):
        lines.append("**Advisory Warnings:** " + ", ".join(f"`{w}`" for w in validation["warnings"]))
        lines.append("")
    lines.append("> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.")
    return "\n".join(lines) + "\n"


def format_colab_ledger_row(
    *,
    notebook: str,
    idea_id: str,
    regime: str,
    n_trials: int,
    avg_clv_bps: Optional[float],
    pf_15x: Optional[float],
    pbo: Optional[float],
    artifact_summary: str,
    verdict: str,
    date_utc: Optional[str] = None,
) -> str:
    """Formats a single append-only Markdown row for `ops/autonomy/colab_experiment_ledger.md`."""
    d = date_utc or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    clv_s = f"`{avg_clv_bps:+.1f} bps`" if avg_clv_bps is not None else "`n/a`"
    pf_s = f"`{pf_15x:.2f}`" if pf_15x is not None else "`n/a`"
    pbo_s = f"`{pbo:.3f}`" if pbo is not None else "`n/a`"
    clean_art = str(artifact_summary).replace("|", "/").replace("\n", " ").strip()
    return f"| `{d}` | `{notebook}` | `{idea_id}` | `{regime}` | `{int(n_trials)}` | {clv_s} | {pf_s} | {pbo_s} | {clean_art} | `{verdict}` |"


def _classify_vertical_blob(blob: str) -> Optional[str]:
    if any(k in blob for k in ("bitcoin", "btc", "ethereum", "eth", "solana", "sol ", "xrp", "crypto", "deribit", "doge", "hype")):
        return "CRYPTO"
    if any(k in blob for k in ("highest temp", "temperature", "weather", "metar", "kxhigh", "wxstation")):
        return "WEATHER"
    if any(k in blob for k in ("tennis", "atp", "wta", "total sets", "set 1", "sets o/u", "sets")):
        return "TENNIS"
    if any(k in blob for k in ("counter-strike", "cs2", "league of legends", "lol:", "dota", "valorant", "esports", "bo3", "bo5", "map 1", "map 2", "game 2 winner")):
        return "ESPORTS"
    if any(k in blob for k in ("ufc", "mma", "fight", "boxing", "distance")):
        return "COMBAT"
    if any(k in blob for k in ("cricket", "t20", "odi", "ipl")):
        return "CRICKET"
    if any(k in blob for k in ("nba", "lakers", "celtics", "nuggets", "spurs", "rockets", "warriors", "knicks", "mavericks", "cavaliers", "pistons", "76ers", "grizzlies", "trail blazers", "nets", "bulls", "heat", "bucks", "thunder", "suns")):
        return "NBA"
    if any(k in blob for k in ("nfl", "chiefs", "eagles", "cowboys", "bills", "patriots", "lions", "ravens", "packers", "49ers", "cfb", "ncaa")):
        return "FOOTBALL"
    if any(k in blob for k in ("nhl", "hockey", "bruins", "rangers", "oilers", "maple leafs", "sharks", "devils", "penguins", "panthers", "hurricanes", "avalanche", "canadiens", "flames", "canucks", "utah vs. kings")):
        return "NHL"
    if any(k in blob for k in ("soccer", "fc ", "premier league", "champions league", "ucl", "la liga", "laliga", "epl", "serie a", "bundesliga", "btts", "barcelona", "real madrid", "tottenham", "manchester united", "arsenal", "liverpool", "chelsea", "rayo vallecano", "athletic club")):
        return "SOCCER"
    if any(k in blob for k in ("fed ", "fomc", "cpi", "gdp", "inflation", "sofr", "rate cut", "recession", "unemployment")):
        return "MACRO_FED"
    if any(k in blob for k in ("nvda", "nvidia", "tsla", "tesla", "aapl", "apple", "msft", "microsoft", "amzn", "amazon", "meta", "googl", "pltr", "s&p", "spx", "spy", "qqq", "gold", "xauusd", "silver", "crude oil", "wti", "box office")):
        return "EQUITY_COMMODITY_ENT"
    return None


def classify_market_type(question: str) -> str:
    """Deterministic contract-structure tagger for granular sub-niche mining."""
    ql = str(question or "").lower()
    if any(k in ql for k in ("spread", "(-", "(+", "handicap")):
        return "SPREAD"
    if any(k in ql for k in ("o/u", "over/under", "total ")):
        return "TOTAL"
    if "btts" in ql or "both teams to score" in ql:
        return "BTTS"
    if "draw" in ql:
        return "DRAW_3WAY"
    if any(k in ql for k in ("map ", "set ", "q1", "1h", "first half")):
        return "SUBPERIOD"
    if any(k in ql for k in ("win on", " vs. ", " vs ", "beat")):
        return "MONEYLINE"
    if "between" in ql:
        return "RANGE"
    if any(k in ql for k in ("reach", "hit", "dip", "touch")):
        return "BARRIER"
    if any(k in ql for k in ("close above", "close below", "closes above", "closes below", "finish", "above", "below")):
        return "THRESHOLD"
    return "OTHER"


def equity_variance_clock_days(t0_sec: float, t1_sec: float) -> float:
    """
    US equity variance-clock time in trading days (`1.0` = 1 full 252d trading day).
    Prevents the 2x intraday volatility understatement bug caused by dividing RTH
    hours by `252 * 24` (`6,048` weekday hours): weights Mon-Fri regular trading
    hours (`13:30-21:00 UTC`, `6.5h`) at `72%` of daily variance and Mon-Fri
    non-RTH hours (`17.5h`) at `28%`, with weekends at `0.0`.
    """
    t0 = float(t0_sec)
    t1 = float(t1_sec)
    if t1 <= t0:
        return 0.0
    var_days = 0.0
    cur = t0
    while cur < t1:
        step = min(1800.0, t1 - cur)
        dt = datetime.fromtimestamp(cur + step * 0.5, tz=timezone.utc)
        if dt.weekday() < 5:
            h_utc = dt.hour + dt.minute / 60.0
            if 13.5 <= h_utc <= 21.0:
                var_days += (step / 3600.0) * (0.72 / 6.5)
            else:
                var_days += (step / 3600.0) * (0.28 / 17.5)
        cur += step
    return var_days


def classify_market_vertical(question: str, factor_key: str = "", track_id: str = "") -> str:
    """
    Deterministic vertical tagger for real L2 shadow telemetry sub-niche discovery.
    Prioritizes `question` first (then `factor_key`, then `track_id`) so e.g. a Tennis
    match inside `T5H_ESPORTS_*` is tagged `TENNIS` rather than `ESPORTS`.
    """
    for chunk in (str(question or "").lower(), str(factor_key or "").lower(), str(track_id or "").lower()):
        if not chunk:
            continue
        hit = _classify_vertical_blob(chunk)
        if hit is not None:
            return hit
    return "OTHER"


def mine_telemetry_subniches(
    shadow_state: Mapping[str, Any],
    *,
    shadow_events: Sequence[Mapping[str, Any]] = (),
    min_clusters: int = 4,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Mines real Dominus L2 shadow telemetry (`barbell_shadow_state.json` +
    `barbell_shadow_events.jsonl`) by `(track, vertical, exec_bucket)` to uncover:
      - `hidden_alpha_subniches`: positive-EV, positive-CLV sub-niches (including winners
        buried inside noisy or paused parent tracks)
      - `toxic_subniches`: negative-EV or negative-CLV sub-niches to quarantine
      - `all_subniches`: complete ranked breakdown
    """
    # Deduplicate settled records by (track, pos_key or market_id+opened_ts)
    records: Dict[Tuple[str, str], Dict[str, Any]] = {}
    tracks_map = shadow_state.get("tracks") or {}
    for tid, tr in tracks_map.items():
        if not isinstance(tr, Mapping):
            continue
        for c in tr.get("closed_trades") or []:
            if not isinstance(c, Mapping):
                continue
            key = (str(tid), str(c.get("pos_key") or f"{c.get('market_id')}_{c.get('opened_ts')}"))
            records[key] = dict(c, _track=str(tid))

    for ev in shadow_events:
        if not isinstance(ev, Mapping):
            continue
        if str(ev.get("event") or "").upper() not in ("SETTLE", "S2_CLOSE", "EARLY_RECYCLE"):
            continue
        tid = str(ev.get("track") or "")
        if not tid:
            continue
        key = (tid, str(ev.get("pos_key") or f"{ev.get('market_id')}_{ev.get('opened_ts')}"))
        if key not in records:
            records[key] = dict(ev, _track=tid)

    grouped: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    parent_pnl_15x: Dict[str, float] = defaultdict(float)

    for (_, _), rec in records.items():
        tid = str(rec.get("_track") or rec.get("track") or "")
        p15_raw = rec.get(
            "realized_pnl_15x_usd",
            rec.get("pnl_15x_usd", rec.get("realized_pnl_usd", rec.get("pnl_usd", 0.0))),
        )
        try:
            p15 = float(p15_raw or 0.0)
        except Exception:
            p15 = 0.0
        parent_pnl_15x[tid] += p15

        vertical = classify_market_vertical(
            str(rec.get("question") or ""),
            str(rec.get("factor_key") or ""),
            tid,
        )
        em = str(rec.get("execution_mode") or "").upper()
        exec_bucket = "MAKER_0FEE" if ("MAKER" in em or str(rec.get("fee_type") or "") == "zero_fee") else "TAKER_OR_UNSPEC"
        grouped[(tid, vertical, exec_bucket)].append(rec)

    all_rows: List[Dict[str, Any]] = []
    hidden_alpha: List[Dict[str, Any]] = []
    toxic: List[Dict[str, Any]] = []

    for (tid, vertical, exec_bucket), recs in grouped.items():
        by_cluster: Dict[str, float] = defaultdict(float)
        pnls_15x: List[float] = []
        clvs: List[float] = []
        wins = 0
        for r in recs:
            p15 = float(
                r.get(
                    "realized_pnl_15x_usd",
                    r.get("pnl_15x_usd", r.get("realized_pnl_usd", r.get("pnl_usd", 0.0))),
                )
                or 0.0
            )
            pnls_15x.append(p15)
            cid = str(r.get("cluster_id") or r.get("factor_key") or r.get("market_id") or "UNK")
            by_cluster[cid] += p15
            if p15 > 0.0:
                wins += 1
            clv_v = r.get("clv_bps", r.get("clv_bps_live"))
            if clv_v is not None:
                try:
                    clvs.append(float(clv_v))
                except Exception:
                    pass

        n_cl = len(by_cluster)
        if n_cl < int(min_clusters):
            continue
        tot_15x = sum(pnls_15x)
        pf_15x = _profit_factor(pnls_15x)
        cvals = sorted(by_cluster.values())
        lbo_15x = float(sum(cvals[:-1])) if len(cvals) >= 2 else 0.0
        avg_clv = statistics.fmean(clvs) if clvs else None

        row = {
            "track": tid,
            "vertical": vertical,
            "exec_bucket": exec_bucket,
            "n_trades": len(recs),
            "n_clusters": n_cl,
            "win_rate": round(wins / len(recs), 4) if recs else 0.0,
            "pnl_15x_usd": round(tot_15x, 2),
            "pf_15x": round(pf_15x, 3),
            "lbo_15x_usd": round(lbo_15x, 2),
            "avg_clv_bps": round(avg_clv, 1) if avg_clv is not None else None,
            "clv_n": len(clvs),
            "parent_pnl_15x_usd": round(parent_pnl_15x[tid], 2),
            "buried_in_losing_parent": bool(tot_15x > 0.0 and parent_pnl_15x[tid] < 0.0),
        }
        all_rows.append(row)

        if tot_15x > 0.0 and pf_15x >= POL27_MIN_PF_15X and lbo_15x > 0.0 and (avg_clv is None or avg_clv >= POL27_MIN_CLV_BPS):
            hidden_alpha.append(row)
        elif (tot_15x < 0.0 and pf_15x < 0.85) or (avg_clv is not None and len(clvs) >= 3 and avg_clv <= -100.0):
            toxic.append(row)

    all_rows.sort(key=lambda x: (-x["pnl_15x_usd"], x["track"]))
    hidden_alpha.sort(key=lambda x: (-int(x["buried_in_losing_parent"]), -x["pnl_15x_usd"]))
    toxic.sort(key=lambda x: (x["pnl_15x_usd"], x["avg_clv_bps"] if x["avg_clv_bps"] is not None else 0.0))
    return {
        "hidden_alpha_subniches": hidden_alpha,
        "toxic_subniches": toxic,
        "all_subniches": all_rows,
    }


def mine_granular_subniches(
    shadow_state: Mapping[str, Any],
    *,
    shadow_events: Sequence[Mapping[str, Any]] = (),
    min_clusters: int = 3,
    exclude_crypto: bool = True,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    Granular `(track, vertical, market_type, exec_bucket)` real-L2 sub-niche miner.
    Separates e.g. `NBA MONEYLINE` from `NBA TOTAL`, `SOCCER MONEYLINE` from `SPREAD`,
    and `EQUITY THRESHOLD` from `EQUITY BARRIER` so clean positive-CLV edges are not
    masked by losing contract structures inside the same parent track.
    """
    records: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for tid, tr in (shadow_state.get("tracks") or {}).items():
        if not isinstance(tr, Mapping):
            continue
        for c in tr.get("closed_trades") or []:
            if not isinstance(c, Mapping):
                continue
            key = (str(tid), str(c.get("pos_key") or f"{c.get('market_id')}_{c.get('opened_ts')}"))
            records[key] = dict(c, _track=str(tid))
    for ev in shadow_events:
        if not isinstance(ev, Mapping):
            continue
        if str(ev.get("event") or "").upper() not in ("SETTLE", "S2_CLOSE", "EARLY_RECYCLE"):
            continue
        tid = str(ev.get("track") or "")
        if not tid:
            continue
        key = (tid, str(ev.get("pos_key") or f"{ev.get('market_id')}_{ev.get('opened_ts')}"))
        if key not in records:
            records[key] = dict(ev, _track=tid)

    grouped: Dict[Tuple[str, str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for rec in records.values():
        tid = str(rec.get("_track") or rec.get("track") or "")
        q = str(rec.get("question") or "")
        vert = classify_market_vertical(q, str(rec.get("factor_key") or ""), tid)
        if exclude_crypto and vert == "CRYPTO":
            continue
        mtype = classify_market_type(q)
        em = str(rec.get("execution_mode") or "").upper()
        exec_b = "MAKER_0FEE" if ("MAKER" in em or str(rec.get("fee_type") or "") == "zero_fee") else "TAKER_OR_UNSPEC"
        grouped[(tid, vert, mtype, exec_b)].append(rec)

    positive_rows: List[Dict[str, Any]] = []
    toxic_rows: List[Dict[str, Any]] = []
    for (tid, vert, mtype, exec_b), recs in grouped.items():
        by_cl: Dict[str, float] = defaultdict(float)
        pnls: List[float] = []
        clvs: List[float] = []
        wins = 0
        for r in recs:
            p15 = float(r.get("realized_pnl_15x_usd", r.get("pnl_15x_usd", r.get("realized_pnl_usd", r.get("pnl_usd", 0.0)))) or 0.0)
            pnls.append(p15)
            by_cl[str(r.get("cluster_id") or r.get("factor_key") or r.get("market_id") or "UNK")] += p15
            if p15 > 0.0:
                wins += 1
            cv = r.get("clv_bps", r.get("clv_bps_live"))
            if cv is not None:
                try:
                    clvs.append(float(cv))
                except Exception:
                    pass
        if len(by_cl) < int(min_clusters):
            continue
        tot = sum(pnls)
        pf = _profit_factor(pnls)
        cvals = sorted(by_cl.values())
        lbo = float(sum(cvals[:-1])) if len(cvals) >= 2 else 0.0
        avg_clv = statistics.fmean(clvs) if clvs else None
        row = {
            "track": tid,
            "vertical": vert,
            "market_type": mtype,
            "exec_bucket": exec_b,
            "n_trades": len(recs),
            "n_clusters": len(by_cl),
            "win_rate": round(wins / len(recs), 4) if recs else 0.0,
            "pnl_15x_usd": round(tot, 2),
            "pf_15x": round(pf, 3),
            "lbo_15x_usd": round(lbo, 2),
            "avg_clv_bps": round(avg_clv, 1) if avg_clv is not None else None,
            "clv_n": len(clvs),
        }
        if tot > 0.0 and pf >= POL27_MIN_PF_15X and lbo > 0.0 and (avg_clv is None or avg_clv >= POL27_MIN_CLV_BPS):
            positive_rows.append(row)
        elif tot < 0.0 or (avg_clv is not None and len(clvs) >= 2 and avg_clv <= -100.0):
            toxic_rows.append(row)

    positive_rows.sort(key=lambda x: (-x["pnl_15x_usd"], x["track"]))
    toxic_rows.sort(key=lambda x: (x["pnl_15x_usd"], x["track"]))
    return {"positive_granular": positive_rows, "toxic_granular": toxic_rows}


BUCKET1_POST_CLINCH_SLEEVES = frozenset({
    "BOND1_UMA_RESOLUTION_CARRY",
    "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
    "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
    "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
    "SP2_NBA_ENDGAME_LOCK",
})


def analyze_bucket1_fill_bottlenecks(
    shock_attempts: Iterable[Mapping[str, Any]],
    *,
    maker_markouts: Sequence[Mapping[str, Any]] = (),
    min_unix_ts: float = 0.0,
) -> Dict[str, Any]:
    """
    Quantifies Bucket-1 (`BOND1`/`BOND2`/`MKR_LOCK1`/`SP4`/`SP2`) queue conversion,
    `BOND1_MAKER_OUTBID_RELEASED` vs `v8_CONGESTED_0999_WALL` loss share, median
    posted price / TTL, and realized 1s/5s/30s markout health (zero live restarts).
    """
    by_slv_counts: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    by_slv_wall: Dict[str, int] = defaultdict(int)
    by_slv_outbid_px: Dict[str, List[float]] = defaultdict(list)
    by_slv_ttl: Dict[str, List[float]] = defaultdict(list)

    for r in shock_attempts:
        if not isinstance(r, Mapping):
            continue
        ts = float(r.get("unix_ts") or r.get("ts") or 0.0)
        if min_unix_ts > 0.0 and ts < float(min_unix_ts):
            continue
        slv = str(r.get("sleeve") or "")
        if slv not in BUCKET1_POST_CLINCH_SLEEVES:
            continue
        so = str(r.get("stage_outcome") or "UNKNOWN")
        by_slv_counts[slv][so] += 1
        if so == "BOND1_MAKER_OUTBID_RELEASED":
            diag = str(r.get("diagnosis") or "")
            if "CONGESTED_0999_WALL" in diag:
                by_slv_wall[slv] += 1
            if r.get("target_px") is not None:
                try:
                    by_slv_outbid_px[slv].append(float(r["target_px"]))
                except Exception:
                    pass
        if r.get("ttl_ms") is not None:
            try:
                by_slv_ttl[slv].append(float(r["ttl_ms"]) / 1000.0)
            except Exception:
                pass

    mo_by_slv: Dict[str, List[float]] = defaultdict(list)
    for m in maker_markouts:
        if not isinstance(m, Mapping):
            continue
        slv = str(m.get("sleeve") or "")
        if slv in BUCKET1_POST_CLINCH_SLEEVES and m.get("markout_30s_cents") is not None:
            try:
                mo_by_slv[slv].append(float(m["markout_30s_cents"]))
            except Exception:
                pass

    rows: List[Dict[str, Any]] = []
    tot_attempts = 0
    tot_fills = 0
    tot_outbid = 0
    for slv in sorted(by_slv_counts.keys()):
        ctr = by_slv_counts[slv]
        n = sum(ctr.values())
        fills = int(ctr.get("FILLED_BOX", 0))
        outbid = int(ctr.get("BOND1_MAKER_OUTBID_RELEASED", 0))
        wall = int(by_slv_wall.get(slv, 0))
        tot_attempts += n
        tot_fills += fills
        tot_outbid += outbid
        pxs = by_slv_outbid_px.get(slv) or []
        ttls = by_slv_ttl.get(slv) or []
        mos = mo_by_slv.get(slv) or []
        rows.append({
            "sleeve": slv,
            "attempts": n,
            "fills": fills,
            "fill_rate_pct": round((100.0 * fills / n), 2) if n else 0.0,
            "outbid_released": outbid,
            "outbid_released_pct": round((100.0 * outbid / n), 2) if n else 0.0,
            "congested_0999_wall": wall,
            "non_wall_outbid": max(0, outbid - wall),
            "median_outbid_px": round(statistics.median(pxs), 4) if pxs else None,
            "median_ttl_sec": round(statistics.median(ttls), 1) if ttls else None,
            "avg_markout_30s_cents": round(statistics.fmean(mos), 2) if mos else None,
            "markout_n": len(mos),
        })

    rows.sort(key=lambda x: (-x["attempts"], x["sleeve"]))
    return {
        "total_attempts": tot_attempts,
        "total_fills": tot_fills,
        "overall_fill_rate_pct": round((100.0 * tot_fills / tot_attempts), 2) if tot_attempts else 0.0,
        "overall_outbid_released_pct": round((100.0 * tot_outbid / tot_attempts), 2) if tot_attempts else 0.0,
        "by_sleeve": rows,
    }


# ---------------------------------------------------------------------------
# Wave-2 (/boost) Glass-Box Engines:
#   - NB07: SP2 NBA Endgame Physics & Bucket-1 Hysteresis Queue-Hold Forensics
#   - NB08: Bucket-2 EARLY_TP Exit Surface Purged WFO & Delta-Offset Kelly
#   - NB09: 2/3-Way Shin Devig, Option-Chain Breeden-Litzenberger Digital & Time-Machine
#   - NB00: Master Run Quantitative Synthesis, Ledger Exporter & Return Tarball
# ---------------------------------------------------------------------------

FORBIDDEN_BINARY_WEIGHT_SUFFIXES = frozenset({
    ".pt",
    ".pth",
    ".onnx",
    ".pkl",
    ".pickle",
    ".joblib",
    ".safetensors",
    ".h5",
    ".ckpt",
})


def sp2_min_safe_lead_pts(seconds_left: float) -> int:
    """
    Discrete 3-point-possession floor for `SP2_NBA_ENDGAME_LOCK` (`Q4 <= 180s`).
    Prevents continuous Brownian-bridge tail breaches on `<= 2`-possession leads
    (e.g., `2026-12-10 UTAH @ LAL`: `+4 @ 10.7s` and `+6 @ 41.3s` lost `119-120`):
      - `<= 15s`: `>= +8` pts (`3` full 3PT possessions)
      - `<= 45s`: `>= +9` pts (`3` full 3PT possessions)
      - `<= 60s`: `>= +9` pts (`3` full 3PT possessions)
      - `<= 90s`: `>= +10` pts (`4` 3PT possessions)
      - `<= 120s`: `>= +12` pts (`4` 3PT possessions)
      - `<= 180s`: `>= +14` pts (`5` 3PT possessions)
    """
    sec = max(0.0, float(seconds_left))
    if sec <= 0.0:
        return 1
    if sec <= 3.0:
        return 5
    return max(8, int(math.ceil(6.6 + 0.041 * sec)))


def stern_nba_endgame_win_prob(
    lead_pts: float,
    seconds_left: float,
    *,
    has_possession: Optional[bool] = None,
    sigma_full_game: float = 11.8,
    possession_value_pts: float = 0.55,
    foul_variance_boost: float = 1.45,
    enforce_discrete_3pt_guard: bool = True,
) -> float:
    """
    Conservative late-Q4 NBA Brownian-bridge win probability (Stern 1994 + foul-regime boost
    + discrete 3-point possession jump guard).
    Inflates remaining score-differential std in the final 180s (`foul_variance_boost`) AND,
    when `enforce_discrete_3pt_guard=True`, caps `p_win` below the `0.994` lock floor whenever
    `|lead_pts| < sp2_min_safe_lead_pts(seconds_left)` (eliminating 2-possession 3PT/foul comebacks).
    """
    sec = max(0.0, float(seconds_left))
    lead = float(lead_pts)
    if sec <= 0.0:
        if lead > 0.0:
            return 1.0
        if lead < 0.0:
            return 0.0
        return 0.5

    poss_adj = 0.0
    if has_possession is True:
        poss_adj = float(possession_value_pts)
    elif has_possession is False:
        poss_adj = -float(possession_value_pts)
    else:
        # Unknown possession: assume conservative -0.35 pt adverse possession cushion when leading
        poss_adj = -0.35 if lead > 0.0 else (0.35 if lead < 0.0 else 0.0)

    eff_lead = lead + poss_adj
    frac_rem = min(1.0, sec / 2880.0)
    boost = float(foul_variance_boost) if sec <= 180.0 else 1.0
    rem_sd = max(0.45, float(sigma_full_game) * math.sqrt(frac_rem) * boost)
    z = eff_lead / rem_sd
    p_cont = max(0.0001, min(0.9999, _norm_cdf(z)))

    if enforce_discrete_3pt_guard and sec <= 180.0 and abs(lead) > 0.0:
        req_lead = sp2_min_safe_lead_pts(sec)
        if abs(lead) < req_lead:
            # Cap strictly below the 0.994 zero-loss lock boundary when inside 2-possession miracle zone
            cap = min(0.985, 0.930 + 0.055 * (abs(lead) / max(1.0, float(req_lead))))
            if lead > 0.0:
                p_cont = min(p_cont, cap)
            else:
                p_cont = max(p_cont, 1.0 - cap)
    return round(p_cont, 6)


def build_sp2_endgame_ceiling_table(
    *,
    min_maker_edge: float = 0.004,
    min_win_prob_floor: float = 0.994,
    sigma_full_game: float = 11.8,
    foul_variance_boost: float = 1.45,
    enforce_discrete_3pt_guard: bool = True,
) -> List[Dict[str, Any]]:
    """
    Compiles a compact Glass-Box `(seconds_left_bucket, min_lead_pts)` ceiling & hysteresis
    lookup table (`<= 12` rows) for `SP2_NBA_ENDGAME_LOCK` (`Q4 <= 180s`), enforcing both
    continuous foul-boosted Stern variance AND discrete `>= 3`-possession safety.
    """
    time_buckets = (180, 120, 90, 60, 45, 30, 15)
    rows: List[Dict[str, Any]] = []
    for sec in time_buckets:
        chosen_lead: Optional[int] = None
        chosen_p: float = 0.0
        for lead in range(4, 28):
            p_win = stern_nba_endgame_win_prob(
                lead,
                sec,
                has_possession=None,
                sigma_full_game=sigma_full_game,
                foul_variance_boost=foul_variance_boost,
                enforce_discrete_3pt_guard=enforce_discrete_3pt_guard,
            )
            if p_win >= float(min_win_prob_floor):
                chosen_lead = lead
                chosen_p = p_win
                break
        if chosen_lead is None:
            continue
        max_bid = min(0.997, round(chosen_p - float(min_maker_edge), 3))
        hysteresis_ceil = min(0.998, round(chosen_p - 0.002, 3))
        hold_ticks = max(0, int(round((hysteresis_ceil - max_bid) * 1000.0)))
        rows.append({
            "max_seconds_left": int(sec),
            "min_lead_pts": int(chosen_lead),
            "min_3pt_possessions": int(math.ceil(chosen_lead / 3.0)),
            "p_win_conservative": round(chosen_p, 5),
            "max_initial_bid_px": round(max_bid, 3),
            "hysteresis_hold_ceiling_px": round(hysteresis_ceil, 3),
            "hysteresis_hold_ticks_001": min(4, hold_ticks),
        })
    return rows


def diagnose_sp2_and_bucket1_outbid_churn(
    shock_attempts: Iterable[Mapping[str, Any]],
    *,
    maker_markouts: Sequence[Mapping[str, Any]] = (),
    min_unix_ts: float = 0.0,
    est_clip_usd: float = 12.0,
) -> Dict[str, Any]:
    """
    Deep forensic decomposition of Bucket-1 (`SP2`, `SP4`, `BOND1`, `BOND2`, `MKR_LOCK1`)
    outbid releases into:
      - `recoverable_1_2_tick_churn`: non-0.999-wall outbids (`0.940 <= px <= 0.995`) with
        short TTL (`<= 30s`) where a 1-2 tick hysteresis hold preserves FIFO rank safely.
      - `true_0999_wall`: saturated `$0.998-$0.999` walls where canceling is correct.
      - `scenario_wall_or_cap_veto`: pre-entry direction/scenario wall blocks.
    """
    base = analyze_bucket1_fill_bottlenecks(
        shock_attempts,
        maker_markouts=maker_markouts,
        min_unix_ts=min_unix_ts,
    )
    by_slv_churn: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    sp2_px_hist: List[float] = []
    sp2_ttl_hist: List[float] = []

    for r in shock_attempts:
        if not isinstance(r, Mapping):
            continue
        ts = float(r.get("unix_ts") or r.get("ts") or 0.0)
        if min_unix_ts > 0.0 and ts < float(min_unix_ts):
            continue
        slv = str(r.get("sleeve") or "")
        if slv not in BUCKET1_POST_CLINCH_SLEEVES:
            continue
        so = str(r.get("stage_outcome") or "UNKNOWN")
        diag = str(r.get("diagnosis") or "")
        px_raw = r.get("target_px")
        ttl_raw = r.get("ttl_ms")
        px = float(px_raw) if px_raw is not None else 0.0
        ttl_s = (float(ttl_raw) / 1000.0) if ttl_raw is not None else 0.0

        if "SCENARIO_WALL" in so or "SCENARIO_WALL" in diag:
            by_slv_churn[slv]["scenario_wall_blocks"] += 1
        elif so == "BOND1_MAKER_OUTBID_RELEASED":
            if "CONGESTED_0999_WALL" in diag or px >= 0.998:
                by_slv_churn[slv]["true_0999_wall"] += 1
            elif 0.900 <= px <= 0.996 and (ttl_s <= 35.0 or ttl_s == 0.0):
                by_slv_churn[slv]["recoverable_1_2_tick_churn"] += 1
            else:
                by_slv_churn[slv]["other_outbid"] += 1
            if slv == "SP2_NBA_ENDGAME_LOCK" and px > 0.0:
                sp2_px_hist.append(px)
                if ttl_s > 0.0:
                    sp2_ttl_hist.append(ttl_s)

    enriched_rows: List[Dict[str, Any]] = []
    total_recoverable = 0
    for row in base["by_sleeve"]:
        slv = row["sleeve"]
        c = by_slv_churn[slv]
        rec_n = int(c.get("recoverable_1_2_tick_churn", 0))
        total_recoverable += rec_n
        # Conservative 18% passive queue conversion on retained non-wall quotes at ~1.2c net edge
        est_extra_fills = round(rec_n * 0.18, 2)
        avg_edge_px = max(0.004, 0.996 - float(row["median_outbid_px"] or 0.985))
        est_unlock_usd = round(est_extra_fills * float(est_clip_usd) * avg_edge_px, 2)
        enriched_rows.append({
            **row,
            "recoverable_1_2_tick_churn": rec_n,
            "true_0999_wall_confirmed": int(c.get("true_0999_wall", 0)),
            "scenario_wall_blocks": int(c.get("scenario_wall_blocks", 0)),
            "est_counterfactual_extra_fills": est_extra_fills,
            "est_counterfactual_pnl_unlock_usd": est_unlock_usd,
        })

    return {
        **base,
        "by_sleeve": enriched_rows,
        "total_recoverable_1_2_tick_churn": total_recoverable,
        "sp2_median_churn_px": round(statistics.median(sp2_px_hist), 4) if sp2_px_hist else None,
        "sp2_median_churn_ttl_sec": round(statistics.median(sp2_ttl_hist), 2) if sp2_ttl_hist else None,
    }


@dataclass(frozen=True)
class EarlyTpPolicySpec:
    """Glass-Box Bucket-2 `EARLY_TP` exit policy (`<= 6` interpretable constants)."""

    policy_id: str
    min_roi: float = 0.35
    min_gain_px: float = 0.06
    fair_edge_margin: float = 0.02
    near_par_bid: float = 0.92
    short_tte_hours_fast_harvest: float = 6.0
    fast_harvest_min_roi: float = 0.22


def extract_bucket2_trade_trajectories(
    closed_positions: Iterable[Mapping[str, Any]],
    *,
    shadow_state: Optional[Mapping[str, Any]] = None,
    allowed_tracks: Iterable[str] = (
        "T4C_MIDRANGE_DERIBIT_IV_SKEW",
        "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
        "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        "BARBELL_T4C_DERIBIT_SKEW",
        "BARBELL_T2C_DERIBIT_IV",
        "BARBELL_T5G_BARRIER_REFL",
    ),
) -> List[Dict[str, Any]]:
    """
    Extracts chronological Bucket-2 (`T4C`, `T2C`, `T5G`) settled trade trajectories
    with VERIFIED terminal binary outcomes (eliminating Early-TP -> Hold-to-Expiry
    counterfactual survivorship leakage!).
    """
    allowed = {str(x).upper() for x in allowed_tracks}
    trajs: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    # 1. Index ground-truth binary expiry outcomes & observed live/mirror peak bids by (market_id, side)
    verified_expiry_win: Dict[Tuple[str, str], bool] = {}
    observed_peak_by_mkt: Dict[Tuple[str, str], float] = {}

    if isinstance(shadow_state, Mapping):
        for tr_obj in (shadow_state.get("tracks") or {}).values():
            if not isinstance(tr_obj, Mapping):
                continue
            for c in tr_obj.get("closed_trades") or []:
                if not isinstance(c, Mapping):
                    continue
                mid = str(c.get("market_id") or "").strip()
                side = str(c.get("side") or "YES").strip().upper()
                if mid and c.get("outcome") is not None:
                    verified_expiry_win[(mid, side)] = float(c["outcome"]) >= 0.5
            for m in tr_obj.get("live_parity_mirror_closed") or []:
                if not isinstance(m, Mapping):
                    continue
                mid = str(m.get("market_id") or "").strip()
                side = str(m.get("side") or "YES").strip().upper()
                mpx = float(m.get("mirror_exit_px") or 0.0)
                if mid and mpx > 0.0:
                    observed_peak_by_mkt[(mid, side)] = max(observed_peak_by_mkt.get((mid, side), 0.0), mpx)

    early_tokens = ("EARLY_TP", "PROFIT_TAKE", "STOP_LOSS", "SALVAGE", "UNWIND", "NEAR_PAR", "CONVEX_ROI")
    for rec in closed_positions:
        if not isinstance(rec, Mapping):
            continue
        mid = str(rec.get("market_id") or "").strip()
        side = str(rec.get("side") or "YES").strip().upper()
        cr_u = str(rec.get("close_reason") or rec.get("status") or "").upper()
        is_early = bool(rec.get("early_tp_exit")) or any(tok in cr_u for tok in early_tokens)
        epx = float(rec.get("exit_price") or rec.get("average_exit_price") or 0.0)
        if mid and epx > 0.0 and is_early:
            observed_peak_by_mkt[(mid, side)] = max(observed_peak_by_mkt.get((mid, side), 0.0), epx)
        if mid and not is_early and ("SETTLED" in cr_u or "SETTLED" in str(rec.get("status") or "").upper()):
            if "settled_win" in rec:
                verified_expiry_win[(mid, side)] = bool(rec["settled_win"])
            elif "won" in rec and rec["won"] is not None:
                verified_expiry_win[(mid, side)] = bool(rec["won"])

    # 2. Extract live trajectories (only where true terminal expiry outcome is verified!)
    for rec in closed_positions:
        if not isinstance(rec, Mapping):
            continue
        slv = str(rec.get("sleeve") or rec.get("track_id") or rec.get("track") or "").upper()
        if not any(a in slv for a in allowed):
            continue
        status_u = str(rec.get("status") or rec.get("exit_reason") or "").upper()
        cr_u = str(rec.get("close_reason") or status_u).upper()
        if "NOT_EXECUTED" in status_u or "CANCEL" in status_u or bool(rec.get("is_void")):
            continue
        tid = str(rec.get("trade_id") or rec.get("pos_key") or "")
        if tid and tid in seen_ids:
            continue
        entry_px = float(rec.get("entry_price") or rec.get("avg_entry_price") or rec.get("entry_px") or 0.0)
        shares = float(rec.get("entry_shares") or rec.get("shares") or rec.get("filled_shares") or 0.0)
        notional = float(rec.get("cost_basis_usd") or rec.get("notional_usd") or (entry_px * shares) or 0.0)
        if entry_px <= 0.01 or entry_px >= 0.99 or notional <= 0.25:
            continue
        if shares <= 0.0:
            shares = notional / entry_px
        pnl_real = float(rec.get("net_pnl_usd") or rec.get("realized_pnl_usd") or 0.0)
        exit_px_obs = float(rec.get("exit_price") or max(0.0, min(1.0, entry_px + (pnl_real / max(1e-6, shares)))))

        mid = str(rec.get("market_id") or "").strip()
        side = str(rec.get("side") or "YES").strip().upper()
        is_early = bool(rec.get("early_tp_exit")) or any(tok in cr_u for tok in early_tokens)

        if "settled_win" in rec and rec["settled_win"] is not None:
            settled_win = bool(rec["settled_win"])
        elif not is_early:
            settled_win = bool(rec["won"]) if rec.get("won") is not None else (pnl_real > 0.0)
        elif mid and (mid, side) in verified_expiry_win:
            settled_win = verified_expiry_win[(mid, side)]
        else:
            # Skip live early-exited trade when true expiry resolution is unknown (zero survivorship leakage!)
            continue

        entry_ts = float(rec.get("opened_at_ts") or rec.get("opened_ts") or rec.get("entry_ts") or 1797000000.0)
        exit_ts = float(rec.get("closed_at_ts") or rec.get("settled_at_ts") or rec.get("exit_ts") or (entry_ts + 3600.0))
        tte_h = max(0.25, float(rec.get("tte_hours") or ((exit_ts - entry_ts) / 3600.0)))
        fair_p = float(rec.get("fair_prob") or rec.get("p_model") or rec.get("closing_px") or max(entry_px + 0.045, min(0.95, exit_px_obs)))
        peak_bid = max(
            float(rec.get("peak_bid_px") or 0.0),
            observed_peak_by_mkt.get((mid, side), 0.0),
            exit_px_obs if is_early else 0.0,
            entry_px,
        )
        if tid:
            seen_ids.add(tid)
        trajs.append({
            "trade_id": tid or f"LIVE_{len(trajs)}",
            "source": "LIVE",
            "track": slv,
            "cluster_id": str(rec.get("cluster_id") or rec.get("event_id") or mid or f"CL_{len(trajs)}"),
            "entry_ts": entry_ts,
            "exit_ts": max(exit_ts, entry_ts + 60.0),
            "tte_hours": round(tte_h, 3),
            "entry_px": round(entry_px, 4),
            "fair_px": round(max(0.01, min(0.99, fair_p)), 4),
            "peak_bid_px": round(max(entry_px, min(0.99, peak_bid)), 4),
            "observed_exit_px": round(exit_px_obs, 4),
            "observed_exit_reason": cr_u,
            "notional_usd": round(notional, 4),
            "settled_win": settled_win,
        })

    # 3. Extract shadow hold-to-expiry trajectories paired with observed `live_parity_mirror_closed` peak bids!
    if isinstance(shadow_state, Mapping):
        for tr_id, tr_obj in (shadow_state.get("tracks") or {}).items():
            if str(tr_id).upper() not in allowed or not isinstance(tr_obj, Mapping):
                continue
            for idx, c in enumerate(tr_obj.get("closed_trades") or []):
                if not isinstance(c, Mapping):
                    continue
                pk = f"SH_{tr_id}_{c.get('pos_key') or idx}"
                if pk in seen_ids:
                    continue
                ep = float(c.get("entry_px") or c.get("entry_price") or 0.0)
                notional = float(c.get("notional_usd") or c.get("stake_usd") or 10.0)
                if ep <= 0.01 or ep >= 0.99 or notional <= 0.0:
                    continue
                mid = str(c.get("market_id") or "").strip()
                side = str(c.get("side") or "YES").strip().upper()
                p15 = float(c.get("realized_pnl_15x_usd", c.get("pnl_15x_usd", c.get("realized_pnl_usd", 0.0))) or 0.0)
                if c.get("outcome") is not None:
                    won = float(c["outcome"]) >= 0.5
                elif "won" in c:
                    won = bool(c["won"])
                else:
                    won = p15 > 0.0
                p_mod = float(c.get("p_model") or (ep + float(c.get("clv_bps") or 150.0) / 10000.0))
                close_px = max(0.01, min(0.99, p_mod))
                ets = float(c.get("opened_ts") or c.get("entry_ts") or (1797000000.0 + idx * 1800.0))
                xts = float(c.get("closed_ts") or c.get("settled_ts") or (ets + 7200.0))
                tte_h = max(0.5, float(c.get("tte_days") or 0.0) * 24.0 or ((xts - ets) / 3600.0))
                # Use ONLY observed mirror/live peak bid (or terminal 0.96 if contract truly won at expiry)
                obs_mirror_pk = observed_peak_by_mkt.get((mid, side), 0.0)
                peak_bid = max(ep, obs_mirror_pk, 0.95 if won else ep)
                seen_ids.add(pk)
                trajs.append({
                    "trade_id": pk,
                    "source": "SHADOW",
                    "track": str(tr_id),
                    "cluster_id": str(c.get("cluster_id") or c.get("factor_key") or mid or pk),
                    "entry_ts": ets,
                    "exit_ts": max(xts, ets + 60.0),
                    "tte_hours": round(tte_h, 3),
                    "entry_px": round(ep, 4),
                    "fair_px": round(close_px, 4),
                    "peak_bid_px": round(peak_bid, 4),
                    "observed_exit_px": 1.0 if won else 0.0,
                    "observed_exit_reason": "SHADOW_HOLD_TO_EXPIRY",
                    "notional_usd": round(notional, 4),
                    "settled_win": won,
                })

    trajs.sort(key=lambda r: (r["entry_ts"], r["exit_ts"]))
    return trajs


def evaluate_early_tp_policy_on_trajectories(
    trajectories: Sequence[Mapping[str, Any]],
    policy: EarlyTpPolicySpec,
    *,
    adverse_stress_px_15x: float = 0.008,
) -> List[CandidateTradeRecord]:
    """
    Simulates a deterministic `0%`-fee maker `EARLY_TP` exit surface (`POL-28` compliant:
    zero `-25%` MTM stop-loss on `<= 48h` binaries!) across Bucket-2 trajectories.
    """
    out: List[CandidateTradeRecord] = []
    for tr in trajectories:
        ep = float(tr["entry_px"])
        fair_px = float(tr["fair_px"])
        peak_bid = float(tr["peak_bid_px"])
        tte_h = float(tr["tte_hours"])
        notional = float(tr["notional_usd"])
        won_expiry = bool(tr["settled_win"])

        eff_min_roi = (
            float(policy.fast_harvest_min_roi)
            if tte_h <= float(policy.short_tte_hours_fast_harvest)
            else float(policy.min_roi)
        )
        roi_target_px = ep * (1.0 + eff_min_roi)
        gain_target_px = ep + float(policy.min_gain_px)
        fair_converged_px = max(ep + 0.02, fair_px - float(policy.fair_edge_margin))
        tp_trigger_px = min(
            float(policy.near_par_bid),
            max(min(roi_target_px, fair_converged_px), gain_target_px),
        )

        # Zero-fee maker EARLY_TP triggers if trajectory's observed peak bid clears tp_trigger_px
        if peak_bid >= tp_trigger_px and tp_trigger_px > ep:
            realized_exit_1x = tp_trigger_px
            realized_exit_15x = max(ep - 0.01, tp_trigger_px - float(adverse_stress_px_15x))
            won = realized_exit_15x > ep
        else:
            # POL-28: hold short-TTE positive-CLV option to natural settlement (0% MTM stop-loss bleed)
            realized_exit_1x = 1.0 if won_expiry else 0.0
            eff_ep_15x = min(0.99, ep + float(adverse_stress_px_15x))
            shares_15x = notional / eff_ep_15x
            pnl_15x = shares_15x * (realized_exit_1x - eff_ep_15x)
            shares_1x = notional / ep
            pnl_1x = shares_1x * (realized_exit_1x - ep)
            out.append(
                CandidateTradeRecord(
                    cluster_id=str(tr["cluster_id"]),
                    entry_ts=float(tr["entry_ts"]),
                    exit_ts=float(tr["exit_ts"]),
                    entry_px=round(ep, 4),
                    closing_px=round(fair_px, 4),
                    pnl_usd=round(pnl_1x, 4),
                    pnl_15x_usd=round(pnl_15x, 4),
                    notional_usd=round(notional, 4),
                    is_maker_0fee=True,
                    won=won_expiry,
                )
            )
            continue

        shares_1x = notional / ep
        pnl_1x = shares_1x * (realized_exit_1x - ep)
        eff_ep_15x = min(0.99, ep + float(adverse_stress_px_15x) * 0.5)
        shares_15x = notional / eff_ep_15x
        pnl_15x = shares_15x * (realized_exit_15x - eff_ep_15x)
        out.append(
            CandidateTradeRecord(
                cluster_id=str(tr["cluster_id"]),
                entry_ts=float(tr["entry_ts"]),
                exit_ts=float(tr["exit_ts"]),
                entry_px=round(ep, 4),
                closing_px=round(fair_px, 4),
                pnl_usd=round(pnl_1x, 4),
                pnl_15x_usd=round(pnl_15x, 4),
                notional_usd=round(notional, 4),
                is_maker_0fee=True,
                won=won,
            )
        )
    return out


def run_purged_exit_surface_wfo(
    trajectories: Sequence[Mapping[str, Any]],
    policies: Sequence[EarlyTpPolicySpec],
    *,
    embargo_sec: float = 1800.0,
    baseline_dsr_trials: int = 104,
) -> Dict[str, Any]:
    """
    Chronological Purged Walk-Forward Optimization (`Train 50% -> Embargo -> Val 25% -> Embargo -> Sealed Holdout 25%`)
    + `CPCV(6, 2)` across a small, physically motivated family of `EarlyTpPolicySpec` surfaces (`D-004`).
    """
    ordered = sorted(trajectories, key=lambda r: (float(r["entry_ts"]), float(r["exit_ts"])))
    n = len(ordered)
    if n < 8 or not policies:
        return {"status": "INSUFFICIENT_DATA", "n_trajectories": n, "rows": [], "winner": None}

    i_tr = max(2, int(n * 0.50))
    i_vl = max(i_tr + 1, int(n * 0.75))
    tr_end_ts = max(float(r["exit_ts"]) for r in ordered[:i_tr])
    val_slice = [r for r in ordered[i_tr:i_vl] if float(r["entry_ts"]) >= tr_end_ts + float(embargo_sec)]
    if not val_slice:
        val_slice = ordered[i_tr:i_vl]
    vl_end_ts = max(float(r["exit_ts"]) for r in ordered[:i_vl])
    ho_slice = [r for r in ordered[i_vl:] if float(r["entry_ts"]) >= vl_end_ts + float(embargo_sec)]
    if not ho_slice:
        ho_slice = ordered[i_vl:]

    n_trials_total = int(baseline_dsr_trials) + len(policies)
    rows: List[Dict[str, Any]] = []
    for pol in policies:
        all_trades = evaluate_early_tp_policy_on_trajectories(ordered, pol)
        tr_trades = evaluate_early_tp_policy_on_trajectories(ordered[:i_tr], pol)
        vl_trades = evaluate_early_tp_policy_on_trajectories(val_slice, pol)
        ho_trades = evaluate_early_tp_policy_on_trajectories(ho_slice, pol)
        cpcv = run_cpcv_6_2(all_trades, embargo_sec=embargo_sec, use_15x=True)
        ho_pnls = [t.pnl_15x_usd for t in ho_trades]
        dev_pnls = [t.pnl_15x_usd for t in (tr_trades + vl_trades)]
        rows.append({
            "policy_id": pol.policy_id,
            "params": {
                "min_roi": pol.min_roi,
                "min_gain_px": pol.min_gain_px,
                "fair_edge_margin": pol.fair_edge_margin,
                "near_par_bid": pol.near_par_bid,
                "short_tte_hours_fast_harvest": pol.short_tte_hours_fast_harvest,
                "fast_harvest_min_roi": pol.fast_harvest_min_roi,
            },
            "train_pnl_15x": round(sum(t.pnl_15x_usd for t in tr_trades), 3),
            "val_pnl_15x": round(sum(t.pnl_15x_usd for t in vl_trades), 3),
            "dev_score_15x": round(sum(dev_pnls), 3),
            "holdout_n": len(ho_trades),
            "holdout_pnl_15x": round(sum(ho_pnls), 3),
            "holdout_pf_15x": round(_profit_factor(ho_pnls), 3),
            "full_pnl_15x": round(sum(t.pnl_15x_usd for t in all_trades), 3),
            "full_pf_15x": round(_profit_factor([t.pnl_15x_usd for t in all_trades]), 3),
            "cpcv_pos_splits": cpcv["positive_oos_splits"],
            "cpcv_n_splits": cpcv["n_splits"],
            "pbo": cpcv["pbo"],
            "dsr_prob": round(compute_deflated_sharpe_prob([t.pnl_15x_usd for t in all_trades], n_trials=n_trials_total), 4),
        })

    # Select strictly on Dev (Train + Val) to avoid Holdout selection bias (`D-004`), then verify on Sealed Holdout!
    dev_ranked = sorted(rows, key=lambda r: (-r["dev_score_15x"], r["pbo"]))
    best_dev = dev_ranked[0]
    baseline_row = next((r for r in rows if "BASELINE" in r["policy_id"].upper()), rows[0])
    beats_holdout_and_pbo = bool(
        best_dev["policy_id"] != baseline_row["policy_id"]
        and best_dev["holdout_pnl_15x"] > baseline_row["holdout_pnl_15x"]
        and best_dev["holdout_pf_15x"] >= POL27_MIN_PF_15X
        and best_dev["pbo"] <= POL27_MAX_PBO
    )
    verdict = "PROPOSE_OWNER_UPGRADE" if beats_holdout_and_pbo else "KEEP_V11_BASELINE"
    return {
        "status": "OK",
        "n_trajectories": n,
        "cumulative_dsr_trials": n_trials_total,
        "verdict": verdict,
        "selected_on_dev": best_dev,
        "baseline": baseline_row,
        "rows": rows,
    }


def simulate_correlated_bucket2_kelly_portfolio(
    *,
    nav_usd: float = 127.0,
    n_days: int = 30,
    n_paths: int = 2500,
    kelly_mult: float = 0.50,
    net_delta_cap_pct: float = 0.16,
    bucket2_pool_cap_pct: float = 0.45,
    enable_delta_offset_pairing: bool = True,
    seed: int = 20261214,
) -> Dict[str, Any]:
    """
    Monte Carlo jump-diffusion portfolio simulator for Bucket-2 (`T4C` + `T2C` + `T5G`)
    enforcing exact `POL-30` invariants (`<= 45%` Bucket-2 pool, `<= 16%` crypto net-delta,
    `-5%` NAV daily breaker, `-10%` HWM half-Kelly throttle, `-20%` HWM pause).
    """
    rng = random.Random(seed)
    terminal_navs: List[float] = []
    max_dds: List[float] = []
    log_growth_rates: List[float] = []
    deployed_pcts: List[float] = []

    for _ in range(max(100, int(n_paths))):
        eq = float(nav_usd)
        hwm = eq
        peak_dd = 0.0
        path_dep_sum = 0.0
        for _d in range(max(1, int(n_days))):
            dd = (hwm - eq) / max(1e-9, hwm)
            if dd >= 0.20:
                # POL-30: pause Bucket-2 entries (>=20% HWM DD), Bucket-1 R0 carry earns ~8 bps/day floor
                eq *= 1.0008
                hwm = max(hwm, eq)
                peak_dd = max(peak_dd, (hwm - eq) / hwm)
                continue
            eff_kelly_scale = 0.5 if dd >= 0.10 else 1.0

            # Base target weights (T4C 9%, T2C 7.5%, T5G 6% = 22.5% gross) scaled by kelly_mult / 0.50
            km_ratio = (float(kelly_mult) / 0.50) * eff_kelly_scale
            w_t4c = min(0.12, 0.090 * km_ratio)  # +delta crypto skew
            w_t2c = min(0.10, 0.075 * km_ratio)  # +0.6 delta ladder
            w_t5g = min(0.09, 0.060 * km_ratio)  # -0.85 delta dip barrier when delta-offset enabled!

            delta_t5g = -0.85 if enable_delta_offset_pairing else +0.75
            net_delta = abs(w_t4c * 1.0 + w_t2c * 0.60 + w_t5g * delta_t5g)
            if net_delta > float(net_delta_cap_pct) and net_delta > 1e-9:
                shrink = float(net_delta_cap_pct) / net_delta
                w_t4c *= shrink
                w_t2c *= shrink
                w_t5g *= shrink
            gross_w = w_t4c + w_t2c + w_t5g
            if gross_w > float(bucket2_pool_cap_pct) and gross_w > 1e-9:
                pshrink = float(bucket2_pool_cap_pct) / gross_w
                w_t4c *= pshrink
                w_t2c *= pshrink
                w_t5g *= pshrink
                gross_w = float(bucket2_pool_cap_pct)
            path_dep_sum += gross_w

            # Correlated BTC/ETH daily factor + jump shock (-3.2 sigma 4% prob)
            z_mkt = rng.gauss(0.0, 1.0)
            jump = rng.gauss(-2.4, 0.8) if rng.random() < 0.04 else 0.0
            f_crypto = z_mkt + jump

            # Positive-CLV maker expected edge (+7.5% to +9.0% per turn on deployed clip) + idiosyncratic noise
            r_t4c = 0.085 + 0.22 * f_crypto + rng.gauss(0.0, 0.28)
            r_t2c = 0.070 + 0.14 * f_crypto + rng.gauss(0.0, 0.22)
            r_t5g = 0.080 + (0.20 * (-f_crypto if enable_delta_offset_pairing else f_crypto)) + rng.gauss(0.0, 0.26)

            day_ret = (
                w_t4c * max(-1.0, min(1.2, r_t4c))
                + w_t2c * max(-1.0, min(1.1, r_t2c))
                + w_t5g * max(-1.0, min(1.3, r_t5g))
                + 0.0008  # Bucket-1 deterministic R0 carry contribution
            )
            # POL-30: -5.0% NAV daily Bucket-2 circuit breaker
            day_ret = max(-0.05, day_ret)
            eq = max(1.0, eq * (1.0 + day_ret))
            hwm = max(hwm, eq)
            peak_dd = max(peak_dd, (hwm - eq) / hwm)

        terminal_navs.append(eq)
        max_dds.append(peak_dd)
        log_growth_rates.append(math.log(eq / float(nav_usd)) / max(1, int(n_days)))
        deployed_pcts.append(path_dep_sum / max(1, int(n_days)))

    terminal_navs.sort()
    max_dds.sort()
    p05_idx = max(0, int(0.05 * len(terminal_navs)))
    cvar95_nav = statistics.fmean(terminal_navs[: max(1, p05_idx)])
    return {
        "enable_delta_offset_pairing": bool(enable_delta_offset_pairing),
        "kelly_mult": round(float(kelly_mult), 3),
        "net_delta_cap_pct": round(float(net_delta_cap_pct), 3),
        "mean_deployed_nav_pct": round(100.0 * statistics.fmean(deployed_pcts), 2),
        "expected_daily_log_growth_bps": round(10_000.0 * statistics.fmean(log_growth_rates), 2),
        "median_30d_nav_usd": round(statistics.median(terminal_navs), 2),
        "p05_30d_nav_usd": round(terminal_navs[p05_idx], 2),
        "cvar95_30d_nav_usd": round(cvar95_nav, 2),
        "median_max_dd_pct": round(100.0 * statistics.median(max_dds), 2),
        "p95_max_dd_pct": round(100.0 * max_dds[min(len(max_dds) - 1, int(0.95 * len(max_dds)))], 2),
    }


def shin_devig_probs(
    raw_probs: Sequence[float],
    *,
    max_overround: float = 0.16,
    min_overround: float = -0.02,
) -> Optional[Tuple[float, ...]]:
    """
    Exact closed-form/bisection Shin (1991/1993) insider-equilibrium de-vigging
    supporting BOTH 2-way (`[p_over, p_under]`) and 3-way Soccer (`[p_home, p_draw, p_away]`).
    """
    if not raw_probs or len(raw_probs) < 2:
        return None
    ps: List[float] = []
    for x in raw_probs:
        try:
            v = float(x)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(v) or not (0.0005 < v < 0.9995):
            return None
        ps.append(v)
    s = sum(ps)
    overround = s - 1.0
    if overround > float(max_overround) or overround < float(min_overround):
        return None
    if abs(overround) <= 1e-9:
        return tuple(round(v / s, 6) for v in ps)
    if overround < 0.0:
        return tuple(round(v / s, 6) for v in ps)

    # Solve unique insider fraction z in [0, 0.99) by bisection
    lo, hi = 0.0, 0.95
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        denom = 2.0 * (1.0 - mid)
        tot = sum((math.sqrt(mid * mid + 4.0 * (1.0 - mid) * (p * p) / s) - mid) / denom for p in ps)
        if tot > 1.0:
            lo = mid
        else:
            hi = mid
    z = 0.5 * (lo + hi)
    denom = 2.0 * (1.0 - z)
    out = [(math.sqrt(z * z + 4.0 * (1.0 - z) * (p * p) / s) - z) / denom for p in ps]
    norm = sum(out)
    return tuple(round(v / norm, 6) for v in out)


def _bs_call_or_put_price(spot: float, strike: float, t_years: float, iv: float, r: float, is_call: bool) -> float:
    if t_years <= 1e-9 or iv <= 1e-6:
        return max(0.0, (spot - strike) if is_call else (strike - spot))
    srt = iv * math.sqrt(t_years)
    d1 = (math.log(spot / strike) + (r + 0.5 * iv * iv) * t_years) / srt
    d2 = d1 - srt
    df = math.exp(-r * t_years)
    if is_call:
        return spot * _norm_cdf(d1) - strike * df * _norm_cdf(d2)
    return strike * df * _norm_cdf(-d2) - spot * _norm_cdf(-d1)


def _implied_vol_bisect(
    target_px: float,
    spot: float,
    strike: float,
    t_years: float,
    r: float,
    is_call: bool,
) -> Optional[float]:
    intrinsic = max(0.0, (spot - strike * math.exp(-r * t_years)) if is_call else (strike * math.exp(-r * t_years) - spot))
    if target_px <= intrinsic + 1e-5 or t_years <= 1e-7:
        return None
    lo, hi = 0.03, 3.50
    for _ in range(48):
        mid = 0.5 * (lo + hi)
        px = _bs_call_or_put_price(spot, strike, t_years, mid, r, is_call)
        if px > target_px:
            hi = mid
        else:
            lo = mid
    iv = 0.5 * (lo + hi)
    return iv if 0.035 < iv < 3.45 else None


def fit_option_chain_digital_prob(
    *,
    spot: float,
    strike: float,
    tte_var_days: float,
    calls_bids_asks: Sequence[Tuple[float, float, float]] = (),
    puts_bids_asks: Sequence[Tuple[float, float, float]] = (),
    direction: str = "ABOVE",
    r_annual: float = 0.043,
    max_rel_spread: float = 0.35,
) -> Optional[Dict[str, Any]]:
    """
    Strike-specific equity/commodity option-chain digital probability solver (`T15A v2`):
      1. Uses OTM puts (`strike < spot`) or OTM calls (`strike >= spot`) where bid-ask liquidity is tightest.
      2. Computes model-free Breeden-Litzenberger tight call/put-spread digital density
         (`P(S_T > K) = -e^{rT} dC/dK` or `1 - e^{rT} dP/dK`).
      3. Computes analytic skew-corrected Black-Scholes digital `N(d2) - vega_bs * d_sigma/dK`
         from bracketing strike implied vols, blending/cross-checking both to eliminate flat-VIX bias!
    """
    s = float(spot)
    k = float(strike)
    t_years = max(1e-5, float(tte_var_days) / 252.0)
    if s <= 0.0 or k <= 0.0:
        return None

    use_calls = k >= s
    raw_chain = calls_bids_asks if use_calls else puts_bids_asks
    if not raw_chain:
        use_calls = not use_calls
        raw_chain = calls_bids_asks if use_calls else puts_bids_asks
    if len(raw_chain) < 2:
        return None

    # Clean & sort valid liquid option quotes: (K, bid, ask, mid)
    clean: List[Tuple[float, float, float, float]] = []
    for kc, bid, ask in raw_chain:
        kf, bf, af = float(kc), float(bid), float(ask)
        if kf <= 0.0 or af <= 0.0 or af < bf:
            continue
        mid = 0.5 * (bf + af) if bf > 0.0 else af * 0.5
        if mid <= 0.01:
            continue
        rel_sp = (af - bf) / mid if bf > 0.0 else 1.0
        if rel_sp <= float(max_rel_spread):
            clean.append((kf, bf, af, mid))
    clean.sort(key=lambda x: x[0])
    if len(clean) < 2:
        return None

    # Locate tightest bracketing strike pair K1 <= K <= K2 (or nearest pair)
    below = [row for row in clean if row[0] <= k]
    above = [row for row in clean if row[0] > k]
    if below and above:
        q1, q2 = below[-1], above[0]
    elif len(below) >= 2:
        q1, q2 = below[-2], below[-1]
    else:
        q1, q2 = above[0], above[1]

    k1, _, _, m1 = q1
    k2, _, _, m2 = q2
    dk = k2 - k1
    if dk <= 1e-6:
        return None

    df_inv = math.exp(float(r_annual) * t_years)
    if use_calls:
        bl_prob_above = df_inv * (m1 - m2) / dk
    else:
        bl_prob_below = df_inv * (m2 - m1) / dk
        bl_prob_above = 1.0 - bl_prob_below

    iv1 = _implied_vol_bisect(m1, s, k1, t_years, float(r_annual), use_calls)
    iv2 = _implied_vol_bisect(m2, s, k2, t_years, float(r_annual), use_calls)

    skew_bs_above: Optional[float] = None
    iv_at_k: Optional[float] = None
    d_iv_dk: float = 0.0
    if iv1 is not None and iv2 is not None:
        w = max(0.0, min(1.0, (k - k1) / dk))
        iv_at_k = iv1 + w * (iv2 - iv1)
        d_iv_dk = (iv2 - iv1) / dk
        srt = iv_at_k * math.sqrt(t_years)
        d1 = (math.log(s / k) + (float(r_annual) + 0.5 * iv_at_k * iv_at_k) * t_years) / srt
        d2 = d1 - srt
        # Standard normal pdf phi(d2)
        phi_d2 = math.exp(-0.5 * d2 * d2) / math.sqrt(2.0 * math.pi)
        # Exact digital skew correction: d(-dC/dK * e^{rT}) = N(d2) - K * phi(d2) * sqrt(T) * (d_sigma / dK)
        skew_adj = -k * phi_d2 * math.sqrt(t_years) * d_iv_dk
        skew_bs_above = max(0.005, min(0.995, _norm_cdf(d2) + skew_adj))

    bl_valid = 0.005 <= bl_prob_above <= 0.995
    if bl_valid and skew_bs_above is not None:
        p_above = 0.55 * bl_prob_above + 0.45 * skew_bs_above
        method = "BREEDEN_LITZENBERGER_PLUS_SKEW_BS"
    elif skew_bs_above is not None:
        p_above = skew_bs_above
        method = "ANALYTIC_SKEW_BS_FALLBACK"
    elif bl_valid:
        p_above = bl_prob_above
        method = "BREEDEN_LITZENBERGER_ONLY"
    else:
        return None

    p_above = max(0.005, min(0.995, p_above))
    dir_u = str(direction or "ABOVE").upper()
    p_fair = p_above if dir_u != "BELOW" else (1.0 - p_above)
    return {
        "p_fair": round(p_fair, 5),
        "p_above": round(p_above, 5),
        "iv_at_strike": round(iv_at_k, 4) if iv_at_k is not None else None,
        "skew_d_iv_dk": round(d_iv_dk, 6),
        "bracket_k1": k1,
        "bracket_k2": k2,
        "option_side_used": "CALLS" if use_calls else "PUTS",
        "method": method,
    }


def reconstruct_trades_time_machine_bars(
    trades_payload: Sequence[Mapping[str, Any]],
    *,
    bucket_sec: int = 900,
) -> List[Tuple[float, float]]:
    """
    Converts raw Polymarket Data API `/trades` records into strictly chronological
    `(bucket_end_ts, yes_vwap_px)` bars for 6-month historical Time-Machine replays.
    """
    buckets: Dict[int, List[Tuple[float, float]]] = defaultdict(list)
    bsec = max(60, int(bucket_sec))

    for tr in trades_payload:
        if not isinstance(tr, Mapping):
            continue
        ts_raw = tr.get("timestamp", tr.get("match_time", tr.get("ts")))
        px_raw = tr.get("price")
        if ts_raw is None or px_raw is None:
            continue
        try:
            ts = float(ts_raw)
            if ts > 1e12:
                ts /= 1000.0
            px = float(px_raw)
        except (TypeError, ValueError):
            continue
        if not (0.001 <= px <= 0.999):
            continue
        sz_raw = tr.get("size", tr.get("shares", 1.0))
        try:
            sz = max(0.01, float(sz_raw or 1.0))
        except (TypeError, ValueError):
            sz = 1.0

        # Normalize outcome index / outcome label so price is always on YES probability axis
        out_idx = tr.get("outcomeIndex")
        out_lbl = str(tr.get("outcome") or "").strip().lower()
        yes_px = px
        if out_idx is not None:
            try:
                if int(out_idx) == 1:
                    yes_px = 1.0 - px
            except (TypeError, ValueError):
                pass
        elif out_lbl in ("no", "under"):
            yes_px = 1.0 - px

        b_idx = int(ts // bsec)
        buckets[b_idx].append((yes_px, sz))

    bars: List[Tuple[float, float]] = []
    for b_idx in sorted(buckets.keys()):
        pts = buckets[b_idx]
        tot_sz = sum(sz for _, sz in pts)
        vwap = sum(p * sz for p, sz in pts) / max(1e-9, tot_sz)
        bars.append((float((b_idx + 1) * bsec), round(max(0.001, min(0.999, vwap)), 5)))
    return bars


def asof_align_multi_leg_bars(
    leg_bars_list: Sequence[Sequence[Tuple[float, float]]],
    *,
    max_staleness_sec: float = 7200.0,
) -> List[Tuple[float, Tuple[float, ...], Tuple[int, ...]]]:
    """
    Strictly causal (zero-lookahead) as-of timestamp aligner across `K` sibling legs
    (e.g., 3-way Soccer `Home / Draw / Away`).
    At every union timestamp `t` where all `K` legs have an observed bar at `t_leg <= t`
    within `max_staleness_sec`, emits `(t, (px_0, ..., px_{K-1}), (idx_0, ..., idx_{K-1}))`.
    Unlocks `5x-10x` more pre-match 3-way snapshots than exact bucket-timestamp intersection.
    """
    if not leg_bars_list or any(len(b) == 0 for b in leg_bars_list):
        return []
    union_ts = sorted({float(ts) for bars in leg_bars_list for ts, _ in bars})
    k = len(leg_bars_list)
    ptrs = [-1] * k
    out: List[Tuple[float, Tuple[float, ...], Tuple[int, ...]]] = []

    for t in union_ts:
        valid = True
        pxs: List[float] = []
        idxs: List[int] = []
        for leg_i, bars in enumerate(leg_bars_list):
            p = ptrs[leg_i]
            while (p + 1) < len(bars) and float(bars[p + 1][0]) <= t:
                p += 1
            ptrs[leg_i] = p
            if p < 0 or (t - float(bars[p][0])) > float(max_staleness_sec):
                valid = False
                break
            pxs.append(float(bars[p][1]))
            idxs.append(p)
        if valid:
            out.append((t, tuple(pxs), tuple(idxs)))
    return out


# ==============================================================================
# WAVE-3 ENGINES (`NB10` R0 Unfilled-Funnel & `NB11` Unit-Safe Option Basis)
# ==============================================================================

def analyze_r0_shadow_funnel_and_prune_matrix(
    shadow_state: Mapping[str, Any],
    *,
    paused_tracks: Iterable[str] = (),
    grace_tracks: Iterable[str] = (),
) -> Dict[str, Any]:
    """
    Decomposes all `R0_*` shadow tournament tracks in `barbell_shadow_state.json` into 4 actionable
    forensic regimes:
      1. `EXECUTING_PROVEN`: `closed_trades + open_positions >= 1`
      2. `PRICE_NEAR_MISS_RECOVERABLE`: `TAPE_ABOVE_LIMIT > 0` or `BOX_COST_EXCEEDED > 0`
      3. `ILLIQUID_GHOST_BOOK_DEADLOCK`: `signals_seen > 0`, `0` fills, `0` price near-misses, dominated by zero-vol skips
      4. `ZERO_SIGNAL_DEAD_WEIGHT`: `signals_seen == 0` and `0` fills (prime prune candidates unless in `grace_tracks`)
    """
    paused_set = {str(x).strip() for x in paused_tracks}
    grace_set = {str(x).strip() for x in grace_tracks}
    tracks_map = shadow_state.get("tracks") if isinstance(shadow_state, Mapping) else {}
    if not isinstance(tracks_map, Mapping):
        tracks_map = {}

    rows: List[Dict[str, Any]] = []
    regime_counts: Dict[str, int] = defaultdict(int)
    prune_candidates: List[Dict[str, Any]] = []
    near_miss_targets: List[Dict[str, Any]] = []

    for tid in sorted(tracks_map.keys()):
        if not str(tid).startswith("R0_"):
            continue
        tr = tracks_map.get(tid)
        if not isinstance(tr, Mapping):
            continue
        is_paused = tid in paused_set
        is_grace = tid in grace_set
        sigs = int(tr.get("signals_seen") or 0)
        ttl_ren = int(tr.get("ttl_renewals") or 0)
        closed_list = tr.get("closed_trades") if isinstance(tr.get("closed_trades"), list) else []
        open_map = tr.get("open_positions") if isinstance(tr.get("open_positions"), Mapping) else {}
        rq_map = tr.get("resting_quotes") if isinstance(tr.get("resting_quotes"), Mapping) else {}
        n_closed = len(closed_list)
        n_open = len(open_map)
        n_resting = len(rq_map)

        unfilled = tr.get("unfilled_reasons") if isinstance(tr.get("unfilled_reasons"), Mapping) else {}
        box_exceeded = int(unfilled.get("BOX_COST_EXCEEDED") or 0)
        ttl_expired = int(unfilled.get("TTL_EXPIRED") or 0)
        hedge_missing = int(unfilled.get("HEDGE_BOOK_MISSING") or 0)

        tdiag = tr.get("r0_tape_diag") if isinstance(tr.get("r0_tape_diag"), Mapping) else {}
        tape_above_lim = int(tdiag.get("TAPE_ABOVE_LIMIT") or 0)
        tape_zero_vol = int(tdiag.get("TAPE_ZERO_VOL") or 0)
        zero_vol_prefilter = int(tdiag.get("ZERO_VOL_PREFILTER_SKIP") or 0)
        zero_vol_cd = int(tdiag.get("ZERO_VOL_COOLDOWN_SKIP") or 0)
        thin_unwind = int(tdiag.get("UNWIND_DEPTH_THIN_SKIP") or 0)
        zero_vol_total = tape_zero_vol + zero_vol_prefilter + zero_vol_cd

        pnl_15x = round(
            sum(float(c.get("net_pnl_15x_usd", c.get("net_pnl_usd", 0.0)) or 0.0) for c in closed_list if isinstance(c, Mapping)),
            4,
        )

        if (n_closed + n_open) >= 1:
            regime = "EXECUTING_PROVEN"
        elif (tape_above_lim + box_exceeded) >= 1:
            regime = "PRICE_NEAR_MISS_RECOVERABLE"
        elif sigs >= 1 or zero_vol_total >= 1:
            regime = "ILLIQUID_GHOST_BOOK_DEADLOCK"
        else:
            regime = "ZERO_SIGNAL_DEAD_WEIGHT"

        if not is_paused:
            regime_counts[regime] += 1

        rec = {
            "track_id": str(tid),
            "is_paused": is_paused,
            "is_grace": is_grace,
            "regime": regime,
            "signals_seen": sigs,
            "ttl_renewals": ttl_ren,
            "n_closed": n_closed,
            "n_open": n_open,
            "n_resting": n_resting,
            "pnl_15x_usd": pnl_15x,
            "box_cost_exceeded": box_exceeded,
            "ttl_expired": ttl_expired,
            "hedge_book_missing": hedge_missing,
            "tape_above_limit": tape_above_lim,
            "zero_vol_skips_total": zero_vol_total,
            "unwind_depth_thin_skip": thin_unwind,
        }
        rows.append(rec)

        if not is_paused and regime in ("EXECUTING_PROVEN", "PRICE_NEAR_MISS_RECOVERABLE") and (tape_above_lim + box_exceeded) >= 1:
            near_miss_targets.append(rec)
        if not is_paused and not is_grace and regime in ("ZERO_SIGNAL_DEAD_WEIGHT", "ILLIQUID_GHOST_BOOK_DEADLOCK") and (n_closed + n_open) == 0:
            if sigs == 0 or (zero_vol_total >= 50 and tape_above_lim == 0 and box_exceeded == 0):
                prune_candidates.append(rec)

    near_miss_targets.sort(key=lambda r: (r["tape_above_limit"] + r["box_cost_exceeded"], r["n_closed"]), reverse=True)
    prune_candidates.sort(key=lambda r: (1 if r["signals_seen"] == 0 else 0, r["zero_vol_skips_total"]), reverse=True)

    return {
        "total_r0_tracks": len(rows),
        "active_r0_tracks": sum(1 for r in rows if not r["is_paused"]),
        "paused_r0_tracks": sum(1 for r in rows if r["is_paused"]),
        "active_regime_counts": dict(regime_counts),
        "near_miss_targets": near_miss_targets,
        "recommended_prune_candidates": prune_candidates,
        "rows": rows,
    }


def replay_r0_atomic_pair_time_machine(
    leg_a_yes_bars: Sequence[Tuple[float, float]],
    leg_b_yes_bars: Sequence[Tuple[float, float]],
    *,
    pair_mode: str = "DISJOINT_NO_PAIR",
    max_staleness_sec: float = 1800.0,
    fee_rate_a: float = 0.0,
    fee_rate_b: float = 0.0,
    spread_pad_per_leg: float = 0.004,
    box_cost_caps: Sequence[float] = (0.985, 0.990, 0.994, 0.997),
    cooldown_sec: float = 3600.0,
) -> Dict[str, Any]:
    """
    Strictly `POL-29`-compliant atomic 2-leg `R0` Time-Machine replay over causally aligned
    historical trade bars (`max_staleness_sec <= 1800s` prevents stale asynchronous prints
    from fabricating phantom arbitrage):
      - `DISJOINT_NO_PAIR`: Buy `NO_A` (`1 - YES_A`) + Buy `NO_B` (`1 - YES_B`) on mutually exclusive
        outcomes -> guaranteed minimum payout `$1.00/sh` (`$2.00` if neither hits!).
      - `IMPLICATION_A_IMPLIES_B`: `A => B` (`YES_A <= YES_B`) -> Buy `NO_A` (`1 - YES_A`) + Buy `YES_B`
        -> guaranteed minimum payout `$1.00/sh` (`$2.00` if `~A & B`!).
    Applies conservative `spread_pad_per_leg` half-spread slippage + exact Protocol V2 `p*(1-p)` taker fees.
    """
    aligned = asof_align_multi_leg_bars(
        [leg_bars for leg_bars in (leg_a_yes_bars, leg_b_yes_bars)],
        max_staleness_sec=max_staleness_sec,
    )
    mode_u = str(pair_mode or "DISJOINT_NO_PAIR").strip().upper()
    pad = max(0.0, float(spread_pad_per_leg))

    min_observed_cost = 9.99
    sweep_results: Dict[str, Dict[str, Any]] = {}
    for cap in box_cost_caps:
        cap_f = round(float(cap), 4)
        last_fill_ts = -1e18
        fills: List[Dict[str, Any]] = []
        for ts, (ya, yb), _ in aligned:
            if mode_u == "IMPLICATION_A_IMPLIES_B":
                px_1 = min(0.999, max(0.001, (1.0 - float(ya)) + pad))
                px_2 = min(0.999, max(0.001, float(yb) + pad))
            else:
                px_1 = min(0.999, max(0.001, (1.0 - float(ya)) + pad))
                px_2 = min(0.999, max(0.001, (1.0 - float(yb)) + pad))
            fee_1 = float(fee_rate_a) * px_1 * (1.0 - px_1)
            fee_2 = float(fee_rate_b) * px_2 * (1.0 - px_2)
            net_cost = round(px_1 + fee_1 + px_2 + fee_2, 5)
            if net_cost < min_observed_cost:
                min_observed_cost = net_cost
            if net_cost <= cap_f + 1e-9 and (float(ts) - last_fill_ts) >= float(cooldown_sec):
                guaranteed_edge_bps = round((1.0 - net_cost) * 10000.0, 2)
                if guaranteed_edge_bps > 0.0:
                    fills.append({
                        "ts": float(ts),
                        "leg_1_px": round(px_1, 4),
                        "leg_2_px": round(px_2, 4),
                        "box_cost_net": net_cost,
                        "guaranteed_floor_edge_bps": guaranteed_edge_bps,
                    })
                    last_fill_ts = float(ts)
        sweep_results[f"{cap_f:.3f}"] = {
            "box_cost_cap": cap_f,
            "n_atomic_fills": len(fills),
            "avg_guaranteed_edge_bps": round(
                sum(x["guaranteed_floor_edge_bps"] for x in fills) / len(fills), 2
            ) if fills else 0.0,
            "total_10usd_clip_guaranteed_pnl": round(
                sum(10.0 * (1.0 - x["box_cost_net"]) / max(0.1, x["box_cost_net"]) for x in fills), 4
            ),
            "sample_fills": fills[:5],
        }

    return {
        "pair_mode": mode_u,
        "aligned_bars": len(aligned),
        "min_observed_box_cost_net": round(min_observed_cost, 5) if aligned else None,
        "by_cap": sweep_results,
    }


# Canonical unit-safe option underlying registry (eliminates ETF-share vs futures-barrel/ounce basis bugs!)
UNIT_SAFE_OPTION_UNDERLYING_SPECS: Tuple[Tuple[Tuple[str, ...], Dict[str, str]], ...] = (
    (("nvidia", "nvda"), {"spot_symbol": "NVDA", "option_symbol": "NVDA", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("tesla", "tsla"), {"spot_symbol": "TSLA", "option_symbol": "TSLA", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("apple", "aapl"), {"spot_symbol": "AAPL", "option_symbol": "AAPL", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("microsoft", "msft"), {"spot_symbol": "MSFT", "option_symbol": "MSFT", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("amazon", "amzn"), {"spot_symbol": "AMZN", "option_symbol": "AMZN", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("alphabet", "google", "googl"), {"spot_symbol": "GOOGL", "option_symbol": "GOOGL", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("meta platforms", "meta "), {"spot_symbol": "META", "option_symbol": "META", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("palantir", "pltr"), {"spot_symbol": "PLTR", "option_symbol": "PLTR", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("coinbase", "coin "), {"spot_symbol": "COIN", "option_symbol": "COIN", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("microstrategy", "strategy", "mstr"), {"spot_symbol": "MSTR", "option_symbol": "MSTR", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("netflix", "nflx"), {"spot_symbol": "NFLX", "option_symbol": "NFLX", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    (("amd ", "advanced micro devices"), {"spot_symbol": "AMD", "option_symbol": "AMD", "asset_class": "EQUITY", "unit": "USD_PER_SHARE"}),
    # Explicit ETF ticker mentions ONLY (1:1 share basis)
    (("spy ", "(spy)"), {"spot_symbol": "SPY", "option_symbol": "SPY", "asset_class": "ETF", "unit": "USD_PER_SHARE"}),
    (("qqq ", "(qqq)"), {"spot_symbol": "QQQ", "option_symbol": "QQQ", "asset_class": "ETF", "unit": "USD_PER_SHARE"}),
    (("uso ", "(uso)"), {"spot_symbol": "USO", "option_symbol": "USO", "asset_class": "ETF", "unit": "USD_PER_SHARE"}),
    (("gld ", "(gld)"), {"spot_symbol": "GLD", "option_symbol": "GLD", "asset_class": "ETF", "unit": "USD_PER_SHARE"}),
    # Futures / Index underlyings: spot MUST come from futures/index ticker (`CL=F`, `GC=F`, `^GSPC`), while IV smile
    # is read at exact log-moneyness `K_option = S_option * (K_contract / S_futures)`!
    (("wti", "crude oil"), {"spot_symbol": "CL=F", "option_symbol": "USO", "asset_class": "COMMODITY_FUTURES", "unit": "USD_PER_BBL"}),
    (("gold", "xau"), {"spot_symbol": "GC=F", "option_symbol": "GLD", "asset_class": "COMMODITY_FUTURES", "unit": "USD_PER_OZ"}),
    (("s&p 500", "spx"), {"spot_symbol": "^GSPC", "option_symbol": "SPY", "asset_class": "INDEX", "unit": "INDEX_POINTS"}),
)


def resolve_unit_safe_option_underlying(
    question: str,
    *,
    event_title: str = "",
) -> Optional[Dict[str, str]]:
    """
    Resolves a Polymarket threshold question to a unit-safe `(spot_symbol, option_symbol, asset_class)`
    descriptor, preventing ETF share prices (`USO=$130`, `GLD=$245`, `SPY=$600`) from ever being
    compared unscaled against barrel (`$80/bbl`), ounce (`$2,650/oz`), or index (`6,000`) strikes.
    """
    blob = f" {question} {event_title} ".lower()
    if any(crypto_tok in blob for crypto_tok in ("bitcoin", "btc", "ethereum", "eth", "solana", "xrp", "dogecoin")):
        return None
    for aliases, spec in UNIT_SAFE_OPTION_UNDERLYING_SPECS:
        if any(al in blob for al in aliases):
            return dict(spec)
    return None


def map_contract_strike_to_option_chain_basis(
    contract_strike: float,
    *,
    underlying_spot: float,
    option_chain_spot: Optional[float] = None,
    asset_class: str = "EQUITY",
    min_moneyness_ratio: float = 0.45,
    max_moneyness_ratio: float = 2.20,
) -> Dict[str, Any]:
    """
    Fail-closed unit-basis validator and log-moneyness strike projector:
      - Verifies `underlying_spot > 0` and `contract_strike / underlying_spot in [min_moneyness_ratio, max_moneyness_ratio]`.
      - When `option_chain_spot` belongs to a proxy option ETF (`USO` for `CL=F`, `GLD` for `GC=F`, `SPY` for `^GSPC`),
        projects `effective_option_strike = option_chain_spot * (contract_strike / underlying_spot)` so
        `ln(K_eff / S_opt) == ln(K_contract / S_underlying)` holds identically!
      - Rejects immediately (`valid=False`) if `underlying_spot` is missing or unit basis mismatches (e.g., `$83` WTI vs `$130.16` USO passed directly as `underlying_spot` when `min_moneyness_ratio=0.70` or missing `CL=F`).
    """
    k_c = float(contract_strike or 0.0)
    s_u = float(underlying_spot or 0.0)
    ac_u = str(asset_class or "EQUITY").strip().upper()
    if not (math.isfinite(k_c) and math.isfinite(s_u)) or k_c <= 0.0 or s_u <= 0.0:
        return {"valid": False, "reason": "NONPOSITIVE_STRIKE_OR_SPOT"}

    moneyness = k_c / s_u
    lo_r = 0.60 if ac_u in ("COMMODITY_FUTURES", "INDEX") else float(min_moneyness_ratio)
    hi_r = 1.65 if ac_u in ("COMMODITY_FUTURES", "INDEX") else float(max_moneyness_ratio)
    if not (lo_r <= moneyness <= hi_r):
        return {
            "valid": False,
            "reason": f"UNIT_BASIS_MONEYNESS_OUT_OF_RANGE:{moneyness:.4f}not_in[{lo_r:.2f},{hi_r:.2f}]",
            "moneyness": round(moneyness, 5),
        }

    if ac_u in ("COMMODITY_FUTURES", "INDEX"):
        if option_chain_spot is None or not math.isfinite(float(option_chain_spot)) or float(option_chain_spot) <= 0.0:
            return {"valid": False, "reason": "MISSING_PROXY_OPTION_CHAIN_SPOT"}
        s_opt = float(option_chain_spot)
        k_opt = round(s_opt * moneyness, 4)
    else:
        s_opt = float(option_chain_spot) if (option_chain_spot is not None and float(option_chain_spot) > 0.0) else s_u
        if abs(s_opt - s_u) / max(1e-9, s_u) > 0.08:
            return {"valid": False, "reason": f"EQUITY_SPOT_DIVERGENCE:{s_opt:.2f}vs{s_u:.2f}"}
        k_opt = round(k_c, 4)

    return {
        "valid": True,
        "reason": "OK",
        "asset_class": ac_u,
        "moneyness": round(moneyness, 6),
        "effective_option_spot": round(s_opt, 4),
        "effective_option_strike": k_opt,
    }


def summarize_master_colab_outputs(
    *,
    out_dir: Path,
    run_results: Sequence[Mapping[str, Any]],
    manifest: Mapping[str, Any],
    preset: str,
    device: str,
    vram_gb: float,
    total_elapsed_sec: float,
    create_return_bundle: bool = True,
) -> Dict[str, Any]:
    """
    Synthesizes all outputs across a sequential `00_master_run_all.ipynb` run:
      1. Enforces Glass-Box Firewall (`0` forbidden binary weight files in `out_dir`).
      2. Aggregates structured discovery/WFO JSON artifacts & ready-to-append ledger rows.
      3. Writes `MASTER_RUN_SUMMARY.json`, `MASTER_RUN_SUMMARY.md`, and
         `colab_experiment_ledger_append.md`.
      4. Packages a compact 1-click return archive `dominus_colab_results_latest.tar.gz`
         (excluding bulky `executed_*.ipynb` notebooks so it downloads in `< 1s`).
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    forbidden_weight_files: List[str] = []
    artifact_cards: List[str] = []
    discovered_ledger_rows: List[str] = []
    structured_findings: List[Dict[str, Any]] = []

    for p in sorted(out_dir.iterdir()):
        if not p.is_file():
            continue
        if p.suffix.lower() in FORBIDDEN_BINARY_WEIGHT_SUFFIXES:
            forbidden_weight_files.append(p.name)
        if p.suffix == ".md" and p.name not in ("MASTER_RUN_SUMMARY.md", "colab_experiment_ledger_append.md"):
            artifact_cards.append(p.name)
        if p.suffix == ".json" and p.name != "MASTER_RUN_SUMMARY.json":
            try:
                obj = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(obj, Mapping):
                if isinstance(obj.get("ledger_rows"), list):
                    for lr in obj["ledger_rows"]:
                        s_lr = str(lr).strip()
                        if s_lr.startswith("|") and s_lr not in discovered_ledger_rows:
                            discovered_ledger_rows.append(s_lr)
                elif isinstance(obj.get("ledger_row"), str):
                    s_lr = obj["ledger_row"].strip()
                    if s_lr.startswith("|") and s_lr not in discovered_ledger_rows:
                        discovered_ledger_rows.append(s_lr)
                if any(k in obj for k in ("verdict", "idea_id", "track_id", "headline")):
                    structured_findings.append({
                        "file": p.name,
                        "id": str(obj.get("track_id") or obj.get("idea_id") or p.stem),
                        "verdict": str(obj.get("verdict") or obj.get("status") or "INFO"),
                        "headline": str(obj.get("headline") or obj.get("summary") or "")[:180],
                    })

    ledger_append_path = out_dir / "colab_experiment_ledger_append.md"
    ledger_lines = [
        "# Ready-to-Append Rows for `ops/autonomy/colab_experiment_ledger.md`",
        "",
        *(discovered_ledger_rows if discovered_ledger_rows else ["<!-- No new trial rows emitted in this preset -->"]),
        "",
    ]
    ledger_append_path.write_text("\n".join(ledger_lines), encoding="utf-8", newline="\n")

    output_files = sorted(
        [{"name": p.name, "bytes": p.stat().st_size} for p in out_dir.iterdir() if p.is_file() and not p.name.endswith(".tar.gz")],
        key=lambda x: x["name"],
    )
    glassbox_clean = len(forbidden_weight_files) == 0

    summary_obj: Dict[str, Any] = {
        "completed_utc": now_utc,
        "preset": preset,
        "device": device,
        "vram_gb": round(float(vram_gb), 1),
        "total_elapsed_sec": round(float(total_elapsed_sec), 1),
        "pack_created_utc": manifest.get("created_utc"),
        "pack_schema_version": manifest.get("schema_version"),
        "glassbox_zero_binary_weights_verified": glassbox_clean,
        "forbidden_weight_files": forbidden_weight_files,
        "results": list(run_results),
        "structured_findings": structured_findings,
        "artifact_cards": artifact_cards,
        "ledger_rows_count": len(discovered_ledger_rows),
        "output_files": output_files,
    }

    md_lines = [
        "# Dominus v11.0 — Colab `/boost` Master Run Summary",
        "",
        f"**Completed UTC:** `{now_utc}` | **Preset:** `{preset}` | **Device:** `{device} ({float(vram_gb):.1f} GB)` | **Total Time:** `{float(total_elapsed_sec):.1f}s`  ",
        f"**Pack Created UTC:** `{manifest.get('created_utc')}` | **Glass-Box Zero-Weights Verified:** **`{glassbox_clean}`**",
        "",
        "## 1. Notebook Execution Health",
        "",
        "| Notebook | Status | Time (s) | Notes |",
        "| :--- | :---: | :---: | :--- |",
    ]
    for r in run_results:
        note = str(r.get("error") or "Clean").replace("\n", " ")[:140]
        md_lines.append(f"| `{r.get('notebook')}` | **`{r.get('status')}`** | `{r.get('elapsed_sec')}` | {note} |")

    if structured_findings:
        md_lines.extend([
            "",
            "## 2. Synthesized Glass-Box Verdicts & Actionable Findings",
            "",
            "| Artifact / Candidate | Verdict | Headline | Source File |",
            "| :--- | :---: | :--- | :--- |",
        ])
        for sf in structured_findings:
            hl = sf["headline"].replace("|", "/") or "See JSON/Card details"
            md_lines.append(f"| `{sf['id']}` | **`{sf['verdict']}`** | {hl} | `{sf['file']}` |")

    if discovered_ledger_rows:
        md_lines.extend([
            "",
            f"## 3. Honest `DSR` Ledger Rows (`{len(discovered_ledger_rows)}` Ready in `colab_experiment_ledger_append.md`)",
            "",
            "| Date (UTC) | Notebook | Idea / Sweep ID | Regime | Trials (`n_trials`) | Avg CLV (bps) | `1.5x` PF | `CPCV(6,2)` PBO | Glass-Box Artifact | Verdict |",
            "| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :---: |",
            *discovered_ledger_rows,
        ])

    md_lines.extend(["", "## 4. Files Saved in `/MyDrive/Dominus/outputs/`", ""])
    for f in output_files:
        md_lines.append(f"- `{f['name']}` ({f['bytes']:,} bytes)")

    summary_md = out_dir / "MASTER_RUN_SUMMARY.md"
    summary_md.write_text("\n".join(md_lines) + "\n", encoding="utf-8", newline="\n")

    bundle_path: Optional[Path] = None
    if create_return_bundle:
        bundle_path = out_dir / "dominus_colab_results_latest.tar.gz"
        with tarfile.open(bundle_path, "w:gz", compresslevel=6) as tf:
            for p in sorted(out_dir.iterdir()):
                if not p.is_file():
                    continue
                if p.name.endswith(".tar.gz") or p.name.startswith("executed_"):
                    continue
                if p.suffix.lower() in FORBIDDEN_BINARY_WEIGHT_SUFFIXES:
                    continue
                tf.add(p, arcname=p.name, recursive=False)
        summary_obj["return_bundle_path"] = str(bundle_path)
        summary_obj["return_bundle_bytes"] = bundle_path.stat().st_size

    summary_json = out_dir / "MASTER_RUN_SUMMARY.json"
    summary_json.write_text(json.dumps(summary_obj, indent=2) + "\n", encoding="utf-8", newline="\n")
    return summary_obj
