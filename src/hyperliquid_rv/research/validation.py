"""Zero-leakage, point-in-time statistical validation and locked pre-holdout gates (F-08).

Pure Python 3.12 standard library implementation. Zero third-party scientific
dependencies (numpy, scipy, pandas, statsmodels, sklearn) and zero fcntl.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import itertools
import json
import math
from pathlib import Path
import random
import statistics
from typing import Any, Callable, Mapping, Optional, Sequence

from src.hyperliquid_rv.research.backtest_sim import BacktestTradeRecord


_EULER_GAMMA = 0.5772156649015329
_EPS = 1e-12
_STD_NORM = statistics.NormalDist(mu=0.0, sigma=1.0)


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class ValidationError(ValueError):
    """Base error for validation input or split configuration failures."""


class CriteriaTamperError(ValidationError):
    """Raised when pre-holdout acceptance criteria do not match locked SHA-256."""


class HoldoutSealViolationError(RuntimeError):
    """Raised when a single-shot sealed holdout dataset is evaluated more than once."""


# ---------------------------------------------------------------------------
# Scalar & Distribution Helpers
# ---------------------------------------------------------------------------


def norm_cdf(z: float) -> float:
    """Standard normal cumulative distribution function."""
    val = float(z)
    if not math.isfinite(val):
        return 1.0 if val > 0.0 else (0.0 if val < 0.0 else 0.5)
    clamped = max(-38.0, min(38.0, val))
    return float(_STD_NORM.cdf(clamped))


def norm_inv_cdf(p: float) -> float:
    """Standard normal inverse CDF (probit) clamped away from 0 and 1."""
    prob = float(p)
    if not math.isfinite(prob):
        raise ValidationError(f"Probability must be finite, got {p!r}")
    clamped = max(1e-15, min(1.0 - 1e-15, prob))
    return float(_STD_NORM.inv_cdf(clamped))


def _validate_finite_series(values: Sequence[float], name: str = "series") -> list[float]:
    out: list[float] = []
    for i, raw in enumerate(values):
        val = float(raw)
        if not math.isfinite(val):
            raise ValidationError(f"Non-finite value in {name}[{i}]: {raw!r}")
        out.append(val)
    return out


def sample_moments_skew_kurtosis(values: Sequence[float]) -> tuple[float, float, float, float]:
    """Return (mean, sample_std, skewness, Pearson_kurtosis) using pure stdlib."""
    xs = _validate_finite_series(values, "values")
    n = len(xs)
    if n == 0:
        return (0.0, 0.0, 0.0, 3.0)
    mu = math.fsum(xs) / float(n)
    if n < 2:
        return (mu, 0.0, 0.0, 3.0)
    diffs = [x - mu for x in xs]
    m2 = math.fsum(d * d for d in diffs) / float(n)
    sd_sample = math.sqrt(max(0.0, math.fsum(d * d for d in diffs) / float(n - 1)))
    if m2 <= 1e-18 or sd_sample <= 1e-15:
        return (mu, 0.0, 0.0, 3.0)
    m3 = math.fsum(d * d * d for d in diffs) / float(n)
    m4 = math.fsum(d * d * d * d for d in diffs) / float(n)
    skew = m3 / (m2 ** 1.5)
    kurt = m4 / (m2 * m2)
    return (mu, sd_sample, skew, kurt)


def _per_bar_sharpe(values: Sequence[float]) -> float:
    mu, sd, _, _ = sample_moments_skew_kurtosis(values)
    if sd <= 1e-15:
        return 0.0
    return mu / sd


def _annualized_sharpe(values: Sequence[float], periods_per_year: float = 8760.0) -> float:
    sr = _per_bar_sharpe(values)
    if sr == 0.0:
        return 0.0
    return sr * math.sqrt(max(1.0, float(periods_per_year)))


def _max_drawdown_pct(returns: Sequence[float]) -> float:
    if not returns:
        return 0.0
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in returns:
        equity *= max(0.0, 1.0 + float(r))
        if equity > peak:
            peak = equity
        if peak > 0.0:
            dd = (peak - equity) / peak
            if dd > max_dd:
                max_dd = dd
    return max_dd * 100.0


def expected_max_sharpe_null(n_trials: int, trial_sr_std: float) -> float:
    """Bailey & Lopez de Prado (2014) expected maximum Sharpe under H0."""
    m = max(1, int(n_trials))
    sigma = max(0.0, float(trial_sr_std))
    if m <= 1 or sigma <= 0.0:
        return 0.0
    z1 = norm_inv_cdf(1.0 - 1.0 / float(m))
    z2 = norm_inv_cdf(1.0 - 1.0 / (float(m) * math.e))
    return sigma * ((1.0 - _EULER_GAMMA) * z1 + _EULER_GAMMA * z2)


# ---------------------------------------------------------------------------
# Pre-Holdout Criteria Locking & ValidationReport
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PreHoldoutCriteria:
    """Objective minimum statistical acceptance criteria locked prior to holdout."""

    min_oos_sharpe: float = 0.50
    min_holdout_sharpe: float = 0.25
    min_oos_net_pnl_usd: float = 0.0
    min_holdout_net_pnl_usd: float = 0.0
    max_pbo: float = 0.50
    max_spa_pvalue: float = 0.10
    min_dsr: float = 0.75
    max_bh_fdr_alpha: float = 0.10
    min_incremental_vs_baseline_usd: float = 0.0
    min_oos_bars: int = 30
    min_holdout_trades: int = 2
    min_cost_stress_1_5x_pnl_usd: float = 0.0
    require_survives_1_5x_cost: bool = True
    max_ruin_probability: float = 0.10
    min_param_20pct_profitable_frac: float = 0.50

    def to_dict(self) -> dict[str, Any]:
        return {
            "min_oos_sharpe": float(self.min_oos_sharpe),
            "min_holdout_sharpe": float(self.min_holdout_sharpe),
            "min_oos_net_pnl_usd": float(self.min_oos_net_pnl_usd),
            "min_holdout_net_pnl_usd": float(self.min_holdout_net_pnl_usd),
            "max_pbo": float(self.max_pbo),
            "max_spa_pvalue": float(self.max_spa_pvalue),
            "min_dsr": float(self.min_dsr),
            "max_bh_fdr_alpha": float(self.max_bh_fdr_alpha),
            "min_incremental_vs_baseline_usd": float(self.min_incremental_vs_baseline_usd),
            "min_oos_bars": int(self.min_oos_bars),
            "min_holdout_trades": int(self.min_holdout_trades),
            "min_cost_stress_1_5x_pnl_usd": float(self.min_cost_stress_1_5x_pnl_usd),
            "require_survives_1_5x_cost": bool(self.require_survives_1_5x_cost),
            "max_ruin_probability": float(self.max_ruin_probability),
            "min_param_20pct_profitable_frac": float(self.min_param_20pct_profitable_frac),
        }


AcceptanceCriteria = PreHoldoutCriteria


def default_pre_holdout_criteria() -> dict[str, Any]:
    """Return canonical JSON-serializable default pre-holdout acceptance criteria."""
    return PreHoldoutCriteria().to_dict()


def _criteria_to_dict(criteria: Mapping[str, Any] | PreHoldoutCriteria | None) -> dict[str, Any]:
    if criteria is None:
        return default_pre_holdout_criteria()
    if hasattr(criteria, "to_dict"):
        return dict(criteria.to_dict())  # type: ignore[union-attr]
    return dict(criteria)


def lock_pre_holdout_criteria(criteria: Mapping[str, Any] | PreHoldoutCriteria) -> str:
    """Compute canonical SHA-256 lock hash for pre-holdout acceptance criteria."""
    payload = _criteria_to_dict(criteria)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


hash_criteria = lock_pre_holdout_criteria


def verify_criteria_lock(
    criteria: Mapping[str, Any] | PreHoldoutCriteria,
    locked_hash: str,
) -> bool:
    """Verify criteria match locked SHA-256 hash; raise CriteriaTamperError on mismatch."""
    computed = lock_pre_holdout_criteria(criteria)
    if computed != str(locked_hash):
        raise CriteriaTamperError(
            f"Pre-holdout criteria lock mismatch: expected={locked_hash!r}, got={computed!r}"
        )
    return True


assert_criteria_unchanged = verify_criteria_lock


@dataclass(frozen=True)
class ValidationReport:
    """Authoritative tournament & validation output contract (PROJECT.md § Interface #2)."""

    pre_holdout_criteria_hash: str
    sleeve_metrics: dict[str, dict[str, Any]]
    spa_pvalue: float
    dsr_scores: dict[str, float]
    pbo: float
    holdout_passed: bool
    retained_sleeves: tuple[str, ...]
    criteria: dict[str, Any] = field(default_factory=dict)
    bh_fdr_passed: dict[str, bool] = field(default_factory=dict)
    holm_passed: dict[str, bool] = field(default_factory=dict)
    wfo_summary: dict[str, Any] = field(default_factory=dict)
    cpcv_summary: dict[str, Any] = field(default_factory=dict)
    cost_stress_summary: dict[str, Any] = field(default_factory=dict)
    regime_slices: dict[str, Any] = field(default_factory=dict)
    monte_carlo_summary: dict[str, Any] = field(default_factory=dict)
    bootstrap_ci: dict[str, Any] = field(default_factory=dict)
    parameter_stability: dict[str, Any] = field(default_factory=dict)
    baseline_benchmark_id: str = "baseline_buy_hold_pair"
    holdout_sealed: bool = False
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "pre_holdout_criteria_hash": self.pre_holdout_criteria_hash,
            "sleeve_metrics": self.sleeve_metrics,
            "spa_pvalue": float(self.spa_pvalue),
            "dsr_scores": dict(self.dsr_scores),
            "pbo": float(self.pbo),
            "holdout_passed": bool(self.holdout_passed),
            "retained_sleeves": list(self.retained_sleeves),
            "criteria": dict(self.criteria),
            "bh_fdr_passed": dict(self.bh_fdr_passed),
            "holm_passed": dict(self.holm_passed),
            "wfo_summary": dict(self.wfo_summary),
            "cpcv_summary": dict(self.cpcv_summary),
            "cost_stress_summary": dict(self.cost_stress_summary),
            "regime_slices": dict(self.regime_slices),
            "monte_carlo_summary": dict(self.monte_carlo_summary),
            "bootstrap_ci": dict(self.bootstrap_ci),
            "parameter_stability": dict(self.parameter_stability),
            "baseline_benchmark_id": self.baseline_benchmark_id,
            "holdout_sealed": bool(self.holdout_sealed),
            "notes": list(self.notes),
        }


class HoldoutSeal:
    """Single-shot cryptographic guard preventing criteria tampering or holdout reuse."""

    def __init__(
        self,
        criteria: Mapping[str, Any] | PreHoldoutCriteria | None = None,
        *,
        seal_path: Path | str | None = None,
    ) -> None:
        self._criteria: dict[str, Any] = _criteria_to_dict(criteria)
        self.pre_holdout_criteria_hash: str = lock_pre_holdout_criteria(self._criteria)
        self._seal_path: Path | None = Path(seal_path) if seal_path is not None else None
        self._evaluated: bool = False
        self._evaluation_count: int = 0
        self._report: ValidationReport | None = None

    @property
    def evaluated(self) -> bool:
        return self._evaluated

    @property
    def evaluation_count(self) -> int:
        return self._evaluation_count

    @property
    def criteria(self) -> dict[str, Any]:
        return dict(self._criteria)

    @property
    def report(self) -> ValidationReport | None:
        return self._report

    def verify(
        self,
        criteria: Mapping[str, Any] | PreHoldoutCriteria | None = None,
    ) -> bool:
        target = self._criteria if criteria is None else criteria
        return verify_criteria_lock(target, self.pre_holdout_criteria_hash)

    def evaluate(
        self,
        evaluator: Callable[..., ValidationReport],
        *args: Any,
        criteria: Mapping[str, Any] | PreHoldoutCriteria | None = None,
        **kwargs: Any,
    ) -> ValidationReport:
        if self._evaluated:
            raise HoldoutSealViolationError(
                "HoldoutSeal has already been evaluated; single-shot holdout rule violated."
            )
        self.verify(criteria)
        if self._seal_path is not None and self._seal_path.exists():
            try:
                raw_text = self._seal_path.read_text(encoding="utf-8")
                existing = json.loads(raw_text)
            except (OSError, ValueError) as exc:
                raise HoldoutSealViolationError(
                    f"Corrupt or unreadable HoldoutSeal at {self._seal_path}: {exc}"
                ) from exc
            if not isinstance(existing, dict) or "evaluated" not in existing:
                raise HoldoutSealViolationError(
                    f"Malformed HoldoutSeal schema at {self._seal_path}: expected dict with 'evaluated'"
                )
            if bool(existing.get("evaluated", False)):
                raise HoldoutSealViolationError(
                    f"Persistent HoldoutSeal already evaluated at {self._seal_path}"
                )
            raise HoldoutSealViolationError(
                f"Existing unsealed/invalid HoldoutSeal file at {self._seal_path}; refusing overwrite"
            )
        report = evaluator(*args, **kwargs)
        self._evaluated = True
        self._evaluation_count += 1
        self._report = report
        if self._seal_path is not None:
            self._seal_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "evaluated": True,
                "pre_holdout_criteria_hash": self.pre_holdout_criteria_hash,
                "holdout_passed": bool(report.holdout_passed),
                "retained_sleeves": list(report.retained_sleeves),
            }
            self._seal_path.write_text(
                json.dumps(payload, sort_keys=True, indent=2),
                encoding="utf-8",
            )
        return report


# ---------------------------------------------------------------------------
# Chronological Purged & Embargoed Splits and Walk-Forward Folds
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PurgedThreeWaySplit:
    """Strict chronological Train / Validation / Holdout partition with purge + embargo gaps."""

    n_bars: int
    train_start: int
    train_end: int
    val_start: int
    val_end: int
    holdout_start: int
    holdout_end: int
    purge_bars: int
    embargo_bars: int
    purged_train_val_bars: int
    purged_val_holdout_bars: int


@dataclass(frozen=True, slots=True)
class WfoFold:
    """Single purged and embargoed walk-forward fold."""

    fold_index: int
    train_start: int
    train_end: int
    test_start: int
    test_end: int
    purge_bars: int
    embargo_bars: int
    mode: str = "rolling"


PurgedWfoFold = WfoFold


def make_purged_three_way_split(
    n_bars: int,
    *,
    train_frac: float = 0.55,
    val_frac: float = 0.25,
    purge_bars: int = 6,
    embargo_bars: int = 6,
    max_label_horizon_bars: int = 0,
    min_segment_bars: int = 10,
) -> PurgedThreeWaySplit:
    """Build non-overlapping chronological Train/Val/Holdout indices with purge+embargo gaps."""
    n = int(n_bars)
    p = int(purge_bars)
    e = int(embargo_bars)
    h = int(max_label_horizon_bars)
    min_seg = max(1, int(min_segment_bars))

    if p < 0 or e < 0 or h < 0:
        raise ValidationError(
            f"purge_bars ({p}), embargo_bars ({e}), and max_label_horizon_bars ({h}) must be >= 0"
        )
    if h > 0 and (p < h or (p == 0 and e == 0)):
        raise ValidationError(
            f"Overlapping label horizon ({h}) requires purge_bars >= max_label_horizon_bars (got purge={p}, embargo={e})"
        )
    if not (0.05 <= float(train_frac) <= 0.85):
        raise ValidationError(f"train_frac must be in [0.05, 0.85], got {train_frac}")
    if not (0.05 <= float(val_frac) <= 0.60):
        raise ValidationError(f"val_frac must be in [0.05, 0.60], got {val_frac}")
    if float(train_frac) + float(val_frac) >= 0.95:
        raise ValidationError(
            f"train_frac + val_frac must leave holdout share >= 0.05 (got {train_frac + val_frac})"
        )
    if n < min_seg * 3 + 2 * (p + e):
        raise ValidationError(
            f"Insufficient bars ({n}) for 3-way purged split with purge={p}, embargo={e}, min_seg={min_seg}"
        )

    gap = p + e
    train_start = 0
    train_end = int(n * float(train_frac)) - 1
    val_start = train_end + 1 + gap
    val_end = int(n * (float(train_frac) + float(val_frac))) - 1
    holdout_start = val_end + 1 + gap
    holdout_end = n - 1

    train_len = train_end - train_start + 1
    val_len = val_end - val_start + 1
    holdout_len = holdout_end - holdout_start + 1
    if train_len < min_seg or val_len < min_seg or holdout_len < min_seg:
        raise ValidationError(
            f"Segment too short after purge/embargo: train={train_len}, val={val_len}, holdout={holdout_len}, min={min_seg}"
        )
    if not (train_end < val_start <= val_end < holdout_start <= holdout_end):
        raise ValidationError("Non-monotonic split boundaries produced")

    return PurgedThreeWaySplit(
        n_bars=n,
        train_start=train_start,
        train_end=train_end,
        val_start=val_start,
        val_end=val_end,
        holdout_start=holdout_start,
        holdout_end=holdout_end,
        purge_bars=p,
        embargo_bars=e,
        purged_train_val_bars=gap,
        purged_val_holdout_bars=gap,
    )


build_purged_splits = make_purged_three_way_split


def make_purged_wfo_folds(
    n_bars: int,
    *,
    train_bars: int = 180,
    test_bars: int = 60,
    purge_bars: int = 6,
    embargo_bars: int = 6,
    step_bars: Optional[int] = None,
    expanding: bool = False,
) -> list[WfoFold]:
    """Generate chronological rolling or expanding purged+embargoed walk-forward folds."""
    n = int(n_bars)
    tr_b = int(train_bars)
    te_b = int(test_bars)
    p = int(purge_bars)
    e = int(embargo_bars)
    step = int(step_bars) if step_bars is not None else te_b

    if tr_b < 1 or te_b < 1 or step < 1 or p < 0 or e < 0:
        raise ValidationError(
            f"Invalid WFO params: n_bars={n}, train={tr_b}, test={te_b}, purge={p}, embargo={e}, step={step}"
        )

    gap = p + e
    folds: list[WfoFold] = []
    cursor = tr_b
    fold_idx = 0
    mode = "expanding" if expanding else "rolling"

    while True:
        train_start = 0 if expanding else (cursor - tr_b)
        train_end = cursor - 1
        test_start = train_end + 1 + gap
        test_end = test_start + te_b - 1
        if test_end >= n:
            break
        folds.append(
            WfoFold(
                fold_index=fold_idx,
                train_start=train_start,
                train_end=train_end,
                test_start=test_start,
                test_end=test_end,
                purge_bars=p,
                embargo_bars=e,
                mode=mode,
            )
        )
        fold_idx += 1
        cursor += step

    return folds


def purged_split_trades(
    trades: Sequence[BacktestTradeRecord],
    *,
    train_end_ts_ms: int,
    val_end_ts_ms: int,
    embargo_ms: int = 0,
) -> dict[str, Any]:
    """Chronologically partition trade records while purging boundary-crossing trades."""
    if train_end_ts_ms >= val_end_ts_ms:
        raise ValidationError("train_end_ts_ms must be < val_end_ts_ms")
    emb = max(0, int(embargo_ms))
    train: list[BacktestTradeRecord] = []
    val: list[BacktestTradeRecord] = []
    holdout: list[BacktestTradeRecord] = []
    purged: list[BacktestTradeRecord] = []

    val_floor = int(train_end_ts_ms) + emb
    ho_floor = int(val_end_ts_ms) + emb

    for rec in trades:
        ent = int(rec.entry_ts_ms)
        ex = int(rec.exit_ts_ms)
        if ex <= train_end_ts_ms:
            train.append(rec)
        elif ent > val_floor and ex <= val_end_ts_ms:
            val.append(rec)
        elif ent > ho_floor:
            holdout.append(rec)
        else:
            purged.append(rec)

    return {
        "train": train,
        "val": val,
        "holdout": holdout,
        "purged": purged,
        "counts": {
            "train": len(train),
            "val": len(val),
            "holdout": len(holdout),
            "purged": len(purged),
        },
    }


# ---------------------------------------------------------------------------
# CPCV / PBO, Hansen SPA / White RC, DSR, BH-FDR / Holm-Bonferroni
# ---------------------------------------------------------------------------


def _normalize_ret_matrix(ret_matrix: Mapping[str, Sequence[float]]) -> tuple[list[str], dict[str, list[float]], int]:
    if not ret_matrix:
        return ([], {}, 0)
    names = sorted(str(k) for k in ret_matrix.keys())
    lengths = [len(ret_matrix[k]) for k in names]
    t_len = min(lengths) if lengths else 0
    cleaned = {k: _validate_finite_series(ret_matrix[k][:t_len], name=k) for k in names}
    return (names, cleaned, t_len)


def compute_cpcv_details(
    ret_matrix: Mapping[str, Sequence[float]],
    *,
    n_groups: int = 6,
    k_test_groups: int = 2,
    purge_bars: int = 2,
    embargo_bars: int = 2,
) -> dict[str, Any]:
    """Combinatorial Purged Cross-Validation (CPCV) and Probability of Backtest Overfitting (PBO)."""
    g = int(n_groups)
    k = int(k_test_groups)
    p = int(purge_bars)
    e = int(embargo_bars)
    if g < 3:
        raise ValidationError(f"n_groups must be >= 3, got {g}")
    if not (1 <= k < g):
        raise ValidationError(f"k_test_groups must satisfy 1 <= k < n_groups ({g}), got {k}")
    if p < 0 or e < 0:
        raise ValidationError("purge_bars and embargo_bars must be >= 0")

    names, cleaned, t_len = _normalize_ret_matrix(ret_matrix)
    if not names or t_len < g * 2:
        return {
            "pbo": 1.0,
            "n_combinations": 0,
            "n_groups": g,
            "k_test_groups": k,
            "logits": [],
            "oos_ranks": [],
            "chosen_strategies": [],
        }

    # Partition [0..t_len-1] into g contiguous blocks
    base_size, rem = divmod(t_len, g)
    groups: list[tuple[int, int]] = []
    cursor = 0
    for idx in range(g):
        sz = base_size + (1 if idx < rem else 0)
        groups.append((cursor, cursor + sz - 1))
        cursor += sz

    logits: list[float] = []
    oos_ranks: list[float] = []
    chosen: list[str] = []
    overfit_count = 0
    m = len(names)

    for test_combo in itertools.combinations(range(g), k):
        test_set = set(test_combo)
        test_indices: list[int] = []
        blocked_for_train: set[int] = set()
        for grp_idx in test_combo:
            s_idx, e_idx = groups[grp_idx]
            test_indices.extend(range(s_idx, e_idx + 1))
            for idx in range(max(0, s_idx - p), min(t_len, e_idx + 1 + p + e)):
                blocked_for_train.add(idx)

        train_indices: list[int] = []
        for grp_idx in range(g):
            if grp_idx in test_set:
                continue
            s_idx, e_idx = groups[grp_idx]
            for idx in range(s_idx, e_idx + 1):
                if idx not in blocked_for_train:
                    train_indices.append(idx)

        if len(train_indices) < 2 or len(test_indices) < 2:
            continue

        is_sr: dict[str, float] = {}
        oos_sr: dict[str, float] = {}
        for name in names:
            series = cleaned[name]
            is_sr[name] = _per_bar_sharpe([series[i] for i in train_indices])
            oos_sr[name] = _per_bar_sharpe([series[i] for i in test_indices])

        best_name = max(names, key=lambda nm: (is_sr[nm], nm))
        chosen.append(best_name)

        if m >= 2:
            best_oos = oos_sr[best_name]
            less_count = sum(1 for nm in names if oos_sr[nm] < best_oos - 1e-15)
            tie_count = sum(1 for nm in names if abs(oos_sr[nm] - best_oos) <= 1e-15)
            omega_c = (float(less_count) + 0.5 * float(tie_count + 1)) / float(m + 1)
            omega_c = max(1e-6, min(1.0 - 1e-6, omega_c))
            logit_c = math.log(omega_c / (1.0 - omega_c))
            logits.append(logit_c)
            oos_ranks.append(omega_c)
            if logit_c <= 0.0:
                overfit_count += 1
        else:
            val_oos = oos_sr[best_name]
            is_bad = val_oos <= 0.0
            logits.append(-1.0 if is_bad else 1.0)
            oos_ranks.append(0.25 if is_bad else 0.75)
            if is_bad:
                overfit_count += 1

    n_combos = len(logits)
    pbo = float(overfit_count) / float(n_combos) if n_combos > 0 else 1.0
    return {
        "pbo": max(0.0, min(1.0, pbo)),
        "n_combinations": n_combos,
        "n_groups": g,
        "k_test_groups": k,
        "logits": logits,
        "oos_ranks": oos_ranks,
        "chosen_strategies": chosen,
    }


def compute_cpcv_pbo(
    ret_matrix: Mapping[str, Sequence[float]],
    *,
    n_groups: int = 6,
    k_test_groups: int = 2,
    purge_bars: int = 2,
    embargo_bars: int = 2,
) -> float:
    """Return scalar Probability of Backtest Overfitting (PBO) in [0.0, 1.0]."""
    details = compute_cpcv_details(
        ret_matrix,
        n_groups=n_groups,
        k_test_groups=k_test_groups,
        purge_bars=purge_bars,
        embargo_bars=embargo_bars,
    )
    return float(details["pbo"])


def _hac_long_run_std(diff: Sequence[float], max_lag: int) -> float:
    """Newey-West Bartlett-kernel HAC standard deviation for excess return series."""
    t_len = len(diff)
    if t_len < 2:
        return 0.0
    mu = math.fsum(diff) / float(t_len)
    centered = [x - mu for x in diff]
    gamma0 = math.fsum(c * c for c in centered) / float(t_len)
    var_lr = gamma0
    lag_cap = min(max(0, int(max_lag)), max(0, t_len - 1))
    for lag in range(1, lag_cap + 1):
        weight = 1.0 - float(lag) / float(lag_cap + 1)
        cov = math.fsum(centered[t] * centered[t - lag] for t in range(lag, t_len)) / float(t_len)
        var_lr += 2.0 * weight * cov
    if var_lr <= 0.0:
        var_lr = gamma0
    return math.sqrt(max(0.0, var_lr))


def _stationary_bootstrap_indices(n: int, block_len: int, rng: random.Random) -> list[int]:
    """Politis-Romano stationary bootstrap index path of length n."""
    if n <= 0:
        return []
    p_geom = 1.0 / float(max(1, block_len))
    indices: list[int] = [rng.randrange(n)]
    for _ in range(1, n):
        if rng.random() < p_geom:
            indices.append(rng.randrange(n))
        else:
            indices.append((indices[-1] + 1) % n)
    return indices


def compute_spa_pvalue(
    ret_matrix: Mapping[str, Sequence[float]],
    *,
    benchmark_id: str = "baseline",
    n_boot: int = 500,
    block_len: int = 6,
    seed: int = 42,
    use_hansen_recenter: bool = True,
) -> float:
    """Hansen (2005) Superior Predictive Ability (SPA) or White RC bootstrap p-value."""
    names, cleaned, t_len = _normalize_ret_matrix(ret_matrix)
    if t_len < 2 or not names:
        return 1.0

    bench = cleaned.get(benchmark_id)
    if bench is None:
        bench = [0.0] * t_len
        contenders = list(names)
    else:
        contenders = [nm for nm in names if nm != benchmark_id]

    if not contenders:
        return 1.0

    sqrt_t = math.sqrt(float(t_len))
    lag_cap = min(max(1, int(block_len)), max(1, t_len // 4))
    hansen_thresh_coef = math.sqrt(2.0 * math.log(max(math.e, math.log(max(t_len, 16)))) / float(t_len))

    diffs_by_k: list[list[float]] = []
    d_bars: list[float] = []
    omegas: list[float] = []
    mu_cs: list[float] = []
    t_stats: list[float] = []

    for nm in contenders:
        ser = cleaned[nm]
        d_k = [ser[t] - bench[t] for t in range(t_len)]
        d_bar = math.fsum(d_k) / float(t_len)
        omega = _hac_long_run_std(d_k, lag_cap)
        if omega <= 1e-12:
            if d_bar > 1e-12:
                eff_omega = 1e-9
            else:
                eff_omega = 1.0
                t_val = 0.0
                diffs_by_k.append(d_k)
                d_bars.append(d_bar)
                omegas.append(eff_omega)
                mu_cs.append(0.0 if use_hansen_recenter else d_bar)
                t_stats.append(t_val)
                continue
        else:
            eff_omega = omega
        t_val = sqrt_t * d_bar / eff_omega
        if use_hansen_recenter:
            mu_c = d_bar if d_bar >= -eff_omega * hansen_thresh_coef else 0.0
        else:
            mu_c = d_bar
        diffs_by_k.append(d_k)
        d_bars.append(d_bar)
        omegas.append(eff_omega)
        mu_cs.append(mu_c)
        t_stats.append(t_val)

    t_obs = max(0.0, max(t_stats))
    if t_obs <= 0.0:
        return 1.0

    # If all positive contenders are strictly deterministic (constant excess return)
    if all(w <= 1e-8 for w, db in zip(omegas, d_bars) if db > 0.0):
        return 1.0 / float(max(1, int(n_boot)) + 1)

    b_count = max(10, int(n_boot))
    rng = random.Random(int(seed))
    exceed = 0
    k_len = len(diffs_by_k)

    for _ in range(b_count):
        idx_path = _stationary_bootstrap_indices(t_len, block_len, rng)
        max_b = 0.0
        for j in range(k_len):
            d_k = diffs_by_k[j]
            boot_mean = math.fsum(d_k[i] for i in idx_path) / float(t_len)
            stat_b = sqrt_t * (boot_mean - mu_cs[j]) / omegas[j]
            if stat_b > max_b:
                max_b = stat_b
        if max_b >= t_obs:
            exceed += 1

    return float(1 + exceed) / float(b_count + 1)


def compute_white_rc_pvalue(
    ret_matrix: Mapping[str, Sequence[float]],
    *,
    benchmark_id: str = "baseline",
    n_boot: int = 500,
    block_len: int = 6,
    seed: int = 42,
) -> float:
    """White (2000) Reality Check bootstrap p-value."""
    return compute_spa_pvalue(
        ret_matrix,
        benchmark_id=benchmark_id,
        n_boot=n_boot,
        block_len=block_len,
        seed=seed,
        use_hansen_recenter=False,
    )


def compute_deflated_sharpe(
    sharpe: float,
    n_obs: int,
    n_trials: int = 1,
    *,
    skew: float = 0.0,
    kurtosis: float = 3.0,
    sr_std: Optional[float] = None,
    periods_per_year: float = 365.0,
    is_annualized: bool = True,
) -> float:
    """Bailey & Lopez de Prado (2014) Deflated Sharpe Ratio probability in [0.0, 1.0]."""
    n = int(n_obs)
    if n < 3 or not math.isfinite(float(sharpe)):
        return 0.0
    sk = float(skew) if math.isfinite(float(skew)) else 0.0
    ku = float(kurtosis) if math.isfinite(float(kurtosis)) else 3.0
    sr_obs = float(sharpe) / math.sqrt(max(1.0, float(periods_per_year))) if is_annualized else float(sharpe)
    var_sr = max(
        1e-12,
        (1.0 - sk * sr_obs + 0.25 * (ku - 1.0) * sr_obs * sr_obs) / float(max(1, n - 1)),
    )
    trial_sd = float(sr_std) if sr_std is not None else math.sqrt(1.0 / float(max(1, n - 1)))
    sr_0 = expected_max_sharpe_null(max(1, int(n_trials)), trial_sd)
    z = (sr_obs - sr_0) / math.sqrt(var_sr)
    return norm_cdf(z)


deflated_sharpe_ratio = compute_deflated_sharpe


def compute_deflated_sharpe_ratios(
    ret_matrix: Mapping[str, Sequence[float]],
    *,
    num_trials_m: Optional[int] = None,
    benchmark_sr: float = 0.0,
) -> dict[str, float]:
    """Compute non-annualized Deflated Sharpe Ratios across all sleeves in ret_matrix."""
    names, cleaned, t_len = _normalize_ret_matrix(ret_matrix)
    if not names:
        return {}
    if t_len < 3:
        return {nm: 0.0 for nm in names}

    srs: dict[str, float] = {}
    moments: dict[str, tuple[float, float, float, float]] = {}
    for nm in names:
        mu, sd, sk, ku = sample_moments_skew_kurtosis(cleaned[nm])
        moments[nm] = (mu, sd, sk, ku)
        srs[nm] = (mu / sd) if sd > 1e-15 else (0.0 if abs(mu) <= 1e-15 else (5.0 if mu > 0 else -5.0))

    sr_vals = list(srs.values())
    if len(sr_vals) >= 2:
        sr_mean = math.fsum(sr_vals) / float(len(sr_vals))
        cross_sd = math.sqrt(
            math.fsum((v - sr_mean) ** 2 for v in sr_vals) / float(len(sr_vals) - 1)
        )
    else:
        cross_sd = 0.0
    trial_sd = max(cross_sd, math.sqrt(1.0 / float(max(1, t_len - 1))))
    m_eff = max(1, int(num_trials_m) if num_trials_m is not None else len(names))
    sr_null = max(float(benchmark_sr), expected_max_sharpe_null(m_eff, trial_sd))

    out: dict[str, float] = {}
    for nm in names:
        mu, sd, sk, ku = moments[nm]
        if sd <= 1e-15 and abs(mu) <= 1e-15:
            out[nm] = 0.0
            continue
        sr_hat = srs[nm]
        var_sr = max(
            1e-12,
            (1.0 - sk * sr_hat + 0.25 * (ku - 1.0) * sr_hat * sr_hat) / float(max(1, t_len - 1)),
        )
        out[nm] = norm_cdf((sr_hat - sr_null) / math.sqrt(var_sr))
    return out


def benjamini_hochberg_fdr(
    p_values: Mapping[str, float],
    *,
    alpha: float = 0.05,
    total_trials_m: Optional[int] = None,
    arbitrary_dependence_by: bool = False,
) -> dict[str, dict[str, Any]]:
    """Benjamini-Hochberg (or Benjamini-Yekutieli) FDR step-up control."""
    if not p_values:
        return {}
    m_sub = len(p_values)
    m_eff = max(m_sub, int(total_trials_m) if total_trials_m is not None else m_sub)
    c_m = math.fsum(1.0 / float(i) for i in range(1, m_eff + 1)) if arbitrary_dependence_by else 1.0

    ordered = sorted(
        ((str(k), max(0.0, min(1.0, float(v))) if math.isfinite(float(v)) else 1.0) for k, v in p_values.items()),
        key=lambda kv: (kv[1], kv[0]),
    )

    # Compute BH adjusted q-values monotonically from bottom up
    raw_q: list[float] = []
    for rank_idx, (_, p_val) in enumerate(ordered, start=1):
        raw_q.append(min(1.0, p_val * float(m_eff) * c_m / float(rank_idx)))
    adj_q = list(raw_q)
    for i in range(len(adj_q) - 2, -1, -1):
        adj_q[i] = min(adj_q[i], adj_q[i + 1])

    max_reject_idx = -1
    for idx, (_, p_val) in enumerate(ordered):
        threshold = float(alpha) * float(idx + 1) / (float(m_eff) * c_m)
        if p_val <= threshold + 1e-15:
            max_reject_idx = idx

    out: dict[str, dict[str, Any]] = {}
    for idx, (key, p_val) in enumerate(ordered):
        out[key] = {
            "p_value": p_val,
            "q_value": adj_q[idx],
            "rank": idx + 1,
            "passes_fdr": idx <= max_reject_idx,
        }
    return out


def apply_bh_fdr(
    p_values: Mapping[str, float],
    *,
    alpha: float = 0.05,
    total_trials_m: Optional[int] = None,
) -> dict[str, bool]:
    """Return boolean BH-FDR pass/fail mapping per key."""
    res = benjamini_hochberg_fdr(p_values, alpha=alpha, total_trials_m=total_trials_m)
    return {k: bool(v["passes_fdr"]) for k, v in res.items()}


def holm_bonferroni_correction(
    p_values: Mapping[str, float],
    *,
    alpha: float = 0.05,
    total_trials_m: Optional[int] = None,
) -> dict[str, dict[str, Any]]:
    """Holm-Bonferroni step-down FWER control."""
    if not p_values:
        return {}
    m_sub = len(p_values)
    m_eff = max(m_sub, int(total_trials_m) if total_trials_m is not None else m_sub)

    ordered = sorted(
        ((str(k), max(0.0, min(1.0, float(v))) if math.isfinite(float(v)) else 1.0) for k, v in p_values.items()),
        key=lambda kv: (kv[1], kv[0]),
    )

    adj_p: list[float] = []
    running_max = 0.0
    for idx, (_, p_val) in enumerate(ordered):
        cand = min(1.0, p_val * float(m_eff - idx))
        running_max = max(running_max, cand)
        adj_p.append(running_max)

    rejected_still = True
    out: dict[str, dict[str, Any]] = {}
    for idx, (key, p_val) in enumerate(ordered):
        thresh = float(alpha) / float(max(1, m_eff - idx))
        if rejected_still and p_val <= thresh + 1e-15:
            passed = True
        else:
            rejected_still = False
            passed = False
        out[key] = {
            "p_value": p_val,
            "adjusted_p": adj_p[idx],
            "rank": idx + 1,
            "passes_holm": passed,
        }
    return out


def apply_holm_bonferroni(
    p_values: Mapping[str, float],
    *,
    alpha: float = 0.05,
    total_trials_m: Optional[int] = None,
) -> dict[str, bool]:
    """Return boolean Holm-Bonferroni pass/fail mapping per key."""
    res = holm_bonferroni_correction(p_values, alpha=alpha, total_trials_m=total_trials_m)
    return {k: bool(v["passes_holm"]) for k, v in res.items()}


# ---------------------------------------------------------------------------
# Bootstrap CIs, Monte Carlo Drawdown/Ruin, Cost Stress, Regime Slices & Stability
# ---------------------------------------------------------------------------


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = max(0.0, min(1.0, float(q))) * float(len(sorted_vals) - 1)
    lo = int(math.floor(pos))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = pos - float(lo)
    return float(sorted_vals[lo]) * (1.0 - frac) + float(sorted_vals[hi]) * frac


def block_bootstrap_ci(
    returns: Sequence[float],
    *,
    block_len: int = 6,
    n_boot: int = 2000,
    confidence_level: float = 0.95,
    periods_per_year: float = 8760.0,
    seed: int = 42,
) -> dict[str, Any]:
    """Stationary block bootstrap confidence intervals and one-sided H0: mu<=0 p-value."""
    xs = _validate_finite_series(returns, "returns")
    n = len(xs)
    if n < 2:
        val = xs[0] if n == 1 else 0.0
        return {
            "n_obs": n,
            "mean": val,
            "mean_ci95": [val, val],
            "total_return": val,
            "total_return_ci95": [val, val],
            "sharpe_ci95": [0.0, 0.0],
            "one_sided_p_value": 1.0 if val <= 0.0 else 0.5,
            "se_inflation_vs_iid": 1.0,
        }

    mu, sd, _, _ = sample_moments_skew_kurtosis(xs)
    if sd <= 1e-15:
        p_const = 1.0 / float(max(1, int(n_boot)) + 1) if mu > 1e-15 else 1.0
        tot = mu * float(n)
        return {
            "n_obs": n,
            "mean": mu,
            "mean_ci95": [mu, mu],
            "total_return": tot,
            "total_return_ci95": [tot, tot],
            "sharpe_ci95": [0.0, 0.0],
            "one_sided_p_value": p_const,
            "se_inflation_vs_iid": 1.0,
        }

    b_count = max(50, int(n_boot))
    rng = random.Random(int(seed))
    boot_means: list[float] = []
    boot_totals: list[float] = []
    boot_srs: list[float] = []
    non_pos = 0

    ann_scale = math.sqrt(max(1.0, float(periods_per_year)))
    for _ in range(b_count):
        idxs = _stationary_bootstrap_indices(n, block_len, rng)
        sample = [xs[i] for i in idxs]
        tot = math.fsum(sample)
        b_mu = tot / float(n)
        b_var = math.fsum((v - b_mu) ** 2 for v in sample) / float(n - 1)
        b_sd = math.sqrt(max(0.0, b_var))
        b_sr = (b_mu / b_sd) * ann_scale if b_sd > 1e-15 else 0.0
        boot_means.append(b_mu)
        boot_totals.append(tot)
        boot_srs.append(b_sr)
        if b_mu <= 0.0:
            non_pos += 1

    boot_means.sort()
    boot_totals.sort()
    boot_srs.sort()
    alpha_half = 0.5 * (1.0 - max(0.50, min(0.999, float(confidence_level))))
    boot_mean_mu = math.fsum(boot_means) / float(b_count)
    boot_se = math.sqrt(
        math.fsum((m - boot_mean_mu) ** 2 for m in boot_means) / float(max(1, b_count - 1))
    )
    iid_se = sd / math.sqrt(float(n))
    se_inflation = (boot_se / iid_se) if iid_se > 1e-15 else 1.0

    return {
        "n_obs": n,
        "mean": mu,
        "mean_ci95": [_percentile(boot_means, alpha_half), _percentile(boot_means, 1.0 - alpha_half)],
        "total_return": math.fsum(xs),
        "total_return_ci95": [_percentile(boot_totals, alpha_half), _percentile(boot_totals, 1.0 - alpha_half)],
        "sharpe_ci95": [_percentile(boot_srs, alpha_half), _percentile(boot_srs, 1.0 - alpha_half)],
        "one_sided_p_value": float(1 + non_pos) / float(b_count + 1),
        "se_inflation_vs_iid": se_inflation,
    }


def cluster_bootstrap_ci(
    trades: Sequence[BacktestTradeRecord],
    *,
    n_boot: int = 2000,
    confidence_level: float = 0.95,
    seed: int = 42,
) -> dict[str, Any]:
    """Cluster bootstrap CIs grouped by (pair_id, UTC day) to handle intra-day correlation."""
    n_tr = len(trades)
    if n_tr == 0:
        return {
            "n_trades": 0,
            "n_clusters": 0,
            "mean_net_pnl_usd": 0.0,
            "total_net_pnl_usd": 0.0,
            "mean_ci95_usd": [0.0, 0.0],
            "total_ci95_usd": [0.0, 0.0],
            "one_sided_p_value": 1.0,
        }

    clusters_map: dict[tuple[str, str], list[float]] = defaultdict(list)
    all_pnls: list[float] = []
    for rec in trades:
        day_str = datetime.fromtimestamp(int(rec.entry_ts_ms) / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
        pnl = float(rec.net_pnl_usd)
        clusters_map[(str(rec.pair_id), day_str)].append(pnl)
        all_pnls.append(pnl)

    cluster_keys = sorted(clusters_map.keys())
    c_len = len(cluster_keys)
    total_pnl = math.fsum(all_pnls)
    mean_pnl = total_pnl / float(n_tr)

    if c_len < 2:
        p_val = 1.0 / float(max(1, int(n_boot)) + 1) if mean_pnl > 0.0 else 1.0
        return {
            "n_trades": n_tr,
            "n_clusters": c_len,
            "mean_net_pnl_usd": mean_pnl,
            "total_net_pnl_usd": total_pnl,
            "mean_ci95_usd": [mean_pnl, mean_pnl],
            "total_ci95_usd": [total_pnl, total_pnl],
            "one_sided_p_value": p_val,
        }

    b_count = max(50, int(n_boot))
    rng = random.Random(int(seed))
    cluster_lists = [clusters_map[k] for k in cluster_keys]
    boot_means: list[float] = []
    boot_totals: list[float] = []
    non_pos = 0

    for _ in range(b_count):
        tot = 0.0
        cnt = 0
        for _ in range(c_len):
            grp = cluster_lists[rng.randrange(c_len)]
            tot += math.fsum(grp)
            cnt += len(grp)
        b_mean = tot / float(max(1, cnt))
        boot_means.append(b_mean)
        boot_totals.append(tot)
        if b_mean <= 0.0:
            non_pos += 1

    boot_means.sort()
    boot_totals.sort()
    alpha_half = 0.5 * (1.0 - max(0.50, min(0.999, float(confidence_level))))
    return {
        "n_trades": n_tr,
        "n_clusters": c_len,
        "mean_net_pnl_usd": mean_pnl,
        "total_net_pnl_usd": total_pnl,
        "mean_ci95_usd": [_percentile(boot_means, alpha_half), _percentile(boot_means, 1.0 - alpha_half)],
        "total_ci95_usd": [_percentile(boot_totals, alpha_half), _percentile(boot_totals, 1.0 - alpha_half)],
        "one_sided_p_value": float(1 + non_pos) / float(b_count + 1),
    }


def monte_carlo_drawdown_ruin(
    pnls_or_returns: Sequence[float],
    *,
    initial_capital_usd: float = 1000.0,
    ruin_drawdown_frac: float = 0.50,
    n_sims: int = 2000,
    is_pct_returns: bool = False,
    seed: int = 42,
) -> dict[str, Any]:
    """Monte Carlo path permutation / resampling for drawdown distribution and ruin probability."""
    xs = _validate_finite_series(pnls_or_returns, "pnls_or_returns")
    init_cap = max(1e-6, float(initial_capital_usd))
    ruin_floor = init_cap * (1.0 - max(0.01, min(0.99, float(ruin_drawdown_frac))))
    n = len(xs)
    if n == 0:
        return {
            "n_obs": 0,
            "initial_capital_usd": init_cap,
            "ruin_probability": 0.0,
            "median_terminal_usd": init_cap,
            "p05_terminal_usd": init_cap,
            "median_max_drawdown_pct": 0.0,
            "p95_max_drawdown_pct": 0.0,
            "cvar_95_drawdown_pct": 0.0,
            "max_drawdown_usd": 0.0,
        }

    sims = max(50, int(n_sims))
    rng = random.Random(int(seed))
    max_dds_pct: list[float] = []
    max_dds_usd: list[float] = []
    terminals: list[float] = []
    ruin_count = 0

    for _ in range(sims):
        eq = init_cap
        peak = init_cap
        max_dd_pct = 0.0
        max_dd_usd = 0.0
        ruined = False
        for _ in range(n):
            step = xs[rng.randrange(n)]
            if is_pct_returns:
                eq = max(0.0, eq * (1.0 + step))
            else:
                eq = max(0.0, eq + step)
            if eq > peak:
                peak = eq
            dd_usd = peak - eq
            dd_pct = (dd_usd / peak * 100.0) if peak > 0.0 else 0.0
            if dd_usd > max_dd_usd:
                max_dd_usd = dd_usd
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct
            if eq <= ruin_floor:
                ruined = True
        if ruined:
            ruin_count += 1
        max_dds_pct.append(max_dd_pct)
        max_dds_usd.append(max_dd_usd)
        terminals.append(eq)

    max_dds_pct.sort()
    max_dds_usd.sort()
    terminals.sort()
    tail_start = int(0.95 * float(sims))
    tail_dds = max_dds_pct[tail_start:] or [max_dds_pct[-1]]
    cvar_95 = math.fsum(tail_dds) / float(len(tail_dds))

    return {
        "n_obs": n,
        "initial_capital_usd": init_cap,
        "ruin_probability": float(ruin_count) / float(sims),
        "median_terminal_usd": _percentile(terminals, 0.50),
        "p05_terminal_usd": _percentile(terminals, 0.05),
        "median_max_drawdown_pct": _percentile(max_dds_pct, 0.50),
        "p95_max_drawdown_pct": _percentile(max_dds_pct, 0.95),
        "cvar_95_drawdown_pct": cvar_95,
        "max_drawdown_usd": _percentile(max_dds_usd, 0.95),
    }


def evaluate_cost_stress(
    trades: Sequence[BacktestTradeRecord],
    *,
    multipliers: Sequence[float] = (1.0, 1.5, 2.0, 3.0),
) -> dict[str, Any]:
    """Evaluate Hyperliquid cost stress preserving net(m) = gross + funding - m*(fee + slippage)."""
    gross_sum = math.fsum(float(t.gross_pnl_usd) for t in trades)
    funding_sum = math.fsum(float(t.funding_usd) for t in trades)
    fee_sum = math.fsum(float(t.fee_usd) for t in trades)
    slip_sum = math.fsum(float(t.slippage_usd) for t in trades)
    notional_sum = math.fsum(float(t.notional_usd) for t in trades)
    cost_base = fee_sum + slip_sum
    base_net = gross_sum + funding_sum - cost_base

    stress_grid: dict[str, float] = {}
    for m in multipliers:
        mult = float(m)
        stress_grid[f"{mult:.1f}x"] = gross_sum + funding_sum - mult * cost_base

    if cost_base > 1e-12:
        be_mult = (gross_sum + funding_sum) / cost_base
    else:
        be_mult = float("inf") if (gross_sum + funding_sum) > 0.0 else 0.0

    be_extra_bps = (
        ((gross_sum + funding_sum - cost_base) / max(1e-9, notional_sum)) * 10_000.0
        if notional_sum > 0.0
        else 0.0
    )

    net_1_5x = gross_sum + funding_sum - 1.5 * cost_base
    net_2_0x = gross_sum + funding_sum - 2.0 * cost_base
    net_3_0x = gross_sum + funding_sum - 3.0 * cost_base

    return {
        "n_trades": len(trades),
        "gross_pnl_usd": gross_sum,
        "funding_usd": funding_sum,
        "fee_usd": fee_sum,
        "slippage_usd": slip_sum,
        "net_1_0x_usd": base_net,
        "net_1_5x_usd": net_1_5x,
        "net_2_0x_usd": net_2_0x,
        "net_3_0x_usd": net_3_0x,
        "stress_grid": stress_grid,
        "breakeven_cost_multiplier": be_mult if math.isfinite(be_mult) else 999.0,
        "breakeven_extra_slippage_bps": be_extra_bps,
        "survives_1_5x_cost": net_1_5x > 0.0,
        "survives_2_0x_cost": net_2_0x > 0.0,
    }


def evaluate_regime_slices(
    records: Sequence[BacktestTradeRecord],
    regime_snapshots_or_labels: Sequence[Any],
    bar_timestamps_ms: Optional[Sequence[int]] = None,
) -> dict[str, dict[str, Any]]:
    """Attribute BacktestTradeRecords causally to their entry-time regime label."""
    if not records:
        return {}

    ts_list: list[int] = []
    labels: list[str] = []
    for item in regime_snapshots_or_labels:
        if hasattr(item, "regime_label"):
            labels.append(str(getattr(item, "regime_label")))
            if hasattr(item, "ts_ms"):
                ts_list.append(int(getattr(item, "ts_ms")))
        else:
            labels.append(str(item))

    if bar_timestamps_ms is not None:
        ts_list = [int(t) for t in bar_timestamps_ms]

    grouped: dict[str, list[BacktestTradeRecord]] = defaultdict(list)
    for rec in records:
        if ts_list and len(ts_list) == len(labels):
            idx = bisect_right(ts_list, int(rec.entry_ts_ms)) - 1
            idx = max(0, min(len(labels) - 1, idx))
            lbl = labels[idx]
        elif labels:
            lbl = labels[0]
        else:
            lbl = "UNKNOWN"
        grouped[lbl].append(rec)

    out: dict[str, dict[str, Any]] = {}
    for lbl in sorted(grouped.keys()):
        trs = grouped[lbl]
        wins = sum(1 for t in trs if t.net_pnl_usd > 0.0)
        net = math.fsum(float(t.net_pnl_usd) for t in trs)
        gross = math.fsum(float(t.gross_pnl_usd) for t in trs)
        fees = math.fsum(float(t.fee_usd) for t in trs)
        fund = math.fsum(float(t.funding_usd) for t in trs)
        slip = math.fsum(float(t.slippage_usd) for t in trs)
        out[lbl] = {
            "n_trades": len(trs),
            "win_rate": float(wins) / float(len(trs)),
            "gross_pnl_usd": gross,
            "fee_usd": fees,
            "funding_usd": fund,
            "slippage_usd": slip,
            "net_pnl_usd": net,
        }
    return out


def evaluate_parameter_stability(
    base_params: Mapping[str, float],
    evaluator_fn: Callable[[dict[str, float]], Sequence[float] | Sequence[BacktestTradeRecord]],
    *,
    perturbation_pcts: Sequence[float] = (-0.50, -0.20, 0.20, 0.50),
) -> dict[str, Any]:
    """Perturb continuous parameters by ±20% / ±50% to detect spike overfitting."""
    def _score(res: Sequence[float] | Sequence[BacktestTradeRecord]) -> float:
        if not res:
            return 0.0
        first = res[0]
        if hasattr(first, "net_pnl_usd"):
            return math.fsum(float(getattr(r, "net_pnl_usd")) for r in res)
        return math.fsum(float(r) for r in res)

    base_dict = {str(k): float(v) for k, v in base_params.items()}
    base_score = _score(evaluator_fn(dict(base_dict)))

    near_scores: list[float] = []
    all_scores: list[float] = []
    details: dict[str, dict[str, float]] = {}

    for pname in sorted(base_dict.keys()):
        pval = base_dict[pname]
        p_map: dict[str, float] = {}
        for pct in perturbation_pcts:
            cand = dict(base_dict)
            cand[pname] = pval * (1.0 + float(pct))
            sc = _score(evaluator_fn(cand))
            p_map[f"{pct:+.0%}"] = sc
            all_scores.append(sc)
            if abs(float(pct)) <= 0.25:
                near_scores.append(sc)
        details[pname] = p_map

    prof_20 = (
        float(sum(1 for s in near_scores if s > 0.0)) / float(len(near_scores))
        if near_scores
        else (1.0 if base_score > 0.0 else 0.0)
    )
    prof_all = (
        float(sum(1 for s in all_scores if s > 0.0)) / float(len(all_scores))
        if all_scores
        else (1.0 if base_score > 0.0 else 0.0)
    )
    worst_near = min(near_scores) if near_scores else base_score
    cliff_ratio = (
        (worst_near - base_score) / abs(base_score)
        if abs(base_score) > 1e-12
        else 0.0
    )
    is_spike_overfit = (prof_20 < 0.50) or (cliff_ratio < -0.75)

    return {
        "base_score": base_score,
        "profitable_fraction_20pct": prof_20,
        "profitable_fraction_all": prof_all,
        "cliff_ratio": cliff_ratio,
        "is_spike_overfit": bool(is_spike_overfit),
        "perturbations": details,
    }


# ---------------------------------------------------------------------------
# Gate Evaluators & Causality / Realism Audits
# ---------------------------------------------------------------------------


def evaluate_holdout_gates(
    sleeve_returns: Mapping[str, Sequence[float]],
    *,
    baseline_returns: Optional[Sequence[float]] = None,
    criteria: Optional[Mapping[str, Any] | PreHoldoutCriteria] = None,
    n_trials: Optional[int] = None,
    sleeve_trades: Optional[Mapping[str, Sequence[BacktestTradeRecord]]] = None,
    param_stability: Optional[Mapping[str, Mapping[str, Any]]] = None,
    benchmark_id: str = "baseline",
    reference_capital_usd: float = 10_000.0,
    periods_per_year: float = 8760.0,
    n_boot: int = 300,
    seed: int = 42,
) -> ValidationReport:
    """Evaluate all statistical, multiple-testing, baseline, and risk gates on OOS returns."""
    crit = _criteria_to_dict(criteria)
    criteria_hash = lock_pre_holdout_criteria(crit)

    ret_matrix: dict[str, list[float]] = {}
    for k, seq in sleeve_returns.items():
        ret_matrix[str(k)] = _validate_finite_series(seq, name=str(k))

    bench_key = str(benchmark_id)
    if baseline_returns is not None:
        bench_series = _validate_finite_series(baseline_returns, name="baseline_returns")
        ret_matrix[bench_key] = bench_series
    elif bench_key not in ret_matrix and ret_matrix:
        t_ref = min(len(v) for v in ret_matrix.values())
        ret_matrix[bench_key] = [0.0] * t_ref

    if not ret_matrix:
        return ValidationReport(
            pre_holdout_criteria_hash=criteria_hash,
            sleeve_metrics={},
            spa_pvalue=1.0,
            dsr_scores={},
            pbo=1.0,
            holdout_passed=False,
            retained_sleeves=(),
            criteria=crit,
            baseline_benchmark_id=bench_key,
            holdout_sealed=True,
        )

    contenders = sorted(k for k in ret_matrix.keys() if k != bench_key)
    m_eff = max(1, int(n_trials) if n_trials is not None else max(1, len(contenders)))
    t_common = min(len(v) for v in ret_matrix.values())
    aligned_matrix = {k: ret_matrix[k][:t_common] for k in ret_matrix}
    contender_matrix = {k: aligned_matrix[k] for k in contenders}

    pbo = (
        compute_cpcv_pbo(contender_matrix, n_groups=6, k_test_groups=2, purge_bars=2, embargo_bars=2)
        if t_common >= 12 and contender_matrix
        else 1.0
    )
    spa_p = (
        compute_spa_pvalue(aligned_matrix, benchmark_id=bench_key, n_boot=n_boot, seed=seed)
        if t_common >= 2
        else 1.0
    )
    dsr_scores = (
        compute_deflated_sharpe_ratios(contender_matrix, num_trials_m=m_eff)
        if contender_matrix
        else {}
    )
    if bench_key in aligned_matrix:
        b_mu, b_sd, b_sk, b_ku = sample_moments_skew_kurtosis(aligned_matrix[bench_key])
        b_sr = (b_mu / b_sd) if b_sd > 1e-15 else 0.0
        dsr_scores[bench_key] = compute_deflated_sharpe(
            b_sr,
            len(aligned_matrix[bench_key]),
            n_trials=m_eff,
            skew=b_sk,
            kurtosis=b_ku,
            is_annualized=False,
        )

    raw_p_map: dict[str, float] = {}
    pair_spa_map: dict[str, float] = {}
    ci_map: dict[str, dict[str, Any]] = {}
    bench_seq = aligned_matrix.get(bench_key, [0.0] * t_common)
    bench_net_usd = (
        math.fsum(float(t.net_pnl_usd) for t in sleeve_trades.get(bench_key, ()))
        if sleeve_trades and bench_key in sleeve_trades
        else math.fsum(bench_seq) * float(reference_capital_usd)
    )

    for idx_k, sid in enumerate(contenders):
        seq = ret_matrix[sid]
        ci = block_bootstrap_ci(
            seq,
            block_len=6,
            n_boot=n_boot,
            periods_per_year=periods_per_year,
            seed=seed + idx_k,
        )
        ci_map[sid] = ci
        raw_p_map[sid] = float(ci["one_sided_p_value"])
        pair_spa_map[sid] = compute_spa_pvalue(
            {sid: seq[: len(bench_seq)], bench_key: bench_seq[: len(seq)]},
            benchmark_id=bench_key,
            n_boot=n_boot,
            seed=seed + idx_k,
        )

    bh_fdr = apply_bh_fdr(raw_p_map, alpha=float(crit["max_bh_fdr_alpha"]), total_trials_m=m_eff)
    holm_fwer = apply_holm_bonferroni(raw_p_map, alpha=float(crit["max_bh_fdr_alpha"]), total_trials_m=m_eff)

    sleeve_metrics: dict[str, dict[str, Any]] = {}
    cost_stress_summary: dict[str, Any] = {}
    mc_summary: dict[str, Any] = {}
    retained: list[str] = []

    for idx_k, sid in enumerate(contenders):
        seq = ret_matrix[sid]
        trs = list(sleeve_trades.get(sid, ())) if sleeve_trades is not None else []
        n_obs = len(seq)
        sr_ann = _annualized_sharpe(seq, periods_per_year=periods_per_year)
        net_usd = (
            math.fsum(float(t.net_pnl_usd) for t in trs)
            if sleeve_trades is not None
            else math.fsum(seq) * float(reference_capital_usd)
        )
        gross_usd = math.fsum(float(t.gross_pnl_usd) for t in trs) if trs else net_usd
        fee_usd = math.fsum(float(t.fee_usd) for t in trs) if trs else 0.0
        funding_usd = math.fsum(float(t.funding_usd) for t in trs) if trs else 0.0
        slip_usd = math.fsum(float(t.slippage_usd) for t in trs) if trs else 0.0
        win_rate = (
            float(sum(1 for t in trs if t.net_pnl_usd > 0.0)) / float(len(trs))
            if trs
            else (float(sum(1 for r in seq if r > 0.0)) / float(max(1, n_obs)))
        )

        if trs:
            cs = evaluate_cost_stress(trs)
            mc = monte_carlo_drawdown_ruin(
                [float(t.net_pnl_usd) for t in trs],
                initial_capital_usd=reference_capital_usd,
                is_pct_returns=False,
                n_sims=max(200, n_boot),
                seed=seed + idx_k,
            )
            n_trades_eff = len(trs)
        else:
            cs = {
                "survives_1_5x_cost": net_usd > 0.0,
                "net_1_5x_usd": net_usd,
                "net_2_0x_usd": net_usd,
                "net_3_0x_usd": net_usd,
            }
            mc = monte_carlo_drawdown_ruin(
                seq,
                initial_capital_usd=reference_capital_usd,
                is_pct_returns=True,
                n_sims=max(200, n_boot),
                seed=seed + idx_k,
            )
            n_trades_eff = 0

        cost_stress_summary[sid] = cs
        mc_summary[sid] = mc

        reasons: list[str] = []
        if n_obs < int(crit["min_oos_bars"]):
            reasons.append(f"n_obs({n_obs}) < min_oos_bars({crit['min_oos_bars']})")
        if net_usd <= float(crit["min_oos_net_pnl_usd"]):
            reasons.append(f"oos_net_pnl_usd({net_usd:.2f}) <= {crit['min_oos_net_pnl_usd']:.2f}")
        if net_usd <= max(0.0, bench_net_usd) + float(crit["min_incremental_vs_baseline_usd"]):
            reasons.append(
                f"no_incremental_profit_over_baseline({net_usd:.2f} <= {max(0.0, bench_net_usd):.2f})"
            )
        req_sharpe = float(crit.get("min_holdout_sharpe", crit["min_oos_sharpe"]))
        if sr_ann < req_sharpe:
            reasons.append(f"sharpe({sr_ann:.2f}) < min_holdout_sharpe({req_sharpe:.2f})")
        dsr_val = float(dsr_scores.get(sid, 0.0))
        if dsr_val < float(crit["min_dsr"]):
            reasons.append(f"dsr({dsr_val:.3f}) < min_dsr({crit['min_dsr']:.3f})")
        if not bool(bh_fdr.get(sid, False)):
            reasons.append(f"bh_fdr_failed(p={raw_p_map[sid]:.4f})")
        if pbo > float(crit["max_pbo"]):
            reasons.append(f"pbo({pbo:.3f}) > max_pbo({crit['max_pbo']:.3f})")
        if pair_spa_map[sid] > float(crit["max_spa_pvalue"]):
            reasons.append(f"spa_p({pair_spa_map[sid]:.3f}) > max_spa({crit['max_spa_pvalue']:.3f})")
        if sleeve_trades is not None:
            if n_trades_eff < int(crit["min_holdout_trades"]):
                reasons.append(f"n_trades({n_trades_eff}) < min_holdout_trades({crit['min_holdout_trades']})")
            min_15x = float(crit.get("min_cost_stress_1_5x_pnl_usd", 0.0))
            if bool(crit["require_survives_1_5x_cost"]) and (
                not bool(cs["survives_1_5x_cost"]) or float(cs["net_1_5x_usd"]) <= min_15x
            ):
                reasons.append(f"fails_1_5x_cost({cs['net_1_5x_usd']:.2f} <= {min_15x:.2f})")
        if param_stability is not None and sid in param_stability:
            p_stab = param_stability[sid]
            obs_frac = float(p_stab.get("profitable_fraction_20pct", 0.0))
            req_frac = float(crit.get("min_param_20pct_profitable_frac", 0.50))
            if obs_frac < req_frac:
                reasons.append(f"param_stability({obs_frac:.2f} < {req_frac:.2f})")
        if float(mc["ruin_probability"]) > float(crit["max_ruin_probability"]):
            reasons.append(f"ruin({mc['ruin_probability']:.3f}) > max({crit['max_ruin_probability']:.3f})")

        passed = len(reasons) == 0
        if passed:
            retained.append(sid)

        sleeve_metrics[sid] = {
            "oos_net_pnl_usd": float(net_usd),
            "holdout_net_pnl_usd": float(net_usd),
            "gross_pnl_usd": float(gross_usd),
            "fee_usd": float(fee_usd),
            "funding_usd": float(funding_usd),
            "slippage_usd": float(slip_usd),
            "sharpe": float(sr_ann),
            "dsr": dsr_val,
            "p_value": float(raw_p_map[sid]),
            "spa_pvalue": float(pair_spa_map[sid]),
            "fdr_passed": bool(bh_fdr.get(sid, False)),
            "holm_passed": bool(holm_fwer.get(sid, False)),
            "n_trades": int(n_trades_eff),
            "win_rate": float(win_rate),
            "max_drawdown_pct": float(_max_drawdown_pct(seq)),
            "cost_stress_1_5x_net_pnl_usd": float(cs["net_1_5x_usd"]),
            "cost_stress_2x_net_pnl_usd": float(cs["net_2_0x_usd"]),
            "cost_stress_3x_net_pnl_usd": float(cs["net_3_0x_usd"]),
            "ruin_probability": float(mc["ruin_probability"]),
            "retained": passed,
            "rejection_reasons": reasons,
        }

    if bench_key not in sleeve_metrics and bench_key in ret_matrix:
        sleeve_metrics[bench_key] = {
            "oos_net_pnl_usd": float(bench_net_usd),
            "holdout_net_pnl_usd": float(bench_net_usd),
            "sharpe": float(_annualized_sharpe(bench_seq, periods_per_year=periods_per_year)),
            "dsr": float(dsr_scores.get(bench_key, 0.0)),
            "p_value": 1.0,
            "fdr_passed": False,
            "n_trades": len(sleeve_trades.get(bench_key, ())) if sleeve_trades else 0,
            "max_drawdown_pct": float(_max_drawdown_pct(bench_seq)),
            "retained": False,
            "rejection_reasons": ["benchmark_baseline"],
        }

    return ValidationReport(
        pre_holdout_criteria_hash=criteria_hash,
        sleeve_metrics=sleeve_metrics,
        spa_pvalue=float(spa_p),
        dsr_scores={k: float(v) for k, v in dsr_scores.items()},
        pbo=float(pbo),
        holdout_passed=len(retained) >= 1,
        retained_sleeves=tuple(retained),
        criteria=crit,
        bh_fdr_passed=bh_fdr,
        holm_passed=holm_fwer,
        cost_stress_summary=cost_stress_summary,
        monte_carlo_summary=mc_summary,
        bootstrap_ci=ci_map,
        baseline_benchmark_id=bench_key,
        holdout_sealed=True,
    )


validate_tournament_results = evaluate_holdout_gates


def evaluate_backtest_records(
    records: Sequence[BacktestTradeRecord],
    *,
    criteria: Optional[Mapping[str, Any] | PreHoldoutCriteria] = None,
    baseline_records: Optional[Sequence[BacktestTradeRecord]] = None,
    n_trials: Optional[int] = None,
    reference_capital_usd: float = 1_000.0,
    seed: int = 42,
) -> ValidationReport:
    """Validate realistic BacktestTradeRecord trajectories across cost stress, MC & DSR."""
    crit = _criteria_to_dict(criteria)
    criteria_hash = lock_pre_holdout_criteria(crit)
    if not records:
        return ValidationReport(
            pre_holdout_criteria_hash=criteria_hash,
            sleeve_metrics={},
            spa_pvalue=1.0,
            dsr_scores={},
            pbo=1.0,
            holdout_passed=False,
            retained_sleeves=(),
            criteria=crit,
            holdout_sealed=True,
        )

    by_sleeve: dict[str, list[BacktestTradeRecord]] = defaultdict(list)
    for rec in records:
        by_sleeve[str(rec.sleeve_id)].append(rec)

    sleeve_rets: dict[str, list[float]] = {}
    for sid, trs in by_sleeve.items():
        trs.sort(key=lambda t: (int(t.entry_ts_ms), int(t.exit_ts_ms), str(t.trade_id)))
        sleeve_rets[sid] = [float(t.net_pnl_usd) / max(float(t.notional_usd), float(reference_capital_usd), 1.0) for t in trs]

    max_len = max(len(v) for v in sleeve_rets.values())
    if baseline_records:
        base_sorted = sorted(baseline_records, key=lambda t: (int(t.entry_ts_ms), int(t.exit_ts_ms)))
        base_rets = [float(t.net_pnl_usd) / max(float(t.notional_usd), float(reference_capital_usd), 1.0) for t in base_sorted]
    else:
        base_rets = [0.0] * max_len

    # Pad return sequences cleanly to common length for matrix tests while keeping trade records exact
    padded_rets = {
        sid: (seq + [0.0] * max(0, max_len - len(seq)))
        for sid, seq in sleeve_rets.items()
    }
    if len(base_rets) < max_len:
        base_rets = base_rets + [0.0] * (max_len - len(base_rets))

    m_eff = max(1, int(n_trials) if n_trials is not None else len(by_sleeve))
    dsr_scores = compute_deflated_sharpe_ratios(padded_rets, num_trials_m=m_eff)
    pbo = compute_cpcv_pbo(padded_rets, n_groups=min(6, max(3, max_len // 2)), purge_bars=1, embargo_bars=1) if max_len >= 6 else 1.0
    spa_p = compute_spa_pvalue({**padded_rets, "baseline": base_rets}, benchmark_id="baseline", n_boot=200, seed=seed)

    sleeve_metrics: dict[str, dict[str, Any]] = {}
    cost_stress_summary: dict[str, Any] = {}
    mc_summary: dict[str, Any] = {}
    bootstrap_ci: dict[str, Any] = {}
    raw_p: dict[str, float] = {}
    bench_net = math.fsum(float(t.net_pnl_usd) for t in (baseline_records or ()))

    for idx, sid in enumerate(sorted(by_sleeve.keys())):
        trs = by_sleeve[sid]
        cs = evaluate_cost_stress(trs)
        c_boot = cluster_bootstrap_ci(trs, n_boot=300, seed=seed + idx)
        mc = monte_carlo_drawdown_ruin(
            [float(t.net_pnl_usd) for t in trs],
            initial_capital_usd=reference_capital_usd,
            is_pct_returns=False,
            n_sims=300,
            seed=seed + idx,
        )
        cost_stress_summary[sid] = cs
        mc_summary[sid] = mc
        bootstrap_ci[sid] = c_boot
        raw_p[sid] = float(c_boot["one_sided_p_value"])
        wins = sum(1 for t in trs if t.net_pnl_usd > 0.0)
        min_en = min(int(t.entry_ts_ms) for t in trs)
        max_ex = max(int(t.exit_ts_ms) for t in trs)
        span_days = max(1.0, float(max_ex - min_en) / 86_400_000.0)
        obs_trades_per_year = max(1.0, float(len(trs)) * (365.0 / span_days))
        sr_tr = _annualized_sharpe(sleeve_rets[sid], periods_per_year=obs_trades_per_year)
        sleeve_metrics[sid] = {
            "oos_net_pnl_usd": float(cs["net_1_0x_usd"]),
            "gross_pnl_usd": float(cs["gross_pnl_usd"]),
            "fee_usd": float(cs["fee_usd"]),
            "funding_usd": float(cs["funding_usd"]),
            "slippage_usd": float(cs["slippage_usd"]),
            "sharpe": float(sr_tr),
            "dsr": float(dsr_scores.get(sid, 0.0)),
            "p_value": float(c_boot["one_sided_p_value"]),
            "n_trades": len(trs),
            "win_rate": float(wins) / float(len(trs)),
            "max_drawdown_pct": float(mc["median_max_drawdown_pct"]),
            "cost_stress_1_5x_net_pnl_usd": float(cs["net_1_5x_usd"]),
            "cost_stress_2x_net_pnl_usd": float(cs["net_2_0x_usd"]),
            "cost_stress_3x_net_pnl_usd": float(cs["net_3_0x_usd"]),
            "ruin_probability": float(mc["ruin_probability"]),
        }

    bh_fdr = apply_bh_fdr(raw_p, alpha=float(crit["max_bh_fdr_alpha"]), total_trials_m=m_eff)
    holm = apply_holm_bonferroni(raw_p, alpha=float(crit["max_bh_fdr_alpha"]), total_trials_m=m_eff)

    retained: list[str] = []
    for sid, met in sorted(sleeve_metrics.items()):
        met["fdr_passed"] = bool(bh_fdr.get(sid, False))
        ok = (
            met["n_trades"] >= int(crit["min_holdout_trades"])
            and met["oos_net_pnl_usd"] > max(0.0, bench_net)
            and met["sharpe"] >= float(crit["min_holdout_sharpe"])
            and met["dsr"] >= float(crit["min_dsr"])
            and (not bool(crit["require_survives_1_5x_cost"]) or met["cost_stress_1_5x_net_pnl_usd"] > 0.0)
            and met["ruin_probability"] <= float(crit["max_ruin_probability"])
            and met["fdr_passed"]
        )
        met["retained"] = ok
        if ok:
            retained.append(sid)

    return ValidationReport(
        pre_holdout_criteria_hash=criteria_hash,
        sleeve_metrics=sleeve_metrics,
        spa_pvalue=float(spa_p),
        dsr_scores=dsr_scores,
        pbo=float(pbo),
        holdout_passed=len(retained) >= 1,
        retained_sleeves=tuple(retained),
        criteria=crit,
        bh_fdr_passed=bh_fdr,
        holm_passed=holm,
        cost_stress_summary=cost_stress_summary,
        monte_carlo_summary=mc_summary,
        bootstrap_ci=bootstrap_ci,
        holdout_sealed=True,
    )


validate_trade_records = evaluate_backtest_records


def check_zero_leakage(
    orig: Any,
    mutated: Any,
    *,
    cutoff_index: int,
) -> bool:
    """Verify causal prefix invariance up to cutoff_index between original and future-mutated outputs."""
    cut = int(cutoff_index)
    if isinstance(orig, Mapping) and isinstance(mutated, Mapping):
        if set(orig.keys()) != set(mutated.keys()):
            return False
        for k in orig.keys():
            if not check_zero_leakage(orig[k], mutated[k], cutoff_index=cut):
                return False
        return True
    if isinstance(orig, (list, tuple)) and isinstance(mutated, (list, tuple)):
        if cut < 0:
            return len(orig) == 0 and len(mutated) == 0
        end = cut + 1
        return list(orig[:end]) == list(mutated[:end])
    return bool(orig == mutated)


verify_causality = check_zero_leakage


def validate_backtest_realism(
    *,
    maker_fee_bps: float = 1.5,
    taker_fee_bps: float = 4.5,
    include_funding: bool = True,
    include_slippage: bool = True,
    delay_bars: int = 1,
) -> bool:
    """Reject optimistic backtest configurations omitting fees, funding, slippage, or execution delay."""
    if float(maker_fee_bps) <= 0.0 and float(taker_fee_bps) <= 0.0:
        return False
    if not bool(include_funding):
        return False
    if not bool(include_slippage):
        return False
    if int(delay_bars) < 1:
        return False
    return True


check_cost_assumptions = validate_backtest_realism
