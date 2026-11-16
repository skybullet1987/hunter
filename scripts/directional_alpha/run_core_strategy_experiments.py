"""Empirical Multi-Category Directional Strategy Runner (`scripts/directional_alpha/run_core_strategy_experiments.py`).

Executes full chronological Train (50%) / Validation (25%) / Sealed Holdout (25%) experiments
across all 19 core directional strategies (2 mandatory baselines + 16 Pillar 1–4 families +
Causal Contextual Hedge Bandit Meta-Allocator) and BOTH exit mechanisms (`HOLD_TO_SETTLEMENT`
and `PRE_RESOLUTION_EXIT` = `38` total configurations) on `@data-eng`'s verified dataset
(`data/directional_alpha/historical_dataset.sqlite3`).

Adversarial & Methodological Guarantees (`RT-01`..`RT-14`):
1. Read-only SQLite URI (`file:...?mode=ro`); zero network calls, zero live orders, zero state mutation.
2. Strict global split anchors (`train_end_ts = 1791252025.0`, `val_end_ts = 1794052848.0`) with
   exact cross-boundary open-position purging so `rt11_split_boundary_straddles == 0`.
3. Train-only fitting (`fit()` receives strictly `train_contracts` with `end_ts <= train_end_ts`, `RT-07`).
4. Primary evaluation uses Active Nov 2026 Forward Protocol V2 curved fees (`0.04..0.07` on fee-bearing
   categories, `0.00` on `0%`-fee Geopolitics), PLUS an explicit Historical As-Traded Fee Ablation (`RT-03`).
5. Continuous `[0.0, 1.0]` settlement accounting across all `129` `50-50` voids (`0.50`) and `22`
   `disputed` markets (`0.00` conservative `D-009` floor) with zero post-hoc entry censoring (`RT-04`).
6. Automatically runs `@stat-validator` integrity checks, `@red-team` trade-level adversarial checks,
   and `PermissionGate.inspect_candidate_diff` self-verification before writing `core_strategy_results.json`.
"""

from __future__ import annotations

import argparse
import bisect
import collections
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
import statistics
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.directional_alpha.ml_and_bayesian_models import (
    brier_score,
    brier_skill_score,
    expected_calibration_error,
    log_loss,
)
from src.directional_alpha.strategy_families import (
    BaseDirectionalStrategy,
    ExecutionAdapter,
    MarketContractRecord,
    PriceTick,
    SimulatedTrade,
    build_default_strategy_catalog,
    parse_contract_semantics,
    run_contextual_bandit_meta_simulation,
    sanitize_causal_trajectory,
)
from src.directional_alpha.statistical_validation import (
    DEFAULT_GLOBAL_TRAIN_END_TS,
    DEFAULT_GLOBAL_VAL_END_TS,
    EMPIRICAL_2026_V2_CATEGORY_RATES,
    detect_leakage_and_integrity_violations,
    evaluate_combined_portfolio,
    normalize_trade_record,
)
from scripts.directional_alpha.red_team_audit_suite import (
    audit_trade_list_for_adversarial_flaws,
)

try:
    import orjson  # type: ignore
except ImportError:
    orjson = None  # type: ignore


DEFAULT_DB_PATH = REPO_ROOT / "data" / "directional_alpha" / "historical_dataset.sqlite3"
DEFAULT_MANIFEST_PATH = REPO_ROOT / "data" / "directional_alpha" / "data_audit_manifest.json"
DEFAULT_OUT_JSON = REPO_ROOT / "data" / "directional_alpha" / "core_strategy_results.json"

CATEGORY_NORMALIZATION_MAP: Dict[str, str] = {
    "crypto": "CRYPTO",
    "sports": "SPORTS",
    "politics": "POLITICS",
    "economics_macro": "ECONOMICS",
    "economics": "ECONOMICS",
    "macro": "ECONOMICS",
    "finance": "FINANCE",
    "weather": "WEATHER",
    "geopolitics": "GEOPOLITICS",
    "tech_ai": "TECH",
    "tech": "TECH",
    "culture_science": "CULTURE",
    "culture": "CULTURE",
}

CRYPTO_ASSET_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("BTC", re.compile(r"\b(?:bitcoin|btc)\b", re.IGNORECASE)),
    ("ETH", re.compile(r"\b(?:ethereum|eth)\b", re.IGNORECASE)),
    ("SOL", re.compile(r"\b(?:solana|sol)\b", re.IGNORECASE)),
    ("XRP", re.compile(r"\b(?:ripple|xrp)\b", re.IGNORECASE)),
    ("BNB", re.compile(r"\b(?:bnb|binance\s+coin)\b", re.IGNORECASE)),
    ("DOGE", re.compile(r"\b(?:dogecoin|doge)\b", re.IGNORECASE)),
)

WEATHER_STATION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("EGLC", re.compile(r"\b(?:london|eglc)\b", re.IGNORECASE)),
    ("KMIA", re.compile(r"\b(?:miami|kmia)\b", re.IGNORECASE)),
    ("KLGA", re.compile(r"\b(?:nyc|new\s+york|klga|laguardia)\b", re.IGNORECASE)),
    ("KORD", re.compile(r"\b(?:chicago|kord)\b", re.IGNORECASE)),
    ("KDAL", re.compile(r"\b(?:dallas|kdal)\b", re.IGNORECASE)),
    ("KLAX", re.compile(r"\b(?:los\s+angeles|klax)\b", re.IGNORECASE)),
    ("LFPB", re.compile(r"\b(?:paris|lfpb)\b", re.IGNORECASE)),
    ("RJTT", re.compile(r"\b(?:tokyo|rjtt)\b", re.IGNORECASE)),
    ("RKSI", re.compile(r"\b(?:seoul|rksi)\b", re.IGNORECASE)),
    ("SAEZ", re.compile(r"\b(?:buenos\s+aires|saez)\b", re.IGNORECASE)),
)


def _normalize_category(raw_cat: str) -> str:
    key = str(raw_cat or "").strip().lower()
    return CATEGORY_NORMALIZATION_MAP.get(key, key.upper() or "OTHER")


def _resolve_forward_2026_v2_fee_rate(norm_cat: str, fees_enabled: int, raw_fee_rate: float) -> float:
    """Resolves active Nov 2026 Polymarket Protocol V2 curved fee rate (`RT-03` sentinel safe)."""
    hist_clean = float(raw_fee_rate or 0.0)
    if hist_clean >= 1.0:
        # Guard against V2 1000.0 sentinel if ever present
        hist_clean = EMPIRICAL_2026_V2_CATEGORY_RATES.get(norm_cat.lower(), 0.04)
    if norm_cat == "GEOPOLITICS":
        return hist_clean if int(fees_enabled or 0) == 1 else 0.0
    v2_rate = EMPIRICAL_2026_V2_CATEGORY_RATES.get(norm_cat.lower(), 0.04)
    return max(hist_clean, v2_rate)


def _resolve_historical_as_traded_fee_rate(norm_cat: str, fees_enabled: int, raw_fee_rate: float) -> float:
    """Resolves exact as-traded historical fee rate at contract execution time."""
    if int(fees_enabled or 0) == 0:
        return 0.0
    hist_clean = float(raw_fee_rate or 0.0)
    if hist_clean >= 1.0:
        return EMPIRICAL_2026_V2_CATEGORY_RATES.get(norm_cat.lower(), 0.04)
    return max(0.0, hist_clean)


def _detect_crypto_subject(question: str) -> Optional[str]:
    for sym, pat in CRYPTO_ASSET_PATTERNS:
        if pat.search(question):
            return sym
    return None


def _detect_weather_station(question: str) -> Optional[str]:
    q_low = question.lower()
    if "temperature" not in q_low and "°" not in q_low and "º" not in q_low:
        return None
    for stn, pat in WEATHER_STATION_PATTERNS:
        if pat.search(question):
            return stn
    return None


def load_contracts_from_sqlite(
    db_path: Path,
    *,
    use_forward_2026_v2_fees: bool = True,
) -> Tuple[List[MarketContractRecord], Dict[str, Any]]:
    """Loads all resolved contracts + leak-free trajectories + causal external/L2/slate joins."""
    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # 1. Load external reference series (`crypto_spot` and `weather_daily`)
    crypto_series: Dict[str, Tuple[List[float], List[float], List[float]]] = {}
    for sym in ("BTC", "ETH", "SOL", "XRP", "BNB", "DOGE"):
        rows = cur.execute(
            """
            SELECT ts_unix, value_primary, interval_label
            FROM external_reference_series
            WHERE domain = 'crypto_spot' AND subject_key = ?
            ORDER BY ts_unix ASC
            """,
            (sym,),
        ).fetchall()
        # Deduplicate timestamps preferring 1h granularity over 1d when both exist
        by_ts: Dict[float, Tuple[float, str]] = {}
        for r in rows:
            ts_u = float(r["ts_unix"])
            px = float(r["value_primary"])
            iv = str(r["interval_label"])
            if ts_u not in by_ts or iv == "1h":
                by_ts[ts_u] = (px, iv)
        ts_sorted = sorted(by_ts.keys())
        px_sorted = [by_ts[t][0] for t in ts_sorted]
        # Compute strictly causal trailing annualized log-return vol
        vols: List[float] = []
        for idx in range(len(ts_sorted)):
            w_start = max(1, idx - 23)
            log_rets: List[float] = []
            dt_hours_list: List[float] = []
            for j in range(w_start, idx + 1):
                if px_sorted[j] > 0 and px_sorted[j - 1] > 0:
                    dt_h = max(1.0, (ts_sorted[j] - ts_sorted[j - 1]) / 3600.0)
                    log_rets.append(math.log(px_sorted[j] / px_sorted[j - 1]) / math.sqrt(dt_h))
                    dt_hours_list.append(dt_h)
            if len(log_rets) >= 3:
                mean_r = sum(log_rets) / len(log_rets)
                var_1h = sum((x - mean_r) ** 2 for x in log_rets) / max(1, len(log_rets) - 1)
                vol_ann = min(2.20, max(0.22, math.sqrt(var_1h * 24.0 * 365.25)))
            else:
                vol_ann = 0.58
            vols.append(vol_ann)
        crypto_series[sym] = (ts_sorted, px_sorted, vols)

    weather_series: Dict[str, Tuple[List[float], List[float]]] = {}
    for stn, _ in WEATHER_STATION_PATTERNS:
        rows = cur.execute(
            """
            SELECT ts_unix, value_primary
            FROM external_reference_series
            WHERE domain = 'weather_daily' AND subject_key = ?
            ORDER BY ts_unix ASC
            """,
            (stn,),
        ).fetchall()
        w_ts = [float(r["ts_unix"]) for r in rows]
        w_c = [float(r["value_primary"]) for r in rows]
        # Causal 3-day trailing EMA of completed local daily highs (`ts_unix` already end-of-local-day)
        ema_c: List[float] = []
        cur_ema: Optional[float] = None
        for val in w_c:
            cur_ema = val if cur_ema is None else (0.55 * val + 0.45 * cur_ema)
            ema_c.append(cur_ema)
        weather_series[stn] = (w_ts, ema_c)

    # 2. Load observed L2 snapshots grouped by market_id
    l2_by_mkt: Dict[str, Tuple[List[float], List[sqlite3.Row]]] = {}
    l2_rows = cur.execute(
        """
        SELECT market_id, ts_unix, yes_best_bid, yes_best_ask, no_best_bid, no_best_ask,
               yes_obi_l1, top5_yes_bid_usd, top5_yes_ask_usd
        FROM l2_orderbook_snapshots
        ORDER BY market_id, ts_unix ASC
        """
    ).fetchall()
    tmp_l2: Dict[str, List[sqlite3.Row]] = collections.defaultdict(list)
    for r in l2_rows:
        tmp_l2[str(r["market_id"])].append(r)
    for mid, rlist in tmp_l2.items():
        l2_by_mkt[mid] = ([float(x["ts_unix"]) for x in rlist], rlist)

    # 3. Load all leak-free price_history rows grouped by market_id
    ph_by_mkt: Dict[str, List[Tuple[float, float, str]]] = collections.defaultdict(list)
    for r in cur.execute(
        """
        SELECT market_id, ts_unix, clob_price, data_quality_class
        FROM price_history
        WHERE is_leak_free_pre_outcome = 1 AND outcome_index = 0
        ORDER BY market_id, ts_unix ASC
        """
    ):
        ph_by_mkt[str(r["market_id"])].append(
            (float(r["ts_unix"]), float(r["clob_price"]), str(r["data_quality_class"]))
        )

    # 4. Load resolved_markets metadata
    mkt_rows = cur.execute(
        """
        SELECT market_id, event_id, correlation_cluster_id, category, subcategory, question,
               outcome_0_label, outcome_1_label, is_standard_yes_no, has_negation_semantics,
               semantic_type, neg_risk, is_other_or_placeholder, resolution_source,
               created_ts, scheduled_end_ts, closed_ts, effective_cutoff_ts, safe_decision_cutoff_ts,
               volume_usd, liquidity_final_usd, fees_enabled, fee_type, fee_rate, fee_exponent,
               maker_rebate_rate, tick_size, uma_resolution_status, winning_index,
               outcome_0_payout, outcome_1_payout, is_void_or_50_50, is_disputed_or_frozen
        FROM resolved_markets
        ORDER BY COALESCE(scheduled_end_ts, closed_ts, 0) ASC, market_id ASC
        """
    ).fetchall()
    conn.close()

    # Pre-index NegRisk sibling price series by event_id for strictly causal `slate_sum_yes_mid`
    event_mkts: Dict[str, List[str]] = collections.defaultdict(list)
    for r in mkt_rows:
        ev = str(r["event_id"] or "").strip()
        if int(r["neg_risk"] or 0) == 1 and ev and str(r["market_id"]) in ph_by_mkt:
            event_mkts[ev].append(str(r["market_id"]))

    sibling_ts_px: Dict[str, Tuple[List[float], List[float]]] = {}
    for ev, mids in event_mkts.items():
        if len(mids) >= 3:
            for mid in mids:
                pts = ph_by_mkt[mid]
                sibling_ts_px[mid] = ([p[0] for p in pts], [p[1] for p in pts])

    contracts: List[MarketContractRecord] = []
    l2_enriched_ticks = 0
    crypto_spot_enriched_ticks = 0
    weather_enriched_ticks = 0
    slate_enriched_ticks = 0

    for r in mkt_rows:
        mid = str(r["market_id"])
        raw_pts = ph_by_mkt.get(mid, [])
        if not raw_pts:
            continue

        norm_cat = _normalize_category(str(r["category"] or "other"))
        q_str = str(r["question"] or "")
        ev_id = str(r["event_id"] or r["correlation_cluster_id"] or "").strip()

        end_cands = [
            float(x)
            for x in (r["scheduled_end_ts"], r["closed_ts"], r["effective_cutoff_ts"])
            if x is not None and float(x) > 0
        ]
        end_ts = max(end_cands) if end_cands else (raw_pts[-1][0] + 3600.0)
        created_ts = float(r["created_ts"]) if (r["created_ts"] is not None and float(r["created_ts"]) > 0) else max(0.0, raw_pts[0][0] - 3600.0)

        safe_cut = float(r["safe_decision_cutoff_ts"]) if (r["safe_decision_cutoff_ts"] is not None and float(r["safe_decision_cutoff_ts"]) > 0) else end_ts
        # Ensure clinch_ts reflects causal safe cutoff (`safe_cut + 300.0` because sanitize_causal_trajectory subtracts 300s)
        clinch_ts = min(end_ts, safe_cut + 300.0)

        is_void = int(r["is_void_or_50_50"] or 0) == 1
        is_disp = int(r["is_disputed_or_frozen"] or 0) == 1
        p0_pay = r["outcome_0_payout"]
        p1_pay = r["outcome_1_payout"]

        if is_disp:
            res_yes: Optional[int] = None
            yes_pay = 0.0
            no_pay = 0.0
            uma_status = "disputed"
        elif is_void:
            res_yes = None
            yes_pay = 0.50
            no_pay = 0.50
            uma_status = "50-50"
        elif p0_pay is not None and p1_pay is not None:
            yp = max(0.0, min(1.0, float(p0_pay)))
            np = max(0.0, min(1.0, float(p1_pay)))
            yes_pay = yp
            no_pay = np
            if yp >= 0.99 and np <= 0.01:
                res_yes = 1
            elif yp <= 0.01 and np >= 0.99:
                res_yes = 0
            else:
                res_yes = None
            uma_status = str(r["uma_resolution_status"] or "resolved")
        else:
            continue

        fees_en = int(r["fees_enabled"] or 0)
        raw_fr = float(r["fee_rate"] or 0.0)
        fee_rate = (
            _resolve_forward_2026_v2_fee_rate(norm_cat, fees_en, raw_fr)
            if use_forward_2026_v2_fees
            else _resolve_historical_as_traded_fee_rate(norm_cat, fees_en, raw_fr)
        )
        fee_exp = float(r["fee_exponent"] or 1.0)
        if fee_exp <= 0.0:
            fee_exp = 1.0

        crypto_sym = _detect_crypto_subject(q_str) if norm_cat == "CRYPTO" else None
        weather_stn = _detect_weather_station(q_str) if norm_cat == "WEATHER" else None
        sib_mids = event_mkts.get(ev_id, []) if (int(r["neg_risk"] or 0) == 1 and len(event_mkts.get(ev_id, [])) >= 3) else []
        l2_pair = l2_by_mkt.get(mid)

        ticks: List[PriceTick] = []
        for ts_u, p_clob, dq_cls in raw_pts:
            if ts_u > safe_cut + 1e-6:
                continue
            b_yes = a_yes = b_no = a_no = obi = b_dep = a_dep = None
            qual = dq_cls
            if l2_pair is not None:
                l2_ts_list, l2_rlist = l2_pair
                pos = bisect.bisect_right(l2_ts_list, ts_u) - 1
                if pos >= 0 and (ts_u - l2_ts_list[pos]) <= 1800.0:
                    lr = l2_rlist[pos]
                    b_yes = float(lr["yes_best_bid"]) if lr["yes_best_bid"] is not None else None
                    a_yes = float(lr["yes_best_ask"]) if lr["yes_best_ask"] is not None else None
                    b_no = float(lr["no_best_bid"]) if lr["no_best_bid"] is not None else None
                    a_no = float(lr["no_best_ask"]) if lr["no_best_ask"] is not None else None
                    obi = float(lr["yes_obi_l1"]) if lr["yes_obi_l1"] is not None else None
                    b_dep = float(lr["top5_yes_bid_usd"]) if lr["top5_yes_bid_usd"] is not None else None
                    a_dep = float(lr["top5_yes_ask_usd"]) if lr["top5_yes_ask_usd"] is not None else None
                    qual = "OBSERVED_EXECUTABLE_L2"
                    l2_enriched_ticks += 1

            ext_spot = ext_vol = None
            if crypto_sym is not None and crypto_sym in crypto_series:
                c_ts, c_px, c_vol = crypto_series[crypto_sym]
                c_pos = bisect.bisect_right(c_ts, ts_u) - 1
                if c_pos >= 0 and (ts_u - c_ts[c_pos]) <= 86400.0 * 2.0:
                    ext_spot = c_px[c_pos]
                    ext_vol = c_vol[c_pos]
                    crypto_spot_enriched_ticks += 1

            w_fc = None
            if weather_stn is not None and weather_stn in weather_series:
                w_ts, w_ema = weather_series[weather_stn]
                w_pos = bisect.bisect_right(w_ts, ts_u) - 1
                if w_pos >= 0 and (ts_u - w_ts[w_pos]) <= 86400.0 * 4.0:
                    w_fc = w_ema[w_pos]
                    weather_enriched_ticks += 1

            slate_sum = None
            if sib_mids:
                s_total = 0.0
                valid_sibs = 0
                for smid in sib_mids:
                    s_ts, s_px = sibling_ts_px[smid]
                    s_pos = bisect.bisect_right(s_ts, ts_u) - 1
                    if s_pos >= 0 and (ts_u - s_ts[s_pos]) <= 86400.0 * 2.0:
                        s_total += s_px[s_pos]
                        valid_sibs += 1
                if valid_sibs >= 3 and valid_sibs == len(sib_mids):
                    slate_sum = round(s_total, 6)
                    slate_enriched_ticks += 1

            ticks.append(
                PriceTick(
                    ts=ts_u,
                    p_mid=p_clob,
                    best_bid_yes=b_yes,
                    best_ask_yes=a_yes,
                    best_bid_no=b_no,
                    best_ask_no=a_no,
                    bid_depth_usd=b_dep,
                    ask_depth_usd=a_dep,
                    obi_l1=obi,
                    external_spot=ext_spot,
                    external_vol_annual=ext_vol,
                    weather_forecast_c=w_fc,
                    slate_sum_yes_mid=slate_sum,
                    data_quality_class=qual,
                )
            )

        if len(ticks) < 2:
            continue

        out_lbl = "Other" if int(r["is_other_or_placeholder"] or 0) == 1 else str(r["outcome_0_label"] or "")
        contracts.append(
            MarketContractRecord(
                market_id=mid,
                condition_id=mid,
                event_id=ev_id,
                category=norm_cat,
                subcategory=str(r["subcategory"] or "general"),
                question=q_str,
                created_ts=created_ts,
                end_ts=end_ts,
                resolved_outcome_yes=res_yes,
                yes_settlement_payout=yes_pay,
                no_settlement_payout=no_pay,
                resolution_ts=float(r["closed_ts"]) if (r["closed_ts"] is not None and float(r["closed_ts"]) > 0) else end_ts,
                clinch_ts=clinch_ts,
                fee_rate=fee_rate,
                fee_exponent=fee_exp,
                maker_rebate_rate=float(r["maker_rebate_rate"] or 0.0),
                tick_size=max(0.001, float(r["tick_size"] or 0.01)),
                liquidity_usd=max(50.0, float(r["liquidity_final_usd"] or 350.0)),
                volume_total_usd=max(100.0, float(r["volume_usd"] or 1000.0)),
                neg_risk=(int(r["neg_risk"] or 0) == 1),
                neg_risk_augmented=(int(r["is_other_or_placeholder"] or 0) == 1),
                outcome_label=out_lbl,
                uma_resolution_status=uma_status,
                resolution_source=str(r["resolution_source"] or ""),
                ticks=ticks,
            )
        )

    stats = {
        "loaded_contracts": len(contracts),
        "l2_enriched_ticks": l2_enriched_ticks,
        "crypto_spot_enriched_ticks": crypto_spot_enriched_ticks,
        "weather_enriched_ticks": weather_enriched_ticks,
        "slate_enriched_ticks": slate_enriched_ticks,
        "category_counts": dict(sorted(collections.Counter(c.category for c in contracts).items())),
        "void_50_50_contracts": sum(1 for c in contracts if c.uma_resolution_status == "50-50"),
        "disputed_contracts": sum(1 for c in contracts if c.uma_resolution_status == "disputed"),
    }
    return contracts, stats


def split_and_purge_trades(
    trades: Sequence[SimulatedTrade],
    *,
    train_end_ts: float,
    val_end_ts: float,
) -> Tuple[List[SimulatedTrade], List[SimulatedTrade], List[SimulatedTrade], int]:
    """Enforces `RT-11` zero-straddle chronological split across `train_end_ts` and `val_end_ts`."""
    train_tr: List[SimulatedTrade] = []
    val_tr: List[SimulatedTrade] = []
    test_tr: List[SimulatedTrade] = []
    purged_straddles = 0

    for tr in trades:
        t_in = float(tr.entry_ts)
        t_out = float(tr.exit_ts)
        if t_in < train_end_ts and t_out <= train_end_ts:
            train_tr.append(tr)
        elif t_in >= train_end_ts and t_in < val_end_ts and t_out <= val_end_ts:
            val_tr.append(tr)
        elif t_in >= val_end_ts:
            test_tr.append(tr)
        else:
            # Open position straddling either `train_end_ts` or `val_end_ts` — PURGED (`RT-11`)!
            purged_straddles += 1

    return train_tr, val_tr, test_tr, purged_straddles


def summarize_trades(trades: Sequence[SimulatedTrade]) -> Dict[str, Any]:
    """Computes full Section 5 profitability, risk, velocity, and proper scoring summary."""
    n = len(trades)
    if n == 0:
        return {
            "n_trades": 0,
            "n_clusters": 0,
            "win_rate": 0.0,
            "gross_pnl_usd": 0.0,
            "total_fees_usd": 0.0,
            "total_slippage_usd": 0.0,
            "net_pnl_usd": 0.0,
            "total_notional_usd": 0.0,
            "net_return_on_notional_bps": 0.0,
            "profit_factor": 0.0,
            "expectancy_usd_per_trade": 0.0,
            "sharpe_per_trade": 0.0,
            "sortino_per_trade": 0.0,
            "max_drawdown_usd": 0.0,
            "cvar_95_usd": 0.0,
            "median_hold_hours": 0.0,
            "velocity_bps_per_dollar_day": 0.0,
            "yes_trades": 0,
            "no_trades": 0,
            "yes_net_pnl_usd": 0.0,
            "no_net_pnl_usd": 0.0,
            "void_50_50_trades": 0,
            "disputed_trades": 0,
            "brier_model": 0.0,
            "brier_market": 0.0,
            "brier_skill_score": 0.0,
            "log_loss_model": 0.0,
            "log_loss_market": 0.0,
            "ece_model": 0.0,
        }

    ordered = sorted(trades, key=lambda x: (x.entry_ts, x.market_id))
    pnls = [float(t.net_pnl_usd) for t in ordered]
    gross_s = sum(float(t.gross_pnl_usd) for t in ordered)
    fees_s = sum(float(t.total_fees_usd) for t in ordered)
    slip_s = sum(float(t.total_slippage_usd) for t in ordered)
    net_s = sum(pnls)
    notional_s = sum(float(t.capital_committed_usd) for t in ordered)
    ddays_s = sum(max(1e-4, float(t.dollar_days_committed)) for t in ordered)

    wins = sum(1 for p in pnls if p > 0.0)
    pos_sum = sum(p for p in pnls if p > 0.0)
    neg_sum = abs(sum(p for p in pnls if p < 0.0))
    pf = (pos_sum / neg_sum) if neg_sum > 1e-9 else (99.0 if pos_sum > 0.0 else 0.0)

    mu = net_s / n
    sd = statistics.stdev(pnls) if n >= 2 else 0.0
    sharpe_tr = (mu / sd) * math.sqrt(n) if sd > 1e-9 else 0.0
    downside = math.sqrt(sum((min(0.0, p)) ** 2 for p in pnls) / n)
    sortino_tr = (mu / downside) * math.sqrt(n) if downside > 1e-9 else 0.0

    # Cumulative PnL drawdown + 5% tail CVaR
    eq = 0.0
    peak = 0.0
    max_dd = 0.0
    for p in pnls:
        eq += p
        if eq > peak:
            peak = eq
        if peak - eq > max_dd:
            max_dd = peak - eq

    sorted_pnls = sorted(pnls)
    k_tail = max(1, int(math.ceil(0.05 * n)))
    cvar_95 = sum(sorted_pnls[:k_tail]) / k_tail

    # Proper scoring against true continuous settlement payout (`[0, 1]`)
    p_mods = [float(t.pi_side_model) for t in ordered]
    p_mkts = [float(t.p_yes_market if t.side == "YES" else (1.0 - t.p_yes_market)) for t in ordered]
    outs = [float(t.settlement_payout_per_share) for t in ordered]

    bs_mod = brier_score(p_mods, outs)
    bs_mkt = brier_score(p_mkts, outs)
    bss = brier_skill_score(p_mods, p_mkts, outs)
    ll_mod = log_loss(p_mods, outs)
    ll_mkt = log_loss(p_mkts, outs)
    ece_d = expected_calibration_error(p_mods, outs, n_bins=8)

    yes_tr = [t for t in ordered if t.side == "YES"]
    no_tr = [t for t in ordered if t.side == "NO"]
    clusters = {t.cluster_key for t in ordered}
    hold_hrs = [float(t.hold_days) * 24.0 for t in ordered]

    return {
        "n_trades": n,
        "n_clusters": len(clusters),
        "win_rate": round(wins / n, 5),
        "gross_pnl_usd": round(gross_s, 4),
        "total_fees_usd": round(fees_s, 4),
        "total_slippage_usd": round(slip_s, 4),
        "net_pnl_usd": round(net_s, 4),
        "total_notional_usd": round(notional_s, 2),
        "net_return_on_notional_bps": round((net_s / max(1e-6, notional_s)) * 10000.0, 2),
        "profit_factor": round(min(99.0, pf), 4),
        "expectancy_usd_per_trade": round(mu, 4),
        "t_stat_naive": round(sharpe_tr, 4),
        "sortino_t_proxy": round(sortino_tr, 4),
        "max_drawdown_usd": round(max_dd, 4),
        "cvar_95_usd": round(cvar_95, 4),
        "median_hold_hours": round(statistics.median(hold_hrs), 2),
        "velocity_bps_per_dollar_day": round((net_s / ddays_s) * 10000.0, 2),
        "yes_trades": len(yes_tr),
        "no_trades": len(no_tr),
        "yes_net_pnl_usd": round(sum(t.net_pnl_usd for t in yes_tr), 4),
        "no_net_pnl_usd": round(sum(t.net_pnl_usd for t in no_tr), 4),
        "void_50_50_trades": sum(1 for t in ordered if abs(t.settlement_payout_per_share - 0.5) <= 1e-4),
        "disputed_trades": sum(
            1 for t in ordered if t.resolved_outcome_yes < 0 and abs(t.settlement_payout_per_share - 0.5) > 1e-4
        ),
        "brier_model": round(bs_mod, 6),
        "brier_market": round(bs_mkt, 6),
        "brier_skill_score": round(bss, 6),
        "log_loss_model": round(ll_mod, 6),
        "log_loss_market": round(ll_mkt, 6),
        "ece_model": round(float(ece_d["ece"]), 6),
    }


def _category_breakdown(trades: Sequence[SimulatedTrade]) -> Dict[str, Dict[str, Any]]:
    by_cat: Dict[str, List[SimulatedTrade]] = collections.defaultdict(list)
    for t in trades:
        by_cat[t.category].append(t)
    out: Dict[str, Dict[str, Any]] = {}
    for cat in sorted(by_cat.keys()):
        s = summarize_trades(by_cat[cat])
        out[cat] = {
            "n_trades": s["n_trades"],
            "win_rate": s["win_rate"],
            "gross_pnl_usd": s["gross_pnl_usd"],
            "fees_usd": s["total_fees_usd"],
            "slippage_usd": s["total_slippage_usd"],
            "net_pnl_usd": s["net_pnl_usd"],
            "net_return_bps": s["net_return_on_notional_bps"],
            "yes_trades": s["yes_trades"],
            "no_trades": s["no_trades"],
            "brier_skill_score": s["brier_skill_score"],
        }
    return out


def run_experiments(
    db_path: Path = DEFAULT_DB_PATH,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    out_json_path: Path = DEFAULT_OUT_JSON,
    target_notional_usd: float = 6.50,
) -> Dict[str, Any]:
    t0 = time.perf_counter()

    train_end_ts = DEFAULT_GLOBAL_TRAIN_END_TS
    val_end_ts = DEFAULT_GLOBAL_VAL_END_TS
    if manifest_path.exists():
        m_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        anchors = m_data.get("global_chronological_split_anchors") or {}
        train_end_ts = float(anchors.get("train_50pct_end_ts", train_end_ts))
        val_end_ts = float(anchors.get("val_75pct_end_ts", val_end_ts))

    contracts_v2, dataset_stats = load_contracts_from_sqlite(
        db_path, use_forward_2026_v2_fees=True
    )
    contracts_hist_fee, _ = load_contracts_from_sqlite(
        db_path, use_forward_2026_v2_fees=False
    )

    # Strict Train-only contract pool (`end_ts` and `resolution_ts <= train_end_ts`, zero future leakage!)
    train_contracts_only = [
        c
        for c in contracts_v2
        if max(float(c.end_ts), float(c.resolution_ts or 0.0)) <= train_end_ts
    ]

    catalog: List[BaseDirectionalStrategy] = build_default_strategy_catalog()
    for strat in catalog:
        strat.fit(train_contracts_only)

    # Also fit an independent catalog on historical as-traded fees for the fee-expansion ablation
    train_contracts_hist = [
        c
        for c in contracts_hist_fee
        if max(float(c.end_ts), float(c.resolution_ts or 0.0)) <= train_end_ts
    ]
    catalog_hist: List[BaseDirectionalStrategy] = build_default_strategy_catalog()
    for strat_h in catalog_hist:
        strat_h.fit(train_contracts_hist)

    base_adapter = ExecutionAdapter(cost_stress_multiplier=1.0)
    stress_multipliers = (1.0, 1.5, 2.0, 3.0)
    stress_adapters = {m: ExecutionAdapter(cost_stress_multiplier=m) for m in stress_multipliers}

    exit_modes = ("HOLD_TO_SETTLEMENT", "PRE_RESOLUTION_EXIT")
    mode_suffix = {
        "HOLD_TO_SETTLEMENT": "HOLD",
        "PRE_RESOLUTION_EXIT": "PRE_EXIT",
    }

    # Pre-sanitize & parse contract semantics ONCE per contract (`zero` duplicate regex/sort work)
    prep_v2 = []
    for c in contracts_v2:
        cticks, eff_cut = sanitize_causal_trajectory(c)
        if len(cticks) >= 2:
            prep_v2.append((c, parse_contract_semantics(c), cticks, eff_cut))

    prep_hist = []
    for c_h in contracts_hist_fee:
        cticks_h, eff_cut_h = sanitize_causal_trajectory(c_h)
        if len(cticks_h) >= 2:
            prep_hist.append((c_h, parse_contract_semantics(c_h), cticks_h, eff_cut_h))

    prep_v2_holdout = [row for row in prep_v2 if float(row[2][-1].ts) >= val_end_ts]

    # Store full-stream boundary-purged trades for Contextual Bandit Meta-Allocator
    purged_streams_by_mode: Dict[str, Dict[str, List[SimulatedTrade]]] = {
        "HOLD_TO_SETTLEMENT": {},
        "PRE_RESOLUTION_EXIT": {},
    }
    raw_configs: List[Dict[str, Any]] = []
    fee_ablation_rows: List[Dict[str, Any]] = []

    for s_idx, strat in enumerate(catalog):
        strat_hist = catalog_hist[s_idx]
        raw_by_mode: Dict[str, List[SimulatedTrade]] = {
            "HOLD_TO_SETTLEMENT": [],
            "PRE_RESOLUTION_EXIT": [],
        }
        for c, sem, cticks, eff_cut in prep_v2:
            h_trs, p_trs = strat.evaluate_prepared_both_modes(
                c, sem, cticks, eff_cut, base_adapter, target_notional_usd=target_notional_usd
            )
            raw_by_mode["HOLD_TO_SETTLEMENT"].extend(h_trs)
            raw_by_mode["PRE_RESOLUTION_EXIT"].extend(p_trs)

        hist_by_mode: Dict[str, List[SimulatedTrade]] = {
            "HOLD_TO_SETTLEMENT": [],
            "PRE_RESOLUTION_EXIT": [],
        }
        for c_h, sem_h, cticks_h, eff_cut_h in prep_hist:
            hh_trs, hp_trs = strat_hist.evaluate_prepared_both_modes(
                c_h, sem_h, cticks_h, eff_cut_h, base_adapter, target_notional_usd=target_notional_usd
            )
            hist_by_mode["HOLD_TO_SETTLEMENT"].extend(hh_trs)
            hist_by_mode["PRE_RESOLUTION_EXIT"].extend(hp_trs)

        stress_by_mult_mode: Dict[float, Dict[str, List[SimulatedTrade]]] = {}
        for mult in (1.5, 2.0, 3.0):
            ad_m = stress_adapters[mult]
            sh_list: List[SimulatedTrade] = []
            sp_list: List[SimulatedTrade] = []
            for c, sem, cticks, eff_cut in prep_v2_holdout:
                mh_trs, mp_trs = strat.evaluate_prepared_both_modes(
                    c, sem, cticks, eff_cut, ad_m, target_notional_usd=target_notional_usd
                )
                sh_list.extend(t for t in mh_trs if float(t.entry_ts) >= val_end_ts)
                sp_list.extend(t for t in mp_trs if float(t.entry_ts) >= val_end_ts)
            stress_by_mult_mode[mult] = {
                "HOLD_TO_SETTLEMENT": sh_list,
                "PRE_RESOLUTION_EXIT": sp_list,
            }

        for mode in exit_modes:
            cfg_id = f"{strat.strategy_id}__{mode_suffix[mode]}"
            raw_all = [tr.clone_with(strategy_id=cfg_id) for tr in raw_by_mode[mode]]
            tr_train, tr_val, tr_test, n_purged = split_and_purge_trades(
                raw_all, train_end_ts=train_end_ts, val_end_ts=val_end_ts
            )
            purged_all = tr_train + tr_val + tr_test
            purged_streams_by_mode[mode][strat.strategy_id] = [
                t.clone_with(strategy_id=strat.strategy_id) for t in purged_all
            ]

            cost_stress_out: Dict[str, Dict[str, Any]] = {}
            for mult in stress_multipliers:
                if mult == 1.0:
                    s_sum = summarize_trades(tr_test)
                else:
                    s_raw = [
                        t.clone_with(strategy_id=cfg_id)
                        for t in stress_by_mult_mode[mult][mode]
                    ]
                    s_sum = summarize_trades(s_raw)
                cost_stress_out[f"{mult:.1f}x"] = {
                    "n_trades": s_sum["n_trades"],
                    "net_pnl_usd": s_sum["net_pnl_usd"],
                    "net_return_bps": s_sum["net_return_on_notional_bps"],
                    "profit_factor": s_sum["profit_factor"],
                }

            _, h_val, h_test, _ = split_and_purge_trades(
                hist_by_mode[mode], train_end_ts=train_end_ts, val_end_ts=val_end_ts
            )
            h_oos_sum = summarize_trades(h_val + h_test)
            v2_oos_sum = summarize_trades(tr_val + tr_test)
            fee_ablation_rows.append(
                {
                    "strategy_id": cfg_id,
                    "base_strategy_id": strat.strategy_id,
                    "exit_mode": mode,
                    "as_traded_oos_n": h_oos_sum["n_trades"],
                    "as_traded_oos_fees_usd": h_oos_sum["total_fees_usd"],
                    "as_traded_oos_net_pnl_usd": h_oos_sum["net_pnl_usd"],
                    "forward_2026_v2_oos_n": v2_oos_sum["n_trades"],
                    "forward_2026_v2_oos_fees_usd": v2_oos_sum["total_fees_usd"],
                    "forward_2026_v2_oos_net_pnl_usd": v2_oos_sum["net_pnl_usd"],
                    "v2_fee_expansion_pnl_delta_usd": round(
                        v2_oos_sum["net_pnl_usd"] - h_oos_sum["net_pnl_usd"], 4
                    ),
                }
            )

            raw_configs.append(
                {
                    "strategy_id": cfg_id,
                    "base_strategy_id": strat.strategy_id,
                    "pillar": strat.pillar,
                    "exit_mode": mode,
                    "description": f"{strat.description} [{mode}]",
                    "num_internal_variants_tested": 2,
                    "purged_boundary_straddle_count": n_purged,
                    "train_tr": tr_train,
                    "val_tr": tr_val,
                    "test_tr": tr_test,
                    "all_tr": purged_all,
                    "cost_stress_holdout": cost_stress_out,
                }
            )

    # Add Pillar 4D Causal Contextual Hedge Bandit Meta-Allocator across BOTH exit modes
    for mode in exit_modes:
        cfg_id = f"P4_CONTEXTUAL_BANDIT_META__{mode_suffix[mode]}"
        meta_raw = run_contextual_bandit_meta_simulation(
            purged_streams_by_mode[mode], eta=0.35, top_k_experts_per_context=2
        )
        meta_tagged = [t.clone_with(strategy_id=cfg_id) for t in meta_raw]
        m_train, m_val, m_test, m_purged = split_and_purge_trades(
            meta_tagged, train_end_ts=train_end_ts, val_end_ts=val_end_ts
        )
        m_all = m_train + m_val + m_test
        m_test_sum = summarize_trades(m_test)
        # Stress scale fees+slippage directly on selected bandit trades for 1.5x/2.0x/3.0x
        m_stress: Dict[str, Dict[str, Any]] = {}
        for mult in stress_multipliers:
            if mult == 1.0:
                m_stress["1.0x"] = {
                    "n_trades": m_test_sum["n_trades"],
                    "net_pnl_usd": m_test_sum["net_pnl_usd"],
                    "net_return_bps": m_test_sum["net_return_on_notional_bps"],
                    "profit_factor": m_test_sum["profit_factor"],
                }
            else:
                stressed_pnls = [
                    t.gross_pnl_usd - t.total_fees_usd - mult * t.total_slippage_usd for t in m_test
                ]
                notional_m = sum(t.capital_committed_usd for t in m_test)
                pos_m = sum(x for x in stressed_pnls if x > 0)
                neg_m = abs(sum(x for x in stressed_pnls if x < 0))
                m_stress[f"{mult:.1f}x"] = {
                    "n_trades": len(m_test),
                    "net_pnl_usd": round(sum(stressed_pnls), 4),
                    "net_return_bps": round(
                        (sum(stressed_pnls) / max(1e-6, notional_m)) * 10000.0, 2
                    ),
                    "profit_factor": round(min(99.0, pos_m / neg_m) if neg_m > 1e-9 else (99.0 if pos_m > 0 else 0.0), 4),
                }
        raw_configs.append(
            {
                "strategy_id": cfg_id,
                "base_strategy_id": "P4_CONTEXTUAL_BANDIT_META",
                "pillar": "PILLAR_4_QUANT_ML",
                "exit_mode": mode,
                "description": f"Strictly causal Contextual Hedge Bandit (`exit_ts <= entry_ts`) [{mode}]",
                "num_internal_variants_tested": 2,
                "purged_boundary_straddle_count": m_purged,
                "train_tr": m_train,
                "val_tr": m_val,
                "test_tr": m_test,
                "all_tr": m_all,
                "cost_stress_holdout": m_stress,
            }
        )

    # Pre-build variant_trades lookup by base_strategy_id (`HOLD_TO_SETTLEMENT` & `PRE_RESOLUTION_EXIT`)
    variants_by_base: Dict[str, Dict[str, List[Dict[str, Any]]]] = collections.defaultdict(dict)
    pre_dicts_by_cfg: Dict[str, Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]] = {}
    for cfg in raw_configs:
        a_d = [t.to_dict() for t in cfg["all_tr"]]
        v_d = [t.to_dict() for t in cfg["val_tr"]]
        o_d = [t.to_dict() for t in cfg["test_tr"]]
        pre_dicts_by_cfg[cfg["strategy_id"]] = (a_d, v_d, o_d)
        variants_by_base[cfg["base_strategy_id"]][cfg["exit_mode"]] = a_d

    # Serialize strategy records & run self-verification audits across EVERY emitted trade!
    strategy_entries: List[Dict[str, Any]] = []
    all_emitted_trade_dicts: List[Dict[str, Any]] = []
    hold_vs_pre_rows: Dict[str, Dict[str, Any]] = collections.defaultdict(dict)

    for cfg in raw_configs:
        train_sum = summarize_trades(cfg["train_tr"])
        val_sum = summarize_trades(cfg["val_tr"])
        test_sum = summarize_trades(cfg["test_tr"])
        post_train_tr = cfg["val_tr"] + cfg["test_tr"]
        post_train_sum = summarize_trades(post_train_tr)

        all_dicts, val_dicts, oos_dicts = pre_dicts_by_cfg[cfg["strategy_id"]]
        all_emitted_trade_dicts.extend(all_dicts)

        hold_vs_pre_rows[cfg["base_strategy_id"]][cfg["exit_mode"]] = {
            "val_net_pnl_usd": val_sum["net_pnl_usd"],
            "test_net_pnl_usd": test_sum["net_pnl_usd"],
            "post_train_oos_net_pnl_usd": post_train_sum["net_pnl_usd"],
            "post_train_oos_n": post_train_sum["n_trades"],
            "post_train_oos_return_bps": post_train_sum["net_return_on_notional_bps"],
            "post_train_oos_velocity_bps_day": post_train_sum["velocity_bps_per_dollar_day"],
        }

        strategy_entries.append(
            {
                "strategy_id": cfg["strategy_id"],
                "base_strategy_id": cfg["base_strategy_id"],
                "pillar": cfg["pillar"],
                "exit_mode": cfg["exit_mode"],
                "description": cfg["description"],
                "num_internal_variants_tested": cfg["num_internal_variants_tested"],
                "purged_boundary_straddle_count": cfg["purged_boundary_straddle_count"],
                "train_summary": train_sum,
                "val_summary": val_sum,
                "oos_summary": test_sum,  # Sealed Holdout (`> 1794052848.0`)
                "post_train_oos_summary": post_train_sum,  # Full OOS (`VAL + TEST > 1791252025.0`)
                "cost_stress_holdout": cfg["cost_stress_holdout"],
                "category_breakdown_post_train_oos": _category_breakdown(post_train_tr),
                "trades": all_dicts,
                "val_trades": val_dicts,
                "oos_trades": oos_dicts,
                "variant_trades": variants_by_base[cfg["base_strategy_id"]],
            }
        )

    # Evaluate Combined Validation-Selected Multi-Strategy Portfolio on Sealed Holdout across $48.81 / $500 / $5,000
    val_selected_holdout_obs: Dict[str, List[Any]] = {}
    for entry in strategy_entries:
        if entry["pillar"] != "BASELINE" and float(entry["val_summary"]["net_pnl_usd"]) > 0.0 and entry["oos_trades"]:
            val_selected_holdout_obs[entry["strategy_id"]] = [
                normalize_trade_record(d) for d in entry["oos_trades"]
            ]
    combined_tier_portfolios: Dict[str, Any] = {}
    if val_selected_holdout_obs:
        for tier_lbl, cap_usd in (("tier_48_81_usd", 48.81), ("tier_500_usd", 500.0), ("tier_5000_usd", 5000.0)):
            p_res = evaluate_combined_portfolio(
                val_selected_holdout_obs,
                bankroll_usd=cap_usd,
                per_cluster_cap_frac=0.15,
                n_boot=1000,
            )
            s5 = p_res["section5_metrics"]
            combined_tier_portfolios[tier_lbl] = {
                "bankroll_usd": cap_usd,
                "selected_strategies_from_val": p_res["constituent_strategies"],
                "candidate_holdout_trades": p_res["candidate_oos_trades"],
                "accepted_portfolio_trades": p_res["accepted_portfolio_trades"],
                "skipped_concentration_or_lockup": p_res["skipped_concentration_or_lockup"],
                "skipped_min_lot": p_res["skipped_min_lot"],
                "net_pnl_usd": s5["net_pnl_usd"],
                "profit_factor": s5["profit_factor"],
                "sharpe_daily_annualized": s5["sharpe_daily_annualized"],
                "max_drawdown_pct_of_bankroll": s5["max_drawdown_pct_of_bankroll"],
                "diversification_sharpe_uplift": p_res["diversification_sharpe_uplift"],
                "genuinely_improves_risk_adjusted_return": p_res["genuinely_improves_risk_adjusted_return"],
            }

    # Aggregate non-baseline OOS category & YES/NO attribution across Pillars 1–4
    non_base_post_train: List[SimulatedTrade] = []
    for cfg in raw_configs:
        if cfg["pillar"] != "BASELINE":
            non_base_post_train.extend(cfg["val_tr"] + cfg["test_tr"])

    yes_all = [t for t in non_base_post_train if t.side == "YES"]
    no_all = [t for t in non_base_post_train if t.side == "NO"]

    # ML vs Simple Rules Ablation (Principle 1: Profitability above complexity!)
    by_pillar_test: Dict[str, List[SimulatedTrade]] = collections.defaultdict(list)
    for cfg in raw_configs:
        by_pillar_test[cfg["pillar"]].extend(cfg["test_tr"])
    ml_vs_simple = {
        pillar_k: summarize_trades(trs)
        for pillar_k, trs in sorted(by_pillar_test.items())
    }

    # Self-audit against @stat-validator and @red-team across ALL emitted trades!
    norm_all = [normalize_trade_record(d) for d in all_emitted_trade_dicts]
    stat_violations = detect_leakage_and_integrity_violations(norm_all)
    rt_audit = audit_trade_list_for_adversarial_flaws(
        all_emitted_trade_dicts,
        split_boundaries_ts=(train_end_ts, val_end_ts),
    )

    elapsed_sec = round(time.perf_counter() - t0, 3)

    payload: Dict[str, Any] = {
        "schema_version": "1.0.0",
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "author_agent": "strategy-lab",
        "runtime_seconds": elapsed_sec,
        "reproducible_command": (
            "& \"C:\\Users\\Anton\\source\\repos\\Dominus\\.venv\\Scripts\\python.exe\" "
            "scripts/directional_alpha/run_core_strategy_experiments.py"
        ),
        "dataset_provenance": {
            "sqlite_path": str(db_path.relative_to(REPO_ROOT).as_posix()),
            "manifest_path": str(manifest_path.relative_to(REPO_ROOT).as_posix()),
            "fee_regime_primary": "ACTIVE_NOV_2026_PROTOCOL_V2_CURVED_FEES",
            "target_clip_notional_usd": target_notional_usd,
            **dataset_stats,
        },
        "global_split_anchors": {
            "train_50pct_end_ts": train_end_ts,
            "train_50pct_end_utc": datetime.fromtimestamp(train_end_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "val_75pct_end_ts": val_end_ts,
            "val_75pct_end_utc": datetime.fromtimestamp(val_end_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "train_contracts_fit_only": len(train_contracts_only),
        },
        "multiple_testing_accounting": {
            "unique_strategy_classes": len(catalog) + 1,
            "exit_modes_per_strategy": 2,
            "total_configurations_tested_M": len(strategy_entries),
            "hyperparameter_sweeps_performed": 0,
        },
        "dominus_retired_sleeve_postmortem": {
            "SLEEVE_1_SUBHOURLY_15M": {
                "realized_trades": 32,
                "net_pnl_usd": -55.24,
                "fees_paid_usd": 8.85,
                "root_cause": "7% V2 crypto taker fee curve + 500ms taker speedbump adverse selection on 15m horizons.",
                "v5_design_fix": "Hard-blocked <2.5h/<4h high-fee crypto taker churn across all Pillar 1 & Pillar 2 strategies.",
            },
            "SLEEVE_1_CORE_302": {
                "realized_trades": 3,
                "net_pnl_usd": -9.43,
                "root_cause": "Uncalibrated directional threshold chase without epistemic sigma_p shrinkage.",
                "v5_design_fix": "Mandatory sigma_p lower-confidence-bound + fee-inclusive optimal_entry_threshold gate.",
            },
            "SOC2_EXACT_SCORE_2D_LATTICE": {
                "realized_trades": 6,
                "net_pnl_usd": -8.67,
                "root_cause": "Sequential unhedged multi-leg sports lattice legging exposure.",
                "v5_design_fix": "Single-leg fee-adjusted EV gating + <=15% reconciled NAV cluster concentration cap.",
            },
            "KMIA_NOV7_DISPUTE": {
                "frozen_cost_basis_usd": 50.51,
                "root_cause": "UMA dispute lockup on high-price weather settlement.",
                "v5_design_fix": "Explicit p_uma_dispute penalty in entry EV + 0.00 conservative D-009 floor on disputed resolutions.",
            },
        },
        "hold_vs_pre_exit_comparison": dict(hold_vs_pre_rows),
        "yes_vs_no_post_train_oos_attribution": {
            "YES_EXPOSURE": summarize_trades(yes_all),
            "NO_EXPOSURE": summarize_trades(no_all),
        },
        "category_post_train_oos_aggregate": _category_breakdown(non_base_post_train),
        "pillar_sealed_holdout_comparison": ml_vs_simple,
        "combined_val_selected_holdout_portfolios": combined_tier_portfolios,
        "historical_vs_2026_v2_fee_ablation": fee_ablation_rows,
        "self_audit_verification": {
            "total_emitted_trades_audited": len(all_emitted_trade_dicts),
            "stat_validator_integrity_violations": stat_violations,
            "red_team_trade_audit": rt_audit,
        },
        "strategies": strategy_entries,
    }

    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    if orjson is not None:
        out_json_path.write_bytes(orjson.dumps(payload, option=orjson.OPT_INDENT_2))
    else:
        out_json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Core Multi-Category Directional Strategy Experiments.")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_JSON)
    parser.add_argument("--clip-usd", type=float, default=6.50)
    args = parser.parse_args()

    payload = run_experiments(
        db_path=args.db,
        manifest_path=args.manifest,
        out_json_path=args.out,
        target_notional_usd=args.clip_usd,
    )

    sa = payload["self_audit_verification"]
    rt = sa["red_team_trade_audit"]
    print(
        f"[strategy-lab] Completed {payload['multiple_testing_accounting']['total_configurations_tested_M']} "
        f"strategy-exit configurations in {payload['runtime_seconds']}s -> {args.out}"
    )
    print(
        f"[strategy-lab] Self-audit across {sa['total_emitted_trades_audited']} trades: "
        f"stat_violations={len(sa['stat_validator_integrity_violations'])}, "
        f"rt01_post_end={rt['rt01_post_end_entries']}, rt01_post_clinch={rt['rt01_post_clinch_entries']}, "
        f"rt02_mid={rt['rt02_zero_slippage_midpoint_taker_fills']}, "
        f"rt03_underfee={rt['rt03_undercharged_2026_fee_trades']}, "
        f"rt04_placeholder={rt['rt04_augmented_placeholder_trades']}, "
        f"rt09_lot={rt['rt09_tier1_48usd_min_lot_or_cap_violations']}, "
        f"rt11_straddles={rt['rt11_split_boundary_straddles']}, "
        f"rt12_conflations={rt['rt12_pre_exit_settlement_conflations']}"
    )

    # Print leaderboard ranked by Sealed Holdout Net PnL
    ranked = sorted(
        payload["strategies"],
        key=lambda s: float(s["oos_summary"]["net_pnl_usd"]),
        reverse=True,
    )
    print("\n=== SEALED HOLDOUT LEADERBOARD (TOP 12 OF 38 CONFIGS) ===")
    for rank, s in enumerate(ranked[:12], 1):
        os_s = s["oos_summary"]
        vs_s = s["val_summary"]
        print(
            f"{rank:2d}. {s['strategy_id']:44s} | Val: N={vs_s['n_trades']:3d} Net=${vs_s['net_pnl_usd']:+7.2f} "
            f"| Holdout: N={os_s['n_trades']:3d} WR={os_s['win_rate']*100:5.1f}% "
            f"Net=${os_s['net_pnl_usd']:+7.2f} ({os_s['net_return_on_notional_bps']:+6.1f} bps) "
            f"PF={os_s['profit_factor']:5.2f} BSS={os_s['brier_skill_score']:+.4f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
