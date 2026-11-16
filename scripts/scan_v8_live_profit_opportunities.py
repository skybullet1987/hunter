#!/usr/bin/env python3
"""
DOMINUS v8.0 — Live Public Polymarket Empirical Opportunity Scanner
(`scripts/scan_v8_live_profit_opportunities.py`).

Queries read-only public Polymarket endpoints (`gamma-api.polymarket.com`, `clob.polymarket.com`)
or a deterministic `--offline-fixture` JSON to empirically measure live opportunity counts,
executable net `bps/hr`, worst-case loss floors, and `$49.12` / `$150` / `$500` NAV yields
across all 6 `v8` engines (`SYNTH_SPLIT_ROUTER`, `LP_REWARD_ARB`, `OVERROUND_SPLIT_ARB`,
`V8_STRUCTURAL_SCAN`, `QUEUE_JUMP_HTM_OPTIMIZER`, `NR_CLINCH_CONVERT_RECYCLER`).

Safety invariants (`AGENTS.md`):
  - Read-only `PUBLIC_REST` only (`0` credentials, `0` order placement).
  - Enforces `D-001` non-interference on frozen `KMIA` markets (`6707502`, `6707503`) & disputed markets.
  - Swapless-host safe (`< 40 MiB` RSS; bounded batch sizes).
  - Writes strictly to stdout unless `--output <path>` is explicitly supplied.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec
from src.polymarket_research.full_universe_discovery import PersistentJsonHttpClient
from src.polymarket_research.v8_profit_maximization_engines import (
    LIVE_RECONCILED_NAV_USD,
    VM_DAILY_COST_USD,
    VM_HOURLY_COST_USD,
    V8MarketDescriptor,
    V8NegRiskOutcomeInput,
    V8NormalizedBook,
    check_v8_market_safety_guard,
    classify_temporal_monotonicity_mode,
    compute_v2_haircut_asymmetry_savings_per_share,
    compute_v8_reconciled_concentration_cap_usd,
    compute_vm_hurdle_bps_per_hr,
    evaluate_binary_flash_split_overround,
    evaluate_binary_synth_acquisition_route,
    evaluate_closed_negrisk_convert_acquisition,
    evaluate_closed_negrisk_flash_overround,
    evaluate_lp_reward_and_rebate_market,
    evaluate_negrisk_post_clinch_convert_recycler,
    evaluate_open_carry_0999_instant_recycle,
    normalize_l2_book,
    optimize_post_clinch_queue_jump_and_recycle,
    scan_event_v8_structural_boxes,
    serialize_v8_object,
    verify_closed_intact_negrisk_slate,
)

_HEX64_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_CRYPTO_ASSET_RE = re.compile(r"\b(bitcoin|btc|ethereum|eth|solana|sol|xrp|dogecoin|doge|gold|xau|silver|xag)\b", re.IGNORECASE)
_ASSET_CANON = {
    "bitcoin": "BTC", "btc": "BTC",
    "ethereum": "ETH", "eth": "ETH",
    "solana": "SOL", "sol": "SOL",
    "xrp": "XRP",
    "dogecoin": "DOGE", "doge": "DOGE",
    "gold": "XAU", "xau": "XAU",
    "silver": "XAG", "xag": "XAG",
}


def _parse_json_list(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, str) and val.strip().startswith("["):
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def _parse_iso_ts(val: Any) -> Optional[float]:
    if not val:
        return None
    s = str(val).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def _infer_asset_oracle_horizon(market: Mapping[str, Any], event: Mapping[str, Any]) -> Tuple[str, str, str]:
    q = f"{event.get('title') or ''} {market.get('question') or ''}"
    slug = f"{event.get('slug') or ''} {market.get('slug') or ''}".lower()
    desc = str(market.get("description") or event.get("description") or "").lower()

    m_sym = _CRYPTO_ASSET_RE.search(q)
    sym = _ASSET_CANON.get(m_sym.group(1).lower(), "") if m_sym else ""

    hz = ""
    if "5m" in slug or "5-minute" in slug or "5 minute" in q.lower():
        hz = "5m"
    elif "15m" in slug or "15-minute" in slug or "15 minute" in q.lower():
        hz = "15m"
    elif "4h" in slug or "4-hour" in slug or "4 hour" in q.lower():
        hz = "4h"
    elif "hourly" in slug or "1h" in slug or ("up or down" in q.lower() and "am et" in q.lower() and "-" not in q.lower()):
        hz = "1h"

    if "data.chain.link" in desc or "chainlink" in desc:
        ora = "chainlink_forex" if sym in {"XAU", "XAG"} else "chainlink_twap_60s"
    elif "binance" in desc:
        ora = "binance_spot_candle"
    elif sym and hz == "1h" and sym not in {"XAU", "XAG"}:
        ora = "binance_spot_candle"
    elif sym and hz in {"5m", "15m", "4h"}:
        ora = "chainlink_forex" if sym in {"XAU", "XAG"} else "chainlink_twap_60s"
    else:
        ora = "polymarket_uma"
    return sym, ora, hz


def fetch_live_polymarket_universe(
    client: PersistentJsonHttpClient,
    *,
    max_events: int = 400,
) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], Dict[str, Any]]:
    """
    Fetches:
      1. High-volume active events (`order=volume24hr`),
      2. Newest fast-turnover active events (`order=id`, capturing `5m/15m/4h` crypto/metals & live sports),
      3. Recently-closed `umaResolutionStatus == "proposed"` / clinched markets (`active=true` + recent events),
      4. Active CLOB liquidity reward configurations (`/rewards/markets/current`),
      5. Batched L2 orderbooks (`POST /books` in chunks of `<= 400` token IDs).
    """
    t0 = time.monotonic()
    seen_event_ids: set[str] = set()
    events: List[Dict[str, Any]] = []

    half = max(50, max_events // 2)
    # 1. High-volume events
    for offset in range(0, half, 100):
        lim = min(100, half - offset)
        url = f"https://gamma-api.polymarket.com/events?active=true&closed=false&limit={lim}&offset={offset}&order=volume24hr&ascending=false"
        st, batch = client.request_json("GET", url)
        if st != 200 or not isinstance(batch, list) or not batch:
            break
        for ev in batch:
            eid = str(ev.get("id") or "")
            if eid and eid not in seen_event_ids:
                seen_event_ids.add(eid)
                events.append(ev)

    # 2. Newest rolling short-horizon events (`order=id`)
    rem = max(50, max_events - len(events))
    for offset in range(0, rem + 100, 100):
        if len(events) >= max_events:
            break
        url = f"https://gamma-api.polymarket.com/events?active=true&closed=false&limit=100&offset={offset}&order=id&ascending=false"
        st, batch = client.request_json("GET", url)
        if st != 200 or not isinstance(batch, list) or not batch:
            break
        for ev in batch:
            eid = str(ev.get("id") or "")
            if eid and eid not in seen_event_ids:
                seen_event_ids.add(eid)
                events.append(ev)
                if len(events) >= max_events:
                    break

    # 3. Fetch active LP reward pool configurations (`/rewards/markets/current`)
    rewards_by_cond: Dict[str, Dict[str, Any]] = {}
    cursor = ""
    for _ in range(8):
        r_url = "https://clob.polymarket.com/rewards/markets/current"
        if cursor:
            r_url += f"?next_cursor={cursor}"
        try:
            st_r, r_resp = client.request_json("GET", r_url)
        except Exception:
            break
        if st_r != 200 or not isinstance(r_resp, Mapping):
            break
        rows = r_resp.get("data") or []
        if not isinstance(rows, list) or not rows:
            break
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            cid = str(row.get("condition_id") or "").strip().lower()
            if cid:
                rewards_by_cond[cid] = dict(row)
        nxt = str(r_resp.get("next_cursor") or "").strip()
        if not nxt or nxt == "LTE=" or nxt == cursor:
            break
        cursor = nxt

    # 4. Collect token IDs across open markets (prioritizing intact events up to 6,400 tokens, <40 MiB RSS)
    token_ids: List[str] = []
    seen_tokens: set[str] = set()
    for ev in events:
        ev_tokens: List[str] = []
        for m in ev.get("markets") or ():
            if not isinstance(m, Mapping) or m.get("closed") or m.get("archived"):
                continue
            if m.get("enableOrderBook") is False:
                continue
            tids = _parse_json_list(m.get("clobTokenIds"))
            if len(tids) < 2:
                continue
            ev_tokens.extend((str(tids[0]), str(tids[1])))
        if len(token_ids) + len(ev_tokens) > 6400 and len(token_ids) >= 2000:
            continue
        for tid in ev_tokens:
            if tid and tid not in seen_tokens:
                seen_tokens.add(tid)
                token_ids.append(tid)

    books_by_token: Dict[str, Dict[str, Any]] = {}
    chunk_sz = 450
    for idx in range(0, len(token_ids), chunk_sz):
        chunk = token_ids[idx : idx + chunk_sz]
        payload = [{"token_id": t} for t in chunk]
        try:
            st_b, resp = client.request_json("POST", "https://clob.polymarket.com/books", json_body=payload)
        except Exception:
            continue
        if st_b == 200 and isinstance(resp, list):
            for bk in resp:
                if isinstance(bk, Mapping):
                    aid = str(bk.get("asset_id") or "")
                    if aid:
                        books_by_token[aid] = dict(bk)

    fetch_meta = {
        "events_fetched": len(events),
        "tokens_requested": len(token_ids),
        "books_received": len(books_by_token),
        "reward_configs_fetched": len(rewards_by_cond),
        "fetch_elapsed_sec": round(time.monotonic() - t0, 3),
    }
    return events, books_by_token, rewards_by_cond, fetch_meta


def analyze_v8_universe(
    *,
    events: Sequence[Mapping[str, Any]],
    books_by_token: Mapping[str, Mapping[str, Any]],
    rewards_by_cond: Mapping[str, Mapping[str, Any]],
    reconciled_nav_usd: float = 47.38,
    shares: float = 10.0,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """Runs all 6 deterministic `v8` engines over an event + L2 orderbook + rewards snapshot."""
    ts_now = float(now_ts if now_ts is not None else time.time())
    vm_hurdle_49 = compute_vm_hurdle_bps_per_hr(reconciled_nav_usd)
    box_cap_usd = compute_v8_reconciled_concentration_cap_usd(reconciled_nav_usd, is_two_leg_opposing_box=True)

    # Counters & top opportunity accumulators
    d001_blocked_count = 0
    binary_legs_evaluated = 0
    synth_beats_direct_count = 0
    synth_beats_fee_bearing_count = 0
    fee_bearing_legs_evaluated = 0
    top_binary_synth_quotes: List[Dict[str, Any]] = []

    # Group NegRisk outcomes strictly by explicit 64-hex `negRiskMarketID` (NEVER `event_id`)
    nr_groups_outcomes: Dict[str, List[V8NegRiskOutcomeInput]] = {}
    nr_groups_meta: Dict[str, Dict[str, Any]] = {}

    # Engine 2, 3, 4, 5, 6 accumulators
    lp_clinch_live_evals: List[Dict[str, Any]] = []
    lp_cover_floor_evals: List[Dict[str, Any]] = []
    lp_midbook_shadow_evals: List[Dict[str, Any]] = []
    holding_rewards_market_count = 0

    flash_overround_opps: List[Dict[str, Any]] = []
    nr_blocked_reasons: Dict[str, int] = {}

    structural_candidates: List[Dict[str, Any]] = []
    survival_reversal_traps_prevented = 0

    proposed_total = 0
    proposed_congested_0999 = 0
    proposed_early_dispute_blocked = 0
    unproposed_high_prob_vetoed_count = 0
    coarse_01_pre_flip_count = 0
    actionable_post_clinch_plans: List[Dict[str, Any]] = []
    open_carry_0999_recycle_examples: List[Dict[str, Any]] = []

    nr_convert_synth_quotes: List[Dict[str, Any]] = []
    nr_clinch_convert_plans: List[Dict[str, Any]] = []

    for ev in events:
        eid = str(ev.get("id") or "")
        ev_title = str(ev.get("title") or "")
        ev_nr = bool(ev.get("negRisk"))
        ev_nr_aug = bool(ev.get("negRiskAugmented"))
        ev_descriptors: List[V8MarketDescriptor] = []

        for m in ev.get("markets") or ():
            if not isinstance(m, Mapping):
                continue
            mid = str(m.get("id") or "")
            cid = str(m.get("conditionId") or "").strip()
            uma_st = str(m.get("umaResolutionStatus") or "").strip()
            if m.get("holdingRewardsEnabled"):
                holding_rewards_market_count += 1

            ok_safe, _ = check_v8_market_safety_guard(market_ids=(mid,), uma_statuses=(uma_st,))
            if not ok_safe:
                d001_blocked_count += 1
                continue

            # Track `negRiskMarketID` group completeness BEFORE skipping closed/unbooked markets!
            nr_mid = str(m.get("negRiskMarketID") or "").strip().lower()
            is_nr_mkt = bool(m.get("negRisk") or ev_nr or _HEX64_RE.match(nr_mid))
            if is_nr_mkt and nr_mid:
                meta = nr_groups_meta.setdefault(
                    nr_mid,
                    {
                        "event_id": eid,
                        "event_title": ev_title,
                        "event_end_ts": _parse_iso_ts(ev.get("endDate")),
                        "event_neg_risk": True,
                        "event_neg_risk_augmented": ev_nr_aug,
                        "total_markets_seen": 0,
                        "skipped_unresolved_siblings": 0,
                        "negrisk_fee_bips": 0,
                    },
                )
                meta["total_markets_seen"] += 1
                m_end_nr = _parse_iso_ts(m.get("endDate"))
                if m_end_nr is not None and (meta["event_end_ts"] is None or m_end_nr > meta["event_end_ts"]):
                    meta["event_end_ts"] = m_end_nr
                if bool(m.get("negRiskAugmented")) or bool(m.get("enableNegRiskOther")):
                    meta["event_neg_risk_augmented"] = True
                nr_fee = int(m.get("negRiskFeeBips") or 0)
                if nr_fee > meta["negrisk_fee_bips"]:
                    meta["negrisk_fee_bips"] = nr_fee

            tids = _parse_json_list(m.get("clobTokenIds"))
            if m.get("archived") or m.get("enableOrderBook") is False or len(tids) < 2:
                if is_nr_mkt and nr_mid and uma_st.lower() != "resolved":
                    nr_groups_meta[nr_mid]["skipped_unresolved_siblings"] += 1
                continue

            if m.get("closed"):
                # Resolved dead legs (`0/1` settled) vs unresolved halted sibling:
                out_px = _parse_json_list(m.get("outcomePrices"))
                settled_zero = (
                    uma_st.lower() == "resolved"
                    and len(out_px) >= 2
                    and float(out_px[0] or 0.0) <= 0.001
                    and float(out_px[1] or 0.0) >= 0.999
                )
                if is_nr_mkt and nr_mid and not settled_zero:
                    nr_groups_meta[nr_mid]["skipped_unresolved_siblings"] += 1
                continue

            y_tid, n_tid = str(tids[0]), str(tids[1])
            if y_tid not in books_by_token or n_tid not in books_by_token:
                if is_nr_mkt and nr_mid:
                    nr_groups_meta[nr_mid]["skipped_unresolved_siblings"] += 1
                continue

            raw_tk = m.get("orderPriceMinTickSize")
            tk_val = float(raw_tk) if raw_tk is not None and float(raw_tk or 0.0) > 0 else None
            min_ord = float(m.get("orderMinSize") or 5.0)
            y_book = normalize_l2_book(books_by_token[y_tid], token_id=y_tid, explicit_tick_size=tk_val, min_order_size=min_ord)
            n_book = normalize_l2_book(books_by_token[n_tid], token_id=n_tid, explicit_tick_size=tk_val, min_order_size=min_ord)
            fee_spec = FeeScheduleSpec.from_market(m)
            q_str = str(m.get("question") or "")
            end_ts = _parse_iso_ts(m.get("endDate") or ev.get("endDate"))

            # --- Engine 1A: Binary Synthetic Split-Sell vs Direct Ask ---
            for side_lbl, t_bk, o_bk in (("YES", y_book, n_book), ("NO", n_book, y_book)):
                rq = evaluate_binary_synth_acquisition_route(
                    market_id=mid,
                    target_side=side_lbl,
                    target_book=t_bk,
                    opp_book=o_bk,
                    fee_spec=fee_spec,
                    shares=shares,
                    uma_status=uma_st,
                )
                if rq.recommended_route == "UNFILLABLE":
                    continue
                binary_legs_evaluated += 1
                is_fee_mkt = bool(fee_spec.fees_enabled and fee_spec.rate > 0.0)
                if is_fee_mkt:
                    fee_bearing_legs_evaluated += 1
                if rq.recommended_route == "SYNTH_SPLIT_SELL":
                    synth_beats_direct_count += 1
                    if is_fee_mkt:
                        synth_beats_fee_bearing_count += 1
                    if rq.savings_bps >= 5.0:
                        top_binary_synth_quotes.append(
                            {
                                "market_id": mid,
                                "question": q_str[:90],
                                "side": side_lbl,
                                "direct_unit_cost": rq.direct_unit_cost,
                                "synth_split_unit_cost": rq.synth_split_unit_cost,
                                "savings_bps": rq.savings_bps,
                                "fee_category": fee_spec.fee_type,
                                "fee_rate": fee_spec.rate,
                            }
                        )

            # --- Engine 3A: Binary Flash-Split Overround ---
            bin_ovr = evaluate_binary_flash_split_overround(
                market_id=mid,
                condition_id=cid,
                yes_book=y_book,
                no_book=n_book,
                fee_spec=fee_spec,
                max_budget_usd=box_cap_usd,
                uma_status=uma_st,
            )
            if bin_ovr is not None:
                flash_overround_opps.append({**serialize_v8_object(bin_ovr), "question": q_str[:90]})

            # --- Engine 2: LP Liquidity Rewards + Holding Yield ---
            rw_row = rewards_by_cond.get(cid.lower())
            if rw_row is not None:
                rcfgs = rw_row.get("rewards_config") or []
                pool_day = sum(float(c.get("rate_per_day") or 0.0) for c in rcfgs if isinstance(c, Mapping))
                r_min_sz = float(rw_row.get("rewards_min_size") or m.get("rewardsMinSize") or 0.0)
                r_max_sp = float(rw_row.get("rewards_max_spread") or m.get("rewardsMaxSpread") or 0.0)
                if pool_day > 0.0 and r_min_sz > 0.0 and r_max_sp > 0.0:
                    # Check if market is post-clinch proposed (`p_lock == 1.0`) with elapsed event end
                    is_clinch = bool(
                        uma_st.lower() == "proposed"
                        and (end_ts is None or end_ts <= ts_now + 1800.0)
                        and ((y_book.best_bid or 0.0) >= 0.94 or (n_book.best_bid or 0.0) >= 0.94)
                    )
                    w_side = "YES" if (y_book.best_bid or 0.0) >= (n_book.best_bid or 0.0) else "NO"
                    if is_clinch:
                        # Evaluate with held BOND1/MKR_LOCK1 basis = 0.995 (`CLASS_A` zero-loss!)
                        ev_cl = evaluate_lp_reward_and_rebate_market(
                            market_id=mid,
                            condition_id=cid,
                            yes_book=y_book,
                            no_book=n_book,
                            fee_spec=fee_spec,
                            daily_pool_usd=pool_day,
                            rewards_min_size=r_min_sz,
                            rewards_max_spread_cents=r_max_sp,
                            holding_rewards_enabled=bool(m.get("holdingRewardsEnabled")),
                            is_post_clinch_locked=True,
                            clinched_winner_side=w_side,
                            held_winner_basis_px=0.995,
                            uma_status=uma_st,
                        )
                        if ev_cl is not None:
                            lp_clinch_live_evals.append({**serialize_v8_object(ev_cl), "question": q_str[:90]})

                    ev_lp = evaluate_lp_reward_and_rebate_market(
                        market_id=mid,
                        condition_id=cid,
                        yes_book=y_book,
                        no_book=n_book,
                        fee_spec=fee_spec,
                        daily_pool_usd=pool_day,
                        rewards_min_size=r_min_sz,
                        rewards_max_spread_cents=r_max_sp,
                        holding_rewards_enabled=bool(m.get("holdingRewardsEnabled")),
                        is_post_clinch_locked=False,
                        uma_status=uma_st,
                    )
                    if ev_lp is not None:
                        rec = {**serialize_v8_object(ev_lp), "question": q_str[:90]}
                        if ev_lp.mode == "LP_2A_COVER_FLOOR_COMPLETE_SET":
                            lp_cover_floor_evals.append(rec)
                        else:
                            lp_midbook_shadow_evals.append(rec)

            # --- Engine 5: Post-Clinch Queue-Jump, Pre-Tick-Flip & `0.999` HTM Cash Recycler ---
            # CRITICAL D-005 INVARIANT: On public Gamma REST (without an authenticated live scoreboard/oracle clinch feed),
            # NEVER infer `deterministic_clinch_verified=True` from `endDate <= now` + `bid >= 0.99` alone (Gamma `endDate`
            # on live sports is often the kickoff/calendar day while 4Q is still live!). Require `umaResolutionStatus == "proposed"`.
            y_bb = y_book.best_bid or 0.0
            n_bb = n_book.best_bid or 0.0
            if uma_st.lower() == "proposed" or max(y_bb, n_bb) >= 0.985:
                w_side_5 = "YES" if y_bb >= n_bb else "NO"
                w_bk_5 = y_book if w_side_5 == "YES" else n_book
                if uma_st.lower() == "proposed":
                    proposed_total += 1
                plan5 = optimize_post_clinch_queue_jump_and_recycle(
                    market_id=mid,
                    winner_side=w_side_5,
                    winner_book=w_bk_5,
                    fee_spec=fee_spec,
                    now_ts=ts_now,
                    event_end_ts=end_ts,
                    uma_status=uma_st,
                    uma_remaining_hours=2.0,
                    deterministic_clinch_verified=False,
                    order_shares=7.0,
                    min_locked_edge_bps=20.0,
                    reconciled_nav_usd=reconciled_nav_usd,
                )
                if plan5.tick_regime == "COARSE_01_PRE_FLIP_WINDOW":
                    coarse_01_pre_flip_count += 1
                if plan5.veto_reason == "UNCLINCHED_MARKET_NOT_ELIGIBLE":
                    unproposed_high_prob_vetoed_count += 1
                elif plan5.veto_reason.startswith("CONGESTED_0999_WALL"):
                    proposed_congested_0999 += 1
                    # Also quantify open-carry 0.999 instant cash recycle for a held $0.992 position!
                    rec_c = evaluate_open_carry_0999_instant_recycle(
                        entry_cost_per_share=0.992,
                        shares=7.0,
                        winner_book=w_bk_5,
                        fee_spec=fee_spec,
                        remaining_uma_hours=2.0,
                        queued_next_opportunity_bps_per_hr=35.0,
                    )
                    if rec_c.get("should_recycle_now") and len(open_carry_0999_recycle_examples) < 10:
                        open_carry_0999_recycle_examples.append(
                            {"market_id": mid, "question": q_str[:85], "fee_category": fee_spec.fee_type, **rec_c}
                        )
                elif plan5.veto_reason == "EARLY_UMA_PROPOSAL_DISPUTE_HAZARD":
                    proposed_early_dispute_blocked += 1
                elif plan5.eligible:
                    actionable_post_clinch_plans.append({**serialize_v8_object(plan5), "question": q_str[:90]})

            # Collect descriptor for Engine 4 (`V8_STRUCTURAL_SCAN`)
            sym, ora, hz = _infer_asset_oracle_horizon(m, ev)
            t_mode, _ = classify_temporal_monotonicity_mode(q_str)
            if t_mode == "SURVIVAL_PERSISTENCE":
                survival_reversal_traps_prevented += 1

            raw_outs = _parse_json_list(m.get("outcomes"))
            parsed_outs = (
                (str(raw_outs[0]).strip(), str(raw_outs[1]).strip())
                if len(raw_outs) >= 2 and str(raw_outs[0]).strip() and str(raw_outs[1]).strip()
                else ("Yes", "No")
            )
            ev_descriptors.append(
                V8MarketDescriptor(
                    event_id=eid,
                    market_id=mid,
                    condition_id=cid,
                    question=q_str,
                    yes_book=y_book,
                    no_book=n_book,
                    fee_spec=fee_spec,
                    end_ts=end_ts,
                    uma_status=uma_st,
                    oracle_signature=ora,
                    asset_symbol=sym,
                    horizon=hz,
                    outcomes=parsed_outs,
                    neg_risk=is_nr_mkt,
                    cancel_rule=str(m.get("cancelRule") or m.get("cancel_rule") or ev.get("cancelRule") or "").strip(),
                    created_ts=_parse_iso_ts(m.get("createdAt") or m.get("startDate") or ev.get("createdAt")),
                )
            )

            # Collect NegRisk outcome for Engines 1B, 3B, 6
            if is_nr_mkt and _HEX64_RE.match(nr_mid):
                lbl = str(m.get("groupItemTitle") or q_str).strip()
                nr_groups_outcomes.setdefault(nr_mid, []).append(
                    V8NegRiskOutcomeInput(
                        market_id=mid,
                        condition_id=cid,
                        label=lbl,
                        yes_token_id=y_tid,
                        no_token_id=n_tid,
                        yes_book=y_book,
                        no_book=n_book,
                        fee_spec=fee_spec,
                        neg_risk_market_id=nr_mid,
                        neg_risk_augmented=bool(m.get("negRiskAugmented")),
                        enable_neg_risk_other=bool(m.get("enableNegRiskOther")),
                        is_placeholder=bool(re.match(r"^(?:person|player|candidate|team|option)\s+[a-z0-9]+$", lbl, re.IGNORECASE)),
                        is_other=bool(lbl.lower() in {"other", "others", "field", "none of the above", "any other"}),
                        is_closed=bool(m.get("closed")),
                        uma_status=uma_st,
                    )
                )

        # --- Engine 4: Event Structural Dominance Boxes (`V8_STRUCTURAL_SCAN`) ---
        if len(ev_descriptors) >= 2:
            cands = scan_event_v8_structural_boxes(
                ev_descriptors,
                shares=min(shares, 10.0),
                min_net_edge_per_share=-0.020,
                live_min_net_edge_per_share=0.004,
                reconciled_nav_usd=reconciled_nav_usd,
                now_ts=ts_now,
            )
            for c in cands:
                structural_candidates.append(
                    {
                        "event_id": c.event_id,
                        "event_title": ev_title[:85],
                        "structure_type": c.structure_type,
                        "leg_a": f"{c.leg_a_side}({c.leg_a_market_id})",
                        "leg_b": f"{c.leg_b_side}({c.leg_b_market_id})",
                        "implication_proof": c.implication_proof,
                        "direct_net_floor_ps": c.route_plan.direct_net_floor_per_share,
                        "routed_net_floor_ps": c.route_plan.routed_net_floor_per_share,
                        "route_savings_bps": c.route_plan.route_savings_bps,
                        "turned_sub_hurdle_into_positive": c.route_plan.turned_sub_hurdle_into_positive,
                        "live_eligible": c.route_plan.live_eligible,
                        "velocity_bps_per_hr": c.route_plan.velocity_bps_per_hr,
                        "block_reason": c.route_plan.block_reason,
                    }
                )

    # --- Evaluate all `negRiskMarketID` slates across Engines 1B, 3B, 6 ---
    intact_nr_slates = 0
    for nr_mid, outs in nr_groups_outcomes.items():
        meta = nr_groups_meta.get(nr_mid, {})
        skip_cnt = int(meta.get("skipped_unresolved_siblings") or 0)
        ev_aug = bool(meta.get("event_neg_risk_augmented"))
        nr_fee_bips = int(meta.get("negrisk_fee_bips") or 0)
        ev_title = str(meta.get("event_title") or "")

        ok_nr, rsn_nr = verify_closed_intact_negrisk_slate(
            outs,
            event_neg_risk=True,
            event_neg_risk_augmented=ev_aug,
            skipped_unresolved_sibling_count=skip_cnt,
        )
        if not ok_nr:
            bucket = rsn_nr.split(":")[0]
            nr_blocked_reasons[bucket] = nr_blocked_reasons.get(bucket, 0) + 1
            continue
        intact_nr_slates += 1

        # 1B: Closed NegRisk Convert Synth-YES vs Direct Ask
        c_quotes = evaluate_closed_negrisk_convert_acquisition(
            event_id=str(meta.get("event_id") or ""),
            outcomes=outs,
            event_neg_risk=True,
            event_neg_risk_augmented=False,
            skipped_unresolved_sibling_count=0,
            shares=shares,
            negrisk_fee_bips=nr_fee_bips,
            reconciled_nav_usd=reconciled_nav_usd,
        )
        for cq in c_quotes:
            if cq.savings_bps >= 5.0 or cq.instant_roundtrip_net_arb_per_share > 0:
                nr_convert_synth_quotes.append({**serialize_v8_object(cq), "event_title": ev_title[:85]})

        # 3B: Closed NegRisk Flash Overround (`NR3`) & Underround (`NR0`)
        nr_ovr = evaluate_closed_negrisk_flash_overround(
            event_id=str(meta.get("event_id") or ""),
            outcomes=outs,
            event_neg_risk=True,
            event_neg_risk_augmented=False,
            skipped_unresolved_sibling_count=0,
            max_budget_usd=box_cap_usd,
            negrisk_fee_bips=nr_fee_bips,
            reconciled_nav_usd=reconciled_nav_usd,
        )
        if nr_ovr is not None:
            flash_overround_opps.append({**serialize_v8_object(nr_ovr), "question": ev_title[:85]})

        # 6: Post-Clinch `N=3` Convert Recycler
        # CRITICAL D-005 INVARIANT: On public Gamma REST without an authenticated scoreboard/oracle clinch feed,
        # NEVER infer `deterministic_clinch_verified=True` from `best_bid >= 0.990` on an unproposed live match!
        # Require `uma_status == "proposed"` AND `best_bid >= 0.95` (early-proposal shield enforced inside engine).
        if len(outs) == 3:
            for cand_w in outs:
                if cand_w.uma_status.strip().lower() == "proposed" and (cand_w.yes_book.best_bid or 0.0) >= 0.95:
                    p6 = evaluate_negrisk_post_clinch_convert_recycler(
                        event_id=str(meta.get("event_id") or ""),
                        outcomes=outs,
                        clinched_winner_market_id=cand_w.market_id,
                        event_neg_risk=True,
                        event_neg_risk_augmented=False,
                        skipped_unresolved_sibling_count=0,
                        shares=min(shares, 6.0),
                        negrisk_fee_bips=nr_fee_bips,
                        reconciled_nav_usd=reconciled_nav_usd,
                        deterministic_clinch_verified=False,
                        now_ts=ts_now,
                        event_end_ts=meta.get("event_end_ts"),
                    )
                    if p6 is not None:
                        nr_clinch_convert_plans.append({**serialize_v8_object(p6), "event_title": ev_title[:85]})

    # Sort rankings
    top_binary_synth_quotes.sort(key=lambda r: r["savings_bps"], reverse=True)
    nr_convert_synth_quotes.sort(key=lambda r: (r["d007_live_eligible_at_nav"], r["savings_bps"]), reverse=True)
    lp_clinch_live_evals.sort(key=lambda r: r["velocity_bps_per_hr"], reverse=True)
    lp_cover_floor_evals.sort(key=lambda r: r["velocity_bps_per_hr"], reverse=True)
    lp_midbook_shadow_evals.sort(key=lambda r: r["yield_per_dollar_day"], reverse=True)
    structural_candidates.sort(key=lambda r: r["routed_net_floor_ps"], reverse=True)
    actionable_post_clinch_plans.sort(key=lambda r: r["expected_velocity_bps_per_hr"], reverse=True)

    # Closed-form V2 haircut asymmetry reference benchmarks (`p = 0.50`)
    asymmetry_benchmarks = {
        "crypto_15_min_r025_exp2_at_050_bps": round(
            compute_v2_haircut_asymmetry_savings_per_share(0.50, fee_rate=0.25, fee_exponent=2.0) * 10_000.0, 3
        ),
        "crypto_v2_r007_exp1_at_050_bps": round(
            compute_v2_haircut_asymmetry_savings_per_share(0.50, fee_rate=0.07, fee_exponent=1.0) * 10_000.0, 3
        ),
        "sports_v3_r005_exp1_at_050_bps": round(
            compute_v2_haircut_asymmetry_savings_per_share(0.50, fee_rate=0.05, fee_exponent=1.0) * 10_000.0, 3
        ),
        "politics_finance_r004_exp1_at_050_bps": round(
            compute_v2_haircut_asymmetry_savings_per_share(0.50, fee_rate=0.04, fee_exponent=1.0) * 10_000.0, 3
        ),
    }

    live_structural_pos = [c for c in structural_candidates if c["live_eligible"]]
    flipped_structural = [c for c in structural_candidates if c["turned_sub_hurdle_into_positive"]]
    nr_conv_n3_live = [c for c in nr_convert_synth_quotes if c["d007_live_eligible_at_nav"]]

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "baseline": {
            "reconciled_floor_nav_usd": reconciled_nav_usd,
            "live_tier": ("SCALE" if reconciled_nav_usd >= 250.0 else "SEED"),
            "single_event_15pct_cap_usd": compute_v8_reconciled_concentration_cap_usd(reconciled_nav_usd, is_two_leg_opposing_box=False),
            "two_leg_box_25pct_cap_usd": box_cap_usd,
            "vm_daily_cost_usd": VM_DAILY_COST_USD,
            "vm_hourly_cost_usd": VM_HOURLY_COST_USD,
            "vm_hurdle_bps_per_hr_at_nav": vm_hurdle_49,
            "vm_hurdle_bps_per_hr_at_49_nav": compute_vm_hurdle_bps_per_hr(49.12),
            "vm_hurdle_bps_per_hr_at_150_nav": compute_vm_hurdle_bps_per_hr(150.0),
            "vm_hurdle_bps_per_hr_at_264_live_nav": compute_vm_hurdle_bps_per_hr(LIVE_RECONCILED_NAV_USD),
            "vm_hurdle_bps_per_hr_at_500_nav": compute_vm_hurdle_bps_per_hr(500.0),
            "d001_frozen_or_disputed_markets_blocked": d001_blocked_count,
        },
        "engine_1_synth_split_router": {
            "binary_legs_evaluated": binary_legs_evaluated,
            "synth_split_beats_direct_count": synth_beats_direct_count,
            "synth_split_win_rate_pct": round(100.0 * synth_beats_direct_count / max(1, binary_legs_evaluated), 2),
            "fee_bearing_legs_evaluated": fee_bearing_legs_evaluated,
            "synth_split_beats_on_fee_bearing_count": synth_beats_fee_bearing_count,
            "synth_split_fee_bearing_win_rate_pct": round(
                100.0 * synth_beats_fee_bearing_count / max(1, fee_bearing_legs_evaluated), 2
            ),
            "v2_haircut_asymmetry_closed_form_bps": asymmetry_benchmarks,
            "intact_closed_negrisk_slates_verified": intact_nr_slates,
            "negrisk_convert_cheaper_yes_count": len(nr_convert_synth_quotes),
            "negrisk_convert_n3_d007_live_count": len(nr_conv_n3_live),
            "top_binary_synth_quotes": top_binary_synth_quotes[:12],
            "top_negrisk_convert_quotes": nr_convert_synth_quotes[:12],
        },
        "engine_2_lp_reward_arb": {
            "holding_rewards_4pct_markets_seen": holding_rewards_market_count,
            "live_class_a_post_clinch_tail_locks_count": len(lp_clinch_live_evals),
            "class_b_cover_floor_complete_set_count": len(lp_cover_floor_evals),
            "class_c_unhedged_midbook_shadow_count": len(lp_midbook_shadow_evals),
            "top_class_a_post_clinch_tail_locks": lp_clinch_live_evals[:8],
            "top_class_b_cover_floor_pools": lp_cover_floor_evals[:8],
            "top_class_c_shadow_midbook_pools": lp_midbook_shadow_evals[:10],
        },
        "engine_3_overround_split_arb": {
            "standing_overround_or_underround_count": len(flash_overround_opps),
            "negrisk_slates_blocked_by_safety_guard": nr_blocked_reasons,
            "opportunities": flash_overround_opps[:10],
        },
        "engine_4_v8_structural_scan": {
            "near_or_positive_boxes_count": len(structural_candidates),
            "live_positive_boxes_count": len(live_structural_pos),
            "boxes_flipped_positive_by_synth_router": len(flipped_structural),
            "survival_persistence_markets_protected": survival_reversal_traps_prevented,
            "top_structural_boxes": structural_candidates[:15],
        },
        "engine_5_queue_jump_htm_optimizer": {
            "uma_proposed_markets_scanned": proposed_total,
            "unproposed_985_plus_live_markets_vetoed": unproposed_high_prob_vetoed_count,
            "saturated_0999_walls_skipped": proposed_congested_0999,
            "early_uma_proposal_dispute_hazards_blocked": proposed_early_dispute_blocked,
            "coarse_01_pre_tick_flip_windows_caught": coarse_01_pre_flip_count,
            "actionable_post_clinch_entries_count": len(actionable_post_clinch_plans),
            "top_actionable_post_clinch_plans": actionable_post_clinch_plans[:12],
            "open_carry_0999_instant_recycle_examples": open_carry_0999_recycle_examples,
        },
        "engine_6_nr_clinch_convert_recycler": {
            "instant_n3_clinch_convert_count": len(nr_clinch_convert_plans),
            "plans": nr_clinch_convert_plans[:10],
        },
    }


def _resolve_default_reconciled_nav_usd(
    state_path: Path = REPO_ROOT / "data" / "polymarket" / "live_harvester_state.json",
    fallback_nav_usd: float = 47.38,
) -> float:
    """Reads live floor NAV (`min(reconciled_nav_usd, live_bankroll)`, never `total_account_equity`) when fresh."""
    nav = max(1.0, float(fallback_nav_usd))
    try:
        if state_path.exists() and (time.time() - float(state_path.stat().st_mtime)) <= 900.0:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(st, Mapping):
                vals: List[float] = []
                for key in ("reconciled_nav_usd", "live_bankroll"):
                    val = st.get(key)
                    if isinstance(val, (int, float)) and not isinstance(val, bool) and val == val and float(val) > 0.0:
                        vals.append(float(val))
                if vals:
                    return max(1.0, min(vals))
    except Exception:
        pass
    return nav


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="DOMINUS v8.0 Live Public Polymarket Opportunity Scanner")
    parser.add_argument("--max-events", type=int, default=450, help="Max active Gamma events to scan")
    parser.add_argument(
        "--reconciled-nav",
        type=float,
        default=None,
        help="Reconciled floor NAV in USD (defaults to live_harvester_state.json or $47.38 seed floor)",
    )
    parser.add_argument("--shares", type=float, default=15.0, help="Reference integer share clip")
    parser.add_argument("--offline-fixture", type=str, default="", help="Optional path to offline fixture JSON")
    parser.add_argument("--output", type=str, default="", help="Optional JSON output path (outside data/)")
    args = parser.parse_args(list(argv) if argv is not None else None)
    eff_nav = float(args.reconciled_nav) if args.reconciled_nav is not None else _resolve_default_reconciled_nav_usd()

    if args.offline_fixture:
        fx = json.loads(Path(args.offline_fixture).read_text(encoding="utf-8"))
        events = fx.get("events") or []
        books = fx.get("books_by_token") or {}
        rewards = fx.get("rewards_by_cond") or {}
        fetch_meta = {"mode": "offline_fixture", "events_fetched": len(events)}
        now_override = fx.get("now_ts")
    else:
        client = PersistentJsonHttpClient(timeout_sec=14.0)
        try:
            events, books, rewards, fetch_meta = fetch_live_polymarket_universe(
                client, max_events=max(20, int(args.max_events))
            )
        finally:
            close_fn = getattr(client, "close", None)
            if callable(close_fn):
                close_fn()
        now_override = None

    report = analyze_v8_universe(
        events=events,
        books_by_token=books,
        rewards_by_cond=rewards,
        reconciled_nav_usd=eff_nav,
        shares=float(args.shares),
        now_ts=float(now_override) if now_override is not None else None,
    )
    report["fetch_telemetry"] = fetch_meta

    rendered = json.dumps(report, indent=2, sort_keys=False)
    if args.output:
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_bytes((rendered + "\n").encode("utf-8"))
        print(f"Wrote v8 live scan report ({len(rendered)} bytes) -> {out_p}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
