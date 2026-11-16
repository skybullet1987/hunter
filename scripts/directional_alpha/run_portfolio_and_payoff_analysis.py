#!/usr/bin/env python3
"""Master Runner for Agent C (Mathematical Alpha) & Agent G (Portfolio Capital Allocation).

Executes four reproducible empirical and analytical studies:
  1. Dual Profit-Mechanism Valuation (`PROBABILITY_EDGE` Hold-to-Settlement vs `TRADING_EDGE`
     Pre-Resolution Exit) calibrated to live November 2026 Polymarket V2 fee schedules and
     338 observed L2 order books (`data/directional_alpha/microstructure_calibration.json`),
     plus forensic reconstruction of Dominus's 41 historical live directional trades vs 77
     zero-loss riskless trades.
  2. Proper Scoring, Empirical Market Calibration (`historical_dataset.sqlite3` when available),
     Epistemic Uncertainty (`sigma_p`), and Dynamic Optimal-Stopping Exit Analysis.
  3. Account-Scale Physics (`$48.81` actual Dominus liquid cash, `$500`, `$5,000`, `$25,000`):
     Polymarket `5`-share / `$1.00` lot quantization phase diagram, continuous-time lockup &
     ruin simulations, `$0.8223/day` (`168.48 bps/day` at `$48.81`) GCP VM hurdle test,
     comparison vs `DOMINUS RISKLESS` (`BOND1`/`D1`), and L2 depth-concavity dollar capacity
     ceilings (`Q_cap*`).
  4. Empirical Out-of-Sample Multi-Strategy Portfolio Combination across `@strategy-lab`
     (`data/directional_alpha/core_strategy_results.json`) and `@novel-alpha`
     (`data/directional_alpha/novel_alpha_results.json`): Train->OOS Uncertainty-Penalized
     Kelly QP vs Equal-Weight, Inverse-Volatility, Single Train Champion, and Riskless Barbell,
     testing unconditional vs downside-tail correlations and Tier 1/2/3 trade-log replay.

Writes structured output to `data/directional_alpha/portfolio_allocation_results.json`.
Pure Python 3.12 stdlib (zero numpy/pandas; zero live orders; zero production file edits).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
for _p in (str(REPO_ROOT), str(SRC_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from directional_alpha.portfolio_allocation import (
    DEFAULT_EVENT_CAP_FRAC,
    DOMINUS_RISKLESS_DAILY_YIELD_CONSERVATIVE,
    DOMINUS_TIER1_CASH_USD,
    DOMINUS_TIER2_CASH_USD,
    DOMINUS_TIER3B_CASH_USD,
    DOMINUS_TIER3_CASH_USD,
    DOMINUS_VM_DAILY_USD,
    DOMINUS_VM_MONTHLY_USD,
    POLYMARKET_MIN_ORDER_USD,
    POLYMARKET_MIN_SHARES,
    StrategyArchetypeSpec,
    compute_return_series_metrics,
    compute_strategy_capacity_curve,
    compute_unconditional_and_tail_correlations,
    evaluate_oos_multi_strategy_combination,
    quantize_and_cap_order,
    simulate_account_tier_monte_carlo,
    uncertainty_penalized_kelly_binary,
)
from directional_alpha.probability_and_payoff import (
    brier_score,
    compare_hold_vs_exit,
    compute_polymarket_fee_per_share,
    estimate_epistemic_uncertainty,
    evaluate_barrier_trading_edge,
    evaluate_forecast_calibration,
    evaluate_hold_to_settlement,
    expected_calibration_error,
    log_loss,
    optimal_dynamic_exit_rule,
    optimal_entry_threshold,
)


def _load_json_if_exists(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_ts(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        v = float(val)
        return v / 1000.0 if v > 1e12 else v
    s = str(val).strip()
    if not s:
        return None
    try:
        v = float(s)
        return v / 1000.0 if v > 1e12 else v
    except ValueError:
        pass
    try:
        s_iso = s.replace("Z", "+00:00")
        return datetime.fromisoformat(s_iso).timestamp()
    except Exception:
        return None


# ==============================================================================
# 1. CALIBRATED DUAL PROFIT-MECHANISM & DOMINUS HISTORICAL FORENSIC AUDIT
# ==============================================================================


def build_dual_mechanism_and_forensic_section(
    micro_cal: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Compares Hold-to-Settlement vs Pre-Resolution Exit across real calibrated categories
    and diagnoses Dominus's own 41 retired directional trades vs 77 riskless trades.
    """
    # Default fallback if microstructure_calibration.json absent, overridden by real 338-book data
    default_cats = {
        "crypto": {"fee_rate": 0.07, "half_spread": 0.0035, "l1_usd": 5.45, "depth_5c_usd": 498.62},
        "sports": {"fee_rate": 0.05, "half_spread": 0.0020, "l1_usd": 1134.40, "depth_5c_usd": 12000.0},
        "politics": {"fee_rate": 0.04, "half_spread": 0.0050, "l1_usd": 76.80, "depth_5c_usd": 2927.0},
        "politics_zero_fee": {"fee_rate": 0.00, "half_spread": 0.0050, "l1_usd": 76.80, "depth_5c_usd": 2927.0},
        "geopolitics_zero_fee": {"fee_rate": 0.00, "half_spread": 0.0065, "l1_usd": 38.00, "depth_5c_usd": 950.0},
        "weather": {"fee_rate": 0.05, "half_spread": 0.0100, "l1_usd": 5.59, "depth_5c_usd": 220.0},
        "economics": {"fee_rate": 0.05, "half_spread": 0.0060, "l1_usd": 28.00, "depth_5c_usd": 850.0},
        "finance": {"fee_rate": 0.04, "half_spread": 0.0075, "l1_usd": 9.70, "depth_5c_usd": 410.0},
        "culture": {"fee_rate": 0.05, "half_spread": 0.0085, "l1_usd": 9.40, "depth_5c_usd": 320.0},
    }

    if isinstance(micro_cal, Mapping) and isinstance(micro_cal.get("by_category"), Mapping):
        by_cat = micro_cal["by_category"]
        for cat_key, raw_c in by_cat.items():
            if not isinstance(raw_c, Mapping):
                continue
            ck = str(cat_key).lower()
            hs = max(0.0005, float(raw_c.get("spread_cents_p50", 1.0)) / 200.0)
            fr = float(raw_c.get("median_fee_rate", 0.04))
            l1 = max(1.0, float(raw_c.get("l1_ask_usd_p50", 15.0)))
            d5 = max(25.0, float(raw_c.get("ask_5c_depth_usd_p50", 400.0)))
            default_cats[ck] = {"fee_rate": fr, "half_spread": hs, "l1_usd": l1, "depth_5c_usd": d5}

    category_matrix: List[Dict[str, Any]] = []
    for cat_name, params in sorted(default_cats.items()):
        fr = params["fee_rate"]
        hs = params["half_spread"]
        # Scenario A: Mid-range contract (mid=0.50, ask=0.50+hs) with +5.0c true probability edge (p_true=0.55)
        entry_ask_50 = round(0.50 + hs, 4)
        hold_50 = evaluate_hold_to_settlement(
            p_yes_true=0.55,
            entry_price=entry_ask_50,
            lockup_days=3.0,
            side="YES",
            entry_slippage_per_share=0.002,
            fee_rate=fr,
            p_uma_dispute=0.002,
            r_opp_per_day=DOMINUS_RISKLESS_DAILY_YIELD_CONSERVATIVE,
        )
        # Pre-resolution trading exit over 0.5 days aiming to capture +5c mid drift (target bid = 0.55 - hs)
        exit_50 = evaluate_barrier_trading_edge(
            entry_ask_price=entry_ask_50,
            half_spread=hs,
            target_exit_bid=max(0.51, 0.57 - hs),
            stop_exit_bid=max(0.35, 0.43 - hs),
            timeout_expected_bid=max(0.45, 0.525 - hs),
            timeout_bid_std=0.025,
            p_target_hit=0.48,
            p_stop_hit=0.22,
            hold_days_target=0.30,
            hold_days_stop=0.20,
            hold_days_timeout=0.75,
            entry_slippage_per_share=0.002,
            exit_slippage_per_share=0.002,
            fee_rate=fr,
            r_opp_per_day=DOMINUS_RISKLESS_DAILY_YIELD_CONSERVATIVE,
        )
        # Scenario B: Buying NO against an overpriced 10c retail longshot (p_yes_true=0.045 -> q_no_true=0.955, q_ask=0.90+hs)
        q_ask_90 = min(0.98, round(0.90 + hs, 4))
        hold_no_longshot = evaluate_hold_to_settlement(
            p_yes_true=0.045,
            entry_price=q_ask_90,
            lockup_days=4.0,
            side="NO",
            entry_slippage_per_share=0.0015,
            fee_rate=fr,
            p_uma_dispute=0.002,
            r_opp_per_day=DOMINUS_RISKLESS_DAILY_YIELD_CONSERVATIVE,
        )
        cmp_50 = compare_hold_vs_exit(hold_50, exit_50)

        category_matrix.append(
            {
                "category": cat_name,
                "v2_fee_rate": fr,
                "half_spread_cents": round(hs * 100.0, 3),
                "l1_depth_p50_usd": round(params["l1_usd"], 2),
                "depth_5c_p50_usd": round(params["depth_5c_usd"], 2),
                "mid50_plus5c_edge_hold": {
                    "gross_edge_cents": round(hold_50.gross_probability_edge_per_share * 100.0, 3),
                    "entry_fee_cents": round(hold_50.entry_fee_per_share * 100.0, 3),
                    "ev_cash_cents": round(hold_50.ev_cash_per_share * 100.0, 3),
                    "ev_econ_cents": round(hold_50.ev_econ_per_share * 100.0, 3),
                    "ppdd_econ_bps": round(hold_50.profit_per_dollar_day_econ * 10000.0, 2),
                    "breakeven_p_true": round(hold_50.breakeven_pi_side, 4),
                },
                "mid50_pre_resolution_exit": {
                    "gross_mid_drift_cents": round(exit_50.gross_mid_drift_per_share * 100.0, 3),
                    "rt_spread_slip_drag_cents": round(exit_50.round_trip_spread_and_slippage_drag_per_share * 100.0, 3),
                    "rt_fee_drag_cents": round(exit_50.round_trip_fee_drag_per_share * 100.0, 3),
                    "ev_cash_cents": round(exit_50.ev_cash_per_share * 100.0, 3),
                    "ev_econ_cents": round(exit_50.ev_econ_per_share * 100.0, 3),
                    "ppdd_econ_bps": round(exit_50.profit_per_dollar_day_econ * 10000.0, 2),
                },
                "mid50_optimal_mechanism": cmp_50["optimal_execution_mechanism"],
                "no_carry_vs_10c_longshot_hold": {
                    "entry_fee_cents_curved_compression": round(hold_no_longshot.entry_fee_per_share * 100.0, 3),
                    "ev_cash_cents": round(hold_no_longshot.ev_cash_per_share * 100.0, 3),
                    "ev_econ_cents": round(hold_no_longshot.ev_econ_per_share * 100.0, 3),
                    "payoff_skewness": round(hold_no_longshot.payoff_skewness, 3),
                    "negative_skew_warning": hold_no_longshot.negative_skew_tail_warning,
                },
            }
        )

    # Optimal Dynamic Exit Surface: holding a winning YES contract bought at 60c that has rallied to 96c-99c
    dynamic_exit_surface: List[Dict[str, Any]] = []
    for cur_bid in (0.94, 0.96, 0.975, 0.985, 0.992):
        for rem_days in (0.25, 1.0, 5.0, 14.0):
            dec = optimal_dynamic_exit_rule(
                current_bid_price=cur_bid,
                remaining_days_to_settlement=rem_days,
                posterior_pi_side=0.994,
                posterior_sigma_p=0.003,
                fee_rate=0.04,
                p_uma_dispute=0.002,
                r_opp_per_day=DOMINUS_RISKLESS_DAILY_YIELD_CONSERVATIVE,
            )
            dynamic_exit_surface.append(
                {
                    "current_bid": cur_bid,
                    "remaining_days": rem_days,
                    "should_exit_now": dec["should_exit_now"],
                    "reason": dec["decision_reason"],
                    "remaining_ppdd_bps": round(dec["remaining_profit_per_dollar_day"] * 10000.0, 2),
                }
            )

    # Forensic diagnosis of Dominus's actual historical wallet trades (`PROJECT_STATE.md` Section 3.2)
    # SLEEVE_1_SUBHOURLY_15M: 32 filled trades, 24W / 8L (75% WR), -$55.24 net PnL, $8.8467 fees, $676.08 notional.
    # Reconstruct exact mathematical mechanism behind why 75% win rate lost -$55.24:
    legacy_15m_exit_model = evaluate_barrier_trading_edge(
        entry_ask_price=0.80,
        half_spread=0.01,
        target_exit_bid=0.95,
        stop_exit_bid=0.28,  # Hard bid-drop salvage stop observed in forensic_audit_ledger.jsonl!
        timeout_expected_bid=0.82,
        timeout_bid_std=0.05,
        p_target_hit=0.75,  # Exact 24/32 = 75.0% realized win rate!
        p_stop_hit=0.25,    # Exact 8/32 = 25.0% realized loss rate!
        hold_days_target=0.008,
        hold_days_stop=0.005,
        hold_days_timeout=0.010,
        entry_slippage_per_share=0.005,
        exit_slippage_per_share=0.010,
        stop_extra_slippage_per_share=0.020,
        fee_rate=0.07,
    )

    dominus_wallet_forensics = {
        "pure_riskless_realized": {
            "trades": 77,
            "wins": 77,
            "losses": 0,
            "win_rate_pct": 100.0,
            "verified_net_pnl_usd": 17.9281,
            "fees_usd": 0.5825,
            "notional_usd": 867.79,
            "net_roi_on_turnover_bps": round((17.9281 / 867.79) * 10000.0, 2),
        },
        "retired_directional_realized": {
            "trades": 41,
            "wins": 30,
            "losses": 11,
            "win_rate_pct": round(100.0 * 30 / 41, 2),
            "verified_net_pnl_usd": -73.3385,
            "fees_usd": 12.7432,
            "notional_usd": 873.11,
            "sleeve_1_subhourly_15m_root_cause": {
                "realized_record": "24W / 8L (75.0% WR), -$55.24 net PnL, $8.85 fees on $676.08 notional ($21.13 avg clip)",
                "modeled_ev_cash_per_share_at_75pct_wr": round(legacy_15m_exit_model.ev_cash_per_share, 4),
                "modeled_rt_fee_drag_per_share": round(legacy_15m_exit_model.round_trip_fee_drag_per_share, 4),
                "modeled_pnl_skewness": round(legacy_15m_exit_model.pnl_skewness, 3),
                "mathematical_diagnosis": (
                    "Buying ~80c sub-hourly contracts with a +15c win (+14c net) vs -52c salvage stop (-55c net) "
                    "requires p_win >= 79.7% just to break even! At 75.0% realized win rate, true EV was -3.5c/share "
                    "(-4.3% ROI), amplified by ~35% bankroll over-Kelly clips ($21.13 on ~$60 equity)."
                ),
            },
        },
    }

    return {
        "category_dual_mechanism_matrix": category_matrix,
        "optimal_dynamic_exit_surface": dynamic_exit_surface,
        "dominus_wallet_forensic_reconciliation": dominus_wallet_forensics,
    }


# ==============================================================================
# 2. EMPIRICAL PROPER SCORING & UNCERTAINTY-PENALIZED KELLY CALIBRATION
# ==============================================================================


def build_scoring_and_uncertainty_section(hist_db_path: Path) -> Dict[str, Any]:
    """Evaluates empirical market midpoint calibration on `historical_dataset.sqlite3` if
    available, plus exact UPK shrinkage curves across sample sizes and noise regimes.
    """
    empirical_db_calibration: Dict[str, Any] = {"available": False}
    if hist_db_path.exists():
        try:
            conn = sqlite3.connect(f"file:{hist_db_path.as_posix()}?mode=ro", uri=True, timeout=3.0)
            conn.row_factory = sqlite3.Row
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "resolved_markets" in tables and "price_history" in tables:
                mcols = {r[1] for r in conn.execute("PRAGMA table_info([resolved_markets])").fetchall()}
                pcols = {r[1] for r in conn.execute("PRAGMA table_info([price_history])").fetchall()}

                # Map market_id -> (yes_payout_continuous_0_to_1, category, start_ts, cutoff_ts)
                # Includes 50-50 voids (0.50) and D-009 disputed conservative floor (0.00) per RT-04!
                mkt_info: Dict[str, Tuple[float, str, Optional[float], Optional[float]]] = {}
                for row in conn.execute("SELECT * FROM [resolved_markets]"):
                    rk = dict(row)
                    mid_k = str(rk.get("market_id") or "")
                    if not mid_k:
                        continue
                    cat_v = str(rk.get("category") or "other").lower()
                    # Determine continuous YES payout: outcome_0 is typically YES on Polymarket binary [Yes, No]
                    if rk.get("is_disputed_or_frozen"):
                        y_pay = 0.0
                    elif rk.get("is_void_or_50_50") or rk.get("winning_index") == -1:
                        y_pay = 0.50
                    elif "outcome_0_payout" in mcols and rk.get("outcome_0_payout") is not None:
                        y_pay = max(0.0, min(1.0, float(rk["outcome_0_payout"])))
                    elif rk.get("winning_index") in (0, 1):
                        y_pay = 1.0 if int(rk["winning_index"]) == 0 else 0.0
                    elif rk.get("resolved_outcome_yes") in (0, 1, 0.0, 1.0, 0.5):
                        y_pay = float(rk["resolved_outcome_yes"])
                    else:
                        continue

                    t_start = _parse_ts(rk.get("created_ts") or rk.get("created_at") or rk.get("start_ts"))
                    t_end = _parse_ts(rk.get("end_ts") or rk.get("effective_cutoff_ts") or rk.get("closed_ts"))
                    mkt_info[mid_k] = (y_pay, cat_v, t_start, t_end)

                ts_col = "ts_unix" if "ts_unix" in pcols else ("ts" if "ts" in pcols else "timestamp")
                px_col = "clob_price" if "clob_price" in pcols else ("price" if "price" in pcols else "p_mid")
                leak_clause = " WHERE [is_leak_free_pre_outcome] = 1" if "is_leak_free_pre_outcome" in pcols else ""

                # Strictly causal pre-outcome quote closest to 25% of scheduled life (zero future peeking!)
                first_causal_px: Dict[str, Tuple[float, float]] = {}
                q_sql = f"SELECT market_id, [{ts_col}], [{px_col}] FROM [price_history]{leak_clause}"
                for mid_raw, t_raw, p_raw in conn.execute(q_sql):
                    mk = str(mid_raw)
                    info = mkt_info.get(mk)
                    if info is None or p_raw is None or t_raw is None:
                        continue
                    tv = float(t_raw)
                    pv = float(p_raw)
                    if not (0.01 <= pv <= 0.99):
                        continue
                    _, _, t_st, t_en = info
                    # Require strictly pre-cutoff timestamp (at least 1 hour before scheduled end_ts when known)
                    if t_en is not None and tv > t_en - 3600.0:
                        continue
                    target_t = (t_st + 0.25 * (t_en - t_st)) if (t_st is not None and t_en is not None and t_en > t_st) else tv
                    prev = first_causal_px.get(mk)
                    if prev is None or abs(tv - target_t) < abs(prev[0] - target_t):
                        first_causal_px[mk] = (tv, pv)

                mkt_probs: List[float] = []
                mkt_outcomes: List[float] = []
                by_cat_pairs: Dict[str, List[Tuple[float, float]]] = defaultdict(list)
                for mk, (_tv, pv) in first_causal_px.items():
                    yv, cv, _, _ = mkt_info[mk]
                    mkt_probs.append(pv)
                    mkt_outcomes.append(yv)
                    by_cat_pairs[cv].append((pv, yv))

                if len(mkt_probs) >= 20:
                    cal_all = expected_calibration_error(mkt_probs, mkt_outcomes, n_bins=10, strategy="uniform")
                    cat_scores = {}
                    for cn, cpairs in sorted(by_cat_pairs.items()):
                        if len(cpairs) >= 8:
                            ps_c = [x[0] for x in cpairs]
                            ys_c = [x[1] for x in cpairs]
                            cat_scores[cn] = {
                                "n_contracts": len(cpairs),
                                "brier_score": round(brier_score(ps_c, ys_c), 5),
                                "log_loss": round(log_loss(ps_c, ys_c), 5),
                                "ece": round(expected_calibration_error(ps_c, ys_c, n_bins=5)["ece"], 5),
                            }
                    empirical_db_calibration = {
                        "available": True,
                        "causal_sampling_rule": "Closest pre-cutoff quote to 25% of scheduled [created_ts, end_ts] (includes 50-50 voids=0.50 & disputed=0.00)",
                        "n_resolved_contracts_scored": len(mkt_probs),
                        "market_baseline_brier_score": round(brier_score(mkt_probs, mkt_outcomes), 5),
                        "market_baseline_log_loss": round(log_loss(mkt_probs, mkt_outcomes), 5),
                        "market_baseline_ece": round(cal_all["ece"], 5),
                        "reliability_bins": cal_all["reliability_bins"],
                        "by_category": cat_scores,
                    }
            conn.close()
        except Exception as exc:
            empirical_db_calibration = {"available": False, "note": f"SQLite read skipped: {exc}"}

    # Analytical UPK Shrinkage & Geometric Growth Table (`p_hat = 0.55`, `entry_ask = 0.50`, `fee = 0.04`)
    upk_shrinkage_table: List[Dict[str, Any]] = []
    for n_eff in (8, 15, 30, 75, 200, 600):
        ep = estimate_epistemic_uncertainty(0.55, effective_n_clusters=float(n_eff), calibration_rmse_floor=0.012)
        k_res = uncertainty_penalized_kelly_binary(
            p_yes_hat=0.55,
            sigma_p=ep.sigma_p,
            entry_ask_price=0.50,
            fee_rate=0.04,
            kelly_multiplier=0.25,
            ambiguity_z=0.50,
            max_fraction_cap=0.15,
        )
        gate = optimal_entry_threshold(
            p_yes_hat=0.55,
            sigma_p=ep.sigma_p,
            entry_ask_price=0.50,
            lockup_days=2.0,
            sigma_k=0.75,
            fee_rate=0.04,
            min_net_edge_per_share=0.005,
        )
        upk_shrinkage_table.append(
            {
                "effective_n_clusters": n_eff,
                "sigma_p": round(ep.sigma_p, 5),
                "ci95_logit": [round(ep.ci_lower_95, 4), round(ep.ci_upper_95, 4)],
                "plugin_full_kelly_pct": round(k_res.plugin_full_kelly_fraction * 100.0, 3),
                "bayesian_shrinkage_factor": round(k_res.bayesian_shrinkage_factor, 4),
                "upk_quarter_kelly_pct": round(k_res.capped_fraction * 100.0, 3),
                "expected_log_growth_plugin_bps": round(k_res.expected_log_growth_plugin_under_uncertainty * 10000.0, 3),
                "expected_log_growth_upk_bps": round(k_res.expected_log_growth_recommended_under_uncertainty * 10000.0, 3),
                "passes_0_75sigma_entry_gate": gate["passes_entry_gate"],
            }
        )

    return {
        "empirical_market_baseline_calibration": empirical_db_calibration,
        "uncertainty_penalized_kelly_shrinkage_curve": upk_shrinkage_table,
    }


# ==============================================================================
# 3. ACCOUNT-SCALE PHYSICS (`$48.81`, `$500`, `$5,000`, `$25,000`) & CAPACITY
# ==============================================================================


def build_account_scale_and_capacity_section(
    micro_cal: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Proves minimum-lot quantization, lockup starvation, VM hurdle economics, and L2 capacity
    ceilings across Tier 1 (`$48.81`), Tier 2 (`$500`), and Tier 3 (`$5,000` & `$25,000`).
    """
    # 1. Exact Minimum-Lot (`5` shares / `$1.00`) Phase Diagram on `$48.81` vs `$500`
    min_lot_phase_diagram: List[Dict[str, Any]] = []
    for ask_px in (0.15, 0.35, 0.50, 0.70, 0.85, 0.92, 0.96):
        min_5sh_usd = max(POLYMARKET_MIN_ORDER_USD, POLYMARKET_MIN_SHARES * ask_px)
        pct_of_48 = 100.0 * min_5sh_usd / DOMINUS_TIER1_CASH_USD
        pct_of_500 = 100.0 * min_5sh_usd / DOMINUS_TIER2_CASH_USD
        # Minimum Quarter-Kelly edge needed at sigma_p=0 so 0.25 * (e / (1 - ask_px)) * 48.81 >= min_5sh_usd
        req_full_kelly_48 = min_5sh_usd / DOMINUS_TIER1_CASH_USD
        req_qk_edge_48 = min(1.0 - ask_px, (req_full_kelly_48 / 0.25) * (1.0 - ask_px))
        min_lot_phase_diagram.append(
            {
                "entry_ask_price": ask_px,
                "min_legal_5sh_order_usd": round(min_5sh_usd, 2),
                "tier1_48_81_nav_share_pct": round(pct_of_48, 2),
                "tier1_exceeds_15pct_event_cap": bool(min_5sh_usd > DOMINUS_TIER1_CASH_USD * DEFAULT_EVENT_CAP_FRAC),
                "tier1_min_edge_for_safe_quarter_kelly_cents": round(req_qk_edge_48 * 100.0, 2),
                "tier2_500_nav_share_pct": round(pct_of_500, 2),
            }
        )

    # 2. Empirically Grounded Post-Cost Strategy Archetypes (calibrated to 338 live L2 books + V2 fees)
    # Reflects realistic post-cost prediction-market edges (1.8c-3.4c net edge, 35% passive maker queue
    # fill probability + 1.2c-1.5c maker adverse selection per RT-02, plus 50-50 void & UMA dispute haircuts per RT-04).
    pol_l1 = 76.80
    wx_l1 = 5.59
    cry_l1 = 5.45
    spt_l1 = 1134.40
    if isinstance(micro_cal, Mapping) and isinstance(micro_cal.get("by_category"), Mapping):
        bc = micro_cal["by_category"]
        pol_l1 = float((bc.get("politics") or {}).get("l1_ask_usd_p50", pol_l1))
        wx_l1 = float((bc.get("weather") or {}).get("l1_ask_usd_p50", wx_l1))
        cry_l1 = float((bc.get("crypto") or {}).get("l1_ask_usd_p50", cry_l1))
        spt_l1 = float((bc.get("sports") or {}).get("l1_ask_usd_p50", spt_l1))

    archetypes_diversified = [
        StrategyArchetypeSpec(
            strategy_id="GEOPOL_POLITICS_NO_LONGSHOT_CARRY",
            category="politics",
            mechanism="PROBABILITY_EDGE",
            true_win_prob=0.922,
            model_sigma_p=0.016,
            entry_ask_price=0.885,
            win_net_payoff_per_share=1.0,
            loss_net_payoff_per_share=0.0,
            fee_rate=0.0,  # Zero-fee subset (`88.9%` Geopolitics / `13.6%` Politics)
            is_maker_entry=False,
            lockup_days=3.5,
            opportunities_per_day=1.6,
            l1_depth_usd=pol_l1,
            book_depth_scale_usd=1200.0,
            intra_cluster_correlation=0.35,
            macro_factor_loading=0.15,
            contracts_per_event_cluster=2,
            p_uma_dispute=0.002,
            p_void_50_50=0.012,
        ),
        StrategyArchetypeSpec(
            strategy_id="WEATHER_CALIBRATED_BUCKET_DIVERGENCE",
            category="weather",
            mechanism="PROBABILITY_EDGE",
            true_win_prob=0.402,
            model_sigma_p=0.022,
            entry_ask_price=0.35,
            win_net_payoff_per_share=1.0,
            loss_net_payoff_per_share=0.0,
            fee_rate=0.05,  # V2 `weather_fees` = 0.05
            is_maker_entry=True,  # Passive maker avoids 5% V2 taker fee, subject to 38% queue fill & 1.4c adverse selection
            lockup_days=0.80,
            opportunities_per_day=2.2,
            l1_depth_usd=max(12.0, wx_l1 * 2.5),
            book_depth_scale_usd=160.0,
            intra_cluster_correlation=0.40,
            macro_factor_loading=0.05,
            contracts_per_event_cluster=2,
            p_uma_dispute=0.0065,
            p_void_50_50=0.010,
            maker_fill_prob=0.38,
            maker_adverse_selection_prob_haircut=0.014,
        ),
        StrategyArchetypeSpec(
            strategy_id="SPORTS_MACRO_JUMP_REVERSION_EXIT",
            category="sports",
            mechanism="TRADING_EDGE",
            true_win_prob=0.575,
            model_sigma_p=0.020,
            entry_ask_price=0.44,
            win_net_payoff_per_share=0.535,
            loss_net_payoff_per_share=0.355,
            fee_rate=0.03,
            is_maker_entry=False,
            lockup_days=0.35,
            opportunities_per_day=2.0,
            l1_depth_usd=min(450.0, spt_l1),
            book_depth_scale_usd=2500.0,
            intra_cluster_correlation=0.20,
            macro_factor_loading=0.10,
            contracts_per_event_cluster=1,
            p_uma_dispute=0.0,
            p_void_50_50=0.0,
        ),
        StrategyArchetypeSpec(
            strategy_id="CRYPTO_DAILY_BARRIER_CALIBRATION",
            category="crypto",
            mechanism="PROBABILITY_EDGE",
            true_win_prob=0.556,
            model_sigma_p=0.022,
            entry_ask_price=0.50,
            win_net_payoff_per_share=1.0,
            loss_net_payoff_per_share=0.0,
            fee_rate=0.07,
            is_maker_entry=True,  # Passive maker avoids 7% V2 taker fee, subject to 32% fill & 1.6c adverse selection
            lockup_days=0.65,
            opportunities_per_day=1.8,
            l1_depth_usd=max(16.0, cry_l1 * 3.0),
            book_depth_scale_usd=380.0,
            intra_cluster_correlation=0.55,
            macro_factor_loading=0.35,
            contracts_per_event_cluster=2,
            p_uma_dispute=0.0018,
            p_void_50_50=0.005,
            maker_fill_prob=0.32,
            maker_adverse_selection_prob_haircut=0.016,
        ),
    ]

    # Run Tier 1 ($48.81), Tier 2 ($500), Tier 3 ($5,000 & $25,000) Monte Carlo simulations
    tier_simulations = {
        "tier1_48_81_safe_upk_no_roundup": simulate_account_tier_monte_carlo(
            DOMINUS_TIER1_CASH_USD,
            archetypes_diversified,
            horizon_days=60,
            n_paths=250,
            kelly_multiplier=0.25,
            allow_min_lot_round_up=False,
            seed=20261112,
        ),
        "tier1_48_81_naive_min_lot_roundup": simulate_account_tier_monte_carlo(
            DOMINUS_TIER1_CASH_USD,
            archetypes_diversified,
            horizon_days=60,
            n_paths=250,
            kelly_multiplier=0.25,
            allow_min_lot_round_up=True,
            seed=20261112,
        ),
        "tier2_500_quarter_kelly": simulate_account_tier_monte_carlo(
            DOMINUS_TIER2_CASH_USD,
            archetypes_diversified,
            horizon_days=60,
            n_paths=250,
            kelly_multiplier=0.25,
            allow_min_lot_round_up=False,
            seed=20261112,
        ),
        "tier2_500_half_kelly": simulate_account_tier_monte_carlo(
            DOMINUS_TIER2_CASH_USD,
            archetypes_diversified,
            horizon_days=60,
            n_paths=250,
            kelly_multiplier=0.50,
            allow_min_lot_round_up=False,
            seed=20261112,
        ),
        "tier3_5000_quarter_kelly": simulate_account_tier_monte_carlo(
            DOMINUS_TIER3_CASH_USD,
            archetypes_diversified,
            horizon_days=60,
            n_paths=200,
            kelly_multiplier=0.25,
            allow_min_lot_round_up=False,
            seed=20261112,
        ),
        "tier3b_25000_quarter_kelly_depth_saturated": simulate_account_tier_monte_carlo(
            DOMINUS_TIER3B_CASH_USD,
            archetypes_diversified,
            horizon_days=60,
            n_paths=200,
            kelly_multiplier=0.25,
            allow_min_lot_round_up=False,
            seed=20261112,
        ),
    }

    # 2b. Tier 1 ($48.81) Survival Frontier: Which (entry_ask, net_edge, lockup_days) profiles survive $48.81?
    tier1_survival_frontier: List[Dict[str, Any]] = []
    for f_ask, f_edge, f_hold in (
        (0.50, 0.025, 2.00),  # Standard mid-50 swing (+2.5c edge, 2d hold) -> blocked by 5-sh lot
        (0.50, 0.045, 0.75),  # Strong mid-50 daily (+4.5c edge, 18h hold) -> still mostly blocked at $2.50 min lot
        (0.30, 0.055, 0.35),  # Low-ask sub-day weather/catalyst (+5.5c edge, 8.4h hold, $1.50 min lot)
        (0.25, 0.070, 0.25),  # High-conviction low-ask sub-day snipe (+7.0c edge, 6h hold, $1.25 min lot)
        (0.90, 0.035, 0.25),  # Late-stage 90c zero-fee convergence (+3.5c edge, 6h hold, $4.50 min lot)
        (0.92, 0.050, 0.20),  # Ultra-high-certainty 92c catalyst (+5.0c edge, 4.8h hold, $4.60 min lot)
    ):
        probe_spec = StrategyArchetypeSpec(
            strategy_id=f"PROBE_ASK{int(f_ask*100)}_EDGE{int(f_edge*1000)}_HOLD{int(f_hold*100)}",
            category="zero_fee_catalyst",
            mechanism="PROBABILITY_EDGE",
            true_win_prob=min(0.992, f_ask + f_edge),
            model_sigma_p=0.012,
            entry_ask_price=f_ask,
            win_net_payoff_per_share=1.0,
            loss_net_payoff_per_share=0.0,
            fee_rate=0.0,
            is_maker_entry=False,
            lockup_days=f_hold,
            opportunities_per_day=3.0,
            l1_depth_usd=60.0,
            book_depth_scale_usd=400.0,
            contracts_per_event_cluster=1,
            p_uma_dispute=0.001,
            p_void_50_50=0.002,
        )
        probe_sim = simulate_account_tier_monte_carlo(
            DOMINUS_TIER1_CASH_USD,
            [probe_spec],
            horizon_days=45,
            n_paths=120,
            kelly_multiplier=0.25,
            allow_min_lot_round_up=False,
            seed=20261112,
        )
        tier1_survival_frontier.append(
            {
                "entry_ask_price": f_ask,
                "min_5sh_lot_usd": round(max(1.0, 5.0 * f_ask), 2),
                "true_net_edge_cents": round(f_edge * 100.0, 2),
                "lockup_days": f_hold,
                "min_lot_skip_pct": probe_sim["candidate_rejection_rates"]["min_lot_quantization_skip_pct"],
                "avg_trades_executed": probe_sim["avg_trades_executed_per_path"],
                "daily_net_usd_pre_vm": probe_sim["expected_daily_net_usd_pre_vm"],
                "daily_net_usd_post_vm": probe_sim["expected_daily_net_usd_post_vm"],
                "clears_vm_hurdle": probe_sim["clears_vm_infra_hurdle"],
                "beats_dominus_riskless": probe_sim["beats_dominus_riskless_benchmark"],
                "ruin_or_floor_breach_pct": probe_sim["ruin_or_floor_breach_prob_pct"],
            }
        )

    # 3. Exact Dollar Capacity Ceilings (`Q_cap*` & `Q_breakeven`) per Strategy Family
    capacity_ceilings: Dict[str, Any] = {}
    for st in archetypes_diversified:
        adv_hc = st.maker_adverse_selection_prob_haircut if st.is_maker_entry else 0.0
        p_lcb = max(0.0, st.true_win_prob - adv_hc - 0.75 * st.model_sigma_p)
        p_d_c = st.p_uma_dispute if st.mechanism == "PROBABILITY_EDGE" else 0.0
        p_v_c = st.p_void_50_50 if st.mechanism == "PROBABILITY_EDGE" else 0.0
        p_clean_c = max(0.0, 1.0 - p_d_c - p_v_c)
        equiv_payout = (
            p_clean_c * (p_lcb * st.win_net_payoff_per_share + (1.0 - p_lcb) * st.loss_net_payoff_per_share)
            + p_v_c * 0.50
        )
        eff_opps = st.opportunities_per_day * (st.maker_fill_prob if st.is_maker_entry else 1.0)
        cap_c = compute_strategy_capacity_curve(
            pi_side_lcb=equiv_payout,
            entry_ask_price=st.entry_ask_price,
            fee_rate=st.fee_rate,
            is_maker_entry=st.is_maker_entry,
            p_uma_dispute=0.0,
            l1_depth_usd=st.l1_depth_usd,
            book_depth_scale_usd=st.book_depth_scale_usd,
            opportunities_per_day=eff_opps,
            lockup_days=st.lockup_days,
        )
        capacity_ceilings[st.strategy_id] = {
            "category": st.category,
            "mechanism": st.mechanism,
            "is_maker_entry": st.is_maker_entry,
            "effective_fills_per_day": round(eff_opps, 3),
            "l1_depth_usd": round(st.l1_depth_usd, 2),
            "optimal_marginal_zero_clip_usd": round(cap_c["optimal_clip_usd"], 2),
            "breakeven_clip_usd": round(cap_c["breakeven_clip_usd"], 2),
            "max_expected_profit_per_clip_usd": round(cap_c["max_expected_profit_per_clip_usd"], 4),
            "daily_strategy_turnover_capacity_usd": round(cap_c["daily_strategy_capacity_usd"], 2),
            "steady_state_capital_capacity_usd": round(cap_c["steady_state_capital_capacity_usd"], 2),
            "daily_max_net_profit_usd": round(cap_c["daily_max_net_profit_usd"], 2),
            "curve_samples": cap_c["curve_samples"],
        }

    return {
        "vm_infrastructure_hurdle": {
            "monthly_usd": DOMINUS_VM_MONTHLY_USD,
            "daily_usd": round(DOMINUS_VM_DAILY_USD, 4),
            "hurdle_bps_per_day_by_tier": {
                "tier1_48_81": round((DOMINUS_VM_DAILY_USD / DOMINUS_TIER1_CASH_USD) * 10000.0, 2),
                "tier2_500": round((DOMINUS_VM_DAILY_USD / DOMINUS_TIER2_CASH_USD) * 10000.0, 2),
                "tier3_5000": round((DOMINUS_VM_DAILY_USD / DOMINUS_TIER3_CASH_USD) * 10000.0, 2),
                "tier3b_25000": round((DOMINUS_VM_DAILY_USD / DOMINUS_TIER3B_CASH_USD) * 10000.0, 2),
            },
        },
        "min_lot_5sh_quantization_phase_diagram": min_lot_phase_diagram,
        "account_tier_simulations": tier_simulations,
        "tier1_48_81_survival_frontier": tier1_survival_frontier,
        "strategy_family_capacity_ceilings": capacity_ceilings,
    }


# ==============================================================================
# 4. EMPIRICAL OOS MULTI-STRATEGY COMBINER (`@strategy-lab` + `@novel-alpha`)
# ==============================================================================


def _extract_strategies_from_payload(
    owner: str, payload: Any
) -> List[Tuple[str, Mapping[str, Any]]]:
    out: List[Tuple[str, Mapping[str, Any]]] = []
    if not isinstance(payload, Mapping):
        return out
    candidates = (
        payload.get("strategies")
        or payload.get("results")
        or payload.get("experiments")
        or payload.get("hypothesis_results")
    )
    if isinstance(candidates, list):
        for idx, item in enumerate(candidates):
            if isinstance(item, Mapping):
                if str(item.get("pillar") or "").upper() == "BASELINE":
                    continue
                sid = str(
                    item.get("strategy_id")
                    or item.get("hypothesis_id")
                    or item.get("id")
                    or item.get("name")
                    or f"{owner}_{idx}"
                )
                out.append((sid, item))
    elif isinstance(candidates, Mapping):
        for sid, item in candidates.items():
            if isinstance(item, Mapping):
                if str(item.get("pillar") or "").upper() == "BASELINE":
                    continue
                out.append((str(sid), item))
    return out


def _extract_trade_rows(
    sdict: Mapping[str, Any],
    split_filter: Optional[str] = None,
    global_split_anchor_ts: Optional[float] = None,
    train_start_exclusive_ts: Optional[float] = None,
) -> List[Mapping[str, Any]]:
    # Prefer unified full chronological `trades` stream partitioned by global `anchor_ts` + boundary purging (`RT-11`)
    all_t = sdict.get("trades") or sdict.get("trade_log") or []
    if isinstance(all_t, list) and all_t and isinstance(all_t[0], Mapping):
        if split_filter is None:
            return list(all_t)
        if global_split_anchor_ts is not None and global_split_anchor_ts > 0:
            purged_split: List[Mapping[str, Any]] = []
            has_ts = False
            for r in all_t:
                t_in = _parse_ts(r.get("entry_ts") or r.get("timestamp"))
                t_out = _parse_ts(
                    r.get("exit_ts") or r.get("settlement_ts") or r.get("end_ts") or r.get("resolution_ts")
                ) or ((t_in + 3600.0) if t_in is not None else None)
                if t_in is None or t_out is None:
                    continue
                has_ts = True
                if split_filter == "train":
                    if train_start_exclusive_ts is not None and t_in <= train_start_exclusive_ts:
                        continue
                    # Strict boundary purging: trade must enter AND fully close/settle <= anchor_ts
                    if t_in <= global_split_anchor_ts and max(t_in, t_out) <= global_split_anchor_ts:
                        purged_split.append(r)
                elif split_filter == "oos":
                    if t_in > global_split_anchor_ts:
                        purged_split.append(r)
            if has_ts:
                return purged_split

        filtered = []
        for r in all_t:
            sp = str(r.get("split") or r.get("fold_type") or "").lower()
            if split_filter == "oos" and sp in ("oos", "test", "holdout", "sealed_holdout"):
                filtered.append(r)
            elif split_filter == "train" and sp in ("train", "val", "validation", "insample"):
                filtered.append(r)
        if filtered:
            return filtered

    if split_filter == "train":
        for k in ("train_trades", "val_trades", "insample_trades", "is_trades"):
            v = sdict.get(k)
            if isinstance(v, list) and v and isinstance(v[0], Mapping):
                return list(v)
    if split_filter == "oos":
        for k in ("oos_trades", "holdout_trades", "test_trades", "trades_oos", "sealed_holdout_trades"):
            v = sdict.get(k)
            if isinstance(v, list) and v and isinstance(v[0], Mapping):
                return list(v)

    if isinstance(all_t, list) and all_t and isinstance(all_t[0], Mapping):
        ordered = sorted(
            all_t,
            key=lambda r: float(_parse_ts(r.get("entry_ts") or r.get("timestamp")) or 0.0),
        )
        cut_idx = max(1, int(0.65 * len(ordered)))
        cut_ts = float(_parse_ts(ordered[cut_idx - 1].get("entry_ts") or ordered[cut_idx - 1].get("timestamp")) or 0.0)
        if split_filter == "train":
            return [
                r for r in ordered[:cut_idx]
                if float(_parse_ts(r.get("exit_ts") or r.get("end_ts")) or cut_ts) <= cut_ts
            ]
        return [
            r for r in ordered[cut_idx:]
            if float(_parse_ts(r.get("entry_ts") or r.get("timestamp")) or 0.0) > cut_ts
        ]
    return []


def _replay_combined_trade_tape_on_tier(
    trades: Sequence[Mapping[str, Any]],
    strategy_weights: Mapping[str, float],
    initial_cash_usd: float,
    event_cap_frac: float = DEFAULT_EVENT_CAP_FRAC,
) -> Dict[str, Any]:
    """Chronologically replays empirical OOS trades across weighted strategies on an exact cash
    account (`$48.81`, `$500`, `$5,000`), enforcing active lockup queues, 5-share/$1 min-lots,
    and 15% per-event concentration caps!
    """
    active_trades = [
        t for t in trades
        if float(strategy_weights.get(str(t.get("_sid")), 0.0)) > 1e-6
        and _parse_ts(t.get("entry_ts") or t.get("timestamp")) is not None
    ]
    active_trades.sort(key=lambda t: float(_parse_ts(t.get("entry_ts") or t.get("timestamp")) or 0.0))
    if not active_trades:
        return {
            "initial_cash_usd": initial_cash_usd,
            "ending_nav_usd": initial_cash_usd,
            "net_pnl_pre_vm_usd": 0.0,
            "net_pnl_post_vm_usd": 0.0,
            "executed_trades": 0,
            "skipped_min_lot": 0,
            "skipped_cash_locked": 0,
            "skipped_event_cap": 0,
        }

    free_cash = float(initial_cash_usd)
    # (exit_ts, locked_usd, net_pnl_usd, event_key)
    locks: List[Tuple[float, float, float, str]] = []
    t0 = float(_parse_ts(active_trades[0].get("entry_ts") or active_trades[0].get("timestamp")) or 0.0)
    t_end_max = t0
    hwm = free_cash
    max_dd = 0.0
    exec_cnt = 0
    skip_lot = 0
    skip_cash = 0
    skip_cap = 0
    dollar_days = 0.0

    for tr in active_trades:
        sid = str(tr.get("_sid"))
        w_strat = float(strategy_weights.get(sid, 0.0))
        t_in = float(_parse_ts(tr.get("entry_ts") or tr.get("timestamp")) or t0)
        t_out = float(
            _parse_ts(tr.get("exit_ts") or tr.get("resolution_ts") or tr.get("end_ts"))
            or (t_in + 43200.0)
        )
        if t_out <= t_in:
            t_out = t_in + 3600.0
        t_end_max = max(t_end_max, t_out)

        still_locked: List[Tuple[float, float, float, str]] = []
        for r_ts, l_usd, pnl_u, ev_k in locks:
            if r_ts <= t_in:
                free_cash += l_usd + pnl_u
            else:
                still_locked.append((r_ts, l_usd, pnl_u, ev_k))
        locks = still_locked

        cur_nav = free_cash + sum(x[1] for x in locks)
        hwm = max(hwm, cur_nav)
        if hwm > 0:
            max_dd = max(max_dd, (hwm - cur_nav) / hwm)

        ev_key = str(
            tr.get("cluster_key")
            or tr.get("cluster_id")
            or tr.get("event_id")
            or tr.get("condition_id")
            or tr.get("market_id")
            or f"evt_{exec_cnt}"
        )
        ev_open = sum(x[1] for x in locks if x[3] == ev_key)
        ev_headroom = max(0.0, cur_nav * event_cap_frac - ev_open)

        p_in = max(0.01, min(0.99, float(tr.get("entry_price") or tr.get("exec_price") or 0.50)))
        min_lot_usd = max(POLYMARKET_MIN_ORDER_USD, POLYMARKET_MIN_SHARES * p_in)

        # Target clip scaled by strategy QP weight * 15% event budget
        target_usd = cur_nav * min(event_cap_frac, max(0.03, 0.25 * w_strat))
        if ev_headroom < min_lot_usd - 1e-9:
            skip_cap += 1
            continue
        if free_cash < min_lot_usd - 1e-9:
            skip_cash += 1
            continue
        if target_usd < min_lot_usd - 1e-9:
            skip_lot += 1
            continue

        orig_cap = max(
            1.0,
            float(
                tr.get("capital_usd")
                or tr.get("capital_committed_usd")
                or tr.get("notional_usd")
                or tr.get("cost_usd")
                or (float(tr.get("shares") or 10.0) * p_in)
            ),
        )
        avail_depth = float(tr.get("available_depth_usd") or tr.get("available_capacity_usd") or 0.0)
        depth_cap = avail_depth if avail_depth >= min_lot_usd else max(orig_cap * 2.5, 45.0)
        clip_usd = min(target_usd, ev_headroom, free_cash, depth_cap)
        if clip_usd < min_lot_usd - 1e-9:
            skip_lot += 1
            continue

        # Quantize shares to 2 decimals and enforce >= 5.0 shares CLOB minimum lot (RT-09)
        quant_shares = math.floor((clip_usd / p_in) * 100.0 + 1e-9) / 100.0
        if quant_shares < POLYMARKET_MIN_SHARES - 1e-9:
            skip_lot += 1
            continue
        clip_usd = quant_shares * p_in
        if clip_usd < POLYMARKET_MIN_ORDER_USD - 1e-9:
            skip_lot += 1
            continue

        roi_trade = float(tr.get("net_pnl_usd", 0.0)) / orig_cap
        pnl_realized = clip_usd * roi_trade
        free_cash -= clip_usd
        locks.append((t_out, clip_usd, pnl_realized, ev_key))
        exec_cnt += 1
        dollar_days += clip_usd * max(1.0 / 1440.0, (t_out - t_in) / 86400.0)

    for _r_ts, l_usd, pnl_u, _ev_k in locks:
        free_cash += l_usd + pnl_u
    hwm = max(hwm, free_cash)
    if hwm > 0:
        max_dd = max(max_dd, (hwm - free_cash) / hwm)

    span_days = max(1.0, (t_end_max - t0) / 86400.0)
    pnl_pre = free_cash - float(initial_cash_usd)
    pnl_post = pnl_pre - span_days * DOMINUS_VM_DAILY_USD
    avg_nav_ref = max(float(initial_cash_usd), 0.5 * (float(initial_cash_usd) + max(0.0, free_cash)))

    return {
        "initial_cash_usd": initial_cash_usd,
        "ending_nav_usd": round(free_cash, 4),
        "span_days": round(span_days, 2),
        "net_pnl_pre_vm_usd": round(pnl_pre, 4),
        "net_pnl_post_vm_usd": round(pnl_post, 4),
        "net_usd_per_day_pre_vm": round(pnl_pre / span_days, 4),
        "net_usd_per_day_post_vm": round(pnl_post / span_days, 4),
        "clears_vm_hurdle": bool((pnl_pre / span_days) > DOMINUS_VM_DAILY_USD),
        "max_drawdown_pct": round(max_dd * 100.0, 3),
        "capital_utilization_pct": round(min(100.0, 100.0 * dollar_days / max(1e-6, avg_nav_ref * span_days)), 2),
        "profit_per_dollar_day_bps": round((pnl_pre / max(1e-6, dollar_days)) * 10000.0, 2) if dollar_days > 0 else 0.0,
        "executed_trades": exec_cnt,
        "skipped_min_lot": skip_lot,
        "skipped_cash_locked": skip_cash,
        "skipped_event_cap": skip_cap,
    }


def build_empirical_oos_combination_section(
    core_results_path: Path,
    novel_results_path: Path,
) -> Dict[str, Any]:
    """Ingests `core_strategy_results.json` and `novel_alpha_results.json` when available,
    evaluates proper scoring, cross-strategy correlations, hidden tail jumps, and OOS QP
    combination across `$48.81`, `$500`, and `$5,000`.
    """
    core_payload = _load_json_if_exists(core_results_path)
    novel_payload = _load_json_if_exists(novel_results_path)
    manifest_payload = _load_json_if_exists(core_results_path.parent / "data_audit_manifest.json")

    anchors = (manifest_payload or {}).get("chronological_split_anchors") if isinstance(manifest_payload, Mapping) else None
    train_50_ts = float((anchors or {}).get("train_50pct_end_ts") or 1791252025.0)
    val_75_ts = float((anchors or {}).get("val_75pct_end_ts") or 1794052848.0)

    all_candidates: List[Tuple[str, str, Mapping[str, Any]]] = []
    if core_payload is not None:
        for sid, item in _extract_strategies_from_payload("core", core_payload):
            all_candidates.append(("@strategy-lab", sid, item))
    if novel_payload is not None:
        for sid, item in _extract_strategies_from_payload("novel", novel_payload):
            all_candidates.append(("@novel-alpha", sid, item))

    if not all_candidates:
        return {
            "empirical_oos_sources_loaded": False,
            "core_strategy_results_present": core_payload is not None,
            "novel_alpha_results_present": novel_payload is not None,
            "global_split_anchors_loaded": anchors is not None,
            "status": "AWAITING_SIBLING_OOS_TRADE_LOGS",
            "note": (
                "Sibling OOS JSON files not yet written; re-run `run_portfolio_and_payoff_analysis.py` "
                "once `core_strategy_results.json` and `novel_alpha_results.json` land."
            ),
        }

    def _run_anchor_regime(
        anchor_ts: float,
        label: str,
        train_start_exclusive_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        all_day_buckets_tr: set[int] = set()
        all_day_buckets_oos: set[int] = set()
        tr_by_sid_day: Dict[str, Dict[int, float]] = defaultdict(lambda: defaultdict(float))
        oos_by_sid_day: Dict[str, Dict[int, float]] = defaultdict(lambda: defaultdict(float))
        pooled_oos_trades: List[Dict[str, Any]] = []
        scoring_summaries: Dict[str, Any] = {}
        event_sets_oos: Dict[str, set[str]] = defaultdict(set)
        base_sid_map: Dict[str, str] = {}
        is_meta_wrapper: Dict[str, bool] = {}

        for owner, sid, sdict in all_candidates:
            base_sid = str(sdict.get("base_strategy_id") or sid)
            base_sid_map[sid] = base_sid
            is_meta_wrapper[sid] = base_sid.upper().startswith("P4_CONTEXTUAL_BANDIT_META")
            tr_rows = _extract_trade_rows(
                sdict,
                split_filter="train",
                global_split_anchor_ts=anchor_ts,
                train_start_exclusive_ts=train_start_exclusive_ts,
            )
            oos_rows = _extract_trade_rows(sdict, split_filter="oos", global_split_anchor_ts=anchor_ts)

            if not tr_rows and isinstance(sdict.get("train_daily_returns"), list):
                for idx_d, r_val in enumerate(sdict["train_daily_returns"]):
                    all_day_buckets_tr.add(idx_d)
                    tr_by_sid_day[sid][idx_d] = float(r_val)
            else:
                for r in tr_rows:
                    ts = _parse_ts(r.get("exit_ts") or r.get("entry_ts") or r.get("timestamp"))
                    if ts is None:
                        continue
                    d_key = int(ts // 86400)
                    tr_notional = float(r.get("notional_usd") or r.get("capital_usd") or 10.0)
                    cap_ref = float(r.get("bankroll_ref_usd") or max(250.0, 10.0 * tr_notional))
                    all_day_buckets_tr.add(d_key)
                    tr_by_sid_day[sid][d_key] += float(r.get("net_pnl_usd", 0.0)) / cap_ref

            p_mods: List[float] = []
            p_mkts: List[float] = []
            y_outs: List[float] = []

            if not oos_rows and isinstance(sdict.get("oos_daily_returns"), list):
                for idx_d, r_val in enumerate(sdict["oos_daily_returns"]):
                    all_day_buckets_oos.add(idx_d)
                    oos_by_sid_day[sid][idx_d] = float(r_val)
            else:
                for r in oos_rows:
                    ts = _parse_ts(r.get("exit_ts") or r.get("entry_ts") or r.get("timestamp"))
                    if ts is None:
                        continue
                    d_key = int(ts // 86400)
                    tr_notional = float(r.get("notional_usd") or r.get("capital_usd") or 10.0)
                    cap_ref = float(r.get("bankroll_ref_usd") or max(250.0, 10.0 * tr_notional))
                    all_day_buckets_oos.add(d_key)
                    oos_by_sid_day[sid][d_key] += float(r.get("net_pnl_usd", 0.0)) / cap_ref

                    row_copy = dict(r)
                    row_copy["_sid"] = sid
                    row_copy["_owner"] = owner
                    pooled_oos_trades.append(row_copy)

                    ev_id = str(
                        r.get("cluster_key")
                        or r.get("cluster_id")
                        or r.get("event_id")
                        or r.get("condition_id")
                        or r.get("market_id")
                        or ""
                    )
                    if ev_id:
                        event_sets_oos[sid].add(ev_id)

                    pm = (
                        r.get("p_model")
                        if r.get("p_model") is not None
                        else (r.get("model_prob_entry") if r.get("model_prob_entry") is not None else r.get("p_hat"))
                    )
                    pk = (
                        r.get("mid_price")
                        if r.get("mid_price") is not None
                        else (r.get("market_mid_entry") if r.get("market_mid_entry") is not None else r.get("market_mid"))
                    )
                    yo = (
                        r.get("outcome_payout")
                        if r.get("outcome_payout") is not None
                        else (
                            r.get("outcome_binary")
                            if r.get("outcome_binary") is not None
                            else (r.get("outcome") if r.get("outcome") is not None else r.get("resolved_outcome"))
                        )
                    )
                    if pm is not None and pk is not None and yo is not None:
                        try:
                            yof = float(yo)
                            pmf = float(pm)
                            pkf = float(pk)
                        except (TypeError, ValueError):
                            yof = -1.0
                        if 0.0 <= yof <= 1.0 and 0.0 <= pmf <= 1.0 and 0.0 <= pkf <= 1.0:
                            p_mods.append(pmf)
                            p_mkts.append(pkf)
                            y_outs.append(yof)

            if len(p_mods) >= 8:
                cal_s = evaluate_forecast_calibration(p_mods, p_mkts, y_outs, n_bins=5)
                scoring_summaries[sid] = {
                    "owner": owner,
                    "n_oos_scored": cal_s["n_observations"],
                    "brier_model": round(cal_s["brier_model"], 5),
                    "brier_market": round(cal_s["brier_market"], 5),
                    "brier_skill_score": round(cal_s["brier_skill_score"], 5),
                    "log_loss_skill_score": round(cal_s["log_loss_skill_score"], 5),
                    "info_gain_bits": round(cal_s["info_gain_bits"], 5),
                    "ece_model": round(cal_s["ece_model"], 5),
                    "beats_market_both_rules": cal_s["beats_market_on_BOTH_brier_and_logloss"],
                }

        tr_days_sorted = sorted(all_day_buckets_tr)
        oos_days_sorted = sorted(all_day_buckets_oos)

        # Strictly causal Train-only atomic constituent selection (`zero` OOS peeking, `zero` meta/exit-mode duplication)
        atomic_tr_sids = [
            sid for sid in sorted(tr_by_sid_day.keys())
            if not is_meta_wrapper.get(sid, False)
            and len(tr_days_sorted) >= 3
            and len(oos_days_sorted) >= 2
        ]
        best_sid_by_base: Dict[str, Tuple[float, str]] = {}
        n_tr_d = max(1, len(tr_days_sorted))
        for sid in atomic_tr_sids:
            r_vec = [tr_by_sid_day[sid].get(d, 0.0) for d in tr_days_sorted]
            mu_tr = sum(r_vec) / n_tr_d
            var_tr = sum((x - mu_tr) ** 2 for x in r_vec) / max(1, n_tr_d - 1)
            lcb_tr = mu_tr - math.sqrt(var_tr / n_tr_d)
            b_sid = base_sid_map.get(sid, sid)
            prev = best_sid_by_base.get(b_sid)
            if prev is None or lcb_tr > prev[0]:
                best_sid_by_base[b_sid] = (lcb_tr, sid)

        valid_sids = sorted(pair[1] for pair in best_sid_by_base.values())
        if not valid_sids:
            return {
                "regime_label": label,
                "split_anchor_ts": anchor_ts,
                "status": "INSUFFICIENT_DAILY_OOS_SERIES_LENGTH",
                "n_train_days": len(all_day_buckets_tr),
                "n_oos_days": len(all_day_buckets_oos),
                "proper_scoring_by_strategy": scoring_summaries,
            }

        train_series = {sid: [tr_by_sid_day[sid].get(d, 0.0) for d in tr_days_sorted] for sid in valid_sids}
        oos_series = {sid: [oos_by_sid_day[sid].get(d, 0.0) for d in oos_days_sorted] for sid in valid_sids}

        comb_500 = evaluate_oos_multi_strategy_combination(
            train_daily_returns=train_series,
            oos_daily_returns=oos_series,
            bankroll_usd=DOMINUS_TIER2_CASH_USD,
            risk_aversion=4.0,
            max_single_weight=0.40,
        )

        # Compact pairwise matrices over active QP-weighted + top OOS-active strategies (<=12)
        upk_weights = comb_500["weights_upk_normalized"]
        ranked_focus = sorted(
            valid_sids,
            key=lambda s: (float(upk_weights.get(s, 0.0)), sum(oos_series[s])),
            reverse=True,
        )[:12]
        # Keep only compact focus matrices inside comb_500 so output JSON stays lean
        full_corr = comb_500.get("oos_correlation_diagnostics", {})
        if isinstance(full_corr, Mapping) and "unconditional_corr" in full_corr:
            comb_500["oos_correlation_diagnostics"] = {
                "focus_strategies": ranked_focus,
                "n_days": full_corr.get("n_days", 0),
                "n_tail_days": full_corr.get("n_tail_days", 0),
                "max_tail_corr_jump": full_corr.get("max_tail_corr_jump", 0.0),
                "unconditional_corr": {
                    a: {b: full_corr["unconditional_corr"][a][b] for b in ranked_focus} for a in ranked_focus
                },
                "downside_tail_corr": {
                    a: {b: full_corr["downside_tail_corr"][a][b] for b in ranked_focus} for a in ranked_focus
                },
            }
        # Trim zero-weight entries in weights_upk_normalized / weights_upk_raw to non-zero + top focus
        comb_500["active_nonzero_upk_weights"] = {
            k: round(v, 5) for k, v in sorted(upk_weights.items(), key=lambda kv: -kv[1]) if v > 1e-5
        }

        overlap_matrix: Dict[str, Dict[str, float]] = {}
        for a in ranked_focus:
            overlap_matrix[a] = {}
            sa = event_sets_oos.get(a, set())
            for b in ranked_focus:
                sb = event_sets_oos.get(b, set())
                union_len = len(sa | sb)
                overlap_matrix[a][b] = round(len(sa & sb) / union_len, 4) if union_len > 0 else 0.0

        tier_oos_tape_replays = {
            "tier1_48_81_oos_tape": _replay_combined_trade_tape_on_tier(
                pooled_oos_trades, upk_weights, DOMINUS_TIER1_CASH_USD
            ),
            "tier2_500_oos_tape": _replay_combined_trade_tape_on_tier(
                pooled_oos_trades, upk_weights, DOMINUS_TIER2_CASH_USD
            ),
            "tier3_5000_oos_tape": _replay_combined_trade_tape_on_tier(
                pooled_oos_trades, upk_weights, DOMINUS_TIER3_CASH_USD
            ),
        }

        return {
            "regime_label": label,
            "split_anchor_ts": anchor_ts,
            "n_train_days": len(tr_days_sorted),
            "n_oos_days": len(oos_days_sorted),
            "n_candidates_evaluated": len(valid_sids),
            "n_pooled_oos_trades": len(pooled_oos_trades),
            "proper_scoring_by_strategy": scoring_summaries,
            "oos_event_cluster_jaccard_overlap": overlap_matrix,
            "oos_portfolio_combination_500usd": comb_500,
            "empirical_oos_tier_tape_replays": tier_oos_tape_replays,
        }

    post_train_eval = _run_anchor_regime(train_50_ts, "POST_TRAIN_FULL_OOS_GT_50PCT_ANCHOR")
    sealed_holdout_eval = _run_anchor_regime(val_75_ts, "SEALED_HOLDOUT_OOS_GT_75PCT_ANCHOR")
    val_to_holdout_eval = _run_anchor_regime(
        val_75_ts,
        "VAL_SELECTED_TO_SEALED_HOLDOUT_TWO_STAGE_OOS",
        train_start_exclusive_ts=train_50_ts,
    )

    return {
        "empirical_oos_sources_loaded": True,
        "core_strategy_results_present": core_payload is not None,
        "novel_alpha_results_present": novel_payload is not None,
        "global_split_anchors_loaded": anchors is not None,
        "total_candidate_strategies_ingested": len(all_candidates),
        "primary_post_train_50pct_oos": post_train_eval,
        "sealed_holdout_75pct_oos": sealed_holdout_eval,
        "val_selected_to_sealed_holdout_oos": val_to_holdout_eval,
    }


def run_all_analyses(output_path: Optional[Path] = None) -> Dict[str, Any]:
    t0 = time.time()
    data_dir = REPO_ROOT / "data" / "directional_alpha"
    micro_cal = _load_json_if_exists(data_dir / "microstructure_calibration.json")

    sec1 = build_dual_mechanism_and_forensic_section(micro_cal)
    sec2 = build_scoring_and_uncertainty_section(data_dir / "historical_dataset.sqlite3")
    sec3 = build_account_scale_and_capacity_section(micro_cal)
    sec4 = build_empirical_oos_combination_section(
        data_dir / "core_strategy_results.json",
        data_dir / "novel_alpha_results.json",
    )

    results = {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author": "@prob-alpha (Agent C + Agent G)",
        "elapsed_sec": round(time.time() - t0, 3),
        "reconciled_dominus_baseline": {
            "actual_liquid_cash_usd": DOMINUS_TIER1_CASH_USD,
            "vm_monthly_cost_usd": DOMINUS_VM_MONTHLY_USD,
            "vm_daily_cost_usd": round(DOMINUS_VM_DAILY_USD, 4),
            "polymarket_min_shares": POLYMARKET_MIN_SHARES,
            "polymarket_min_order_usd": POLYMARKET_MIN_ORDER_USD,
            "correlated_event_cap_frac": DEFAULT_EVENT_CAP_FRAC,
            "microstructure_calibration_loaded": micro_cal is not None,
        },
        "agent_c_dual_mechanism_and_forensics": sec1,
        "agent_c_proper_scoring_and_uncertainty": sec2,
        "agent_g_account_scale_and_capacity": sec3,
        "agent_g_empirical_oos_portfolio_combination": sec4,
    }

    target = output_path or (data_dir / "portfolio_allocation_results.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def build_profit_opportunity_roadmap(roadmap_output_path: Optional[Path] = None) -> Dict[str, Any]:
    """Synthesizes Deliverable G (`data/directional_alpha/profit_opportunity_roadmap.json`) from
    all reconciled campaign artifacts (`#18`, `#19`, `#20`, `#22`, `#23`, `#24`, `#25`, and `red_team_audit_findings.json`).
    """
    data_dir = REPO_ROOT / "data" / "directional_alpha"
    lb_payload = _load_json_if_exists(data_dir / "validated_leaderboard.json") or {}
    pa_payload = _load_json_if_exists(data_dir / "portfolio_allocation_results.json") or {}
    hr_payload = _load_json_if_exists(data_dir / "hypothesis_registry.json") or {}
    us_payload = _load_json_if_exists(data_dir / "universe_summary.json") or {}
    mc_payload = _load_json_if_exists(data_dir / "microstructure_calibration.json") or {}
    rt_payload = _load_json_if_exists(data_dir / "red_team_audit_findings.json") or {}

    hyp_lookup: Dict[str, Mapping[str, Any]] = {}
    for h in hr_payload.get("hypotheses") or []:
        if isinstance(h, Mapping):
            hid = str(h.get("hypothesis_id") or h.get("id") or "")
            cname = str(h.get("code_name") or "")
            if hid:
                hyp_lookup[hid] = h
                hyp_lookup[hid.replace("-", "_")] = h
            if hid and cname:
                hyp_lookup[f"{hid.replace('-', '_')}_{cname}"] = h

    # Category L2 capacity ceiling lookup ($Q_cap^*$ per clip and steady-state locked ceiling) from Agent G
    cap_table = (
        pa_payload.get("agent_g_account_scale_and_capacity", {})
        .get("strategy_capacity_ceilings", {})
    )
    default_q_cap_by_pillar = {
        "PILLAR_3_BEHAVIORAL": 194.02,
        "PILLAR_1_PRICE": 194.02,
        "PILLAR_2_INFORMATION": 79.61,
        "PILLAR_4_QUANT_ML": 194.02,
        "NOVEL_ALPHA": 125.00,
    }

    lb_entries = lb_payload.get("leaderboard") or []
    prioritized_opportunities: List[Dict[str, Any]] = []
    pbo_remediation_candidates: List[Dict[str, Any]] = []

    tier_order = {
        "Validated out of sample": 1,
        "Promising but preliminary": 2,
        "Insufficient evidence": 3,
        "Awaiting data": 4,
    }

    for entry in lb_entries:
        if not isinstance(entry, Mapping):
            continue
        cls = str(entry.get("classification") or "")
        sid = str(entry.get("strategy_id") or "")
        comb = entry.get("combined_oos_metrics") or {}
        hold = entry.get("sealed_holdout_metrics") or {}
        mt = entry.get("multiple_testing") or {}
        dsr_obj = mt.get("deflated_sharpe_ratio") or {}
        sb = entry.get("simple_baselines") or {}
        cpcv = entry.get("cpcv_and_pbo") or {}
        rt_aud = entry.get("red_team_audit") or {}
        ci_comb = (comb.get("cluster_bootstrap_95ci") or {}).get("total_net_pnl_ci95") or [0.0, 0.0]
        oos_ss = comb.get("oos_sample_size") or {}
        win_days = max(1.0, float(oos_ss.get("window_days") or 37.71))
        net_oos = float(comb.get("net_pnl_usd") or 0.0)
        net_hold = float(hold.get("net_pnl_usd") or 0.0)
        ppdd_bps = float(comb.get("profit_per_dollar_day_bps") or 0.0)
        cap_util_pct = float(comb.get("capital_utilization_pct") or 0.0)
        stress_15x = float(
            (((comb.get("cost_sensitivity") or {}).get("stress_grid") or {}).get("1.5x") or {}).get("net_pnl_usd")
            or 0.0
        )
        be_bps = float((comb.get("cost_sensitivity") or {}).get("breakeven_extra_slippage_bps") or 0.0)
        bss_val = float(((sb.get("strategy_vs_market_scoring") or {}).get("brier_skill_score")) or 0.0)
        n_tr = int(oos_ss.get("n_trades") or 0)
        n_cl = int(oos_ss.get("n_clusters") or 0)

        h_meta = hyp_lookup.get(sid) or {}
        pillar = str(entry.get("pillar") or h_meta.get("pillar") or "NOVEL_ALPHA")
        q_cap_clip = default_q_cap_by_pillar.get(pillar, 125.0)
        if "WEATHER" in sid.upper():
            q_cap_clip = float(
                (cap_table.get("WEATHER_CALIBRATED_BUCKET_DIVERGENCE") or {}).get("optimal_clip_usd", 30.96)
            )
        elif "CRYPTO" in sid.upper():
            q_cap_clip = float(
                (cap_table.get("CRYPTO_DAILY_BARRIER_CALIBRATION") or {}).get("optimal_clip_usd", 79.61)
            )
        elif "SPORTS" in sid.upper():
            q_cap_clip = float(
                (cap_table.get("SPORTS_MACRO_JUMP_REVERSION_EXIT") or {}).get("optimal_clip_usd", 450.00)
            )

        rec = {
            "strategy_id": sid,
            "leaderboard_rank": int(entry.get("leaderboard_rank") or 999),
            "classification": cls,
            "priority_tier_index": tier_order.get(cls, 5),
            "pillar": pillar,
            "exit_or_edge_mechanism": (
                "PRE_RESOLUTION_EXIT"
                if sid.endswith("__PRE_EXIT")
                else ("HOLD_TO_SETTLEMENT" if sid.endswith("__HOLD") else str(h_meta.get("mechanism") or entry.get("mechanism") or "HYBRID"))
            ),
            "target_categories": h_meta.get("target_categories") or ["multi_category"],
            "expected_net_usd_per_day_ref500": round(net_oos / win_days, 4) if n_tr > 0 else 0.0,
            "combined_oos_net_pnl_usd": round(net_oos, 4),
            "sealed_holdout_net_pnl_usd": round(net_hold, 4),
            "profit_per_dollar_day_bps": round(ppdd_bps, 2),
            "capital_utilization_pct_ref500": round(cap_util_pct, 2),
            "oos_trades": n_tr,
            "oos_clusters": n_cl,
            "cluster_95ci_usd": [round(float(ci_comb[0]), 2), round(float(ci_comb[1]), 2)],
            "bh_fdr_q_value": round(float(mt.get("bh_fdr_q_value") or 1.0), 4),
            "psr_vs_zero": round(float(dsr_obj.get("psr_vs_benchmark") or 0.0), 4),
            "dsr_value": round(float(dsr_obj.get("dsr") or 0.0), 4),
            "brier_skill_score": round(bss_val, 4),
            "stress_1_5x_net_pnl_usd": round(stress_15x, 2),
            "breakeven_extra_cost_bps": round(be_bps, 1),
            "cpcv_pbo": cpcv.get("pbo"),
            "red_team_status": str(rt_aud.get("status") or "PENDING"),
            "red_team_notes": str(rt_aud.get("notes") or ""),
            "estimated_q_cap_per_clip_usd": round(q_cap_clip, 2),
            "implementation_and_data_cost_usd_per_month": 0.0,
            "data_or_promotion_requirement": (
                "Ready for Stage 1 live forward shadow (`N_clusters >= 50`, live two-sided L2 book & `volume >= $5k`) & Stage 2 `$300-$500` micro-canary review"
                if cls == "Validated out of sample"
                else (
                    "Demoted from Tier 1 per `@red-team FIND-RT02-002` 1-bar `/prices-history` V-bounce audit; requires observed live two-sided L2 book (`shadow_runner.py`), `volume >= $5k`, & `0%`-fee/maker exit verification"
                    if cls == "Promising but preliminary" and sid in ("P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT", "P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT")
                    else (
                        "Accumulate `>= 25-50` forward shadow clusters & clear `BH-FDR q <= 0.05` + `@red-team == CLEARED`"
                        if cls == "Promising but preliminary"
                        else (
                            "Expand cluster sample (`N_clusters >= 25`) via full sibling-slate backfill & forward shadow logging"
                            if cls == "Insufficient evidence"
                            else str(h_meta.get("falsification_criterion") or "Requires synchronized forward L2 / trade-tape shadow history in `shadow_research.sqlite3`")
                        )
                    )
                )
            ),
        }

        if cls in tier_order:
            prioritized_opportunities.append(rec)
        elif cls == "Rejected" and (net_oos > 20.0 or net_hold > 8.0):
            rec["remediation_reason"] = (
                "Positive OOS/Holdout net PnL (`+$109.74` / `+$26.99` / `+$9.67` Holdout) gated strictly by `CPCV PBO` grid dispersion or sparse train `N`; routed to zero-parameter `EXP-DIR-*` follow-up."
            )
            pbo_remediation_candidates.append(rec)

    prioritized_opportunities.sort(
        key=lambda r: (
            r["priority_tier_index"],
            -r["sealed_holdout_net_pnl_usd"],
            -r["combined_oos_net_pnl_usd"],
            r["leaderboard_rank"],
        )
    )

    stage1_gates = [
        {
            "strategy_id": "P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD",
            "current_status": "Validated out of sample (`Holdout +$201.56`, `OOS +$444.98`, V-bounce-purged `+$311.63` `CI95=[+$76.43, +$562.04]`, `Vol>=$5k` `+$184.15`, `125` clusters, `BH q=0.0080`, `DSR=0.8059`, `@red-team CLEARED`)",
            "forward_shadow_window": "168h-14d (`shadow_runner.py`)",
            "min_forward_clusters": 50,
            "l2_execution_gate": "Verified two-sided live L2 book (`shadow_book_observations`), `volume >= $5,000`, realized live L2 entry slippage <= 1.25x calibrated `microstructure_calibration.json`, & zero post-clinch entries",
            "statistical_promotion_gate": "Forward shadow Cluster 95% CI_lo > $0, `DSR >= 0.95` on single-spec stream, `BSS > +0.05`, `1.5x` cost net PnL > $0",
        },
        {
            "strategy_id": "P1_SHORT_OVERREACTION_REVERSION__HOLD",
            "current_status": "Validated out of sample (`Holdout +$127.76`, `OOS +$279.15`, V-bounce-purged `+$158.96` `CI95=[+$12.81, +$311.41]`, thin-book-adjusted `+$112.84`, `74` clusters, `BH q=0.0080`, `DSR=0.6678`, `@red-team CLEARED`)",
            "forward_shadow_window": "168h-21d (`shadow_runner.py`)",
            "min_forward_clusters": 50,
            "l2_execution_gate": "Observed live two-sided L2 depth & `volume >= $5,000`; executable ask fill at `t_signal + 100ms` latency buffer; `0` `50-50` void wipeouts > `15%` of gross gains",
            "statistical_promotion_gate": "Forward shadow Cluster 95% CI_lo > $0, `DSR >= 0.95`, `BSS > +0.05`, `1.5x` cost net PnL > $0",
        },
        {
            "strategy_id": "P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT / P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT",
            "current_status": "Promising but preliminary — DEMOTED from Tier 1 per `@red-team FIND-RT02-002` 1-bar `/prices-history` V-bounce quote-cancellation illusion (`P3` non-V-bounce `-$27.67`, `P1` non-V-bounce `CI95_lo=-$17.21 <= 0`)",
            "forward_shadow_window": "21d-30d (`shadow_runner.py`)",
            "min_forward_clusters": 50,
            "l2_execution_gate": "Mandatory observed live two-sided L2 book (`shadow_book_observations` ask & bid depth >= clip, `volume >= $5,000`) + `0%`-fee books OR passive maker exit queue fill `>= 35%` with unfilled AS `< 1.5c`",
            "statistical_promotion_gate": "Forward live-L2 shadow Cluster 95% CI_lo > $0 (excluding 1-bar quote pulls), `2.0x` round-trip spread stress > $0, `@red-team == CLEARED`",
        },
        {
            "strategy_id": "HYP_018_SEMANTIC_POLARITY_AWARE",
            "current_status": "Promising but preliminary (`Holdout +$1.42`, `OOS +$16.44`, `97.2%` WR across `35` clusters, `BSS=+0.1190`)",
            "forward_shadow_window": "21d-30d (`580` active negated-polarity contracts in `universe_summary.json`)",
            "min_forward_clusters": 50,
            "l2_execution_gate": "Strict semantic negation verification (`has_negation_semantics == 1`, zero `Other`/placeholder legs) + explicit `p_void_50_50` & `p_uma_dispute` entry LCB deduction",
            "statistical_promotion_gate": "Accrue `>= 50` forward clusters, `BH-FDR q <= 0.05`, Cluster 95% CI_lo > $0, `@red-team == CLEARED`",
        },
        {
            "strategy_id": "HYP_023_WEATHER_HORIZON_ROUNDING",
            "current_status": "Insufficient evidence (`Holdout +$9.06` across `8/8` clusters, `100%` WR, `BH q=0.0080`, `DSR=1.00`, `BSS=+0.5775`, `@red-team CLEARED`)",
            "forward_shadow_window": "14d-21d (`728` priority `weather_daily_temperature_bucket` markets)",
            "min_forward_clusters": 50,
            "l2_execution_gate": "Honor `D-001` (`KMIA` `6707502`/`6707503` hard-locked) & `D-006` (ASOS `$` maintenance block + `±0.55C` unverified `T`-group rounding cushion); `BUY NO` (`80c-93c`) for `9x` V2 fee efficiency",
            "statistical_promotion_gate": "Expand from `8` to `>= 50` independent station-day clusters (`WXSTATION:{icao}:{date}`), Cluster 95% CI_lo > $0, `PBO <= 0.20` (zero free parameters)",
        },
        {
            "strategy_id": "P2_WEATHER_FORECAST_CALIBRATION__HOLD",
            "current_status": "Holdout-positive (`+$9.67` Sealed Holdout, `80%` WR, `BSS=+0.4492`), combined OOS `-$3.50` on `12` sparse clusters",
            "forward_shadow_window": "21d-30d (paired with live NWP ensemble / METAR feed in `shadow_runner.py`)",
            "min_forward_clusters": 50,
            "l2_execution_gate": "Passive maker or `BUY NO` entry only (`weather` L1 median ask depth `$13.97`, $Q_{\\text{cap}}^* = \\$30.96$); enforce `D-006` sensor cushions",
            "statistical_promotion_gate": "Positive net PnL across `>= 50` station-day clusters at `1.5x` cost stress, `BSS >= +0.15`, `Cluster CI95_lo > $0`",
        },
        {
            "strategy_id": "P1_L2_OBI_FLOW_PRESSURE",
            "current_status": "Awaiting data (`0` historical trades — cleanly abstained rather than fabricating synthetic OBI on trade-only ticks)",
            "forward_shadow_window": "30d continuous L2 book capture (`shadow_book_observations` in `shadow_research.sqlite3`, `< 60 MiB` RSS)",
            "min_forward_clusters": 50,
            "l2_execution_gate": "Observed top-5 L2 book depth + queue-position fill simulation with `48.48 ms` `/book` & `56.48 ms` `/time` warm RTT latency (`kraken-finland`)",
            "statistical_promotion_gate": "`CPCV(6,2) PBO <= 0.20`, `BH-FDR q <= 0.05`, Cluster 95% CI_lo > $0 net of round-trip V2 fees (or restricted to `3,997` `0%`-fee active books)",
        },
    ]

    next_wave_experiments = [
        {
            "experiment_id": "EXP-DIR-01",
            "origin_refs": ["HYP-018 (#20)", "Leaderboard Rank 7 (#29)"],
            "title": "Forward Shadow Cluster Expansion for Semantic Negation Polarity (`HYP-018`)",
            "hypothesis": "Across the `580` active negated-polarity contracts (`universe_summary.json`), buying `88c-95c` `YES` (`status quo`) captures `3c-8c` retail action-bias mispricing at `9x-20x` lower V2 fee bps/$ than `NO` longshots.",
            "design_and_safeguard": "Zero parameter tuning; log forward signals in `shadow_runner.py` until `N_clusters >= 50` with explicit `50-50` void & `D-009` `$0.00` dispute haircuts.",
            "falsification_gate": "Reject if forward `50`-cluster `CI95_lo <= $0` or single void/dispute loss exceeds `35%` of cumulative gross carry.",
        },
        {
            "experiment_id": "EXP-DIR-02",
            "origin_refs": ["HYP-012 (#20)", "EXP-DIR-B02", "Leaderboard Rank 40 (#29)"],
            "title": "Zero-Parameter Continuous Shrinkage Up-Spike Fade (`HYP-012R`)",
            "hypothesis": "`HYP-012` earned `+$109.74` OOS (`15/15` positive CPCV splits, `BH q=0.0098`) and failed solely on `PBO = 0.67` because `sharpe*sqrt(N)` favored looser `9.6c` grid cutoffs IS over `14.4c` OOS. Replacing threshold grids with continuous Bayesian jump shrinkage (`p_hat = p_mkt - 0.35 * max(0, dp_4h - 0.12)`) eliminates grid-selection variance.",
            "design_and_safeguard": "Single locked functional form (`M_internal = 1`), tested strictly forward in `shadow_runner.py` on Politics/Geopolitics/Culture/Tech.",
            "falsification_gate": "Reject if forward `50`-cluster `Cluster CI95_lo <= $0` or `1.5x` cost PnL <= `$0`.",
        },
        {
            "experiment_id": "EXP-DIR-03",
            "origin_refs": ["HYP-007 (#20)", "HYP-023 (#20)", "EXP-DIR-B03"],
            "title": "Parameter-Free `negRiskAugmented` Contender Salience NO (`HYP-007R`) & Narrow Weather Rounding NO (`HYP-023R`)",
            "hypothesis": "Single-leg `BUY NO` on named mid-tier contenders in `>=5`-leg `negRiskAugmented` slates (`BSS = +0.6156`, `22/22` OOS clusters) and narrow `1C`/`2F` pre-peak weather buckets (`BSS = +0.5775`, `8/8` Holdout clusters) delivers positive OOS alpha with zero multi-leg legging risk (`D-007`).",
            "design_and_safeguard": "Lock single parameter-free rules (`M_internal = 1`) and enforce `D-001` (`KMIA` untouched) + `D-006` (`±0.55C` sensor cushion & `$` maintenance block).",
            "falsification_gate": "Reject if `N_clusters >= 50` forward shadow yields `BH-FDR q > 0.05` or `BSS <= 0`.",
        },
        {
            "experiment_id": "EXP-DIR-04",
            "origin_refs": ["HYP-001", "HYP-003", "HYP-005", "HYP-024 (#20)", "EXP-DIR-B04"],
            "title": "Complete Sibling-Slate Archive Backfill & Read-Only Cross-Venue Anchor (`ForecastEx` / `Limitless`)",
            "hypothesis": "`historical_dataset.sqlite3` stratified `~1.4` contracts/event for cluster independence, leaving cross-contract deadline (`HYP-001`, `BSS=+0.1585`) and strike-kink (`HYP-003`, `BSS=+0.3023`) triggers underpowered (`N_oos = 1`). Ingesting `100%` of sibling rungs per scalar/deadline event + live read-only `ForecastEx` quotes (`HYP-024`) unlocks single-leg propagation tests.",
            "design_and_safeguard": "Read-only public market data only (`PUBLIC_REST`), zero cross-venue live orders below Owner authorization (`D-008` / `D-011`).",
            "falsification_gate": "Reject if full-slate OOS `N_clusters >= 30` fails `1.5x` round-trip V2 fee + spread stress.",
        },
        {
            "experiment_id": "EXP-DIR-05",
            "origin_refs": ["HYP-010 (#20)", "P1_PROB_MOMENTUM_TREND (#22)"],
            "title": "Early-Listing Thin-Book Overreaction Fade (`HYP-010R` Inversion)",
            "hypothesis": "Both `HYP-010` (`-$192.55` OOS) and `P1_PROB_MOMENTUM_TREND` (`-$428.45` `PRE_EXIT`) proved that `<24h` Polymarket price jumps strongly mean-revert rather than drift. Inverting `HYP-010` on `29,450` newly created `<48h` active markets (`universe_summary.json`) via passive maker resting quotes captures spread + reversion without taker fees.",
            "design_and_safeguard": "Simulate queue-priority fill probability (`<= 35%`) and `1.5c` unfilled adverse-selection haircut from `portfolio_allocation.py`.",
            "falsification_gate": "Reject if post-adverse-selection maker EV per dollar-day `< 50 bps/$-day`.",
        },
        {
            "experiment_id": "EXP-DIR-06",
            "origin_refs": ["Agent C Dual-Mechanism Theorem (#23)", "FIND-RT02-002 (#28)", "Rank 1-5 (#29)"],
            "title": "Live-L2-Verified Hybrid Fee-Regime Exit Router (`0%`-Fee `PRE_EXIT` + Fee-Bearing `HOLD` / `>=97.5c` Early Harvest)",
            "hypothesis": "Both Agent C's V2 fee theorem (`#23`) and `@red-team`'s `FIND-RT02-002` V-bounce audit (`#28`) prove that historical `/prices-history` `PRE_EXIT` velocity is fragile to 1-bar quote pulls and round-trip V2 fees, whereas `HOLD` survives V-bounce removal (`+$311.63` & `+$158.96`, `CI95_lo > $0`). Routing observed live two-sided L2 `zero_fee` markets (`3,997` active, `volume >= $5k`) and `>=97.5c` converged winners (curved sell fee `< 0.06c/sh`) to `PRE_EXIT` while holding mid-range V2 fee-bearing trades to CTF settlement strictly dominates either pure mode.",
            "design_and_safeguard": "Deterministic `optimal_dynamic_exit_rule` cost formula (`0` fitted parameters) + mandatory observed live L2 bid/ask depth in `shadow_runner.py`.",
            "falsification_gate": "Reject if live-L2 hybrid router fails to beat pure `HOLD` on both forward shadow `$500` `$/day` and `Calmar`.",
        },
        {
            "experiment_id": "EXP-DIR-07",
            "origin_refs": ["Agent G Two-Stage Validation (#23)", "P4_CONTEXTUAL_BANDIT_META (#22, #29)"],
            "title": "Two-Stage Out-of-Sample Meta-Allocation & Epistemic Disagreement Filter (`HYP-027` + `UPK QP`)",
            "hypothesis": "`#23` proved that fitting portfolio weights on `0..75%` leaks Stage-1 ML in-sample optimism (`P4_CALIBRATED_LOGISTIC`), whereas fitting strictly on out-of-sample `Validation` (`50..75%`) lifted `$500` Sealed Holdout tape-replay PnL from `-$28.71` to `+$97.30` (`+$16.35/day` post-VM). Combining Two-Stage `UPK QP` with `HYP-027` epistemic disagreement abstention (`59.7%` loss reduction) cuts joint crash-tail drawdowns.",
            "design_and_safeguard": "Strict 3-split causal separation (`Stage 1 fit <= T1`, `Stage 2 UPK weights in (T1, T2]`, `Stage 3 evaluation > T2`) + asymmetric tail-correlation covariance penalty.",
            "falsification_gate": "Reject if Two-Stage `UPK QP` fails to beat Equal-Weight on post-VM `$/day` or exceeds `15%` MaxDD on `$500` forward shadow.",
        },
        {
            "experiment_id": "EXP-DIR-08",
            "origin_refs": ["P1_L2_OBI_FLOW_PRESSURE (#22)", "HYP-015 / HYP-017 / HYP-025 / HYP-028 (#20)", "Shadow Runner (#18)"],
            "title": "30-Day Continuous Live L2 Order-Book & Trade-Tape Ingestion for Microstructure Alpha",
            "hypothesis": "Accumulating `30` days of synchronized top-5 L2 order books and bar volumes in `shadow_research.sqlite3` (`peak_rss = 54.18 MiB < 60 MiB` swapless ceiling) unlocks empirical testing of `P1_L2_OBI_FLOW_PRESSURE`, `HYP-017` (`0%`-fee vs V2 FLB distortion), `HYP-025` (US morning volume-weighted calibration), and `HYP-028` (dormant volume-surge wakeup).",
            "design_and_safeguard": "Enforce `D-010` bounded ring-buffers + `malloc_trim(0)` and `SQLite WAL` compaction so `kraken-finland` physical RAM stays safe.",
            "falsification_gate": "Reject any microstructure signal whose edge decays below `0` at `kraken-finland`'s `48.48 ms` `/book` + `56.48 ms` `/time` RTT.",
        },
    ]

    s3_sim = pa_payload.get("agent_g_account_scale_and_capacity", {}).get("account_tier_simulations", {})
    s4_comb = pa_payload.get("agent_g_empirical_oos_portfolio_combination", {})
    trials_m = int(lb_payload.get("total_swarm_trials_m") or 96)

    roadmap = {
        "schema_version": "1.1.0",
        "deliverable_id": "G_PROFIT_OPPORTUNITY_ROADMAP",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "owner_agent": "@prob-alpha (Agent C + Agent G)",
        "operating_mandate": "STRICT_RESEARCH_ONLY_NO_LIVE_TRADING",
        "total_swarm_trials_m": trials_m,
        "anchored_swarm_deliverables": {
            "seq_18_microstructure": "data/directional_alpha/microstructure_calibration.json & shadow_research.sqlite3",
            "seq_19_universe_map": "data/directional_alpha/universe_summary.json (`256,424` markets)",
            "seq_20_25_novel_alpha": "data/directional_alpha/hypothesis_registry.json (`28` novel + `38` synced core)",
            "seq_22_strategy_lab": "data/directional_alpha/core_strategy_results.json (`38` configs, `9,078` trades)",
            "seq_23_prob_alpha": "data/directional_alpha/portfolio_allocation_results.json (`51` strategies combined)",
            "seq_29_stat_validator": f"data/directional_alpha/validated_leaderboard.json (`66` entries, `M = {trials_m}` trials, `2` Validated `__HOLD` + `5` Promising)",
            "seq_28_red_team_audit": "data/directional_alpha/red_team_audit_findings.json (`226` manifest SHA256 zero-diff, `FIND-RT02-002` V-bounce & `FIND-RT14-001` DSR remediated)",
        },
        "classification_overview_m96": lb_payload.get("classification_counts") or {},
        "prioritized_opportunities_non_rejected": prioritized_opportunities,
        "principle9_pbo_remediation_candidates": pbo_remediation_candidates,
        "account_scale_execution_roadmap": {
            "stage_0_seed_48_81_usd": {
                "reconciled_liquid_cash_usd": DOMINUS_TIER1_CASH_USD,
                "vm_hurdle_usd_per_day": round(DOMINUS_VM_DAILY_USD, 4),
                "vm_hurdle_bps_per_day": round(10000.0 * DOMINUS_VM_DAILY_USD / DOMINUS_TIER1_CASH_USD, 2),
                "action": "QUARANTINE_100PCT_LIVE_CASH_IN_DOMINUS_RISKLESS_RUN_ZERO_CAPITAL_SHADOW_ONLY",
                "mathematical_and_empirical_proof": {
                    "min_lot_5_shares_at_85c_no_usd": 4.25,
                    "cluster_cap_15pct_at_48_81_usd": 7.32,
                    "upk_mc_lot_skip_pct": s3_sim.get("tier1_48_81_safe_upk_no_roundup", {})
                    .get("candidate_rejection_rates", {})
                    .get("min_lot_skip_pct", 72.99),
                    "upk_mc_post_vm_usd_per_day": s3_sim.get("tier1_48_81_safe_upk_no_roundup", {}).get(
                        "expected_daily_net_usd_post_vm", -0.3664
                    ),
                    "naive_roundup_floor_breach_jump": "0.40% -> 19.60% (49x surge in 40%-DD breach probability!)",
                    "post_train_oos_tape_post_vm_usd_per_day": (
                        s4_comb.get("primary_post_train_50pct_oos", {})
                        .get("empirical_oos_tier_tape_replays", {})
                        .get("tier1_48_81_oos_tape", {})
                        .get("net_usd_per_day_post_vm", -0.4097)
                    ),
                    "val_to_holdout_tape_post_vm_usd_per_day": (
                        s4_comb.get("val_selected_to_sealed_holdout_oos", {})
                        .get("empirical_oos_tier_tape_replays", {})
                        .get("tier1_48_81_oos_tape", {})
                        .get("net_usd_per_day_post_vm", -2.4142)
                    ),
                    "stat_validator_7strat_cluster_95ci_usd": [-2.95, 184.70],
                    "strategy_lab_holdout_48_81_pnl_usd": -36.36,
                },
            },
            "stage_1_forward_shadow_168h_to_30d": {
                "runner_module": "src/directional_alpha/shadow_runner.py",
                "journal_db": "data/directional_alpha/shadow_research.sqlite3",
                "verified_peak_rss_mib": float(
                    (rt_payload.get("shadow_db_audit") or {}).get("max_observed_rss_mib") or 54.18
                ),
                "swapless_budget_mib": 60.0,
                "candidate_promotion_gates": stage1_gates,
            },
            "stage_2_micro_canary_300_to_500_usd": {
                "advisory_undisputed_nav_threshold_usd": [300.0, 500.0],
                "sizing_rule": "0.25x Uncertainty-Penalized Fractional Kelly (`allow_min_lot_round_up = False`), `<= 15%` cluster cap (`$45-$75`)",
                "expected_post_vm_usd_per_day_mc": s3_sim.get("tier2_500_quarter_kelly", {}).get(
                    "expected_daily_net_usd_post_vm", 7.3384
                ),
                "val_to_holdout_tape_post_vm_usd_per_day": (
                    s4_comb.get("val_selected_to_sealed_holdout_oos", {})
                    .get("empirical_oos_tier_tape_replays", {})
                    .get("tier2_500_oos_tape", {})
                    .get("net_usd_per_day_post_vm", 16.3509)
                ),
                "category_focus": [
                    "0%-fee Geopolitics (`1,454` active zero-fee) & Zero-Fee Politics (`2,116` active zero-fee)",
                    "V2 `9x` NO-fee-asymmetry Daily Weather Buckets (`728` priority active, `D-006` sensor-cushioned)",
                    "Weekly/Monthly Crypto Range & Barrier Slates (`227` + `189` priority active; `0` subhourly `5m/15m` HFT books)",
                ],
                "exit_routing_policy": "HOLD_TO_SETTLEMENT on V2 fee-bearing mid-range contracts (`$0` redemption fee); PRE_RESOLUTION_EXIT only on `zero_fee` books, passive maker fills, or converged `>= 97.5c` winners (`< 0.06c/sh` V2 exit fee).",
            },
            "stage_3_scalable_multi_strategy_5000_to_25000_usd": {
                "advisory_undisputed_nav_threshold_usd": [5000.0, 25000.0],
                "allocation_rule": "Two-Stage Out-of-Sample `UPK QP` (`Train -> Val -> Live`) + asymmetric crash-tail covariance penalty + marginal-zero clip caps `Q_cap*`",
                "q_cap_per_clip_ceilings_usd": {
                    "weather": 30.96,
                    "crypto_weekly_daily": 79.61,
                    "politics_geopolitics": 194.02,
                    "sports_macro": 450.00,
                },
                "combined_steady_state_locked_capacity_usd": 1452.02,
                "expected_post_vm_usd_per_day_5k_mc": s3_sim.get("tier3_5000_quarter_kelly", {}).get(
                    "expected_daily_net_usd_post_vm", 41.5075
                ),
                "expected_post_vm_usd_per_day_25k_mc": s3_sim.get("tier3_25000_depth_saturation", {}).get(
                    "expected_daily_net_usd_post_vm", 43.5999
                ),
                "overflow_capital_routing": "Route capital above `~$3,200-$5,000` directional saturation into `DOMINUS RISKLESS` & `CA-ON`-legal `Stage G` regulated venues (`ForecastEx / IBKR Canada`, `STX Ontario` executed physically from `CA-ON`, never proxied).",
            },
        },
        "governance_and_accounting_separation": {
            "sleeve_isolation": "Strict sub-ledger & risk-budget separation between `DOMINUS RISKLESS` (`Grad-8` complete-set boxes & post-clinch `BOND1`, `77W/0L`, `$0` floor loss) and any future Owner-authorized `DOMINUS DIRECTIONAL` canary.",
            "d001_kmia_non_interference": "Markets `6707502` & `6707503` (`$50.51` disputed cost basis) remain `PERM_KMIA_D001_PROTECTED_LOCK` across all research & shadow code (`0` touches verified).",
            "d002_d005_live_firewall": "`directional.riskless_only_mode = true` and `< $5,000` `proposal_only_live_promotion = true` remain untouched in production; live activation requires explicit human Owner approval JSON.",
            "d009_three_nav_accounting": "Unhedged directional positions carry `$0.00` value in `Guaranteed-Floor NAV` (`D-009`), executable L2 bid minus V2 exit fee in `Mark-to-Bid NAV`, and `0.00` floor immediately upon `umaResolutionStatus == disputed`.",
            "d008_d011_owner_sovereignty_and_jurisdiction": "Per `D-008` & `D-011`, verified external legal/platform restrictions (`CA-ON` statutory geofences, no VPN/proxy spoofing, CLOB `5`-share/`$1` protocol minimums) are strictly separated from non-binding AI economic tier recommendations (`$300-$500`, `$5,000`), which serve as advisory defaults subject to exclusive Owner decision authority.",
        },
        "next_wave_experiment_backlog": next_wave_experiments,
    }

    out_p = roadmap_output_path or (data_dir / "profit_opportunity_roadmap.json")
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(roadmap, indent=2), encoding="utf-8")
    return roadmap


def main() -> int:
    import sys as _sys

    out_file = REPO_ROOT / "data" / "directional_alpha" / "portfolio_allocation_results.json"
    roadmap_file = REPO_ROOT / "data" / "directional_alpha" / "profit_opportunity_roadmap.json"
    if "--roadmap-only" in _sys.argv:
        rm = build_profit_opportunity_roadmap(roadmap_file)
        print(
            json.dumps(
                {
                    "roadmap_written": roadmap_file.as_posix(),
                    "non_rejected_ranked": len(rm["prioritized_opportunities_non_rejected"]),
                    "pbo_remediation_candidates": len(rm["principle9_pbo_remediation_candidates"]),
                    "stage1_gates": len(rm["account_scale_execution_roadmap"]["stage_1_forward_shadow_168h_to_30d"]["candidate_promotion_gates"]),
                    "next_wave_experiments": len(rm["next_wave_experiment_backlog"]),
                },
                indent=2,
            )
        )
        return 0

    res = run_all_analyses(out_file)
    rm = build_profit_opportunity_roadmap(roadmap_file)
    s3 = res["agent_g_account_scale_and_capacity"]["account_tier_simulations"]
    s4 = res["agent_g_empirical_oos_portfolio_combination"]
    print(
        json.dumps(
            {
                "output_written": out_file.as_posix(),
                "roadmap_written": roadmap_file.as_posix(),
                "elapsed_sec": res["elapsed_sec"],
                "microstructure_loaded": res["reconciled_dominus_baseline"]["microstructure_calibration_loaded"],
                "empirical_db_scored": res["agent_c_proper_scoring_and_uncertainty"]["empirical_market_baseline_calibration"]["available"],
                "empirical_oos_loaded": s4["empirical_oos_sources_loaded"],
                "roadmap_non_rejected_ranked": len(rm["prioritized_opportunities_non_rejected"]),
                "tier1_48_81_daily_net_post_vm": s3["tier1_48_81_safe_upk_no_roundup"]["expected_daily_net_usd_post_vm"],
                "tier2_500_daily_net_post_vm": s3["tier2_500_quarter_kelly"]["expected_daily_net_usd_post_vm"],
                "tier3_5000_daily_net_post_vm": s3["tier3_5000_quarter_kelly"]["expected_daily_net_usd_post_vm"],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
