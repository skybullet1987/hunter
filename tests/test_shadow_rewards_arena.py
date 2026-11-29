from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from scripts.shadow_rewards_arena import (
    B1_PORTFOLIO_ID,
    B2_PORTFOLIO_ID,
    B3_PORTFOLIO_ID,
    LP_PORTFOLIO_IDS,
    Q3_PORTFOLIO_ID,
    S7_PORTFOLIO_ID,
    LiveBookState,
    ShadowRewardsArena,
    build_lp_candidate_asymmetric_q,
    build_lp_candidate_cheap_single_sided,
    build_lp_candidate_dual_buy,
    build_lp_candidate_extreme_tail,
    build_lp_candidate_mkr_reward_locked,
    build_lp_candidate_proactive_lp2b,
    compute_adjusted_midpoint,
    compute_book_obi_3c,
    compute_empirical_lp_calibration_ratio,
    compute_exact_maker_rebate_usd,
    compute_tightened_pool_ub,
    is_domain_a_jump_market,
    is_fortress_plus_jump_market,
    is_offpeak_or_weekend_utc,
    is_weather_nwp_blackout,
    select_b1_pol_sports_rebate_markets,
    select_b2_obi_pol_sports_markets,
    select_q3_edge_rebate_markets,
    solve_shadow_kkt,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    HOLDING_REWARDS_APY,
    V8NormalizedBook,
)


def _mk_meta(
    mid_id: str = "1001",
    *,
    pool_day: float = 60.0,
    min_sz: float = 20.0,
    max_sp_c: float = 4.5,
    vol24: float = 100.0,
    liq: float = 3000.0,
    age_h: float = 120.0,
    tte_h: float = 900.0,
    now_ts: float = 1_800_000_000.0,
    fee_type: str = "tech_fees",
    fees_enabled: bool = True,
    fee_rate: float = 0.05,
    rebate_rate: float = 0.25,
    holding_rewards_enabled: bool = False,
    uma_status: str = "none",
    question: str = "Will global GPU index stay in target range in 2027?",
) -> dict:
    return {
        "market_id": mid_id,
        "condition_id": f"0x{mid_id.zfill(64)}",
        "event_id": f"ev_{mid_id}",
        "question": question,
        "slug": f"slug-{mid_id}",
        "description": "Resolves according to official index.",
        "created_ts": now_ts - age_h * 3600.0,
        "end_ts": now_ts + tte_h * 3600.0,
        "game_start_ts": None,
        "neg_risk": False,
        "holding_rewards_enabled": holding_rewards_enabled,
        "fees_enabled": fees_enabled,
        "fee_type": fee_type,
        "fee_rate": fee_rate,
        "fee_exponent": 1.0,
        "rebate_rate": rebate_rate,
        "volume_24hr": vol24,
        "liquidity_usd": liq,
        "tick_size": 0.01,
        "min_order_size": 5.0,
        "uma_status": uma_status,
        "yes_token": f"tok_y_{mid_id}",
        "no_token": f"tok_n_{mid_id}",
        "daily_pool_usd": pool_day,
        "rewards_min_size": min_sz,
        "rewards_max_spread_cents": max_sp_c,
        "latest_start_date": "2026-11-24",
    }


class TestShadowRewardsArena(unittest.TestCase):
    def test_01_adjusted_midpoint_filters_dust_and_wide_spread(self) -> None:
        # Dust 5-share order at 0.54 sits above real 200-share bid at 0.49
        bk = V8NormalizedBook(
            token_id="t1",
            bids=((0.54, 5.0), (0.49, 200.0)),
            asks=((0.55, 200.0),),
            tick_size=0.01,
        )
        raw_m, adj_m = compute_adjusted_midpoint(bk, min_size=20.0, last_trade_price=0.51)
        self.assertAlmostEqual(raw_m, 0.545, places=4)
        self.assertAlmostEqual(adj_m, 0.520, places=4)

        # Spread > 0.10 falls back to last_trade_price
        wide_bk = V8NormalizedBook(token_id="t2", bids=((0.20, 100.0),), asks=((0.60, 100.0),), tick_size=0.01)
        _, adj_w = compute_adjusted_midpoint(wide_bk, min_size=20.0, last_trade_price=0.33)
        self.assertAlmostEqual(adj_w, 0.33, places=4)

    def test_02_tightened_pool_ub_lemma_and_dust_stripping(self) -> None:
        # Lopsided book: 1000 sh on bids, 100 sh on asks, plus 5-sh dust level
        bk = V8NormalizedBook(
            token_id="t1",
            bids=((0.49, 1000.0), (0.495, 5.0)),
            asks=((0.51, 100.0),),
            tick_size=0.01,
        )
        tight, legacy = compute_tightened_pool_ub(bk, max_spread=0.05, midpoint=0.50, min_size=20.0)
        self.assertLess(tight, legacy)
        # Exact manual check: S_b_clean = ((0.04/0.05)^2)*1000 = 640, S_a_clean = 64
        # Tight = 1/3*640 + 2/3*64 = 256.0 vs Legacy >= 0.5*(640+64) = 352.0
        self.assertAlmostEqual(tight, 256.0, places=3)
        self.assertGreater(legacy, 352.0)

        # Tail midpoint (< 0.10) enforces min(S_b, S_a)
        tail_bk = V8NormalizedBook(token_id="t3", bids=((0.04, 500.0),), asks=((0.06, 50.0),), tick_size=0.01)
        tight_t, _ = compute_tightened_pool_ub(tail_bk, max_spread=0.04, midpoint=0.05, min_size=20.0)
        self.assertAlmostEqual(tight_t, ((0.03 / 0.04) ** 2) * 50.0, places=3)

    def test_03_s1_cheap_single_sided_unlocks_min_size_50_and_kkt(self) -> None:
        now = 1_800_000_000.0
        meta = _mk_meta("5001", pool_day=40.0, min_sz=50.0, max_sp_c=4.5, vol24=80.0, now_ts=now)
        # Deep post-sweep cushion at 0.12 (300 sh) supports 50-55 shares cleanly within <= $1.00 exit loss
        yb = V8NormalizedBook(
            "tok_y_5001", bids=((0.14, 250.0), (0.13, 400.0), (0.12, 300.0)), asks=((0.16, 250.0),), tick_size=0.01
        )
        nb = V8NormalizedBook("tok_n_5001", bids=((0.84, 250.0), (0.83, 400.0)), asks=((0.86, 250.0),), tick_size=0.01)

        c_s1 = build_lp_candidate_cheap_single_sided(meta, yb, nb, None, now, behind_l1=1, max_shares_cap=55)
        self.assertIsNotNone(c_s1)
        self.assertEqual(c_s1["single_side"], "YES")
        self.assertAlmostEqual(c_s1["bid_yes_px"], 0.13, places=4)
        self.assertAlmostEqual(c_s1["unit_cost_usd"], 0.13, places=4)
        # Verify KKT allocates $6.50-$7.15 (50-55 shares @ $0.13), NOT clamped to $0.50!
        alloc = solve_shadow_kkt([c_s1], nav_usd=263.94, max_slots=16, max_slot_usd=25.0, max_scratch_usd=1.00)
        self.assertEqual(len(alloc), 1)
        self.assertGreaterEqual(alloc[0]["target_shares"], 50)
        self.assertLessEqual(alloc[0]["target_shares"], 55)
        self.assertLess(alloc[0]["allocated_usd"], 8.0)

        # Air-pocket book below our 0.23 bid (only 25 sh at 0.21, then drop to 0.15) MUST clamp shares & block 55-sh trap!
        meta_thin = _mk_meta("5009", pool_day=40.0, min_sz=20.0, max_sp_c=4.5, vol24=80.0, now_ts=now)
        yb_air = V8NormalizedBook(
            "tok_y_5009",
            bids=((0.24, 200.0), (0.23, 200.0), (0.22, 40.0), (0.21, 30.0), (0.15, 200.0)),
            asks=((0.26, 200.0),),
            tick_size=0.01,
        )
        nb_air = V8NormalizedBook("tok_n_5009", bids=((0.74, 200.0), (0.73, 200.0)), asks=((0.76, 200.0),), tick_size=0.01)
        c_clamped = build_lp_candidate_cheap_single_sided(meta_thin, yb_air, nb_air, None, now, behind_l1=1, max_shares_cap=55)
        self.assertIsNotNone(c_clamped)
        # 35% of 70 sh post-sweep 3c depth = 24 shares (blocks 55-sh air-pocket!)
        self.assertLessEqual(c_clamped["max_shares_cap"], 24)
        self.assertGreaterEqual(c_clamped["max_shares_cap"], 20)

        # Book with ZERO depth below 0.23 (pure cliff air-pocket) MUST be rejected completely!
        yb_cliff = V8NormalizedBook(
            "tok_y_5010", bids=((0.24, 200.0), (0.23, 200.0), (0.15, 200.0)), asks=((0.26, 200.0),), tick_size=0.01
        )
        self.assertIsNone(build_lp_candidate_cheap_single_sided(meta_thin, yb_cliff, nb_air, None, now, behind_l1=1, max_shares_cap=55))

    def test_04_s4_dead_1c_l1_join_and_s5_fresh_calm_filters(self) -> None:
        now = 1_800_000_000.0
        # 1c spread ultra-dead book (vol=$50, wall=650 -> armor=6.5 >= 3.0)
        meta_dead = _mk_meta("4001", pool_day=50.0, vol24=50.0, now_ts=now)
        yb = V8NormalizedBook("tok_y_4001", bids=((0.49, 300.0), (0.48, 350.0)), asks=((0.50, 300.0), (0.51, 350.0)), tick_size=0.01)
        nb = V8NormalizedBook("tok_n_4001", bids=((0.50, 300.0), (0.49, 350.0)), asks=((0.51, 300.0), (0.52, 350.0)), tick_size=0.01)
        c_s4 = build_lp_candidate_dual_buy(meta_dead, yb, nb, None, now, tag="S4", behind_l1=0, allow_99_dead=True, min_pool=5.0)
        self.assertIsNotNone(c_s4)
        self.assertAlmostEqual(c_s4["bid_yes_px"] + c_s4["bid_no_px"], 0.99, places=4)

        # Noisy book (vol=$2000) rejected by S4 dead-book filter
        meta_noisy = _mk_meta("4002", pool_day=50.0, vol24=2000.0, now_ts=now)
        self.assertIsNone(build_lp_candidate_dual_buy(meta_noisy, yb, nb, None, now, tag="S4", behind_l1=0, allow_99_dead=True, min_pool=5.0))

        # S5 Fresh calm long-dated (age=4h, TTE=100d, liq=$2000) accepted with 50% decay discount; short TTE=10d rejected!
        yb2 = V8NormalizedBook("tok_y_5002", bids=((0.48, 250.0), (0.47, 300.0)), asks=((0.50, 250.0), (0.51, 300.0)), tick_size=0.01)
        nb2 = V8NormalizedBook("tok_n_5002", bids=((0.50, 250.0), (0.49, 300.0)), asks=((0.52, 250.0), (0.53, 300.0)), tick_size=0.01)
        meta_fresh_ok = _mk_meta("5002", pool_day=200.0, age_h=4.0, tte_h=100.0 * 24.0, liq=2000.0, now_ts=now)
        c_s5 = build_lp_candidate_dual_buy(meta_fresh_ok, yb2, nb2, None, now, tag="S5", behind_l1=1, min_wall_3c=200.0, allow_fresh_calm=True, fresh_decay_24h=0.50)
        self.assertIsNotNone(c_s5)
        self.assertAlmostEqual(c_s5["eff_daily_pool_usd"], 100.0, places=2)

        meta_fresh_short = _mk_meta("5003", pool_day=200.0, age_h=4.0, tte_h=10.0 * 24.0, liq=2000.0, now_ts=now)
        self.assertIsNone(build_lp_candidate_dual_buy(meta_fresh_short, yb2, nb2, None, now, tag="S5", behind_l1=1, min_wall_3c=200.0, allow_fresh_calm=True))

    def test_05_delayed_500ms_post_sweep_unwind_and_s7_markout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=263.94, data_dir=Path(td), unwind_delay_sec=0.50)
            now = 1_800_000_000.0
            meta = _mk_meta("7001", pool_day=50.0, fee_rate=0.05, rebate_rate=0.25, now_ts=now)
            arena.metas["7001"] = meta
            arena.token_to_markets["tok_y_7001"].add("7001")
            arena.token_to_markets["tok_n_7001"].add("7001")

            st_y = LiveBookState("tok_y_7001")
            st_y.apply_snapshot([(0.50, 100.0), (0.48, 200.0)], [(0.52, 100.0)], now)
            st_n = LiveBookState("tok_n_7001")
            st_n.apply_snapshot([(0.48, 100.0), (0.46, 200.0)], [(0.50, 100.0)], now)
            arena.books["tok_y_7001"] = st_y
            arena.books["tok_n_7001"] = st_n

            # Place a resting LP slot on 0_CONTROL_V125 bidding YES@0.50 (queue_ahead=100)
            p0 = arena.state["portfolios"]["0_CONTROL_V125"]
            p0["active_slots"]["7001"] = {
                "market_id": "7001", "condition_id": meta["condition_id"], "event_id": "ev_7001",
                "question": meta["question"], "yes_token": "tok_y_7001", "no_token": "tok_n_7001",
                "mode": "DUAL_BUY", "tag": "BASE_V125", "single_side": "", "shares": 20, "shares_yes": 20, "shares_no": 20,
                "allocated_usd": 19.6, "bid_yes_px": 0.50, "bid_no_px": 0.48, "yes_queue_ahead": 100.0, "no_queue_ahead": 100.0,
                "yes_filled": False, "no_filled": False, "entry_ts": now, "entry_midpoint": 0.51,
                "entry_wall_3c": 300.0, "daily_pool_usd": 50.0, "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 4.5, "est_net_usd_day": 1.0, "behind_l1": 1,
                "minutes_held": 0, "accrued_gross_usd": 0.0, "accrued_holding_usd": 0.0,
            }

            # Pure maker cancellation at 0.50 (size 100 -> 0, NO trade, ask still 0.52) advances queue WITHOUT phantom fill!
            arena.on_ws_message(json.dumps({
                "event_type": "price_change",
                "price_changes": [{"asset_id": "tok_y_7001", "side": "BUY", "price": "0.50", "size": "0"}],
            }), now_ts=now + 0.5)
            self.assertEqual(len(arena.state["pending_unwinds"]), 0)
            self.assertIn("7001", p0["active_slots"])
            self.assertAlmostEqual(p0["active_slots"]["7001"]["yes_queue_ahead"], 0.0, places=4)

            # Trade prints THROUGH 0.50 at 0.49 -> fills YES@0.50, and book sweeps down to 0.47 bid!
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_7001", "price": "0.49", "size": "150", "side": "SELL"
            }), now_ts=now + 1.0)
            self.assertEqual(len(arena.state["pending_unwinds"]), 1)
            self.assertNotIn("7001", p0["active_slots"])

            # At +0.20s (before 500ms delay), unwind has NOT executed yet
            self.assertEqual(arena.process_due_unwinds_and_markouts(now + 1.20), 0)

            # Book sweeps further to 0.47 before our 500ms unwind arrives!
            st_y.apply_snapshot([(0.47, 200.0)], [(0.49, 200.0)], now + 1.30)
            self.assertEqual(arena.process_due_unwinds_and_markouts(now + 1.60), 1)
            self.assertEqual(p0["fills_1leg"], 1)
            # Filled at 0.50, unwound at 0.47 minus taker fee + entry maker rebate -> negative realized scratch!
            self.assertLess(p0["realized_scratch_pnl_usd"], -0.50)
            self.assertGreater(p0["max_single_scratch_loss_usd"], 0.50)

            # Now test S7 Maker Rebates +5s / +30s / +120s markout
            arena.state["s7_maker_rebates"]["active_quotes"]["7001"] = {
                "market_id": "7001", "fee_type": "tech_fees", "question": "Test Tech",
                "yes_token": "tok_y_7001", "no_token": "tok_n_7001", "fee_rate": 0.05,
                "fee_exponent": 1.0, "rebate_rate": 0.25, "shares": 20,
                "bid_px": 0.47, "ask_px": 0.49, "bid_queue_ahead": 10.0, "ask_queue_ahead": 10.0,
                "quoted_ts": now + 2.0, "quoted_mid": 0.48,
            }
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_7001", "price": "0.47", "size": "15", "side": "SELL"
            }), now_ts=now + 3.0)
            self.assertEqual(len(arena.state["s7_maker_rebates"]["pending_markouts"]), 1)

            # Price rebounds to 0.485 mid at +5s, +30s, +120s (favorable mean-reversion + 25% rebate!)
            st_y.apply_snapshot([(0.48, 200.0)], [(0.49, 200.0)], now + 10.0)
            arena.process_due_unwinds_and_markouts(now + 10.0)
            arena.process_due_unwinds_and_markouts(now + 35.0)
            arena.process_due_unwinds_and_markouts(now + 130.0)
            s7 = arena.state["s7_maker_rebates"]
            self.assertEqual(s7["completed_fills"], 1)
            expected_reb = compute_exact_maker_rebate_usd(20, 0.47, 0.05, 1.0, 0.25)
            self.assertAlmostEqual(s7["total_rebates_usd"], expected_reb, places=5)
            # (0.485 - 0.47) * 20 + reb = +0.30 + reb > 0.35
            self.assertGreater(s7["total_edge_30s_usd"], 0.35)
            self.assertIn("tech_fees", s7["by_fee_type"])

    def test_06_cliff_cancel_minute_accrual_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=263.94, data_dir=Path(td))
            now = 1_800_000_000.0
            st_y = LiveBookState("ty1")
            st_y.apply_snapshot([(0.10, 500.0)], [(0.11, 500.0)], now)  # mid = 0.105 <= 0.110 cliff!
            st_n = LiveBookState("tn1")
            st_n.apply_snapshot([(0.89, 500.0)], [(0.90, 500.0)], now)
            arena.books["ty1"] = st_y
            arena.books["tn1"] = st_n

            p3 = arena.state["portfolios"]["3_S1_CHEAP_1SIDED"]
            p3["active_slots"]["9001"] = {
                "market_id": "9001", "condition_id": "0x1", "event_id": "e1", "question": "Cliff test",
                "yes_token": "ty1", "no_token": "tn1", "mode": "SINGLE_SIDED", "tag": "S1_CHEAP_1SIDED",
                "single_side": "YES", "shares": 50, "shares_yes": 50, "shares_no": 0, "allocated_usd": 5.0,
                "bid_yes_px": 0.10, "bid_no_px": 0.0, "yes_queue_ahead": 500.0, "no_queue_ahead": 0.0,
                "yes_filled": False, "no_filled": False, "entry_ts": now, "entry_midpoint": 0.12,
                "entry_wall_3c": 500.0, "daily_pool_usd": 40.0, "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 4.5, "est_net_usd_day": 1.0, "behind_l1": 1,
                "minutes_held": 0, "accrued_gross_usd": 0.0, "accrued_holding_usd": 0.0,
            }
            # Pre-fill cliff guard evacuates cleanly before dipping < 0.10
            cancelled = arena.run_prefill_shock_shield(now + 5.0)
            self.assertEqual(cancelled, 1)
            self.assertEqual(p3["cliff_cancels"], 1)
            self.assertNotIn("9001", p3["active_slots"])

            # Minute accrual + atomic save + reload + scoreboard markdown
            arena.score_one_minute_tick(now + 60.0)
            arena.save_state()
            md = arena.render_scoreboard_markdown(now + 60.0)
            self.assertIn("0_CONTROL_V125", md)
            self.assertIn("10_FULL_STACK_KKT", md)
            self.assertIn(S7_PORTFOLIO_ID, md)
            self.assertTrue((Path(td) / "SHADOW_SCOREBOARD.md").exists())

            arena2 = ShadowRewardsArena(nav_usd=263.94, data_dir=Path(td))
            self.assertEqual(arena2.state["portfolios"]["3_S1_CHEAP_1SIDED"]["cliff_cancels"], 1)
            self.assertEqual(arena2.state["portfolios"]["0_CONTROL_V125"]["minutes_scored"], 1)

    def test_07_read_only_isolation_and_zero_prod_keys(self) -> None:
        src = (Path(__file__).resolve().parents[1] / "scripts" / "shadow_rewards_arena.py").read_text(encoding="utf-8")
        for forbidden in ("PRIVATE_KEY", "create_order", "post_order", "live_harvester_state.json", "relayer"):
            self.assertNotIn(forbidden, src)
        self.assertEqual(len(LP_PORTFOLIO_IDS), 22)
        self.assertEqual(S7_PORTFOLIO_ID, "11_S7_MAKER_REBATES")
        self.assertEqual(Q3_PORTFOLIO_ID, "15_Q3_EDGE_REBATE_MAKER")
        self.assertEqual(B1_PORTFOLIO_ID, "18_B1_REBATE_POL_SPORTS_L1")
        self.assertEqual(B2_PORTFOLIO_ID, "19_B2_OBI_POL_SPORTS")
        self.assertEqual(B3_PORTFOLIO_ID, "24_B3_NO_TAKER_DUMP_POLITICS")

    def test_08_s4b_asymmetric_q_balances_lopsided_walls(self) -> None:
        now = 1_800_000_000.0
        meta = _mk_meta("8001", pool_day=80.0, min_sz=20.0, max_sp_c=4.5, vol24=100.0, now_ts=now)
        # YES wall = 1500 (>= 1000 & >= 1.5x NO wall=300) -> joins L1 on YES (0.49) and behind-L1 on NO (0.48)
        yb = V8NormalizedBook("tok_y_8001", bids=((0.49, 1000.0), (0.48, 500.0)), asks=((0.51, 300.0),), tick_size=0.01)
        nb = V8NormalizedBook("tok_n_8001", bids=((0.49, 150.0), (0.48, 150.0)), asks=((0.51, 300.0),), tick_size=0.01)
        c = build_lp_candidate_asymmetric_q(meta, yb, nb, None, now)
        self.assertIsNotNone(c)
        self.assertEqual(c["mode"], "ASYMMETRIC_DUAL")
        self.assertAlmostEqual(c["bid_yes_px"], 0.49, places=4)
        self.assertAlmostEqual(c["bid_no_px"], 0.48, places=4)
        self.assertAlmostEqual(c["yes_share_ratio"], 1.0, places=4)
        self.assertGreater(c["no_share_ratio"], 1.2)

        alloc = solve_shadow_kkt([c], nav_usd=263.94, max_slots=8, max_slot_usd=40.0, max_scratch_usd=1.00)
        self.assertEqual(len(alloc), 1)
        self.assertGreater(alloc[0]["target_shares_no"], alloc[0]["target_shares_yes"])
        self.assertGreaterEqual(alloc[0]["target_shares_yes"], 20)

    def test_09_s2a_extreme_tail_and_s6_proactive_lp2b(self) -> None:
        now = 1_800_000_000.0
        # S2a: mid = 0.06 (< 0.10) with thick expensive NO wall (>= 300)
        meta_tail = _mk_meta("9101", pool_day=50.0, min_sz=20.0, max_sp_c=4.5, vol24=80.0, now_ts=now)
        yb_t = V8NormalizedBook("tok_y_9101", bids=((0.05, 100.0), (0.04, 200.0)), asks=((0.07, 100.0),), tick_size=0.01)
        nb_t = V8NormalizedBook("tok_n_9101", bids=((0.93, 250.0), (0.92, 300.0)), asks=((0.95, 250.0),), tick_size=0.01)
        c_s2a = build_lp_candidate_extreme_tail(meta_tail, yb_t, nb_t, None, now)
        self.assertIsNotNone(c_s2a)
        self.assertEqual(c_s2a["tag"], "S2A_EXTREME_TAIL")
        self.assertAlmostEqual(c_s2a["worst_1leg_ps"], -0.040, places=4)
        self.assertAlmostEqual(c_s2a["bid_yes_px"], 0.05, places=4)
        self.assertAlmostEqual(c_s2a["bid_no_px"], 0.92, places=4)

        # S6: clinched YES > 0.98 with UMA proposed + holding rewards
        meta_s6 = _mk_meta(
            "9102", pool_day=60.0, min_sz=20.0, max_sp_c=3.5, vol24=100.0, tte_h=12.0,
            holding_rewards_enabled=True, uma_status="proposed", now_ts=now,
        )
        nb_s6 = V8NormalizedBook("tok_n_9102", bids=((0.01, 300.0),), asks=((0.02, 300.0),), tick_size=0.001)
        # Wide-book LP_2B trap (bid=0.89 / ask=0.996 -> mid=0.943, max_in_band_ask=0.96 < basis=0.996) MUST be rejected!
        yb_s6_trap = V8NormalizedBook("tok_y_9102", bids=((0.89, 300.0),), asks=((0.996, 300.0),), tick_size=0.01)
        self.assertIsNone(build_lp_candidate_proactive_lp2b(meta_s6, yb_s6_trap, nb_s6, None, now))

        # S6: true clinched YES > 0.98 with UMA proposed + holding rewards (ask_px=0.999 >= basis=0.990)
        yb_s6 = V8NormalizedBook("tok_y_9102", bids=((0.98, 300.0), (0.97, 300.0)), asks=((0.99, 300.0), (0.999, 100.0)), tick_size=0.001)
        c_s6 = build_lp_candidate_proactive_lp2b(meta_s6, yb_s6, nb_s6, None, now)
        self.assertIsNotNone(c_s6)
        self.assertEqual(c_s6["mode"], "LP_2B_TAIL")
        self.assertEqual(c_s6["winner_side"], "YES")
        self.assertGreater(c_s6["unit_cost_usd"], 1.80)
        self.assertAlmostEqual(c_s6["slot_cap_override_usd"], 40.0, places=2)

        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=263.94, data_dir=Path(td))
            arena.metas["9102"] = meta_s6
            p7 = arena.state["portfolios"]["7_S6_PROACTIVE_LP2B"]
            sl = {
                "market_id": "9102", "winner_side": "YES", "basis_px": 0.990, "shares": 20,
                "mode": "LP_2B_TAIL", "yes_token": "tok_y_9102", "no_token": "tok_n_9102",
            }
            p7["active_slots"]["9102"] = sl
            arena._handle_lp2b_fill(p7, sl, is_sell=True, fill_px=0.999, reason="TRADE_THROUGH_PRINT", now_ts=now + 5.0)
            self.assertGreater(p7["realized_scratch_pnl_usd"], 0.15)
            self.assertEqual(p7["fills_1leg"], 1)

    def test_10_s8_holding_triple_accrual_and_split_sell_unwind(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=263.94, data_dir=Path(td), unwind_delay_sec=0.50)
            now = 1_800_000_000.0
            meta = _mk_meta(
                "9201", pool_day=50.0, min_sz=20.0, max_sp_c=4.5, vol24=80.0,
                holding_rewards_enabled=True, fee_rate=0.05, rebate_rate=0.25, now_ts=now,
            )
            st_y = LiveBookState("tok_y_9201")
            st_y.apply_snapshot([(0.49, 200.0), (0.48, 300.0)], [(0.51, 200.0), (0.52, 300.0)], now)
            st_n = LiveBookState("tok_n_9201")
            st_n.apply_snapshot([(0.49, 200.0), (0.48, 300.0)], [(0.51, 200.0), (0.52, 300.0)], now)
            arena.metas["9201"] = meta
            arena.books["tok_y_9201"] = st_y
            arena.books["tok_n_9201"] = st_n
            arena.token_to_markets["tok_y_9201"].add("9201")
            arena.token_to_markets["tok_n_9201"].add("9201")

            c8 = build_lp_candidate_dual_buy(
                meta, st_y.to_v8_book(), st_n.to_v8_book(), None, now,
                tag="S8_HOLD_TRIPLE", behind_l1=1, min_mid=0.15, max_mid=0.85,
                min_pool=5.0, use_adj_mid=True, use_tightened_ub=True, require_holding_rewards=True,
            )
            self.assertIsNotNone(c8)
            self.assertEqual(c8["mode"], "SPLIT_SELL_HOLD")
            self.assertAlmostEqual(c8["unit_cost_usd"], 1.0, places=4)
            self.assertGreater(c8["holding_yield_usd_per_unit_day"], 0.0)

            alloc = solve_shadow_kkt([c8], nav_usd=263.94, max_slots=8, max_slot_usd=30.0, max_scratch_usd=1.00)
            self.assertEqual(len(alloc), 1)
            p8 = arena.state["portfolios"]["8_S8_HOLDING_TRIPLE"]
            sl = arena._open_virtual_slot(alloc[0], now)
            p8["active_slots"]["9201"] = sl

            # Minute tick accrues both LP reward AND exact 4.0% APY holding yield
            arena.score_one_minute_tick(now + 60.0)
            expected_hold_1m = float(sl["shares"]) * 1.0 * HOLDING_REWARDS_APY / 525_600.0
            self.assertAlmostEqual(p8["gross_holding_usd"], expected_hold_1m, places=6)
            self.assertGreater(p8["gross_reward_usd"], expected_hold_1m)

            # Trade prints THROUGH YES ask -> fills YES sell at ask_yes_px, queues 500ms unwind of NO!
            ask_y = sl["ask_yes_px"]
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9201",
                "price": f"{ask_y + 0.01:.3f}", "size": "100", "side": "BUY",
            }), now_ts=now + 70.0)
            self.assertEqual(len(arena.state["pending_unwinds"]), 1)
            self.assertEqual(arena.state["pending_unwinds"][0]["unwind_kind"], "SPLIT_SELL_OPP_UNWIND")
            self.assertEqual(arena.state["pending_unwinds"][0]["filled_token"], "tok_n_9201")
            self.assertEqual(arena.process_due_unwinds_and_markouts(now + 71.0), 1)
            self.assertEqual(p8["fills_1leg"], 1)

    def test_11_s9_weather_blackout_guard_and_ram_pruning(self) -> None:
        ts_blackout = datetime(2026, 11, 24, 4, 35, 0, tzinfo=timezone.utc).timestamp()
        ts_safe = datetime(2026, 11, 24, 6, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertTrue(is_weather_nwp_blackout(ts_blackout))
        self.assertFalse(is_weather_nwp_blackout(ts_safe))

        meta_wx = _mk_meta(
            "9301", pool_day=30.0, min_sz=10.0, max_sp_c=4.5, vol24=200.0, tte_h=30.0,
            now_ts=ts_safe, question="Will the highest temperature in London be 12C on Nov 25?",
        )
        yb = V8NormalizedBook("tok_y_9301", bids=((0.48, 80.0), (0.47, 100.0)), asks=((0.52, 80.0),), tick_size=0.01)
        nb = V8NormalizedBook("tok_n_9301", bids=((0.48, 80.0), (0.47, 100.0)), asks=((0.52, 80.0),), tick_size=0.01)

        # Safe window allows S9 candidate with $22 slot cap (fits min_size=20 weather pools); blackout window rejects it!
        c_safe = build_lp_candidate_dual_buy(
            meta_wx, yb, nb, None, ts_safe, tag="S9_WX_WINDOW", behind_l1=1,
            min_mid=0.15, max_mid=0.85, min_pool=5.0, min_wall_3c=50.0,
            use_adj_mid=True, use_tightened_ub=True, weather_only=True,
        )
        self.assertIsNotNone(c_safe)
        self.assertAlmostEqual(c_safe["slot_cap_override_usd"], 22.0, places=2)
        self.assertIsNone(build_lp_candidate_dual_buy(
            meta_wx, yb, nb, None, ts_blackout, tag="S9_WX_WINDOW", behind_l1=1,
            min_mid=0.15, max_mid=0.85, min_pool=5.0, min_wall_3c=50.0,
            use_adj_mid=True, use_tightened_ub=True, weather_only=True,
        ))

        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=263.94, data_dir=Path(td))
            p9 = arena.state["portfolios"]["9_S9_WEATHER_WINDOW"]
            p9["active_slots"]["9301"] = {
                "market_id": "9301", "yes_token": "tok_y_9301", "no_token": "tok_n_9301",
                "mode": "DUAL_BUY", "tag": "S9_WX_WINDOW", "single_side": "", "shares": 10,
                "allocated_usd": 9.4, "bid_yes_px": 0.47, "bid_no_px": 0.47, "rewards_min_size": 10.0,
            }
            # Blackout window cancels S9 slot cleanly with $0 loss
            canc = arena.run_prefill_shock_shield(ts_blackout)
            self.assertEqual(canc, 1)
            self.assertEqual(p9["weather_blackout_cancels"], 1)
            self.assertNotIn("9301", p9["active_slots"])

            # Verify D-010 swapless RAM pruner drops idle books/metas while keeping active & pending tokens
            arena.metas["idle_m"] = _mk_meta("idle_m", now_ts=ts_safe)
            arena.metas["keep_m"] = _mk_meta("keep_m", now_ts=ts_safe)
            arena.books["tok_idle"] = LiveBookState("tok_idle")
            arena.books["tok_keep"] = LiveBookState("tok_keep")
            arena.state["pending_unwinds"].append({"market_id": "keep_m", "filled_token": "tok_keep"})
            arena._prune_idle_memory()
            self.assertNotIn("tok_idle", arena.books)
            self.assertNotIn("idle_m", arena.metas)
            self.assertIn("tok_keep", arena.books)
            self.assertIn("keep_m", arena.metas)

    def test_12_nonblocking_refresh_preserves_fresher_ws_books(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=218.31, data_dir=Path(td))
            fetch_start = 1_800_000_000.0
            meta = _mk_meta("9401", pool_day=50.0, now_ts=fetch_start)
            # Simulate live WS updating tok_y AFTER background REST fetch began!
            st_fresh = LiveBookState("tok_y_9401")
            st_fresh.apply_snapshot([(0.49, 400.0)], [(0.51, 400.0)], fetch_start + 15.0)
            arena.books["tok_y_9401"] = st_fresh
            # Keep active slot so _prune_idle_memory retains tok_y_9401 and tok_n_9401
            arena.desired_ws_tokens.update({"tok_y_9401", "tok_n_9401"})

            raw_books = {
                "tok_y_9401": {"bids": [{"price": "0.40", "size": "100"}], "asks": [{"price": "0.42", "size": "100"}]},
                "tok_n_9401": {"bids": [{"price": "0.49", "size": "300"}], "asks": [{"price": "0.51", "size": "300"}]},
            }
            info = arena._apply_universe_snapshot({"9401": meta}, raw_books, fetch_start, now_ts=fetch_start + 30.0)
            self.assertEqual(info["hydrated_markets"], 1)
            # Fresher WS book (0.49 bid) MUST NOT be rolled back to stale REST snapshot (0.40 bid)!
            self.assertAlmostEqual(arena.books["tok_y_9401"].to_v8_book().best_bid, 0.49, places=4)
            # Newly fetched tok_n_9401 WAS applied cleanly!
            self.assertAlmostEqual(arena.books["tok_n_9401"].to_v8_book().best_bid, 0.49, places=4)

    def test_13_q1_mkr_reward_locked_pre_uma_and_no_1usd_floor(self) -> None:
        now = 1_800_000_000.0
        # Pre-UMA settled tail pool ($10/day -> <$1/d solo, NOT proposed yet, mid=0.965, tight 1c spread, ask>=basis)
        meta = _mk_meta(
            "9501", pool_day=10.0, min_sz=20.0, max_sp_c=3.5, vol24=200.0, tte_h=240.0,
            holding_rewards_enabled=True, uma_status="none", now_ts=now,
        )
        yb = V8NormalizedBook("tok_y_9501", bids=((0.96, 400.0), (0.95, 400.0)), asks=((0.97, 300.0), (0.99, 100.0)), tick_size=0.01)
        nb = V8NormalizedBook("tok_n_9501", bids=((0.03, 300.0),), asks=((0.04, 300.0),), tick_size=0.01)
        # Existing S6 misses it (not UMA proposed & TTE > 72h), while fixed Q1 captures it risklessly!
        self.assertIsNone(build_lp_candidate_proactive_lp2b(meta, yb, nb, None, now))
        c_q1 = build_lp_candidate_mkr_reward_locked(meta, yb, nb, None, now)
        self.assertIsNotNone(c_q1)
        self.assertEqual(c_q1["mode"], "LP_2B_TAIL")
        self.assertGreaterEqual(c_q1["ask_yes_px"], c_q1["basis_px"])
        self.assertGreaterEqual(c_q1["worst_1leg_ps"], 0.0)

        # Wide book (>3c spread) rejected
        yb_wide = V8NormalizedBook("tok_y_9501", bids=((0.92, 400.0),), asks=((0.996, 300.0),), tick_size=0.01)
        self.assertIsNone(build_lp_candidate_mkr_reward_locked(meta, yb_wide, nb, None, now))

    def test_14_q2_behind_l1_quad_recenter_and_dynamic_upsize(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=218.31, data_dir=Path(td))
            now = 1_800_000_000.0
            meta = _mk_meta("9601", pool_day=60.0, min_sz=20.0, max_sp_c=3.5, now_ts=now)
            arena.metas["9601"] = meta
            st_y = LiveBookState("tok_y_9601")
            # Current book drifted up slightly to mid=0.515 (L1 bid=0.51, behind-L1=0.50 with 200sh ahead)
            st_y.apply_snapshot([(0.51, 200.0), (0.50, 200.0), (0.49, 200.0)], [(0.52, 200.0)], now + 200.0)
            st_n = LiveBookState("tok_n_9601")
            st_n.apply_snapshot([(0.48, 200.0), (0.47, 200.0), (0.46, 200.0)], [(0.49, 200.0)], now + 200.0)
            arena.books["tok_y_9601"] = st_y
            arena.books["tok_n_9601"] = st_n

            p13 = arena.state["portfolios"]["13_Q2_BEHIND_L1_RECENTER"]
            # Slot previously quoted at 0.49 / 0.48 -> s_yes = 0.025 on v=0.035 -> eff = (0.01/0.035)^2 = 0.08 < 0.45!
            p13["active_slots"]["9601"] = {
                "market_id": "9601", "yes_token": "tok_y_9601", "no_token": "tok_n_9601",
                "mode": "DUAL_BUY", "tag": "S3_S2B", "single_side": "", "shares": 20, "shares_yes": 20, "shares_no": 20,
                "allocated_usd": 19.4, "bid_yes_px": 0.49, "bid_no_px": 0.48,
                "yes_queue_ahead": 100.0, "no_queue_ahead": 100.0, "yes_filled": False, "no_filled": False,
                "entry_ts": now, "last_recenter_ts": now, "entry_midpoint": 0.505, "entry_wall_3c": 400.0,
                "daily_pool_usd": 60.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 3.5,
                "est_net_usd_day": 1.0, "behind_l1": 1, "minutes_held": 3, "accrued_gross_usd": 0.0,
            }
            arena.run_prefill_shock_shield(now + 200.0)
            self.assertEqual(p13["quad_recenters"], 1)
            self.assertAlmostEqual(p13["active_slots"]["9601"]["bid_yes_px"], 0.50, places=4)
            self.assertAlmostEqual(p13["active_slots"]["9601"]["bid_no_px"], 0.47, places=4)

            # Dynamic upsize: KKT target increases 20 -> 26 shares (+30% >= 20%)
            tgt = [{"market_id": "9601", "mode": "DUAL_BUY", "daily_pool_usd": 60.0, "est_net_usd_day": 1.4, "target_shares": 26, "target_shares_yes": 26, "target_shares_no": 26, "allocated_usd": 25.22}]
            arena._apply_portfolio_rebalance(p13, tgt, now + 210.0, max_slots_limit=8, allow_dynamic_upsize=True)
            self.assertEqual(p13["dynamic_upsizes"], 1)
            self.assertEqual(p13["active_slots"]["9601"]["shares"], 26)

    def test_15_q4_jump_filter_q3_edge_rebate_shield_and_state_migration(self) -> None:
        # 1. Jump-family filter blocks all 4 proven leak categories while allowing calm Fortress markets
        self.assertTrue(is_fortress_plus_jump_market("Will the Ornn H200 Index be at least $6.50 on November 30?"))
        self.assertTrue(is_fortress_plus_jump_market("Will Okta (OKTA) Q3 cRPO growth be 14.5%?"))
        self.assertTrue(is_fortress_plus_jump_market("Will Brazil's Annual Inflation in 2026 be above 5%?"))
        self.assertTrue(is_fortress_plus_jump_market("Military action against King Khalid International Airport?"))
        self.assertFalse(is_fortress_plus_jump_market("Will Tesla sell a Cybercab for 30k or less in 2026?"))

        # 2. Q3 edge-first maker rebates blocks tech/economics, selects high-OBI one-sided politics, cancels on cushion decay
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=218.31, data_dir=Path(td))
            now = 1_800_000_000.0
            m_tech = _mk_meta("9701", vol24=90_000.0, fee_type="tech_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now)
            m_pol = _mk_meta("9702", vol24=50_000.0, fee_type="politics_elections_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Will Chiang Wan-an win the next Taipei Mayor election?")
            arena.metas["9701"] = m_tech
            arena.metas["9702"] = m_pol
            st_tech = LiveBookState("tok_y_9701")
            st_tech.apply_snapshot([(0.49, 500.0)], [(0.51, 50.0)], now)
            st_pol = LiveBookState("tok_y_9702")
            # Heavy bid support (500 bid vs 80 ask -> OBI = +0.724 >= 0.40, spread = 2c >= 1.5c)
            st_pol.apply_snapshot([(0.62, 500.0)], [(0.64, 80.0)], now)
            arena.books["tok_y_9701"] = st_tech
            arena.books["tok_y_9702"] = st_pol

            obi, b3, a3 = compute_book_obi_3c(st_pol.to_v8_book())
            self.assertGreater(obi, 0.70)
            chosen = select_q3_edge_rebate_markets(arena.metas, arena.books, now)
            self.assertEqual([c["market_id"] for c in chosen], ["9702"])
            self.assertEqual(chosen[0]["quote_side"], "BUY")

            arena._rebalance_q3_quotes(now)
            q3 = arena.state["q3_edge_rebate_maker"]
            self.assertIn("9702", q3["active_quotes"])
            self.assertAlmostEqual(q3["active_quotes"]["9702"]["ask_px"], 0.0, places=4)

            # Cushion collapses 500 -> 100 (<50%) & OBI flips -> 5s shield cancels cleanly!
            st_pol.apply_snapshot([(0.62, 100.0)], [(0.64, 400.0)], now + 5.0)
            arena.run_prefill_shock_shield(now + 5.0)
            self.assertEqual(q3["shield_cancels"], 1)
            self.assertNotIn("9702", q3["active_quotes"])

            # 3. Seamless state migration preserves legacy 12-track state while adding 12_Q1..15_Q3!
            arena.state["portfolios"]["0_CONTROL_V125"]["minutes_scored"] = 140
            arena.state["portfolios"]["0_CONTROL_V125"]["gross_reward_usd"] = 0.55
            del arena.state["portfolios"]["14_Q4_FORTRESS_PLUS"]
            del arena.state["q3_edge_rebate_maker"]
            arena.save_state()

            arena_migrated = ShadowRewardsArena(nav_usd=218.31, data_dir=Path(td))
            self.assertEqual(arena_migrated.state["portfolios"]["0_CONTROL_V125"]["minutes_scored"], 140)
            self.assertAlmostEqual(arena_migrated.state["portfolios"]["0_CONTROL_V125"]["gross_reward_usd"], 0.55, places=4)
            self.assertIn("14_Q4_FORTRESS_PLUS", arena_migrated.state["portfolios"])
            self.assertIn("q3_edge_rebate_maker", arena_migrated.state)
            self.assertEqual(arena_migrated.state["portfolios"]["0_CONTROL_V125"]["ws_outage_cancels"], 0)
            self.assertEqual(arena_migrated.state["ws_disconnects"], 0)
            self.assertEqual(arena_migrated.state["ws_outage_pulls"], 0)

    def test_16_ws_outage_pull_guard_and_reconnect_grace(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(
                nav_usd=218.31, data_dir=Path(td), ws_outage_pull_sec=10.0, ws_reconnect_grace_sec=3.0
            )
            now = 1_800_000_000.0
            meta = _mk_meta("9801", pool_day=50.0, now_ts=now)
            arena.metas["9801"] = meta
            arena.token_to_markets["tok_y_9801"].add("9801")
            arena.token_to_markets["tok_n_9801"].add("9801")
            arena.desired_ws_tokens.update({"tok_y_9801", "tok_n_9801"})
            st_y = LiveBookState("tok_y_9801")
            st_y.apply_snapshot([(0.49, 200.0), (0.48, 200.0)], [(0.51, 200.0)], now)
            st_n = LiveBookState("tok_n_9801")
            st_n.apply_snapshot([(0.49, 200.0), (0.48, 200.0)], [(0.51, 200.0)], now)
            arena.books["tok_y_9801"] = st_y
            arena.books["tok_n_9801"] = st_n

            p0 = arena.state["portfolios"]["0_CONTROL_V125"]
            slot_template = {
                "market_id": "9801", "condition_id": meta["condition_id"], "event_id": "ev_9801",
                "question": meta["question"], "yes_token": "tok_y_9801", "no_token": "tok_n_9801",
                "mode": "DUAL_BUY", "tag": "BASE_V125", "single_side": "", "shares": 20, "shares_yes": 20, "shares_no": 20,
                "allocated_usd": 19.2, "bid_yes_px": 0.48, "bid_no_px": 0.48, "yes_queue_ahead": 100.0, "no_queue_ahead": 100.0,
                "yes_filled": False, "no_filled": False, "entry_ts": now - 30.0, "entry_midpoint": 0.50,
                "entry_wall_3c": 400.0, "daily_pool_usd": 50.0, "rewards_min_size": 20.0,
                "rewards_max_spread_cents": 4.5, "est_net_usd_day": 1.0, "behind_l1": 1,
                "minutes_held": 1, "accrued_gross_usd": 0.0, "accrued_holding_usd": 0.0,
            }
            p0["active_slots"]["9801"] = dict(slot_template)
            arena.state["s7_maker_rebates"]["active_quotes"]["9801"] = {
                "market_id": "9801", "fee_type": "politics_elections_fees", "question": "Test",
                "yes_token": "tok_y_9801", "no_token": "tok_n_9801", "fee_rate": 0.05, "fee_exponent": 1.0,
                "rebate_rate": 0.25, "shares": 20, "bid_px": 0.49, "ask_px": 0.51,
                "bid_queue_ahead": 50.0, "ask_queue_ahead": 50.0, "quoted_ts": now - 20.0, "quoted_mid": 0.50,
            }

            # Simulate WS disconnect after having been connected
            arena.ws_ever_connected = True
            arena.ws_connected = False
            arena.ws_disconnected_since = now

            # Brief 5s blip MUST NOT pull quotes
            self.assertEqual(arena.handle_ws_outage_guard(now + 5.0), 0)
            self.assertIn("9801", p0["active_slots"])

            # >= 10s outage MUST pull LP + rebate quotes cleanly while preserving desired_ws_tokens & metas
            pulled = arena.handle_ws_outage_guard(now + 10.5)
            self.assertEqual(pulled, 2)
            self.assertNotIn("9801", p0["active_slots"])
            self.assertEqual(p0["ws_outage_cancels"], 1)
            self.assertEqual(len(arena.state["s7_maker_rebates"]["active_quotes"]), 0)
            self.assertEqual(arena.state["ws_outage_pulls"], 1)
            self.assertIn("tok_y_9801", arena.desired_ws_tokens)
            self.assertIn("9801", arena.metas)
            # Idempotent while same outage persists
            self.assertEqual(arena.handle_ws_outage_guard(now + 15.0), 0)

            # Reconnect grace window suppresses synthetic BOOK_ASK_CROSSED snapshot fills for 3s,
            # while still honoring real TRADE_THROUGH_PRINT fills!
            p0["active_slots"]["9801"] = dict(slot_template)
            arena.ws_connected = True
            arena.ws_disconnected_since = None
            arena._ws_pulled_for_current_outage = False
            arena.ws_reconnect_grace_until = now + 23.0

            # Initial reconnect snapshot arrives crossed (ask=0.47 <= bid=0.48) during grace -> suppressed!
            arena.on_ws_message(json.dumps({
                "asset_id": "tok_y_9801",
                "bids": [{"price": "0.45", "size": "200"}],
                "asks": [{"price": "0.47", "size": "200"}],
            }), now_ts=now + 21.0)
            self.assertEqual(len(arena.state["pending_unwinds"]), 0)
            self.assertIn("9801", p0["active_slots"])

            # Real trade print THROUGH bid during grace -> STILL fills immediately!
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9801", "price": "0.47", "size": "50", "side": "SELL"
            }), now_ts=now + 21.5)
            self.assertEqual(len(arena.state["pending_unwinds"]), 1)
            self.assertEqual(arena.state["pending_unwinds"][0]["reason"], "TRADE_THROUGH_PRINT")

            # After grace expires, BOOK_ASK_CROSSED triggers normally again
            arena.state["pending_unwinds"].clear()
            p0["active_slots"]["9801"] = dict(slot_template)
            arena.on_ws_message(json.dumps({
                "asset_id": "tok_y_9801",
                "bids": [{"price": "0.45", "size": "200"}],
                "asks": [{"price": "0.47", "size": "200"}],
            }), now_ts=now + 24.0)
            self.assertEqual(len(arena.state["pending_unwinds"]), 1)
            self.assertEqual(arena.state["pending_unwinds"][0]["reason"], "BOOK_ASK_CROSSED")

    def test_17_domain_a_clean_fortress_and_domain_b_pol_sports_rebates(self) -> None:
        # 1. Expanded Domain A jump filter blocks NFL/NBA/soccer futures + earnings/Ornn/macro, allows calm Fortress
        self.assertTrue(is_domain_a_jump_market("Will Jahmyr Gibbs finish the 2026-27 NFL regular season with the most rushing yards?"))
        self.assertTrue(is_domain_a_jump_market("Will Inter Milan record the most clean sheets in Serie A?"))
        self.assertTrue(is_domain_a_jump_market("Will Kroger Q3 identical sales without fuel grow above 3%? "))
        self.assertTrue(is_domain_a_jump_market("Will Anthropic (ANT) Q4 revenue be above $22B?"))
        self.assertFalse(is_domain_a_jump_market("Will US births in 2026 be between 3.56 million and 3.60 million?"))

        now = 1_800_000_000.0
        # 2. Domain A `17_A2_Q2_ULTRA_DEAD_L1` requires armor >= 5.0, vol <= $300, sp <= 2c, wall >= 500, >=100sh at L1
        meta_ultra = _mk_meta("9901", pool_day=40.0, vol24=80.0, liq=3000.0, now_ts=now, question="Will US births in 2026 stay flat?")
        yb_ultra = V8NormalizedBook("tok_y_9901", bids=((0.49, 250.0), (0.48, 350.0)), asks=((0.50, 250.0),), tick_size=0.01)
        nb_ultra = V8NormalizedBook("tok_n_9901", bids=((0.50, 250.0), (0.49, 350.0)), asks=((0.51, 250.0),), tick_size=0.01)
        c_a2 = build_lp_candidate_dual_buy(
            meta_ultra, yb_ultra, nb_ultra, None, now, tag="A2_ULTRA_DEAD_L1", behind_l1=0, allow_99_dead=True,
            dead_min_armor=5.0, dead_max_vol24=300.0, dead_max_spread=0.0205, dead_min_l1_ahead=100.0,
            min_mid=0.20, max_mid=0.80, min_pool=5.0, min_wall_3c=500.0, use_adj_mid=True, use_tightened_ub=True,
        )
        self.assertIsNotNone(c_a2)
        self.assertEqual(c_a2["behind_l1"], 0)
        # Thin L1 (< 100 sh at L1 even if 3c wall >= 500) MUST be rejected so we never sit naked at front of queue!
        yb_thin_l1 = V8NormalizedBook("tok_y_9901", bids=((0.49, 40.0), (0.48, 600.0)), asks=((0.50, 250.0),), tick_size=0.01)
        self.assertIsNone(build_lp_candidate_dual_buy(
            meta_ultra, yb_thin_l1, nb_ultra, None, now, tag="A2_ULTRA_DEAD_L1", behind_l1=0, allow_99_dead=True,
            dead_min_armor=5.0, dead_max_vol24=300.0, dead_max_spread=0.0205, dead_min_l1_ahead=100.0,
            min_mid=0.20, max_mid=0.80, min_pool=5.0, min_wall_3c=500.0, use_adj_mid=True, use_tightened_ub=True,
        ))

        # 3. Domain B (`18_B1` & `19_B2`) strictly allows ONLY politics_elections_fees + pre-game (>=2h) sports_fees_v3!
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=218.31, data_dir=Path(td))
            m_fin = _mk_meta("9910", vol24=80_000.0, fee_type="finance_prices_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="SPX close above 6000?")
            m_pol = _mk_meta("9911", vol24=60_000.0, fee_type="politics_elections_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Will Chiang Wan-an win Taipei Mayor?")
            m_sp_ok = _mk_meta("9912", vol24=50_000.0, fee_type="sports_fees_v3", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Celtics vs Heat")
            m_sp_ok["game_start_ts"] = now + 10_800.0  # 3h pre-game -> ALLOWED
            m_sp_live = _mk_meta("9913", vol24=50_000.0, fee_type="sports_fees_v3", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Lakers vs Suns")
            m_sp_live["game_start_ts"] = now + 1_800.0  # 30m to tipoff -> BLOCKED

            for m in (m_fin, m_pol, m_sp_ok, m_sp_live):
                arena.metas[m["market_id"]] = m
                st = LiveBookState(m["yes_token"])
                # 1c spread (0.49/0.50) with strong BUY OBI (300 bid vs 60 ask -> OBI = +0.667 >= 0.35)
                st.apply_snapshot([(0.49, 300.0)], [(0.50, 60.0)], now)
                arena.books[m["yes_token"]] = st

            # F8: Under default DOMAIN_B_RETIRED=True, Domain B emits zero active quotes & marks retired=True
            arena._rebalance_b1_quotes(now)
            self.assertEqual(arena.state["b1_rebate_pol_sports"]["active_quotes"], {})
            self.assertTrue(arena.state["b1_rebate_pol_sports"].get("retired"))

            with mock.patch("scripts.shadow_rewards_arena.DOMAIN_B_RETIRED", False):
                b1_sel = select_b1_pol_sports_rebate_markets(arena.metas, arena.books, now)
                b2_sel = select_b2_obi_pol_sports_markets(arena.metas, arena.books, now)
                self.assertEqual(sorted(c["market_id"] for c in b1_sel), ["9911", "9912"])
                self.assertEqual(sorted(c["market_id"] for c in b2_sel), ["9911", "9912"])
                self.assertTrue(all(c["quote_side"] == "BUY" for c in b2_sel))

                # Verify B1 5s pre-cancel shield fires on 50% cushion collapse
                arena._rebalance_b1_quotes(now)
                arena._rebalance_b2_quotes(now)
                self.assertEqual(len(arena.state["b1_rebate_pol_sports"]["active_quotes"]), 2)
                self.assertEqual(len(arena.state["b2_obi_pol_sports"]["active_quotes"]), 2)

                arena.books["tok_y_9911"].apply_snapshot([(0.49, 80.0)], [(0.50, 260.0)], now + 5.0)
                arena.run_prefill_shock_shield(now + 5.0)
                self.assertEqual(arena.state["b1_rebate_pol_sports"]["shield_cancels"], 1)
                self.assertEqual(arena.state["b2_obi_pol_sports"]["shield_cancels"], 1)
                self.assertNotIn("9911", arena.state["b1_rebate_pol_sports"]["active_quotes"])
                self.assertNotIn("9911", arena.state["b2_obi_pol_sports"]["active_quotes"])

                # Verify 16-track -> 20-track seamless state migration preserves legacy history!
                arena.state["portfolios"]["13_Q2_BEHIND_L1_RECENTER"]["minutes_scored"] = 1696
                del arena.state["portfolios"]["16_A1_Q2_FORTRESS_CLEAN"]
                del arena.state["portfolios"]["17_A2_Q2_ULTRA_DEAD_L1"]
                del arena.state["b1_rebate_pol_sports"]
                del arena.state["b2_obi_pol_sports"]
                arena.save_state()

                arena2 = ShadowRewardsArena(nav_usd=218.31, data_dir=Path(td))
                self.assertEqual(arena2.state["portfolios"]["13_Q2_BEHIND_L1_RECENTER"]["minutes_scored"], 1696)
                self.assertIn("16_A1_Q2_FORTRESS_CLEAN", arena2.state["portfolios"])
                self.assertIn("17_A2_Q2_ULTRA_DEAD_L1", arena2.state["portfolios"])
                self.assertIn("b1_rebate_pol_sports", arena2.state)
                self.assertIn("b2_obi_pol_sports", arena2.state)
                md = arena2.render_scoreboard_markdown(now + 60.0)
                self.assertIn("16_A1_Q2_FORTRESS_CLEAN", md)
                self.assertIn("17_A2_Q2_ULTRA_DEAD_L1", md)
                self.assertIn("18_B1_REBATE_POL_SPORTS_L1", md)
                self.assertIn("19_B2_OBI_POL_SPORTS", md)

    def test_18_domain_b_roundtrip_maker_exit_and_taker_flatten(self) -> None:
        with tempfile.TemporaryDirectory() as td, mock.patch("scripts.shadow_rewards_arena.DOMAIN_B_RETIRED", False):
            arena = ShadowRewardsArena(nav_usd=218.31, data_dir=Path(td), domain_b_budget_usd=40.0)
            self.assertAlmostEqual(arena.domain_b_rt_timeout_sec, 1200.0, places=2)
            self.assertAlmostEqual(arena.domain_b_rt_stop_usd, 0.030, places=4)
            now = 1_800_000_000.0
            m_tox = _mk_meta("9920", vol24=60_000.0, fee_type="politics_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="US Section 232 tariff test")
            m1 = _mk_meta("9921", vol24=60_000.0, fee_type="politics_elections_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Election race 1")
            m2 = _mk_meta("9922", vol24=60_000.0, fee_type="politics_elections_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Mayor race test")
            m3 = _mk_meta("9923", vol24=60_000.0, fee_type="sports_fees_v3", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Celtics vs Heat")
            m3["game_start_ts"] = now + 14_400.0  # 4h pre-game -> ALLOWED
            for m in (m_tox, m1, m2, m3):
                arena.metas[m["market_id"]] = m
                arena.token_to_markets[m["yes_token"]].add(m["market_id"])
                arena.token_to_markets[m["no_token"]].add(m["market_id"])
                st_y = LiveBookState(m["yes_token"])
                st_y.apply_snapshot([(0.50, 300.0), (0.49, 300.0)], [(0.51, 300.0), (0.52, 300.0)], now)
                st_n = LiveBookState(m["no_token"])
                st_n.apply_snapshot([(0.49, 300.0), (0.48, 300.0)], [(0.50, 300.0), (0.51, 300.0)], now)
                arena.books[m["yes_token"]] = st_y
                arena.books[m["no_token"]] = st_n

            # Toxic politics_fees MUST be rejected; ONLY politics_elections_fees + pre-game sports_fees_v3 allowed!
            self.assertEqual(sorted(c["market_id"] for c in select_b1_pol_sports_rebate_markets(arena.metas, arena.books, now)), ["9921", "9922", "9923"])
            arena._rebalance_b1_quotes(now)
            b1 = arena.state["b1_rebate_pol_sports"]
            self.assertEqual(len(b1["active_quotes"]), 3)

            # 1. BUY entry on 9921 @ 0.50 -> passive SELL YES @ 0.51 fills on yes_token print -> full 1c spread + 2x rebates!
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9921", "price": "0.49", "size": "50", "side": "SELL"
            }), now_ts=now + 1.0)
            self.assertIn("9921", b1["rt_open_positions"])
            self.assertEqual(b1["rt_open_positions"]["9921"]["exit_side"], "SELL")
            self.assertAlmostEqual(b1["rt_open_positions"]["9921"]["exit_px"], 0.51, places=4)
            self.assertEqual(b1["rt_open_positions"]["9921"]["opp_exit_side"], "BUY")
            self.assertAlmostEqual(b1["rt_open_positions"]["9921"]["opp_exit_px"], 0.49, places=4)
            arena._rebalance_b1_quotes(now + 2.0)
            self.assertNotIn("9921", b1["active_quotes"])

            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9921", "price": "0.52", "size": "50", "side": "BUY"
            }), now_ts=now + 10.0)
            self.assertNotIn("9921", b1["rt_open_positions"])
            self.assertEqual(b1["rt_closed_trades"], 1)
            self.assertEqual(b1["rt_maker_exits"], 1)
            self.assertEqual(b1["rt_merge_exits"], 0)
            self.assertAlmostEqual(b1["rt_total_taker_fees_usd"], 0.0, places=6)
            exp_reb_in = compute_exact_maker_rebate_usd(20, 0.50, 0.05, 1.0, 0.25)
            exp_reb_out = compute_exact_maker_rebate_usd(20, 0.51, 0.05, 1.0, 0.25)
            self.assertAlmostEqual(b1["rt_realized_pnl_usd"], 0.20 + exp_reb_in + exp_reb_out, places=5)

            # 2. BUY entry on 9923 @ 0.50 -> opposing-leg passive MERGE exit (BUY NO @ 0.49) fills on no_token print!
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9923", "price": "0.49", "size": "50", "side": "SELL"
            }), now_ts=now + 12.0)
            self.assertIn("9923", b1["rt_open_positions"])
            # Trade prints through 0.49 on NO token -> fills BUY NO @ 0.49 -> complete-set MERGE ($0 taker fee + 2x rebates!)
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_n_9923", "price": "0.48", "size": "50", "side": "SELL"
            }), now_ts=now + 20.0)
            self.assertNotIn("9923", b1["rt_open_positions"])
            self.assertEqual(b1["rt_maker_exits"], 2)
            self.assertEqual(b1["rt_merge_exits"], 1)
            self.assertAlmostEqual(b1["rt_total_taker_fees_usd"], 0.0, places=6)

            # 3. SELL entry on 9922 @ 0.51 -> 2c noise does NOT stop; 3c adverse jump (ask >= 0.54) triggers taker buy-back stop!
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9922", "price": "0.52", "size": "50", "side": "BUY"
            }), now_ts=now + 22.0)
            self.assertIn("9922", b1["rt_open_positions"])
            arena.books["tok_y_9922"].apply_snapshot([(0.52, 200.0)], [(0.53, 200.0)], now + 25.0)
            arena.process_due_unwinds_and_markouts(now + 25.0)
            self.assertIn("9922", b1["rt_open_positions"])  # 2c move does NOT prematurely stop!
            arena.books["tok_y_9922"].apply_snapshot([(0.53, 200.0)], [(0.54, 200.0), (0.55, 200.0)], now + 26.0)
            arena.process_due_unwinds_and_markouts(now + 26.0)
            self.assertNotIn("9922", b1["rt_open_positions"])
            self.assertEqual(b1["rt_taker_stop_exits"], 1)
            self.assertGreater(b1["rt_total_taker_fees_usd"], 0.15)

            # 4. Patient 20m (1200s) timeout does NOT dump at 150s; DOES step passive breakeven at 605s and flatten at 1205s!
            arena._rebalance_b1_quotes(now + 30.0)
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9921", "price": "0.49", "size": "50", "side": "SELL"
            }), now_ts=now + 31.0)
            self.assertIn("9921", b1["rt_open_positions"])
            arena.process_due_unwinds_and_markouts(now + 180.0)
            self.assertIn("9921", b1["rt_open_positions"])  # Still patiently working passive exit at 2.5m!
            # Book ticks down 1c (0.49/0.51 on YES, 0.49/0.51 on NO) -> at 10m+ half-timeout, passive breakeven steps to 0.50 / NO@0.50!
            arena.books["tok_y_9921"].apply_snapshot([(0.49, 200.0)], [(0.51, 200.0)], now + 640.0)
            arena.books["tok_n_9921"].apply_snapshot([(0.49, 200.0)], [(0.51, 200.0)], now + 640.0)
            arena.process_due_unwinds_and_markouts(now + 640.0)
            self.assertAlmostEqual(b1["rt_open_positions"]["9921"]["exit_px"], 0.50, places=4)
            self.assertAlmostEqual(b1["rt_open_positions"]["9921"]["opp_exit_px"], 0.50, places=4)
            arena.process_due_unwinds_and_markouts(now + 1240.0)
            self.assertNotIn("9921", b1["rt_open_positions"])
            self.assertEqual(b1["rt_taker_timeout_exits"], 1)
            self.assertEqual(b1["rt_closed_trades"], 4)

            md = arena.render_scoreboard_markdown(now + 1250.0)
            self.assertIn("20m` merge-exit", md)
            self.assertIn("1 merge", md)

    def test_19_v3_passive_merge_recovery_offpeak_b3_and_r0_500ms_scanner(self) -> None:
        # 1. Off-peak / weekend UTC classifier
        ts_sat = datetime(2026, 11, 28, 15, 0, 0, tzinfo=timezone.utc).timestamp()  # Saturday
        ts_overnight = datetime(2026, 11, 27, 5, 0, 0, tzinfo=timezone.utc).timestamp()  # Fri 05:00 UTC
        ts_us_news = datetime(2026, 11, 27, 16, 0, 0, tzinfo=timezone.utc).timestamp()  # Fri 16:00 UTC
        self.assertTrue(is_offpeak_or_weekend_utc(ts_sat))
        self.assertTrue(is_offpeak_or_weekend_utc(ts_overnight))
        self.assertFalse(is_offpeak_or_weekend_utc(ts_us_news))

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # 2. Empirical live LP calibration ratio from lp_rewards_ledger.json (skips partial start day!)
            lp_led = td_p / "lp_rewards_ledger.json"
            lp_led.write_text(
                json.dumps({"daily_usd": {"2026-11-24": 4.34, "2026-11-25": 3.00, "2026-11-26": 3.00}}),
                encoding="utf-8",
            )
            partial_start = datetime(2026, 11, 24, 14, 21, 0, tzinfo=timezone.utc).timestamp()
            ratio, ndays, _ = compute_empirical_lp_calibration_ratio(
                {"daily_gross_by_utc_date": {"2026-11-24": 2.81, "2026-11-25": 5.00, "2026-11-26": 5.00}},
                lp_led,
                started_ts=partial_start,
            )
            self.assertEqual(ndays, 2)
            self.assertAlmostEqual(ratio, 0.60, places=4)

            arena = ShadowRewardsArena(
                nav_usd=210.0, data_dir=td_p, unwind_delay_sec=0.50, lp_rewards_ledger_path=lp_led
            )
            now = ts_overnight

            # 3. Track 20_A3 Passive-Merge Calm-Fill Recovery vs Toxic Sweep
            m_calm = _mk_meta("9951", pool_day=60.0, fee_rate=0.0, rebate_rate=0.0, now_ts=now, question="Will calm policy pass in 2027?")
            m_tox = _mk_meta("9952", pool_day=60.0, fee_rate=0.0, rebate_rate=0.0, now_ts=now, question="Will policy two pass in 2027?")
            for m in (m_calm, m_tox):
                arena.metas[m["market_id"]] = m
                arena.token_to_markets[m["yes_token"]].add(m["market_id"])
                arena.token_to_markets[m["no_token"]].add(m["market_id"])
                st_y = LiveBookState(m["yes_token"])
                st_y.apply_snapshot([(0.49, 400.0), (0.48, 400.0)], [(0.51, 400.0)], now)
                st_n = LiveBookState(m["no_token"])
                st_n.apply_snapshot([(0.49, 400.0), (0.48, 400.0)], [(0.51, 400.0)], now)
                arena.books[m["yes_token"]] = st_y
                arena.books[m["no_token"]] = st_n

            p20 = arena.state["portfolios"]["20_A3_PASSIVE_MERGE_RECOVERY"]
            for mid_k in ("9951", "9952"):
                p20["active_slots"][mid_k] = {
                    "market_id": mid_k, "condition_id": f"0x{mid_k}", "event_id": f"ev_{mid_k}",
                    "question": "Calm policy", "yes_token": f"tok_y_{mid_k}", "no_token": f"tok_n_{mid_k}",
                    "mode": "DUAL_BUY", "tag": "A2_ULTRA_DEAD_L1", "single_side": "",
                    "shares": 20, "shares_yes": 20, "shares_no": 20, "allocated_usd": 19.6,
                    "bid_yes_px": 0.49, "bid_no_px": 0.49, "yes_queue_ahead": 10.0, "no_queue_ahead": 10.0,
                    "yes_filled": False, "no_filled": False, "entry_ts": now - 60.0, "entry_midpoint": 0.50,
                    "entry_wall_3c": 800.0, "daily_pool_usd": 60.0, "rewards_min_size": 20.0,
                    "rewards_max_spread_cents": 4.5, "est_net_usd_day": 1.2, "behind_l1": 0,
                    "minutes_held": 1, "accrued_gross_usd": 0.0, "accrued_holding_usd": 0.0,
                }

            # Calm fill on 9951 -> at +500ms book is unchanged -> opens passive recovery instead of dumping!
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9951", "price": "0.48", "size": "50", "side": "SELL"
            }), now_ts=now + 1.0)
            arena.process_due_unwinds_and_markouts(now + 1.6)
            self.assertEqual(p20["passive_recoveries_opened"], 1)
            self.assertIn("9951", p20["passive_recoveries"])
            # Opposing NO bid @ 0.49 fills -> $0-fee complete-set MERGE (+0.02/sh = +$0.40 profit!)
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_n_9951", "price": "0.48", "size": "50", "side": "SELL"
            }), now_ts=now + 15.0)
            self.assertNotIn("9951", p20["passive_recoveries"])
            self.assertEqual(p20["passive_recoveries_merged"], 1)
            self.assertGreater(p20["realized_scratch_pnl_usd"], 0.35)

            # Toxic sweep on 9952 -> mid plunges 4c at +500ms -> immediate L2 taker unwind (NO passive hiding!)
            arena.on_ws_message(json.dumps({
                "event_type": "last_trade_price", "asset_id": "tok_y_9952", "price": "0.48", "size": "50", "side": "SELL"
            }), now_ts=now + 20.0)
            arena.books["tok_y_9952"].apply_snapshot([(0.44, 100.0)], [(0.46, 100.0)], now + 20.2)
            arena.process_due_unwinds_and_markouts(now + 20.6)
            self.assertNotIn("9952", p20["passive_recoveries"])
            self.assertEqual(p20["fills_1leg"], 1)

            # 4. Track 24_B3 holds patiently past 20m (1200s) and does NOT taker-dump until 2h (7200s)!
            with mock.patch("scripts.shadow_rewards_arena.DOMAIN_B_RETIRED", False):
                m_b3 = _mk_meta("9955", vol24=60_000.0, fee_type="politics_elections_fees", fee_rate=0.05, rebate_rate=0.25, now_ts=now, question="Mayoral race 2027")
                arena.metas["9955"] = m_b3
                arena.token_to_markets["tok_y_9955"].add("9955")
                arena.token_to_markets["tok_n_9955"].add("9955")
                st_y3 = LiveBookState("tok_y_9955")
                st_y3.apply_snapshot([(0.50, 300.0)], [(0.51, 300.0)], now)
                st_n3 = LiveBookState("tok_n_9955")
                st_n3.apply_snapshot([(0.49, 300.0)], [(0.50, 300.0)], now)
                arena.books["tok_y_9955"] = st_y3
                arena.books["tok_n_9955"] = st_n3
                arena._rebalance_b3_quotes(now + 25.0)
                arena.on_ws_message(json.dumps({
                    "event_type": "last_trade_price", "asset_id": "tok_y_9955", "price": "0.49", "size": "50", "side": "SELL"
                }), now_ts=now + 26.0)
                b3_st = arena.state["b3_passive_merge_pol_sports"]
                self.assertIn("9955", b3_st["rt_open_positions"])
                # At +1500s (25m — well past 18_B1's 20m timeout!), 24_B3 stays open passively!
                arena.process_due_unwinds_and_markouts(now + 1526.0)
                self.assertIn("9955", b3_st["rt_open_positions"])
                self.assertEqual(b3_st["rt_taker_timeout_exits"], 0)

            # 5. Live-Book 500ms-Verified R0 Scanner (`ELASTIC_C1` + strict `BOND3_DEAD_SPLIT` rejecting unsettled 98.5% long-dated!)
            m_c1 = _mk_meta("9960", pool_day=0.0, fees_enabled=False, fee_rate=0.0, rebate_rate=0.0, now_ts=now, question="C1 binary arb test")
            m_b3s = _mk_meta("9961", pool_day=0.0, fees_enabled=False, fee_rate=0.0, rebate_rate=0.0, uma_status="proposed", now_ts=now, question="BOND3 dead split test")
            m_unsettled = _mk_meta("9962", pool_day=0.0, fees_enabled=False, fee_rate=0.0, rebate_rate=0.0, uma_status="", now_ts=now, question="Will X happen in 2027?")
            for m in (m_c1, m_b3s, m_unsettled):
                arena.metas[m["market_id"]] = m
            # C1: YES ask=0.49 + NO ask=0.49 = 0.980 (+200 bps!) for 20 shares
            sy_c1, sn_c1 = LiveBookState("tok_y_9960"), LiveBookState("tok_n_9960")
            sy_c1.apply_snapshot([(0.48, 50.0)], [(0.49, 20.0)], now)
            sn_c1.apply_snapshot([(0.48, 50.0)], [(0.49, 20.0)], now)
            arena.books["tok_y_9960"], arena.books["tok_n_9960"] = sy_c1, sn_c1
            # BOND3 (UMA proposed): YES winning >= 0.985, dead NO bid = 0.015 for 20 shares (+$0.30 riskless split!)
            sy_b3, sn_b3 = LiveBookState("tok_y_9961"), LiveBookState("tok_n_9961")
            sy_b3.apply_snapshot([(0.986, 100.0)], [(0.990, 100.0)], now)
            sn_b3.apply_snapshot([(0.015, 20.0)], [(0.020, 100.0)], now)
            arena.books["tok_y_9961"], arena.books["tok_n_9961"] = sy_b3, sn_b3
            # Unsettled long-dated 98.6% / 1.4% market (sum_bids = 1.000, uma_status=""): MUST NOT trigger BOND3!
            sy_u, sn_u = LiveBookState("tok_y_9962"), LiveBookState("tok_n_9962")
            sy_u.apply_snapshot([(0.986, 100.0)], [(0.990, 100.0)], now)
            sn_u.apply_snapshot([(0.014, 20.0)], [(0.020, 100.0)], now)
            arena.books["tok_y_9962"], arena.books["tok_n_9962"] = sy_u, sn_u

            q_cnt = arena.scan_r0_live_book_opportunities(now + 30.0, market_ids=["9960", "9961", "9962"])
            self.assertEqual(q_cnt, 2)
            # Confirm at +500ms -> BOTH fill cleanly!
            arena.process_due_unwinds_and_markouts(now + 30.6)
            r0s = arena.state["r0_live_book_shadow"]
            self.assertEqual(r0s["elastic_c1_filled"], 1)
            self.assertGreater(r0s["elastic_c1_pnl_usd"], 0.35)
            self.assertEqual(r0s["bond3_filled"], 1)
            self.assertGreater(r0s["bond3_pnl_usd"], 0.25)

            md_v3 = arena.render_scoreboard_markdown(now + 60.0)
            self.assertIn("26_COMBINED_LP_STACK", md_v3)
            self.assertIn("24_B3_NO_TAKER_DUMP_POLITICS", md_v3)
            self.assertIn("ELASTIC_C1", md_v3)
            self.assertIn("BOND3_DEAD_SPLIT", md_v3)


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
