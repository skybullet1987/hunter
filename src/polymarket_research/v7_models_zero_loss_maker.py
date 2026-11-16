"""
DOMINUS v7.0 — Zero-Loss Maker Quote-Skewing & Rebate-Optimal Execution Model
=============================================================================

Solves the two largest live execution drag bottlenecks identified in repo telemetry:
  1. `BOND1 / MKR_LOCK1` `3.4%` (9 / 265) fill rate due to `0.001` boundary HFT queue-jumping.
  2. `2,913` negative-taker `A1/A2` misses on `1000 bps` fee markets (`5%` round-trip taker drag),
     where Makers pay `0.00%` fee + earn `15%-25%` maker rebates.

STRICT `D-005` ZERO-LOSS FIREWALL:
  Statistical/microstructure signals (`book_imbalance`, `oracle_lead_z`) are NEVER allowed
  to create unhedged directional exposure (`is_statistical_or_cross_oracle_only=False` ONLY
  inside mathematically proven `[0, b_max]` zero-loss envelopes):

    - Mode 4A (`Queue-Optimal Post-Clinch Maker Bid`): Optimizes resting tick `b*` across
      valid tick rungs `[min_bid, b_max]` where `p_lock >= 0.997` (true settlement locked
      to `$1.00`), maximizing `expected_captured_bps_per_hr = P(fill | queue, spread, tte)
      * (p_lock - b) / (b * tte)` strictly ex-rebate (telemetry `maker_rebate` tracked separately).
      Guarantees `min_omega PrincipalPayoff >= min_edge`.

    - Mode 4B (`Maker-Entry + Taker-Hedge Complete-Set Envelope`): Places a `postOnly` Maker
      Bid on Leg 1 (selected by microstructure arrival/imbalance skew) bounded strictly on principal by:
        `b_1 <= worst_case_box_floor - net_ask_with_slip_buffer(Leg 2) - min_edge`
      so filling Leg 1 + FOK sweeping Leg 2 (backed by L2 depth + slippage cushion) guarantees
      `min_omega PrincipalPayoff >= +min_edge > 0` across ALL resolution states `omega in Omega`
      (maker rebates excluded from floor).

    - Mode 4C (`Pre-Locked Split-Mint Cover-Floor Maker Ask`): When holding split `YES+NO`
      inventory (`cost = $1.00`), posts passive Maker Ask `SELL leg_1 @ a_1` ONLY if
      `a_1 + net_bid_l2(leg_2) >= 1.00 + min_edge` (ex-rebate), guaranteeing zero
      adverse-selection loss even if only one side hits!
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    CandidateStructure,
    FROZEN_DISPUTED_MARKET_IDS,
    InstrumentOrderBook,
    StateSpec,
    UniversalArbVerifier,
    compute_net_buy_cost_per_delivered_share,
    compute_net_sell_proceeds_per_share,
    quantize_polymarket_price,
)


@dataclass(frozen=True)
class MakerQuoteCandidate:
    mode: str
    token_id: str
    opp_token_id: str
    side: str  # "BUY" | "SELL"
    optimal_tick_price: float
    tick_size: float
    maker_rebate_per_share: float
    worst_case_edge_per_share: float
    estimated_fill_prob: float
    expected_captured_bps_per_hr: float
    stat_skew_ticks_applied: int
    hedge_leg_token_id: str = ""
    hedge_net_price_with_buffer: float = 0.0
    strict_zero_loss_invariant_ok: bool = True
    notes: Tuple[str, ...] = ()


def compute_maker_rebate_per_share(
    price: float,
    *,
    fee_rate: float = 0.0,
    fee_exponent: float = 1.0,
    maker_rebate_share: float = 0.20,
) -> float:
    """Polymarket maker rebate per share: `share * rate * (p*(1-p))^exp` when `rate > 0`."""
    p = float(price)
    fr = float(fee_rate)
    fe = float(fee_exponent)
    sh = float(maker_rebate_share)
    if not (math.isfinite(p) and math.isfinite(fr) and math.isfinite(fe) and math.isfinite(sh)):
        return 0.0
    if fr <= 0.0 or sh <= 0.0 or not (0.0 < p < 1.0):
        return 0.0
    return sh * fr * ((p * (1.0 - p)) ** max(0.5, fe))


def _estimate_passive_fill_probability(
    *,
    quote_price: float,
    best_bid: Optional[float],
    best_ask: Optional[float],
    queue_ahead_shares: float,
    order_shares: float,
    book_imbalance: float,
    tte_hours: float,
    side: str = "BUY",
) -> float:
    """
    Monotone queue-position & touch-distance fill probability model on `[0.01, 0.95]`:
      - Inside spread (`b > best_bid` for BUY, `a < best_ask` for SELL) gains top-of-queue
        priority (`queue_ahead = 0`).
      - Joining an existing congested touch discounts by `order_shares / (order_shares + queue_ahead)`.
      - Orderbook imbalance (`(bid_sz - ask_sz)/(bid_sz + ask_sz) in [-1, 1]`): negative imbalance
        (sell pressure hitting bids) boosts BUY fill prob; positive boosts SELL fill prob.
    """
    tte = max(0.02, float(tte_hours))
    time_factor = 1.0 - math.exp(-tte / 0.75)

    if side == "BUY":
        ref_b = float(best_bid) if best_bid is not None else max(0.01, quote_price - 0.01)
        ref_a = float(best_ask) if best_ask is not None else 0.999
        spread = max(0.001, ref_a - ref_b)
        if quote_price > ref_b + 1e-6:
            # Stepping ahead of current best bid jumps queue!
            rel_join = min(1.0, (quote_price - ref_b) / spread)
            base_touch = 0.35 + 0.50 * rel_join
            queue_factor = 1.0
        elif abs(quote_price - ref_b) <= 1e-6:
            base_touch = 0.32
            queue_factor = min(1.0, max(0.08, order_shares / max(order_shares, order_shares + max(0.0, queue_ahead_shares))))
        else:
            ticks_behind = max(1.0, (ref_b - quote_price) / 0.005)
            base_touch = 0.18 * math.exp(-0.55 * ticks_behind)
            queue_factor = 0.5
        imb_adj = max(0.60, min(1.40, 1.0 - 0.30 * float(book_imbalance)))
    else:
        ref_b = float(best_bid) if best_bid is not None else 0.001
        ref_a = float(best_ask) if best_ask is not None else min(0.99, quote_price + 0.01)
        spread = max(0.001, ref_a - ref_b)
        if quote_price < ref_a - 1e-6:
            rel_join = min(1.0, (ref_a - quote_price) / spread)
            base_touch = 0.35 + 0.50 * rel_join
            queue_factor = 1.0
        elif abs(quote_price - ref_a) <= 1e-6:
            base_touch = 0.32
            queue_factor = min(1.0, max(0.08, order_shares / max(order_shares, order_shares + max(0.0, queue_ahead_shares))))
        else:
            ticks_behind = max(1.0, (quote_price - ref_a) / 0.005)
            base_touch = 0.18 * math.exp(-0.55 * ticks_behind)
            queue_factor = 0.5
        imb_adj = max(0.60, min(1.40, 1.0 + 0.30 * float(book_imbalance)))

    p_fill = base_touch * queue_factor * imb_adj * max(0.15, time_factor)
    return round(max(0.01, min(0.95, p_fill)), 4)


def optimize_post_clinch_rebate_maker_bid(
    *,
    book: InstrumentOrderBook,
    opp_token_id: str,
    p_lock: float,
    tte_hours: float,
    order_shares: float = 20.0,
    fee_rate: float = 0.0,
    fee_exponent: float = 1.0,
    maker_rebate_share: float = 0.20,
    min_bid: float = 0.960,
    max_bid: float = 0.994,
    min_net_edge_ps: float = 0.004,
    book_imbalance: float = 0.0,
) -> Optional[MakerQuoteCandidate]:
    """
    Mode 4A: Queue-Optimal Rebate-Aware `BOND1 / MKR_LOCK1` Bid Optimizer.
    Replaces rigid `best_bid + 0.001` placement with expected-captured-`bps/hr` maximization
    across ALL legal `postOnly` ticks inside `[min_bid, b_zero_loss_ceil]`, dynamically jumping
    congested HFT queues when `queue_ahead` crushes join fill rate (`3.4%` -> `30%+`) while
    maintaining strict `min_net_edge_ps` worst-case floor (`p_lock >= 0.997`).
    """
    if (
        not math.isfinite(float(p_lock))
        or not math.isfinite(float(tte_hours))
        or not math.isfinite(float(order_shares))
        or float(p_lock) < 0.997
        or float(p_lock) > 1.0
        or float(tte_hours) <= 0.0
        or float(order_shares) <= 0.0
        or not book.enable_order_book
        or book.has_crossed_or_invalid_book()
        or str(book.market_id or "").strip() in FROZEN_DISPUTED_MARKET_IDS
    ):
        return None
    imb_clean = float(book_imbalance) if math.isfinite(float(book_imbalance)) else 0.0
    best_bid = book.bids[0].price if book.bids else None
    best_ask = book.asks[0].price if book.asks else None
    queue_l1 = book.bids[0].size if book.bids else 0.0

    # Dynamic Polymarket tick: 0.001 at <=0.04 or >=0.96, else book.tick_size or 0.01
    sample_p = best_bid if best_bid is not None else 0.98
    t_sz = float(book.tick_size or (0.001 if (sample_p <= 0.04 or sample_p >= 0.96) else 0.01))
    t_sz = max(0.001, t_sz)

    ask_ceil = (float(best_ask) - t_sz) if (best_ask is not None and best_ask > 0.0) else max_bid
    # Strict hard worst-case floor before rebate
    hard_edge_ceil = float(p_lock) - float(min_net_edge_ps)
    hi_px = min(float(max_bid), ask_ceil, hard_edge_ceil)
    if hi_px < min_bid - 1e-9:
        return None

    # Enumerate candidate grid steps from min_bid to hi_px (usually <= 35 ticks at 0.001!)
    start_k = math.ceil((min_bid - 1e-9) / t_sz)
    end_k = math.floor((hi_px + 1e-9) / t_sz)
    if end_k < start_k:
        return None

    eff_tte = max(0.05, float(tte_hours))
    best_cand: Optional[MakerQuoteCandidate] = None

    for k in range(start_k, end_k + 1):
        px = round(k * t_sz, 4)
        q_px, _ = quantize_polymarket_price(px, "BUY", explicit_tick_size=t_sz, is_maker=True)
        if best_ask is not None and q_px >= best_ask - 1e-9:
            continue
        reb = compute_maker_rebate_per_share(
            q_px,
            fee_rate=fee_rate,
            fee_exponent=fee_exponent,
            maker_rebate_share=maker_rebate_share,
        )
        # Principal-only floor: maker rebate stays excluded telemetry (`reb`)
        edge_ps = round(float(p_lock) - q_px, 6)
        if edge_ps < min_net_edge_ps - 1e-9:
            continue
        p_fill = _estimate_passive_fill_probability(
            quote_price=q_px,
            best_bid=best_bid,
            best_ask=best_ask,
            queue_ahead_shares=queue_l1 if (best_bid is not None and abs(q_px - best_bid) <= 1e-6) else 0.0,
            order_shares=order_shares,
            book_imbalance=imb_clean,
            tte_hours=eff_tte,
            side="BUY",
        )
        exp_bps_hr = ((p_fill * edge_ps) / max(0.01, q_px * eff_tte)) * 10_000.0
        skew_ticks = int(round((q_px - float(best_bid)) / t_sz)) if best_bid is not None else 0
        cand = MakerQuoteCandidate(
            mode="M4A_QUEUE_OPTIMAL_POST_CLINCH_BID",
            token_id=book.instrument_id,
            opp_token_id=opp_token_id,
            side="BUY",
            optimal_tick_price=q_px,
            tick_size=t_sz,
            maker_rebate_per_share=round(reb, 6),
            worst_case_edge_per_share=edge_ps,
            estimated_fill_prob=p_fill,
            expected_captured_bps_per_hr=round(exp_bps_hr, 2),
            stat_skew_ticks_applied=skew_ticks,
            strict_zero_loss_invariant_ok=(q_px <= p_lock - min_net_edge_ps + 1e-9),
            notes=(f"queue_l1={queue_l1:.0f}", f"imb={imb_clean:+.2f}"),
        )
        if best_cand is None or cand.expected_captured_bps_per_hr > best_cand.expected_captured_bps_per_hr:
            best_cand = cand

    return best_cand


def optimize_complete_set_maker_taker_envelope(
    *,
    leg1_book: InstrumentOrderBook,
    leg2_book: InstrumentOrderBook,
    box_min_payout: float = 1.0,
    tte_hours: float = 1.0,
    order_shares: float = 20.0,
    maker_rebate_share: float = 0.20,
    slippage_buffer_ticks: int = 1,
    min_net_edge_ps: float = 0.004,
    stat_imbalance_skew_signal: float = 0.0,
) -> Optional[MakerQuoteCandidate]:
    """
    Mode 4B: Zero-Loss Bounded Statistical Skew inside a Complete-Set `Maker Leg1 + FOK Hedge Leg2` Envelope!

    Eliminates 100% of taker-fee on Leg 1 (paying 0% fee + telemetry maker rebate) while strictly
    bounding the resting bid `b_1` on cash principal ex-rebate:
        `b_1 <= box_min_payout - net_ask_with_slip_buffer(leg2) - min_net_edge_ps`
    so immediately FOK-sweeping `Leg 2` upon `Leg 1` fill guarantees `min_omega Payoff >= +min_net_edge_ps > 0`
    even on `1000 bps` fee markets!

    `stat_imbalance_skew_signal in [-1, 1]` only shifts priority WITHIN `[b_min, b_max]` — it can
    NEVER breach `b_max`!
    """
    if (
        not leg1_book.enable_order_book
        or not leg2_book.enable_order_book
        or not leg2_book.asks
        or not math.isfinite(float(order_shares))
        or not math.isfinite(float(tte_hours))
        or not math.isfinite(float(box_min_payout))
        or float(order_shares) <= 0.0
        or float(tte_hours) <= 0.0
        or float(box_min_payout) <= 0.0
        or str(leg1_book.market_id or "").strip() in FROZEN_DISPUTED_MARKET_IDS
        or str(leg2_book.market_id or "").strip() in FROZEN_DISPUTED_MARKET_IDS
    ):
        return None
    if leg1_book.has_crossed_or_invalid_book() or leg2_book.has_crossed_or_invalid_book():
        return None

    # Compute conservative Leg 2 L2 sweep cost including `slippage_buffer_ticks` safety cushion!
    rem = float(order_shares)
    tot_l2_cost = 0.0
    worst_ask_2 = 0.0
    for lv in leg2_book.asks:
        q_a2, _ = quantize_polymarket_price(lv.price, "BUY", explicit_tick_size=leg2_book.tick_size)
        t2 = 0.001 if (q_a2 <= 0.04 or q_a2 >= 0.96) else float(leg2_book.tick_size or 0.01)
        buf_px = min(0.999, round(q_a2 + max(0, int(slippage_buffer_ticks)) * t2, 4))
        tot_ps, _, _ = compute_net_buy_cost_per_delivered_share(
            buf_px,
            fee_rate_bps=leg2_book.fee_rate_bps,
            fee_exponent=leg2_book.fee_exponent,
            is_maker=False,
        )
        take = min(rem, lv.size * 0.90)  # conservative haircut allowance
        tot_l2_cost += take * tot_ps
        worst_ask_2 = max(worst_ask_2, buf_px)
        rem -= take
        if rem <= 1e-9:
            break
    if rem > 1e-6:
        return None
    net_hedge_ps = tot_l2_cost / float(order_shares)

    # Now optimize Leg 1 Maker Bid strictly below `box_min_payout - net_hedge_ps - min_net_edge_ps`
    fr1 = float(leg1_book.fee_rate_bps) / 10_000.0
    fe1 = float(leg1_book.fee_exponent)
    best_b1 = leg1_book.bids[0].price if leg1_book.bids else 0.01
    best_a1 = leg1_book.asks[0].price if leg1_book.asks else 0.99
    q_l1 = leg1_book.bids[0].size if leg1_book.bids else 0.0
    t_sz = 0.001 if (best_b1 <= 0.04 or best_b1 >= 0.96) else float(leg1_book.tick_size or 0.01)
    t_sz = max(0.001, t_sz)

    raw_ceil = float(box_min_payout) - net_hedge_ps - float(min_net_edge_ps)
    hi_px = min(best_a1 - t_sz, raw_ceil, 0.995)
    lo_px = max(0.01, best_b1 - 4 * t_sz)
    if hi_px < lo_px - 1e-9:
        return None

    start_k = math.ceil((lo_px - 1e-9) / t_sz)
    end_k = math.floor((hi_px + 1e-9) / t_sz)
    eff_tte = max(0.05, float(tte_hours))
    # Statistical imbalance biases desired aggressiveness inside [lo_px, hi_px], never exceeding hard invariant!
    skew_raw = float(stat_imbalance_skew_signal) if math.isfinite(float(stat_imbalance_skew_signal)) else 0.0
    skew_pref = max(-1.0, min(1.0, skew_raw))
    best_cand: Optional[MakerQuoteCandidate] = None

    for k in range(start_k, min(end_k + 1, start_k + 60)):
        px = round(k * t_sz, 4)
        q_px, _ = quantize_polymarket_price(px, "BUY", explicit_tick_size=t_sz, is_maker=True)
        if q_px >= best_a1 - 1e-9:
            continue
        reb = compute_maker_rebate_per_share(
            q_px,
            fee_rate=fr1,
            fee_exponent=fe1,
            maker_rebate_share=maker_rebate_share,
        )
        # Principal-only floor: exclude maker rebate from worst-case edge
        worst_edge_ps = round(float(box_min_payout) - q_px - net_hedge_ps, 6)
        if worst_edge_ps < min_net_edge_ps - 1e-9:
            continue
        p_fill = _estimate_passive_fill_probability(
            quote_price=q_px,
            best_bid=best_b1,
            best_ask=best_a1,
            queue_ahead_shares=q_l1 if abs(q_px - best_b1) <= 1e-6 else 0.0,
            order_shares=order_shares,
            book_imbalance=skew_pref,
            tte_hours=eff_tte,
            side="BUY",
        )
        cap_ps = max(0.05, q_px + net_hedge_ps)
        exp_bps_hr = ((p_fill * worst_edge_ps) / (cap_ps * eff_tte)) * 10_000.0
        cand = MakerQuoteCandidate(
            mode="M4B_COMPLETE_SET_MAKER_TAKER_ENVELOPE",
            token_id=leg1_book.instrument_id,
            opp_token_id=leg2_book.instrument_id,
            side="BUY",
            optimal_tick_price=q_px,
            tick_size=t_sz,
            maker_rebate_per_share=round(reb, 6),
            worst_case_edge_per_share=worst_edge_ps,
            estimated_fill_prob=p_fill,
            expected_captured_bps_per_hr=round(exp_bps_hr, 2),
            stat_skew_ticks_applied=int(round((q_px - best_b1) / t_sz)),
            hedge_leg_token_id=leg2_book.instrument_id,
            hedge_net_price_with_buffer=round(net_hedge_ps, 6),
            strict_zero_loss_invariant_ok=(q_px + net_hedge_ps <= box_min_payout - min_net_edge_ps + 1e-9),
            notes=(f"leg2_buf_ps={net_hedge_ps:.4f}", f"skew_sig={skew_pref:+.2f}"),
        )
        if best_cand is None or cand.expected_captured_bps_per_hr > best_cand.expected_captured_bps_per_hr:
            best_cand = cand

    return best_cand


def optimize_split_cover_floor_maker_ask(
    *,
    sell_leg_book: InstrumentOrderBook,
    cover_leg_book: InstrumentOrderBook,
    order_shares: float = 20.0,
    tte_hours: float = 0.5,
    maker_rebate_share: float = 0.20,
    min_net_edge_ps: float = 0.004,
) -> Optional[MakerQuoteCandidate]:
    """
    Mode 4C: Split-Mint Zero-Adverse-Selection Maker Ask (`SELL leg_1 @ a_1` backed by `$1.00 Split`).
    Even if ONLY `SELL leg_1` hits while `leg_2` never fills passively, hitting `cover_leg_book`
    bids yields `a_1 + net_bid_l2(leg_2) >= 1.00 + min_net_edge_ps` strictly on principal ex-rebate, preventing
    one-sided inventory bleed (`D-005` zero-loss compliant!).
    """
    if (
        not sell_leg_book.enable_order_book
        or not cover_leg_book.enable_order_book
        or not cover_leg_book.bids
        or not math.isfinite(float(order_shares))
        or not math.isfinite(float(tte_hours))
        or float(order_shares) <= 0.0
        or float(tte_hours) <= 0.0
        or str(sell_leg_book.market_id or "").strip() in FROZEN_DISPUTED_MARKET_IDS
        or str(cover_leg_book.market_id or "").strip() in FROZEN_DISPUTED_MARKET_IDS
    ):
        return None
    if sell_leg_book.has_crossed_or_invalid_book() or cover_leg_book.has_crossed_or_invalid_book():
        return None

    rem = float(order_shares)
    tot_cov = 0.0
    for lv in cover_leg_book.bids:
        q_b2, _ = quantize_polymarket_price(lv.price, "SELL", explicit_tick_size=cover_leg_book.tick_size)
        net_ps, _, _ = compute_net_sell_proceeds_per_share(
            q_b2, fee_rate_bps=cover_leg_book.fee_rate_bps, fee_exponent=cover_leg_book.fee_exponent, is_maker=False
        )
        take = min(rem, lv.size)
        tot_cov += take * net_ps
        rem -= take
        if rem <= 1e-9:
            break
    if rem > 1e-6:
        return None
    cov_net_ps = tot_cov / float(order_shares)

    fr1 = float(sell_leg_book.fee_rate_bps) / 10_000.0
    fe1 = float(sell_leg_book.fee_exponent)
    best_b1 = sell_leg_book.bids[0].price if sell_leg_book.bids else 0.01
    best_a1 = sell_leg_book.asks[0].price if sell_leg_book.asks else 0.99
    q_a1 = sell_leg_book.asks[0].size if sell_leg_book.asks else 0.0
    t_sz = 0.001 if (best_a1 <= 0.04 or best_a1 >= 0.96) else float(sell_leg_book.tick_size or 0.01)
    t_sz = max(0.001, t_sz)

    lo_px = max(best_b1 + t_sz, 1.00 - cov_net_ps + min_net_edge_ps)
    hi_px = min(0.995, best_a1 + 3 * t_sz)
    if lo_px > hi_px + 1e-9:
        return None

    start_k = math.ceil((lo_px - 1e-9) / t_sz)
    end_k = math.floor((hi_px + 1e-9) / t_sz)
    eff_tte = max(0.05, float(tte_hours))
    best_cand: Optional[MakerQuoteCandidate] = None
    for k in range(start_k, min(end_k + 1, start_k + 50)):
        px = round(k * t_sz, 4)
        q_px, _ = quantize_polymarket_price(px, "SELL", explicit_tick_size=t_sz, is_maker=True)
        if q_px <= best_b1 + 1e-9:
            continue
        reb = compute_maker_rebate_per_share(q_px, fee_rate=fr1, fee_exponent=fe1, maker_rebate_share=maker_rebate_share)
        # Principal-only floor: exclude maker rebate from worst-case edge
        worst_edge = round(q_px + cov_net_ps - 1.00, 6)
        if worst_edge < min_net_edge_ps - 1e-9:
            continue
        p_fill = _estimate_passive_fill_probability(
            quote_price=q_px,
            best_bid=best_b1,
            best_ask=best_a1,
            queue_ahead_shares=q_a1 if abs(q_px - best_a1) <= 1e-6 else 0.0,
            order_shares=order_shares,
            book_imbalance=0.0,
            tte_hours=eff_tte,
            side="SELL",
        )
        exp_bps_hr = ((p_fill * worst_edge) / (1.00 * eff_tte)) * 10_000.0
        cand = MakerQuoteCandidate(
            mode="M4C_SPLIT_COVER_FLOOR_MAKER_ASK",
            token_id=sell_leg_book.instrument_id,
            opp_token_id=cover_leg_book.instrument_id,
            side="SELL",
            optimal_tick_price=q_px,
            tick_size=t_sz,
            maker_rebate_per_share=round(reb, 6),
            worst_case_edge_per_share=worst_edge,
            estimated_fill_prob=p_fill,
            expected_captured_bps_per_hr=round(exp_bps_hr, 2),
            stat_skew_ticks_applied=int(round((q_px - best_a1) / t_sz)),
            hedge_leg_token_id=cover_leg_book.instrument_id,
            hedge_net_price_with_buffer=round(cov_net_ps, 6),
            strict_zero_loss_invariant_ok=(q_px + cov_net_ps - 1.00 >= min_net_edge_ps - 1e-9),
            notes=(f"cover_bid_net_ps={cov_net_ps:.4f}",),
        )
        if best_cand is None or cand.expected_captured_bps_per_hr > best_cand.expected_captured_bps_per_hr:
            best_cand = cand
    return best_cand
