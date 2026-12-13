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
from itertools import combinations
import json
import math
from pathlib import Path
import random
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
        "manifest": manifest,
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
    top_k: int = 10,
) -> List[Dict[str, Any]]:
    """
    Ranks active shadow tracks by prune priority so every new Colab-discovered
    shadow candidate honors a strict 1-in / 1-out CPU & RAM slot budget on
    swapless 2-vCPU `kraken-finland` (`D-010`).

    Never proposes pruning Owner-authorized live core tracks or tracks with
    open positions awaiting settlement.
    """
    paused_set = {str(t) for t in paused_tracks}
    protected_set = {str(t) for t in protected_tracks}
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


def classify_market_vertical(question: str, factor_key: str = "", track_id: str = "") -> str:
    """Deterministic vertical tagger for real L2 shadow telemetry sub-niche discovery."""
    blob = f"{question} {factor_key} {track_id}".lower()
    if any(k in blob for k in ("bitcoin", "btc", "ethereum", "eth", "solana", "sol", "xrp", "crypto", "deribit", "doge")):
        return "CRYPTO"
    if any(k in blob for k in ("highest temp", "temperature", "weather", "metar", "kxhigh", "wxstation")):
        return "WEATHER"
    if any(k in blob for k in ("counter-strike", "cs2", "league of legends", "lol:", "dota", "valorant", "esports", "bo3", "map 1")):
        return "ESPORTS"
    if any(k in blob for k in ("tennis", "atp", "wta", "set 1", "sets")):
        return "TENNIS"
    if any(k in blob for k in ("ufc", "mma", "fight", "boxing", "distance")):
        return "COMBAT"
    if any(k in blob for k in ("nba", "lakers", "celtics", "nuggets", "spurs", "rockets", "warriors", "knicks", "mavericks")):
        return "NBA"
    if any(k in blob for k in ("nfl", "chiefs", "eagles", "cowboys", "bills", "ravens", "packers", "49ers", "cfb", "ncaa")):
        return "FOOTBALL"
    if any(k in blob for k in ("nhl", "hockey", "bruins", "rangers", "oilers", "maple leafs")):
        return "NHL"
    if any(k in blob for k in ("soccer", "fc ", "premier league", "champions league", "ucl", "la liga", "serie a", "bundesliga", "btts")):
        return "SOCCER"
    if any(k in blob for k in ("fed ", "fomc", "cpi", "gdp", "inflation", "sofr", "rate cut", "recession", "unemployment")):
        return "MACRO_FED"
    if any(k in blob for k in ("nvda", "nvidia", "tsla", "tesla", "aapl", "apple", "s&p", "spx", "gold", "silver", "crude oil", "wti", "box office")):
        return "EQUITY_COMMODITY_ENT"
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
