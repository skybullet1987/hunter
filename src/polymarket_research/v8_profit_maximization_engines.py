"""
DOMINUS v8.0 — Profit-Maximization Execution Routers, LP/Rebate Harvesters & Velocity Engines
(`src/polymarket_research/v8_profit_maximization_engines.py`).

Pure Python 3.12 stdlib + internal `universal_arb_verifier` / `detectors_microstructure_and_portfolio`
primitives (`0` external runtime dependencies; `< 40 MiB` swapless host safe per `D-010`).

Implements 6 mathematically verified `v8` profit-maximization engines:
  1. `SYNTH_SPLIT_ROUTER` (`evaluate_binary_synth_acquisition_route`,
     `upgrade_two_leg_box_with_synth_routing`, `evaluate_closed_negrisk_convert_acquisition`):
     Routes leg acquisitions across Direct CLOB Ask vs Gasless Relayer V2 `CTF.splitPosition($1.00)`
     + FOK Bid Sweep (`1.00 - net_bid(opp)`) and Closed-NegRisk `convertPositions` (`N-1` `NO`s ->
     `(N-2)` `pUSD` + `YES_target`). Eliminates Polymarket Protocol V2 buy-share fee haircut
     amplification (`f(p)^2 / (p - f(p))`), avoids fractional-share merge dust, and preserves a
     `$0.00`-loss `CTF.mergePositions` fallback if the complementary bid is raced.
  2. `LP_REWARD_ARB` (`evaluate_lp_reward_and_rebate_market`):
     Exact Polymarket Quadratic Spread Scoring `((v - s) / v)^2 * q`, two-sided vs `1/3` single-sided
     `Q_min` rule, tail `[0, 0.10) U (0.90, 1.0]` strict two-sided rule, `4.00%` APY Holding Rewards,
     maker rebates, and the Public-L2 Competing-Pool Upper Bound (`Q_pool <= 0.5 * (S_1 + S_2)`),
     strictly segregating live-safe `CLASS_A` Post-Clinch Tail LP locks from `CLASS_C` midbook quotes
     (`UNHEDGED_MIDBOOK_CLOB_REWARDS` blocked in `RISKLESS_PAA`).
  3. `OVERROUND_SPLIT_ARB` (`evaluate_binary_flash_split_overround`,
     `evaluate_closed_negrisk_flash_overround`):
     Multi-rung L2 optimal clip `q*` for `<15s` gasless `splitPosition` -> dual FOK bid sweeps and
     closed non-augmented `NegRisk` `NR3` flash-convert overrounds / complete-set underrounds,
     unconditionally blocking `negRiskAugmented == True`, placeholders, and mutable `Other` slots.
  4. `V8_STRUCTURAL_SCAN` (`scan_event_v8_structural_boxes`):
     Cross-market exact-rule 2-leg dominance scanner (`D-007` sub-`$500` NAV compliant) with
     integrated `SYNTH_SPLIT_ROUTER` leg pricing across:
       - Temporal ladders (`FIRST_PASSAGE` `NO(T1)+YES(T2)` vs `SURVIVAL` `YES(T1)+NO(T2)`),
       - Scalar strike corridors (`YES(>=K_low)+NO(>=K_high)` with `1h` Binance vs `5m/15m/4h`
         Chainlink cross-oracle veto),
       - Sports Regulation-Win vs Advance/Moneyline (`NO(RegWin)+YES(Advance)`) & `.5`-hook totals.
  5. `QUEUE_JUMP_HTM_OPTIMIZER` (`optimize_post_clinch_queue_jump_and_recycle`):
     Fixes `BOND1` `3.4%` passive fill rate via: (a) Early-UMA-Proposal Dispute Shield (blocking
     premature proposals on unelapsed future events), (b) `$0.01 -> $0.001` (`p >= 0.96`) tick-regime
     queue-jump `postOnly` bid optimization, and (c) Parabolic-Fee-Collapse `$0.999` Instant Taker /
     Maker `HTM` Cash Recycler (`0.00-0.70 bps` taker fee at `$0.999` vs `2.2h` UMA lockup).
  6. `NR_CLINCH_CONVERT_RECYCLER` (`evaluate_negrisk_post_clinch_convert_recycler`):
     Instant `<6s` UMA-lockup bypass on clinched `N=3` (and inventory-backed `N>=4`) closed NegRisk
     slates: `2` clinched `NO` legs -> `NegRiskAdapterV2.convertPositions` -> `$1.00 pUSD` cash +
     `1.0 YES_winner` FOK-sold into the deep `$0.998-$0.999` headline winner bid wall.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import math
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.universal_arb_verifier import (
    DEFAULT_D007_MULTILEG_NAV_FLOOR_USD,
    DEFAULT_MIN_MARKETABLE_BUY_USD,
    DEFAULT_MIN_ORDER_SHARES,
    FROZEN_DISPUTED_MARKET_IDS,
    FROZEN_DISPUTED_TRADE_SUBSTRINGS,
    OpportunityClass,
    compute_net_buy_cost_per_delivered_share,
    compute_net_sell_proceeds_per_share,
    compute_polymarket_taker_fee_per_gross_share,
    compute_v2_buy_share_haircut_frac,
    infer_polymarket_tick_size,
    quantize_polymarket_price,
)

# Authoritative infrastructure hurdle & live bankroll constants (`2026-11-15 UTC` `SCALE` tier post-KMIA UMA settlement)
LIVE_RECONCILED_NAV_USD: float = 263.8585
VM_MONTHLY_COST_USD: float = 24.67
VM_DAILY_COST_USD: float = 0.8223
VM_HOURLY_COST_USD: float = 0.03426
HOLDING_REWARDS_APY: float = 0.04
SINGLE_EVENT_CONCENTRATION_CAP_FRAC: float = 0.15
DOMINANCE_BOX_CONCENTRATION_CAP_FRAC: float = 0.25


# ============================================================================
# 0. Shared Safety, Sizing, L2 Book Normalization & Oracle/Partition Guards
# ============================================================================


@dataclass(frozen=True)
class V8NormalizedBook:
    """Strictly sorted multi-level L2 orderbook (`bids` desc, `asks` asc)."""

    token_id: str
    bids: Tuple[Tuple[float, float], ...]
    asks: Tuple[Tuple[float, float], ...]
    tick_size: float = 0.01
    min_order_size: float = DEFAULT_MIN_ORDER_SHARES

    @property
    def best_bid(self) -> Optional[float]:
        return self.bids[0][0] if self.bids else None

    @property
    def best_ask(self) -> Optional[float]:
        return self.asks[0][0] if self.asks else None

    @property
    def best_bid_size(self) -> float:
        return self.bids[0][1] if self.bids else 0.0

    @property
    def best_ask_size(self) -> float:
        return self.asks[0][1] if self.asks else 0.0

    @property
    def midpoint(self) -> Optional[float]:
        if self.bids and self.asks:
            return 0.5 * (self.bids[0][0] + self.asks[0][0])
        return None

    @property
    def spread(self) -> Optional[float]:
        if self.bids and self.asks:
            return max(0.0, self.asks[0][0] - self.bids[0][0])
        return None


def normalize_l2_book(
    raw_book: Optional[Mapping[str, Any]],
    *,
    token_id: str = "",
    explicit_tick_size: Optional[float] = None,
    min_order_size: float = DEFAULT_MIN_ORDER_SHARES,
) -> V8NormalizedBook:
    """
    Normalizes any CLOB `/books` or internal L2 dict into strictly sorted `(price, size)` tuples.
    Crucial: raw Polymarket `POST /books` returns bids ascending (`0.01 -> best`) and asks
    descending (`0.99 -> best`); this function guarantees `bids[0]` == highest bid and
    `asks[0]` == lowest ask, rejecting crossed/invalid levels outside `(0, 1)`.
    """
    if not isinstance(raw_book, Mapping):
        return V8NormalizedBook(
            token_id=str(token_id),
            bids=(),
            asks=(),
            tick_size=float(explicit_tick_size or 0.01),
            min_order_size=max(1.0, float(min_order_size or DEFAULT_MIN_ORDER_SHARES)),
        )

    tid = str(token_id or raw_book.get("asset_id") or raw_book.get("token_id") or "")
    bids_list: List[Tuple[float, float]] = []
    asks_list: List[Tuple[float, float]] = []

    for item in raw_book.get("bids") or ():
        if isinstance(item, Mapping):
            px, sz = float(item.get("price") or 0.0), float(item.get("size") or 0.0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            px, sz = float(item[0] or 0.0), float(item[1] or 0.0)
        else:
            continue
        if math.isfinite(px) and math.isfinite(sz) and 0.0 < px < 1.0 and sz > 0.0:
            bids_list.append((round(px, 6), round(sz, 6)))

    for item in raw_book.get("asks") or ():
        if isinstance(item, Mapping):
            px, sz = float(item.get("price") or 0.0), float(item.get("size") or 0.0)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            px, sz = float(item[0] or 0.0), float(item[1] or 0.0)
        else:
            continue
        if math.isfinite(px) and math.isfinite(sz) and 0.0 < px < 1.0 and sz > 0.0:
            asks_list.append((round(px, 6), round(sz, 6)))

    bids_list.sort(key=lambda r: r[0], reverse=True)
    asks_list.sort(key=lambda r: r[0])

    raw_tk = explicit_tick_size if explicit_tick_size is not None else (
        raw_book.get("tick_size") if raw_book.get("tick_size") is not None else raw_book.get("minimum_tick_size")
    )
    sample_px = bids_list[0][0] if bids_list else (asks_list[0][0] if asks_list else 0.50)
    parsed_tk = float(raw_tk) if raw_tk is not None and float(raw_tk or 0.0) > 0.0 else None
    has_subcent_levels = any(
        abs(round(px * 100.0) - px * 100.0) > 1e-6 for px, _ in (bids_list + asks_list)
    )
    if parsed_tk is not None and parsed_tk >= 0.009 and not (
        (sample_px >= 0.96 - 1e-9 or sample_px <= 0.04 + 1e-9) and has_subcent_levels
    ):
        # Preserve coarse `0.01` pre-flip tick when CLOB book has not yet flipped to sub-cent levels
        eff_tick = round(parsed_tk, 4)
    else:
        eff_tick = infer_polymarket_tick_size(sample_px, parsed_tk)
    raw_min = raw_book.get("min_order_size")
    eff_min = max(1.0, float(raw_min) if raw_min is not None and float(raw_min or 0.0) > 0.0 else float(min_order_size))
    return V8NormalizedBook(
        token_id=tid,
        bids=tuple(bids_list),
        asks=tuple(asks_list),
        tick_size=eff_tick,
        min_order_size=eff_min,
    )


def check_v8_market_safety_guard(
    *,
    market_ids: Sequence[str] = (),
    uma_statuses: Sequence[str] = (),
    trade_ids: Sequence[str] = (),
) -> Tuple[bool, str]:
    """
    Enforces non-overridable `D-001` non-interference on the 4 disputed `KMIA` Nov 7 positions
    (`6707502`, `6707503`) and any market in `umaResolutionStatus == "disputed"`.
    """
    for mid in market_ids:
        m_clean = str(mid or "").strip()
        if m_clean in FROZEN_DISPUTED_MARKET_IDS:
            return False, f"D001_FROZEN_KMIA_MARKET_BLOCKED:{m_clean}"
    for tid in trade_ids:
        t_up = str(tid or "").strip().upper()
        if any(sub in t_up for sub in FROZEN_DISPUTED_TRADE_SUBSTRINGS):
            return False, f"D001_FROZEN_KMIA_POSITION_BLOCKED:{tid}"
    for st in uma_statuses:
        if str(st or "").strip().lower() == "disputed":
            return False, "D001_UMA_DISPUTED_STATUS_BLOCKED"
    return True, "OK"


def compute_v8_reconciled_concentration_cap_usd(
    reconciled_nav_usd: float,
    *,
    is_two_leg_opposing_box: bool = False,
    existing_event_exposure_usd: float = 0.0,
) -> float:
    """
    Computes remaining USD clip headroom strictly off reconciled floor/mark-to-bid NAV
    (NEVER inflated book equity `$99.67`), enforcing `<= 15%` per correlated single-event /
    weather station (`§7.1a` / `D-007`) and `<= 25%` per opposing 2-leg dominance/complete-set box.
    """
    nav = max(0.0, float(reconciled_nav_usd or 0.0))
    if not math.isfinite(nav) or nav <= 0.0:
        return 0.0
    cap_frac = DOMINANCE_BOX_CONCENTRATION_CAP_FRAC if is_two_leg_opposing_box else SINGLE_EVENT_CONCENTRATION_CAP_FRAC
    gross_cap = nav * cap_frac
    used = max(0.0, float(existing_event_exposure_usd or 0.0))
    return round(max(0.0, gross_cap - used), 6)


def compute_vm_hurdle_bps_per_hr(reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD) -> float:
    """Portfolio-wide hourly return hurdle (bps/hr) required to cover `$0.03426/hr` (`$24.67/mo`) VM cost."""
    nav = max(1.0, float(reconciled_nav_usd or LIVE_RECONCILED_NAV_USD))
    return round((VM_HOURLY_COST_USD / nav) * 10_000.0, 4)


def verify_same_oracle_compatibility(
    *,
    asset_a: str,
    asset_b: str,
    oracle_a: str,
    oracle_b: str,
    horizon_a: str = "",
    horizon_b: str = "",
) -> Tuple[bool, str]:
    """
    Enforces strict oracle parity (`R1` vs `R3`):
      - Blocks `1h` Crypto (`Binance spot candle`) paired against `5m/15m/4h` Crypto (`Chainlink 60s TWAP`).
      - Permits `5m/15m/4h` Crypto pairs on identical asset + `chainlink_twap_60s`.
      - Permits `15m/1h` Metals (`XAU`, `XAG`) on identical `chainlink_forex` stream.
    """
    sym_a = str(asset_a or "").strip().upper()
    sym_b = str(asset_b or "").strip().upper()
    if not sym_a or sym_a != sym_b:
        return False, f"ASSET_MISMATCH:{sym_a}!={sym_b}"

    hz_a = str(horizon_a or "").strip().lower()
    hz_b = str(horizon_b or "").strip().lower()
    is_metal = sym_a in {"XAU", "XAG", "GOLD", "SILVER"}

    # Explicit 1h Binance vs 5m/15m/4h Chainlink crypto trap guard
    if not is_metal and ({hz_a, hz_b} & {"1h", "hourly"}) and ({hz_a, hz_b} & {"5m", "15m", "4h"}):
        return False, "CROSS_ORACLE_CRYPTO_1H_BINANCE_VS_CHAINLINK_TWAP_BLOCKED"

    ora_a = str(oracle_a or "").strip().lower()
    ora_b = str(oracle_b or "").strip().lower()
    if not ora_a or not ora_b or ora_a != ora_b:
        return False, f"ORACLE_MISMATCH:{ora_a}!={ora_b}"
    return True, "OK"


_HEX64_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")


@dataclass(frozen=True)
class V8NegRiskOutcomeInput:
    market_id: str
    condition_id: str
    label: str
    yes_token_id: str
    no_token_id: str
    yes_book: V8NormalizedBook
    no_book: V8NormalizedBook
    fee_spec: FeeScheduleSpec
    neg_risk_market_id: str = ""
    neg_risk_augmented: bool = False
    enable_neg_risk_other: bool = False
    is_placeholder: bool = False
    is_other: bool = False
    is_closed: bool = False
    uma_status: str = ""


def verify_closed_intact_negrisk_slate(
    outcomes: Sequence[V8NegRiskOutcomeInput],
    *,
    event_neg_risk: bool,
    event_neg_risk_augmented: bool,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
) -> Tuple[bool, str]:
    """
    Unconditionally blocks incomplete, event-grouped, augmented, placeholder, or mutable-`Other`
    NegRisk slates (`R4` + `@verifier` strict 64-hex `negRiskMarketID` partition invariant).
    """
    if not event_neg_risk:
        return False, "NOT_NEGRISK_EVENT"
    if event_neg_risk_augmented:
        return False, "NEGRISK_AUGMENTED_PARTITION_TRAP_BLOCKED"
    if int(skipped_unresolved_sibling_count or 0) > 0:
        return False, f"SKIPPED_UNRESOLVED_SIBLINGS_IN_SLATE:{int(skipped_unresolved_sibling_count)}"
    n = len(outcomes)
    if n < 3:
        return False, f"INSUFFICIENT_NEGRISK_OUTCOMES:{n}"
    if expected_market_count is not None and int(expected_market_count) != n:
        return False, f"INCOMPLETE_SLATE_MARKET_COUNT:{n}!={int(expected_market_count)}"

    ok_safe, rsn_safe = check_v8_market_safety_guard(
        market_ids=[o.market_id for o in outcomes],
        uma_statuses=[o.uma_status for o in outcomes],
    )
    if not ok_safe:
        return False, rsn_safe

    nr_ids = {str(o.neg_risk_market_id or "").strip().lower() for o in outcomes}
    if len(nr_ids) != 1:
        return False, "MISMATCHED_NEGRISK_MARKET_IDS_ACROSS_SLATE"
    sole_nr_id = next(iter(nr_ids))
    if not _HEX64_RE.match(sole_nr_id):
        return False, f"MISSING_OR_NON_HEX64_NEGRISK_MARKET_ID:{sole_nr_id}"

    for o in outcomes:
        if o.neg_risk_augmented:
            return False, f"MARKET_LEVEL_NEGRISK_AUGMENTED_BLOCKED:{o.market_id}"
        if o.enable_neg_risk_other:
            return False, f"MARKET_LEVEL_NEGRISK_OTHER_ENABLED_BLOCKED:{o.market_id}"
        if o.is_closed:
            return False, f"CLOSED_SUBMARKET_IN_SLATE:{o.market_id}"
        if o.is_placeholder:
            return False, f"PLACEHOLDER_OUTCOME_BLOCKED:{o.label}"
        if o.is_other:
            return False, f"MUTABLE_OTHER_OUTCOME_BLOCKED:{o.label}"
        lbl_l = str(o.label or "").strip().lower()
        if lbl_l in {"other", "others", "field", "none of the above", "any other"} or lbl_l.startswith("placeholder"):
            return False, f"IMPLICIT_OTHER_OR_PLACEHOLDER_BLOCKED:{o.label}"
    return True, "OK"


# ============================================================================
# L2 Multi-Rung Exact Fee-Curve Walkers
# ============================================================================


def walk_l2_buy_cost_for_net_shares(
    book: V8NormalizedBook,
    target_net_shares: float,
    fee_spec: FeeScheduleSpec,
) -> Optional[Tuple[float, float, float, float]]:
    """
    Walks `book.asks` to acquire exact `target_net_shares` AFTER Polymarket Protocol V2
    outcome-share fee haircut (`h(p) = fee_ps(p) / p`).
    Returns `(total_usdc_cost, gross_shares_ordered, total_fee_usdc, worst_ask_px)` or `None` if depth insufficient.
    """
    q_req = float(target_net_shares or 0.0)
    if q_req <= 0.0 or not book.asks:
        return None
    rate = fee_spec.rate if fee_spec.fees_enabled else 0.0
    exp = fee_spec.exponent
    rem_net = q_req
    tot_usd = 0.0
    tot_gross_sh = 0.0
    tot_fee_usd = 0.0
    worst_px = book.asks[0][0]

    for px, avail_gross in book.asks:
        q_px, _ = quantize_polymarket_price(px, "BUY", explicit_tick_size=book.tick_size, is_maker=False)
        h = compute_v2_buy_share_haircut_frac(q_px, fee_rate=rate, fee_exponent=exp, is_maker=False)
        net_deliverable = avail_gross * max(0.50, 1.0 - h)
        if net_deliverable <= 1e-9:
            continue
        take_net = min(rem_net, net_deliverable)
        take_gross = take_net / max(0.50, 1.0 - h)
        rung_usd = take_gross * q_px
        rung_pure = take_net * q_px
        tot_usd += rung_usd
        tot_gross_sh += take_gross
        tot_fee_usd += max(0.0, rung_usd - rung_pure)
        worst_px = q_px
        rem_net -= take_net
        if rem_net <= 1e-9:
            return round(tot_usd, 6), round(tot_gross_sh, 6), round(tot_fee_usd, 6), round(worst_px, 6)
    return None


def walk_l2_sell_proceeds_for_shares(
    book: V8NormalizedBook,
    sell_shares: float,
    fee_spec: FeeScheduleSpec,
) -> Optional[Tuple[float, float, float]]:
    """
    Walks `book.bids` to sell exact `sell_shares` gross/net shares, deducting cash taker fee.
    Returns `(net_usdc_proceeds, total_fee_usdc, worst_bid_px)` or `None` if depth insufficient.
    """
    q_sell = float(sell_shares or 0.0)
    if q_sell <= 0.0 or not book.bids:
        return None
    rate = fee_spec.rate if fee_spec.fees_enabled else 0.0
    exp = fee_spec.exponent
    rem = q_sell
    tot_net_usd = 0.0
    tot_fee_usd = 0.0
    worst_px = book.bids[0][0]

    for px, avail_sh in book.bids:
        q_px, _ = quantize_polymarket_price(px, "SELL", explicit_tick_size=book.tick_size, is_maker=False)
        net_ps, _, fee_ps = compute_net_sell_proceeds_per_share(
            q_px, fee_rate=rate, fee_exponent=exp, is_maker=False
        )
        take = min(rem, avail_sh)
        if take <= 0.0:
            continue
        tot_net_usd += take * net_ps
        tot_fee_usd += take * fee_ps
        worst_px = q_px
        rem -= take
        if rem <= 1e-9:
            return round(tot_net_usd, 6), round(tot_fee_usd, 6), round(worst_px, 6)
    return None


# ============================================================================
# Engine 1 (`SYNTH_SPLIT_ROUTER`): Synthetic Split-Sell & NegRisk Convert Router
# ============================================================================


@dataclass(frozen=True)
class SynthBinaryRouteQuote:
    market_id: str
    target_side: str  # "YES" | "NO"
    shares: float
    recommended_route: str  # "SYNTH_SPLIT_SELL" | "DIRECT_ASK" | "UNFILLABLE"
    effective_unit_cost: float
    direct_unit_cost: Optional[float]
    synth_split_unit_cost: Optional[float]
    savings_per_share: float
    savings_bps: float
    integer_shares_preserved: bool
    raced_bid_fallback: str  # "CTF_MERGE_ZERO_LOSS"
    direct_gross_shares_needed: Optional[float] = None
    opp_worst_bid_px: Optional[float] = None
    target_worst_ask_px: Optional[float] = None


def compute_v2_haircut_asymmetry_savings_per_share(
    price: float,
    *,
    fee_rate: float,
    fee_exponent: float = 1.0,
) -> float:
    """
    Closed-form V8 Protocol-V2 Haircut Asymmetry Theorem:
    When `ask(target) == p` and `bid(opp) == 1 - p` on a fee-bearing binary market,
    `f(p) = r * (p*(1 - p))**exp == f(1 - p)`:
      Cost_direct(p) = p / (1 - f(p)/p) = p + f(p) + f(p)^2 / (p - f(p))
      Cost_synth(p)  = 1 - ((1 - p) - f(1 - p)) = p + f(p)
      Savings(p)     = Cost_direct(p) - Cost_synth(p) = f(p)^2 / (p - f(p)) > 0  for all r > 0!
    """
    p = float(price)
    if fee_rate <= 0.0 or p <= 0.001 or p >= 0.999:
        return 0.0
    f = compute_polymarket_taker_fee_per_gross_share(p, fee_rate=fee_rate, fee_exponent=fee_exponent, is_maker=False)
    if f <= 0.0 or p <= f:
        return 0.0
    return round((f * f) / (p - f), 8)


def evaluate_binary_synth_acquisition_route(
    *,
    market_id: str,
    target_side: str,
    target_book: V8NormalizedBook,
    opp_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    shares: float = 10.0,
    uma_status: str = "",
    relayer_split_gas_usd: float = 0.0,
) -> SynthBinaryRouteQuote:
    """
    Compares acquiring `shares` net integer shares of `target_side` via:
      1. `DIRECT_ASK`: crossing `target_book.asks` (`Cost_direct`), vs
      2. `SYNTH_SPLIT_SELL`: gasless Relayer V2 `CTF.splitPosition($1.00 * Q)` -> immediate FOK
         `SELL Q` of `opp_side` into `opp_book.bids` (`Cost_synth = Q - NetRev(opp) + gas`).
    If `SELL opp` kills (raced bid), caller holds `Q YES + Q NO` and merges via `CTF.mergePositions`
    for `$1.00 * Q` cash (`$0.00` directional principal loss).
    """
    q = float(math.floor(max(0.0, float(shares)) + 1e-9))
    ok_s, _ = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    if not ok_s or q < max(target_book.min_order_size, DEFAULT_MIN_ORDER_SHARES):
        return SynthBinaryRouteQuote(
            market_id=str(market_id),
            target_side=target_side.upper(),
            shares=q,
            recommended_route="UNFILLABLE",
            effective_unit_cost=9.99,
            direct_unit_cost=None,
            synth_split_unit_cost=None,
            savings_per_share=0.0,
            savings_bps=0.0,
            integer_shares_preserved=False,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
        )

    dir_walk = walk_l2_buy_cost_for_net_shares(target_book, q, fee_spec)
    opp_walk = walk_l2_sell_proceeds_for_shares(opp_book, q, fee_spec)

    dir_unit: Optional[float] = None
    dir_gross: Optional[float] = None
    t_worst: Optional[float] = None
    if dir_walk is not None and dir_walk[0] >= DEFAULT_MIN_MARKETABLE_BUY_USD:
        dir_unit = round(dir_walk[0] / q, 6)
        dir_gross = dir_walk[1]
        t_worst = dir_walk[3]

    syn_unit: Optional[float] = None
    o_worst: Optional[float] = None
    if opp_walk is not None:
        tot_syn_cost = (1.0 * q) - opp_walk[0] + max(0.0, float(relayer_split_gas_usd))
        if tot_syn_cost > 0.0:
            syn_unit = round(tot_syn_cost / q, 6)
            o_worst = opp_walk[2]

    if dir_unit is None and syn_unit is None:
        return SynthBinaryRouteQuote(
            market_id=str(market_id),
            target_side=target_side.upper(),
            shares=q,
            recommended_route="UNFILLABLE",
            effective_unit_cost=9.99,
            direct_unit_cost=None,
            synth_split_unit_cost=None,
            savings_per_share=0.0,
            savings_bps=0.0,
            integer_shares_preserved=False,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
        )

    if syn_unit is not None and (dir_unit is None or syn_unit < dir_unit - 1e-6):
        sav = round((dir_unit - syn_unit) if dir_unit is not None else 0.0, 6)
        return SynthBinaryRouteQuote(
            market_id=str(market_id),
            target_side=target_side.upper(),
            shares=q,
            recommended_route="SYNTH_SPLIT_SELL",
            effective_unit_cost=syn_unit,
            direct_unit_cost=dir_unit,
            synth_split_unit_cost=syn_unit,
            savings_per_share=sav,
            savings_bps=round(sav * 10_000.0, 2),
            integer_shares_preserved=True,
            raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
            direct_gross_shares_needed=dir_gross,
            opp_worst_bid_px=o_worst,
            target_worst_ask_px=t_worst,
        )

    assert dir_unit is not None
    return SynthBinaryRouteQuote(
        market_id=str(market_id),
        target_side=target_side.upper(),
        shares=q,
        recommended_route="DIRECT_ASK",
        effective_unit_cost=dir_unit,
        direct_unit_cost=dir_unit,
        synth_split_unit_cost=syn_unit,
        savings_per_share=0.0,
        savings_bps=0.0,
        integer_shares_preserved=bool(not fee_spec.fees_enabled or fee_spec.rate <= 0.0),
        raced_bid_fallback="CTF_MERGE_ZERO_LOSS",
        direct_gross_shares_needed=dir_gross,
        opp_worst_bid_px=o_worst,
        target_worst_ask_px=t_worst,
    )


@dataclass(frozen=True)
class UpgradedBoxRoutePlan:
    box_id: str
    shares: float
    leg_a_route: SynthBinaryRouteQuote
    leg_b_route: SynthBinaryRouteQuote
    direct_box_unit_cost: Optional[float]
    routed_box_unit_cost: float
    guaranteed_floor_payout_per_share: float
    corridor_payout_per_share: float
    direct_net_floor_per_share: Optional[float]
    routed_net_floor_per_share: float
    route_savings_bps: float
    turned_sub_hurdle_into_positive: bool
    executable_net_floor_usd: float
    lockup_hours: float
    velocity_bps_per_hr: float
    live_eligible: bool
    block_reason: str = ""

    @property
    def leg_a_chosen_route(self) -> str:
        return (
            "SYNTH_SPLIT_SELL_OPP"
            if self.leg_a_route.recommended_route == "SYNTH_SPLIT_SELL"
            else self.leg_a_route.recommended_route
        )

    @property
    def leg_b_chosen_route(self) -> str:
        return (
            "SYNTH_SPLIT_SELL_OPP"
            if self.leg_b_route.recommended_route == "SYNTH_SPLIT_SELL"
            else self.leg_b_route.recommended_route
        )


def upgrade_two_leg_box_with_synth_routing(
    *,
    box_id: str,
    leg_a_market_id: str,
    leg_a_side: str,
    leg_a_target_book: V8NormalizedBook,
    leg_a_opp_book: V8NormalizedBook,
    leg_a_fee: FeeScheduleSpec,
    leg_b_market_id: str,
    leg_b_side: str,
    leg_b_target_book: V8NormalizedBook,
    leg_b_opp_book: V8NormalizedBook,
    leg_b_fee: FeeScheduleSpec,
    shares: float = 10.0,
    guaranteed_floor_payout_per_share: float = 1.0,
    corridor_payout_per_share: float = 2.0,
    min_net_edge_per_share: float = 0.004,
    lockup_hours: float = 0.25,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    existing_event_exposure_usd: float = 0.0,
    uma_statuses: Sequence[str] = (),
    same_correlated_event: bool = False,
) -> UpgradedBoxRoutePlan:
    """
    Evaluates all 4 `(DIRECT_ASK | SYNTH_SPLIT_SELL)^2` execution paths for a 2-leg structural
    box (`D1`, `CAL1`, `COND1`, `C1`, `SP1`, `SP3`) and checks whether synthetic split-sell routing
    lifts a sub-hurdle box above `min_net_edge_per_share` while respecting `15%` (`D-007` same-event)
    or `25%` (cross-event opposing box) reconciled-NAV sizing.
    """
    ok_s, rsn_s = check_v8_market_safety_guard(
        market_ids=(leg_a_market_id, leg_b_market_id),
        uma_statuses=uma_statuses,
    )
    cap_usd = compute_v8_reconciled_concentration_cap_usd(
        reconciled_nav_usd,
        is_two_leg_opposing_box=(not bool(same_correlated_event)),
        existing_event_exposure_usd=existing_event_exposure_usd,
    )
    q = float(math.floor(max(0.0, float(shares)) + 1e-9))

    qa = evaluate_binary_synth_acquisition_route(
        market_id=leg_a_market_id,
        target_side=leg_a_side,
        target_book=leg_a_target_book,
        opp_book=leg_a_opp_book,
        fee_spec=leg_a_fee,
        shares=q,
    )
    qb = evaluate_binary_synth_acquisition_route(
        market_id=leg_b_market_id,
        target_side=leg_b_side,
        target_book=leg_b_target_book,
        opp_book=leg_b_opp_book,
        fee_spec=leg_b_fee,
        shares=q,
    )

    if not ok_s or qa.recommended_route == "UNFILLABLE" or qb.recommended_route == "UNFILLABLE":
        return UpgradedBoxRoutePlan(
            box_id=box_id,
            shares=q,
            leg_a_route=qa,
            leg_b_route=qb,
            direct_box_unit_cost=None,
            routed_box_unit_cost=9.99,
            guaranteed_floor_payout_per_share=guaranteed_floor_payout_per_share,
            corridor_payout_per_share=corridor_payout_per_share,
            direct_net_floor_per_share=None,
            routed_net_floor_per_share=-8.99,
            route_savings_bps=0.0,
            turned_sub_hurdle_into_positive=False,
            executable_net_floor_usd=0.0,
            lockup_hours=max(0.01, float(lockup_hours)),
            velocity_bps_per_hr=0.0,
            live_eligible=False,
            block_reason=(rsn_s if not ok_s else "UNFILLABLE_L2_DEPTH"),
        )

    dir_box = (
        round(qa.direct_unit_cost + qb.direct_unit_cost, 6)
        if (qa.direct_unit_cost is not None and qb.direct_unit_cost is not None)
        else None
    )
    routed_box = round(qa.effective_unit_cost + qb.effective_unit_cost, 6)
    floor_ps = float(guaranteed_floor_payout_per_share)
    dir_net = round(floor_ps - dir_box, 6) if dir_box is not None else None
    routed_net = round(floor_ps - routed_box, 6)
    sav_bps = round(((dir_box - routed_box) * 10_000.0) if dir_box is not None else 0.0, 2)
    flipped = bool(
        routed_net >= min_net_edge_per_share - 1e-9
        and (dir_net is None or dir_net < min_net_edge_per_share - 1e-9)
    )

    tot_cost_usd = routed_box * q
    block_r = ""
    if routed_net < min_net_edge_per_share - 1e-9:
        block_r = f"BELOW_MIN_NET_EDGE:{routed_net:.5f}<{min_net_edge_per_share:.5f}"
    elif tot_cost_usd > cap_usd + 1e-6:
        _cap_lbl = "EXCEEDS_15PCT_RECONCILED_NAV_EVENT_CAP" if same_correlated_event else "EXCEEDS_25PCT_RECONCILED_NAV_BOX_CAP"
        block_r = f"{_cap_lbl}:{tot_cost_usd:.2f}>{cap_usd:.2f}"

    eff_h = max(0.008, float(lockup_hours))
    vel_bps_hr = round(((routed_net / max(0.05, routed_box)) * 10_000.0) / eff_h, 2) if routed_net > 0 else 0.0
    return UpgradedBoxRoutePlan(
        box_id=box_id,
        shares=q,
        leg_a_route=qa,
        leg_b_route=qb,
        direct_box_unit_cost=dir_box,
        routed_box_unit_cost=routed_box,
        guaranteed_floor_payout_per_share=floor_ps,
        corridor_payout_per_share=float(corridor_payout_per_share),
        direct_net_floor_per_share=dir_net,
        routed_net_floor_per_share=routed_net,
        route_savings_bps=sav_bps,
        turned_sub_hurdle_into_positive=flipped,
        executable_net_floor_usd=round(routed_net * q, 6),
        lockup_hours=eff_h,
        velocity_bps_per_hr=vel_bps_hr,
        live_eligible=(block_r == ""),
        block_reason=block_r,
    )


@dataclass(frozen=True)
class NegRiskConvertSynthQuote:
    event_id: str
    target_market_id: str
    target_label: str
    n_outcomes: int
    clob_buy_legs_count: int
    shares: float
    direct_yes_unit_cost: Optional[float]
    synth_convert_yes_unit_cost: float
    savings_per_share: float
    savings_bps: float
    instant_roundtrip_bid_px: Optional[float]
    instant_roundtrip_net_arb_per_share: float
    d007_live_eligible_at_nav: bool
    block_reason: str = ""


def evaluate_closed_negrisk_convert_acquisition(
    *,
    event_id: str,
    outcomes: Sequence[V8NegRiskOutcomeInput],
    event_neg_risk: bool = True,
    event_neg_risk_augmented: bool = False,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
    shares: float = 10.0,
    negrisk_fee_bips: int = 0,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    certified_multileg_3plus_live_enabled: bool = False,
) -> List[NegRiskConvertSynthQuote]:
    """
    Evaluates acquiring `YES_i` across a verified closed non-augmented `NegRisk` slate by buying
    the `N - 1` complementary `NO_j` (`j != i`) legs and calling `NegRiskAdapterV2.convertPositions`:
      `m = N - 1` `NO` shares -> `(N - 2)*(1 - c)` `pUSD` cash + `(1 - c)` `YES_i` shares!
    When `N == 3` (e.g., 3-way sports `Home/Draw/Away` or 3-bracket Fed decision), `clob_buy_legs_count == 2`,
    which is 100% `D-007` live-eligible below `$500` reconciled NAV! For `N >= 4` (`>= 3` CLOB legs),
    tags `D007_MULTILEG_3PLUS_QUARANTINED_BELOW_500_NAV` unless `reconciled_nav_usd >= 500` and certified.
    """
    ok_nr, _ = verify_closed_intact_negrisk_slate(
        outcomes,
        event_neg_risk=event_neg_risk,
        event_neg_risk_augmented=event_neg_risk_augmented,
        expected_market_count=expected_market_count,
        skipped_unresolved_sibling_count=skipped_unresolved_sibling_count,
    )
    if not ok_nr:
        return []

    q_out = float(math.floor(max(DEFAULT_MIN_ORDER_SHARES, float(shares)) + 1e-9))
    c_fee = max(0.0, min(0.10, float(negrisk_fee_bips or 0) / 10_000.0))
    one_minus_c = 1.0 - c_fee
    if one_minus_c <= 0.50:
        return []
    q_no_in = q_out / one_minus_c

    no_walks: List[Optional[Tuple[float, float, float, float]]] = [
        walk_l2_buy_cost_for_net_shares(o.no_book, q_no_in, o.fee_spec) for o in outcomes
    ]

    n = len(outcomes)
    clob_legs = n - 1
    d007_ok = bool(
        clob_legs <= 2
        or (float(reconciled_nav_usd) >= DEFAULT_D007_MULTILEG_NAV_FLOOR_USD and certified_multileg_3plus_live_enabled)
    )
    d007_reason = "" if d007_ok else "D007_MULTILEG_3PLUS_QUARANTINED_BELOW_500_NAV"

    results: List[NegRiskConvertSynthQuote] = []
    for idx, out in enumerate(outcomes):
        # Target `idx`'s own `no_book` (`j == idx`) is NEVER bought; only check complementary `j != idx`!
        if any(no_walks[j] is None for j in range(n) if j != idx):
            continue
        comp_no_usd = sum(no_walks[j][0] for j in range(n) if j != idx and no_walks[j] is not None)
        cash_returned_usd = float(n - 2) * q_out
        synth_tot_usd = comp_no_usd - cash_returned_usd
        if synth_tot_usd <= 0.0:
            # Even better than cheap acquisition: freeroll / pure cash arbitrage!
            synth_unit = round(synth_tot_usd / q_out, 6)
        else:
            synth_unit = round(synth_tot_usd / q_out, 6)

        dir_y_walk = walk_l2_buy_cost_for_net_shares(out.yes_book, q_out, out.fee_spec)
        dir_unit = round(dir_y_walk[0] / q_out, 6) if dir_y_walk is not None else None

        sell_y_walk = walk_l2_sell_proceeds_for_shares(out.yes_book, q_out, out.fee_spec)
        rt_bid_px = out.yes_book.best_bid
        rt_net_ps = round((sell_y_walk[0] / q_out) - synth_unit, 6) if sell_y_walk is not None else -9.99

        if dir_unit is None or synth_unit < dir_unit - 1e-6 or rt_net_ps > 0.0:
            sav = round((dir_unit - synth_unit) if dir_unit is not None else 0.0, 6)
            results.append(
                NegRiskConvertSynthQuote(
                    event_id=str(event_id),
                    target_market_id=out.market_id,
                    target_label=out.label,
                    n_outcomes=n,
                    clob_buy_legs_count=clob_legs,
                    shares=q_out,
                    direct_yes_unit_cost=dir_unit,
                    synth_convert_yes_unit_cost=synth_unit,
                    savings_per_share=sav,
                    savings_bps=round(sav * 10_000.0, 2),
                    instant_roundtrip_bid_px=rt_bid_px,
                    instant_roundtrip_net_arb_per_share=rt_net_ps,
                    d007_live_eligible_at_nav=d007_ok,
                    block_reason=d007_reason,
                )
            )
    results.sort(key=lambda r: (r.instant_roundtrip_net_arb_per_share, r.savings_per_share), reverse=True)
    return results


# ============================================================================
# Engine 2 (`LP_REWARD_ARB`): Polymarket Liquidity Rewards + Holding + Rebates
# ============================================================================


@dataclass(frozen=True)
class LPRewardEvaluation:
    market_id: str
    condition_id: str
    mode: str  # "LP_2B_POST_CLINCH_TAIL_LOCK" | "LP_2A_COVER_FLOOR_COMPLETE_SET" | "LP_2A_UNHEDGED_MIDBOOK_SHADOW"
    opportunity_class: str  # OpportunityClass value
    live_riskless_eligible: bool
    daily_pool_usd: float
    rewards_min_size: float
    rewards_max_spread_cents: float
    midpoint: float
    spread: float
    competing_pool_q_upper_bound: float
    our_quote_shares: float
    capital_required_usd: float
    our_q_min_score: float
    conservative_lp_reward_usd_per_day: float
    holding_reward_usd_per_day: float
    total_yield_usd_per_day: float
    yield_per_dollar_day: float
    velocity_bps_per_hr: float
    worst_case_single_fill_pnl_per_share: float
    both_fill_pnl_per_share: float
    scaled_daily_usd_at_49_nav: float
    scaled_daily_usd_at_150_nav: float
    scaled_daily_usd_at_264_live_nav: float
    scaled_daily_usd_at_500_nav: float
    policy_note: str = ""
    recommended_bid_px: float = 0.0
    recommended_ask_px: float = 0.0
    recommended_ask_no_px: float = 0.0
    fee_rate_bps: float = 0.0
    volume_24hr: float = 0.0
    composite_rank_score: float = 0.0


def compute_lp2a_composite_rank_score(
    *,
    scaled_daily_lp_plus_hold_usd: float,
    daily_pool_usd: float,
    holding_reward_usd_per_day: float,
    volume_24hr: float,
    worst_case_single_fill_pnl_per_share: float = 0.0,
) -> float:
    """
    Ranks `LP_2A` Complete-Set Cover-Floor candidates jointly by:
      1. Scaled conservative daily LP reward + `4%` APY holding yield USD at live NAV (`$263.94`),
      2. Total daily market reward pool depth (`log1p(daily_pool_usd)` tie-breaker),
      3. Active 24h market turnover (`log1p(volume_24hr)`) so actively traded books rank ahead of dead 0-turnover books,
      4. Positive 1-leg L2 unwind cover floor cushion (`worst_case_single_fill_pnl_per_share`).
    """
    yld_u = max(0.0, float(scaled_daily_lp_plus_hold_usd))
    pool_u = max(0.0, float(daily_pool_usd))
    hold_u = max(0.0, float(holding_reward_usd_per_day))
    vol_u = max(0.0, float(volume_24hr))
    flr_u = max(0.0, float(worst_case_single_fill_pnl_per_share))
    turnover_boost = 0.08 * math.log1p(vol_u / 250.0) if vol_u > 0.0 else 0.0
    pool_boost = 0.03 * math.log1p(pool_u)
    floor_boost = min(0.15, flr_u * 8.0)
    return round(yld_u + (hold_u * 2.0) + turnover_boost + pool_boost + floor_boost, 6)


def compute_polymarket_quadratic_spread_score(
    distance_from_mid: float,
    max_spread: float,
    size_shares: float,
    min_size_shares: float,
) -> float:
    """Exact Polymarket LP score `((v - s) / v)^2 * size` for `0 <= s < v` and `size >= min_size`."""
    v = float(max_spread)
    s = abs(float(distance_from_mid))
    q = float(size_shares)
    if v <= 0.0 or s >= v or q < float(min_size_shares) - 1e-9 or q <= 0.0:
        return 0.0
    ratio = (v - s) / v
    return round((ratio * ratio) * q, 6)


def compute_polymarket_q_min(
    q_one: float,
    q_two: float,
    midpoint: float,
    *,
    single_sided_divisor: float = 3.0,
) -> float:
    """
    Polymarket official two-sided multiplier rule:
      - If `midpoint in [0.10, 0.90]`: `max(min(Q_one, Q_two), max(Q_one / c, Q_two / c))` (`c = 3.0`).
      - If `midpoint < 0.10` or `midpoint > 0.90` (tail / post-clinch zone): strict two-sided
        liquidity required (`min(Q_one, Q_two)` — single-sided quotes score `0.0`!).
    """
    q1 = max(0.0, float(q_one))
    q2 = max(0.0, float(q_two))
    m = float(midpoint)
    if m < 0.10 or m > 0.90:
        return round(min(q1, q2), 6)
    c = max(1.0, float(single_sided_divisor))
    return round(max(min(q1, q2), max(q1 / c, q2 / c)), 6)


def compute_public_l2_competing_pool_upper_bound(
    yes_book: V8NormalizedBook,
    *,
    max_spread: float,
    midpoint: Optional[float] = None,
) -> float:
    """
    Exact Public-L2 Competing-Pool Upper Bound Lemma:
      For every individual maker `i` with side scores `(x_i, y_i)`:
        `Q_min,i = max(min(x_i, y_i), max(x_i, y_i)/3) <= 0.5 * (x_i + y_i)` on `[0.10, 0.90]`,
        and `Q_min,i = min(x_i, y_i)` in tails (`< 0.10` or `> 0.90`).
      Summing across all makers on the public L2 book guarantees:
        `sum_i Q_min,i <= 0.5 * (S_bids + S_asks)` on `[0.10, 0.90]`, and `<= min(S_bids, S_asks)` in tails!
      Using this upper bound in `R_daily * our_Q / (Q_pool_ub + our_Q)` produces a strictly
      conservative lower bound on realized daily LP reward USD.
    """
    mid = midpoint if midpoint is not None else yes_book.midpoint
    v = float(max_spread)
    if mid is None or v <= 0.0:
        return 0.0
    s_bids = sum(
        ((v - abs(px - mid)) / v) ** 2 * sz
        for px, sz in yes_book.bids
        if abs(px - mid) < v
    )
    s_asks = sum(
        ((v - abs(px - mid)) / v) ** 2 * sz
        for px, sz in yes_book.asks
        if abs(px - mid) < v
    )
    if mid < 0.10 or mid > 0.90:
        return round(min(s_bids, s_asks), 6)
    return round(0.5 * (s_bids + s_asks), 6)


def evaluate_lp_reward_and_rebate_market(
    *,
    market_id: str,
    condition_id: str,
    yes_book: V8NormalizedBook,
    no_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    daily_pool_usd: float,
    rewards_min_size: float,
    rewards_max_spread_cents: float,
    holding_rewards_enabled: bool = False,
    is_post_clinch_locked: bool = False,
    clinched_winner_side: str = "",  # "YES" | "NO" | ""
    held_winner_basis_px: Optional[float] = None,
    uma_status: str = "",
    volume_24hr: float = 0.0,
    min_live_cover_floor_per_share: float = 0.0012,
) -> Optional[LPRewardEvaluation]:
    """
    Quantifies exact conservative LP reward + Holding reward yield across `$49.12`, `$150`, and `$500`
    reconciled NAV, while enforcing Dominus `D-005` / `UNHEDGED_MIDBOOK_CLOB_REWARDS` classification:
      - `LP_2B_POST_CLINCH_TAIL_LOCK`: when `is_post_clinch_locked=True` (`p_lock == 1.00`), pairs
        `BUY WINNER @ bid_px` + held `SELL WINNER @ 0.999` inside `rewards_max_spread`, unlocking
        two-sided `Q_min > 0` in the `m > 0.90` tail. Marked `CLASS_A` / `live_riskless_eligible=True`
        ONLY when `held_winner_basis_px <= ask_px` (`worst_case_single_fill_pnl_per_share >= $0.00`
        strictly ex-rewards per `D-005`!). If quoting from a fresh `$1.00` split (`basis = 1.000`),
        `sell_leg_pnl = -0.001/sh` so it is classified `CLASS_B` (`live_riskless_eligible=False`).
      - `LP_2A_COVER_FLOOR_COMPLETE_SET` (`CLASS_B` under strict `1-leg L2 unwind floor >= +$0.0012/sh`,
        `live_riskless_eligible=True` for stateful complete-set cover-floor orchestrator) vs
        `LP_2A_UNHEDGED_MIDBOOK_SHADOW` (`CLASS_C`, strictly shadow-only `live_riskless_eligible=False`
        due to single-fill jump/adverse-selection exposure).
    """
    ok_s, _ = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    if not ok_s or daily_pool_usd <= 0.0 or rewards_max_spread_cents <= 0.0 or rewards_min_size <= 0.0:
        return None

    fee_bps_val = round(max(0.0, float(getattr(fee_spec, "rate", 0.0) or 0.0)) * 10_000.0, 4)
    vol24_val = max(0.0, float(volume_24hr or 0.0))
    v = float(rewards_max_spread_cents) / 100.0
    min_sz = max(DEFAULT_MIN_ORDER_SHARES, float(rewards_min_size))

    # Case 2B: Post-Clinch Tail Two-Sided LP Lock (`p_lock == 1.00`) — evaluated BEFORE `yes_book.midpoint`
    # so `NO`-winner clinches whose dead `yes_book` has empty bids (`midpoint is None`) still succeed!
    if is_post_clinch_locked and clinched_winner_side.upper() in {"YES", "NO"}:
        w_side = clinched_winner_side.upper()
        w_book = yes_book if w_side == "YES" else no_book
        w_mid = w_book.midpoint
        w_bb = w_book.best_bid
        w_ba = w_book.best_ask
        if w_mid is None or w_bb is None or w_ba is None or w_mid < 0.92:
            return None
        q_pool_ub = compute_public_l2_competing_pool_upper_bound(w_book, max_spread=v, midpoint=w_mid)
        tk = 0.01 if (w_mid < 0.96 - 1e-9 or w_book.tick_size >= 0.009) else 0.001
        top_ask = 0.99 if tk >= 0.009 else 0.999
        max_in_band_ask = round(math.floor(((w_mid + v - 1e-6) / tk) + 1e-9) * tk, 2 if tk >= 0.009 else 3)
        ask_px = min(top_ask, max_in_band_ask)
        if ask_px <= w_bb + 1e-9:
            return None
        raw_bid = min(0.996, w_ba - tk, ask_px - tk, max(w_mid - min(v * 0.60, 0.005), 0.90))
        bid_tk = 0.01 if (raw_bid < 0.96 - 1e-9 or tk >= 0.009) else 0.001
        bid_px = round(math.floor(min(raw_bid, w_ba - 1e-6, ask_px - 1e-6) / bid_tk) * bid_tk, 2 if bid_tk >= 0.009 else 3)
        if bid_px <= 0.0 or bid_px >= w_ba - 1e-9 or bid_px >= ask_px - 1e-9:
            return None
        s_bid = abs(w_mid - bid_px)
        s_ask = abs(ask_px - w_mid)
        sc_bid = compute_polymarket_quadratic_spread_score(s_bid, v, min_sz, min_sz)
        sc_ask = compute_polymarket_quadratic_spread_score(s_ask, v, min_sz, min_sz)
        our_q = compute_polymarket_q_min(sc_bid, sc_ask, w_mid)
        if our_q <= 0.0:
            return None
        basis_px = 1.0 if held_winner_basis_px is None else float(held_winner_basis_px)
        if not math.isfinite(basis_px) or basis_px <= 0.0 or basis_px > 1.0:
            basis_px = 1.0
        # Capital required for two-sided tail lock: `min_sz * bid_px` cash bid + `min_sz * basis_px` held/split winner
        cap_req = round(min_sz * (bid_px + basis_px), 4)
        lp_day = float(daily_pool_usd) * (our_q / max(our_q, q_pool_ub + our_q))
        hold_day = (min_sz * 1.0 * HOLDING_REWARDS_APY / 365.0) if holding_rewards_enabled else 0.0
        tot_day = lp_day + hold_day
        yld_d = tot_day / max(1.0, cap_req)
        vel_hr = (yld_d / 24.0) * 10_000.0

        buy_fill_pnl_ps = 1.0 - bid_px
        sell_fill_pnl_ps = ask_px - basis_px
        worst_1leg_ps = round(min(buy_fill_pnl_ps, sell_fill_pnl_ps), 6)
        both_2leg_ps = round(buy_fill_pnl_ps + sell_fill_pnl_ps, 6)
        ex_reward_zero_loss = bool(worst_1leg_ps >= -1e-9 and both_2leg_ps >= -1e-9)

        def _scale_clinch(nav: float) -> float:
            # Single-event 15% cap applies to post-clinch carry (`§7.1a`)
            slot_cap = 0.15 * nav
            if slot_cap < cap_req:
                return 0.0
            mult = math.floor(slot_cap / cap_req)
            q_s = our_q * mult
            return round(
                float(daily_pool_usd) * (q_s / max(q_s, q_pool_ub + q_s)) + hold_day * mult,
                4,
            )

        scaled_live_clinch = _scale_clinch(LIVE_RECONCILED_NAV_USD)
        comp_score_clinch = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=scaled_live_clinch,
            daily_pool_usd=daily_pool_usd,
            holding_reward_usd_per_day=hold_day,
            volume_24hr=vol24_val,
            worst_case_single_fill_pnl_per_share=worst_1leg_ps,
        )

        return LPRewardEvaluation(
            market_id=str(market_id),
            condition_id=str(condition_id),
            mode="LP_2B_POST_CLINCH_TAIL_LOCK",
            opportunity_class=(OpportunityClass.CLASS_A.value if ex_reward_zero_loss else OpportunityClass.CLASS_B.value),
            live_riskless_eligible=ex_reward_zero_loss,
            daily_pool_usd=round(float(daily_pool_usd), 4),
            rewards_min_size=min_sz,
            rewards_max_spread_cents=float(rewards_max_spread_cents),
            midpoint=round(w_mid, 6),
            spread=round(w_book.spread or 0.0, 6),
            competing_pool_q_upper_bound=q_pool_ub,
            our_quote_shares=min_sz,
            capital_required_usd=cap_req,
            our_q_min_score=our_q,
            conservative_lp_reward_usd_per_day=round(lp_day, 6),
            holding_reward_usd_per_day=round(hold_day, 6),
            total_yield_usd_per_day=round(tot_day, 6),
            yield_per_dollar_day=round(yld_d, 6),
            velocity_bps_per_hr=round(vel_hr, 2),
            worst_case_single_fill_pnl_per_share=worst_1leg_ps,
            both_fill_pnl_per_share=both_2leg_ps,
            scaled_daily_usd_at_49_nav=_scale_clinch(49.12),
            scaled_daily_usd_at_150_nav=_scale_clinch(150.0),
            scaled_daily_usd_at_264_live_nav=scaled_live_clinch,
            scaled_daily_usd_at_500_nav=_scale_clinch(500.0),
            policy_note=(
                f"Post-clinch two-sided tail quote (`{bid_px:.3f}/{ask_px:.3f}`, basis={basis_px:.4f}); "
                f"ex-reward 1-leg floor={worst_1leg_ps:+.4f}/sh; 15% NAV event cap enforced."
            ),
            recommended_bid_px=bid_px,
            recommended_ask_px=ask_px,
            recommended_ask_no_px=round(max(0.001, 1.0 - bid_px), 4),
            fee_rate_bps=fee_bps_val,
            volume_24hr=round(vol24_val, 2),
            composite_rank_score=comp_score_clinch,
        )

    mid = yes_book.midpoint
    sp = yes_book.spread
    if mid is None or sp is None:
        return None
    q_pool_ub = compute_public_l2_competing_pool_upper_bound(yes_book, max_spread=v, midpoint=mid)

    # Case 2A: Complete-Set Pre-Split (`$1.00 -> 1 YES + 1 NO`) Resting Maker Asks (`SELL YES @ a_y`, `SELL NO @ a_n`)
    tk_mid = infer_polymarket_tick_size(mid, yes_book.tick_size)
    # Place asks at `max(best_ask, mid + max(tk, 0.01))` while staying strictly inside `mid + v`
    target_offset = max(tk_mid, 0.01, min(sp * 0.5 + tk_mid, v * 0.55))
    if target_offset >= v:
        target_offset = v * 0.75
    if target_offset >= v or target_offset <= 0.0:
        return None

    raw_ask_yes = mid + target_offset
    raw_ask_no = (1.0 - mid) + target_offset
    tk_yes = infer_polymarket_tick_size(raw_ask_yes, yes_book.tick_size)
    tk_no = infer_polymarket_tick_size(raw_ask_no, no_book.tick_size)
    ask_yes_px, _ = quantize_polymarket_price(raw_ask_yes, "SELL", explicit_tick_size=tk_yes, is_maker=True)
    ask_no_px, _ = quantize_polymarket_price(raw_ask_no, "SELL", explicit_tick_size=tk_no, is_maker=True)
    if yes_book.best_bid is not None and ask_yes_px <= yes_book.best_bid + 1e-9:
        tk_y_step = infer_polymarket_tick_size(yes_book.best_bid + tk_yes, yes_book.tick_size)
        ask_yes_px = round(yes_book.best_bid + tk_y_step, 4)
    if no_book.best_bid is not None and ask_no_px <= no_book.best_bid + 1e-9:
        tk_n_step = infer_polymarket_tick_size(no_book.best_bid + tk_no, no_book.tick_size)
        ask_no_px = round(no_book.best_bid + tk_n_step, 4)

    # Exact single-leg fill unwind check (`Mode 4C` cover floor vs adverse jump):
    # If `SELL YES @ ask_yes_px` fills alone, immediate L2 unwind sells `min_sz` NO into `no_book.bids`.
    unw_no = walk_l2_sell_proceeds_for_shares(no_book, min_sz, fee_spec)
    unw_yes = walk_l2_sell_proceeds_for_shares(yes_book, min_sz, fee_spec)
    min_floor_req = max(0.0, float(min_live_cover_floor_per_share))

    # If a 1-tick step upward inside `mid + v` lifts a borderline `0.0000/sh` unwind floor above `+$0.0012/sh`
    # while remaining eligible for quadratic LP rewards, apply the exact 1-tick cover-floor lift.
    if sp <= 0.03 + 1e-9 and unw_no is not None and unw_yes is not None:
        sf_y0 = (ask_yes_px + (unw_no[0] / min_sz)) - 1.0
        sf_n0 = (ask_no_px + (unw_yes[0] / min_sz)) - 1.0
        if -0.01 <= sf_y0 < min_floor_req:
            cand_ay = round(ask_yes_px + tk_yes, 4)
            if cand_ay < 1.0 and abs(cand_ay - mid) < v - 1e-6 and (cand_ay + (unw_no[0] / min_sz) - 1.0) >= min_floor_req - 1e-9:
                ask_yes_px = cand_ay
        if -0.01 <= sf_n0 < min_floor_req:
            cand_an = round(ask_no_px + tk_no, 4)
            if cand_an < 1.0 and abs((1.0 - cand_an) - mid) < v - 1e-6 and (cand_an + (unw_yes[0] / min_sz) - 1.0) >= min_floor_req - 1e-9:
                ask_no_px = cand_an

    s_y = abs(ask_yes_px - mid)
    s_n = abs((1.0 - ask_no_px) - mid)  # `SELL NO @ ask_no` == `BUY YES @ 1 - ask_no` on side 1!
    sc_two = compute_polymarket_quadratic_spread_score(s_y, v, min_sz, min_sz)
    sc_one = compute_polymarket_quadratic_spread_score(s_n, v, min_sz, min_sz)
    our_q = compute_polymarket_q_min(sc_one, sc_two, mid)
    if our_q <= 0.0:
        return None

    single_fill_yes_pnl = ((ask_yes_px + (unw_no[0] / min_sz)) - 1.0) if unw_no is not None else (ask_yes_px - 1.0)
    single_fill_no_pnl = ((ask_no_px + (unw_yes[0] / min_sz)) - 1.0) if unw_yes is not None else (ask_no_px - 1.0)
    worst_single_fill_ps = round(min(single_fill_yes_pnl, single_fill_no_pnl), 6)
    both_fill_ps = round((ask_yes_px + ask_no_px) - 1.0, 6)

    cover_floor_intact = bool(worst_single_fill_ps >= -1e-9 and sp <= 0.03 + 1e-9)
    live_cover_floor_ok = bool(cover_floor_intact and worst_single_fill_ps >= min_floor_req - 1e-9 and both_fill_ps >= min_floor_req - 1e-9)
    mode_lbl = "LP_2A_COVER_FLOOR_COMPLETE_SET" if cover_floor_intact else "LP_2A_UNHEDGED_MIDBOOK_SHADOW"
    opp_cls = OpportunityClass.CLASS_B.value if cover_floor_intact else OpportunityClass.CLASS_C.value

    cap_req = round(min_sz * 1.0, 4)  # `$1.00` complete-set split per share pair
    lp_day = float(daily_pool_usd) * (our_q / max(our_q, q_pool_ub + our_q))
    hold_day = (cap_req * HOLDING_REWARDS_APY / 365.0) if holding_rewards_enabled else 0.0
    tot_day = lp_day + hold_day
    yld_d = tot_day / max(1.0, cap_req)
    vel_hr = (yld_d / 24.0) * 10_000.0

    def _scale_cs(nav: float) -> float:
        # 25% box/complete-set per-market cap on reconciled NAV
        mkt_cap = 0.25 * nav
        if mkt_cap < cap_req:
            return 0.0
        mult = max(1, int(math.floor(mkt_cap / cap_req)))
        q_s = our_q * mult
        return round(
            float(daily_pool_usd) * (q_s / max(q_s, q_pool_ub + q_s)) + hold_day * mult,
            4,
        )

    scaled_live_cs = _scale_cs(LIVE_RECONCILED_NAV_USD)
    comp_score_cs = compute_lp2a_composite_rank_score(
        scaled_daily_lp_plus_hold_usd=scaled_live_cs,
        daily_pool_usd=daily_pool_usd,
        holding_reward_usd_per_day=hold_day,
        volume_24hr=vol24_val,
        worst_case_single_fill_pnl_per_share=worst_single_fill_ps,
    )

    return LPRewardEvaluation(
        market_id=str(market_id),
        condition_id=str(condition_id),
        mode=mode_lbl,
        opportunity_class=opp_cls,
        live_riskless_eligible=live_cover_floor_ok,
        daily_pool_usd=round(float(daily_pool_usd), 4),
        rewards_min_size=min_sz,
        rewards_max_spread_cents=float(rewards_max_spread_cents),
        midpoint=round(mid, 6),
        spread=round(sp, 6),
        competing_pool_q_upper_bound=q_pool_ub,
        our_quote_shares=min_sz,
        capital_required_usd=cap_req,
        our_q_min_score=our_q,
        conservative_lp_reward_usd_per_day=round(lp_day, 6),
        holding_reward_usd_per_day=round(hold_day, 6),
        total_yield_usd_per_day=round(tot_day, 6),
        yield_per_dollar_day=round(yld_d, 6),
        velocity_bps_per_hr=round(vel_hr, 2),
        worst_case_single_fill_pnl_per_share=worst_single_fill_ps,
        both_fill_pnl_per_share=both_fill_ps,
        recommended_bid_px=round(max(0.001, min(ask_yes_px - 0.001, 1.0 - ask_no_px)), 4),
        recommended_ask_px=round(ask_yes_px, 4),
        recommended_ask_no_px=round(ask_no_px, 4),
        fee_rate_bps=fee_bps_val,
        volume_24hr=round(vol24_val, 2),
        composite_rank_score=comp_score_cs,
        scaled_daily_usd_at_49_nav=_scale_cs(49.12),
        scaled_daily_usd_at_150_nav=_scale_cs(150.0),
        scaled_daily_usd_at_264_live_nav=scaled_live_cs,
        scaled_daily_usd_at_500_nav=_scale_cs(500.0),
        policy_note=(
            (
                f"Live cover-floor eligible (`LP_2A_COVER_FLOOR_COMPLETE_SET`, `CLASS_B`): "
                f"1-leg unwind floor={worst_single_fill_ps:+.4f}/sh >= +{min_floor_req:.4f}/sh, "
                f"2-leg fill={both_fill_ps:+.4f}/sh, rank={comp_score_cs:.4f}."
            )
            if live_cover_floor_ok
            else (
                "Shadow-only under `RISKLESS_PAA` (`UNHEDGED_MIDBOOK_CLOB_REWARDS`); "
                f"1-leg unwind floor={worst_single_fill_ps:+.4f}/sh, 2-leg fill={both_fill_ps:+.4f}/sh."
            )
        ),
    )


# ============================================================================
# Engine 3 (`OVERROUND_SPLIT_ARB`): Atomic Flash-Split Overround & NR3 Scanner
# ============================================================================


@dataclass(frozen=True)
class FlashOverroundOpportunity:
    arb_type: str  # "BINARY_FLASH_SPLIT_OVERROUND" | "NEGRISK_CLOSED_FLASH_OVERROUND" | "NEGRISK_CLOSED_UNDERROUND"
    id_key: str
    n_legs: int
    optimal_shares: float
    capital_required_usd: float
    executable_net_profit_usd: float
    net_edge_bps: float
    expected_hold_hours: float
    velocity_bps_per_hr: float
    worst_case_raced_fallback: str
    live_eligible_at_nav: bool
    block_reason: str = ""


def evaluate_binary_flash_split_overround(
    *,
    market_id: str,
    condition_id: str,
    yes_book: V8NormalizedBook,
    no_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    max_budget_usd: float = 65.96,
    min_net_profit_usd: float = 0.02,
    relayer_gas_usd: float = 0.0,
    uma_status: str = "",
) -> Optional[FlashOverroundOpportunity]:
    """
    Finds exact multi-rung L2 profit-maximizing integer share lot `q*` where gasless Relayer
    `CTF.splitPosition($1.00 * q*)` -> immediate dual FOK sweep of `bids(YES)` + `bids(NO)`
    nets `Rev_YES(q*) + Rev_NO(q*) - q* - gas >= min_net_profit_usd` (`<15s` hold).
    """
    ok_s, _ = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    if not ok_s or not yes_book.bids or not no_book.bids:
        return None

    min_sh = int(math.ceil(max(DEFAULT_MIN_ORDER_SHARES, yes_book.min_order_size, no_book.min_order_size)))
    max_sh = int(math.floor(max(0.0, float(max_budget_usd))))
    if max_sh < min_sh:
        return None

    # Fast top-of-book screen before walking L2 breakpoints
    r = fee_spec.rate if fee_spec.fees_enabled else 0.0
    top_y, _, _ = compute_net_sell_proceeds_per_share(yes_book.bids[0][0], fee_rate=r, fee_exponent=fee_spec.exponent)
    top_n, _, _ = compute_net_sell_proceeds_per_share(no_book.bids[0][0], fee_rate=r, fee_exponent=fee_spec.exponent)
    if top_y + top_n <= 1.0001:
        return None

    cand_qs = {min_sh, max_sh}
    cum_y = 0.0
    for _, sz in yes_book.bids[:6]:
        cum_y += sz
        qi = int(math.floor(cum_y))
        if min_sh <= qi <= max_sh:
            cand_qs.add(qi)
    cum_n = 0.0
    for _, sz in no_book.bids[:6]:
        cum_n += sz
        qi = int(math.floor(cum_n))
        if min_sh <= qi <= max_sh:
            cand_qs.add(qi)

    best_q = 0
    best_net = 0.0
    for q in sorted(cand_qs):
        wy = walk_l2_sell_proceeds_for_shares(yes_book, float(q), fee_spec)
        wn = walk_l2_sell_proceeds_for_shares(no_book, float(q), fee_spec)
        if wy is None or wn is None:
            continue
        net_usd = (wy[0] + wn[0]) - float(q) - max(0.0, float(relayer_gas_usd))
        if net_usd > best_net:
            best_net = net_usd
            best_q = q

    if best_q < min_sh or best_net < float(min_net_profit_usd) - 1e-9:
        return None

    hold_h = 15.0 / 3600.0  # 15 seconds atomic split + FOK sweep
    edge_bps = (best_net / float(best_q)) * 10_000.0
    return FlashOverroundOpportunity(
        arb_type="BINARY_FLASH_SPLIT_OVERROUND",
        id_key=f"BIN_OVR_{market_id}_{condition_id[:10]}",
        n_legs=2,
        optimal_shares=float(best_q),
        capital_required_usd=float(best_q),
        executable_net_profit_usd=round(best_net, 6),
        net_edge_bps=round(edge_bps, 2),
        expected_hold_hours=round(hold_h, 6),
        velocity_bps_per_hr=round(edge_bps / hold_h, 2),
        worst_case_raced_fallback="CTF_MERGE_REMAINING_COMPLETE_SET",
        live_eligible_at_nav=True,
    )


def evaluate_closed_negrisk_flash_overround(
    *,
    event_id: str,
    outcomes: Sequence[V8NegRiskOutcomeInput],
    event_neg_risk: bool = True,
    event_neg_risk_augmented: bool = False,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
    max_budget_usd: float = 65.96,
    min_net_profit_usd: float = 0.03,
    negrisk_fee_bips: int = 0,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    certified_multileg_3plus_live_enabled: bool = False,
    safe_atomic_nr3_available: bool = False,
) -> Optional[FlashOverroundOpportunity]:
    """
    Scans verified closed non-augmented `NegRisk` partitions (`negRiskAugmented == False`) for:
      1. `NEGRISK_CLOSED_FLASH_OVERROUND` (`NR3`): `2x splitPosition + convertPositions(0b11)`
         minting all `N` `YES` shares for `$1.00 * q / (1 - c)` -> batch FOK SELL all `N` bids!
      2. `NEGRISK_CLOSED_UNDERROUND` (`NR0`): buying all `N` `YES` asks for `< $1.00 * q`.
    Unconditionally rejects `negRiskAugmented == True`, placeholders, and `Other` outcomes!
    """
    ok_nr, rsn_nr = verify_closed_intact_negrisk_slate(
        outcomes,
        event_neg_risk=event_neg_risk,
        event_neg_risk_augmented=event_neg_risk_augmented,
        expected_market_count=expected_market_count,
        skipped_unresolved_sibling_count=skipped_unresolved_sibling_count,
    )
    if not ok_nr:
        return None

    n = len(outcomes)
    c_fee = max(0.0, min(0.10, float(negrisk_fee_bips or 0) / 10_000.0))
    one_minus_c = 1.0 - c_fee
    unit_net_cost = 1.0 + c_fee  # `2x splitPosition(q)` ($2q) minus `convertPositions` refund `q*(1 - c)` == `q*(1 + c)`
    eff_cap_usd = max(0.0, float(max_budget_usd))
    if reconciled_nav_usd is not None and float(reconciled_nav_usd) > 0.0:
        eff_cap_usd = min(eff_cap_usd, float(reconciled_nav_usd))
    min_sh = int(math.ceil(max(DEFAULT_MIN_ORDER_SHARES, max(o.yes_book.min_order_size for o in outcomes))))
    max_sh_ovr = int(math.floor((eff_cap_usd / unit_net_cost) + 1e-9))
    max_sh_und = int(math.floor(eff_cap_usd + 1e-9))
    if max(max_sh_ovr, max_sh_und) < min_sh:
        return None

    ovr_opp: Optional[FlashOverroundOpportunity] = None
    # Check Overround (`sum(net_bid_yes) * (1 - c) > 1.0 + c`)
    # Note: 2x splitPosition + convertPositions incurs `$1.00 * q * (1 + c)` net outlay after convert refund
    # (upfront peak before multicall refund is `$2.00 * q`), leaving `c * q` positive-only residual YES on the 2 split markets.
    if max_sh_ovr >= min_sh and all(bool(o.yes_book.bids) for o in outcomes):
        cand_qs = {min_sh, max_sh_ovr}
        for o in outcomes:
            cum = 0.0
            for _, sz in o.yes_book.bids[:8]:
                cum += sz
                qi = int(math.floor(cum / max(0.5, one_minus_c)))
                for q_probe in (qi - 1, qi):
                    if min_sh <= q_probe <= max_sh_ovr:
                        cand_qs.add(q_probe)
        best_q, best_net, best_cost = 0, 0.0, 0.0
        for q in sorted(cand_qs):
            net_cost_u = float(q) * unit_net_cost
            if net_cost_u > eff_cap_usd + 1e-9:
                continue
            y_sh = float(q) * one_minus_c
            if y_sh < DEFAULT_MIN_ORDER_SHARES - 1e-9:
                continue
            revs = [walk_l2_sell_proceeds_for_shares(o.yes_book, y_sh, o.fee_spec) for o in outcomes]
            if any(w is None for w in revs):
                continue
            tot_rev = sum(w[0] for w in revs if w is not None)
            net_u = tot_rev - net_cost_u
            if net_u > best_net:
                best_net, best_q, best_cost = net_u, q, net_cost_u

        if best_q >= min_sh and best_net >= float(min_net_profit_usd) - 1e-9:
            d007_ok = bool(
                safe_atomic_nr3_available
                or (float(reconciled_nav_usd) >= DEFAULT_D007_MULTILEG_NAV_FLOOR_USD and certified_multileg_3plus_live_enabled)
            )
            hold_h = 20.0 / 3600.0
            ebps = (best_net / max(1e-9, best_cost)) * 10_000.0
            ovr_opp = FlashOverroundOpportunity(
                arb_type="NEGRISK_CLOSED_FLASH_OVERROUND",
                id_key=f"NR3_OVR_{event_id}",
                n_legs=n,
                optimal_shares=float(best_q),
                capital_required_usd=round(best_cost, 6),
                executable_net_profit_usd=round(best_net, 6),
                net_edge_bps=round(ebps, 2),
                expected_hold_hours=round(hold_h, 6),
                velocity_bps_per_hr=round(ebps / hold_h, 2),
                worst_case_raced_fallback="HOLDS_EXHAUSTIVE_ALL_YES_COMPLETE_SET_REDEEMABLE_AT_1USD",
                live_eligible_at_nav=d007_ok,
                block_reason="" if d007_ok else "D007_NR3_REQUIRES_ATOMIC_SAFE_OR_500_NAV_CERT",
            )

    und_opp: Optional[FlashOverroundOpportunity] = None
    # Check Underround (`sum(net_ask_yes) < 1.0`) — ONLY if labels do NOT look like open-ended partial buckets
    if max_sh_und >= min_sh and all(bool(o.yes_book.asks) for o in outcomes):
        cand_qs_u = {min_sh, max_sh_und}
        for q_step in range(min_sh, min(max_sh_und, min_sh + 4) + 1):
            cand_qs_u.add(q_step)
        for o in outcomes:
            cum_gross = 0.0
            cum_net = 0.0
            r_o = o.fee_spec.rate if o.fee_spec.fees_enabled else 0.0
            e_o = o.fee_spec.exponent
            for px_a, sz_a in o.yes_book.asks[:8]:
                cum_gross += sz_a
                h_a = compute_v2_buy_share_haircut_frac(px_a, fee_rate=r_o, fee_exponent=e_o, is_maker=False)
                cum_net += sz_a * max(0.50, 1.0 - h_a)
                for raw_q in (cum_net, cum_gross):
                    qi = int(math.floor(raw_q + 1e-9))
                    for q_probe in (qi - 1, qi):
                        if min_sh <= q_probe <= max_sh_und:
                            cand_qs_u.add(q_probe)
        best_qu, best_netu, best_costu = 0, 0.0, 0.0
        for q in sorted(cand_qs_u):
            walks = [walk_l2_buy_cost_for_net_shares(o.yes_book, float(q), o.fee_spec) for o in outcomes]
            if any(w is None for w in walks):
                continue
            tot_c = sum(w[0] for w in walks if w is not None)
            if tot_c > eff_cap_usd + 1e-9:
                continue
            net_u = float(q) - tot_c
            if net_u > best_netu:
                best_netu, best_qu, best_costu = net_u, q, tot_c

        if best_qu >= min_sh and best_netu >= float(min_net_profit_usd) - 1e-9:
            d007_ok = bool(
                float(reconciled_nav_usd) >= DEFAULT_D007_MULTILEG_NAV_FLOOR_USD
                and certified_multileg_3plus_live_enabled
            )
            hold_h = 0.50  # Convert/merge back to $1.00 or hold
            ebps = (best_netu / max(1.0, best_costu)) * 10_000.0
            und_opp = FlashOverroundOpportunity(
                arb_type="NEGRISK_CLOSED_UNDERROUND",
                id_key=f"NR0_UND_{event_id}",
                n_legs=n,
                optimal_shares=float(best_qu),
                capital_required_usd=round(best_costu, 6),
                executable_net_profit_usd=round(best_netu, 6),
                net_edge_bps=round(ebps, 2),
                expected_hold_hours=hold_h,
                velocity_bps_per_hr=round(ebps / hold_h, 2),
                worst_case_raced_fallback="SEQUENTIAL_MULTILEG_LEGGING_EXPOSED",
                live_eligible_at_nav=d007_ok,
                block_reason="" if d007_ok else "D007_MULTILEG_3PLUS_QUARANTINED_BELOW_500_NAV",
            )

    if ovr_opp is not None and und_opp is not None:
        return ovr_opp if ovr_opp.executable_net_profit_usd >= und_opp.executable_net_profit_usd else und_opp
    return ovr_opp or und_opp


# ============================================================================
# Engine 4 (`V8_STRUCTURAL_SCAN`): Exact-Rule Cross-Market 2-Leg Dominance Boxes
# ============================================================================


_NEGATED_PREDICATE_RE = re.compile(
    r"\b(?:not|no|never|without|avoid|avoids|prevent|prevents|fail\s+to|fails\s+to)\b",
    re.IGNORECASE,
)
_TOUCH_OR_PATH_BARRIER_RE = re.compile(
    r"\b(?:reach|reaches|hit|hits|touch|touches|spike\s+to|surge\s+to|climb\s+to|rally\s+to|all[\s\-]time\s+high|ath)\b",
    re.IGNORECASE,
)
_INVERTED_UNDER_TOTAL_RE = re.compile(
    r"\b(?:under|fewer|less|at\s+most|no\s+more\s+than|below|maximum)\b",
    re.IGNORECASE,
)
_SURVIVAL_PERSISTENCE_RE = re.compile(
    r"\b(?:continues?\s+through|hold(?:s)?\s+through|remain(?:s)?\s+(?:in|above|below|at|under|ceasefire)|"
    r"stay(?:s)?\s+(?:in|above|below|at)|last(?:s)?\s+through|survive(?:s)?\s+through|still\s+in\s+office)\b",
    re.IGNORECASE,
)
_FIRST_PASSAGE_DEADLINE_RE = re.compile(
    r"^(?P<stem>.+?)\s+\b(?:by|before|prior\s+to|on\s+or\s+before|in)\s+(?P<deadline>[A-Za-z0-9,\s\-]+?)\??$",
    re.IGNORECASE,
)
_SURVIVAL_STEM_RE = re.compile(
    r"^(?P<stem>.+?\b(?:continues?|holds?|remains?|stays?|lasts?)\s+through)\s+(?P<deadline>[A-Za-z0-9,\s\-]+?)\??$",
    re.IGNORECASE,
)
_ABOVE_STRIKE_RE = re.compile(
    r"^(?P<stem>.+?)\b(?P<verb>above|over|exceeds?|at\s+least|higher\s+than|greater\s+than)\s+\$?(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<unit>[kmbtr%]?)\b(?P<tail>.*)$",
    re.IGNORECASE,
)
_DIP_STRIKE_RE = re.compile(
    r"^(?P<stem>.+?)\b(?P<verb>dip\s+to|below|under|drop\s+to|fall\s+below)\s+\$?(?P<num>\d+(?:,\d{3})*(?:\.\d+)?)\s*(?P<unit>[kmbtr%]?)\b(?P<tail>.*)$",
    re.IGNORECASE,
)
_TOTAL_OU_RE = re.compile(
    r"\b(?:o/u|over/under|total(?:\s+points|\s+goals|\s+runs|\s+games)?)\s*[:\-]?\s*(?P<line>\d+\.5)\b",
    re.IGNORECASE,
)
_REGWIN_TEAM_RE = re.compile(
    r"^will\s+(?P<team>[A-Za-z0-9\.\-'\s]+?)\s+win\s+in\s+(?:regulation|90\s+minutes)\??$",
    re.IGNORECASE,
)
_INCL_OT_TEAM_RE = re.compile(
    r"^will\s+(?P<team>[A-Za-z0-9\.\-'\s]+?)\s+win\s+(?:including\s+(?:overtime(?:\s+and\s+shootout)?|ot|extra\s+time(?:\s+and\s+penalties)?)|the\s+single[\s\-]game\s+final)\??$",
    re.IGNORECASE,
)
_TWO_LEG_AGGREGATE_TIE_RE = re.compile(
    r"\b(?:1st\s+leg|2nd\s+leg|leg\s+1|leg\s+2|aggregate|game\s*[1-7]|series|best\s+of|"
    r"semifinals?|semi\-finals?|quarterfinals?|quarter\-finals?|round\s+of)\b",
    re.IGNORECASE,
)


def _normalize_stem(txt: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", (txt or "").lower())).strip()


def _parse_scaled_number(num_s: str, unit_s: str) -> float:
    base = float(str(num_s).replace(",", ""))
    mult = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12, "%": 1.0}.get((unit_s or "").lower(), 1.0)
    return base * mult


def _outcomes_are_yes_no(outcomes: Sequence[str]) -> bool:
    if len(outcomes) != 2:
        return False
    return str(outcomes[0] or "").strip().lower() == "yes" and str(outcomes[1] or "").strip().lower() == "no"


def _outcomes_are_standard_ou_or_yes_no(outcomes: Sequence[str]) -> bool:
    if len(outcomes) != 2:
        return False
    pair = (str(outcomes[0] or "").strip().lower(), str(outcomes[1] or "").strip().lower())
    return pair in {("yes", "no"), ("over", "under")}


def _upgrade_same_event_box_fitted(
    *,
    shares: float,
    reconciled_nav_usd: float,
    leg_a_target_book: V8NormalizedBook,
    leg_b_target_book: V8NormalizedBook,
    **kwargs: Any,
) -> RoutedTwoLegBoxPlan:
    """Routes a same-event structural box, auto-downsizing integer shares inside the 15% event cap."""
    plan = upgrade_two_leg_box_with_synth_routing(
        shares=shares,
        reconciled_nav_usd=reconciled_nav_usd,
        leg_a_target_book=leg_a_target_book,
        leg_b_target_book=leg_b_target_book,
        same_correlated_event=True,
        **kwargs,
    )
    if (
        "EXCEEDS_15PCT_RECONCILED_NAV_EVENT_CAP" in plan.block_reason
        and float(plan.routed_box_unit_cost or 0.0) > 0.0
        and float(reconciled_nav_usd or 0.0) > 0.0
    ):
        cap_15 = compute_v8_reconciled_concentration_cap_usd(reconciled_nav_usd, is_two_leg_opposing_box=False)
        min_sh = max(
            DEFAULT_MIN_ORDER_SHARES,
            float(leg_a_target_book.min_order_size),
            float(leg_b_target_book.min_order_size),
        )
        fit_sh = float(math.floor((cap_15 / float(plan.routed_box_unit_cost)) + 1e-9))
        if min_sh <= fit_sh < float(shares):
            return upgrade_two_leg_box_with_synth_routing(
                shares=fit_sh,
                reconciled_nav_usd=reconciled_nav_usd,
                leg_a_target_book=leg_a_target_book,
                leg_b_target_book=leg_b_target_book,
                same_correlated_event=True,
                **kwargs,
            )
    return plan


def classify_temporal_monotonicity_mode(question: str) -> Tuple[str, str]:
    """
    Distinguishes:
      - `"SURVIVAL_PERSISTENCE"` (`S(T_late) => S(T_early)` -> safe box is `YES(T_early) + NO(T_late)`!)
      - `"FIRST_PASSAGE_CUMULATIVE"` (`E(T_early) => E(T_late)` -> safe box is `NO(T_early) + YES(T_late)`!)
      - `("NONE", "")` when ambiguous, negated (`no|not|never|without|avoid|prevent|fail to`), or window-specific!
    """
    q = (question or "").strip()
    if _NEGATED_PREDICATE_RE.search(q):
        return "NONE", ""
    if _SURVIVAL_PERSISTENCE_RE.search(q):
        m_s = _SURVIVAL_STEM_RE.match(q)
        if m_s:
            return "SURVIVAL_PERSISTENCE", _normalize_stem(m_s.group("stem"))
        return "NONE", ""

    # Block disjoint calendar periods (`in January` vs `in February`, `in Q1` vs `in Q2`)
    if re.search(r"\bin\s+(?:q[1-4]|january|february|march|april|may|june|july|august|september|october|november|december)\b", q, re.IGNORECASE):
        if not re.search(r"\b(?:by|before|prior\s+to)\b", q, re.IGNORECASE):
            return "NONE", ""

    m_fp = _FIRST_PASSAGE_DEADLINE_RE.match(q)
    if m_fp and re.search(r"\b(?:by|before|prior\s+to|on\s+or\s+before)\b", q, re.IGNORECASE):
        return "FIRST_PASSAGE_CUMULATIVE", _normalize_stem(m_fp.group("stem"))
    return "NONE", ""


@dataclass(frozen=True)
class V8MarketDescriptor:
    event_id: str
    market_id: str
    condition_id: str
    question: str
    yes_book: V8NormalizedBook
    no_book: V8NormalizedBook
    fee_spec: FeeScheduleSpec
    end_ts: Optional[float] = None
    uma_status: str = ""
    oracle_signature: str = "polymarket_uma"
    asset_symbol: str = ""
    horizon: str = ""
    outcomes: Tuple[str, str] = ("Yes", "No")
    neg_risk: Optional[bool] = None
    cancel_rule: str = ""
    created_ts: Optional[float] = None
    event_title: str = ""
    description: str = ""


@dataclass(frozen=True)
class V8StructuralBoxCandidate:
    structure_type: str
    event_id: str
    leg_a_market_id: str
    leg_a_side: str
    leg_b_market_id: str
    leg_b_side: str
    implication_proof: str
    route_plan: UpgradedBoxRoutePlan


def scan_event_v8_structural_boxes(
    markets: Sequence[V8MarketDescriptor],
    *,
    shares: float = 10.0,
    min_net_edge_per_share: float = -0.025,  # Retain near-arbs >= -250 bps for empirical ranking; mark `live_eligible` >= +40 bps
    live_min_net_edge_per_share: float = 0.004,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    now_ts: float = 0.0,
) -> List[V8StructuralBoxCandidate]:
    """
    Scans multi-market events for exact 2-leg (`D-007` sub-`$500` NAV compliant) dominance boxes
    upgraded via Engine 1 (`SYNTH_SPLIT_ROUTER`):
      1. `TEMPORAL_FIRST_PASSAGE_BOX` (`NO(early) + YES(late)`) & `TEMPORAL_SURVIVAL_BOX` (`YES(early) + NO(late)`),
      2. `SCALAR_ABOVE_CORRIDOR_BOX` (`YES(>=K_low) + NO(>=K_high)`) & `SCALAR_DIP_CORRIDOR_BOX` (`NO(<=K_low) + YES(<=K_high)`),
      3. `SPORTS_HALF_HOOK_TOTAL_CORRIDOR` (`YES(Over L_low.5) + NO(Over L_high.5)` where `NO(Over)` == `Under`!).
    """
    out: List[V8StructuralBoxCandidate] = []
    n = len(markets)
    if n < 2:
        return out

    for i in range(n):
        for j in range(i + 1, n):
            ma, mb = markets[i], markets[j]
            if ma.market_id == mb.market_id:
                continue
            if not ma.event_id or ma.event_id != mb.event_id:
                continue
            ok_s, _ = check_v8_market_safety_guard(
                market_ids=(ma.market_id, mb.market_id),
                uma_statuses=(ma.uma_status, mb.uma_status),
            )
            if not ok_s:
                continue
            if ma.oracle_signature != mb.oracle_signature:
                continue
            if ma.neg_risk is not None and mb.neg_risk is not None and bool(ma.neg_risk) != bool(mb.neg_risk):
                continue
            if (
                ma.cancel_rule
                and mb.cancel_rule
                and ma.cancel_rule.strip().lower() != mb.cancel_rule.strip().lower()
            ):
                continue
            if ma.asset_symbol and mb.asset_symbol:
                ok_o, _ = verify_same_oracle_compatibility(
                    asset_a=ma.asset_symbol,
                    asset_b=mb.asset_symbol,
                    oracle_a=ma.oracle_signature,
                    oracle_b=mb.oracle_signature,
                    horizon_a=ma.horizon,
                    horizon_b=mb.horizon,
                )
                if not ok_o:
                    continue

            std_yn = _outcomes_are_yes_no(ma.outcomes) and _outcomes_are_yes_no(mb.outcomes)
            std_ou_or_yn = _outcomes_are_standard_ou_or_yes_no(ma.outcomes) and _outcomes_are_standard_ou_or_yes_no(mb.outcomes)

            # 4A. Temporal Monotonicity Check (`FIRST_PASSAGE` vs `SURVIVAL_PERSISTENCE`)
            creation_window_aligned = not (
                ma.created_ts is not None
                and mb.created_ts is not None
                and float(ma.created_ts) > 0.0
                and float(mb.created_ts) > 0.0
                and abs(float(ma.created_ts) - float(mb.created_ts)) > 3600.0
            )
            if creation_window_aligned and std_yn and ma.end_ts and mb.end_ts and abs(ma.end_ts - mb.end_ts) >= 86400.0:
                mode_a, stem_a = classify_temporal_monotonicity_mode(ma.question)
                mode_b, stem_b = classify_temporal_monotonicity_mode(mb.question)
                if mode_a != "NONE" and mode_a == mode_b and stem_a and stem_a == stem_b:
                    early, late = (ma, mb) if ma.end_ts < mb.end_ts else (mb, ma)
                    lock_h = max(0.25, ((late.end_ts or now_ts) - now_ts) / 3600.0) if now_ts > 0 and late.end_ts else 24.0
                    if mode_a == "FIRST_PASSAGE_CUMULATIVE":
                        # E(T_early) => E(T_late): NO(early) + YES(late) >= $1.00 ($2.00 if occurs in (T_early, T_late])
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_TEMP_FP_{early.market_id}_{late.market_id}",
                            leg_a_market_id=early.market_id,
                            leg_a_side="NO",
                            leg_a_target_book=early.no_book,
                            leg_a_opp_book=early.yes_book,
                            leg_a_fee=early.fee_spec,
                            leg_b_market_id=late.market_id,
                            leg_b_side="YES",
                            leg_b_target_book=late.yes_book,
                            leg_b_opp_book=late.no_book,
                            leg_b_fee=late.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="TEMPORAL_FIRST_PASSAGE_BOX",
                                    event_id=early.event_id,
                                    leg_a_market_id=early.market_id,
                                    leg_a_side="NO",
                                    leg_b_market_id=late.market_id,
                                    leg_b_side="YES",
                                    implication_proof="Event(T_early) => Event(T_late) => NO(T_early) + YES(T_late) in {1, 2}",
                                    route_plan=plan,
                                )
                            )
                    elif mode_a == "SURVIVAL_PERSISTENCE":
                        # S(T_late) => S(T_early): YES(early) + NO(late) >= $1.00 ($2.00 if breaks in (T_early, T_late])
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_TEMP_SURV_{early.market_id}_{late.market_id}",
                            leg_a_market_id=early.market_id,
                            leg_a_side="YES",
                            leg_a_target_book=early.yes_book,
                            leg_a_opp_book=early.no_book,
                            leg_a_fee=early.fee_spec,
                            leg_b_market_id=late.market_id,
                            leg_b_side="NO",
                            leg_b_target_book=late.no_book,
                            leg_b_opp_book=late.yes_book,
                            leg_b_fee=late.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="TEMPORAL_SURVIVAL_BOX",
                                    event_id=early.event_id,
                                    leg_a_market_id=early.market_id,
                                    leg_a_side="YES",
                                    leg_b_market_id=late.market_id,
                                    leg_b_side="NO",
                                    implication_proof="Survive(T_late) => Survive(T_early) => YES(T_early) + NO(T_late) in {1, 2}",
                                    route_plan=plan,
                                )
                            )

            # 4B. Co-Expiring Scalar Strike Corridor (`YES(>=K_low) + NO(>=K_high)` or `NO(dip<=K_low) + YES(dip<=K_high)`)
            if ma.end_ts and mb.end_ts and abs(ma.end_ts - mb.end_ts) <= 60.0:
                lock_h_s = max(0.15, ((ma.end_ts or now_ts) - now_ts) / 3600.0) if now_ts > 0 and ma.end_ts else 6.0
                no_neg_or_touch = (
                    std_yn
                    and not _NEGATED_PREDICATE_RE.search(ma.question)
                    and not _NEGATED_PREDICATE_RE.search(mb.question)
                    and not _TOUCH_OR_PATH_BARRIER_RE.search(ma.question)
                    and not _TOUCH_OR_PATH_BARRIER_RE.search(mb.question)
                )
                ab_a = _ABOVE_STRIKE_RE.match(ma.question) if no_neg_or_touch else None
                ab_b = _ABOVE_STRIKE_RE.match(mb.question) if no_neg_or_touch else None
                if ab_a and ab_b:
                    st_a = "|".join(
                        (_normalize_stem(ab_a.group("stem")), _normalize_stem(ab_a.group("verb")), _normalize_stem(ab_a.group("tail")))
                    )
                    st_b = "|".join(
                        (_normalize_stem(ab_b.group("stem")), _normalize_stem(ab_b.group("verb")), _normalize_stem(ab_b.group("tail")))
                    )
                    ka = _parse_scaled_number(ab_a.group("num"), ab_a.group("unit"))
                    kb = _parse_scaled_number(ab_b.group("num"), ab_b.group("unit"))
                    if st_a == st_b and abs(ka - kb) > 1e-9:
                        m_lo, m_hi = (ma, mb) if ka < kb else (mb, ma)
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_STRIKE_UP_{m_lo.market_id}_{m_hi.market_id}",
                            leg_a_market_id=m_lo.market_id,
                            leg_a_side="YES",
                            leg_a_target_book=m_lo.yes_book,
                            leg_a_opp_book=m_lo.no_book,
                            leg_a_fee=m_lo.fee_spec,
                            leg_b_market_id=m_hi.market_id,
                            leg_b_side="NO",
                            leg_b_target_book=m_hi.no_book,
                            leg_b_opp_book=m_hi.yes_book,
                            leg_b_fee=m_hi.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h_s,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SCALAR_ABOVE_CORRIDOR_BOX",
                                    event_id=m_lo.event_id,
                                    leg_a_market_id=m_lo.market_id,
                                    leg_a_side="YES",
                                    leg_b_market_id=m_hi.market_id,
                                    leg_b_side="NO",
                                    implication_proof="(X >= K_high) => (X >= K_low) => YES(K_low) + NO(K_high) in {1, 2}",
                                    route_plan=plan,
                                )
                            )

                dp_a = _DIP_STRIKE_RE.match(ma.question) if no_neg_or_touch else None
                dp_b = _DIP_STRIKE_RE.match(mb.question) if no_neg_or_touch else None
                if dp_a and dp_b:
                    st_a = "|".join(
                        (_normalize_stem(dp_a.group("stem")), _normalize_stem(dp_a.group("verb")), _normalize_stem(dp_a.group("tail")))
                    )
                    st_b = "|".join(
                        (_normalize_stem(dp_b.group("stem")), _normalize_stem(dp_b.group("verb")), _normalize_stem(dp_b.group("tail")))
                    )
                    ka = _parse_scaled_number(dp_a.group("num"), dp_a.group("unit"))
                    kb = _parse_scaled_number(dp_b.group("num"), dp_b.group("unit"))
                    if st_a == st_b and abs(ka - kb) > 1e-9:
                        m_lo, m_hi = (ma, mb) if ka < kb else (mb, ma)
                        # Dip <= K_low => Dip <= K_high -> NO(dip<=K_low) + YES(dip<=K_high) >= $1.00
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_STRIKE_DIP_{m_lo.market_id}_{m_hi.market_id}",
                            leg_a_market_id=m_lo.market_id,
                            leg_a_side="NO",
                            leg_a_target_book=m_lo.no_book,
                            leg_a_opp_book=m_lo.yes_book,
                            leg_a_fee=m_lo.fee_spec,
                            leg_b_market_id=m_hi.market_id,
                            leg_b_side="YES",
                            leg_b_target_book=m_hi.yes_book,
                            leg_b_opp_book=m_hi.no_book,
                            leg_b_fee=m_hi.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=lock_h_s,
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SCALAR_DIP_CORRIDOR_BOX",
                                    event_id=m_lo.event_id,
                                    leg_a_market_id=m_lo.market_id,
                                    leg_a_side="NO",
                                    leg_b_market_id=m_hi.market_id,
                                    leg_b_side="YES",
                                    implication_proof="(Min <= K_low) => (Min <= K_high) => NO(K_low) + YES(K_high) in {1, 2}",
                                    route_plan=plan,
                                )
                            )

                # 4C. Sports Half-Hook Total Corridor (`Over L_low.5` == `YES` + `Under L_high.5` == `NO`, identical period)
                qa_wo_ou = re.sub(r"\b(?:o/u|over/under)\b", " ", ma.question, flags=re.IGNORECASE)
                qb_wo_ou = re.sub(r"\b(?:o/u|over/under)\b", " ", mb.question, flags=re.IGNORECASE)
                ou_safe = (
                    std_ou_or_yn
                    and not _NEGATED_PREDICATE_RE.search(qa_wo_ou)
                    and not _NEGATED_PREDICATE_RE.search(qb_wo_ou)
                    and not _INVERTED_UNDER_TOTAL_RE.search(qa_wo_ou)
                    and not _INVERTED_UNDER_TOTAL_RE.search(qb_wo_ou)
                )
                ou_a = _TOTAL_OU_RE.search(ma.question) if ou_safe else None
                ou_b = _TOTAL_OU_RE.search(mb.question) if ou_safe else None
                if ou_a and ou_b:
                    # Strip the half-hook number and verify identical matchup + game period (`1H`/`Q1`/Full-Game)
                    norm_qa = _normalize_stem(_TOTAL_OU_RE.sub("LINE", ma.question))
                    norm_qb = _normalize_stem(_TOTAL_OU_RE.sub("LINE", mb.question))
                    la, lb = float(ou_a.group("line")), float(ou_b.group("line"))
                    if norm_qa == norm_qb and abs(la - lb) >= 1.0:
                        m_lo, m_hi = (ma, mb) if la < lb else (mb, ma)
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_TOTAL_OU_{m_lo.market_id}_{m_hi.market_id}",
                            leg_a_market_id=m_lo.market_id,
                            leg_a_side="YES",  # Over L_low.5
                            leg_a_target_book=m_lo.yes_book,
                            leg_a_opp_book=m_lo.no_book,
                            leg_a_fee=m_lo.fee_spec,
                            leg_b_market_id=m_hi.market_id,
                            leg_b_side="NO",   # Under L_high.5
                            leg_b_target_book=m_hi.no_book,
                            leg_b_opp_book=m_hi.yes_book,
                            leg_b_fee=m_hi.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=min(4.0, lock_h_s),
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SPORTS_HALF_HOOK_TOTAL_CORRIDOR",
                                    event_id=m_lo.event_id,
                                    leg_a_market_id=m_lo.market_id,
                                    leg_a_side="YES",
                                    leg_b_market_id=m_hi.market_id,
                                    leg_b_side="NO",
                                    implication_proof="Over(L_low.5) + Under(L_high.5) >= $1.00 ($2.00 on integer middle)",
                                    route_plan=plan,
                                )
                            )

                # 4D. Single-Game Sports Regulation-Win vs Win-Incl-OT Corridor (`NO(RegWin) + YES(InclOT)`)
                # Blocks 2-legged aggregate ties, multi-game series (`Game 1-7`), and tournament stage traps!
                ma_ctx_4d = f"{ma.question} {ma.event_title} {ma.description}".strip()
                mb_ctx_4d = f"{mb.question} {mb.event_title} {mb.description}".strip()
                ma_hdr_4d = f"{ma.question} {ma.event_title}".strip()
                mb_hdr_4d = f"{mb.question} {mb.event_title}".strip()
                if (
                    std_yn
                    and not _TWO_LEG_AGGREGATE_TIE_RE.search(ma_ctx_4d)
                    and not _TWO_LEG_AGGREGATE_TIE_RE.search(mb_ctx_4d)
                    and not _NEGATED_PREDICATE_RE.search(ma_hdr_4d)
                    and not _NEGATED_PREDICATE_RE.search(mb_hdr_4d)
                ):
                    rw_a, ot_b = _REGWIN_TEAM_RE.match(ma.question.strip()), _INCL_OT_TEAM_RE.match(mb.question.strip())
                    rw_b, ot_a = _REGWIN_TEAM_RE.match(mb.question.strip()), _INCL_OT_TEAM_RE.match(ma.question.strip())
                    reg_m, ot_m, tm_rw, tm_ot = (None, None, "", "")
                    if rw_a and ot_b:
                        reg_m, ot_m = ma, mb
                        tm_rw, tm_ot = _normalize_stem(rw_a.group("team")), _normalize_stem(ot_b.group("team"))
                    elif rw_b and ot_a:
                        reg_m, ot_m = mb, ma
                        tm_rw, tm_ot = _normalize_stem(rw_b.group("team")), _normalize_stem(ot_a.group("team"))
                    if reg_m is not None and ot_m is not None and tm_rw and tm_rw == tm_ot:
                        plan = _upgrade_same_event_box_fitted(
                            box_id=f"V8_REG_OT_{reg_m.market_id}_{ot_m.market_id}",
                            leg_a_market_id=reg_m.market_id,
                            leg_a_side="NO",   # Not win in regulation
                            leg_a_target_book=reg_m.no_book,
                            leg_a_opp_book=reg_m.yes_book,
                            leg_a_fee=reg_m.fee_spec,
                            leg_b_market_id=ot_m.market_id,
                            leg_b_side="YES",  # Win incl. OT / lift trophy
                            leg_b_target_book=ot_m.yes_book,
                            leg_b_opp_book=ot_m.no_book,
                            leg_b_fee=ot_m.fee_spec,
                            shares=shares,
                            min_net_edge_per_share=live_min_net_edge_per_share,
                            lockup_hours=min(4.0, lock_h_s),
                            reconciled_nav_usd=reconciled_nav_usd,
                        )
                        if plan.routed_net_floor_per_share >= min_net_edge_per_share:
                            out.append(
                                V8StructuralBoxCandidate(
                                    structure_type="SPORTS_REGWIN_VS_INCL_OT_CORRIDOR",
                                    event_id=reg_m.event_id,
                                    leg_a_market_id=reg_m.market_id,
                                    leg_a_side="NO",
                                    leg_b_market_id=ot_m.market_id,
                                    leg_b_side="YES",
                                    implication_proof="RegWin(Team) => WinInclOT(Team) => NO(RegWin) + YES(InclOT) in {1, 2} ($2 on OT win)",
                                    route_plan=plan,
                                )
                            )

    out.sort(key=lambda c: c.route_plan.routed_net_floor_per_share, reverse=True)
    return out


# ============================================================================
# Engine 5 (`QUEUE_JUMP_HTM_OPTIMIZER`): Queue-Jump Tick & `0.999` HTM Recycler
# ============================================================================


@dataclass(frozen=True)
class PostClinchVelocityPlan:
    market_id: str
    winner_side: str
    eligible: bool
    veto_reason: str
    tick_regime: str  # "FINE_001_TICK" | "COARSE_01_PRE_FLIP_WINDOW"
    recommended_entry_action: str  # "POST_ONLY_QUEUE_JUMP" | "POST_ONLY_JOIN_L1" | "TAKER_SWEEP_PRE_TICK_FLIP" | "SKIP_CONGESTED_0999_WALL"
    optimal_entry_px: float
    estimated_entry_fill_prob: float
    recommended_exit_action: str  # "INSTANT_TAKER_INTO_0999_WALL" | "MAKER_HTM_0999_RECYCLE" | "HOLD_TO_UMA_SETTLEMENT"
    target_exit_net_px: float
    locked_net_edge_bps: float
    expected_cycle_hours: float
    expected_velocity_bps_per_hr: float
    clears_vm_hurdle: bool
    maker_rebate_telemetry_bps: float = 0.0


def optimize_post_clinch_queue_jump_and_recycle(
    *,
    market_id: str,
    winner_side: str,
    winner_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    now_ts: float,
    event_end_ts: Optional[float],
    uma_status: str = "",
    uma_remaining_hours: float = 2.0,
    deterministic_clinch_verified: bool = False,
    order_shares: float = 15.0,
    min_locked_edge_bps: float = 25.0,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    max_early_proposal_lead_sec: float = 1800.0,
    force_coarse_01_tick: bool = False,
) -> PostClinchVelocityPlan:
    """
    Solves the empirical `BOND1` `3.4%` passive fill bottleneck and `2.2h` UMA lockup drag:
      1. **Early-Proposal Dispute Shield:** Blocks `uma_status == "proposed"` when `event_end_ts`
         is still in the future (`> now_ts + max_early_proposal_lead_sec`) without `deterministic_clinch_verified`
         (preventing multi-day dispute traps on premature political/macro UMA proposals).
      2. **Congested `$0.999` Wall Filter:** When `best_bid >= 0.999` with `>= $250` L1 queue, passive
         sub-`$0.999` bids have `< 1%` fill rate (`SKIP_CONGESTED_0999_WALL`).
      3. **`$0.01 -> $0.001` Tick-Flip & Queue-Jump Optimizer:** Evaluates stepping `+1` valid tick ahead of
         congested bids (honoring `force_coarse_01_tick` / `0.01` pre-flip books across all `bb`) and gates
         `INSTANT_TAKER_INTO_0999_WALL` strictly on a verified `>= 0.9985` resting bid wall (otherwise modeling
         honest `HOLD_TO_UMA_SETTLEMENT` over `uma_remaining_hours`).
    """
    init_tick_reg = "COARSE_01_PRE_FLIP_WINDOW" if (force_coarse_01_tick or winner_book.tick_size >= 0.009) else "FINE_001_TICK"
    ok_s, rsn_s = check_v8_market_safety_guard(market_ids=(market_id,), uma_statuses=(uma_status,))
    vm_hurdle = compute_vm_hurdle_bps_per_hr(reconciled_nav_usd)
    if not ok_s:
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False, veto_reason=rsn_s,
            tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
            clears_vm_hurdle=False,
        )

    uma_l = str(uma_status or "").strip().lower()
    if uma_l == "proposed" and not deterministic_clinch_verified:
        if event_end_ts is not None and float(event_end_ts) > float(now_ts) + float(max_early_proposal_lead_sec):
            return PostClinchVelocityPlan(
                market_id=market_id, winner_side=winner_side, eligible=False,
                veto_reason="EARLY_UMA_PROPOSAL_DISPUTE_HAZARD",
                tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
                optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
                recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
                locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
                clears_vm_hurdle=False,
            )

    if not deterministic_clinch_verified and uma_l != "proposed":
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False,
            veto_reason="UNCLINCHED_MARKET_NOT_ELIGIBLE",
            tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
            clears_vm_hurdle=False,
        )

    bb = winner_book.best_bid
    ba = winner_book.best_ask
    bb_sz = winner_book.best_bid_size
    if bb is None or bb < 0.90:
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False,
            veto_reason="LOW_OR_EMPTY_WINNER_BID_ANOMALY",
            tick_regime=init_tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=0.0, estimated_entry_fill_prob=0.0,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=0.0, expected_cycle_hours=2.0, expected_velocity_bps_per_hr=0.0,
            clears_vm_hurdle=False,
        )

    # Enforce coarse `0.01` tick regime whenever `force_coarse_01_tick=True`, `winner_book.tick_size >= 0.01`, or `bb < 0.96`
    is_coarse_pre_flip = bool(force_coarse_01_tick or winner_book.tick_size >= 0.009 or bb < 0.96 - 1e-9)
    t_sz = 0.01 if is_coarse_pre_flip else 0.001
    tick_reg = "COARSE_01_PRE_FLIP_WINDOW" if is_coarse_pre_flip else "FINE_001_TICK"

    r_fee = fee_spec.rate if fee_spec.fees_enabled else 0.0
    net_0999_taker, _, _ = compute_net_sell_proceeds_per_share(0.999, fee_rate=r_fee, fee_exponent=fee_spec.exponent, is_maker=False)
    rem_uma_h = max(0.15, float(uma_remaining_hours))
    q_sh = max(DEFAULT_MIN_ORDER_SHARES, float(order_shares))
    has_actual_0999_bid_wall = bool(bb >= 0.9985 and bb_sz >= q_sh)

    # Hard skip when `$0.999` bid wall is already saturated
    if bb >= 0.9985 and bb_sz >= 250.0 and (ba is None or ba >= 0.999):
        return PostClinchVelocityPlan(
            market_id=market_id, winner_side=winner_side, eligible=False,
            veto_reason=f"CONGESTED_0999_WALL:size={bb_sz:.1f}",
            tick_regime=tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
            optimal_entry_px=round(math.floor((bb + 1e-9) / t_sz) * t_sz, 3), estimated_entry_fill_prob=0.01,
            recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
            locked_net_edge_bps=round((1.0 - bb) * 10_000.0, 2), expected_cycle_hours=rem_uma_h,
            expected_velocity_bps_per_hr=0.1, clears_vm_hurdle=False,
        )

    best_plan: Optional[PostClinchVelocityPlan] = None
    dec_places = 2 if is_coarse_pre_flip else 3

    # Evaluate direct taker sweep on valid on-tick ask `ba_lim` alongside maker options so highest expected velocity wins
    if ba is not None and ba <= (0.99 if is_coarse_pre_flip else 0.996) + 1e-9:
        ba_lim = round(math.ceil((ba - 1e-9) / t_sz) * t_sz, dec_places)
        if ba_lim < 1.0 - 1e-9:
            t_cost_ps, _, _ = compute_net_buy_cost_per_delivered_share(ba_lim, fee_rate=r_fee, fee_exponent=fee_spec.exponent, is_maker=False)
            t_fill_p = 0.92
            if has_actual_0999_bid_wall:
                edge_taker_0999_bps = ((net_0999_taker - t_cost_ps) / t_cost_ps) * 10_000.0
                if edge_taker_0999_bps >= min_locked_edge_bps - 1e-9:
                    cyc_h = 0.15
                    exp_vel = (t_fill_p * edge_taker_0999_bps) / cyc_h
                    cand_t0999 = PostClinchVelocityPlan(
                        market_id=market_id, winner_side=winner_side, eligible=True, veto_reason="",
                        tick_regime=tick_reg, recommended_entry_action="TAKER_SWEEP_PRE_TICK_FLIP",
                        optimal_entry_px=ba_lim, estimated_entry_fill_prob=t_fill_p,
                        recommended_exit_action="INSTANT_TAKER_INTO_0999_WALL",
                        target_exit_net_px=round(net_0999_taker, 6),
                        locked_net_edge_bps=round(edge_taker_0999_bps, 2),
                        expected_cycle_hours=cyc_h, expected_velocity_bps_per_hr=round(exp_vel, 2),
                        clears_vm_hurdle=(exp_vel >= vm_hurdle),
                    )
                    best_plan = cand_t0999
            edge_taker_hold_bps = ((1.0 - t_cost_ps) / t_cost_ps) * 10_000.0
            if edge_taker_hold_bps >= min_locked_edge_bps - 1e-9:
                exp_vel_h = (t_fill_p * edge_taker_hold_bps) / rem_uma_h
                cand_thold = PostClinchVelocityPlan(
                    market_id=market_id, winner_side=winner_side, eligible=True, veto_reason="",
                    tick_regime=tick_reg, recommended_entry_action="TAKER_SWEEP_PRE_TICK_FLIP",
                    optimal_entry_px=ba_lim, estimated_entry_fill_prob=t_fill_p,
                    recommended_exit_action="HOLD_TO_UMA_SETTLEMENT",
                    target_exit_net_px=1.0,
                    locked_net_edge_bps=round(edge_taker_hold_bps, 2),
                    expected_cycle_hours=rem_uma_h, expected_velocity_bps_per_hr=round(exp_vel_h, 2),
                    clears_vm_hurdle=(exp_vel_h >= vm_hurdle),
                )
                if best_plan is None or cand_thold.expected_velocity_bps_per_hr > best_plan.expected_velocity_bps_per_hr:
                    best_plan = cand_thold

    # Optimize passive `postOnly` bid quantized strictly to `t_sz` (`0.01` when coarse, `0.001` when fine)
    cap_top = 0.99 if is_coarse_pre_flip else 0.996
    if ba is not None:
        ba_ceil = round(math.ceil((ba - 1e-9) / t_sz) * t_sz, dec_places)
        max_maker_bid = round(min(cap_top, ba_ceil - t_sz), dec_places)
    else:
        max_maker_bid = cap_top

    bb_aligned = round(math.floor((bb + 1e-9) / t_sz) * t_sz, dec_places)
    candidates_px: List[Tuple[str, float, float]] = []
    join_prob = min(0.65, max(0.034, 0.45 * (q_sh / (q_sh + max(0.0, bb_sz)))))
    if 0.90 <= bb_aligned <= max_maker_bid + 1e-9:
        candidates_px.append(("POST_ONLY_JOIN_L1", bb_aligned, join_prob))
    jump_px = round(bb_aligned + t_sz, dec_places)
    # Note: if `jump_px >= 0.96` while book was only coarse due to `bb < 0.96` (NOT `force_coarse_01_tick` or `tick_size>=0.01`),
    # stepping onto `0.96` stays whole-cent aligned anyway (`0.96`). On `force_coarse_01_tick`, steps strictly by `0.01` (`0.96 -> 0.97 -> 0.98 -> 0.99`).
    if jump_px <= max_maker_bid + 1e-9:
        candidates_px.append(("POST_ONLY_QUEUE_JUMP", jump_px, 0.58))

    for act_name, b_px, p_fill in candidates_px:
        reb_bps = round((fee_spec.estimated_maker_rebate_per_share(b_px) / b_px) * 10_000.0, 2)
        # Gate `INSTANT_TAKER_INTO_0999_WALL` strictly on an actual `>= 0.9985` resting bid wall!
        if has_actual_0999_bid_wall:
            exit_options = [
                ("INSTANT_TAKER_INTO_0999_WALL", net_0999_taker, 0.18),
                ("HOLD_TO_UMA_SETTLEMENT", 1.000, rem_uma_h),
            ]
        else:
            exit_options = [
                ("HOLD_TO_UMA_SETTLEMENT", 1.000, rem_uma_h),
            ]
        for ex_act, ex_px, cyc_h in exit_options:
            edge_bps = ((ex_px - b_px) / b_px) * 10_000.0
            if edge_bps < min_locked_edge_bps - 1e-9:
                continue
            exp_vel = (p_fill * edge_bps) / max(0.10, cyc_h)
            plan = PostClinchVelocityPlan(
                market_id=market_id,
                winner_side=winner_side,
                eligible=True,
                veto_reason="",
                tick_regime=tick_reg,
                recommended_entry_action=act_name,
                optimal_entry_px=round(b_px, dec_places),
                estimated_entry_fill_prob=round(p_fill, 4),
                recommended_exit_action=ex_act,
                target_exit_net_px=round(ex_px, 6),
                locked_net_edge_bps=round(edge_bps, 2),
                expected_cycle_hours=round(cyc_h, 4),
                expected_velocity_bps_per_hr=round(exp_vel, 2),
                clears_vm_hurdle=(exp_vel >= vm_hurdle),
                maker_rebate_telemetry_bps=reb_bps,
            )
            if best_plan is None or plan.expected_velocity_bps_per_hr > best_plan.expected_velocity_bps_per_hr:
                best_plan = plan

    if best_plan is not None:
        return best_plan

    return PostClinchVelocityPlan(
        market_id=market_id, winner_side=winner_side, eligible=False,
        veto_reason="SUB_MIN_LOCKED_EDGE_AT_ALL_TICKS",
        tick_regime=tick_reg, recommended_entry_action="SKIP_CONGESTED_0999_WALL",
        optimal_entry_px=round(math.floor((bb + 1e-9) / t_sz) * t_sz, dec_places), estimated_entry_fill_prob=0.0,
        recommended_exit_action="HOLD_TO_UMA_SETTLEMENT", target_exit_net_px=1.0,
        locked_net_edge_bps=0.0, expected_cycle_hours=rem_uma_h, expected_velocity_bps_per_hr=0.0,
        clears_vm_hurdle=False,
    )


def evaluate_open_carry_0999_instant_recycle(
    *,
    entry_cost_per_share: float,
    shares: float,
    winner_book: V8NormalizedBook,
    fee_spec: FeeScheduleSpec,
    remaining_uma_hours: float,
    queued_next_opportunity_bps_per_hr: float = 40.0,
    min_locked_profit_per_share: float = 0.001,
) -> Dict[str, Any]:
    """
    Evaluates an ALREADY-HELD `BOND1` / `MKR_LOCK1` / `W_PRUNE1` winner position against a live
    `$0.998-$0.999` institutional bid wall:
      Should we immediately taker-sell into `winner_book.bids` now (`0.1s` cash release) vs hold
      `remaining_uma_hours` for `$1.00`?
    Guarantees `net_proceeds_per_share >= entry_cost_per_share + min_locked_profit_per_share` (`0` loss!).
    """
    q = float(shares or 0.0)
    basis = float(entry_cost_per_share or 0.0)
    rem_h = max(0.05, float(remaining_uma_hours or 1.0))
    w_sell = walk_l2_sell_proceeds_for_shares(winner_book, q, fee_spec)
    if w_sell is None or q <= 0.0 or basis <= 0.0:
        return {"should_recycle_now": False, "reason": "NO_BID_LIQUIDITY"}

    net_ps = w_sell[0] / q
    locked_profit_ps = net_ps - basis
    if locked_profit_ps < float(min_locked_profit_per_share) - 1e-9:
        return {
            "should_recycle_now": False,
            "reason": f"BELOW_PROFIT_FLOOR:{locked_profit_ps:.5f}",
            "net_exit_px": round(net_ps, 6),
        }

    forfeited_bps = max(0.0, (1.0 - net_ps) / net_ps) * 10_000.0
    hold_remaining_bps_hr = forfeited_bps / rem_h
    should_exit = bool(float(queued_next_opportunity_bps_per_hr) > hold_remaining_bps_hr)
    return {
        "should_recycle_now": should_exit,
        "reason": "RECYCLE_DOMINATES_UMA_WAIT" if should_exit else "HOLD_REMAINING_YIELD_HIGHER",
        "net_exit_px": round(net_ps, 6),
        "locked_net_profit_usd": round(locked_profit_ps * q, 6),
        "forfeited_remaining_bps": round(forfeited_bps, 2),
        "hold_remaining_bps_per_hr": round(hold_remaining_bps_hr, 2),
        "redeploy_bps_per_hr": round(float(queued_next_opportunity_bps_per_hr), 2),
    }


# ============================================================================
# Engine 6 (`NR_CLINCH_CONVERT_RECYCLER`): Instant NegRisk UMA-Bypass Convert
# ============================================================================


@dataclass(frozen=True)
class NegRiskClinchConvertPlan:
    event_id: str
    winner_market_id: str
    burned_no_market_ids: Tuple[str, str]
    shares: float
    total_no_buy_cost_usd: float
    instant_convert_cash_usd: float
    winner_yes_sell_proceeds_usd: float
    net_instant_profit_usd: float
    net_edge_bps: float
    velocity_bps_per_hr: float
    d007_live_eligible: bool


def evaluate_negrisk_post_clinch_convert_recycler(
    *,
    event_id: str,
    outcomes: Sequence[V8NegRiskOutcomeInput],
    clinched_winner_market_id: str,
    event_neg_risk: bool = True,
    event_neg_risk_augmented: bool = False,
    expected_market_count: Optional[int] = None,
    skipped_unresolved_sibling_count: int = 0,
    shares: float = 10.0,
    negrisk_fee_bips: int = 0,
    min_net_profit_usd: float = 0.02,
    reconciled_nav_usd: float = LIVE_RECONCILED_NAV_USD,
    deterministic_clinch_verified: bool = False,
    now_ts: float = 0.0,
    event_end_ts: Optional[float] = None,
    max_early_proposal_lead_sec: float = 1800.0,
) -> Optional[NegRiskClinchConvertPlan]:
    """
    Novel V8 Engine (`NR_CLINCH_CONVERT_RECYCLER`):
    On a verified closed `N == 3` NegRisk slate (e.g., 3-way soccer `Home / Draw / Away`) once
    outcome `w` has deterministically clinched (`YES_w -> $1.00`, `NO_a -> $1.00`, `NO_b -> $1.00`):
      - Buy `NO_a` + `NO_b` (`2` CLOB legs -> `D-007` sub-`$500` NAV compliant!),
      - Call gasless `NegRiskAdapterV2.convertPositions({a, b})` -> instantly receives
        `$1.00 * q * (1 - c)` `pUSD` cash + `q * (1 - c)` shares of `YES_w`,
      - Immediately FOK-sell `YES_w` into the deep `$0.998-$0.999` headline winner bid wall!
    Safety invariant: Because a raced `YES_w` FOK sell leaves Dominus holding `YES_w` to settlement,
    requires either `deterministic_clinch_verified=True` or a non-premature `w_out.uma_status == "proposed"`
    plus `w_out.yes_book.best_bid >= 0.95`.
    """
    ok_nr, _ = verify_closed_intact_negrisk_slate(
        outcomes,
        event_neg_risk=event_neg_risk,
        event_neg_risk_augmented=event_neg_risk_augmented,
        expected_market_count=expected_market_count,
        skipped_unresolved_sibling_count=skipped_unresolved_sibling_count,
    )
    if not ok_nr or len(outcomes) != 3:
        return None

    win_outs = [o for o in outcomes if o.market_id == clinched_winner_market_id]
    lose_outs = [o for o in outcomes if o.market_id != clinched_winner_market_id]
    if len(win_outs) != 1 or len(lose_outs) != 2:
        return None

    w_out = win_outs[0]
    w_uma = str(w_out.uma_status or "").strip().lower()
    if (w_out.yes_book.best_bid or 0.0) < 0.95:
        return None
    if not deterministic_clinch_verified:
        if w_uma != "proposed":
            return None
        if event_end_ts is not None and float(now_ts) > 0.0 and float(event_end_ts) > float(now_ts) + float(max_early_proposal_lead_sec):
            return None
    l1, l2 = lose_outs[0], lose_outs[1]
    q = float(math.floor(max(DEFAULT_MIN_ORDER_SHARES, float(shares)) + 1e-9))
    c_fee = max(0.0, min(0.10, float(negrisk_fee_bips or 0) / 10_000.0))
    one_minus_c = 1.0 - c_fee

    w_no1 = walk_l2_buy_cost_for_net_shares(l1.no_book, q, l1.fee_spec)
    w_no2 = walk_l2_buy_cost_for_net_shares(l2.no_book, q, l2.fee_spec)
    if w_no1 is None or w_no2 is None:
        return None

    out_sh = q * one_minus_c
    if out_sh < max(DEFAULT_MIN_ORDER_SHARES, w_out.yes_book.min_order_size) - 1e-9:
        return None
    w_yes_sell = walk_l2_sell_proceeds_for_shares(w_out.yes_book, out_sh, w_out.fee_spec)
    if w_yes_sell is None:
        return None

    tot_cost = w_no1[0] + w_no2[0]
    conv_cash = 1.0 * out_sh
    yes_rev = w_yes_sell[0]
    net_prof = (conv_cash + yes_rev) - tot_cost
    if net_prof < float(min_net_profit_usd) - 1e-9:
        return None

    cap_usd = compute_v8_reconciled_concentration_cap_usd(
        reconciled_nav_usd,
        is_two_leg_opposing_box=True,
    )
    ebps = (net_prof / tot_cost) * 10_000.0
    hold_h = 6.0 / 3600.0
    return NegRiskClinchConvertPlan(
        event_id=str(event_id),
        winner_market_id=w_out.market_id,
        burned_no_market_ids=(l1.market_id, l2.market_id),
        shares=q,
        total_no_buy_cost_usd=round(tot_cost, 6),
        instant_convert_cash_usd=round(conv_cash, 6),
        winner_yes_sell_proceeds_usd=round(yes_rev, 6),
        net_instant_profit_usd=round(net_prof, 6),
        net_edge_bps=round(ebps, 2),
        velocity_bps_per_hr=round(ebps / hold_h, 2),
        d007_live_eligible=bool(tot_cost <= cap_usd + 1e-6),
    )


def serialize_v8_object(obj: Any) -> Dict[str, Any]:
    """Deterministic stdlib dataclass serializer for JSON / CLI reporting."""
    return asdict(obj)


# Bound against `alpha_124_shadow_daemon` module `globals()` via `_bind_a124_method`:
import asyncio

_parse_clob_tokens: Any = None
find_state_matrix_dominance_boxes: Any = None
walk_equal_shares_dominance_box: Any = None
walk_equal_shares_multi_leg_box: Any = None
BANKROLL_TICKETS: Any = None
detect_lp2_seat_convert_implication_arbs: Any = None
detect_sp4_subperiod_and_ext_prop_boxes: Any = None
GLOBAL_GOVERNANCE_MANAGER: Any = None
detect_cal1_monotonic_boxes: Any = None
detect_multisport_ml_spread_polish_middles: Any = None
evaluate_ten1_tennis_opportunities: Any = None
fetch_espn_multisport_board_sync: Any = None
evaluate_cl1_soccer_tree_clinch_locks: Any = None
evaluate_cl1_multisport_corridor_clinch_locks: Any = None
classify_market_rule_dispute_risk: Any = None
extract_best_bid: Any = None
walk_l2_book_asks_depth_capped: Any = None


async def _a124__scan_frontier_v3_sleeves(self: Any, opps_out: List[Dict[str, Any]], now: float) -> None:
    # 7E. `LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG`: Midterm Seats, Tossup Cube, & Conditional Partitions (`0%` Fee)
    if self.lp2_implication_groups or self.lp2_events_by_slug:
        lp2_toks_set = {
            str(lg["token_id"])
            for _, lgs in self.lp2_implication_groups
            for lg in lgs
            if float(lg.get("end_ts") or 0.0) > now + 60
        }
        for sl_conv in (
            "republican-house-seats-after-the-2026-midterm-elections",
            "republican-senate-seats-after-the-2026-midterm-elections-927",
            "which-party-will-win-the-house-in-2026",
            "which-party-will-win-the-senate-in-2026",
        ):
            ev_cv = self.lp2_events_by_slug.get(sl_conv) or {}
            for m_cv in ev_cv.get("markets") or []:
                if not m_cv.get("closed"):
                    tk_cv = _parse_clob_tokens(m_cv)
                    if tk_cv:
                        lp2_toks_set.update(tk_cv)
        if lp2_toks_set:
            lp2_bks = await self.fetch_books_batch(sorted(lp2_toks_set), timeout=4.0)
            lp2_asks = {t: p for t, bk in lp2_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
            for grp_name, grp_legs in self.lp2_implication_groups:
                bx_lp2 = find_state_matrix_dominance_boxes(grp_legs, lp2_asks, max_2leg_cost_net=1.045, max_3leg_cost_net=0.992)
                if bx_lp2:
                    b0_l2 = bx_lp2[0]
                    self._record_market_telemetry(
                        f"LP2_{grp_name}", 90.0,
                        {"type": "LP2_DAG_BOX_BEST", "group": grp_name, "n_legs": b0_l2["n_legs"], "label": b0_l2["label"], "net_box_l1": b0_l2["box_cost_net"], "jackpot_states": b0_l2["jackpot_states"]},
                        now_ts=now, sig=(b0_l2["label"], b0_l2["box_cost_net"]),
                    )
                for bx in bx_lp2[:6]:
                    if float(bx["box_cost_net"]) > 0.992:
                        continue
                    lgs_2 = bx["legs"]
                    if int(bx["n_legs"]) == 2:
                        la_2, lb_2 = lgs_2[0], lgs_2[1]
                        bka_2, bkb_2 = lp2_bks.get(la_2["token_id"]), lp2_bks.get(lb_2["token_id"])
                        if not bka_2 or not bkb_2:
                            continue
                        w_l2 = walk_equal_shares_dominance_box(
                            bka_2.get("asks") or [], bkb_2.get("asks") or [],
                            BANKROLL_TICKETS["T1000"]["LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"],
                            float(la_2["fee_rate"]), float(lb_2["fee_rate"]),
                            fee_exponent_a=float(la_2["fee_exponent"]), fee_exponent_b=float(lb_2["fee_exponent"]),
                            max_box_cost_net=0.992, min_shares=6, min_box_notional_usd=5.5,
                        )
                        if w_l2.get("filled"):
                            dk_l2 = f"LP2_{grp_name}_{la_2['token_id'][-8:]}_{lb_2['token_id'][-8:]}"
                            opps_out.append({
                                "sleeve": "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                                "market": f"{grp_name}: {bx['label']}",
                                "ask_vwap": w_l2["box_cost_net"], "p_model": float(bx["min_payout"]),
                                "net_edge": round(float(bx["min_payout"]) - float(w_l2["box_cost_net"]), 4),
                                "l1_usd": w_l2["l1_usd"], "close_ts": bx["close_ts"],
                            })
                            if (
                                self._can_emit_zero_loss_math_live("LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", float(bx["close_ts"]), now)
                                and float(bx["min_payout"]) >= 1.0 - 1e-6
                                and float(w_l2["box_cost_net"]) <= 0.990
                                and la_2.get("market_id") != lb_2.get("market_id")
                                and 0.0 < (float(bx["close_ts"]) - now) <= 604800.0
                            ):
                                self.emit_live_two_leg_box_candidate(
                                    sleeve_source="LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                                    box_type="MACRO_DOMINANCE",
                                    asset="MACRO",
                                    dedupe_key=dk_l2,
                                    leg_a=la_2,
                                    leg_b=lb_2,
                                    bk_a=bka_2,
                                    bk_b=bkb_2,
                                    close_ts=float(bx["close_ts"]),
                                    now_ts=now,
                                    k_low=100.0,
                                    k_high=101.0 if int(bx.get("jackpot_states") or 0) > 0 else 100.0,
                                )
                            await self.open_shadow_two_leg_box(
                                "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", dk_l2, grp_name,
                                f"{grp_name}: {bx['label']}", la_2, lb_2, bka_2, bkb_2, float(bx["close_ts"]), 0.992,
                                {"is_two_leg_box": True, "group": grp_name, "guaranteed_payout": bx["min_payout"], "max_payout": bx["max_payout"], "jackpot_states": bx["jackpot_states"]},
                            )
                    elif int(bx["n_legs"]) == 3 and all(x["token_id"] in lp2_bks for x in lgs_2):
                        dk_l2_3 = f"LP2_3L_{grp_name}_{'_'.join(x['token_id'][-6:] for x in lgs_2)}"
                        w_l2_3 = walk_equal_shares_multi_leg_box(
                            [{"asks": lp2_bks[x["token_id"]].get("asks") or [], "fee_rate": float(x["fee_rate"]), "fee_exponent": float(x["fee_exponent"])} for x in lgs_2],
                            BANKROLL_TICKETS["T1000"]["LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"], float(bx["min_payout"]), 0.992, min_shares=6, min_box_notional_usd=5.5,
                        )
                        if w_l2_3.get("filled"):
                            opps_out.append({
                                "sleeve": "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                                "market": f"{grp_name} 3-Leg: {bx['label']}",
                                "ask_vwap": w_l2_3["box_cost_net"], "p_model": float(bx["min_payout"]),
                                "net_edge": round(float(bx["min_payout"]) - float(w_l2_3["box_cost_net"]), 4),
                                "l1_usd": w_l2_3["l1_usd"], "close_ts": bx["close_ts"],
                            })
                            await self.open_shadow_multi_leg_bundle(
                                "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", dk_l2_3, grp_name,
                                f"{grp_name} 3-Leg: {bx['label']}", lgs_2, lp2_bks, float(bx["close_ts"]),
                                float(bx["min_payout"]), 0.992,
                                {"is_multi_leg_bundle": True, "guaranteed_payout": bx["min_payout"], "max_payout": bx["max_payout"]},
                            )
            conv_l2 = await asyncio.to_thread(
                detect_lp2_seat_convert_implication_arbs,
                self.lp2_events_by_slug, lp2_bks,
                BANKROLL_TICKETS["T1000"]["LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"], 1.035,
            )
            if conv_l2:
                c0_l2 = conv_l2[0]
                self._record_market_telemetry(
                    f"LP2_CONV_{c0_l2['mode']}", 90.0,
                    {"type": "LP2_CONVERT_MIDDLE_SNAP", "mode": c0_l2["mode"], "synthetic_box_cost_net": c0_l2["synthetic_box_cost_net"], "shares_out": c0_l2["shares_out"]},
                    now_ts=now, sig=(c0_l2["mode"], c0_l2["synthetic_box_cost_net"]),
                )
                for cv in conv_l2:
                    if float(cv["synthetic_box_cost_net"]) <= 0.992:
                        m_no = int(cv["m_no_legs"])
                        guar_gross = float(m_no)
                        max_gross = float(m_no - 1) + 0.992
                        dk_cv2 = f"LP2_CV_{cv['mode']}"
                        opps_out.append({
                            "sleeve": "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG",
                            "market": cv["label"], "ask_vwap": cv["synthetic_box_cost_net"],
                            "p_model": 1.0, "net_edge": cv["guaranteed_floor_edge_ps"],
                            "l1_usd": cv["l1_usd"], "close_ts": cv["close_ts"],
                        })
                        await self.open_shadow_multi_leg_bundle(
                            "LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG", dk_cv2, "LP2_CONVERT",
                            cv["label"], cv["legs"], lp2_bks, float(cv["close_ts"]),
                            guar_gross, max_gross,
                            {"is_multi_leg_bundle": True, "guaranteed_payout": guar_gross, "mode": cv["mode"], "index_set_int": cv["index_set_int"]},
                        )

    # 7F. `SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION` (2B/2C): `1H/Q1` Tie-Proof `ML+Dog` & `Steals/Blocks` Corridors (`0%` Fee)
    active_sub_nba = [s for s in self.nba_subperiod_slates.values() if s.settle_est_ts > now + 120]
    for sl_sub in active_sub_nba[:10]:
        sub_toks = [t for rgs in sl_sub.ext_props_by_player_stat.values() if len(rgs) >= 2 for r in rgs for t in (r.yes_token, r.no_token)]
        sub_toks += [t for sm in sl_sub.subperiod_markets if sm.period_scope in ("1H", "Q1") and sm.kind in ("ML", "SPREAD") for t in (sm.tok_0, sm.tok_1)]
        if not sub_toks:
            continue
        sub_bks = await self.fetch_books_batch(sorted(set(sub_toks)), timeout=3.5)
        sub_asks = {t: p for t, bk in sub_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
        sub_boxes = detect_sp4_subperiod_and_ext_prop_boxes(sl_sub, sub_asks, max_box_cost_net=1.045)
        if sub_boxes:
            sb0 = sub_boxes[0]
            self._record_market_telemetry(
                f"SP4_SUB_{sl_sub.event_id}", 90.0,
                {"type": "SP4_SUBPERIOD_BOX_BEST", "game": sl_sub.title[:60], "mode": sb0["mode"], "label": sb0["label"], "net_box_l1": sb0["box_cost_net"]},
                now_ts=now, sig=(sb0["label"], sb0["box_cost_net"]),
            )
        for sbx in sub_boxes[:8]:
            if float(sbx["box_cost_net"]) > 0.992:
                continue
            la_s, lb_s = sbx["leg_a"], sbx["leg_b"]
            bka_s, bkb_s = sub_bks.get(la_s["token_id"]), sub_bks.get(lb_s["token_id"])
            if not bka_s or not bkb_s:
                continue
            w_sb = walk_equal_shares_dominance_box(
                bka_s.get("asks") or [], bkb_s.get("asks") or [],
                BANKROLL_TICKETS["T1000"]["SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION"],
                float(la_s["fee_rate"]), float(lb_s["fee_rate"]),
                fee_exponent_a=float(la_s.get("fee_exponent", 1.0)),
                fee_exponent_b=float(lb_s.get("fee_exponent", 1.0)),
                max_box_cost_net=0.992, min_shares=6, min_box_notional_usd=5.5,
            )
            if w_sb.get("filled"):
                dk_sb = f"SP4_SUB_{la_s['market_id']}_{lb_s['market_id']}"
                opps_out.append({
                    "sleeve": "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                    "market": f"NBA [{sbx['mode']}] {sbx['label']}",
                    "ask_vwap": w_sb["box_cost_net"], "p_model": 1.0,
                    "net_edge": round(1.0 - float(w_sb["box_cost_net"]), 4),
                    "l1_usd": w_sb["l1_usd"], "close_ts": sbx["close_ts"],
                })
                if (
                    self._can_emit_zero_loss_math_live("SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", float(sbx["close_ts"]), now)
                    and float(w_sb["box_cost_net"]) <= 0.990
                    and la_s.get("market_id") != lb_s.get("market_id")
                    and 0.0 < (float(sbx["close_ts"]) - now) <= 259200.0
                ):
                    self.emit_live_two_leg_box_candidate(
                        sleeve_source="SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
                        box_type="NBA_DOMINANCE",
                        asset="NBA",
                        dedupe_key=dk_sb,
                        leg_a=la_s,
                        leg_b=lb_s,
                        bk_a=bka_s,
                        bk_b=bkb_s,
                        close_ts=float(sbx["close_ts"]),
                        now_ts=now,
                        k_low=float(la_s.get("strike") or 100.0),
                        k_high=float(lb_s.get("strike") or 101.0),
                    )
                await self.open_shadow_two_leg_box(
                    "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION", dk_sb, "NBA_SUBPERIOD",
                    f"{sl_sub.title} [{sbx['label']}]", la_s, lb_s, bka_s, bkb_s, float(sbx["close_ts"]), 0.992,
                    {"is_two_leg_box": True, "mode": sbx["mode"]},
                )

    # 7G. `CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX`: Survival, Cumulative Deadline, & Scalar Ladders
    _allow_scalar_lad = bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}).get("enable_rt_mono1_scalar_ladders", True))
    active_cal = [
        sp for sp in self.cal1_ladders.values()
        if sp.rungs and sp.rungs[-1].end_ts > now + 120 and (_allow_scalar_lad or "SCALAR" not in str(sp.ladder_kind or "").upper())
    ]
    if active_cal:
        cal_toks = sorted({t for sp in active_cal for r in sp.rungs for t in (r.yes_token, r.no_token)})
        cal_bks = await self.fetch_books_batch(cal_toks, timeout=4.0)
        cal_asks = {t: p for t, bk in cal_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and s >= 8.0 and p * s >= 1.05}
        for sp_cal in active_cal:
            cal_boxes = detect_cal1_monotonic_boxes(sp_cal, cal_asks, max_box_cost_net=1.045)
            if cal_boxes:
                cb0 = cal_boxes[0]
                self._record_market_telemetry(
                    f"CAL1_{sp_cal.event_id}", 90.0,
                    {"type": "CAL1_LADDER_BOX_BEST", "kind": sp_cal.ladder_kind, "label": cb0["label"], "net_box_l1": cb0["box_cost_net"]},
                    now_ts=now, sig=(cb0["label"], cb0["box_cost_net"]),
                )
            for cbx in cal_boxes[:6]:
                la_c, lb_c = cbx["leg_a"], cbx["leg_b"]
                bka_c, bkb_c = cal_bks.get(la_c["token_id"]), cal_bks.get(lb_c["token_id"])
                if not bka_c or not bkb_c:
                    continue
                if float(cbx["box_cost_net"]) > 0.992:
                    if (
                        float(cbx["box_cost_net"]) <= 1.035
                        and max(float(la_c.get("fee_rate", 0.0)), float(lb_c.get("fee_rate", 0.0))) == 0.0
                        and la_c.get("market_id") != lb_c.get("market_id")
                        and (float(cbx.get("early_leg_close_ts") or cbx["close_ts"]) - now) >= 65.0
                    ):
                        self.post_zero_fee_maker_anchor_box(
                            "CAL1_LADDER",
                            "MACRO",
                            f"ZF_CAL1_{la_c['market_id']}_{lb_c['market_id']}",
                            la_c,
                            lb_c,
                            bka_c,
                            bkb_c,
                            float(cbx["close_ts"]),
                            str(cbx["label"]),
                            now,
                            prefetched_books=cal_bks,
                        )
                    continue
                w_cb = walk_equal_shares_dominance_box(
                    bka_c.get("asks") or [], bkb_c.get("asks") or [],
                    BANKROLL_TICKETS["T1000"]["CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"],
                    float(la_c["fee_rate"]), float(lb_c["fee_rate"]),
                    fee_exponent_a=float(la_c["fee_exponent"]), fee_exponent_b=float(lb_c["fee_exponent"]),
                    max_box_cost_net=0.992, min_shares=6, min_box_notional_usd=5.5,
                )
                dk_cb = f"CAL1_{la_c['market_id']}_{lb_c['market_id']}"
                _cal_rem = float(cbx["close_ts"]) - now
                _cal_cap = 0.992 if _cal_rem <= 172800.0 else 0.988
                _cal_box = w_cb if (w_cb.get("filled") and float(w_cb["box_cost_net"]) <= _cal_cap) else self._walk_2l_live_clip(bka_c, bkb_c, la_c, lb_c, _cal_cap)
                if (
                    _cal_box.get("filled")
                    and float(_cal_box["box_cost_net"]) <= _cal_cap
                    and self._can_emit_zero_loss_math_live("CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", float(cbx["close_ts"]), now)
                    and la_c.get("market_id") != lb_c.get("market_id")
                    and 0.0 < _cal_rem <= 604800.0
                    and (float(cbx.get("early_leg_close_ts") or cbx["close_ts"]) - now) >= 60.0
                ):
                    if sp_cal.ladder_kind == "SCALAR_ABOVE":
                        from src.polymarket_research.full_throttle_pipeline import has_ambiguous_numeric_barrier_direction

                        if has_ambiguous_numeric_barrier_direction(
                            [
                                str(la_c.get("question") or la_c.get("label") or ""),
                                str(lb_c.get("question") or lb_c.get("label") or ""),
                            ],
                            [
                                str(la_c.get("description") or ""),
                                str(lb_c.get("description") or ""),
                            ],
                            source_module="riskless_frontier_v3_engine",
                        ):
                            continue
                    self.emit_live_two_leg_box_candidate(
                        sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                        box_type="MACRO_DOMINANCE",
                        asset="MACRO",
                        dedupe_key=dk_cb,
                        leg_a=la_c,
                        leg_b=lb_c,
                        bk_a=bka_c,
                        bk_b=bkb_c,
                        close_ts=float(cbx["close_ts"]),
                        now_ts=now,
                        k_low=float(la_c["strike"]) if la_c.get("strike") is not None else 0.0,
                        k_high=float(lb_c["strike"]) if lb_c.get("strike") is not None else 101.0,
                        max_box_cost_override=_cal_cap,
                        extra_fields={
                            "leg_a_deadline_ts": float(la_c.get("end_ts") or cbx["close_ts"]),
                            "leg_b_deadline_ts": float(lb_c.get("end_ts") or cbx["close_ts"]),
                        },
                    )
                if w_cb.get("filled"):
                    opps_out.append({
                        "sleeve": "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                        "market": cbx["label"], "ask_vwap": w_cb["box_cost_net"], "p_model": 1.0,
                        "net_edge": round(1.0 - float(w_cb["box_cost_net"]), 4),
                        "l1_usd": w_cb["l1_usd"], "close_ts": cbx["close_ts"],
                    })
                    await self.open_shadow_two_leg_box(
                        "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", dk_cb, f"CAL1_{sp_cal.ladder_kind}",
                        cbx["label"], la_c, lb_c, bka_c, bkb_c, float(cbx["close_ts"]), 0.992,
                        {"is_two_leg_box": True, "mode": cbx["mode"], "ladder_kind": sp_cal.ladder_kind},
                    )

    # 7H. `LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX`: 11-State NFL Exact-Margin + Multi-Sport Tie-Proof Polish Middles
    for nfl_b in list(self.lp1_nfl_em_bundles.values())[:32]:
        if float(nfl_b["end_ts"]) <= now + 60:
            continue
        nfl_toks = sorted({str(lg["token_id"]) for lg in nfl_b["legs"]})
        nfl_bks = await self.fetch_books_batch(nfl_toks, timeout=3.5)
        nfl_asks = {t: p for t, bk in nfl_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
        nfl_boxes = find_state_matrix_dominance_boxes(nfl_b["legs"], nfl_asks, max_2leg_cost_net=1.045, max_3leg_cost_net=0.990)
        if nfl_boxes:
            nb0 = nfl_boxes[0]
            self._record_market_telemetry(
                f"LP1_NFL_EM_{nfl_b['event_id']}", 90.0,
                {"type": "LP1_NFL_EM_BOX_BEST", "game": nfl_b["title"][:60], "n_legs": nb0["n_legs"], "label": nb0["label"], "net_box_l1": nb0["box_cost_net"]},
                now_ts=now, sig=(nb0["label"], nb0["box_cost_net"]),
            )
        for nbx in nfl_boxes[:6]:
            if float(nbx["box_cost_net"]) > 0.990 or int(nbx["n_legs"]) != 2:
                continue
            la_nf, lb_nf = nbx["legs"][0], nbx["legs"][1]
            bka_nf, bkb_nf = nfl_bks.get(la_nf["token_id"]), nfl_bks.get(lb_nf["token_id"])
            if not bka_nf or not bkb_nf:
                continue
            w_nf = walk_equal_shares_dominance_box(
                bka_nf.get("asks") or [], bkb_nf.get("asks") or [],
                BANKROLL_TICKETS["T1000"]["LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX"],
                float(la_nf["fee_rate"]), float(lb_nf["fee_rate"]),
                fee_exponent_a=float(la_nf["fee_exponent"]), fee_exponent_b=float(lb_nf["fee_exponent"]),
                max_box_cost_net=0.990, min_shares=6, min_box_notional_usd=5.5,
            )
            if w_nf.get("filled"):
                dk_nf = f"LP1_NFLEM_{nfl_b['event_id']}_{la_nf['token_id'][-8:]}_{lb_nf['token_id'][-8:]}"
                opps_out.append({
                    "sleeve": "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                    "market": f"NFL EM [{nfl_b['title']}]: {nbx['label']}",
                    "ask_vwap": w_nf["box_cost_net"], "p_model": 1.0,
                    "net_edge": round(1.0 - float(w_nf["box_cost_net"]), 4),
                    "l1_usd": w_nf["l1_usd"], "close_ts": nbx["close_ts"],
                })
                _lp1_nf_start_ts = self._resolve_lp1_game_start_ts(nfl_b)
                _lp1_nf_in_play = bool(_lp1_nf_start_ts > 0.0 and now >= (_lp1_nf_start_ts - 60.0))
                if (
                    not _lp1_nf_in_play
                    and self._can_emit_zero_loss_math_live("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", float(nbx["close_ts"]), now)
                    and float(nbx.get("min_payout", 1.0)) >= 1.0 - 1e-6
                    and float(w_nf["box_cost_net"]) <= 0.988
                    and la_nf.get("market_id") != lb_nf.get("market_id")
                    and 0.0 < (float(nbx["close_ts"]) - now) <= 604800.0
                ):
                    self.emit_live_two_leg_box_candidate(
                        sleeve_source="LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                        box_type="SPORTS_CORRIDOR",
                        asset="NFL",
                        dedupe_key=dk_nf,
                        leg_a=la_nf,
                        leg_b=lb_nf,
                        bk_a=bka_nf,
                        bk_b=bkb_nf,
                        close_ts=float(nbx["close_ts"]),
                        now_ts=now,
                        k_low=100.0,
                        k_high=101.0 if float(nbx.get("max_payout", 1.0)) > 1.05 else 100.0,
                        extra_fields={"game_start_ts": _lp1_nf_start_ts, "in_play_sports": _lp1_nf_in_play},
                    )
                await self.open_shadow_two_leg_box(
                    "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", dk_nf, "NFL_EM",
                    f"{nfl_b['title']} [{nbx['label']}]", la_nf, lb_nf, bka_nf, bkb_nf, float(nbx["close_ts"]), 0.990,
                    {"is_two_leg_box": True, "mode": "NFL_EXACT_MARGIN_DOMINANCE", "max_payout": nbx["max_payout"]},
                )

    ms_pm_evts = list(self.multisport_raw_events.values())[:64]
    if ms_pm_evts:
        ms_pm_toks: List[str] = []
        for _, ev_ms in ms_pm_evts:
            for m_ms in ev_ms.get("markets") or []:
                if not m_ms.get("closed") and str(m_ms.get("sportsMarketType") or "").lower() in (
                    "moneyline", "spreads", "first_half_moneyline", "first_half_spreads", "q1_moneyline", "q1_spreads"
                ):
                    tk_ms = _parse_clob_tokens(m_ms)
                    if tk_ms:
                        ms_pm_toks.extend(tk_ms)
        if ms_pm_toks:
            ms_pm_bks = await self.fetch_books_batch(sorted(set(ms_pm_toks)), timeout=3.5)
            ms_pm_asks = {t: p for t, bk in ms_pm_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
            for sp_tag_m, ev_ms in ms_pm_evts:
                pm_boxes = detect_multisport_ml_spread_polish_middles(ev_ms, ms_pm_asks, sport_hint=sp_tag_m, max_box_cost_net=1.04)
                for pbx in pm_boxes[:4]:
                    if float(pbx["box_cost_net"]) > 0.988:
                        continue
                    la_p, lb_p = pbx["leg_a"], pbx["leg_b"]
                    bka_p, bkb_p = ms_pm_bks.get(la_p["token_id"]), ms_pm_bks.get(lb_p["token_id"])
                    if not bka_p or not bkb_p:
                        continue
                    w_pm = walk_equal_shares_dominance_box(
                        bka_p.get("asks") or [], bkb_p.get("asks") or [],
                        BANKROLL_TICKETS["T1000"]["LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX"],
                        float(la_p["fee_rate"]), float(lb_p["fee_rate"]),
                        fee_exponent_a=float(la_p["fee_exponent"]), fee_exponent_b=float(lb_p["fee_exponent"]),
                        max_box_cost_net=0.988, min_shares=6, min_box_notional_usd=5.5,
                    )
                    if w_pm.get("filled"):
                        dk_pm = f"LP1_MSPM_{la_p['market_id']}_{lb_p['market_id']}"
                        opps_out.append({
                            "sleeve": "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                            "market": pbx["label"], "ask_vwap": w_pm["box_cost_net"], "p_model": 1.0,
                            "net_edge": round(1.0 - float(w_pm["box_cost_net"]), 4),
                            "l1_usd": w_pm["l1_usd"], "close_ts": pbx["close_ts"],
                        })
                        _lp1_pm_start_ts = self._resolve_lp1_game_start_ts(pbx, ev_ms)
                        _lp1_pm_in_play = bool(_lp1_pm_start_ts > 0.0 and now >= (_lp1_pm_start_ts - 60.0))
                        if (
                            not _lp1_pm_in_play
                            and self._can_emit_zero_loss_math_live("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", float(pbx["close_ts"]), now)
                            and la_p.get("market_id") != lb_p.get("market_id")
                            and 0.0 < (float(pbx["close_ts"]) - now) <= 604800.0
                        ):
                            self.emit_live_two_leg_box_candidate(
                                sleeve_source="LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                                box_type="SPORTS_CORRIDOR",
                                asset=str(sp_tag_m).upper(),
                                dedupe_key=dk_pm,
                                leg_a=la_p,
                                leg_b=lb_p,
                                bk_a=bka_p,
                                bk_b=bkb_p,
                                close_ts=float(pbx["close_ts"]),
                                now_ts=now,
                                k_low=100.0,
                                k_high=101.0,
                                extra_fields={"game_start_ts": _lp1_pm_start_ts, "in_play_sports": _lp1_pm_in_play},
                            )
                        await self.open_shadow_two_leg_box(
                            "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", dk_pm, f"{sp_tag_m}_MIDDLE",
                            pbx["label"], la_p, lb_p, bka_p, bkb_p, float(pbx["close_ts"]), 0.988,
                            {"is_two_leg_box": True, "mode": pbx["mode"]},
                        )

    if ms_pm_evts:
        await self._scan_multisport_novel_polytopes_and_corners(
            opps_out, [ev_ms for _, ev_ms in ms_pm_evts], ms_pm_bks if ms_pm_toks else {}, ms_pm_asks if ms_pm_toks else {}, now
        )

    # 7I. `TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR`: ATP/WTA BO3 Retirement-Immune Set/Match Corridors & `1-1` Split Box
    active_ten = [t for t in self.tennis_specs.values() if t.end_ts > now + 60]
    if active_ten:
        ten_toks: List[str] = []
        for sp_t in active_ten[:25]:
            for rgs_t in sp_t.totals_by_scope.values():
                for r_t in rgs_t:
                    ten_toks.extend([r_t.over_token, r_t.under_token])
            for tk_opt in (
                sp_t.set1_a_token, sp_t.set1_b_token, sp_t.set2_a_token, sp_t.set2_b_token,
                sp_t.sets_ou25_over_token, sp_t.sets_ou25_under_token, sp_t.comp_yes_token, sp_t.comp_no_token,
            ):
                if tk_opt:
                    ten_toks.append(tk_opt)
        if ten_toks:
            ten_bks = await self.fetch_books_batch(sorted(set(ten_toks)), timeout=3.5)
            ten_asks = {t: p for t, bk in ten_bks.items() for p, s in [self._best_ask_sz(bk)] if p < 1.0 and p * s >= 8.0}
            for sp_t in active_ten[:25]:
                t_boxes = evaluate_ten1_tennis_opportunities(sp_t, ten_bks, ten_asks, max_box_cost_net=1.045)
                if t_boxes:
                    tbx0 = t_boxes[0]
                    self._record_market_telemetry(
                        f"TEN1_{sp_t.event_id}", 90.0,
                        {"type": "TEN1_CORRIDOR_BEST", "match": sp_t.title[:60], "mode": tbx0["mode"], "label": tbx0["label"], "net_box_l1": tbx0["box_cost_net"]},
                        now_ts=now, sig=(tbx0["label"], tbx0["box_cost_net"]),
                    )
                for tbx in t_boxes[:4]:
                    if float(tbx["box_cost_net"]) > 0.988:
                        continue
                    la_tn, lb_tn = tbx["leg_a"], tbx["leg_b"]
                    bka_tn, bkb_tn = ten_bks.get(la_tn["token_id"]), ten_bks.get(lb_tn["token_id"])
                    if not bka_tn or not bkb_tn:
                        continue
                    w_tn = walk_equal_shares_dominance_box(
                        bka_tn.get("asks") or [], bkb_tn.get("asks") or [],
                        BANKROLL_TICKETS["T1000"]["TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR"],
                        float(la_tn["fee_rate"]), float(lb_tn["fee_rate"]),
                        fee_exponent_a=float(la_tn["fee_exponent"]), fee_exponent_b=float(lb_tn["fee_exponent"]),
                        max_box_cost_net=0.988, min_shares=6, min_box_notional_usd=5.5,
                    )
                    if w_tn.get("filled"):
                        dk_tn = f"TEN1_{la_tn['market_id']}_{lb_tn['market_id']}"
                        opps_out.append({
                            "sleeve": "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
                            "market": tbx["label"], "ask_vwap": w_tn["box_cost_net"], "p_model": 1.0,
                            "net_edge": round(1.0 - float(w_tn["box_cost_net"]), 4),
                            "l1_usd": w_tn["l1_usd"], "close_ts": tbx["close_ts"],
                        })
                        _ten_start_ts = float(getattr(sp_t, "start_ts", 0.0) or 0.0)
                        _ten_in_play = bool(_ten_start_ts > 0.0 and now >= (_ten_start_ts - 60.0))
                        if (
                            not _ten_in_play
                            and self._can_emit_zero_loss_math_live("TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR", float(tbx["close_ts"]), now)
                            and la_tn.get("market_id") != lb_tn.get("market_id")
                            and 0.0 < (float(tbx["close_ts"]) - now) <= 259200.0
                        ):
                            self.emit_live_two_leg_box_candidate(
                                sleeve_source="TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
                                box_type="SPORTS_CORRIDOR",
                                asset="TENNIS",
                                dedupe_key=dk_tn,
                                leg_a=la_tn,
                                leg_b=lb_tn,
                                bk_a=bka_tn,
                                bk_b=bkb_tn,
                                close_ts=float(tbx["close_ts"]),
                                now_ts=now,
                                k_low=float(la_tn.get("strike") or 100.0),
                                k_high=float(lb_tn.get("strike") or 101.0),
                                extra_fields={"game_start_ts": _ten_start_ts, "in_play_sports": _ten_in_play},
                            )
                        await self.open_shadow_two_leg_box(
                            "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR", dk_tn, "TENNIS_BO3",
                            tbx["label"], la_tn, lb_tn, bka_tn, bkb_tn, float(tbx["close_ts"]), 0.988,
                            {"is_two_leg_box": True, "mode": tbx["mode"]},
                        )

    # 7J. `CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH`: Post-VAR Soccer, Post-Challenge NHL, & Replay-Safe NFL/CFB Locks
    sports_to_poll: List[str] = []
    if any((tr.end_ts - 3.5 * 3600.0) <= now <= (tr.end_ts + 2.0 * 3600.0) for tr in self.soccer_trees.values()):
        sports_to_poll.append("SOCCER")
    for sp_k in ("NHL", "NFL", "CFB"):
        if any(ms.sport == sp_k and (ms.start_ts - 900.0) <= now <= (ms.start_ts + 6.0 * 3600.0) for ms in self.multi_sport_games.values()):
            sports_to_poll.append(sp_k)
    boards_now: Dict[str, Any] = {}

    def _ms_ttl(sp_k: str) -> float:
        b_ent = self.live_multisport_boards.get(sp_k)
        gms = (b_ent[1] or []) if b_ent else []
        has_live = any(getattr(gm, "state", "") == "in" for gm in gms)
        is_eg = any(
            getattr(gm, "state", "") == "in"
            and (float(getattr(gm, "clock_sec", 9999) or 9999) <= 125.0 or bool(getattr(gm, "is_halftime", False)))
            for gm in gms
        )
        try:
            from src.polymarket_research.polymarket_direct_feeds import compute_adaptive_sports_poll_interval_sec
            return min(20.0, float(compute_adaptive_sports_poll_interval_sec(is_endgame_or_halftime=is_eg, has_live_games=has_live)))
        except Exception:
            return 0.75 if is_eg else (5.5 if has_live else 20.0)

    fetch_sp_list = [
        sp_k for sp_k in sports_to_poll
        if sp_k not in self.live_multisport_boards
        or (now - self.live_multisport_boards[sp_k][0]) >= _ms_ttl(sp_k)
    ]
    _use_df_ms = not self.single_scan and bool(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}).get("enable_official_league_direct_feeds", True))
    if fetch_sp_list:
        fetched_bds = await asyncio.gather(*(asyncio.to_thread(fetch_espn_multisport_board_sync, sp_k) for sp_k in fetch_sp_list))
        for sp_k, bd_res in zip(fetch_sp_list, fetched_bds):
            if _use_df_ms and sp_k in ("NHL", "MLB"):
                try:
                    from src.polymarket_research.polymarket_direct_feeds import (
                        fetch_mlb_statsapi_scoreboard_sync,
                        fetch_nhl_official_scoreboard_sync,
                        reconcile_multisport_dual_source_boards,
                    )
                    _off_fn = fetch_nhl_official_scoreboard_sync if sp_k == "NHL" else fetch_mlb_statsapi_scoreboard_sync
                    bd_res = reconcile_multisport_dual_source_boards(sp_k, bd_res, await asyncio.to_thread(_off_fn))
                except Exception:
                    pass
            self.live_multisport_boards[sp_k] = (now, bd_res)
    if _use_df_ms:
        for _tour in ("ATP", "WTA"):
            _prev_t = self.live_multisport_boards.get(_tour)
            _t_live = any((gm.get("state") == "in") if isinstance(gm, dict) else False for gm in ((_prev_t[1] or []) if _prev_t else []))
            if _prev_t is None or (now - _prev_t[0]) >= (1.0 if _t_live else 30.0):
                try:
                    from src.polymarket_research.polymarket_direct_feeds import fetch_atp_wta_live_scores_sync
                    _t_res = await asyncio.to_thread(fetch_atp_wta_live_scores_sync, _tour.lower())
                    self.live_multisport_boards[_tour] = (now, _t_res)
                except Exception:
                    pass
    for sp_k in sports_to_poll:
        if sp_k in self.live_multisport_boards:
            boards_now[sp_k] = self.live_multisport_boards[sp_k][1]

    cl1_cands: List[Dict[str, Any]] = []
    if "SOCCER" in boards_now and boards_now["SOCCER"]:
        for tr in self.soccer_trees.values():
            for lk_s in evaluate_cl1_soccer_tree_clinch_locks(tr, boards_now["SOCCER"], self.score_confirm_tracker, now):
                dk_cl = f"CL1_SOC_{lk_s['market_id']}"
                if dk_cl not in self.entered_keys and dk_cl not in self.inflight_keys:
                    cl1_cands.append({**lk_s, "dedupe_key": dk_cl, "title": getattr(tr, "title", ""), "rules_text": getattr(tr, "rules_text", "")})
    for ms_sp in self.multi_sport_games.values():
        if ms_sp.sport in boards_now and boards_now[ms_sp.sport]:
            for lk_m in evaluate_cl1_multisport_corridor_clinch_locks(ms_sp, boards_now, self.score_confirm_tracker, now):
                dk_clm = f"CL1_{ms_sp.sport}_{lk_m['market_id']}"
                if dk_clm not in self.entered_keys and dk_clm not in self.inflight_keys:
                    cl1_cands.append({**lk_m, "dedupe_key": dk_clm, "title": getattr(ms_sp, "title", ""), "rules_text": getattr(ms_sp, "rules_text", "")})
    if cl1_cands:
        cl1_bks = await self.fetch_books_batch(sorted({t for c in cl1_cands for t in (c["token_id"], c["opp_token_id"])}), timeout=3.0)
        for c_cl in cl1_cands:
            if "FINAL" not in str(c_cl.get("mode") or "").upper() and classify_market_rule_dispute_risk(c_cl)["veto_pre_final_clinch"]:
                continue
            bk_w_cl, bk_o_cl = cl1_bks.get(c_cl["token_id"]), cl1_bks.get(c_cl["opp_token_id"])
            if not bk_w_cl or not bk_o_cl:
                continue
            opp_b_cl, _ = extract_best_bid(bk_o_cl.get("bids") or [])
            if opp_b_cl > 0.04:
                continue
            fr_cl = float(c_cl.get("fee_rate") or 0.0)
            fe_cl = float(c_cl.get("fee_exponent") or 1.0)
            w_cl = walk_l2_book_asks_depth_capped(
                bk_w_cl.get("asks") or [],
                BANKROLL_TICKETS["T1000"]["CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH"],
                BANKROLL_TICKETS["T100"]["CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH"],
                fee_rate=fr_cl, min_l1_usd=15.0, max_ask_px=0.9821, fee_exponent=fe_cl,
            )
            if w_cl.get("filled"):
                eff_cl = float(w_cl["eff_px"])
                p_cl = float(c_cl["p_lock"])
                edg_cl = round(p_cl - eff_cl, 4)
                if 0.72 <= eff_cl <= 0.982 and edg_cl >= 0.015:
                    close_cl = max(now + 600.0, float(c_cl["close_ts"]))
                    opps_out.append({
                        "sleeve": "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                        "market": f"[{c_cl['mode']}] {c_cl['display_label']}",
                        "ask_vwap": eff_cl, "p_model": p_cl, "net_edge": edg_cl,
                        "l1_usd": w_cl["l1_usd"], "close_ts": close_cl,
                    })
                    if self._can_emit_zero_loss_math_live("CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", close_cl, now, p_model=p_cl):
                        _cl1_mode_u = str(c_cl.get("mode") or "").upper()
                        _cl1_det_ver = (
                            ("FINAL" in _cl1_mode_u)
                            or float(p_cl) >= 0.999
                            or ("POST_VAR" in _cl1_mode_u)
                            or ("POST_CHALLENGE" in _cl1_mode_u)
                        )
                        self.emit_live_single_leg_lock_candidate(
                            sleeve_source="CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                            asset=str(c_cl["sport"]).upper(),
                            dedupe_key=str(c_cl["dedupe_key"]),
                            token_id=str(c_cl["token_id"]),
                            opp_token_id=str(c_cl["opp_token_id"]),
                            market_id=str(c_cl["market_id"]),
                            condition_id=str(c_cl["condition_id"]),
                            side_label=str(c_cl["side_label"]),
                            display_label=str(c_cl["display_label"]),
                            bk_win=bk_w_cl,
                            bk_opp=bk_o_cl,
                            fee_rate=fr_cl,
                            fee_exponent=fe_cl,
                            neg_risk=bool(c_cl.get("neg_risk", False)),
                            close_ts=close_cl,
                            now_ts=now,
                            max_lock_eff_px=0.982,
                            max_opp_bid=0.025,
                            hold_to_maturity=True,
                            p_model=p_cl,
                            deterministic_clinch_verified=_cl1_det_ver,
                        )
                    await self.open_shadow_position(
                        "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH", c_cl["dedupe_key"], c_cl["sport"],
                        c_cl["display_label"], str(c_cl["side_label"]), str(c_cl["token_id"]),
                        fr_cl, p_cl, close_cl,
                        {"market_id": c_cl["market_id"], "condition_id": c_cl["condition_id"], "opp_token_id": c_cl["opp_token_id"], "mode": c_cl["mode"], "fee_exponent": fe_cl},
                        prefetched_book=bk_w_cl,
                    )

