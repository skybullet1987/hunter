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
