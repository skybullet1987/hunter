"""Runtime discrepancy telemetry and bounded soak completeness evaluation (F-14/F-16)."""

from __future__ import annotations

import math
from typing import Any, Mapping, Optional


def compute_discrepancy_telemetry(
    theoretical_pnl_usd: float,
    simulated_pnl_usd: float,
    testnet_pnl_usd: float,
    observations_count: int,
    *,
    theoretical_slippage_bps: float = 0.0,
    simulated_slippage_bps: float = 0.0,
    testnet_slippage_bps: float = 0.0,
) -> dict[str, Any]:
    """Compute theoretical vs simulated vs testnet PnL and slippage discrepancies."""
    theo = float(theoretical_pnl_usd)
    sim = float(simulated_pnl_usd)
    test = float(testnet_pnl_usd)
    t_slip = float(theoretical_slippage_bps)
    s_slip = float(simulated_slippage_bps)
    x_slip = float(testnet_slippage_bps)
    for label, v in (
        ("theoretical_pnl_usd", theo),
        ("simulated_pnl_usd", sim),
        ("testnet_pnl_usd", test),
        ("theoretical_slippage_bps", t_slip),
        ("simulated_slippage_bps", s_slip),
        ("testnet_slippage_bps", x_slip),
    ):
        if not math.isfinite(v):
            raise ValueError(f"{label} must be finite, got {v!r}")
    obs = int(observations_count)
    if obs < 0:
        raise ValueError(f"observations_count must be >= 0, got {obs}")

    return {
        "theoretical_pnl_usd": theo,
        "simulated_pnl_usd": sim,
        "testnet_pnl_usd": test,
        "observations_count": obs,
        "simulated_vs_theoretical_usd": sim - theo,
        "testnet_vs_simulated_usd": test - sim,
        "testnet_vs_theoretical_usd": test - theo,
        "theoretical_slippage_bps": t_slip,
        "simulated_slippage_bps": s_slip,
        "testnet_slippage_bps": x_slip,
        "slippage_gap_bps": x_slip - t_slip,
    }


build_discrepancy_telemetry = compute_discrepancy_telemetry
build_discrepancy_report = compute_discrepancy_telemetry


def evaluate_soak_completeness(
    observations: int,
    min_observations: int,
    trades_executed: int = 0,
    min_trades: int = 0,
) -> dict[str, Any]:
    """Classify a bounded testnet/shadow soak run as COMPLETE or INCOMPLETE."""
    obs_i = int(observations)
    min_obs_i = int(min_observations)
    trades_i = int(trades_executed)
    min_trades_i = int(min_trades)
    is_complete = obs_i >= min_obs_i and trades_i >= min_trades_i
    return {
        "status": "COMPLETE" if is_complete else "INCOMPLETE",
        "complete": is_complete,
        "observations": obs_i,
        "observations_count": obs_i,
        "min_observations": min_obs_i,
        "trades_executed": trades_i,
        "min_trades": min_trades_i,
    }


summarize_soak = evaluate_soak_completeness


def build_three_way_soak_summary(
    *,
    theoretical_pnl_usd: float,
    simulated_pnl_usd: float,
    testnet_pnl_usd: float,
    observations_count: int,
    min_observations: int,
    trades_executed: int = 0,
    min_trades: int = 0,
    theoretical_slippage_bps: float = 0.0,
    simulated_slippage_bps: float = 0.0,
    testnet_slippage_bps: float = 0.0,
    theoretical_fees_usd: float = 0.0,
    simulated_fees_usd: float = 0.0,
    testnet_fees_usd: float = 0.0,
    execution_mode: str = "read_only_unprovisioned",
    extra_theoretical: Optional[Mapping[str, Any]] = None,
    extra_simulated: Optional[Mapping[str, Any]] = None,
    extra_testnet: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Normalize three-way soak telemetry (theoretical, simulated, testnet), discrepancies & completeness."""
    theo_pnl = float(theoretical_pnl_usd)
    sim_pnl = float(simulated_pnl_usd)
    test_pnl = float(testnet_pnl_usd)
    theo_slip = float(theoretical_slippage_bps)
    sim_slip = float(simulated_slippage_bps)
    test_slip = float(testnet_slippage_bps)
    theo_fees = float(theoretical_fees_usd)
    sim_fees = float(simulated_fees_usd)
    test_fees = float(testnet_fees_usd)

    for label, val in (
        ("theoretical_pnl_usd", theo_pnl),
        ("simulated_pnl_usd", sim_pnl),
        ("testnet_pnl_usd", test_pnl),
        ("theoretical_slippage_bps", theo_slip),
        ("simulated_slippage_bps", sim_slip),
        ("testnet_slippage_bps", test_slip),
        ("theoretical_fees_usd", theo_fees),
        ("simulated_fees_usd", sim_fees),
        ("testnet_fees_usd", test_fees),
    ):
        if not math.isfinite(val):
            raise ValueError(f"{label} must be finite, got {val!r}")

    obs_i = int(observations_count)
    min_obs_i = int(min_observations)
    trades_i = int(trades_executed)
    min_trades_i = int(min_trades)
    if obs_i < 0:
        raise ValueError(f"observations_count must be >= 0, got {obs_i}")
    if trades_i < 0:
        raise ValueError(f"trades_executed must be >= 0, got {trades_i}")

    discrepancies = compute_discrepancy_telemetry(
        theoretical_pnl_usd=theo_pnl,
        simulated_pnl_usd=sim_pnl,
        testnet_pnl_usd=test_pnl,
        observations_count=obs_i,
        theoretical_slippage_bps=theo_slip,
        simulated_slippage_bps=sim_slip,
        testnet_slippage_bps=test_slip,
    )
    completeness = evaluate_soak_completeness(
        observations=obs_i,
        min_observations=min_obs_i,
        trades_executed=trades_i,
        min_trades=min_trades_i,
    )

    theoretical_block: dict[str, Any] = {
        "pnl_usd": theo_pnl,
        "slippage_bps": theo_slip,
        "fees_usd": theo_fees,
        "observations": obs_i,
    }
    if extra_theoretical:
        theoretical_block.update(dict(extra_theoretical))

    simulated_block: dict[str, Any] = {
        "pnl_usd": sim_pnl,
        "slippage_bps": sim_slip,
        "fees_usd": sim_fees,
        "observations": obs_i,
    }
    if extra_simulated:
        simulated_block.update(dict(extra_simulated))

    testnet_block: dict[str, Any] = {
        "pnl_usd": test_pnl,
        "slippage_bps": test_slip,
        "fees_usd": test_fees,
        "trades_count": trades_i,
        "execution_mode": str(execution_mode),
    }
    if extra_testnet:
        testnet_block.update(dict(extra_testnet))

    return {
        "theoretical": theoretical_block,
        "simulated": simulated_block,
        "testnet": testnet_block,
        "discrepancies": discrepancies,
        "completeness": completeness,
    }


__all__ = [
    "build_discrepancy_report",
    "build_discrepancy_telemetry",
    "build_three_way_soak_summary",
    "compute_discrepancy_telemetry",
    "evaluate_soak_completeness",
    "summarize_soak",
]
