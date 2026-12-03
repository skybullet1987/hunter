"""Phase 7 Pure-Stdlib Real-Mainnet L2 Microstructure & Execution Optimizer.

Reads the live append-only Hyperliquid Mainnet SQLite database (``ws_microstructure.sqlite``,
strictly opened read-only via ``mode=ro`` so live WebSocket recording is never blocked) and
computes zero-lookahead empirical microstructure analytics:

  1. Per-coin Mainnet BBO spread distribution (p50/p90/p99 bps), top-of-book depth ($),
     1m USD trade flow, and funding-rate dispersion across all tracked blue-chip coins.
  2. Zero-lookahead passive ``Alo`` fill-probability, paired 2-leg anti-legging breakdown
     (Both Alo / 1 Alo + 1 Ioc Hedge / Neither Filled No-Chase), drift slippage, and
     5-minute post-fill adverse-selection curve across Wait TTLs (30s..300s), stratified
     across BOTH calm markets AND high-volatility cascade shocks (|2h move| >= 1.5%).
  3. Recommended optimal ``alo_entry_wait_sec`` TTL maximizing net post-cost capture
     (maker/taker fees + anti-legging Ioc drift + adverse selection).
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import math
from pathlib import Path
import sqlite3
from typing import Any, Sequence

from src.hyperliquid_rv.exchange.specs import FeeSchedule


@dataclass(frozen=True)
class CoinMicrostructureStats:
    coin: str
    l2_samples: int
    spread_p50_bps: float
    spread_p90_bps: float
    spread_p99_bps: float
    median_top_depth_usd: float
    avg_1m_vol_usd: float
    avg_abs_funding_bps_hr: float
    pct_under_5bps_spread: float
    execution_tier: str


@dataclass(frozen=True)
class TtlExecutionMetrics:
    ttl_sec: int
    regime: str
    trials: int
    single_leg_alo_fill_pct: float
    pair_both_alo_pct: float
    pair_one_alo_one_ioc_pct: float
    pair_neither_skip_pct: float
    effective_maker_leg_share_pct: float
    avg_ioc_hedge_drift_bps: float
    avg_entry_cost_bps_executed: float
    avg_5m_adverse_selection_bps: float
    total_implementation_shortfall_bps: float


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    n = len(sorted_vals)
    idx = min(n - 1, max(0, int(round(q * (n - 1)))))
    return float(sorted_vals[idx])


def _open_readonly(sqlite_path: Path) -> sqlite3.Connection:
    resolved = sqlite_path.resolve()
    uri = f"file:{resolved.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=15.0)
    conn.execute("PRAGMA query_only=ON;")
    return conn


def _classify_tier(p50_bps: float, p90_bps: float, med_depth_usd: float) -> str:
    if p50_bps <= 2.5 and p90_bps <= 5.0 and med_depth_usd >= 10_000.0:
        return "TIER_1_ULTRA_TIGHT"
    if p50_bps <= 5.0 and p90_bps <= 10.0 and med_depth_usd >= 3_000.0:
        return "TIER_2_LIQUID"
    if p50_bps <= 10.0 and med_depth_usd >= 1_000.0:
        return "TIER_3_MODERATE"
    return "TIER_4_GUARD_WIDE"


def analyze_mainnet_microstructure(
    sqlite_path: Path,
    *,
    ttl_grid_sec: Sequence[int] = (30, 60, 90, 120, 180, 300),
    sample_stride_ticks: int = 4,
    max_coins: int = 40,
    fee_schedule: FeeSchedule | None = None,
) -> dict[str, Any]:
    """Run full zero-lookahead microstructure & Alo TTL audit on live recorded Mainnet SQLite."""
    fees = fee_schedule or FeeSchedule()
    maker_bps = fees.effective_rate(is_spot=False, is_maker=True) * 10_000.0
    taker_bps = fees.effective_rate(is_spot=False, is_maker=False) * 10_000.0

    with closing(_open_readonly(sqlite_path)) as conn:
        l2_count, n_coins, min_ts, max_ts = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT coin), MIN(ts_ms), MAX(ts_ms) FROM ws_l2_ticks"
        ).fetchone()
        ctx_count = int(conn.execute("SELECT COUNT(*) FROM ws_ctx_ticks").fetchone()[0])
        tr_count = int(conn.execute("SELECT COUNT(*) FROM ws_trade_1m_bars").fetchone()[0])

        if not l2_count or min_ts is None or max_ts is None:
            return {
                "sqlite_path": str(sqlite_path),
                "total_rows": 0,
                "span_hours": 0.0,
                "coin_stats": [],
                "ttl_analysis": [],
                "recommended_ttl_sec": 60,
            }

        # 1) Load 1m average USD trade volume & average abs funding per coin
        vol_map: dict[str, float] = {}
        for coin, avg_v in conn.execute(
            "SELECT coin, AVG(total_vol_usd) FROM ws_trade_1m_bars GROUP BY coin"
        ).fetchall():
            vol_map[str(coin)] = float(avg_v or 0.0)

        fund_map: dict[str, float] = {}
        for coin, avg_af in conn.execute(
            "SELECT coin, AVG(ABS(funding_rate)) * 10000.0 FROM ws_ctx_ticks GROUP BY coin"
        ).fetchall():
            fund_map[str(coin)] = float(avg_af or 0.0)

        # 2) Load L2 time series grouped by coin (sorted chronologically)
        coin_rows = conn.execute(
            "SELECT coin, COUNT(*) as cnt FROM ws_l2_ticks GROUP BY coin ORDER BY cnt DESC LIMIT ?",
            (int(max_coins),),
        ).fetchall()
        coins = sorted(str(r[0]) for r in coin_rows if int(r[1]) >= 20)

        l2_series: dict[str, list[tuple[int, float, float, float, float, float]]] = {}
        coin_stats: list[CoinMicrostructureStats] = []
        for coin in coins:
            rows = conn.execute(
                "SELECT ts_ms, best_bid, best_ask, mid_px, spread_bps, (bid_depth_usd + ask_depth_usd) * 0.5 "
                "FROM ws_l2_ticks WHERE coin = ? ORDER BY ts_ms ASC",
                (coin,),
            ).fetchall()
            series = [
                (int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]))
                for r in rows
                if float(r[1]) > 0.0 and float(r[2]) > float(r[1])
            ]
            if len(series) < 20:
                continue
            l2_series[coin] = series
            spreads = sorted(x[4] for x in series)
            depths = sorted(x[5] for x in series)
            p50_sp = _percentile(spreads, 0.50)
            p90_sp = _percentile(spreads, 0.90)
            p99_sp = _percentile(spreads, 0.99)
            med_d = _percentile(depths, 0.50)
            under5 = (sum(1 for s in spreads if s <= 5.0) / float(len(spreads))) * 100.0
            coin_stats.append(
                CoinMicrostructureStats(
                    coin=coin,
                    l2_samples=len(series),
                    spread_p50_bps=round(p50_sp, 3),
                    spread_p90_bps=round(p90_sp, 3),
                    spread_p99_bps=round(p99_sp, 3),
                    median_top_depth_usd=round(med_d, 1),
                    avg_1m_vol_usd=round(vol_map.get(coin, 0.0), 1),
                    avg_abs_funding_bps_hr=round(fund_map.get(coin, 0.0), 4),
                    pct_under_5bps_spread=round(under5, 1),
                    execution_tier=_classify_tier(p50_sp, p90_sp, med_d),
                )
            )

    coin_stats.sort(key=lambda s: (s.spread_p50_bps, -s.median_top_depth_usd, s.coin))

    # 3) Zero-lookahead Alo Fill & Adverse Selection Simulation across Wait TTLs
    # For each sampled tick i in a coin's L2 series (strictly evaluating future j > i):
    #   - Check if this tick is in a high-vol shock regime (|2h move| >= 1.5%, i.e., ~240 ticks back)
    #   - Test passive Alo Buy at best_bid[i] and Alo Sell at best_ask[i]
    #   - Record fill time, fill status across each TTL, IOC hedge drift if unfilled at TTL,
    #     and 5-minute post-fill adverse selection!
    max_ttl_ms = max(int(t) for t in ttl_grid_sec) * 1000
    adv_horizon_ms = 300_000  # 5m post-fill markout
    stride = max(1, int(sample_stride_ticks))

    # Accumulators: (regime, ttl_sec) -> stats
    # Store per-sample single-leg outcomes to evaluate paired 2-leg anti-legging probability analytically & empirically
    acc: dict[tuple[str, int], dict[str, float]] = {}
    for reg in ("ALL_TAPE", "SHOCK_MOVE_GE_1_5PCT"):
        for ttl in ttl_grid_sec:
            acc[(reg, int(ttl))] = {
                "n": 0.0,
                "filled": 0.0,
                "ioc_drift_sum": 0.0,
                "ioc_count": 0.0,
                "adv_sel_sum": 0.0,
                "adv_sel_cnt": 0.0,
                "spread_sum": 0.0,
            }

    for coin, ser in l2_series.items():
        n_s = len(ser)
        if n_s < 30:
            continue
        # Two-pointer index for ~2h lookback (7,200,000 ms)
        lb_ptr = 0
        for i in range(0, n_s - 12, stride):
            ts_i, bid_i, ask_i, mid_i, sp_i, _ = ser[i]
            # Advance 2h lookback pointer causally (strictly <= ts_i - 7_200_000)
            target_2h = ts_i - 7_200_000
            while lb_ptr + 1 < i and ser[lb_ptr + 1][0] <= target_2h:
                lb_ptr += 1
            is_shock = False
            if (ts_i - ser[lb_ptr][0]) >= 3_600_000 and ser[lb_ptr][3] > 0.0:
                ret_2h = abs(math.log(mid_i / ser[lb_ptr][3]))
                is_shock = ret_2h >= 0.015

            # Scan forward strictly for j > i up to ts_i + max_ttl_ms + adv_horizon_ms
            buy_fill_dt_ms: int | None = None
            buy_fill_ts_ms: int | None = None
            sell_fill_dt_ms: int | None = None
            sell_fill_ts_ms: int | None = None

            # Track future snapshots at each TTL deadline and post-fill 5m markout
            future_pts: list[tuple[int, float, float, float]] = []
            end_scan = ts_i + max_ttl_ms + adv_horizon_ms + 60_000
            for j in range(i + 1, n_s):
                ts_j, bid_j, ask_j, mid_j, _, _ = ser[j]
                if ts_j - ts_i > 600_000 and len(future_pts) == 0:
                    break  # large recording gap; skip contaminated sample
                if ts_j > end_scan:
                    break
                future_pts.append((ts_j, bid_j, ask_j, mid_j))
                dt_ms = ts_j - ts_i
                if dt_ms <= max_ttl_ms:
                    if buy_fill_dt_ms is None and (ask_j <= bid_i or bid_j < bid_i):
                        buy_fill_dt_ms = dt_ms
                        buy_fill_ts_ms = ts_j
                    if sell_fill_dt_ms is None and (bid_j >= ask_i or ask_j > ask_i):
                        sell_fill_dt_ms = dt_ms
                        sell_fill_ts_ms = ts_j

            if not future_pts or (future_pts[-1][0] - ts_i) < max_ttl_ms:
                continue

            # Helper to find first mid strictly >= target_ts (within +90s freshness)
            def _mid_at(target_ms: int) -> tuple[float, float, float] | None:
                for tj, bj, aj, mj in future_pts:
                    if tj >= target_ms:
                        if tj - target_ms <= 90_000:
                            return bj, aj, mj
                        return None
                return None

            regimes = ("ALL_TAPE", "SHOCK_MOVE_GE_1_5PCT") if is_shock else ("ALL_TAPE",)

            # Evaluate both passive Buy@Bid and passive Sell@Ask symmetrically
            for is_buy, fill_dt, fill_ts in (
                (True, buy_fill_dt_ms, buy_fill_ts_ms),
                (False, sell_fill_dt_ms, sell_fill_ts_ms),
            ):
                for ttl in ttl_grid_sec:
                    ttl_ms = int(ttl) * 1000
                    filled = fill_dt is not None and fill_dt <= ttl_ms
                    # Compute adverse selection if filled (5m markout vs entry limit price)
                    adv_bps = 0.0
                    has_adv = False
                    if filled and fill_ts is not None:
                        m5 = _mid_at(fill_ts + adv_horizon_ms)
                        if m5 is not None:
                            _, _, mid_5m = m5
                            # Positive adv_bps = price moved AGAINST us after passive fill
                            if is_buy:
                                adv_bps = ((bid_i - mid_5m) / mid_i) * 10_000.0
                            else:
                                adv_bps = ((mid_5m - ask_i) / mid_i) * 10_000.0
                            has_adv = True

                    # Compute anti-legging IOC hedge drift if UNFILLED at TTL deadline
                    ioc_drift_bps = 0.0
                    has_ioc = False
                    if not filled:
                        m_ttl = _mid_at(ts_i + ttl_ms)
                        if m_ttl is not None:
                            b_ttl, a_ttl, _ = m_ttl
                            # Cost of sweeping opposite side at TTL vs original signal mid_i
                            if is_buy:
                                ioc_drift_bps = ((a_ttl - mid_i) / mid_i) * 10_000.0
                            else:
                                ioc_drift_bps = ((mid_i - b_ttl) / mid_i) * 10_000.0
                            has_ioc = True

                    for reg in regimes:
                        st = acc[(reg, int(ttl))]
                        st["n"] += 1.0
                        st["spread_sum"] += sp_i
                        if filled:
                            st["filled"] += 1.0
                            if has_adv:
                                st["adv_sel_sum"] += adv_bps
                                st["adv_sel_cnt"] += 1.0
                        elif has_ioc:
                            st["ioc_drift_sum"] += ioc_drift_bps
                            st["ioc_count"] += 1.0

    # 4) Assemble TTL Execution Metrics (exact paired 2-leg anti-legging math!)
    ttl_rows: list[TtlExecutionMetrics] = []
    for reg in ("ALL_TAPE", "SHOCK_MOVE_GE_1_5PCT"):
        for ttl in ttl_grid_sec:
            st = acc[(reg, int(ttl))]
            n_tot = max(1.0, st["n"])
            p = st["filled"] / n_tot
            p_both = p * p
            p_one = 2.0 * p * (1.0 - p)
            p_skip = (1.0 - p) * (1.0 - p)
            p_exec = max(1e-9, p_both + p_one)

            # Among executed pairs (Both Alo or 1 Alo + 1 Ioc Hedge):
            # Maker share = (2*p_both + 1*p_one) / (2*p_exec)
            maker_share = (2.0 * p_both + p_one) / (2.0 * p_exec)
            avg_sp = st["spread_sum"] / n_tot
            avg_ioc_drift = (st["ioc_drift_sum"] / st["ioc_count"]) if st["ioc_count"] > 0 else (0.5 * avg_sp)
            avg_adv = (st["adv_sel_sum"] / st["adv_sel_cnt"]) if st["adv_sel_cnt"] > 0 else 0.0

            # Per-leg entry cost vs signal mid:
            #   Alo leg: maker_bps - 0.5*avg_sp (earns half-spread vs mid!)
            #   Ioc leg (when 1 fills & 1 hedges): taker_bps + avg_ioc_drift
            alo_leg_cost = maker_bps - 0.5 * avg_sp
            ioc_leg_cost = taker_bps + avg_ioc_drift
            avg_entry_cost = maker_share * alo_leg_cost + (1.0 - maker_share) * ioc_leg_cost
            # Total implementation shortfall = entry fee/spread/drift + maker_share * adverse_selection
            tot_shortfall = avg_entry_cost + maker_share * avg_adv

            ttl_rows.append(
                TtlExecutionMetrics(
                    ttl_sec=int(ttl),
                    regime=reg,
                    trials=int(st["n"]),
                    single_leg_alo_fill_pct=round(p * 100.0, 2),
                    pair_both_alo_pct=round(p_both * 100.0, 2),
                    pair_one_alo_one_ioc_pct=round(p_one * 100.0, 2),
                    pair_neither_skip_pct=round(p_skip * 100.0, 2),
                    effective_maker_leg_share_pct=round(maker_share * 100.0, 2),
                    avg_ioc_hedge_drift_bps=round(avg_ioc_drift, 3),
                    avg_entry_cost_bps_executed=round(avg_entry_cost, 3),
                    avg_5m_adverse_selection_bps=round(avg_adv, 3),
                    total_implementation_shortfall_bps=round(tot_shortfall, 3),
                )
            )

    # Pick optimal TTL for SHOCK_MOVE_GE_1_5PCT (falling back to ALL_TAPE if few shocks)
    # Require >= 50% pair execution rate so we don't miss real cascade opportunities!
    shock_rows = [r for r in ttl_rows if r.regime == "SHOCK_MOVE_GE_1_5PCT" and r.trials >= 40]
    cand_rows = shock_rows if shock_rows else [r for r in ttl_rows if r.regime == "ALL_TAPE"]
    viable = [r for r in cand_rows if (r.pair_both_alo_pct + r.pair_one_alo_one_ioc_pct) >= 50.0]
    best_row = min(viable or cand_rows, key=lambda r: r.total_implementation_shortfall_bps) if cand_rows else None

    span_hours = round((int(max_ts) - int(min_ts)) / 3_600_000.0, 2)
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "sqlite_path": str(sqlite_path),
        "l2_rows": int(l2_count),
        "ctx_rows": int(ctx_count),
        "trade_1m_rows": int(tr_count),
        "total_rows": int(l2_count) + int(ctx_count) + int(tr_count),
        "distinct_coins": int(n_coins),
        "min_ts_ms": int(min_ts),
        "max_ts_ms": int(max_ts),
        "span_hours": span_hours,
        "span_days": round(span_hours / 24.0, 2),
        "recommended_ttl_sec": int(best_row.ttl_sec) if best_row else 60,
        "recommended_ttl_summary": asdict(best_row) if best_row else None,
        "coin_stats": [asdict(c) for c in coin_stats],
        "ttl_analysis": [asdict(r) for r in ttl_rows],
    }
