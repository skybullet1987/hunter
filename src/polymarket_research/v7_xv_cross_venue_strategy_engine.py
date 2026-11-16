"""
DOMINUS v7 Cross-Platform, Betfair/TradFi & On-Chain Arbitrage Strategy Engine
==============================================================================
(`src/polymarket_research/v7_xv_cross_venue_strategy_engine.py`)

Evaluates, models, and benchmarks the highest-ROI riskless cross-platform and
Polygon on-chain arbitrage mechanisms for Polymarket under strict invariants:
  - D-001: Absolute non-interference with disputed KMIA positions.
  - D-002 / D-008 / D-011: Proposal-only below $5,000 NAV; strict CA-ON
    jurisdiction separation (`PUBLIC_ORACLE_ONLY`, `SHADOW_STAGE_G_ONLY`,
    `CA_ON_LEGAL`, `TRADING_RESTRICTED`, `TRACK_B_CORP_5K`).
  - D-005: Mathematical worst-case floor guarantee (`min_omega payout >= cost`)
    and explicit Double-Zero legging bleed quantification.
  - D-007: <= 15% reconciled NAV correlated concentration cap and < $500 NAV
    quarantine for non-atomic >= 3-leg sequential CLOB baskets.

All fee, gas, FX, latency, lockup (`bps/hr`), and resolution-equivalence checks
are deterministic and stdlib-only so tests run cleanly under Python 3.12 unittest.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.cross_venue_riskless_shadow import (
    DEFAULT_EXTERNAL_GAS_USD,
    DEFAULT_FX_ASK_TO_USD,
    DEFAULT_FX_SETTLE_FLOOR_TO_USD,
    DEFAULT_WIRE_LATENCY_MS,
    NormalizedBinaryMarket,
    OrderLevel,
    collateral_fx_ask_to_usd,
    collateral_fx_settle_floor_to_usd,
    compute_venue_taker_fee_usd,
    walk_asks_for_shares,
)

# Infrastructure burn benchmark from PROJECT_STATE / FULL_THROTTLE_STRATEGY_AND_PROJECTIONS_REPORT:
# $24.67/month = $0.8223/day = $0.034264/hour.
KRAKEN_FINLAND_HOURLY_INFRA_USD: float = 0.034264
POLY_RELAYER_V2_MAX_TX_PER_MIN: int = 24
POLY_RELAYER_MERGE_SETTLE_HOURS: float = 0.005  # ~18 seconds deterministic Polygon finality
CANONICAL_INFRA_MIN_CLOB_SHARES: float = 5.0


# ---------------------------------------------------------------------------
# 1. Venue Economics & CA-ON Capability Metadata
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class VenueV7EconomicsSpec:
    venue: str
    collateral_asset: str
    maker_fee_bps: float
    taker_fee_summary: str
    winning_profit_commission_rate: float
    gas_per_order_usd: float
    base_delay_ms: float
    settlement_hours_hold: float
    supports_atomic_split_merge: bool
    coupon_apy: float
    ca_on_legal_mode: str          # "POLY_EXISTING_WALLET_PROPOSAL" | "CA_ON_LEGAL_TRACK_A" | "FI_PUBLIC_DATA_TRADING_RESTRICTED" | "PUBLIC_ORACLE_ONLY" | "TRACK_B_CORP_5K"
    min_viable_clip_usd: float
    oracle_primary: str
    double_zero_primary_hazard: str


VENUE_V7_ECONOMICS: Dict[str, VenueV7EconomicsSpec] = {
    "polymarket": VenueV7EconomicsSpec(
        venue="polymarket",
        collateral_asset="USDC.e",
        maker_fee_bps=0.0,
        taker_fee_summary="0 bps (sports/macro/NegRisk zero-fee) to ~156.25 bps (crypto_15_min quadratic)",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.000,  # Relayer V2 gasless merge/split/redeem up to 24 tx/min
        base_delay_ms=120.0,
        settlement_hours_hold=2.0,
        supports_atomic_split_merge=True,
        coupon_apy=0.0,
        ca_on_legal_mode="POLY_EXISTING_WALLET_PROPOSAL",
        min_viable_clip_usd=5.0,
        oracle_primary="uma_optimistic / chainlink_60s_twap / binance_1h",
        double_zero_primary_hazard="50_50 cancel vs VOID; ONE_BALL tennis; crypto feeType=crypto_15_min",
    ),
    "kalshi": VenueV7EconomicsSpec(
        venue="kalshi",
        collateral_asset="USD",
        maker_fee_bps=17.5,  # ceil_cent(0.0175 * C * p * (1-p)) up to ~44 bps at p=0.5
        taker_fee_summary="ceil_cent(0.07 * C * p * (1-p)) (~175 bps at p=0.50)",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.0,
        base_delay_ms=40.0,
        settlement_hours_hold=1.0,
        supports_atomic_split_merge=False,
        coupon_apy=0.035,  # Cash/treasury interest program on US accounts
        ca_on_legal_mode="PUBLIC_ORACLE_ONLY",
        min_viable_clip_usd=10.0,
        oracle_primary="cf_brti_60s / official_us_release",
        double_zero_primary_hazard="CF BRTI 60s != Chainlink/Binance strike; CA-ON/FI execution prohibited",
    ),
    "limitless": VenueV7EconomicsSpec(
        venue="limitless",
        collateral_asset="USDC",
        maker_fee_bps=0.0,
        taker_fee_summary="Dynamic collar / quadratic up to ~300 bps",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.005,
        base_delay_ms=1500.0,  # Up to 3000ms takerDelayMs on sports/CLOB markets
        settlement_hours_hold=2.0,
        supports_atomic_split_merge=True,
        coupon_apy=0.0,
        ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
        min_viable_clip_usd=5.0,
        oracle_primary="chainlink_data_stream / binance_spot_candle",
        double_zero_primary_hazard="takerDelayMs 500-3000ms adverse selection; Street Chow CA-ON bar",
    ),
    "predict_fun": VenueV7EconomicsSpec(
        venue="predict_fun",
        collateral_asset="USDT",
        maker_fee_bps=0.0,
        taker_fee_summary="200 bps base * min(p, 1-p) scaled (with invite/maker rebates)",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.020,
        base_delay_ms=180.0,
        settlement_hours_hold=4.0,
        supports_atomic_split_merge=True,
        coupon_apy=0.040,  # Yield-bearing Venus/BNB collateral narrative
        ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
        min_viable_clip_usd=10.0,
        oracle_primary="uma / official_boxscore",
        double_zero_primary_hazard="CA-ON Restricted Persons Terms bar; USDT/BNB bridge lag",
    ),
    "sx_bet": VenueV7EconomicsSpec(
        venue="sx_bet",
        collateral_asset="USDC",
        maker_fee_bps=0.0,
        taker_fee_summary="0 bps upfront; 1.0% net-winning profit commission on taker fills",
        winning_profit_commission_rate=0.01,
        gas_per_order_usd=0.002,
        base_delay_ms=250.0,
        settlement_hours_hold=2.0,
        supports_atomic_split_merge=False,
        coupon_apy=0.0,
        ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
        min_viable_clip_usd=10.0,
        oracle_primary="official_sportradar_boxscore",
        double_zero_primary_hazard="VOID vs Polymarket 50_50; ONE_SET tennis vs ONE_BALL; 1X2 vs 2-way",
    ),
    "stx_ontario": VenueV7EconomicsSpec(
        venue="stx_ontario",
        collateral_asset="CAD",
        maker_fee_bps=0.0,
        taker_fee_summary="June 2026 parabolic 0.08 * p * (1-p) + ~207 bps CAD ask/floor FX spread",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.0,
        base_delay_ms=160.0,
        settlement_hours_hold=4.0,
        supports_atomic_split_merge=False,
        coupon_apy=0.0,
        ca_on_legal_mode="CA_ON_LEGAL_TRACK_A",
        min_viable_clip_usd=15.0,
        oracle_primary="official_league_boxscore_agco",
        double_zero_primary_hazard="CAD/USD FX ask vs settle floor drag; ON-local geo-check; OT/draw specs",
    ),
    "forecastex": VenueV7EconomicsSpec(
        venue="forecastex",
        collateral_asset="USD",
        maker_fee_bps=50.0,
        taker_fee_summary="$0.01/contract cap (~100 bps at $1 payout) offset by 3.38% APY daily coupon",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.0,
        base_delay_ms=60.0,
        settlement_hours_hold=24.0,
        supports_atomic_split_merge=False,
        coupon_apy=0.0338,
        ca_on_legal_mode="CA_ON_LEGAL_TRACK_A",
        min_viable_clip_usd=25.0,
        oracle_primary="cftc_official_economic_release",
        double_zero_primary_hazard="10m public REST quote delay vs IBKR Client Portal live; long macro lockup",
    ),
    "betfair": VenueV7EconomicsSpec(
        venue="betfair",
        collateral_asset="USD",
        maker_fee_bps=0.0,
        taker_fee_summary="2.0% to 5.0% Market Base Rate commission ON NET PROFIT ONLY",
        winning_profit_commission_rate=0.05,
        gas_per_order_usd=0.0,
        base_delay_ms=1000.0,  # 1s-8s in-play delay; ~100ms pre-match
        settlement_hours_hold=3.0,
        supports_atomic_split_merge=False,
        coupon_apy=0.0,
        ca_on_legal_mode="TRACK_B_CORP_5K",  # UK/EU Exchange; sharp lead-lag reference only from CA-ON
        min_viable_clip_usd=25.0,
        oracle_primary="official_league_settlement",
        double_zero_primary_hazard="2-5% net-win commission; 1-8s in-play delay; ONE_SET tennis; 90m soccer",
    ),
    "tradfi_sportsbooks": VenueV7EconomicsSpec(
        venue="tradfi_sportsbooks",
        collateral_asset="USD",
        maker_fee_bps=0.0,
        taker_fee_summary="0% explicit commission; ~190-250 bps market vig baked into Pinnacle decimal odds",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.0,
        base_delay_ms=350.0,
        settlement_hours_hold=3.0,
        supports_atomic_split_merge=False,
        coupon_apy=0.0,
        ca_on_legal_mode="PUBLIC_ORACLE_ONLY",
        min_viable_clip_usd=25.0,
        oracle_primary="official_league_settlement",
        double_zero_primary_hazard="Listed pitcher vs Action MLB; 90m+stoppage vs Advance; gubbing/limits",
    ),
    "derive_xyz": VenueV7EconomicsSpec(
        venue="derive_xyz",
        collateral_asset="USDC",
        maker_fee_bps=30.0,
        taker_fee_summary="Spot/premium-capped options fee + $1.05-$2.10 L2 tx gas floor",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=1.050,
        base_delay_ms=90.0,
        settlement_hours_hold=24.0,
        supports_atomic_split_merge=False,
        coupon_apy=0.0,
        ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
        min_viable_clip_usd=250.0,  # Uneconomic below $150 due to $1.05-$2.10 base L2 gas
        oracle_primary="derive_settlement_index_30m_twap",
        double_zero_primary_hazard="$1.05-$2.10 fixed L2 gas crushes <$150 clips; 30m settlement avg vs spot",
    ),
    "probable_markets": VenueV7EconomicsSpec(
        venue="probable_markets",
        collateral_asset="USDT",
        maker_fee_bps=0.0,
        taker_fee_summary="175 bps base linear taker fee + USDT/BNB gas drag",
        winning_profit_commission_rate=0.0,
        gas_per_order_usd=0.050,
        base_delay_ms=140.0,
        settlement_hours_hold=3.0,
        supports_atomic_split_merge=True,
        coupon_apy=0.0,
        ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
        min_viable_clip_usd=15.0,
        oracle_primary="uma_optimistic",
        double_zero_primary_hazard="USDT cross-chain drag + thin L2 depth; non-atomic vs Polygon",
    ),
}


# ---------------------------------------------------------------------------
# 2. Canonical Odds Conversion, No-Vig Fair Value & Betfair Commission Math
# ---------------------------------------------------------------------------

def decimal_odds_to_implied_prob(decimal_odds: float) -> float:
    """Converts decimal odds (`>= 1.01`) into raw implied probability `1 / O`."""
    o = float(decimal_odds)
    if o <= 1.0001:
        raise ValueError(f"Invalid decimal odds <= 1.0: {o}")
    return min(0.9999, max(0.0001, 1.0 / o))


def american_odds_to_decimal(american_odds: float) -> float:
    """Converts American moneyline (`+150`, `-110`) to decimal odds (`2.50`, `1.90909`)."""
    us = float(american_odds)
    if abs(us) < 100.0:
        raise ValueError(f"American odds magnitude must be >= 100, got {us}")
    if us > 0.0:
        return round(1.0 + (us / 100.0), 8)
    return round(1.0 + (100.0 / abs(us)), 8)


def fractional_odds_to_decimal(numerator: float, denominator: float) -> float:
    """Converts UK fractional odds (`num / den`, e.g. `5/2`) to decimal (`3.50`)."""
    num, den = float(numerator), float(denominator)
    if num <= 0.0 or den <= 0.0:
        raise ValueError(f"Invalid fractional odds {num}/{den}")
    return round(1.0 + (num / den), 8)


def devig_power_probs(implied_probs: Sequence[float]) -> List[float]:
    """
    Solves the Power-Method no-vig fair-value distribution `sum(p_i ** k) = 1`,
    which accurately corrects favorite-longshot bias in sharp TradFi books
    (Pinnacle/Betfair). Falls back to multiplicative normalization if needed.
    """
    clean = [min(0.9999, max(1e-6, float(p))) for p in implied_probs]
    if not clean:
        return []
    if len(clean) == 1:
        return [1.0]
    s_raw = sum(clean)
    if abs(s_raw - 1.0) <= 1e-8:
        return [round(p / s_raw, 8) for p in clean]
    if s_raw < 1.0:
        # Sub-1.00 overround (e.g., cross-book best line): normalize linearly
        return [round(p / s_raw, 8) for p in clean]

    lo, hi = 1.0, 20.0
    for _ in range(64):
        mid = 0.5 * (lo + hi)
        val = sum(p ** mid for p in clean)
        if val > 1.0:
            lo = mid
        else:
            hi = mid
    k = 0.5 * (lo + hi)
    raw = [p ** k for p in clean]
    tot = sum(raw)
    if tot <= 0.0:
        return [round(p / s_raw, 8) for p in clean]
    return [round(x / tot, 8) for x in raw]


def betfair_net_commission_effective_prob(
    decimal_odds: float,
    commission_rate: float = 0.05,
    *,
    is_lay: bool = False,
) -> float:
    """
    Computes exact post-commission effective probability cost per `$1.00` payout
    on Betfair/Smarkets where commission `c` is charged ONLY ON NET WINNING PROFIT:
      - Back side at decimal `O` with stake `B`: win payout = `B * (1 + (O - 1)*(1 - c))`
        => effective implied cost = `1 / (1 + (O - 1)*(1 - c))`.
      - Lay side on same outcome at lay odds `L` (`liability = stake * (L - 1)`):
        equivalent to backing the opposite side at `O_eq = L / (L - 1)`!
    """
    o = float(decimal_odds)
    c = min(0.25, max(0.0, float(commission_rate)))
    if o <= 1.0001:
        raise ValueError(f"Decimal odds must be > 1.0, got {o}")
    o_eff = (o / (o - 1.0)) if is_lay else o
    return 1.0 / (1.0 + (o_eff - 1.0) * (1.0 - c))


# ---------------------------------------------------------------------------
# 3. Betfair / TradFi Sports Rule Parity & Cross-Venue Arbitrage Verifier
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SportsRuleContractSpec:
    venue: str
    sport: str                               # "nba" | "nfl" | "nhl" | "mlb" | "soccer" | "tennis" | "ufc"
    includes_overtime: bool = True
    soccer_market_type: str = "NA"           # "NA" | "THREE_WAY_90M" | "TWO_WAY_DNB" | "TWO_WAY_ADVANCE" | "TWO_WAY_UNQUALIFIED"
    tennis_retirement_rule: str = "NA"       # "NA" | "ONE_BALL" | "ONE_SET" | "TWO_SETS" | "FULL_MATCH"
    mlb_pitcher_rule: str = "ACTION"         # "ACTION" | "LISTED_PITCHER"
    cancel_rule: str = "VOID"                # "50_50" | "VOID" | "HOLD_48H"
    in_play_delay_ms: float = 0.0
    game_live: bool = False


def verify_sports_cross_venue_rule_parity(
    spec_a: SportsRuleContractSpec,
    spec_b: SportsRuleContractSpec,
) -> Tuple[bool, List[str]]:
    """
    Double-Zero Sports Resolution Parity Firewall:
    Prevents fatal cross-venue diverges (Soccer 90m vs Advance/To-Qualify,
    NHL OT vs 60m Regulation, Tennis ONE_BALL vs ONE_SET, MLB Listed Pitcher
    vs Action, and Polymarket `50_50` cancellation vs Sportsbook `VOID`).
    """
    failures: List[str] = []
    sa = spec_a.sport.strip().lower()
    sb = spec_b.sport.strip().lower()
    if sa != sb:
        failures.append(f"SPORT_MISMATCH:{sa}!={sb}")

    if bool(spec_a.includes_overtime) != bool(spec_b.includes_overtime):
        failures.append(f"OT_REGULATION_MISMATCH:{spec_a.includes_overtime}!={spec_b.includes_overtime}")

    if sa == "soccer":
        ma = spec_a.soccer_market_type.strip().upper()
        mb = spec_b.soccer_market_type.strip().upper()
        if ma != mb or "UNQUALIFIED" in (ma, mb) or "NA" in (ma, mb):
            failures.append(f"SOCCER_DRAW_OR_ADVANCE_MISMATCH:{ma}!={mb}")

    if sa == "tennis":
        ta = spec_a.tennis_retirement_rule.strip().upper()
        tb = spec_b.tennis_retirement_rule.strip().upper()
        if ta != tb or ta in ("", "NA"):
            failures.append(f"TENNIS_RETIREMENT_MISMATCH:{ta}!={tb}")

    if sa == "mlb":
        pa = spec_a.mlb_pitcher_rule.strip().upper()
        pb = spec_b.mlb_pitcher_rule.strip().upper()
        if pa != pb:
            failures.append(f"MLB_PITCHER_MISMATCH:{pa}!={pb}")

    ca = spec_a.cancel_rule.strip().upper()
    cb = spec_b.cancel_rule.strip().upper()
    if ca != cb:
        failures.append(f"CANCEL_SETTLEMENT_MISMATCH:{ca}!={cb}")

    return (len(failures) == 0, failures)


def evaluate_polymarket_vs_betfair_sports_arb(
    pm: NormalizedBinaryMarket,
    *,
    pm_side: str = "YES",
    ext_venue: str = "betfair",
    ext_hedge_decimal_odds: float,
    ext_is_lay_same_outcome: bool = False,
    ext_commission_rate: float = 0.05,
    ext_liquidity_usd: float = 500.0,
    clip_payout_usd: float = 25.0,
    use_pm_maker: bool = False,
    pm_maker_price: Optional[float] = None,
    pm_spec: Optional[SportsRuleContractSpec] = None,
    ext_spec: Optional[SportsRuleContractSpec] = None,
    fx_drag_bps: float = 0.0,
    spot_sigma_per_sqrt_sec: float = 0.0018,
    lockup_hours: float = 4.0,
) -> Dict[str, Any]:
    """
    Evaluates a cross-venue riskless box pairing Polymarket (`BUY_YES` or `BUY_NO`)
    against a Betfair/Smarkets Back/Lay or TradFi Pinnacle/sharp-book opposite quote.

    Guarantees equal `$1.00`-per-unit payout on both mutually-exclusive outcomes:
      - When Polymarket leg wins: Polymarket pays `S_pm`, external stake `B` expires at `0`.
      - When Opposite outcome wins: Polymarket pays `0`, external leg pays `B * (1 + (O_b - 1)*(1 - c)) = S_pm`.
    """
    side_u = pm_side.strip().upper()
    if side_u not in ("YES", "NO"):
        raise ValueError(f"pm_side must be YES or NO, got {pm_side}")

    # 1. Rule-equivalence gate
    if pm_spec is not None and ext_spec is not None:
        rule_ok, rule_failures = verify_sports_cross_venue_rule_parity(pm_spec, ext_spec)
    else:
        rule_ok = True
        rule_failures = []
        if pm.cancel_rule.upper() != "VOID":
            rule_ok = False
            rule_failures.append(f"CANCEL_SETTLEMENT_MISMATCH:{pm.cancel_rule}!=VOID")
        if pm.sport.lower() == "tennis" and pm.tennis_retirement_rule.upper() != "ONE_SET":
            rule_ok = False
            rule_failures.append(f"TENNIS_RETIREMENT_MISMATCH:{pm.tennis_retirement_rule}!=ONE_SET")
        if pm.has_unlisted_draw:
            rule_ok = False
            rule_failures.append("SOCCER_UNLISTED_DRAW_HAZARD")

    # 2. Polymarket leg cost per $1.00 payout
    asks = pm.yes_asks if side_u == "YES" else pm.no_asks
    target_sh = max(pm.min_shares, float(clip_payout_usd))
    if use_pm_maker:
        top_bid = (pm.yes_bids[0].price if side_u == "YES" else pm.no_bids[0].price) if (pm.yes_bids if side_u == "YES" else pm.no_bids) else None
        px_pm = float(pm_maker_price if pm_maker_price is not None else (top_bid or (asks[0].price if asks else 0.50)))
        fee_pm_ps = 0.0
        pm_depth_ok = True
        pm_slip_bps = 0.0
    else:
        walk_pm = walk_asks_for_shares(asks, target_sh, pm)
        if not walk_pm.filled:
            return {
                "pair_id": f"{pm.venue}:{pm.slug}<->{ext_venue}",
                "actionable": False,
                "is_riskless_arb": False,
                "verdict": "REJECTED_INSUFFICIENT_PM_L2_DEPTH",
                "rule_failures": rule_failures,
            }
        px_pm = walk_pm.vwap_price
        fee_pm_ps = walk_pm.taker_fee_usd / max(1e-9, walk_pm.filled_shares)
        pm_depth_ok = True
        pm_slip_bps = round(max(0.0, (walk_pm.vwap_price - asks[0].price) * 10_000.0), 2)

    # 3. External Betfair / TradFi stake required per $1.00 payout
    c_eff = max(0.0, float(ext_commission_rate))
    q_ext_eff = betfair_net_commission_effective_prob(
        ext_hedge_decimal_odds,
        c_eff,
        is_lay=ext_is_lay_same_outcome,
    )
    o_equiv = (
        float(ext_hedge_decimal_odds) / (float(ext_hedge_decimal_odds) - 1.0)
        if ext_is_lay_same_outcome
        else float(ext_hedge_decimal_odds)
    )
    ext_stake_required_usd = target_sh * q_ext_eff
    if ext_stake_required_usd > float(ext_liquidity_usd) + 1e-9:
        return {
            "pair_id": f"{pm.venue}:{pm.slug}<->{ext_venue}",
            "actionable": False,
            "is_riskless_arb": False,
            "verdict": "REJECTED_INSUFFICIENT_EXT_LIQUIDITY",
            "rule_failures": rule_failures,
        }

    # Nominal commission cost comparison vs 0%-commission decimal odds
    q_ext_gross = 1.0 / o_equiv
    ext_comm_drag_bps = round(max(0.0, (q_ext_eff - q_ext_gross) * 10_000.0), 2)
    fx_ps = max(0.0, float(fx_drag_bps)) / 10_000.0

    # Double-Zero legging bleed estimate over delay (Polymarket taker + external in-play delay)
    ext_delay = ext_spec.in_play_delay_ms if ext_spec is not None else VENUE_V7_ECONOMICS.get(ext_venue, VENUE_V7_ECONOMICS["betfair"]).base_delay_ms
    total_delay_ms = max(float(pm.taker_delay_ms or 0.0), float(ext_delay)) + float(
        DEFAULT_WIRE_LATENCY_MS.get(ext_venue, 75.0)
    )
    is_live = bool((ext_spec.game_live if ext_spec else False) or pm.game_live)
    legging_mult = 1.8 if is_live else 0.75
    double_zero_bleed_ps = min(
        0.05,
        spot_sigma_per_sqrt_sec * math.sqrt(max(0.05, total_delay_ms / 1000.0)) * legging_mult,
    )
    double_zero_bleed_bps = round(double_zero_bleed_ps * 10_000.0, 2)

    all_in_cost_ps = px_pm + fee_pm_ps + q_ext_eff + fx_ps + double_zero_bleed_ps
    gross_edge_bps = round((1.0 - (px_pm + q_ext_gross)) * 10_000.0, 2)
    net_edge_bps = round((1.0 - all_in_cost_ps) * 10_000.0, 2)

    total_capital_usd = target_sh * (px_pm + fee_pm_ps + q_ext_eff + fx_ps)
    eff_hours = max(0.10, float(lockup_hours))
    rodc_bps_per_hr = round((net_edge_bps / max(0.05, (px_pm + fee_pm_ps + q_ext_eff + fx_ps))) / eff_hours, 4)

    actionable = bool(rule_ok and pm_depth_ok and net_edge_bps > 0.0)
    verdict = (
        f"REJECTED_RULE_PARITY:{','.join(rule_failures)}"
        if not rule_ok
        else (f"ACTIONABLE_SPORTS_ARB(net={net_edge_bps}bps,rodc={rodc_bps_per_hr}bps_hr)" if actionable else f"REJECTED_NEGATIVE_NET_EDGE({net_edge_bps}bps)")
    )

    return {
        "pair_id": f"{pm.venue}:{pm.slug}<->{ext_venue}",
        "pm_side": side_u,
        "ext_venue": ext_venue,
        "ext_is_lay_same_outcome": bool(ext_is_lay_same_outcome),
        "ext_equiv_back_odds": round(o_equiv, 4),
        "pm_unit_price": round(px_pm, 6),
        "pm_fee_bps": round(fee_pm_ps * 10_000.0, 2),
        "pm_l2_slippage_bps": pm_slip_bps,
        "ext_gross_prob": round(q_ext_gross, 6),
        "ext_post_commission_prob": round(q_ext_eff, 6),
        "ext_commission_drag_bps": ext_comm_drag_bps,
        "fx_drag_bps": round(float(fx_drag_bps), 2),
        "double_zero_delay_ms": round(total_delay_ms, 1),
        "double_zero_legging_bps": double_zero_bleed_bps,
        "gross_edge_bps": gross_edge_bps,
        "executable_net_edge_bps": net_edge_bps,
        "required_capital_usd": round(total_capital_usd, 4),
        "effective_lockup_hours": round(eff_hours, 4),
        "rodc_bps_per_hr": rodc_bps_per_hr,
        "passed_rule_parity": rule_ok,
        "rule_failures": rule_failures,
        "is_riskless_arb": bool(actionable and not use_pm_maker),
        "actionable": actionable,
        "verdict": verdict,
    }


# ---------------------------------------------------------------------------
# 4. Cross-Venue Lead-Lag Fair-Value Shading for Riskless Polymarket Makers
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class CrossVenueReferenceQuote:
    venue: str
    fair_yes_prob: float
    bid_yes: float = 0.0
    ask_yes: float = 1.0
    quote_age_ms: float = 50.0
    top_depth_usd: float = 200.0
    sharpness_weight: float = 1.0


@dataclass(frozen=True)
class MakerLeadLagShadingDecision:
    pm_side: str
    consensus_fair_prob: float
    cross_venue_dispersion_bps: float
    stale_feed_count: int
    lead_lag_divergence_bps: float
    action: str                     # "POST_SHADED_MAKER_BID" | "HOLD_AT_RISKLESS_CEILING" | "PULL_STALE_QUOTE_TOXIC_LEAD" | "HALT_NO_FRESH_ORACLES"
    max_riskless_maker_bid: float
    recommended_maker_bid: Optional[float]
    adversarial_shade_bps: float
    estimated_adverse_selection_saved_bps: float
    expected_maker_net_edge_bps: float
    expected_rodc_bps_per_hr: float
    reason: str
    estimated_rebate_per_share: float = 0.0
    expected_edge_with_rebate_bps: float = 0.0


def _floor_tick(price: float, tick: float) -> float:
    p_f = float(price)
    t_f = float(tick)
    if not (math.isfinite(p_f) and math.isfinite(t_f)):
        return 0.0
    t = max(0.0001, t_f)
    return round(math.floor((p_f + 1e-12) / t) * t, 6)


def compute_cross_venue_lead_lag_maker_shade(
    pm: NormalizedBinaryMarket,
    references: Sequence[CrossVenueReferenceQuote],
    *,
    pm_side: str = "YES",
    hedge_ask_price: float,
    hedge_fee_ps: float = 0.0,
    gas_and_bridge_ps: float = 0.0,
    maker_rebate_bps: float = 0.0,
    min_riskless_edge_bps: float = 40.0,
    current_working_bid: Optional[float] = None,
    max_ref_age_ms: float = 8_000.0,
    freshness_half_life_ms: float = 1_500.0,
    toxic_drop_pull_bps: float = 65.0,
    lockup_hours: float = 0.005,
) -> MakerLeadLagShadingDecision:
    """
    Computes a lead-lag shaded `postOnly` bid ceiling and toxic-fill pull trigger
    for a Riskless Polymarket Maker Pair (`0%` maker bid on Polymarket + guaranteed
    complementary hedge on Polymarket `NO` / on-chain split / external venue):

      1. Aggregates fresh external quotes (Kalshi BRTI/macro, Betfair/Pinnacle sharp
         odds, Derive SVI, Limitless WS, STX) weighted by exponential freshness decay
         `exp(-age_ms / half_life)` * `sharpness_weight`.
      2. Enforces the mathematical `D-005` riskless principal floor ceiling (`0.0`
         uncertain ex-post maker rebate assumed in worst-case floor!):
         `max_riskless_maker_bid = 1.0 - hedge_ask - hedge_fee - gas - min_edge`.
         Uncertain maker rebates are reported strictly as separate upside telemetry.
      3. Detects toxic lead-lag adverse selection: if external consensus implied prob
         has dropped sharply below `current_working_bid` (toxic takers will immediately
         hit our stale bid before we can cancel/hedge, causing Leg-2 slippage), emits
         `PULL_STALE_QUOTE_TOXIC_LEAD` and quantifies the bleed prevented!
    """
    side_u = pm_side.strip().upper()
    raw_tick = float(pm.tick_size or 0.001)
    if not all(
        math.isfinite(float(x))
        for x in (raw_tick, hedge_ask_price, hedge_fee_ps, gas_and_bridge_ps, min_riskless_edge_bps)
    ) or not (0.0 < float(hedge_ask_price) < 1.0):
        return MakerLeadLagShadingDecision(
            pm_side=side_u,
            consensus_fair_prob=0.5,
            cross_venue_dispersion_bps=0.0,
            stale_feed_count=len(references),
            lead_lag_divergence_bps=0.0,
            action="VETO_NONFINITE_QUOTE_INPUT",
            max_riskless_maker_bid=0.0,
            recommended_maker_bid=None,
            adversarial_shade_bps=0.0,
            estimated_adverse_selection_saved_bps=0.0,
            expected_maker_net_edge_bps=0.0,
            expected_rodc_bps_per_hr=0.0,
            reason="NONFINITE_QUOTE_INPUT",
            estimated_rebate_per_share=0.0,
            expected_edge_with_rebate_bps=0.0,
        )
    tick = max(0.001, raw_tick)
    rebate_ps = round(max(0.0, float(maker_rebate_bps)) / 10_000.0, 6) if math.isfinite(float(maker_rebate_bps)) else 0.0
    min_edge_ps = max(0.0, float(min_riskless_edge_bps)) / 10_000.0

    # D-005 Invariant: NEVER add uncertain ex-post maker rebates into max_riskless_bid!
    max_riskless_bid = _floor_tick(
        1.0 - float(hedge_ask_price) - max(0.0, float(hedge_fee_ps)) - max(0.0, float(gas_and_bridge_ps)) - min_edge_ps,
        tick,
    )

    fresh: List[Tuple[float, float]] = []
    stale_cnt = 0
    for ref in references:
        if (
            not math.isfinite(float(ref.quote_age_ms))
            or not math.isfinite(float(ref.fair_yes_prob))
            or ref.quote_age_ms > max_ref_age_ms
            or not (0.0 < ref.fair_yes_prob < 1.0)
        ):
            stale_cnt += 1
            continue
        p_side = float(ref.fair_yes_prob) if side_u == "YES" else (1.0 - float(ref.fair_yes_prob))
        decay = math.exp(-max(0.0, float(ref.quote_age_ms)) / max(50.0, float(freshness_half_life_ms)))
        liq_boost = min(2.0, max(0.25, math.sqrt(max(10.0, float(ref.top_depth_usd)) / 100.0)))
        w = max(0.01, float(ref.sharpness_weight)) * decay * liq_boost
        fresh.append((p_side, w))

    if not fresh:
        return MakerLeadLagShadingDecision(
            pm_side=side_u,
            consensus_fair_prob=0.5,
            cross_venue_dispersion_bps=0.0,
            stale_feed_count=stale_cnt,
            lead_lag_divergence_bps=0.0,
            action="HALT_NO_FRESH_ORACLES",
            max_riskless_maker_bid=max(0.0, max_riskless_bid),
            recommended_maker_bid=None,
            adversarial_shade_bps=0.0,
            estimated_adverse_selection_saved_bps=0.0,
            expected_maker_net_edge_bps=0.0,
            expected_rodc_bps_per_hr=0.0,
            reason=f"All {stale_cnt} external lead-lag references stale/invalid (>{max_ref_age_ms:.0f}ms)",
            estimated_rebate_per_share=rebate_ps,
            expected_edge_with_rebate_bps=0.0,
        )

    tot_w = sum(w for _, w in fresh)
    p_fv = sum(p * w for p, w in fresh) / tot_w
    disp_bps = round((max(p for p, _ in fresh) - min(p for p, _ in fresh)) * 10_000.0, 2)

    pm_bids = pm.yes_bids if side_u == "YES" else pm.no_bids
    pm_best_bid = pm_bids[0].price if pm_bids else max(0.01, round(p_fv - 0.02, 4))
    ref_bid = float(current_working_bid if current_working_bid is not None else pm_best_bid)

    # Positive divergence => external lead moved ABOVE ref_bid (safe tailwind for passive buyer)
    # Negative divergence => external fair value dropped BELOW ref_bid (toxic taker sweep hazard!)
    lead_lag_div_bps = round((p_fv - ref_bid) * 10_000.0, 2)

    if (ref_bid - p_fv) * 10_000.0 >= float(toxic_drop_pull_bps):
        saved_bps = round(max(0.0, (ref_bid - p_fv) * 10_000.0), 2)
        return MakerLeadLagShadingDecision(
            pm_side=side_u,
            consensus_fair_prob=round(p_fv, 6),
            cross_venue_dispersion_bps=disp_bps,
            stale_feed_count=stale_cnt,
            lead_lag_divergence_bps=lead_lag_div_bps,
            action="PULL_STALE_QUOTE_TOXIC_LEAD",
            max_riskless_maker_bid=max(0.0, max_riskless_bid),
            recommended_maker_bid=None,
            adversarial_shade_bps=saved_bps,
            estimated_adverse_selection_saved_bps=saved_bps,
            expected_maker_net_edge_bps=0.0,
            expected_rodc_bps_per_hr=0.0,
            reason=f"External lead-lag fair value ({p_fv:.4f}) fell {saved_bps:.1f}bps below ref bid {ref_bid:.4f}",
            estimated_rebate_per_share=rebate_ps,
            expected_edge_with_rebate_bps=0.0,
        )

    # Dynamic adverse-selection shade widens with cross-venue dispersion
    base_shade_bps = max(15.0, 0.25 * disp_bps)
    fv_shaded_bid = _floor_tick(p_fv - (base_shade_bps / 10_000.0), tick)

    if max_riskless_bid <= tick or fv_shaded_bid < tick:
        return MakerLeadLagShadingDecision(
            pm_side=side_u,
            consensus_fair_prob=round(p_fv, 6),
            cross_venue_dispersion_bps=disp_bps,
            stale_feed_count=stale_cnt,
            lead_lag_divergence_bps=lead_lag_div_bps,
            action="HALT_NO_FRESH_ORACLES" if max_riskless_bid <= tick else "PULL_STALE_QUOTE_TOXIC_LEAD",
            max_riskless_maker_bid=max(0.0, max_riskless_bid),
            recommended_maker_bid=None,
            adversarial_shade_bps=round(base_shade_bps, 2),
            estimated_adverse_selection_saved_bps=round(max(0.0, (ref_bid - p_fv) * 10_000.0), 2),
            expected_maker_net_edge_bps=0.0,
            expected_rodc_bps_per_hr=0.0,
            reason=f"Insufficient bid headroom (max_riskless={max_riskless_bid:.4f}, fv_shaded={fv_shaded_bid:.4f})",
            estimated_rebate_per_share=rebate_ps,
            expected_edge_with_rebate_bps=0.0,
        )

    # Never quote above external shaded fair value or riskless hedge ceiling; only step up +1 tick if safe
    queue_bid = _floor_tick(pm_best_bid + tick, tick)
    rec_bid = min(max_riskless_bid, fv_shaded_bid, queue_bid)
    rec_bid = max(tick, min(0.989, rec_bid))

    action = (
        "HOLD_AT_RISKLESS_CEILING"
        if abs(rec_bid - max_riskless_bid) <= tick + 1e-9
        else "POST_SHADED_MAKER_BID"
    )
    adv_shade_bps = round(max(0.0, (pm_best_bid - rec_bid) * 10_000.0 + base_shade_bps), 2)
    saved_bps = round(max(0.0, (max_riskless_bid - rec_bid) * 10_000.0) if rec_bid < max_riskless_bid else base_shade_bps * 0.5, 2)

    all_in_ps = rec_bid + float(hedge_ask_price) + max(0.0, float(hedge_fee_ps)) + max(0.0, float(gas_and_bridge_ps))
    net_edge_bps = round((1.0 - all_in_ps) * 10_000.0, 2)
    edge_with_rebate_bps = round((1.0 - all_in_ps + rebate_ps) * 10_000.0, 2)
    eff_h = max(POLY_RELAYER_MERGE_SETTLE_HOURS, float(lockup_hours))
    rodc_bps_hr = round((net_edge_bps / max(0.05, all_in_ps)) / eff_h, 2)

    return MakerLeadLagShadingDecision(
        pm_side=side_u,
        consensus_fair_prob=round(p_fv, 6),
        cross_venue_dispersion_bps=disp_bps,
        stale_feed_count=stale_cnt,
        lead_lag_divergence_bps=lead_lag_div_bps,
        action=action,
        max_riskless_maker_bid=max_riskless_bid,
        recommended_maker_bid=rec_bid,
        adversarial_shade_bps=adv_shade_bps,
        estimated_adverse_selection_saved_bps=saved_bps,
        expected_maker_net_edge_bps=net_edge_bps,
        expected_rodc_bps_per_hr=rodc_bps_hr,
        reason=f"Shaded bid={rec_bid:.4f} <= riskless_ceiling={max_riskless_bid:.4f} (fv={p_fv:.4f}, net={net_edge_bps:.1f}bps)",
        estimated_rebate_per_share=rebate_ps,
        expected_edge_with_rebate_bps=edge_with_rebate_bps,
    )


# ---------------------------------------------------------------------------
# 5. On-Chain Polygon CTF & NegRisk Atomic Loop Yield Model (bps/hr)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OnChainLoopEvaluation:
    loop_type: str                 # "CTF_MERGE_RECYCLE" | "CTF_SPLIT_OVERROUND" | "CTF_SPLIT_XVENUE_SYNTH" | "NEGRISK_CONVERT_POSITIONS"
    collateral_token: str          # "pUSD" | "USDC.e"
    compatible_with_relayer_v2: bool
    clob_legs_required: int
    d007_allowed_at_nav: bool
    shares: float
    capital_locked_usd: float
    gross_edge_bps: float
    clob_fees_bps: float
    onchain_gas_usd: float
    double_zero_legging_bps: float
    net_edge_bps: float
    net_profit_usd: float
    hold_to_expiry_hours: float
    effective_lockup_hours: float
    velocity_multiplier: float
    hold_rodc_bps_per_hr: float
    atomic_rodc_bps_per_hr: float
    notes: Tuple[str, ...] = field(default_factory=tuple)


def evaluate_ctf_merge_vs_hold_velocity(
    pm: NormalizedBinaryMarket,
    *,
    shares: float = 10.0,
    yes_cost_per_share: float,
    no_cost_per_share: float,
    fee_ps_total: float = 0.0,
    hold_tte_hours: float = 12.0,
    settlement_delay_hours: float = 2.0,
    use_relayer_v2: bool = True,
    collateral_token: str = "pUSD",
    eoa_pol_gas_usd: float = 0.004,
) -> OnChainLoopEvaluation:
    """
    Quantifies the exact ROI/velocity multiplier of Polygon Relayer V2 gasless
    `mergePositions(1 YES + 1 NO -> $1.00 pUSD)` (~18s lockup) vs holding
    a completed C1/D1 box to UMA settlement (`hold_tte_hours + 2.0h`).
    """
    sh = max(CANONICAL_INFRA_MIN_CLOB_SHARES, float(shares))
    cost_ps = float(yes_cost_per_share) + float(no_cost_per_share)
    all_in_ps = cost_ps + max(0.0, float(fee_ps_total))
    gas_usd = 0.0 if (use_relayer_v2 and collateral_token == "pUSD") else float(eoa_pol_gas_usd)
    gas_ps = gas_usd / sh

    gross_bps = round((1.0 - cost_ps) * 10_000.0, 2)
    fee_bps = round(max(0.0, float(fee_ps_total)) * 10_000.0, 2)
    net_ps = 1.0 - all_in_ps - gas_ps
    net_bps = round(net_ps * 10_000.0, 2)

    hold_h = max(0.5, float(hold_tte_hours) + float(settlement_delay_hours))
    eff_h = POLY_RELAYER_MERGE_SETTLE_HOURS if pm.supports_split_merge else hold_h
    hold_rodc = round((net_bps / max(0.05, all_in_ps)) / hold_h, 2)
    atomic_rodc = round((net_bps / max(0.05, all_in_ps)) / eff_h, 2)

    notes: List[str] = []
    relayer_ok = bool(pm.supports_split_merge and collateral_token in ("pUSD", "USDC.e"))
    if collateral_token == "USDC.e":
        notes.append("WARNING_MOF_AUDIT: Use CTF_ADAPTER_V2 pUSD collateral on V2 markets to avoid legacy USDC.e mismatch")
    if use_relayer_v2:
        notes.append(f"Relayer V2 $0.00 POL gas (cap {POLY_RELAYER_V2_MAX_TX_PER_MIN} tx/min)")

    return OnChainLoopEvaluation(
        loop_type="CTF_MERGE_RECYCLE",
        collateral_token=collateral_token,
        compatible_with_relayer_v2=relayer_ok,
        clob_legs_required=2,
        d007_allowed_at_nav=True,
        shares=sh,
        capital_locked_usd=round(sh * all_in_ps, 4),
        gross_edge_bps=gross_bps,
        clob_fees_bps=fee_bps,
        onchain_gas_usd=round(gas_usd, 6),
        double_zero_legging_bps=0.0,
        net_edge_bps=net_bps,
        net_profit_usd=round(sh * net_ps, 4),
        hold_to_expiry_hours=round(hold_h, 4),
        effective_lockup_hours=round(eff_h, 4),
        velocity_multiplier=round(hold_h / eff_h, 1),
        hold_rodc_bps_per_hr=hold_rodc,
        atomic_rodc_bps_per_hr=atomic_rodc,
        notes=tuple(notes),
    )


def _walk_bids_strict_full_fill(
    bids: Sequence[OrderLevel],
    shares_to_sell: float,
    market: NormalizedBinaryMarket,
) -> Optional[Tuple[float, float]]:
    """
    Strictly walks displayed L2 bid levels without inventing emergency residual floor cash (`D-005`).
    Returns `(net_proceeds_usd, taker_fee_paid_usd)` ONLY when real displayed bid depth >= `shares_to_sell`,
    or `None` when depth is insufficient so opening split-sell arbs NEVER emit unhedged phantom fills.
    """
    if shares_to_sell <= 0.0:
        return None
    clean = sorted(
        [lvl for lvl in bids if 0.0001 < lvl.price < 0.9999 and lvl.size > 1e-6],
        key=lambda x: x.price,
        reverse=True,
    )
    if not clean:
        return None
    rem = float(shares_to_sell)
    proceeds = 0.0
    fees = 0.0
    for lvl in clean:
        sell = min(rem, lvl.size)
        fee = compute_venue_taker_fee_usd(market, sell, lvl.price)
        proceeds += sell * lvl.price - fee
        fees += fee
        rem -= sell
        if rem <= 1e-7:
            return (max(0.0, proceeds), fees)
    return None


def evaluate_ctf_split_cross_venue_synth_arb(
    pm: NormalizedBinaryMarket,
    ext: Optional[NormalizedBinaryMarket] = None,
    *,
    shares: float = 10.0,
    split_sell_side: str = "YES",
    use_relayer_v2: bool = True,
    bridge_drag_bps: float = 12.0,
    collateral_token: str = "pUSD",
) -> OnChainLoopEvaluation:
    """
    Evaluates Polygon `splitPosition($1.00 pUSD -> 1 YES + 1 NO)` synthetic arb:
      - Mode 1 (`ext is None`): Dual-bid Polygon Overround Harvest:
        Split `$1.00` into `YES + NO`, immediately sell both into Polymarket bids
        when `pm.yes_bid + pm.no_bid - fees > $1.00` (settles in ~18s!).
      - Mode 2 (`ext is not None`): Cross-Venue Synthetic Hedge:
        Split `$1.00` into `YES + NO` on Polygon, sell inflated `split_sell_side`
        into Polymarket bid `B_pm` (acquiring synthetic complement at `1.00 - B_pm`),
        and buy the opposite side on `ext` at `A_ext` whenever `(1.00 - B_pm) + A_ext < 1.00`,
        i.e., `B_pm - A_ext > fees + bridge + legging`!
    """
    sh = max(pm.min_shares, float(shares))
    side_u = split_sell_side.strip().upper()
    gas_usd = 0.0 if use_relayer_v2 else 0.006
    gas_ps = gas_usd / sh

    if ext is None:
        w_y = _walk_bids_strict_full_fill(pm.yes_bids, sh, pm)
        w_n = _walk_bids_strict_full_fill(pm.no_bids, sh, pm)
        if w_y is None or w_n is None:
            return OnChainLoopEvaluation(
                loop_type="CTF_SPLIT_OVERROUND",
                collateral_token=collateral_token,
                compatible_with_relayer_v2=pm.supports_split_merge,
                clob_legs_required=2,
                d007_allowed_at_nav=True,
                shares=sh,
                capital_locked_usd=sh,
                gross_edge_bps=-10_000.0,
                clob_fees_bps=0.0,
                onchain_gas_usd=gas_usd,
                double_zero_legging_bps=0.0,
                net_edge_bps=-10_000.0,
                net_profit_usd=-sh,
                hold_to_expiry_hours=2.0,
                effective_lockup_hours=POLY_RELAYER_MERGE_SETTLE_HOURS,
                velocity_multiplier=400.0,
                hold_rodc_bps_per_hr=-10_000.0,
                atomic_rodc_bps_per_hr=-10_000.0,
                notes=("MISSING_OR_INSUFFICIENT_L2_BIDS",),
            )
        gross_proceeds_ps = (w_y[0] + w_y[1] + w_n[0] + w_n[1]) / sh
        fees_ps = (w_y[1] + w_n[1]) / sh
        net_ps = (w_y[0] + w_n[0]) / sh - 1.0 - gas_ps
        gross_bps = round((gross_proceeds_ps - 1.0) * 10_000.0, 2)
        fee_bps = round(fees_ps * 10_000.0, 2)
        net_bps = round(net_ps * 10_000.0, 2)
        hold_h = 2.0 + float(pm.settlement_delay_hours)
        eff_h = POLY_RELAYER_MERGE_SETTLE_HOURS
        return OnChainLoopEvaluation(
            loop_type="CTF_SPLIT_OVERROUND",
            collateral_token=collateral_token,
            compatible_with_relayer_v2=pm.supports_split_merge,
            clob_legs_required=2,
            d007_allowed_at_nav=True,
            shares=sh,
            capital_locked_usd=round(sh, 4),
            gross_edge_bps=gross_bps,
            clob_fees_bps=fee_bps,
            onchain_gas_usd=round(gas_usd, 6),
            double_zero_legging_bps=4.0,
            net_edge_bps=round(net_bps - 4.0, 2),
            net_profit_usd=round(sh * (net_ps - 0.0004), 4),
            hold_to_expiry_hours=hold_h,
            effective_lockup_hours=eff_h,
            velocity_multiplier=round(hold_h / eff_h, 1),
            hold_rodc_bps_per_hr=round((net_bps - 4.0) / hold_h, 2),
            atomic_rodc_bps_per_hr=round((net_bps - 4.0) / eff_h, 2),
            notes=("splitPosition($1)->sell_YES_bid+sell_NO_bid; 0h post-trade lockup",),
        )

    # Cross-venue split-sell + buy external identical outcome ask:
    # Example: Split $1 -> sell YES on PM at B_pm -> left with 1 NO at cost (1 - B_pm).
    # Buy YES on ext at A_ext => locked $1.00 payout for cost (1 - B_pm) + A_ext + fees!
    pm_bids = pm.yes_bids if side_u == "YES" else pm.no_bids
    ext_asks = ext.yes_asks if side_u == "YES" else ext.no_asks
    w_pm = _walk_bids_strict_full_fill(pm_bids, sh, pm) if pm_bids else None
    w_ext = walk_asks_for_shares(ext_asks, sh, ext) if ext_asks else None
    if w_pm is None or w_ext is None or not w_ext.filled:
        return OnChainLoopEvaluation(
            loop_type="CTF_SPLIT_XVENUE_SYNTH",
            collateral_token=collateral_token,
            compatible_with_relayer_v2=pm.supports_split_merge,
            clob_legs_required=2,
            d007_allowed_at_nav=True,
            shares=sh,
            capital_locked_usd=sh,
            gross_edge_bps=-10_000.0,
            clob_fees_bps=0.0,
            onchain_gas_usd=gas_usd,
            double_zero_legging_bps=0.0,
            net_edge_bps=-10_000.0,
            net_profit_usd=-sh,
            hold_to_expiry_hours=4.0,
            effective_lockup_hours=4.0,
            velocity_multiplier=1.0,
            hold_rodc_bps_per_hr=-2500.0,
            atomic_rodc_bps_per_hr=-2500.0,
            notes=("INSUFFICIENT_L2_DEPTH_FOR_SPLIT_SYNTH",),
        )
    pm_net_bid_ps = w_pm[0] / sh
    pm_fee_ps = w_pm[1] / sh
    pm_gross_bid_ps = (w_pm[0] + w_pm[1]) / sh
    ext_ask_ps = w_ext.vwap_price
    ext_fee_ps = w_ext.taker_fee_usd / sh
    ext_gas_ps = float(DEFAULT_EXTERNAL_GAS_USD.get(ext.venue, 0.005)) / sh
    bridge_ps = float(bridge_drag_bps) / 10_000.0
    delay_ms = max(float(pm.taker_delay_ms or 0.0), float(ext.taker_delay_ms or 0.0)) + float(
        DEFAULT_WIRE_LATENCY_MS.get(ext.venue, 60.0)
    )
    dz_ps = min(0.03, 0.0005 + (delay_ms / 1000.0) * 0.0008)

    # Kept complement cost = 1.0 - pm_net_bid_ps; total capital = kept complement + ext leg + fees + gas
    kept_cost_ps = 1.0 - pm_net_bid_ps
    total_cost_ps = kept_cost_ps + ext_ask_ps + ext_fee_ps + gas_ps + ext_gas_ps + bridge_ps + dz_ps
    gross_bps = round((pm_gross_bid_ps - ext_ask_ps) * 10_000.0, 2)
    net_ps = 1.0 - total_cost_ps
    net_bps = round(net_ps * 10_000.0, 2)
    hold_h = max(0.5, float(ext.settlement_delay_hours or 2.0))
    return OnChainLoopEvaluation(
        loop_type="CTF_SPLIT_XVENUE_SYNTH",
        collateral_token=collateral_token,
        compatible_with_relayer_v2=pm.supports_split_merge,
        clob_legs_required=2,
        d007_allowed_at_nav=True,
        shares=sh,
        capital_locked_usd=round(sh * total_cost_ps, 4),
        gross_edge_bps=gross_bps,
        clob_fees_bps=round((pm_fee_ps + ext_fee_ps) * 10_000.0, 2),
        onchain_gas_usd=round(gas_usd + ext_gas_ps * sh, 6),
        double_zero_legging_bps=round(dz_ps * 10_000.0, 2),
        net_edge_bps=net_bps,
        net_profit_usd=round(sh * net_ps, 4),
        hold_to_expiry_hours=hold_h,
        effective_lockup_hours=hold_h,
        velocity_multiplier=1.0,
        hold_rodc_bps_per_hr=round((net_bps / max(0.05, total_cost_ps)) / hold_h, 2),
        atomic_rodc_bps_per_hr=round((net_bps / max(0.05, total_cost_ps)) / hold_h, 2),
        notes=(f"Split $1 -> sell {side_u}@PM_bid -> pair complement with {ext.venue} ask",),
    )


def evaluate_negrisk_convert_capital_efficiency(
    *,
    n_total_brackets: int,
    m_no_legs_bought: int,
    sum_no_asks_per_share: float,
    sum_complement_yes_bids_per_share: float,
    clob_fees_per_share: float = 0.0,
    negrisk_fee_bips: int = 0,
    shares: float = 10.0,
    reconciled_nav_usd: float = 49.12,
    is_closed_convert_safe: bool = True,
    atomic_or_inventory_backed: bool = False,
    hold_tte_hours: float = 24.0,
) -> OnChainLoopEvaluation:
    """
    Evaluates `NegRiskAdapter.convertPositions(m NO -> (m - 1)*(1 - c) pUSD + (N - m)*(1 - c) YES)`:
      - Enforces strict `is_closed_convert_safe` (blocks `negRiskAugmented` hidden buckets!).
      - Enforces `D-007` quarantine: non-atomic `>= 3`-leg CLOB baskets are blocked below `$500`
        reconciled NAV unless `atomic_or_inventory_backed=True`.
    """
    n = int(n_total_brackets)
    m = int(m_no_legs_bought)
    sh = max(CANONICAL_INFRA_MIN_CLOB_SHARES, float(shares))
    total_clob_legs = m + max(0, n - m)
    d007_ok = bool(total_clob_legs <= 2 or atomic_or_inventory_backed or float(reconciled_nav_usd) >= 500.0)

    if not is_closed_convert_safe or n < 3 or m < 2 or m >= n:
        return OnChainLoopEvaluation(
            loop_type="NEGRISK_CONVERT_POSITIONS",
            collateral_token="pUSD",
            compatible_with_relayer_v2=False,
            clob_legs_required=total_clob_legs,
            d007_allowed_at_nav=d007_ok,
            shares=sh,
            capital_locked_usd=0.0,
            gross_edge_bps=-10_000.0,
            clob_fees_bps=0.0,
            onchain_gas_usd=0.0,
            double_zero_legging_bps=0.0,
            net_edge_bps=-10_000.0,
            net_profit_usd=0.0,
            hold_to_expiry_hours=hold_tte_hours,
            effective_lockup_hours=hold_tte_hours,
            velocity_multiplier=1.0,
            hold_rodc_bps_per_hr=-10_000.0,
            atomic_rodc_bps_per_hr=-10_000.0,
            notes=("VETO_NOT_CLOSED_CONVERT_SAFE_OR_INVALID_LEG_COUNT",),
        )

    c_nr = min(0.25, max(0.0, float(negrisk_fee_bips) / 10_000.0))
    one_minus_c = 1.0 - c_nr
    usdc_released_ps = float(m - 1) * one_minus_c
    proceeds_ps = usdc_released_ps + float(sum_complement_yes_bids_per_share) * one_minus_c
    gross_edge_ps = proceeds_ps - float(sum_no_asks_per_share)
    dz_ps = 0.0 if atomic_or_inventory_backed else min(0.025, 0.0006 * max(0, total_clob_legs - 2))
    net_edge_ps = gross_edge_ps - float(clob_fees_per_share) - dz_ps

    # Peak upfront collateral before convert releases (m - 1) pUSD: sum_no_asks
    upfront_cap = max(0.05, float(sum_no_asks_per_share))
    net_edge_bps = round((net_edge_ps / upfront_cap) * 10_000.0, 2)
    gross_bps = round((gross_edge_ps / upfront_cap) * 10_000.0, 2)
    fee_bps = round((float(clob_fees_per_share) / upfront_cap) * 10_000.0, 2)
    dz_bps = round((dz_ps / upfront_cap) * 10_000.0, 2)

    hold_h = max(1.0, float(hold_tte_hours) + 2.0)
    eff_h = POLY_RELAYER_MERGE_SETTLE_HOURS
    hold_rodc = round(net_edge_bps / hold_h, 2)
    atomic_rodc = round(net_edge_bps / eff_h, 2)

    notes: List[str] = [
        f"Convert {m}xNO -> ${m-1} pUSD + {n-m}xYES bids; D-007={'PASS' if d007_ok else 'QUARANTINED(<$500 NAV)'}"
    ]
    return OnChainLoopEvaluation(
        loop_type="NEGRISK_CONVERT_POSITIONS",
        collateral_token="pUSD",
        compatible_with_relayer_v2=True,
        clob_legs_required=total_clob_legs,
        d007_allowed_at_nav=d007_ok,
        shares=sh,
        capital_locked_usd=round(sh * upfront_cap, 4),
        gross_edge_bps=gross_bps,
        clob_fees_bps=fee_bps,
        onchain_gas_usd=0.0,
        double_zero_legging_bps=dz_bps,
        net_edge_bps=net_edge_bps,
        net_profit_usd=round(sh * net_edge_ps, 4),
        hold_to_expiry_hours=hold_h,
        effective_lockup_hours=eff_h,
        velocity_multiplier=round(hold_h / eff_h, 1),
        hold_rodc_bps_per_hr=hold_rodc,
        atomic_rodc_bps_per_hr=atomic_rodc,
        notes=tuple(notes),
    )


# ---------------------------------------------------------------------------
# 6. Multi-Venue & Multi-Capital-Tier ($49 / $150 / $500+) ROI Simulation
# ---------------------------------------------------------------------------

def _calc_double_zero_legging_bps(
    delay_ms: float,
    *,
    is_cross_venue: bool,
    is_live_event: bool = False,
) -> float:
    wire = 12.0 if is_cross_venue else 0.0
    live_mult = 1.6 if is_live_event else 1.0
    return round(min(220.0, wire + (max(0.0, float(delay_ms)) / 250.0) * 8.0 * live_mult), 2)


def run_v7_cross_venue_benchmark(
    capital_tiers_usd: Sequence[float] = (49.12, 150.0, 263.86, 525.0),
) -> Dict[str, Any]:
    """
    Deterministic multi-venue, multi-mechanism ROI & Double-Zero simulation across
    all required venues (`polymarket`, `kalshi`, `limitless`, `predict_fun`,
    `sx_bet`, `stx_ontario`, `forecastex`, `betfair`, `tradfi_sportsbooks`,
    `derive_xyz`, `probable_markets`) and capital tiers (`$49.12` historical seed,
    `$150.00` M3.2, `$263.86` live SCALE tier, and `$525.00+` multi-leg unlock).

    Computes exact fees, FX/gas drag, Double-Zero latency bleed, capital lockup
    (`effective_lockup_hours`), `RODC (bps/hr)`, D-007 concentration/leg-count
    admission, and CA-ON legality posture.
    """
    tier_reports: List[Dict[str, Any]] = []

    for nav in capital_tiers_usd:
        nav_f = round(float(nav), 2)
        max_cluster_clip = round(nav_f * 0.15, 2)  # D-007 15% reconciled NAV cap
        infra_hurdle_bps_hr = round(((KRAKEN_FINLAND_HOURLY_INFRA_USD / max(1.0, nav_f)) * 10_000.0), 4)
        mechanisms: List[Dict[str, Any]] = []

        def _add_mech(
            *,
            mech_id: str,
            venues: str,
            category: str,
            clip_usd: float,
            clob_legs: int,
            theo_gross_bps: float,
            fees_bps: float,
            fx_drag_bps: float,
            gas_usd: float,
            double_zero_bps: float,
            coupon_bonus_bps: float,
            lockup_hours: float,
            ca_on_legal_mode: str,
            atomic_or_inv: bool = False,
            oracle_note: str = "",
        ) -> None:
            gas_bps = round((gas_usd / max(1.0, clip_usd)) * 10_000.0, 2)
            net_bps = round(theo_gross_bps - fees_bps - fx_drag_bps - gas_bps - double_zero_bps + coupon_bonus_bps, 2)
            eff_h = max(POLY_RELAYER_MERGE_SETTLE_HOURS, float(lockup_hours))
            rodc = round(net_bps / eff_h, 2)
            d007_ok = bool(clob_legs <= 2 or atomic_or_inv or nav_f >= 500.0)
            clip_ok = clip_usd >= 5.0
            viable = bool(net_bps > 0.0 and d007_ok and clip_ok)
            mechanisms.append(
                {
                    "mechanism_id": mech_id,
                    "venues": venues,
                    "category": category,
                    "clip_usd": round(clip_usd, 2),
                    "clob_legs": clob_legs,
                    "theo_gross_bps": round(theo_gross_bps, 2),
                    "fees_bps": round(fees_bps, 2),
                    "fx_drag_bps": round(fx_drag_bps, 2),
                    "gas_bps": gas_bps,
                    "double_zero_legging_bps": round(double_zero_bps, 2),
                    "coupon_carry_bps": round(coupon_bonus_bps, 2),
                    "net_executable_bps": net_bps,
                    "effective_lockup_hours": round(eff_h, 4),
                    "rodc_bps_per_hr": rodc,
                    "hurdle_multiple": round(rodc / max(0.01, infra_hurdle_bps_hr), 2),
                    "d007_admitted": d007_ok,
                    "viable_net_positive": viable,
                    "ca_on_legal_mode": ca_on_legal_mode,
                    "oracle_note": oracle_note,
                }
            )

        # 1. On-chain Polygon CTF Merge-Recycle Box (0%-fee PM sports/macro 2-leg + Relayer merge)
        _add_mech(
            mech_id="POLY_CTF_MERGE_BOX_C1_D1",
            venues="polymarket_onchain",
            category="onchain_ctf_atomic",
            clip_usd=max(5.0, min(max_cluster_clip, 50.0)),
            clob_legs=2,
            theo_gross_bps=125.0,
            fees_bps=0.0,
            fx_drag_bps=0.0,
            gas_usd=0.0,
            double_zero_bps=8.0,
            coupon_bonus_bps=0.0,
            lockup_hours=POLY_RELAYER_MERGE_SETTLE_HOURS,
            ca_on_legal_mode="POLY_EXISTING_WALLET_PROPOSAL",
            oracle_note="Identical conditionId / Pyth same-feed; Relayer V2 $0 POL gas",
        )

        # 2. Polygon splitPosition($1) Overround Dual-Bid Harvest
        _add_mech(
            mech_id="POLY_CTF_SPLIT_OVERROUND",
            venues="polymarket_onchain",
            category="onchain_ctf_atomic",
            clip_usd=max(5.0, min(max_cluster_clip, 40.0)),
            clob_legs=2,
            theo_gross_bps=145.0,
            fees_bps=0.0,
            fx_drag_bps=0.0,
            gas_usd=0.0,
            double_zero_bps=10.0,
            coupon_bonus_bps=0.0,
            lockup_hours=POLY_RELAYER_MERGE_SETTLE_HOURS,
            ca_on_legal_mode="POLY_EXISTING_WALLET_PROPOSAL",
            oracle_note="splitPosition $1 pUSD -> sell inflated YES+NO bids in ~18s",
        )

        # 3. Polymarket 0% Maker Lead-Lag Shaded Pair (using Kalshi/Betfair/Derive/Limitless fresh feed)
        _add_mech(
            mech_id="POLY_MAKER_LEAD_LAG_SHADED_PAIR",
            venues="polymarket + kalshi/betfair/limitless(read_only_oracle)",
            category="lead_lag_maker_pair",
            clip_usd=max(5.0, min(max_cluster_clip, 60.0)),
            clob_legs=2,
            theo_gross_bps=110.0,
            fees_bps=0.0,
            fx_drag_bps=0.0,
            gas_usd=0.0,
            double_zero_bps=6.0,  # Reduced from ~38bps unshaded via lead-lag pull guard
            coupon_bonus_bps=0.0,
            lockup_hours=POLY_RELAYER_MERGE_SETTLE_HOURS,
            ca_on_legal_mode="POLY_EXISTING_WALLET_PROPOSAL",
            oracle_note="Read-only Kalshi/Betfair/Limitless oracle shades PM postOnly bid",
        )

        # 4. Polygon NegRiskAdapter.convertPositions (m NO -> m-1 pUSD + N-m YES)
        _add_mech(
            mech_id="POLY_NEGRISK_CONVERT_4LEG",
            venues="polymarket_onchain_negrisk",
            category="onchain_negrisk_convert",
            clip_usd=max(5.0, min(max_cluster_clip, 75.0)),
            clob_legs=4,
            theo_gross_bps=165.0,
            fees_bps=0.0,
            fx_drag_bps=0.0,
            gas_usd=0.0,
            double_zero_bps=22.0,
            coupon_bonus_bps=0.0,
            lockup_hours=POLY_RELAYER_MERGE_SETTLE_HOURS,
            ca_on_legal_mode="POLY_EXISTING_WALLET_PROPOSAL",
            atomic_or_inv=False,  # Sequential >=3 CLOB legs quarantined below $500 NAV (D-007)
            oracle_note="Closed NegRisk only (is_closed_convert_safe); D-007 gates <$500",
        )

        # 5. Polymarket vs STX Ontario (CA-ON Legal Sports Track A; CAD FX drag vs parabolic fee)
        pm_stx_clip = max(5.0, min(max_cluster_clip, 65.0))
        _add_mech(
            mech_id="XV_POLY_VS_STX_ONTARIO_SPORTS",
            venues="polymarket<->stx_ontario",
            category="cross_venue_sports",
            clip_usd=pm_stx_clip,
            clob_legs=2,
            theo_gross_bps=285.0,
            fees_bps=45.0,   # STX parabolic 0.08*p*(1-p) capped ~200bps peak, 0% STX maker
            fx_drag_bps=207.0,  # CAD ask 0.725 vs settle floor 0.710 unless CAD native
            gas_usd=0.0,
            double_zero_bps=_calc_double_zero_legging_bps(160.0, is_cross_venue=True),
            coupon_bonus_bps=0.0,
            lockup_hours=4.0,
            ca_on_legal_mode="CA_ON_LEGAL_TRACK_A",
            oracle_note="Legal in CA-ON (AGCO); FX drag eats edge unless STX stays 0% maker / CAD settled",
        )

        # 6. Polymarket vs ForecastEx / IBKR Canada (CA-ON CIRO Legal Macro + 3.38% APY coupon)
        fex_clip = max(5.0, min(max_cluster_clip, 75.0))
        fex_hold_h = 48.0
        fex_coupon_bps = round(3.38 * 100.0 * (fex_hold_h / 8760.0), 2)
        _add_mech(
            mech_id="XV_POLY_VS_FORECASTEX_IBKR_MACRO",
            venues="polymarket<->forecastex",
            category="cross_venue_macro",
            clip_usd=fex_clip,
            clob_legs=2,
            theo_gross_bps=190.0,
            fees_bps=100.0,  # $0.01/contract cap
            fx_drag_bps=0.0,
            gas_usd=0.0,
            double_zero_bps=_calc_double_zero_legging_bps(60.0, is_cross_venue=True),
            coupon_bonus_bps=fex_coupon_bps,
            lockup_hours=fex_hold_h,
            ca_on_legal_mode="CA_ON_LEGAL_TRACK_A",
            oracle_note="IBKR Gateway 55s tickle required for live L1; 3.38% APY coupon helps multi-day holds",
        )

        # 7. Polymarket vs SX Bet (0% Maker / 1% Net-Win Profit Taker, Sports VOID/1-Set Guard)
        _add_mech(
            mech_id="XV_POLY_VS_SX_BET_SPORTS",
            venues="polymarket<->sx_bet",
            category="cross_venue_sports",
            clip_usd=max(5.0, min(max_cluster_clip, 65.0)),
            clob_legs=2,
            theo_gross_bps=220.0,
            fees_bps=50.0,  # Expected 1% net-win commission averaged across outcomes
            fx_drag_bps=0.0,
            gas_usd=0.002,
            double_zero_bps=_calc_double_zero_legging_bps(250.0, is_cross_venue=True),
            coupon_bonus_bps=0.0,
            lockup_hours=3.5,
            ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
            oracle_note="Stage G shadow authorized; enforce ONE_SET tennis & VOID!=50_50 gates",
        )

        # 8. Polymarket vs Limitless (Stage G Shadow; high takerDelayMs hazard)
        _add_mech(
            mech_id="XV_POLY_VS_LIMITLESS_SHADOW",
            venues="polymarket<->limitless",
            category="cross_venue_crypto_macro",
            clip_usd=max(5.0, min(max_cluster_clip, 50.0)),
            clob_legs=2,
            theo_gross_bps=180.0,
            fees_bps=115.0,  # Collar/taker fee + PM crypto/macro fee
            fx_drag_bps=0.0,
            gas_usd=0.005,
            double_zero_bps=_calc_double_zero_legging_bps(1500.0, is_cross_venue=True),  # 60 bps Double-Zero bleed!
            coupon_bonus_bps=0.0,
            lockup_hours=1.5,
            ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
            oracle_note="Must be maker-on-Limitless (0%) or >200bps wide; taker-taker bleeds on takerDelayMs",
        )

        # 9. Polymarket vs Predict.fun (BNB Chain USDT; 200bps base fee + Terms restriction)
        _add_mech(
            mech_id="XV_POLY_VS_PREDICT_FUN_SHADOW",
            venues="polymarket<->predict_fun",
            category="cross_venue_general",
            clip_usd=max(5.0, min(max_cluster_clip, 50.0)),
            clob_legs=2,
            theo_gross_bps=210.0,
            fees_bps=100.0,
            fx_drag_bps=8.0,  # USDT/USDC conversion & BNB relay drag
            gas_usd=0.020,
            double_zero_bps=_calc_double_zero_legging_bps(180.0, is_cross_venue=True),
            coupon_bonus_bps=1.5,  # 4% yield-bearing lockup bonus
            lockup_hours=4.0,
            ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
            oracle_note="Mainnet requires x-api-key + non-CA-ON corporate entity; testnet sandbox segregated",
        )

        # 10. Polymarket vs Kalshi (CFTC US-only; Read-Only Public Oracle & Lead-Lag Only)
        _add_mech(
            mech_id="XV_POLY_VS_KALSHI_BRTI_MACRO",
            venues="polymarket<->kalshi",
            category="cross_venue_oracle_reference",
            clip_usd=max(5.0, min(max_cluster_clip, 60.0)),
            clob_legs=2,
            theo_gross_bps=240.0,
            fees_bps=175.0,  # Kalshi ceil_cent(0.07*p*(1-p)) at p=0.50
            fx_drag_bps=0.0,
            gas_usd=0.0,
            double_zero_bps=_calc_double_zero_legging_bps(40.0, is_cross_venue=True),
            coupon_bonus_bps=0.0,
            lockup_hours=2.0,
            ca_on_legal_mode="PUBLIC_ORACLE_ONLY",
            oracle_note="Prohibited to execute in CA-ON/FI; massive ROI via free BRTI/macro lead-lag oracle!",
        )

        # 11. Polymarket vs Betfair / Sharp Sportsbook (5% Net-Win Comm; Track B $5k Corp / Reference Feed)
        _add_mech(
            mech_id="XV_POLY_VS_BETFAIR_SPORTS_COMM5",
            venues="polymarket<->betfair",
            category="cross_venue_sports_exchange",
            clip_usd=max(5.0, min(max_cluster_clip, 75.0)),
            clob_legs=2,
            theo_gross_bps=260.0,
            fees_bps=125.0,  # ~5% net-win commission at O=2.0 => 1/(1+0.95) - 0.5 = 128 bps
            fx_drag_bps=0.0,
            gas_usd=0.0,
            double_zero_bps=_calc_double_zero_legging_bps(1000.0, is_cross_venue=True, is_live_event=False),
            coupon_bonus_bps=0.0,
            lockup_hours=3.0,
            ca_on_legal_mode="TRACK_B_CORP_5K",
            oracle_note="Sharpest global sports lead-lag oracle in CA-ON; direct exec deferred to Track B $5k+",
        )

        # 12. Polymarket vs Derive.xyz Options Dominance (Shows $1.05-$2.10 Base Gas Scale Barrier!)
        drv_clip = max(5.0, min(max_cluster_clip, 78.75))
        _add_mech(
            mech_id="XV_POLY_VS_DERIVE_OPTIONS_GAS_TEST",
            venues="polymarket<->derive_xyz",
            category="cross_venue_crypto_options",
            clip_usd=drv_clip,
            clob_legs=2,
            theo_gross_bps=195.0,
            fees_bps=35.0,
            fx_drag_bps=0.0,
            gas_usd=1.050,  # Single-leg Derive L2 gas floor crushes $7.37 clip (-1424 bps)!
            double_zero_bps=_calc_double_zero_legging_bps(90.0, is_cross_venue=True),
            coupon_bonus_bps=0.0,
            lockup_hours=24.0,
            ca_on_legal_mode="FI_PUBLIC_DATA_TRADING_RESTRICTED",
            oracle_note="Prohibitively crushed by $1.05 gas at $49/$150 tiers; flips viable at >$150 clip / $500+ NAV",
        )

        # Sort by RODC bps/hr descending
        mechanisms.sort(key=lambda m: (-1 if m["viable_net_positive"] else 1, -float(m["rodc_bps_per_hr"])))
        top_viable = [m["mechanism_id"] for m in mechanisms if m["viable_net_positive"]]
        tier_reports.append(
            {
                "nav_usd": nav_f,
                "max_cluster_clip_usd_d007": max_cluster_clip,
                "infra_hurdle_bps_per_hr": infra_hurdle_bps_hr,
                "viable_mechanism_count": len(top_viable),
                "top_viable_mechanisms": top_viable[:5],
                "mechanisms": mechanisms,
            }
        )

    return {
        "benchmark_version": "v7.0_cross_venue_roi_benchmark",
        "infra_hourly_usd": KRAKEN_FINLAND_HOURLY_INFRA_USD,
        "tiers": tier_reports,
    }
